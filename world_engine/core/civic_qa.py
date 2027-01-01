"""Grounded Civic Q&A Engine ("Ask ASTER Civic").

Answers natural-language questions strictly from verified City of Toronto & Ontario
Health Postgres tables — zero fabricated numbers, zero synthetic estimates.
Supports ward/neighbourhood comparisons, year-over-year rankings, ER wait times,
transit delays, 311 requests, waste assets, parks/trees, and deep-link navigation.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import math
import re
from typing import Any

from world_engine.core.civic_dashboard import (
    _live_ops_snapshot,
    _normalize_ttc_cause,
    _traffic_camera_count,
    get_year_comparison,
)
from world_engine.core.er_wait_times import TORONTO_ED_HOSPITALS, get_er_wait_times_summary
from world_engine.core.jurisdictions import DEFAULT_JURISDICTION_ID, resolve_jurisdiction
from world_engine.db import get_connection

_VALID_PILLARS = {
    "overview", "roads", "transit", "waste", "infrastructure",
    "hospitals", "parks", "safety", "housing", "climate", "renters",
    "finances", "education", "governance",
}

_STOPWORDS = {
    "north", "south", "east", "west", "york", "toronto", "ward", "park", "centre", "center",
    "lake", "hill", "hills", "heights", "beach", "beaches", "bay", "new", "old", "st", "mount",
    "valley", "don", "fort", "city", "downtown", "midtown", "village", "gardens", "creek",
}

_DIRECTION_ASC_TOKENS = (
    "shortest", "fastest", "lowest", "least", "fewest", "safest", "smallest", "minimum", "min", "best", "quickest",
)
_DIRECTION_DESC_TOKENS = (
    "longest", "slowest", "highest", "most", "worst", "biggest", "largest", "busiest", "greenest", "top", "maximum", "max",
)


def _clean_float(val: Any, decimals: int = 1) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
        return round(num, decimals) if math.isfinite(num) else None
    except (ValueError, TypeError):
        return None


def _fmt_int(val: Any) -> str:
    try:
        return f"{int(round(float(val))):,}"
    except (ValueError, TypeError):
        return "0"


def _fmt_float(val: Any, decimals: int = 1, suffix: str = "") -> str:
    num = _clean_float(val, decimals)
    if num is None:
        return "—"
    return f"{num:,.{decimals}f}{suffix}"


def _fmt_delta(diff: float | int | None, pct: float | None, decimals: int = 0) -> str:
    if diff is None:
        return "—"
    sign = "+" if float(diff) > 0 else ""
    d_str = f"{sign}{diff:,.{decimals}f}" if decimals > 0 else f"{sign}{int(round(float(diff))):,}"
    if pct is None:
        return d_str
    p_sign = "+" if pct > 0 else ""
    return f"{d_str} ({p_sign}{pct:.1f}%)"


def _extract_years(q_low: str) -> list[int]:
    allow_pre2016 = "watermain" in q_low or "bridge" in q_low
    min_yr = 1990 if allow_pre2016 else 2016
    years: list[int] = []
    for match in re.findall(r"\b(199\d|20[0-3]\d)\b", q_low):
        yr = int(match)
        if min_yr <= yr <= 2026 and yr not in years:
            years.append(yr)
    return years


def _load_geo_lookup(cur: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cur.execute("SELECT ward_number, ward_name, ROUND(area_km2::numeric, 2)::float AS area_km2 FROM toronto_wards ORDER BY ward_number")
    wards = [dict(r) for r in cur.fetchall()]
    cur.execute(
        """
        SELECT tn.area_code, tn.area_name,
               ROUND(tn.area_km2::numeric, 2)::float AS area_km2,
               (SELECT w2.ward_number FROM toronto_wards w2
                WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w2.geom_2952) LIMIT 1) AS ward_number
        FROM toronto_neighbourhoods tn
        ORDER BY tn.area_name
        """
    )
    neighbourhoods = [dict(r) for r in cur.fetchall()]
    return wards, neighbourhoods


def _extract_wards(q_low: str, wards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    seen_nums: set[int] = set()
    ward_by_num = {int(w["ward_number"]): w for w in wards}

    # Explicit "ward 10", "w10", "ward #10"
    for m in re.finditer(r"\b(?:ward\s*#?\s*|w)(\d{1,2})\b", q_low):
        num = int(m.group(1))
        if num in ward_by_num and num not in seen_nums:
            seen_nums.add(num)
            matched.append(ward_by_num[num])

    # Named wards e.g. "Spadina-Fort York", "University-Rosedale"
    q_norm = re.sub(r"[^a-z0-9]+", " ", q_low)
    for w in wards:
        num = int(w["ward_number"])
        if num in seen_nums:
            continue
        w_norm = re.sub(r"[^a-z0-9]+", " ", str(w["ward_name"]).lower()).strip()
        if w_norm and w_norm in q_norm:
            seen_nums.add(num)
            matched.append(w)
            continue
        tokens = [t for t in w_norm.split() if len(t) >= 5 and t not in _STOPWORDS]
        if tokens and any(re.search(rf"\b{re.escape(t)}\b", q_norm) for t in tokens):
            seen_nums.add(num)
            matched.append(w)

    return matched[:2]


def _extract_neighbourhoods(q_low: str, neighbourhoods: list[dict[str, Any]]) -> list[dict[str, Any]]:
    q_norm = f" {re.sub(r'[^a-z0-9]+', ' ', q_low).strip()} "
    candidates: list[tuple[int, int, dict[str, Any]]] = []
    for n in neighbourhoods:
        name = str(n["area_name"])
        n_norm = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
        if not n_norm:
            continue
        idx = q_norm.find(f" {n_norm} ")
        if idx >= 0:
            candidates.append((idx, -len(n_norm), n))
            continue
        # Handle "the annex" -> "Annex" or hyphen/slash parts when unambiguous (len >= 7)
        parts = [p.strip() for p in re.split(r"[-/]", name.lower()) if len(p.strip()) >= 7 and p.strip() not in _STOPWORDS]
        for p in parts:
            p_norm = re.sub(r"[^a-z0-9]+", " ", p).strip()
            p_idx = q_norm.find(f" {p_norm} ")
            if p_idx >= 0:
                candidates.append((p_idx, -len(p_norm), n))
                break

    candidates.sort(key=lambda item: (item[0], item[1]))
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for _, _, n in candidates:
        nm = str(n["area_name"])
        if nm not in seen:
            seen.add(nm)
            out.append(n)
    return out[:2]


def _extract_hospital(q_low: str) -> dict[str, Any] | None:
    for oid, meta in TORONTO_ED_HOSPITALS.items():
        if any(kw in q_low for kw in meta["keywords"]):
            return {"org_id": oid, **meta}
    # Common short aliases
    aliases = {
        4824: ("sick kids",),
        4831: ("st mike", "st. mike"),
        4800: ("st joe", "st. joe"),
        1359: ("tgh",),
        1364: ("twh",),
        4935: ("tehn", "michael garron"),
        4990: ("humber",),
    }
    for oid, kws in aliases.items():
        if any(kw in q_low for kw in kws):
            return {"org_id": oid, **TORONTO_ED_HOSPITALS[oid]}
    return None


def _wants_ascending(q_low: str) -> bool:
    return any(re.search(rf"\b{tok}\b", q_low) for tok in _DIRECTION_ASC_TOKENS)


def _wants_ranking(q_low: str) -> bool:
    has_area_word = any(k in q_low for k in ("ward", "neighbourhood", "neighborhood"))
    is_citywide_topic = any(
        k in q_low
        for k in (
            "ttc", "transit", "subway", "bus", "streetcar", "ridership", "delay cause",
            "capital", "budget", "corridor", "traffic", "bikeshare", "bike share", "closure",
        )
    )
    if is_citywide_topic and not has_area_word:
        return False
    return (
        any(re.search(rf"\b{tok}\b", q_low) for tok in _DIRECTION_ASC_TOKENS + _DIRECTION_DESC_TOKENS)
        or "which ward" in q_low
        or "what ward" in q_low
        or "which neighbourhood" in q_low
        or "which neighborhood" in q_low
        or "rank" in q_low
    )


def _wants_compare(q_low: str) -> bool:
    return any(tok in q_low for tok in ("compare", " vs ", "versus", "difference between", "between "))


def _fetch_ward_scorecard_row(cur: Any, ward_number: int) -> dict[str, Any]:
    cur.execute(
        """
        WITH w AS (
            SELECT ward_number, ward_name, area_km2 FROM toronto_wards WHERE ward_number = %s
        ),
        ksi AS (
            SELECT COUNT(*)::int AS ksi_total,
                   COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS ksi_fatal,
                   COUNT(*) FILTER (WHERE involved_pedestrian)::int AS ksi_ped,
                   COUNT(*) FILTER (WHERE involved_cyclist)::int AS ksi_cyc
            FROM civic_ksi_collisions WHERE ward_number = %s AND year >= 2016
        ),
        cyc AS (
            SELECT ROUND(COALESCE(SUM(length_km), 0)::numeric, 1)::float AS cycling_km
            FROM civic_cycling_network WHERE ward_number = %s
        ),
        waste AS (
            SELECT COUNT(*)::int AS waste_bins FROM civic_waste_assets WHERE ward_number = %s
        ),
        pw AS (
            SELECT (COALESCE(SUM(litter_bin_count), 0) + COALESCE(SUM(recycling_bin_count), 0))::int AS park_waste_bins
            FROM civic_park_waste_assets WHERE ward_number = %s
        ),
        sr AS (
            SELECT COALESCE(SUM(request_count), 0)::int AS requests_311,
                   COALESCE(SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_311
            FROM civic_311_monthly_summary WHERE ward_number = %s AND year >= 2016
        ),
        wm AS (
            SELECT COUNT(*)::int AS watermain_breaks FROM civic_watermain_breaks WHERE ward_number = %s
        ),
        br AS (
            SELECT COUNT(*)::int AS bridges FROM civic_bridges WHERE ward_number = %s
        ),
        hlth AS (
            SELECT COUNT(*)::int AS health_facilities,
                   COUNT(*) FILTER (WHERE facility_type = 'hospital')::int AS hospitals,
                   COUNT(*) FILTER (WHERE facility_type = 'ambulance_station')::int AS ambulance_stations
            FROM civic_health_facilities WHERE ward_number = %s
        ),
        gs AS (
            SELECT ROUND((COALESCE(SUM(area_m2), 0) / 10000.0)::numeric, 1)::float AS parkland_ha
            FROM civic_green_spaces WHERE ward_number = %s
        ),
        pf AS (
            SELECT COUNT(*)::int AS park_facilities FROM civic_park_facilities WHERE ward_number = %s
        ),
        tr AS (
            SELECT COALESCE(SUM(tree_count), 0)::int AS street_trees
            FROM civic_street_trees_ward_summary WHERE ward_number = %s
        )
        SELECT w.ward_number, w.ward_name, ROUND(w.area_km2::numeric, 2)::float AS area_km2,
               ksi.ksi_total, ksi.ksi_fatal, ksi.ksi_ped, ksi.ksi_cyc,
               cyc.cycling_km, waste.waste_bins, pw.park_waste_bins,
               sr.requests_311, sr.open_311, wm.watermain_breaks, br.bridges,
               hlth.health_facilities, hlth.hospitals, hlth.ambulance_stations,
               gs.parkland_ha,
               CASE WHEN w.area_km2 > 0
                    THEN ROUND(((gs.parkland_ha / 100.0) / w.area_km2 * 100.0)::numeric, 1)::float
                    ELSE 0.0 END AS parkland_pct,
               pf.park_facilities, tr.street_trees
        FROM w, ksi, cyc, waste, pw, sr, wm, br, hlth, gs, pf, tr
        """,
        (ward_number,) * 12,
    )
    return dict(cur.fetchone() or {})


def _fetch_citywide_ward_averages(cur: Any) -> dict[str, float]:
    cur.execute(
        """
        SELECT
            (SELECT COUNT(*)::float / 25.0 FROM civic_ksi_collisions WHERE ward_number IS NOT NULL AND year >= 2016) AS ksi_total,
            (SELECT COALESCE(SUM(length_km), 0)::float / 25.0 FROM civic_cycling_network WHERE ward_number IS NOT NULL) AS cycling_km,
            (SELECT COUNT(*)::float / 25.0 FROM civic_waste_assets WHERE ward_number IS NOT NULL) AS waste_bins,
            (SELECT COALESCE(SUM(request_count), 0)::float / 25.0 FROM civic_311_monthly_summary WHERE ward_number BETWEEN 1 AND 25 AND year >= 2016) AS requests_311,
            (SELECT COUNT(*)::float / 25.0 FROM civic_watermain_breaks WHERE ward_number IS NOT NULL) AS watermain_breaks,
            (SELECT COUNT(*)::float / 25.0 FROM civic_bridges WHERE ward_number IS NOT NULL) AS bridges,
            (SELECT COUNT(*)::float / 25.0 FROM civic_health_facilities WHERE ward_number IS NOT NULL) AS health_facilities,
            (SELECT (COALESCE(SUM(area_m2), 0) / 10000.0)::float / 25.0 FROM civic_green_spaces WHERE ward_number IS NOT NULL) AS parkland_ha,
            (SELECT COUNT(*)::float / 25.0 FROM civic_park_facilities WHERE ward_number IS NOT NULL) AS park_facilities,
            (SELECT COALESCE(SUM(tree_count), 0)::float / 25.0 FROM civic_street_trees_ward_summary WHERE ward_number BETWEEN 1 AND 25) AS street_trees
        """
    )
    row = cur.fetchone() or {}
    return {k: round(float(v or 0.0), 1) for k, v in row.items()}


def _fetch_neighbourhood_scorecard_row(cur: Any, area_name: str, containing_ward: int | None) -> dict[str, Any]:
    cur.execute(
        """
        WITH n AS (
            SELECT area_code, area_name, area_km2 FROM toronto_neighbourhoods WHERE LOWER(area_name) = LOWER(%s) LIMIT 1
        ),
        ksi AS (
            SELECT COUNT(*)::int AS ksi_total,
                   COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS ksi_fatal
            FROM civic_ksi_collisions WHERE LOWER(neighbourhood_name) = LOWER(%s) AND year >= 2016
        ),
        cyc AS (
            SELECT ROUND(COALESCE(SUM(length_km), 0)::numeric, 1)::float AS cycling_km
            FROM civic_cycling_network WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        waste AS (
            SELECT COUNT(*)::int AS waste_bins FROM civic_waste_assets WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        wm AS (
            SELECT COUNT(*)::int AS watermain_breaks FROM civic_watermain_breaks WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        br AS (
            SELECT COUNT(*)::int AS bridges FROM civic_bridges WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        hlth AS (
            SELECT COUNT(*)::int AS health_facilities,
                   COUNT(*) FILTER (WHERE facility_type = 'hospital')::int AS hospitals
            FROM civic_health_facilities WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        gs AS (
            SELECT ROUND((COALESCE(SUM(area_m2), 0) / 10000.0)::numeric, 1)::float AS parkland_ha
            FROM civic_green_spaces WHERE LOWER(neighbourhood_name) = LOWER(%s)
        ),
        pf AS (
            SELECT COUNT(*)::int AS park_facilities FROM civic_park_facilities WHERE LOWER(neighbourhood_name) = LOWER(%s)
        )
        SELECT n.area_code, n.area_name, ROUND(n.area_km2::numeric, 2)::float AS area_km2,
               ksi.ksi_total, ksi.ksi_fatal, cyc.cycling_km, waste.waste_bins,
               wm.watermain_breaks, br.bridges, hlth.health_facilities, hlth.hospitals,
               gs.parkland_ha,
               CASE WHEN n.area_km2 > 0
                    THEN ROUND(((gs.parkland_ha / 100.0) / n.area_km2 * 100.0)::numeric, 1)::float
                    ELSE 0.0 END AS parkland_pct,
               pf.park_facilities
        FROM n, ksi, cyc, waste, wm, br, hlth, gs, pf
        """,
        (area_name,) * 9,
    )
    row = dict(cur.fetchone() or {})
    if containing_ward is not None:
        cur.execute(
            "SELECT COALESCE(SUM(request_count), 0)::int AS requests_311 FROM civic_311_monthly_summary WHERE ward_number = %s AND year >= 2016",
            (containing_ward,),
        )
        row["ward_requests_311"] = int((cur.fetchone() or {}).get("requests_311") or 0)
        row["containing_ward"] = containing_ward
    else:
        row["ward_requests_311"] = None
        row["containing_ward"] = None
    return row


def _handle_er_wait_times(
    question: str,
    q_low: str,
    *,
    matched_hospital: dict[str, Any] | None,
    matched_wards: list[dict[str, Any]],
    matched_nbhds: list[dict[str, Any]],
    dsn: str | None,
) -> dict[str, Any]:
    er = get_er_wait_times_summary(dsn=dsn)
    hospitals = list(er.get("hospitals_latest") or [])
    period = er.get("latest_period") or "Latest"
    bench = er.get("ontario_benchmark") or {}
    t_sum = er.get("toronto_summary") or {}

    if not hospitals:
        return {
            "question": question,
            "intent": "er_wait_times",
            "headline": "Ontario Health ER Wait Times",
            "answer": "Ontario Health Emergency Department reporting data is currently unavailable in the database.",
            "highlights": [],
            "table": None,
            "sources": ["Ontario Health (HQO)"],
            "navigate": {"label": "Open Hospitals View", "pillar": "hospitals", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Summarize paramedic emergency response performance"],
        }

    # If user named a specific hospital
    if matched_hospital:
        oid = int(matched_hospital["org_id"])
        rec = next((h for h in hospitals if int(h["org_id"]) == oid), None)
        if rec:
            pia = rec.get("pia_mean_hrs")
            adm = rec.get("admit_mean_hrs")
            low = rec.get("low_mean_hrs")
            prov_pia = (bench.get("PIA") or {}).get("mean_hrs")
            diff_str = ""
            if pia is not None and prov_pia is not None:
                diff = round(float(pia) - float(prov_pia), 2)
                rel = "shorter than" if diff < 0 else ("longer than" if diff > 0 else "equal to")
                diff_str = f" That is {abs(diff):.2f} hrs {rel} the Ontario provincial average ({prov_pia:.2f} hrs)."
            return {
                "question": question,
                "intent": "er_wait_times",
                "headline": f"{rec['org_name']} ({period})",
                "answer": (
                    f"For reporting period {period}, {rec['org_name']} recorded an average time to first doctor assessment of "
                    f"{_fmt_float(pia, 2, ' hrs')} (90th percentile {_fmt_float(rec.get('pia_p90_hrs'), 2, ' hrs')}, "
                    f"{_fmt_int(rec.get('pia_cases'))} ED visits) and {_fmt_float(adm, 2, ' hrs')} total ED stay for admitted patients."
                    + diff_str
                ),
                "highlights": [
                    {"label": "Doctor Wait (Mean)", "value": _fmt_float(pia, 2, " hrs"), "detail": f"Period {period}"},
                    {"label": "Doctor Wait (90th %)", "value": _fmt_float(rec.get("pia_p90_hrs"), 2, " hrs"), "detail": f"{_fmt_int(rec.get('pia_cases'))} ED visits"},
                    {"label": "Admitted Total Stay", "value": _fmt_float(adm, 2, " hrs"), "detail": f"{_fmt_float(rec.get('admit_pct_target'), 0, '%')} within 8h target"},
                    {"label": "Low-Urgency Total Stay", "value": _fmt_float(low, 2, " hrs"), "detail": f"{_fmt_float(rec.get('low_pct_target'), 0, '%')} within 4h target"},
                ],
                "table": None,
                "sources": [f"Ontario Health (HQO) · {period}"],
                "navigate": {
                    "label": f"View {rec['org_name']} in Hospitals",
                    "pillar": "hospitals",
                    "ward": rec.get("ward_number"),
                    "neighbourhood": None,
                    "year": None,
                    "compare_year": None,
                },
                "follow_ups": [
                    "Which hospital has the shortest ER wait time?",
                    "Which hospital has the longest ER wait time?",
                    "Compare Toronto ER waits vs Ontario benchmark",
                ],
            }

    use_admit = "admit" in q_low
    use_low = "low" in q_low or "minor" in q_low
    metric_key = "admit_mean_hrs" if use_admit else ("low_mean_hrs" if use_low else "pia_mean_hrs")
    metric_label = (
        "Admitted Total Time (Mean)"
        if use_admit
        else ("Low-Urgency Total Time (Mean)" if use_low else "Doctor Assessment Wait (Mean)")
    )
    ranked = [h for h in hospitals if h.get(metric_key) is not None]
    asc = _wants_ascending(q_low)
    ranked.sort(key=lambda h: float(h[metric_key]), reverse=not asc)
    best = ranked[0] if ranked else hospitals[0]
    prov_val = (bench.get("A" if use_admit else ("L" if use_low else "PIA")) or {}).get("mean_hrs")
    nav_ward = int(matched_wards[0]["ward_number"]) if matched_wards else None
    nav_nbhd = str(matched_nbhds[0]["area_name"]) if matched_nbhds else None

    mode_word = "shortest" if asc else "longest"
    return {
        "question": question,
        "intent": "er_wait_times",
        "headline": f"Toronto Hospital ER Wait Times · {period}",
        "answer": (
            f"For {period}, {best['org_name']} had the {mode_word} {metric_label.lower()} among all {len(ranked)} reporting Toronto Emergency Departments at "
            f"{_fmt_float(best.get(metric_key), 2, ' hrs')}. Across Toronto, average wait for first doctor assessment was "
            f"{_fmt_float(t_sum.get('avg_pia_hrs'), 2, ' hrs')} vs {_fmt_float((bench.get('PIA') or {}).get('mean_hrs'), 2, ' hrs')} Ontario-wide "
            f"({_fmt_int(t_sum.get('total_monthly_visits'))} monthly Toronto ED visits)."
        ),
        "highlights": [
            {"label": f"{mode_word.title()} ED", "value": _fmt_float(best.get(metric_key), 2, " hrs"), "detail": str(best["org_name"])},
            {"label": "Toronto Average (Doctor)", "value": _fmt_float(t_sum.get("avg_pia_hrs"), 2, " hrs"), "detail": f"{t_sum.get('reporting_eds', 16)} Toronto EDs"},
            {"label": "Ontario Benchmark", "value": _fmt_float(prov_val, 2, " hrs"), "detail": metric_label},
            {"label": "Monthly ED Visits", "value": _fmt_int(t_sum.get("total_monthly_visits")), "detail": f"Period {period}"},
        ],
        "table": {
            "title": f"Top 5 Toronto EDs ({mode_word} {metric_label}, {period})",
            "columns": ["Hospital", "Ward", "Doctor Wait", "Admitted Stay", "Visits"],
            "rows": [
                [
                    str(h["org_name"]),
                    f"Ward {h['ward_number']}" if h.get("ward_number") else "—",
                    _fmt_float(h.get("pia_mean_hrs"), 2, " hrs"),
                    _fmt_float(h.get("admit_mean_hrs"), 2, " hrs"),
                    _fmt_int(h.get("pia_cases")),
                ]
                for h in ranked[:5]
            ],
        },
        "sources": [f"Ontario Health (HQO) Public Reporting · {period}"],
        "navigate": {
            "label": "Open Hospitals & ER Wait Times",
            "pillar": "hospitals",
            "ward": nav_ward,
            "neighbourhood": nav_nbhd,
            "year": None,
            "compare_year": None,
        },
        "follow_ups": [
            "Which hospital has the longest admitted ER stay?",
            "Which hospital has the shortest ER wait time?",
            "Which ward has the most health facilities?",
        ],
    }


def _handle_compare_areas(
    question: str,
    cur: Any,
    *,
    matched_wards: list[dict[str, Any]],
    matched_nbhds: list[dict[str, Any]],
) -> dict[str, Any]:
    if len(matched_nbhds) >= 2:
        a_meta, b_meta = matched_nbhds[0], matched_nbhds[1]
        a = _fetch_neighbourhood_scorecard_row(cur, a_meta["area_name"], a_meta.get("ward_number"))
        b = _fetch_neighbourhood_scorecard_row(cur, b_meta["area_name"], b_meta.get("ward_number"))
        nm_a, nm_b = str(a["area_name"]), str(b["area_name"])
        rows = [
            ["Serious & Fatal Collisions (2016+)", _fmt_int(a["ksi_total"]), _fmt_int(b["ksi_total"]), _fmt_delta(a["ksi_total"] - b["ksi_total"], None)],
            ["Fatal Collisions (2016+)", _fmt_int(a["ksi_fatal"]), _fmt_int(b["ksi_fatal"]), _fmt_delta(a["ksi_fatal"] - b["ksi_fatal"], None)],
            ["Cycling Network (km)", _fmt_float(a["cycling_km"], 1, " km"), _fmt_float(b["cycling_km"], 1, " km"), _fmt_delta(round(a["cycling_km"] - b["cycling_km"], 1), None, 1)],
            ["Public Litter Bins", _fmt_int(a["waste_bins"]), _fmt_int(b["waste_bins"]), _fmt_delta(a["waste_bins"] - b["waste_bins"], None)],
            ["Watermain Breaks (1990–2016)", _fmt_int(a["watermain_breaks"]), _fmt_int(b["watermain_breaks"]), _fmt_delta(a["watermain_breaks"] - b["watermain_breaks"], None)],
            ["Bridges & Culverts", _fmt_int(a["bridges"]), _fmt_int(b["bridges"]), _fmt_delta(a["bridges"] - b["bridges"], None)],
            ["Health Facilities (Hospitals)", f"{a['health_facilities']} ({a['hospitals']})", f"{b['health_facilities']} ({b['hospitals']})", _fmt_delta(a["health_facilities"] - b["health_facilities"], None)],
            ["Green Space (ha / %)", f"{a['parkland_ha']} ha ({a['parkland_pct']}%)", f"{b['parkland_ha']} ha ({b['parkland_pct']}%)", _fmt_delta(round(a["parkland_ha"] - b["parkland_ha"], 1), None, 1)],
            ["Park & Rec Facilities", _fmt_int(a["park_facilities"]), _fmt_int(b["park_facilities"]), _fmt_delta(a["park_facilities"] - b["park_facilities"], None)],
        ]
        return {
            "question": question,
            "intent": "compare_areas",
            "headline": f"Neighbourhood Comparison: {nm_a} vs {nm_b}",
            "answer": (
                f"{nm_a} ({a['area_km2']} km², Ward {a.get('containing_ward') or '—'}) recorded {_fmt_int(a['ksi_total'])} serious/fatal collisions, "
                f"{_fmt_float(a['cycling_km'], 1, ' km')} of cycling routes, and {a['parkland_ha']} ha ({a['parkland_pct']}%) of green space, "
                f"compared with {_fmt_int(b['ksi_total'])} collisions, {_fmt_float(b['cycling_km'], 1, ' km')} of cycling routes, "
                f"and {b['parkland_ha']} ha ({b['parkland_pct']}%) in {nm_b} ({b['area_km2']} km², Ward {b.get('containing_ward') or '—'})."
            ),
            "highlights": [
                {"label": f"{nm_a} Collisions", "value": _fmt_int(a["ksi_total"]), "detail": f"vs {_fmt_int(b['ksi_total'])} in {nm_b}"},
                {"label": f"{nm_a} Green Space", "value": f"{a['parkland_pct']}%", "detail": f"vs {b['parkland_pct']}% in {nm_b}"},
                {"label": f"{nm_a} Cycling", "value": _fmt_float(a["cycling_km"], 1, " km"), "detail": f"vs {_fmt_float(b['cycling_km'], 1, ' km')} in {nm_b}"},
                {"label": f"{nm_a} Park Amenities", "value": _fmt_int(a["park_facilities"]), "detail": f"vs {_fmt_int(b['park_facilities'])} in {nm_b}"},
            ],
            "table": {
                "title": f"{nm_a} vs {nm_b} Across Civic Pillars",
                "columns": ["Metric", nm_a, nm_b, "Difference (A − B)"],
                "rows": rows,
            },
            "sources": ["City of Toronto Open Data (Serious & Fatal Collisions, Cycling, Solid Waste, Watermains, Bridges, Green Spaces, Parks)", "Ontario Ministry of Health"],
            "navigate": {
                "label": f"Inspect {nm_a} in Overview",
                "pillar": "overview",
                "ward": None,
                "neighbourhood": nm_a,
                "year": None,
                "compare_year": None,
            },
            "follow_ups": [
                f"Summarize {nm_b} across all pillars",
                "Which neighbourhood has the most green space?",
                "Compare Ward 10 vs Ward 14",
            ],
        }

    a_m, b_m = matched_wards[0], matched_wards[1]
    a = _fetch_ward_scorecard_row(cur, int(a_m["ward_number"]))
    b = _fetch_ward_scorecard_row(cur, int(b_m["ward_number"]))
    lbl_a = f"Ward {a['ward_number']}"
    lbl_b = f"Ward {b['ward_number']}"
    rows = [
        ["Area", f"{a['area_km2']} km²", f"{b['area_km2']} km²", _fmt_delta(round(a["area_km2"] - b["area_km2"], 2), None, 2)],
        ["Serious & Fatal Collisions (2016+)", _fmt_int(a["ksi_total"]), _fmt_int(b["ksi_total"]), _fmt_delta(a["ksi_total"] - b["ksi_total"], None)],
        ["Cycling Network (km)", _fmt_float(a["cycling_km"], 1, " km"), _fmt_float(b["cycling_km"], 1, " km"), _fmt_delta(round(a["cycling_km"] - b["cycling_km"], 1), None, 1)],
        ["Public Litter Bins", _fmt_int(a["waste_bins"]), _fmt_int(b["waste_bins"]), _fmt_delta(a["waste_bins"] - b["waste_bins"], None)],
        ["311 Service Requests (2016+)", _fmt_int(a["requests_311"]), _fmt_int(b["requests_311"]), _fmt_delta(a["requests_311"] - b["requests_311"], None)],
        ["Watermain Breaks (1990–2016)", _fmt_int(a["watermain_breaks"]), _fmt_int(b["watermain_breaks"]), _fmt_delta(a["watermain_breaks"] - b["watermain_breaks"], None)],
        ["Health Facilities (Hospitals)", f"{a['health_facilities']} ({a['hospitals']})", f"{b['health_facilities']} ({b['hospitals']})", _fmt_delta(a["health_facilities"] - b["health_facilities"], None)],
        ["Green Space (ha / %)", f"{a['parkland_ha']} ha ({a['parkland_pct']}%)", f"{b['parkland_ha']} ha ({b['parkland_pct']}%)", _fmt_delta(round(a["parkland_ha"] - b["parkland_ha"], 1), None, 1)],
        ["Street Trees", _fmt_int(a["street_trees"]), _fmt_int(b["street_trees"]), _fmt_delta(a["street_trees"] - b["street_trees"], None)],
    ]
    return {
        "question": question,
        "intent": "compare_areas",
        "headline": f"{lbl_a} ({a['ward_name']}) vs {lbl_b} ({b['ward_name']})",
        "answer": (
            f"{lbl_a} ({a['ward_name']}) recorded {_fmt_int(a['ksi_total'])} collisions, {_fmt_int(a['requests_311'])} 311 requests, "
            f"and {a['parkland_ha']} ha ({a['parkland_pct']}%) of green space; {lbl_b} ({b['ward_name']}) recorded "
            f"{_fmt_int(b['ksi_total'])} collisions, {_fmt_int(b['requests_311'])} 311 requests, and {b['parkland_ha']} ha ({b['parkland_pct']}%)."
        ),
        "highlights": [
            {"label": f"{lbl_a} Collisions", "value": _fmt_int(a["ksi_total"]), "detail": f"vs {_fmt_int(b['ksi_total'])} in {lbl_b}"},
            {"label": f"{lbl_a} 311 Volume", "value": _fmt_int(a["requests_311"]), "detail": f"vs {_fmt_int(b['requests_311'])} in {lbl_b}"},
            {"label": f"{lbl_a} Green Space", "value": f"{a['parkland_pct']}%", "detail": f"vs {b['parkland_pct']}% in {lbl_b}"},
            {"label": f"{lbl_a} Street Trees", "value": _fmt_int(a["street_trees"]), "detail": f"vs {_fmt_int(b['street_trees'])} in {lbl_b}"},
        ],
        "table": {
            "title": f"{lbl_a} vs {lbl_b} Side-by-Side Scorecard",
            "columns": ["Metric", lbl_a, lbl_b, "Difference (A − B)"],
            "rows": rows,
        },
        "sources": ["City of Toronto Open Data (2016–2026 & Current Inventories)", "Ontario Ministry of Health"],
        "navigate": {
            "label": f"Filter Dashboard to {lbl_a}",
            "pillar": "overview",
            "ward": int(a["ward_number"]),
            "neighbourhood": None,
            "year": None,
            "compare_year": None,
        },
        "follow_ups": [
            f"Summarize Ward {b['ward_number']}",
            "Which ward had the biggest drop in collisions from 2023 to 2024?",
            "Which ward has the most parkland?",
        ],
    }


def _handle_compare_years(
    question: str,
    q_low: str,
    cur: Any,
    *,
    years: list[int],
    eff_ward: int | None,
    eff_nbhd: str | None,
    active_pillar: str | None,
    dsn: str | None,
) -> dict[str, Any]:
    y_old, y_new = min(years[0], years[1]), max(years[0], years[1])
    asking_ward_change = "which ward" in q_low or "what ward" in q_low or "ward had" in q_low
    asking_drop = any(k in q_low for k in ("drop", "decreas", "declin", "improv", "reduc", "fell", "lowest"))

    if asking_ward_change:
        if "311" in q_low or "infrastructure" in q_low or "waste" in q_low or "request" in q_low:
            is_waste = "waste" in q_low
            div_filter = "AND POSITION('solid waste' IN LOWER(division)) > 0" if is_waste else ""
            cur.execute(
                f"""
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.request_count) FILTER (WHERE s.year = %s), 0)::int AS val_old,
                       COALESCE(SUM(s.request_count) FILTER (WHERE s.year = %s), 0)::int AS val_new
                FROM toronto_wards w
                LEFT JOIN civic_311_monthly_summary s ON s.ward_number = w.ward_number {div_filter}
                GROUP BY w.ward_number, w.ward_name
                """,
                (y_old, y_new),
            )
            label = "Solid Waste 311 Requests" if is_waste else "311 Service Requests"
            target_pillar = "waste" if is_waste else "infrastructure"
        else:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(k.*) FILTER (WHERE k.year = %s)::int AS val_old,
                       COUNT(k.*) FILTER (WHERE k.year = %s)::int AS val_new
                FROM toronto_wards w
                LEFT JOIN civic_ksi_collisions k ON k.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                """,
                (y_old, y_new),
            )
            label = "Serious & Fatal Collisions"
            target_pillar = "roads"

        rows = []
        for r in cur.fetchall():
            vo, vn = int(r["val_old"]), int(r["val_new"])
            diff = vn - vo
            pct = round((diff / vo) * 100.0, 1) if vo > 0 else None
            rows.append({
                "ward_number": int(r["ward_number"]),
                "ward_name": str(r["ward_name"]),
                "val_old": vo,
                "val_new": vn,
                "diff": diff,
                "pct": pct,
            })
        rows.sort(key=lambda r: (r["diff"] if asking_drop else -r["diff"], -(r["pct"] or 0.0) if not asking_drop else (r["pct"] or 0.0)))
        top = rows[0]
        change_word = "drop" if asking_drop else "increase"
        return {
            "question": question,
            "intent": "compare_years",
            "headline": f"Biggest Ward {change_word.title()} in {label} ({y_old} → {y_new})",
            "answer": (
                f"Ward {top['ward_number']} ({top['ward_name']}) had the largest {change_word} in {label.lower()} from {y_old} to {y_new}: "
                f"{_fmt_int(top['val_old'])} in {y_old} to {_fmt_int(top['val_new'])} in {y_new} "
                f"({_fmt_delta(top['diff'], top['pct'])})."
            ),
            "highlights": [
                {"label": f"Top Ward ({change_word.title()})", "value": f"Ward {top['ward_number']}", "detail": top["ward_name"]},
                {"label": f"{y_old} Value", "value": _fmt_int(top["val_old"]), "detail": label},
                {"label": f"{y_new} Value", "value": _fmt_int(top["val_new"]), "detail": label},
                {"label": "Change", "value": _fmt_delta(top["diff"], top["pct"]), "detail": f"{y_old} to {y_new}"},
            ],
            "table": {
                "title": f"Top 5 Wards by {change_word.title()} ({y_old} → {y_new})",
                "columns": ["Ward", str(y_old), str(y_new), "Change"],
                "rows": [
                    [
                        f"W{r['ward_number']} · {r['ward_name']}",
                        _fmt_int(r["val_old"]),
                        _fmt_int(r["val_new"]),
                        _fmt_delta(r["diff"], r["pct"]),
                    ]
                    for r in rows[:5]
                ],
            },
            "sources": [f"City of Toronto Open Data ({y_old} & {y_new})"],
            "navigate": {
                "label": f"Compare {y_new} vs {y_old} in Ward {top['ward_number']}",
                "pillar": target_pillar,
                "ward": top["ward_number"],
                "neighbourhood": None,
                "year": y_new,
                "compare_year": y_old,
            },
            "follow_ups": [
                f"Compare {y_new} vs {y_old} citywide",
                f"Summarize Ward {top['ward_number']}",
                "Which ward had the most collisions overall?",
            ],
        }

    # Standard citywide or scoped year-over-year comparison
    cmp_data = get_year_comparison(year_a=y_new, year_b=y_old, ward_number=eff_ward, neighbourhood=eff_nbhd, dsn=dsn)
    metrics = cmp_data.get("metrics") or []
    wanted_pillar = None
    if any(k in q_low for k in ("collision", "road", "crash", "pedestrian", "cyclist", "fatal")):
        wanted_pillar = "roads"
    elif any(k in q_low for k in ("ttc", "transit", "subway", "bus", "streetcar", "ridership", "delay")):
        wanted_pillar = "transit"
    elif "waste" in q_low or "garbage" in q_low:
        wanted_pillar = "waste"
    elif "311" in q_low or "infrastructure" in q_low or "watermain" in q_low:
        wanted_pillar = "infrastructure"
    elif any(k in q_low for k in ("hospital", "er ", "wait", "ems", "paramedic")):
        wanted_pillar = "hospitals"
    elif active_pillar in ("roads", "transit", "waste", "infrastructure", "hospitals"):
        wanted_pillar = active_pillar

    filtered = [m for m in metrics if (wanted_pillar is None or m["pillar"] == wanted_pillar) and m.get("has_both")]
    if not filtered:
        filtered = [m for m in metrics if m.get("has_both")]
    shown = filtered[:6]
    scope_lbl = eff_nbhd or (f"Ward {eff_ward}" if eff_ward else "All Toronto")
    summary_bits = [
        f"{m['label']}: {m['value_b']} ({y_old}) → {m['value_a']} ({y_new}) [{_fmt_delta(m['diff'], m['pct_change'])}]"
        for m in shown[:3]
    ]
    return {
        "question": question,
        "intent": "compare_years",
        "headline": f"{scope_lbl} · Year Comparison: {y_new} vs {y_old}",
        "answer": (
            f"Comparing {y_new} against {y_old} ({scope_lbl}): " + "; ".join(summary_bits) + "."
            if summary_bits
            else f"Published metrics do not overlap between {y_new} and {y_old} for this filter."
        ),
        "highlights": [
            {
                "label": str(m["label"]),
                "value": f"{m['value_a']:,}" if isinstance(m["value_a"], int) else str(m["value_a"]),
                "detail": f"vs {m['value_b']} in {y_old} ({_fmt_delta(m['diff'], m['pct_change'])})",
            }
            for m in shown[:4]
        ],
        "table": {
            "title": f"{scope_lbl}: {y_new} vs {y_old}",
            "columns": ["Metric", str(y_new), str(y_old), "Change"],
            "rows": [
                [
                    str(m["label"]),
                    f"{m['value_a']:,}" if isinstance(m["value_a"], int) else str(m["value_a"]),
                    f"{m['value_b']:,}" if isinstance(m["value_b"], int) else str(m["value_b"]),
                    _fmt_delta(m["diff"], m["pct_change"]),
                ]
                for m in shown
            ],
        },
        "sources": [f"City of Toronto & Ontario Health Public Reporting ({y_old} & {y_new})"],
        "navigate": {
            "label": f"Open {y_new} vs {y_old} Comparison Panel",
            "pillar": wanted_pillar or "overview",
            "ward": None if eff_nbhd else eff_ward,
            "neighbourhood": eff_nbhd,
            "year": y_new,
            "compare_year": y_old,
        },
        "follow_ups": [
            f"Which ward had the biggest drop in collisions from {y_old} to {y_new}?",
            "What are the top TTC delay causes?",
            "Which ward has the most parkland?",
        ],
    }


def _handle_ranking(
    question: str,
    q_low: str,
    cur: Any,
    *,
    years: list[int],
    active_year: int | None,
) -> dict[str, Any]:
    asc = _wants_ascending(q_low)
    order_dir = "ASC" if asc else "DESC"
    use_nbhd = "neighbourhood" in q_low or "neighborhood" in q_low
    yr = years[0] if years else active_year

    # Metric detection for rankings
    if any(k in q_low for k in ("green space", "parkland", "parks", "greenest")):
        if use_nbhd:
            cur.execute(
                f"""
                SELECT n.area_name AS area,
                       ROUND((COALESCE(SUM(g.area_m2), 0) / 10000.0)::numeric, 1)::float AS ha,
                       CASE WHEN n.area_km2 > 0
                            THEN ROUND(((COALESCE(SUM(g.area_m2), 0) / 1000000.0) / n.area_km2 * 100.0)::numeric, 1)::float
                            ELSE 0.0 END AS pct,
                       COUNT(g.space_id)::int AS spaces
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_green_spaces g ON g.neighbourhood_name = n.area_name
                GROUP BY n.area_name, n.area_km2
                ORDER BY {"pct" if ("%" in q_low or "percent" in q_low or "share" in q_low or "coverage" in q_low) else "ha"} {order_dir}
                LIMIT 10
                """
            )
            rows = cur.fetchall()
            top = rows[0]
            return {
                "question": question,
                "intent": "ranking_neighbourhoods",
                "headline": f"Neighbourhood Ranking: Green Space ({'Lowest' if asc else 'Most'})",
                "answer": f"{top['area']} ranks #1 ({'lowest' if asc else 'highest'}) with {top['ha']} ha of parkland ({top['pct']}% of neighbourhood area across {top['spaces']} green spaces).",
                "highlights": [
                    {"label": "#1 Neighbourhood", "value": str(top["area"]), "detail": f"{top['ha']} ha ({top['pct']}%)"},
                    {"label": "Green Spaces", "value": _fmt_int(top["spaces"]), "detail": "Official parks & green spaces"},
                ],
                "table": {
                    "title": "Top 5 Ranked Neighbourhoods by Green Space",
                    "columns": ["Neighbourhood", "Green Space (ha)", "Land Share (%)", "Sites"],
                    "rows": [[str(r["area"]), f"{r['ha']} ha", f"{r['pct']}%", _fmt_int(r["spaces"])] for r in rows[:5]],
                },
                "sources": ["City of Toronto Green Spaces Inventory"],
                "navigate": {"label": f"Inspect {top['area']} in Parks", "pillar": "parks", "ward": None, "neighbourhood": str(top["area"]), "year": None, "compare_year": None},
                "follow_ups": ["Which ward has the most street trees?", "Which ward has the most parkland?"],
            }

        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   ROUND((COALESCE(SUM(g.area_m2), 0) / 10000.0)::numeric, 1)::float AS ha,
                   CASE WHEN w.area_km2 > 0
                        THEN ROUND(((COALESCE(SUM(g.area_m2), 0) / 1000000.0) / w.area_km2 * 100.0)::numeric, 1)::float
                        ELSE 0.0 END AS pct,
                   COUNT(g.space_id)::int AS spaces
            FROM toronto_wards w
            LEFT JOIN civic_green_spaces g ON g.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name, w.area_km2
            ORDER BY {"pct" if ("%" in q_low or "percent" in q_low or "share" in q_low or "coverage" in q_low) else "ha"} {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": f"Ward Ranking: Green Space ({'Lowest' if asc else 'Most'})",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) leads Toronto ({'lowest' if asc else 'highest'}) with {top['ha']} ha of green space ({top['pct']}% land coverage across {top['spaces']} sites).",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Parkland Area", "value": f"{top['ha']} ha", "detail": f"{top['pct']}% of ward area"},
                {"label": "Green Spaces", "value": _fmt_int(top["spaces"]), "detail": "Mapped parks & green spaces"},
            ],
            "table": {
                "title": "Top 5 Toronto Wards by Green Space",
                "columns": ["Ward", "Green Space (ha)", "Land Share (%)", "Sites"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", f"{r['ha']} ha", f"{r['pct']}%", _fmt_int(r["spaces"])] for r in rows[:5]],
            },
            "sources": ["City of Toronto Green Spaces Inventory"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Parks", "pillar": "parks", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Which ward has the most street trees?", "Compare Ward 10 vs Ward 14"],
        }

    if "tree" in q_low:
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   COALESCE(SUM(t.tree_count), 0)::int AS trees,
                   ROUND(AVG(t.avg_dbh_cm)::numeric, 1)::float AS avg_dbh
            FROM toronto_wards w
            LEFT JOIN civic_street_trees_ward_summary t ON t.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name
            ORDER BY trees {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": f"Ward Ranking: Street Trees ({'Fewest' if asc else 'Most'})",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) has {_fmt_int(top['trees'])} inventoried street trees (avg trunk width {top['avg_dbh'] or 0} cm).",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Street Trees", "value": _fmt_int(top["trees"]), "detail": f"Avg trunk width {top['avg_dbh'] or 0} cm"},
            ],
            "table": {
                "title": "Top 5 Toronto Wards by Street Trees",
                "columns": ["Ward", "Street Trees", "Avg Trunk Width"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["trees"]), f"{r['avg_dbh'] or 0} cm"] for r in rows[:5]],
            },
            "sources": ["City of Toronto Street Tree Inventory"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Parks", "pillar": "parks", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Which ward has the most parkland?", "Which neighbourhood has the most green space?"],
        }

    if "cycling" in q_low or "bike" in q_low:
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   ROUND(COALESCE(SUM(c.length_km), 0)::numeric, 1)::float AS km,
                   COUNT(c.*)::int AS segments
            FROM toronto_wards w
            LEFT JOIN civic_cycling_network c ON c.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name
            ORDER BY km {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": f"Ward Ranking: Cycling Network ({'Least' if asc else 'Most'})",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) has {top['km']} km of bikeways across {_fmt_int(top['segments'])} mapped segments.",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Cycling Network", "value": f"{top['km']} km", "detail": f"{_fmt_int(top['segments'])} segments"},
            ],
            "table": {
                "title": "Top 5 Toronto Wards by Cycling Network Length",
                "columns": ["Ward", "Cycling Length", "Segments"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", f"{r['km']} km", _fmt_int(r["segments"])] for r in rows[:5]],
            },
            "sources": ["City of Toronto Cycling Network Open Data"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Roads", "pillar": "roads", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Which ward had the most collisions in 2025?", "What are the busiest corridors?"],
        }

    if "bin" in q_low or "litter" in q_low or "waste" in q_low:
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   COUNT(a.asset_id)::int AS bins
            FROM toronto_wards w
            LEFT JOIN civic_waste_assets a ON a.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name
            ORDER BY bins {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": f"Ward Ranking: Public Litter & Recycling Bins ({'Fewest' if asc else 'Most'})",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) has {_fmt_int(top['bins'])} street and park litter receptacles.",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Waste Receptacles", "value": _fmt_int(top["bins"]), "detail": "Litter bins & street receptacles"},
            ],
            "table": {
                "title": "Top 5 Wards by Public Litter Bins",
                "columns": ["Ward", "Waste Bins"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["bins"])] for r in rows[:5]],
            },
            "sources": ["City of Toronto Solid Waste Assets"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Waste", "pillar": "waste", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Summarize Waste & Collection operations citywide"],
        }

    if "311" in q_low or "service request" in q_low:
        yr_sql = "AND s.year = %s" if yr and 2016 <= yr <= 2026 else "AND s.year >= 2016"
        params: tuple[Any, ...] = (yr,) if (yr and 2016 <= yr <= 2026) else ()
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   COALESCE(SUM(s.request_count), 0)::int AS reqs,
                   COALESCE(SUM(s.request_count) FILTER (WHERE s.status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_reqs
            FROM toronto_wards w
            LEFT JOIN civic_311_monthly_summary s ON s.ward_number = w.ward_number {yr_sql}
            GROUP BY w.ward_number, w.ward_name
            ORDER BY reqs {order_dir}
            LIMIT 10
            """,
            params,
        )
        rows = cur.fetchall()
        top = rows[0]
        yr_lbl = str(yr) if (yr and 2016 <= yr <= 2026) else "2016–2026"
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": f"Ward Ranking: 311 Service Requests ({yr_lbl})",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) recorded {_fmt_int(top['reqs'])} 311 service requests ({_fmt_int(top['open_reqs'])} open) in {yr_lbl}.",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "311 Requests", "value": _fmt_int(top["reqs"]), "detail": f"{_fmt_int(top['open_reqs'])} open · {yr_lbl}"},
            ],
            "table": {
                "title": f"Top 5 Wards by 311 Requests ({yr_lbl})",
                "columns": ["Ward", "Total 311", "Open Requests"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["reqs"]), _fmt_int(r["open_reqs"])] for r in rows[:5]],
            },
            "sources": [f"City of Toronto 311 Service Requests ({yr_lbl})"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Infrastructure", "pillar": "infrastructure", "ward": int(top["ward_number"]), "neighbourhood": None, "year": yr if (yr and 2016 <= yr <= 2026) else None, "compare_year": None},
            "follow_ups": ["What is Toronto's 10-year capital budget?"],
        }

    if "watermain" in q_low:
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name, COUNT(wb.*)::int AS breaks
            FROM toronto_wards w
            LEFT JOIN civic_watermain_breaks wb ON wb.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name
            ORDER BY breaks {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": "Ward Ranking: Historical Watermain Breaks (1990–2016)",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) recorded {_fmt_int(top['breaks'])} historical watermain breaks (1990–2016 archive).",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Watermain Breaks", "value": _fmt_int(top["breaks"]), "detail": "1990–2016 archive"},
            ],
            "table": {
                "title": "Top 5 Wards by Watermain Breaks",
                "columns": ["Ward", "Watermain Breaks"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["breaks"])] for r in rows[:5]],
            },
            "sources": ["City of Toronto Watermain Breaks Archive (1990–2016)"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Infrastructure", "pillar": "infrastructure", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Which ward has the most 311 requests?"],
        }

    if "hospital" in q_low or "health" in q_low or "ambulance" in q_low:
        cur.execute(
            f"""
            SELECT w.ward_number, w.ward_name,
                   COUNT(h.facility_id)::int AS total,
                   COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'hospital')::int AS hospitals,
                   COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'ambulance_station')::int AS stations
            FROM toronto_wards w
            LEFT JOIN civic_health_facilities h ON h.ward_number = w.ward_number
            GROUP BY w.ward_number, w.ward_name
            ORDER BY {"hospitals" if "hospital" in q_low else ("stations" if "ambulance" in q_low else "total")} {order_dir}, total {order_dir}
            LIMIT 10
            """
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_wards",
            "headline": "Ward Ranking: Health Facilities & Hospitals",
            "answer": f"Ward {top['ward_number']} ({top['ward_name']}) has {top['total']} health facilities ({top['hospitals']} hospital sites and {top['stations']} ambulance stations).",
            "highlights": [
                {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                {"label": "Health Facilities", "value": _fmt_int(top["total"]), "detail": f"{top['hospitals']} hospitals · {top['stations']} EMS"},
            ],
            "table": {
                "title": "Top 5 Wards by Health Facilities",
                "columns": ["Ward", "Total Facilities", "Hospitals", "EMS Stations"],
                "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["total"]), _fmt_int(r["hospitals"]), _fmt_int(r["stations"])] for r in rows[:5]],
            },
            "sources": ["Ontario Ministry of Health & Toronto Paramedic Services"],
            "navigate": {"label": f"Inspect Ward {top['ward_number']} in Hospitals", "pillar": "hospitals", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["Which hospital has the shortest ER wait time?"],
        }

    if any(k in q_low for k in ("crime", "safety", "assault", "auto theft", "robbery", "break and enter", "safest")):
        cur.execute("SELECT to_regclass('public.civic_safety_neighbourhood_annual') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            yr_cond = "AND s.year = %s" if yr and 2016 <= yr <= 2026 else "AND s.year >= 2016"
            yr_lbl = str(yr) if (yr and 2016 <= yr <= 2026) else "2016–present"
            s_params: tuple[Any, ...] = (yr,) if (yr and 2016 <= yr <= 2026) else ()
            if use_nbhd:
                cur.execute(
                    f"""
                    SELECT n.area_name AS area,
                           COALESCE(SUM(s.incident_count), 0)::int AS total
                    FROM toronto_neighbourhoods n
                    LEFT JOIN civic_safety_neighbourhood_annual s ON s.neighbourhood_name = n.area_name {yr_cond}
                    GROUP BY n.area_name ORDER BY total {order_dir} LIMIT 10
                    """,
                    s_params,
                )
                rows = cur.fetchall()
                top = rows[0]
                return {
                    "question": question,
                    "intent": "ranking_neighbourhoods",
                    "headline": f"Neighbourhood Ranking: Major Crime Indicators ({yr_lbl})",
                    "answer": f"{top['area']} recorded {_fmt_int(top['total'])} major crime incidents ({yr_lbl}).",
                    "highlights": [
                        {"label": "#1 Neighbourhood", "value": str(top["area"]), "detail": yr_lbl},
                        {"label": "Major Crime Incidents", "value": _fmt_int(top["total"]), "detail": "TPS 5 core categories"},
                    ],
                    "table": {
                        "title": f"Top 5 Neighbourhoods ({yr_lbl})",
                        "columns": ["Neighbourhood", "Major Crime Incidents"],
                        "rows": [[str(r["area"]), _fmt_int(r["total"])] for r in rows[:5]],
                    },
                    "sources": [f"Toronto Police Service Major Crime Indicators ({yr_lbl})"],
                    "navigate": {"label": f"Inspect {top['area']} in Safety", "pillar": "safety", "ward": None, "neighbourhood": str(top["area"]), "year": yr if (yr and 2016 <= yr <= 2026) else None, "compare_year": None},
                    "follow_ups": ["Summarize Public Safety trends citywide", "Compare Ward 10 vs Ward 14"],
                }

            cur.execute(
                f"""
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.incident_count), 0)::int AS total
                FROM toronto_wards w
                LEFT JOIN civic_safety_neighbourhood_annual s ON s.ward_number = w.ward_number {yr_cond}
                GROUP BY w.ward_number, w.ward_name ORDER BY total {order_dir} LIMIT 10
                """,
                s_params,
            )
            rows = cur.fetchall()
            top = rows[0]
            return {
                "question": question,
                "intent": "ranking_wards",
                "headline": f"Ward Ranking: Major Crime Indicators ({yr_lbl})",
                "answer": f"Ward {top['ward_number']} ({top['ward_name']}) recorded {_fmt_int(top['total'])} major crime incidents ({yr_lbl}).",
                "highlights": [
                    {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                    {"label": "Major Crime Incidents", "value": _fmt_int(top["total"]), "detail": yr_lbl},
                ],
                "table": {
                    "title": f"Top 5 Wards by Major Crime ({yr_lbl})",
                    "columns": ["Ward", "Major Crime Incidents"],
                    "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["total"])] for r in rows[:5]],
                },
                "sources": [f"Toronto Police Service Major Crime Indicators ({yr_lbl})"],
                "navigate": {"label": f"Inspect Ward {top['ward_number']} in Safety", "pillar": "safety", "ward": int(top["ward_number"]), "neighbourhood": None, "year": yr if (yr and 2016 <= yr <= 2026) else None, "compare_year": None},
                "follow_ups": ["Summarize Public Safety trends citywide", "Which ward has the most affordable housing?"],
            }

    if any(k in q_low for k in ("housing", "affordable", "shelter", "homeless", "rgi")):
        cur.execute("SELECT to_regclass('public.civic_affordable_housing_pipeline') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            cur.execute(
                f"""
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(p.affordable_homes), 0)::int AS homes,
                       COUNT(p.project_id)::int AS projects
                FROM toronto_wards w
                LEFT JOIN civic_affordable_housing_pipeline p ON p.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name ORDER BY homes {order_dir} LIMIT 10
                """
            )
            rows = cur.fetchall()
            top = rows[0]
            return {
                "question": question,
                "intent": "ranking_wards",
                "headline": "Ward Ranking: Affordable Housing Pipeline",
                "answer": f"Ward {top['ward_number']} ({top['ward_name']}) has {_fmt_int(top['homes'])} approved/completed affordable homes across {top['projects']} pipeline projects.",
                "highlights": [
                    {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
                    {"label": "Affordable Homes", "value": _fmt_int(top["homes"]), "detail": f"{top['projects']} pipeline projects"},
                ],
                "table": {
                    "title": "Top 5 Wards by Affordable Housing Pipeline",
                    "columns": ["Ward", "Affordable Homes", "Projects"],
                    "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["homes"]), _fmt_int(r["projects"])] for r in rows[:5]],
                },
                "sources": ["City of Toronto Affordable Housing Pipeline"],
                "navigate": {"label": f"Inspect Ward {top['ward_number']} in Housing", "pillar": "housing", "ward": int(top["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
                "follow_ups": ["Summarize Toronto shelter flow and housing pipeline"],
            }

    # Default ranking: Collisions (Ward or Neighbourhood, optional single year)
    yr_cond = "AND k.year = %s" if yr and 2016 <= yr <= 2026 else "AND k.year >= 2016"
    yr_lbl = str(yr) if (yr and 2016 <= yr <= 2026) else "2016–present"
    c_params: tuple[Any, ...] = (yr,) if (yr and 2016 <= yr <= 2026) else ()

    if use_nbhd:
        cur.execute(
            f"""
            SELECT n.area_name AS area,
                   COUNT(k.*)::int AS total,
                   COUNT(k.*) FILTER (WHERE LEFT(LOWER(k.acclass), 5) = 'fatal')::int AS fatal
            FROM toronto_neighbourhoods n
            LEFT JOIN civic_ksi_collisions k ON k.neighbourhood_name = n.area_name {yr_cond}
            GROUP BY n.area_name
            ORDER BY total {order_dir}
            LIMIT 10
            """,
            c_params,
        )
        rows = cur.fetchall()
        top = rows[0]
        return {
            "question": question,
            "intent": "ranking_neighbourhoods",
            "headline": f"Neighbourhood Ranking: Serious & Fatal Collisions ({yr_lbl})",
            "answer": f"{top['area']} recorded {_fmt_int(top['total'])} serious/fatal collisions ({_fmt_int(top['fatal'])} fatal) in {yr_lbl}.",
            "highlights": [
                {"label": "#1 Neighbourhood", "value": str(top["area"]), "detail": yr_lbl},
                {"label": "Serious & Fatal Collisions", "value": _fmt_int(top["total"]), "detail": f"{_fmt_int(top['fatal'])} fatal"},
            ],
            "table": {
                "title": f"Top 5 Neighbourhoods ({yr_lbl})",
                "columns": ["Neighbourhood", "Serious & Fatal", "Fatal"],
                "rows": [[str(r["area"]), _fmt_int(r["total"]), _fmt_int(r["fatal"])] for r in rows[:5]],
            },
            "sources": [f"Toronto Police Service Serious & Fatal Collisions ({yr_lbl})"],
            "navigate": {"label": f"Inspect {top['area']} in Roads", "pillar": "roads", "ward": None, "neighbourhood": str(top["area"]), "year": yr if (yr and 2016 <= yr <= 2026) else None, "compare_year": None},
            "follow_ups": ["Which ward had the biggest drop in collisions from 2023 to 2024?"],
        }

    cur.execute(
        f"""
        SELECT w.ward_number, w.ward_name,
               COUNT(k.*)::int AS total,
               COUNT(k.*) FILTER (WHERE LEFT(LOWER(k.acclass), 5) = 'fatal')::int AS fatal,
               COUNT(k.*) FILTER (WHERE k.involved_pedestrian)::int AS ped,
               COUNT(k.*) FILTER (WHERE k.involved_cyclist)::int AS cyc
        FROM toronto_wards w
        LEFT JOIN civic_ksi_collisions k ON k.ward_number = w.ward_number {yr_cond}
        GROUP BY w.ward_number, w.ward_name
        ORDER BY total {order_dir}
        LIMIT 10
        """,
        c_params,
    )
    rows = cur.fetchall()
    top = rows[0]
    return {
        "question": question,
        "intent": "ranking_wards",
        "headline": f"Ward Ranking: Serious & Fatal Collisions ({yr_lbl})",
        "answer": f"Ward {top['ward_number']} ({top['ward_name']}) recorded {_fmt_int(top['total'])} serious/fatal collisions ({_fmt_int(top['fatal'])} fatal, {_fmt_int(top['ped'])} pedestrian, {_fmt_int(top['cyc'])} cyclist) in {yr_lbl}.",
        "highlights": [
            {"label": "#1 Ward", "value": f"Ward {top['ward_number']}", "detail": str(top["ward_name"])},
            {"label": "Serious & Fatal", "value": _fmt_int(top["total"]), "detail": f"{_fmt_int(top['fatal'])} fatal · {yr_lbl}"},
            {"label": "Pedestrians / Cyclists", "value": f"{_fmt_int(top['ped'])} / {_fmt_int(top['cyc'])}", "detail": "Involved road users"},
        ],
        "table": {
            "title": f"Top 5 Wards by Collisions ({yr_lbl})",
            "columns": ["Ward", "Serious & Fatal", "Fatal", "Pedestrians"],
            "rows": [[f"W{r['ward_number']} · {r['ward_name']}", _fmt_int(r["total"]), _fmt_int(r["fatal"]), _fmt_int(r["ped"])] for r in rows[:5]],
        },
        "sources": [f"Toronto Police Service Serious & Fatal Collisions ({yr_lbl})"],
        "navigate": {"label": f"Inspect Ward {top['ward_number']} in Roads", "pillar": "roads", "ward": int(top["ward_number"]), "neighbourhood": None, "year": yr if (yr and 2016 <= yr <= 2026) else None, "compare_year": None},
        "follow_ups": ["Which ward had the biggest drop in collisions from 2023 to 2024?", "Which ward has the longest cycling network?"],
    }


def _handle_area_profile(
    question: str,
    cur: Any,
    *,
    matched_wards: list[dict[str, Any]],
    matched_nbhds: list[dict[str, Any]],
) -> dict[str, Any]:
    if matched_nbhds:
        nb = matched_nbhds[0]
        row = _fetch_neighbourhood_scorecard_row(cur, nb["area_name"], nb.get("ward_number"))
        nm = str(row["area_name"])
        return {
            "question": question,
            "intent": "area_profile",
            "headline": f"Neighbourhood Profile: {nm}",
            "answer": (
                f"{nm} ({row['area_km2']} km², Ward {row.get('containing_ward') or '—'}) has {_fmt_int(row['ksi_total'])} serious/fatal collisions (2016+), "
                f"{_fmt_float(row['cycling_km'], 1, ' km')} of bikeways, {_fmt_int(row['waste_bins'])} public litter bins, "
                f"{row['parkland_ha']} ha ({row['parkland_pct']}%) of green space, and {_fmt_int(row['health_facilities'])} health facilities."
            ),
            "highlights": [
                {"label": "Serious Collisions", "value": _fmt_int(row["ksi_total"]), "detail": f"{_fmt_int(row['ksi_fatal'])} fatal (2016+)"},
                {"label": "Cycling Network", "value": _fmt_float(row["cycling_km"], 1, " km"), "detail": "Mapped bikeways"},
                {"label": "Green Space", "value": f"{row['parkland_pct']}%", "detail": f"{row['parkland_ha']} ha"},
                {"label": "Public Litter Bins", "value": _fmt_int(row["waste_bins"]), "detail": "Park & street bins"},
            ],
            "table": {
                "title": f"{nm} Civic Snapshot",
                "columns": ["Pillar", "Verified Metric", "Notes"],
                "rows": [
                    ["Roads", f"{_fmt_int(row['ksi_total'])} collisions", f"{_fmt_int(row['ksi_fatal'])} fatal · {_fmt_float(row['cycling_km'], 1, ' km')} cycling"],
                    ["Waste", f"{_fmt_int(row['waste_bins'])} litter bins", "Exact neighbourhood inventory"],
                    ["Infrastructure", f"{_fmt_int(row['watermain_breaks'])} breaks · {_fmt_int(row['bridges'])} bridges", f"Ward {row.get('containing_ward') or '—'} 311 total: {_fmt_int(row.get('ward_requests_311'))}"],
                    ["Hospitals & Health", f"{_fmt_int(row['health_facilities'])} facilities", f"{_fmt_int(row['hospitals'])} hospital sites"],
                    ["Parks", f"{row['parkland_ha']} ha ({row['parkland_pct']}%)", f"{_fmt_int(row['park_facilities'])} park facilities"],
                ],
            },
            "sources": ["City of Toronto Open Data (Exact Neighbourhood Counts)", "Ontario Ministry of Health"],
            "navigate": {"label": f"Open {nm} in Overview", "pillar": "overview", "ward": None, "neighbourhood": nm, "year": None, "compare_year": None},
            "follow_ups": [f"Compare {nm} vs Downtown Yonge East", "Which neighbourhood has the most green space?"],
        }

    wm = matched_wards[0]
    row = _fetch_ward_scorecard_row(cur, int(wm["ward_number"]))
    avg = _fetch_citywide_ward_averages(cur)
    lbl = f"Ward {row['ward_number']}: {row['ward_name']}"
    return {
        "question": question,
        "intent": "area_profile",
        "headline": f"Ward Profile: {lbl}",
        "answer": (
            f"{lbl} ({row['area_km2']} km²) recorded {_fmt_int(row['ksi_total'])} collisions (Toronto ward avg {avg['ksi_total']}), "
            f"{_fmt_int(row['requests_311'])} 311 requests (avg {avg['requests_311']}), {_fmt_float(row['cycling_km'], 1, ' km')} cycling routes, "
            f"{row['parkland_ha']} ha ({row['parkland_pct']}%) green space, and {_fmt_int(row['street_trees'])} street trees."
        ),
        "highlights": [
            {"label": "Serious Collisions", "value": _fmt_int(row["ksi_total"]), "detail": f"Ward avg: {avg['ksi_total']}"},
            {"label": "311 Requests", "value": _fmt_int(row["requests_311"]), "detail": f"Ward avg: {avg['requests_311']}"},
            {"label": "Green Space", "value": f"{row['parkland_pct']}%", "detail": f"{row['parkland_ha']} ha (avg {avg['parkland_ha']} ha)"},
            {"label": "Street Trees", "value": _fmt_int(row["street_trees"]), "detail": f"Ward avg: {avg['street_trees']}"},
        ],
        "table": {
            "title": f"Ward {row['ward_number']} vs Toronto 25-Ward Average",
            "columns": ["Metric", f"Ward {row['ward_number']}", "Toronto Ward Avg"],
            "rows": [
                ["Serious & Fatal Collisions (2016+)", _fmt_int(row["ksi_total"]), str(avg["ksi_total"])],
                ["Cycling Network", _fmt_float(row["cycling_km"], 1, " km"), f"{avg['cycling_km']} km"],
                ["Public Litter Bins", _fmt_int(row["waste_bins"]), str(avg["waste_bins"])],
                ["311 Service Requests (2016+)", _fmt_int(row["requests_311"]), str(avg["requests_311"])],
                ["Watermain Breaks (1990–2016)", _fmt_int(row["watermain_breaks"]), str(avg["watermain_breaks"])],
                ["Health Facilities", _fmt_int(row["health_facilities"]), str(avg["health_facilities"])],
                ["Green Space (ha)", f"{row['parkland_ha']} ha", f"{avg['parkland_ha']} ha"],
                ["Street Trees", _fmt_int(row["street_trees"]), str(avg["street_trees"])],
            ],
        },
        "sources": ["City of Toronto Open Data", "Ontario Ministry of Health"],
        "navigate": {"label": f"Open Ward {row['ward_number']} in Overview", "pillar": "overview", "ward": int(row["ward_number"]), "neighbourhood": None, "year": None, "compare_year": None},
        "follow_ups": [f"Compare Ward {row['ward_number']} vs Ward 14", "Which hospital has the shortest ER wait time?"],
    }


def _handle_pillar_summary(
    question: str,
    q_low: str,
    cur: Any,
    *,
    years: list[int],
    eff_ward: int | None,
    eff_nbhd: str | None,
    active_year: int | None,
    active_pillar: str | None,
    dsn: str | None,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
) -> dict[str, Any]:
    yr = years[0] if years else active_year
    yr_filter = yr if (yr and 2016 <= yr <= 2026) else None
    live = _live_ops_snapshot()

    # Climate, Air Quality, Heat & Storm summary (Canada-wide ECCC + Toronto Beaches)
    if any(k in q_low for k in ("climate", "weather", "temperature", "heat", "aqhi", "air quality", "smoke", "beach", "e. coli", "ecoli", "flood", "rain", "storm", "river")) or active_pillar == "climate":
        cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            jur = resolve_jurisdiction(jurisdiction_id)
            jid = jur["jurisdiction_id"]
            yc = "AND year = %s" if yr_filter else ""
            params: list[Any] = [jid]
            if yr_filter:
                params.append(yr_filter)
            cur.execute(
                f"""
                SELECT MAX(station_name) AS station_name,
                       ROUND(AVG(mean_temp_c)::numeric, 2)::float AS mean_temp_c,
                       COALESCE(SUM(extreme_heat_days), 0)::int AS heat_days,
                       COALESCE(SUM(extreme_cold_days), 0)::int AS cold_days,
                       COALESCE(SUM(heavy_rain_days), 0)::int AS rain_days,
                       ROUND(COALESCE(SUM(total_precip_mm), 0)::numeric, 1)::float AS precip_mm
                FROM civic_climate_monthly
                WHERE jurisdiction_id = %s {yc}
                """,
                params,
            )
            cl = cur.fetchone() or {}
            cur.execute(
                "SELECT location_name, aqhi_value, risk_level FROM civic_aqhi_latest WHERE jurisdiction_id = %s ORDER BY aqhi_value DESC LIMIT 1",
                (jid,),
            )
            aq = cur.fetchone()
            cur.execute(
                """
                SELECT j.name, j.province_code,
                       COALESCE(SUM(c.extreme_heat_days), 0)::int AS heat_days,
                       COALESCE(SUM(c.heavy_rain_days), 0)::int AS rain_days,
                       ROUND(AVG(c.mean_temp_c)::numeric, 1)::float AS mean_temp_c
                FROM civic_jurisdictions j
                JOIN civic_climate_monthly c ON c.jurisdiction_id = j.jurisdiction_id
                WHERE c.year = COALESCE(%s::int, (SELECT MAX(year) - 1 FROM civic_climate_monthly))
                GROUP BY j.jurisdiction_id, j.name, j.province_code
                ORDER BY heat_days DESC, j.name
                LIMIT 6
                """,
                (yr_filter,),
            )
            bench = cur.fetchall()
            yr_lbl = str(yr_filter) if yr_filter else "2016–present"
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": f"{jur['name']} Climate, Air Quality & Extremes ({yr_lbl})",
                "answer": (
                    f"At ECCC station {cl.get('station_name') or jur['name']} ({yr_lbl}), mean temperature was "
                    f"{_fmt_float(cl.get('mean_temp_c'), 1, '°C')} with {_fmt_int(cl.get('heat_days'))} extreme heat days (≥30°C) "
                    f"and {_fmt_int(cl.get('rain_days'))} heavy storm days (≥25 mm). "
                    + (
                        f"Live AQHI at {aq['location_name']} is {aq['aqhi_value']} ({aq['risk_level']})."
                        if aq
                        else ""
                    )
                ),
                "highlights": [
                    {"label": "Mean Temp", "value": _fmt_float(cl.get("mean_temp_c"), 1, "°C"), "detail": str(cl.get("station_name") or jur["name"])},
                    {"label": "Heat Days (≥30°C)", "value": _fmt_int(cl.get("heat_days")), "detail": yr_lbl},
                    {"label": "Storm Days (≥25mm)", "value": _fmt_int(cl.get("rain_days")), "detail": _fmt_float(cl.get("precip_mm"), 0, " mm precip")},
                    {"label": "Live AQHI", "value": f"{aq['aqhi_value']} ({aq['risk_level'].replace(' Risk', '')})" if aq else "—", "detail": aq["location_name"] if aq else "ECCC real-time"},
                ],
                "table": {
                    "title": "Cross-Canada City Climate Snapshot",
                    "columns": ["City", "Mean Temp", "Heat Days (≥30°C)", "Storm Days (≥25mm)"],
                    "rows": [
                        [f"{b['name']}, {b['province_code']}", _fmt_float(b["mean_temp_c"], 1, "°C"), _fmt_int(b["heat_days"]), _fmt_int(b["rain_days"])]
                        for b in bench
                    ],
                } if bench else None,
                "sources": ["Environment and Climate Change Canada (MSC GeoMet)", "Toronto Public Health Beaches"],
                "navigate": {"label": "Open Climate View", "pillar": "climate", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Compare Toronto vs Vancouver and Calgary climate", "What is the live air quality in Toronto?"],
            }

    # Renters, RentSafeTO, Short-Term Rentals & Main Street DineSafe summary
    if any(k in q_low for k in ("rentsafe", "renter", "apartment", "short-term", "short term", "airbnb", "str ", "dinesafe", "restaurant", "main street")) or active_pillar == "renters":
        cur.execute("SELECT to_regclass('public.civic_rentsafe_buildings') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            w_filter = "AND ward_number = %s" if eff_ward is not None else ""
            w_params: tuple[Any, ...] = (eff_ward,) if eff_ward is not None else ()
            cur.execute(
                f"""
                SELECT COUNT(*)::int AS bldgs,
                       ROUND(AVG(current_score)::numeric, 1)::float AS avg_score,
                       COUNT(*) FILTER (WHERE current_score < 65)::int AS below_65
                FROM civic_rentsafe_buildings
                WHERE jurisdiction_id = 'ca-on-toronto' {w_filter}
                """,
                w_params,
            )
            rs = cur.fetchone() or {}
            cur.execute(
                f"SELECT COALESCE(SUM(active_count), 0)::int AS strs FROM civic_str_ward_summary WHERE jurisdiction_id = 'ca-on-toronto' {w_filter}",
                w_params,
            )
            strs = int((cur.fetchone() or {}).get("strs") or 0)
            cur.execute(
                f"""
                SELECT COALESCE(SUM(inspection_count), 0)::int AS tot,
                       COALESCE(SUM(CASE WHEN status = 'Pass' THEN inspection_count ELSE 0 END), 0)::int AS pas,
                       COALESCE(SUM(CASE WHEN status ILIKE '%%Conditional%%' OR status ILIKE '%%Closed%%' THEN inspection_count ELSE 0 END), 0)::int AS issues
                FROM civic_dinesafe_ward_summary
                WHERE jurisdiction_id = 'ca-on-toronto' {w_filter}
                """,
                w_params,
            )
            ds = cur.fetchone() or {}
            ds_rate = round((int(ds.get("pas") or 0) / max(int(ds.get("tot") or 0), 1)) * 100.0, 1) if ds.get("tot") else None
            scope_lbl = f"Ward {eff_ward}" if eff_ward is not None else "All Toronto"
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": f"RentSafeTO, Short-Term Rentals & Main Street ({scope_lbl})",
                "answer": (
                    f"Across {scope_lbl}, {_fmt_int(rs.get('bldgs'))} evaluated apartment buildings average "
                    f"{_fmt_float(rs.get('avg_score'), 1, '%')} on RentSafeTO ({_fmt_int(rs.get('below_65'))} score below 65%). "
                    f"There are {_fmt_int(strs)} active registered short-term rentals, and DineSafe recorded a "
                    f"{_fmt_float(ds_rate, 1, '%')} pass rate across {_fmt_int(ds.get('tot'))} food inspections."
                ),
                "highlights": [
                    {"label": "Avg RentSafeTO", "value": _fmt_float(rs.get("avg_score"), 1, "%"), "detail": f"{_fmt_int(rs.get('bldgs'))} buildings"},
                    {"label": "Below 65% Score", "value": _fmt_int(rs.get("below_65")), "detail": "Needs audit attention"},
                    {"label": "Active STRs", "value": _fmt_int(strs), "detail": "Registered operators"},
                    {"label": "DineSafe Pass Rate", "value": _fmt_float(ds_rate, 1, "%"), "detail": f"{_fmt_int(ds.get('issues'))} conditional/closed"},
                ],
                "table": None,
                "sources": ["City of Toronto RentSafeTO", "Short-Term Rentals Registry", "Toronto Public Health DineSafe"],
                "navigate": {"label": "Open Renters & Main St", "pillar": "renters", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Which apartment buildings scored below 65%?", "How many short-term rentals are active in Ward 10?"],
            }

    # City Finances (Operating Budget + 10-Year Capital Plan)
    if any(k in q_low for k in ("operating budget", "city budget", "tax-supported", "tax supported", "finances", "spending", "revenue")) or active_pillar == "finances":
        cur.execute("SELECT to_regclass('public.civic_operating_budget') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            yr_sql = "WHERE year = %s" if yr_filter else "WHERE year = (SELECT MAX(year) FROM civic_operating_budget)"
            params = (yr_filter,) if yr_filter else ()
            cur.execute(
                f"""
                SELECT MAX(year)::int AS yr,
                       COALESCE(SUM(CASE WHEN category_type = 'Expense' THEN amount_cad ELSE 0 END), 0)::float AS exp_cad,
                       COALESCE(SUM(CASE WHEN category_type = 'Revenue' THEN ABS(amount_cad) ELSE 0 END), 0)::float AS rev_cad
                FROM civic_operating_budget {yr_sql}
                """,
                params,
            )
            tot = cur.fetchone() or {}
            f_yr = tot.get("yr") or 2026
            exp_b = float(tot.get("exp_cad") or 0.0) / 1e9
            rev_b = float(tot.get("rev_cad") or 0.0) / 1e9
            cur.execute(
                """
                SELECT program, ROUND((SUM(CASE WHEN category_type = 'Expense' THEN amount_cad ELSE 0 END) / 1e6)::numeric, 1)::float AS exp_m
                FROM civic_operating_budget WHERE year = %s
                GROUP BY program ORDER BY exp_m DESC LIMIT 5
                """,
                (f_yr,),
            )
            progs = cur.fetchall()
            top_p = progs[0] if progs else None
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": f"Toronto Approved Operating Budget ({f_yr})",
                "answer": (
                    f"Toronto's {f_yr} approved gross operating budget totals ${exp_b:.2f}B "
                    f"(${rev_b:.2f}B total revenues across property taxes, subsidies, and user fees)"
                    + (f", led by {top_p['program']} (${top_p['exp_m']:,.1f}M)." if top_p else ".")
                ),
                "highlights": [
                    {"label": "Gross Operating", "value": f"${exp_b:.2f}B", "detail": f"{f_yr} Approved"},
                    {"label": "Total Revenues", "value": f"${rev_b:.2f}B", "detail": "Taxes, subsidies & fees"},
                    *[{"label": str(p["program"])[:26], "value": f"${p['exp_m']:,.0f}M", "detail": f"{f_yr} gross"} for p in progs[:2]],
                ],
                "table": {
                    "title": f"Top 5 Operating Programs ({f_yr})",
                    "columns": ["Program", "Gross Expenditure ($M)"],
                    "rows": [[str(p["program"]), f"${p['exp_m']:,.1f}M"] for p in progs],
                },
                "sources": ["City of Toronto Approved Operating Budget"],
                "navigate": {"label": "Open Finances View", "pillar": "finances", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": f_yr, "compare_year": None},
                "follow_ups": ["What is Toronto's 10-year capital budget?", "Summarize Council voting attendance"],
            }

    # Childcare, CWELCC, Schools & Public Libraries
    if any(k in q_low for k in ("childcare", "child care", "daycare", "cwelcc", "$10", "school", "library", "libraries", "tpl", "education")) or active_pillar == "education":
        cur.execute("SELECT to_regclass('public.civic_childcare_centres') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            w_clause = "WHERE ward_number = %s" if eff_ward is not None else ""
            w_params: tuple[Any, ...] = (eff_ward,) if eff_ward is not None else ()
            cur.execute(
                f"""
                SELECT COUNT(*)::int AS centres,
                       COALESCE(SUM(totspace), 0)::int AS spaces,
                       COUNT(*) FILTER (WHERE cwelcc_flag)::int AS cwelcc_centres
                FROM civic_childcare_centres {w_clause}
                """,
                w_params,
            )
            cc = cur.fetchone() or {}
            cur.execute(f"SELECT COUNT(*)::int AS schools FROM civic_schools {w_clause}", w_params)
            sch = int((cur.fetchone() or {}).get("schools") or 0)
            cur.execute(f"SELECT COUNT(*)::int AS branches FROM civic_library_branches {w_clause}", w_params)
            lib = int((cur.fetchone() or {}).get("branches") or 0)
            c_pct = round((int(cc.get("cwelcc_centres") or 0) / max(int(cc.get("centres") or 0), 1)) * 100.0, 1)
            scope_lbl = f"Ward {eff_ward}" if eff_ward is not None else "All Toronto"
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": f"Childcare, Schools & Libraries ({scope_lbl})",
                "answer": (
                    f"Across {scope_lbl}, Toronto has {_fmt_int(cc.get('spaces'))} licensed childcare spaces across "
                    f"{_fmt_int(cc.get('centres'))} centres ({c_pct:.1f}% enrolled in CWELCC $10/day), "
                    f"{_fmt_int(sch)} schools, and {_fmt_int(lib)} Toronto Public Library branches."
                ),
                "highlights": [
                    {"label": "Childcare Spaces", "value": _fmt_int(cc.get("spaces")), "detail": f"{_fmt_int(cc.get('centres'))} centres"},
                    {"label": "CWELCC ($10/day)", "value": f"{c_pct:.1f}%", "detail": f"{_fmt_int(cc.get('cwelcc_centres'))} enrolled"},
                    {"label": "Schools", "value": _fmt_int(sch), "detail": "All school boards & private"},
                    {"label": "TPL Branches", "value": _fmt_int(lib), "detail": "Public library network"},
                ],
                "table": None,
                "sources": ["City of Toronto Children's Services", "School Locations", "Toronto Public Library"],
                "navigate": {"label": "Open Childcare & Libraries", "pillar": "education", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Summarize Toronto operating budget", "Which ward has the most parkland?"],
            }

    # Governance (City Council Voting Records & Lobbyist Registry)
    if any(k in q_low for k in ("council", "voting", "vote", "councillor", "lobbyist", "lobbying", "governance")) or active_pillar == "governance":
        cur.execute("SELECT to_regclass('public.civic_council_votes_annual') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            cur.execute(
                """
                SELECT COALESCE(SUM(total_motions), 0)::int AS motions,
                       COALESCE(SUM(total_ballots), 0)::int AS ballots,
                       COALESCE(SUM(yes_ballots + no_ballots), 0)::int AS present
                FROM civic_council_votes_annual
                """
            )
            cv = cur.fetchone() or {}
            att = round((int(cv.get("present") or 0) / max(int(cv.get("ballots") or 0), 1)) * 100.0, 1)
            cur.execute(
                "SELECT subject_category, communication_count FROM civic_lobbyist_subjects ORDER BY communication_count DESC LIMIT 5"
            )
            subjs = cur.fetchall()
            top_s = subjs[0] if subjs else None
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": "Toronto City Council Voting & Lobbyist Registry",
                "answer": (
                    f"Since 2018, Toronto City Council recorded {_fmt_int(cv.get('motions'))} roll-call motions "
                    f"({_fmt_int(cv.get('ballots'))} member ballots, {att:.1f}% attendance). "
                    + (
                        f"The most-lobbied subject matter in the Lobbyist Registry is {top_s['subject_category']} ({_fmt_int(top_s['communication_count'])} logged communications)."
                        if top_s
                        else ""
                    )
                ),
                "highlights": [
                    {"label": "Roll-Call Motions", "value": _fmt_int(cv.get("motions")), "detail": "2018–present"},
                    {"label": "Vote Attendance", "value": f"{att:.1f}%", "detail": f"{_fmt_int(cv.get('ballots'))} total ballots"},
                    *[{"label": str(s["subject_category"])[:24], "value": _fmt_int(s["communication_count"]), "detail": "Lobbyist comms"} for s in subjs[:2]],
                ],
                "table": {
                    "title": "Top 5 Lobbied Subject Matters",
                    "columns": ["Subject Category", "Logged Communications"],
                    "rows": [[str(s["subject_category"]), _fmt_int(s["communication_count"])] for s in subjs],
                } if subjs else None,
                "sources": ["City Clerk's Council Voting Record", "Toronto Lobbyist Registrar"],
                "navigate": {"label": "Open Governance View", "pillar": "governance", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Summarize Toronto operating budget", "Compare Ward 10 vs Ward 14"],
            }

    # Live operations summary
    if any(k in q_low for k in ("live", "right now", "bikeshare", "bike share", "closure", "traffic camera")):
        rr = live.get("road_restrictions") or {}
        ttc = live.get("ttc") or {}
        bs = live.get("bikeshare") or {}
        tc = live.get("traffic_cameras") or {}
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": "Live Toronto Operations Snapshot",
            "answer": (
                f"Currently active across Toronto: {_fmt_int(rr.get('active_total'))} road restrictions ({_fmt_int(rr.get('high_impact'))} high impact), "
                f"{_fmt_int(ttc.get('active_vehicles'))} live TTC surface vehicles ({_fmt_int(ttc.get('active_alerts'))} service alerts), "
                f"{_fmt_int(bs.get('bikes_available'))} Bike Share bikes available across {_fmt_int(bs.get('stations_total'))} stations, "
                f"and {_fmt_int(tc.get('total'))} live traffic monitoring cameras."
            ),
            "highlights": [
                {"label": "Road Closures", "value": _fmt_int(rr.get("active_total")), "detail": f"{_fmt_int(rr.get('high_impact'))} high impact"},
                {"label": "TTC Live Vehicles", "value": _fmt_int(ttc.get("active_vehicles")), "detail": f"{_fmt_int(ttc.get('active_alerts'))} alerts"},
                {"label": "Bike Share Bikes", "value": _fmt_int(bs.get("bikes_available")), "detail": f"{_fmt_int(bs.get('ebikes_available'))} e-bikes"},
                {"label": "Traffic Cameras", "value": _fmt_int(tc.get("total")), "detail": "Live monitoring feeds"},
            ],
            "table": None,
            "sources": ["City of Toronto Live Feeds", "TTC Live Feed", "Bike Share Toronto Live"],
            "navigate": {"label": "Open Overview", "pillar": "overview", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": ["What are the top TTC delay causes?", "Which hospital has the shortest ER wait time?"],
        }

    # Transit summary / TTC delay causes / ridership
    if any(k in q_low for k in ("ttc", "transit", "subway", "bus", "streetcar", "ridership", "delay cause")) or active_pillar == "transit":
        yc = "WHERE year = %s" if yr_filter else "WHERE year >= 2016"
        params = (yr_filter,) if yr_filter else ()
        cur.execute(
            f"""
            SELECT COALESCE(NULLIF(incident_desc, ''), incident_code, 'Unspecified') AS cause,
                   mode, COUNT(*)::int AS incidents, COALESCE(SUM(min_delay), 0)::int AS delay_min
            FROM civic_ttc_delays {yc}
            GROUP BY 1, 2 ORDER BY delay_min DESC LIMIT 30
            """,
            params,
        )
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for r in cur.fetchall():
            nc = _normalize_ttc_cause(r["cause"])
            key = (nc, str(r["mode"]))
            if key not in merged:
                merged[key] = {"cause": nc, "mode": str(r["mode"]), "incidents": 0, "delay_min": 0}
            merged[key]["incidents"] += int(r["incidents"])
            merged[key]["delay_min"] += int(r["delay_min"])
        causes = sorted(merged.values(), key=lambda x: -x["delay_min"])[:5]

        cur.execute(
            f"""
            SELECT mode, COUNT(*)::int AS incidents, COALESCE(SUM(min_delay), 0)::int AS delay_min
            FROM civic_ttc_delays {yc}
            GROUP BY mode ORDER BY delay_min DESC
            """,
            params,
        )
        modes = cur.fetchall()
        tot_min = sum(int(m["delay_min"]) for m in modes)
        tot_inc = sum(int(m["incidents"]) for m in modes)
        yr_lbl = str(yr_filter) if yr_filter else "2016–present"
        top_c = causes[0] if causes else None
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"TTC Transit Delays & Causes ({yr_lbl})",
            "answer": (
                f"Across {yr_lbl}, TTC recorded {_fmt_int(tot_min)} delay minutes across {_fmt_int(tot_inc)} incidents citywide. "
                + (
                    f"The #1 delay cause was \"{top_c['cause']}\" ({top_c['mode']}) with {_fmt_int(top_c['delay_min'])} minutes."
                    if top_c
                    else ""
                )
            ),
            "highlights": [
                {"label": "Total Delay Minutes", "value": _fmt_int(tot_min), "detail": f"{_fmt_int(tot_inc)} incidents"},
                *[{"label": f"{m['mode'].title()} Delays", "value": f"{_fmt_int(m['delay_min'])} min", "detail": f"{_fmt_int(m['incidents'])} incidents"} for m in modes[:3]],
            ],
            "table": {
                "title": f"Top 5 TTC Delay Causes ({yr_lbl})",
                "columns": ["Cause", "Mode", "Delay Minutes", "Incidents"],
                "rows": [[c["cause"], c["mode"].title(), _fmt_int(c["delay_min"]), _fmt_int(c["incidents"])] for c in causes],
            },
            "sources": [f"Toronto Open Data TTC Delays ({yr_lbl})"],
            "navigate": {"label": "Open Transit View", "pillar": "transit", "ward": None, "neighbourhood": None, "year": yr_filter, "compare_year": None},
            "follow_ups": ["Compare 2025 vs 2024 transit delays", "How many live TTC vehicles are running right now?"],
        }

    # Infrastructure / 10-year capital budget
    if any(k in q_low for k in ("capital", "budget", "infrastructure", "bridge", "watermain", "311")) or active_pillar == "infrastructure":
        cur.execute("SELECT ROUND((SUM(amount_thousands_cad) / 1000000.0)::numeric, 2)::float AS total_b FROM civic_capital_budget")
        cap_b = _clean_float((cur.fetchone() or {}).get("total_b"), 2) or 0.0
        cur.execute(
            """
            SELECT program_name, ROUND((SUM(amount_thousands_cad) / 1000.0)::numeric, 1)::float AS cad_m
            FROM civic_capital_budget GROUP BY program_name ORDER BY cad_m DESC LIMIT 5
            """
        )
        progs = cur.fetchall()
        top_p = progs[0] if progs else None
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": "City of Toronto 10-Year Capital Budget & Infrastructure",
            "answer": (
                f"Toronto's approved 2026–2035 Capital Budget totals ${cap_b:.2f}B across citywide programs"
                + (f", led by {top_p['program_name']} (${top_p['cad_m']:,.1f}M)." if top_p else ".")
            ),
            "highlights": [
                {"label": "10-Year Budget", "value": f"${cap_b:.1f}B", "detail": "2026–2035 citywide plan"},
                *[{"label": str(p["program_name"])[:28], "value": f"${p['cad_m']:,.1f}M", "detail": "10-year allocation"} for p in progs[:3]],
            ],
            "table": {
                "title": "Top 5 Capital Budget Programs (2026–2035)",
                "columns": ["Program", "10-Year Allocation"],
                "rows": [[str(p["program_name"]), f"${p['cad_m']:,.1f}M"] for p in progs],
            },
            "sources": ["City of Toronto 10-Year Capital Budget (2026–2035)"],
            "navigate": {"label": "Open Infrastructure View", "pillar": "infrastructure", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
            "follow_ups": ["Which ward has the most 311 requests?", "Compare Ward 10 vs Ward 14"],
        }

    # Public Safety summary (TPS Major Crime Indicators)
    if any(k in q_low for k in ("crime", "safety", "assault", "auto theft", "robbery", "break and enter")) or active_pillar == "safety":
        cur.execute("SELECT to_regclass('public.civic_safety_monthly') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            yc = "WHERE year = %s" if yr_filter else "WHERE year >= 2016"
            params = (yr_filter,) if yr_filter else ()
            cur.execute(
                f"SELECT category, SUM(incident_count)::int AS cnt FROM civic_safety_monthly {yc} GROUP BY category ORDER BY cnt DESC",
                params,
            )
            cats = cur.fetchall()
            tot = sum(int(r["cnt"]) for r in cats)
            yr_lbl = str(yr_filter) if yr_filter else "2016–present"
            top_cat = cats[0] if cats else None
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": f"Toronto Public Safety: Major Crime Indicators ({yr_lbl})",
                "answer": (
                    f"Across {yr_lbl}, Toronto Police Service recorded {_fmt_int(tot)} major crime incidents citywide"
                    + (f", led by {top_cat['category']} ({_fmt_int(top_cat['cnt'])})." if top_cat else ".")
                ),
                "highlights": [
                    {"label": "Total Incidents", "value": _fmt_int(tot), "detail": yr_lbl},
                    *[{"label": str(c["category"]), "value": _fmt_int(c["cnt"]), "detail": yr_lbl} for c in cats[:3]],
                ],
                "table": {
                    "title": f"Major Crime Breakdown ({yr_lbl})",
                    "columns": ["Category", "Incidents"],
                    "rows": [[str(c["category"]), _fmt_int(c["cnt"])] for c in cats],
                },
                "sources": [f"Toronto Police Service Major Crime Indicators ({yr_lbl})"],
                "navigate": {"label": "Open Safety View", "pillar": "safety", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Which ward had the most crime incidents in 2025?", "Which neighbourhood had the fewest crime incidents?"],
            }

    # Housing & Shelter summary
    if any(k in q_low for k in ("housing", "shelter", "homeless", "affordable", "rent-controlled", "rgi")) or active_pillar == "housing":
        cur.execute("SELECT to_regclass('public.civic_shelter_flow') AS reg")
        if (cur.fetchone() or {}).get("reg"):
            cur.execute(
                """
                SELECT period_key, actively_homeless, newly_identified, moved_to_housing
                FROM civic_shelter_flow WHERE population_group = 'All Population'
                ORDER BY period_key DESC LIMIT 1
                """
            )
            sh = cur.fetchone() or {}
            cur.execute("SELECT COALESCE(SUM(affordable_homes), 0)::int AS homes, COUNT(*)::int AS projs FROM civic_affordable_housing_pipeline")
            hp = cur.fetchone() or {"homes": 0, "projs": 0}
            return {
                "question": question,
                "intent": "pillar_summary",
                "headline": "Toronto Housing Pipeline & Shelter System Flow",
                "answer": (
                    f"In {sh.get('period_key') or 'latest reporting'}, {_fmt_int(sh.get('actively_homeless'))} people were actively homeless in Toronto "
                    f"({_fmt_int(sh.get('moved_to_housing'))} moved to permanent housing vs {_fmt_int(sh.get('newly_identified'))} newly identified). "
                    f"The City's Affordable Housing Pipeline tracks {_fmt_int(hp['homes'])} affordable homes across {_fmt_int(hp['projs'])} projects."
                ),
                "highlights": [
                    {"label": "Actively Homeless", "value": _fmt_int(sh.get("actively_homeless")), "detail": str(sh.get("period_key") or "Latest")},
                    {"label": "Moved to Housing", "value": _fmt_int(sh.get("moved_to_housing")), "detail": "Latest month"},
                    {"label": "Affordable Pipeline", "value": _fmt_int(hp["homes"]), "detail": f"{_fmt_int(hp['projs'])} projects"},
                ],
                "table": None,
                "sources": ["City of Toronto Shelter System Flow & Affordable Housing Pipeline"],
                "navigate": {"label": "Open Housing View", "pillar": "housing", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
                "follow_ups": ["Which ward has the most affordable housing?"],
            }

    # Roads / Traffic Volumes / Cycling summary
    if any(k in q_low for k in ("busiest", "corridor", "traffic", "road", "collision", "cycling", "bike")) or active_pillar == "roads":
        cur.execute(
            """
            SELECT location_name, avg_daily_vol, ROUND(avg_speed::numeric, 1)::float AS avg_speed, ward_number
            FROM civic_traffic_volumes WHERE avg_daily_vol IS NOT NULL
            ORDER BY avg_daily_vol DESC LIMIT 5
            """
        )
        corridors = cur.fetchall()
        cur.execute("SELECT ROUND(SUM(length_km)::numeric, 1)::float AS km, COUNT(*)::int AS segs FROM civic_cycling_network")
        cyc = cur.fetchone() or {"km": 0.0, "segs": 0}
        top_c = corridors[0] if corridors else None
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": "Toronto Roads, Traffic Corridors & Cycling Network",
            "answer": (
                f"Toronto's mapped cycling network spans {cyc['km']:,.1f} km across {_fmt_int(cyc['segs'])} segments. "
                + (
                    f"The highest-volume traffic count site is {top_c['location_name']} ({_fmt_int(top_c['avg_daily_vol'])} avg daily vehicles, Ward {top_c['ward_number'] or '—'})."
                    if top_c
                    else ""
                )
            ),
            "highlights": [
                {"label": "Cycling Network", "value": f"{cyc['km']:,.1f} km", "detail": f"{_fmt_int(cyc['segs'])} segments"},
                {"label": "Active Closures", "value": _fmt_int((live.get("road_restrictions") or {}).get("active_total")), "detail": "Live road restrictions"},
                {"label": "Traffic Cameras", "value": _fmt_int((live.get("traffic_cameras") or {}).get("total")), "detail": "Live feeds"},
            ],
            "table": {
                "title": "Top 5 Busiest Traffic Count Locations",
                "columns": ["Corridor / Site", "Ward", "Avg Daily Volume"],
                "rows": [[str(c["location_name"]), f"Ward {c['ward_number']}" if c.get("ward_number") else "—", _fmt_int(c["avg_daily_vol"])] for c in corridors],
            },
            "sources": ["City of Toronto Traffic Volumes & Cycling Network"],
            "navigate": {"label": "Open Roads View", "pillar": "roads", "ward": eff_ward, "neighbourhood": eff_nbhd, "year": yr_filter, "compare_year": None},
            "follow_ups": ["Which ward had the biggest drop in collisions from 2023 to 2024?", "Which ward has the longest cycling network?"],
        }

    # Unsupported / out-of-scope fallback with verified suggestions
    return {
        "question": question,
        "intent": "unsupported",
        "headline": "Supported Official Datasets in ASTER Civic",
        "answer": (
            "ASTER Civic answers questions strictly from 59 verified City of Toronto and Ontario Health datasets covering "
            "Roads & Collisions, Cycling Network, TTC Delays & Ridership, Solid Waste, 311 Infrastructure & Watermains, "
            "Hospital ER Wait Times & Paramedics, and Parks & Street Trees. No synthetic estimates are generated for external topics."
        ),
        "highlights": [],
        "table": None,
        "sources": ["ASTER Civic Official Dataset Registry (59 verified datasets)"],
        "navigate": None,
        "follow_ups": [
            "Which hospital has the shortest ER wait time?",
            "Which ward had the biggest drop in collisions from 2023 to 2024?",
            "Compare Ward 10 vs Ward 14",
            "Which ward has the most parkland?",
        ],
    }


def _answer_non_toronto_question(
    question: str,
    q_low: str,
    *,
    jurisdiction_id: str,
    active_pillar: str | None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    cname = jur["name"]
    jid = jur["jurisdiction_id"]
    prov = jur["province_code"]

    # 1. Hospitals & ER Wait Times (Ontario cities)
    if prov == "ON" and any(k in q_low for k in ("er ", "wait time", "wait times", "hospital", "emergency")):
        from world_engine.core.phase_on1_multicity import get_ontario_hospitals_pillar
        d = get_ontario_hospitals_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        hosps = (d.get("er_wait_times") or {}).get("hospitals_latest") or []
        top_h = hosps[0] if hosps else None
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Hospital ER Wait Times",
            "answer": (
                f"In {cname}, average time to see an ER doctor is {kpis[0]['display_value'] if kpis else '—'}. "
                + (
                    f"{top_h['org_name']} averaged {top_h['pia_mean_hrs']:.1f} hrs in the latest reporting period."
                    if top_h and top_h.get("pia_mean_hrs") is not None
                    else ""
                )
            ),
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": (
                {
                    "title": f"Reporting Emergency Departments ({cname})",
                    "columns": ["Hospital", "Doctor Wait", "Admitted Stay", "Visits"],
                    "rows": [
                        [
                            str(h["org_name"]),
                            f"{h['pia_mean_hrs']:.1f}h" if h.get("pia_mean_hrs") is not None else "—",
                            f"{h['admit_mean_hrs']:.1f}h" if h.get("admit_mean_hrs") is not None else "—",
                            _fmt_int(h.get("pia_cases")),
                        ]
                        for h in hosps[:6]
                    ],
                }
                if hosps
                else None
            ),
            "sources": [f"Ontario Health Emergency Department Wait Times ({cname})"],
            "navigate": {"label": f"Open {cname} Hospitals", "pillar": "hospitals", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"What is the average 2BR rent in {cname}?", f"Which ward in {cname} has the most parkland?"],
        }

    # 2. Rental Market & Housing Starts
    if any(k in q_low for k in ("rent", "vacancy", "housing", "starts", "apartment")):
        from world_engine.core.phase_on1_multicity import get_cmhc_housing_pillar
        d = get_cmhc_housing_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Rental Market & Housing Supply",
            "answer": (
                f"In {cname}, average 2-bedroom rent is {kpis[0]['display_value'] if kpis else '—'} "
                f"with a {kpis[2]['display_value'] if len(kpis) > 2 else '—'} vacancy rate and "
                f"{kpis[3]['display_value'] if len(kpis) > 3 else '—'} annual housing starts."
            ),
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": None,
            "sources": [f"Statistics Canada & CMHC Housing Market Data ({cname})"],
            "navigate": {"label": f"Open {cname} Housing", "pillar": "housing", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"What is {cname}'s annual municipal budget?", f"How many transit routes operate in {cname}?"],
        }

    # 3. Parks & Green Space (ON-2 & GTA municipalities)
    if any(k in q_low for k in ("park", "green", "tree")) and jur.get("has_wards"):
        from world_engine.core.phase_on2_municipal import get_municipal_parks_pillar
        d = get_municipal_parks_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        by_w = d.get("by_ward") or []
        top_w = by_w[0] if by_w else None
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Parks & Green Space by Ward",
            "answer": (
                f"{cname} tracks {kpis[0]['display_value'] if kpis else '—'} of parkland ({kpis[1]['display_value'] if len(kpis) > 1 else '—'} land share). "
                + (f"Ward {top_w['ward_number']} leads with {top_w['parkland_ha']:,} ha across {top_w['green_space_count']} parks." if top_w else "")
            ),
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": (
                {
                    "title": f"Top Wards by Parkland ({cname})",
                    "columns": ["Ward", "Parks", "Parkland (ha)", "Share %"],
                    "rows": [[f"W{w['ward_number']}: {w['ward_name']}", _fmt_int(w["green_space_count"]), f"{w['parkland_ha']:,.1f} ha", f"{w['parkland_pct']:.1f}%"] for w in by_w[:5]],
                }
                if by_w
                else None
            ),
            "sources": [f"City of {cname} Parks Open Data"],
            "navigate": {"label": f"Open {cname} Parks", "pillar": "parks", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"How long is {cname}'s cycling network?", f"What is {cname}'s ER wait time?"],
        }

    # 4. Cycling / Roads
    if any(k in q_low for k in ("cycling", "bike", "trail", "road")) and jur.get("has_wards"):
        from world_engine.core.phase_on2_municipal import get_municipal_roads_pillar
        d = get_municipal_roads_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        by_w = d.get("by_ward") or []
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Cycling & Active Transportation",
            "answer": f"{cname} maintains {kpis[0]['display_value'] if kpis else '—'} of bikeways and trails across {len(by_w)} wards.",
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": (
                {
                    "title": f"Top Wards by Bikeway Length ({cname})",
                    "columns": ["Ward", "Segments", "Length (km)"],
                    "rows": [[f"W{w['ward_number']}: {w['ward_name']}", _fmt_int(w["segments"]), f"{w['km']:,.1f} km"] for w in by_w[:5]],
                }
                if by_w
                else None
            ),
            "sources": [f"City of {cname} Cycling Network Open Data"],
            "navigate": {"label": f"Open {cname} Cycling & Roads", "pillar": "roads", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"Which ward in {cname} has the most parkland?", f"What is {cname}'s ER wait time?"],
        }

    # 5. Municipal Transit (5 GTA GTFS agencies)
    if any(k in q_low for k in ("transit", "bus", "stop", "route")) and jur.get("pillar_coverage", {}).get("transit") == "live":
        from world_engine.core.phase_gta_transit import get_municipal_transit_pillar
        d = get_municipal_transit_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        routes = d.get("top_routes") or []
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Public Transit Service",
            "answer": f"{d.get('agency_name', cname)} operates {kpis[0]['display_value']} routes across {kpis[1]['display_value']} municipal stops ({kpis[2]['display_value']} scheduled trips).",
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": (
                {
                    "title": f"Busiest Routes ({cname})",
                    "columns": ["Route", "Name", "Scheduled Trips"],
                    "rows": [[str(r["route_short_name"]), str(r["route_long_name"]), _fmt_int(r["trip_count"])] for r in routes[:6]],
                }
                if routes
                else None
            ),
            "sources": [f"{d.get('agency_name', cname)} Official Schedule Feed"],
            "navigate": {"label": f"Open {cname} Transit", "pillar": "transit", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"Which ward in {cname} has the most parkland?", f"What is the average 2BR rent in {cname}?"],
        }

    # 6. Finances
    if prov == "ON" and any(k in q_low for k in ("budget", "spend", "spending", "tax", "finance")):
        from world_engine.core.phase_on1_multicity import get_ontario_fir_finances_pillar
        d = get_ontario_fir_finances_pillar(jur, dsn=dsn)
        kpis = d.get("kpis") or []
        return {
            "question": question,
            "intent": "pillar_summary",
            "headline": f"{cname} Municipal Finances",
            "answer": f"{cname} reported {kpis[0]['display_value'] if kpis else '—'} in annual operating spending ({kpis[1]['display_value'] if len(kpis) > 1 else '—'} per resident).",
            "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in kpis],
            "table": None,
            "sources": [f"Ontario Municipal Financial Information Return ({cname})"],
            "navigate": {"label": f"Open {cname} Finances", "pillar": "finances", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
            "follow_ups": [f"What is the average 2BR rent in {cname}?"],
        }

    # Default: Climate, Extremes & Live Air Quality
    from world_engine.core.phase3_pillars import get_pillar_climate
    c = get_pillar_climate(jurisdiction_id=jid, dsn=dsn)
    ckpis = c.get("kpis") or []
    return {
        "question": question,
        "intent": "pillar_summary",
        "headline": f"{cname} Climate & Air Quality",
        "answer": (
            f"Verified weather and air quality telemetry for {cname}, {prov}: "
            + ", ".join(f"{k['label']}: {k['display_value']}" for k in ckpis[:4])
            + "."
        ),
        "highlights": [{"label": k["label"], "value": k["display_value"], "detail": k.get("sublabel") or ""} for k in ckpis[:4]],
        "table": None,
        "sources": [f"Environment Canada Weather & Air Quality ({cname})"],
        "navigate": {"label": f"Open {cname} Weather & Air", "pillar": "climate", "ward": None, "neighbourhood": None, "year": None, "compare_year": None},
        "follow_ups": [f"What is the average 2BR rent in {cname}?", f"Which ward in {cname} has the most parkland?"],
    }


def answer_civic_question(
    question: str,
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    pillar: str | None = None,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Answer a natural-language question strictly from verified official Toronto & Ontario Postgres data."""
    q = str(question or "").strip()
    if not q:
        return {
            "question": "",
            "intent": "unsupported",
            "headline": "Ask ASTER Civic",
            "answer": "Enter a question about Toronto's 25 wards, 158 neighbourhoods, collisions, TTC delays, 311 requests, waste, parks, or hospital ER wait times.",
            "highlights": [],
            "table": None,
            "sources": [],
            "navigate": None,
            "follow_ups": [
                "Which hospital has the shortest ER wait time?",
                "Compare Ward 10 vs Ward 14",
                "Which ward had the biggest drop in collisions from 2023 to 2024?",
            ],
        }

    q_low = q.lower()
    active_pillar = pillar if pillar in _VALID_PILLARS else None

    if jurisdiction_id and jurisdiction_id != DEFAULT_JURISDICTION_ID:
        return _answer_non_toronto_question(
            q,
            q_low,
            jurisdiction_id=jurisdiction_id,
            active_pillar=active_pillar,
            dsn=dsn,
        )

    # Discontinued Ontario ASE speed cameras policy guard
    if any(k in q_low for k in ("speed camera", "speed cameras", "ase camera", "photo radar")):
        cam_count = _traffic_camera_count(dsn)
        return {
            "question": q,
            "intent": "unsupported",
            "headline": "Speed Cameras Removed: Ontario Policy Update",
            "answer": (
                "Ontario discontinued municipal Automated Speed Enforcement (ASE) speed cameras province-wide on November 14, 2025, "
                "so speed camera data has been removed from ASTER Civic. Explore verified Toronto collision trends, "
                f"midblock traffic speeds/volumes, the cycling network, and {cam_count:,} live traffic monitoring cameras under Roads."
            ),
            "highlights": [
                {"label": "Province-Wide Ban", "value": "Nov 14, 2025", "detail": "Ontario ASE cameras removed"},
                {"label": "Traffic Cameras", "value": f"{cam_count:,} live", "detail": "City of Toronto monitoring"},
            ],
            "table": None,
            "sources": ["Province of Ontario Policy & City of Toronto Open Data"],
            "navigate": {"label": "Open Roads Pillar", "pillar": "roads", "ward": ward_number, "neighbourhood": neighbourhood, "year": None, "compare_year": None},
            "follow_ups": [
                "Which ward had the biggest drop in collisions from 2023 to 2024?",
                "What are the busiest traffic corridors?",
            ],
        }

    years = _extract_years(q_low)
    matched_hospital = _extract_hospital(q_low)

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            wards, neighbourhoods = _load_geo_lookup(cur)
            matched_wards = _extract_wards(q_low, wards)
            matched_nbhds = _extract_neighbourhoods(q_low, neighbourhoods)

            eff_ward = int(matched_wards[0]["ward_number"]) if matched_wards else ward_number
            eff_nbhd = str(matched_nbhds[0]["area_name"]) if matched_nbhds else (neighbourhood if not matched_wards else None)

            # 1. Compare 2 areas (e.g. "Compare Ward 10 vs Ward 14" or "Compare Annex vs Trinity-Bellwoods")
            if len(matched_nbhds) >= 2 or len(matched_wards) >= 2:
                return _handle_compare_areas(q, cur, matched_wards=matched_wards, matched_nbhds=matched_nbhds)

            # 2. Ontario Health ER Wait Times
            if matched_hospital or any(k in q_low for k in ("er ", "wait time", "wait times", "emergency department", "emergency room", "er wait")):
                return _handle_er_wait_times(
                    q,
                    q_low,
                    matched_hospital=matched_hospital,
                    matched_wards=matched_wards,
                    matched_nbhds=matched_nbhds,
                    dsn=dsn,
                )

            # 3. Year-over-Year comparison (2 explicit years mentioned)
            if len(years) >= 2:
                return _handle_compare_years(
                    q,
                    q_low,
                    cur,
                    years=years,
                    eff_ward=eff_ward,
                    eff_nbhd=eff_nbhd,
                    active_pillar=active_pillar,
                    dsn=dsn,
                )

            # 4. Rankings across 25 Wards or 158 Neighbourhoods
            if _wants_ranking(q_low):
                return _handle_ranking(q, q_low, cur, years=years, active_year=year)

            # 5. Single Ward or Neighbourhood profile (when explicitly named in question)
            if matched_nbhds or matched_wards:
                return _handle_area_profile(q, cur, matched_wards=matched_wards, matched_nbhds=matched_nbhds)

            # 6. Pillar summaries or fallback
            return _handle_pillar_summary(
                q,
                q_low,
                cur,
                years=years,
                eff_ward=eff_ward,
                eff_nbhd=eff_nbhd,
                active_year=year,
                active_pillar=active_pillar,
                jurisdiction_id=jurisdiction_id,
                dsn=dsn,
            )
