"""Unified Toronto Address & Area Dossier Engine.

Combines address/area geocoding (`locate_toronto_area`), PostGIS metric proximity
queries across Hospital ERs + wait times, Toronto Public Library branches,
licensed childcare centres (with CWELCC $10/day status), schools, and RentSafeTO
apartment evaluations, plus the full 13-domain Ward / 11-domain Neighbourhood Report Card.

Pure psycopg + PostGIS SQL (zero shapely/geopandas/duckdb) for serverless parity.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any

from world_engine.core.civic_locate import _spatial_lookup_point, locate_toronto_area
from world_engine.core.civic_report_card import get_area_report_card
from world_engine.core.er_wait_times import TORONTO_ED_HOSPITALS, get_er_wait_times_summary
from world_engine.db import get_connection


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    return bool((cur.fetchone() or {}).get("reg"))


def _finite_float(val: Any, ndigits: int = 2) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return round(f, ndigits) if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _resolve_anchor_point(
    cur: Any,
    loc: dict[str, Any],
) -> tuple[float | None, float | None, str | None]:
    lon = _finite_float(loc.get("lon"), 6)
    lat = _finite_float(loc.get("lat"), 6)
    if lon is not None and lat is not None:
        return lon, lat, "address"

    nbhd = loc.get("neighbourhood_name")
    if nbhd:
        cur.execute(
            """
            SELECT ST_X(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS lon,
                   ST_Y(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS lat
            FROM toronto_neighbourhoods
            WHERE LOWER(area_name) = LOWER(%s)
            LIMIT 1
            """,
            (str(nbhd),),
        )
        row = cur.fetchone()
        if row and row.get("lon") is not None and row.get("lat") is not None:
            return _finite_float(row["lon"], 6), _finite_float(row["lat"], 6), "neighbourhood_centroid"

    ward = loc.get("ward_number")
    if ward is not None:
        cur.execute(
            """
            SELECT ST_X(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS lon,
                   ST_Y(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS lat
            FROM toronto_wards
            WHERE ward_number = %s
            LIMIT 1
            """,
            (int(ward),),
        )
        row = cur.fetchone()
        if row and row.get("lon") is not None and row.get("lat") is not None:
            return _finite_float(row["lon"], 6), _finite_float(row["lat"], 6), "ward_centroid"

    return None, None, None


def _build_dossier_from_anchor(
    cur: Any,
    loc: dict[str, Any],
    anchor_lon: float | None,
    anchor_lat: float | None,
    anchor_source: str | None,
    q: str,
    *,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Assemble nearby services (ER, Library, Childcare, Schools, RentSafeTO) & Report Card."""
    nearest_hospital: dict[str, Any] | None = None
    nearest_er: dict[str, Any] | None = None
    libraries_top3: list[dict[str, Any]] = []
    childcare_summary: dict[str, Any] = {
        "radius_m": 1500,
        "centres_count": 0,
        "total_spaces": 0,
        "cwelcc_centres": 0,
        "cwelcc_spaces": 0,
        "closest": [],
    }
    schools_summary: dict[str, Any] = {
        "radius_m": 1500,
        "count": 0,
        "by_level": {},
        "closest": [],
    }
    rentsafe_summary: dict[str, Any] = {
        "radius_m": 500,
        "count": 0,
        "avg_score": None,
        "below_65_count": 0,
        "exact_building": None,
        "closest": [],
    }

    er_data = get_er_wait_times_summary(dsn=dsn)
    er_by_org = {int(h["org_id"]): h for h in (er_data.get("hospitals_latest") or []) if h.get("org_id")}
    latest_er_period = er_data.get("latest_period")

    if anchor_lon is not None and anchor_lat is not None:
        # 1. Nearest Hospital & Closest Reporting Emergency Department + Wait Times
        if _table_exists(cur, "civic_health_facilities"):
            cur.execute(
                """
                SELECT facility_id, name, address, hospital_group, ward_number,
                       ROUND((ST_Distance(
                           ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952),
                           ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                       ) / 1000.0)::numeric, 2)::float AS distance_km
                FROM civic_health_facilities
                WHERE facility_type = 'hospital'
                  AND lon IS NOT NULL AND lat IS NOT NULL
                ORDER BY distance_km ASC
                """,
                (anchor_lon, anchor_lat),
            )
            hospitals_ordered = cur.fetchall()
            if hospitals_ordered:
                first_h = hospitals_ordered[0]
                nearest_hospital = {
                    "facility_id": str(first_h["facility_id"]),
                    "name": str(first_h["name"]),
                    "address": first_h.get("address"),
                    "hospital_group": first_h.get("hospital_group"),
                    "distance_km": _finite_float(first_h["distance_km"], 2) or 0.0,
                }

                for hrow in hospitals_ordered:
                    hname_low = str(hrow.get("name") or "").lower()
                    matched_org_id = None
                    for oid, meta in TORONTO_ED_HOSPITALS.items():
                        if any(kw in hname_low for kw in meta["keywords"]):
                            matched_org_id = oid
                            break
                    if matched_org_id is not None and matched_org_id in er_by_org:
                        ed_row = er_by_org[matched_org_id]
                        nearest_er = {
                            "org_id": int(matched_org_id),
                            "name": str(ed_row.get("org_name") or hrow["name"]),
                            "distance_km": _finite_float(hrow["distance_km"], 2) or 0.0,
                            "pia_mean_hrs": _finite_float(ed_row.get("pia_mean_hrs"), 2),
                            "admit_mean_hrs": _finite_float(ed_row.get("admit_mean_hrs"), 2),
                            "latest_period": latest_er_period,
                        }
                        break

                if nearest_er is None and er_by_org:
                    # Fallback if hospital string naming didn't match keyword: pick by ward if possible
                    w_target = loc.get("ward_number")
                    fallback_ed = next(
                        (v for v in er_by_org.values() if w_target is not None and v.get("ward_number") == w_target),
                        next(iter(er_by_org.values())),
                    )
                    nearest_er = {
                        "org_id": int(fallback_ed["org_id"]),
                        "name": str(fallback_ed["org_name"]),
                        "distance_km": nearest_hospital["distance_km"] if nearest_hospital else 0.0,
                        "pia_mean_hrs": _finite_float(fallback_ed.get("pia_mean_hrs"), 2),
                        "admit_mean_hrs": _finite_float(fallback_ed.get("admit_mean_hrs"), 2),
                        "latest_period": latest_er_period,
                    }

        # 2. Nearest Toronto Public Library Branches
        if _table_exists(cur, "civic_library_branches"):
            cur.execute(
                """
                SELECT branch_code, branch_name, tier, address,
                       ROUND((ST_Distance(
                           ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952),
                           ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                       ) / 1000.0)::numeric, 2)::float AS distance_km
                FROM civic_library_branches
                WHERE lon IS NOT NULL AND lat IS NOT NULL
                ORDER BY distance_km ASC
                LIMIT 3
                """,
                (anchor_lon, anchor_lat),
            )
            libraries_top3 = [
                {
                    "branch_code": str(r["branch_code"]),
                    "branch_name": str(r["branch_name"]),
                    "tier": str(r["tier"] or "Neighbourhood"),
                    "address": str(r["address"] or ""),
                    "distance_km": _finite_float(r["distance_km"], 2) or 0.0,
                }
                for r in cur.fetchall()
            ]

        # 3. Licensed Childcare Centres within 1.5 km (with CWELCC $10/day breakdown)
        if _table_exists(cur, "civic_childcare_centres"):
            cur.execute(
                """
                SELECT centre_id, name, address, auspice, totspace, cwelcc_flag, subsidy, dist_m
                FROM (
                    SELECT centre_id, name, address, auspice, totspace, cwelcc_flag, subsidy,
                           ST_Distance(
                               ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952),
                               ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                           ) AS dist_m
                    FROM civic_childcare_centres
                    WHERE lon IS NOT NULL AND lat IS NOT NULL
                ) sub
                WHERE dist_m <= 1500.0
                ORDER BY dist_m ASC
                """,
                (anchor_lon, anchor_lat),
            )
            cc_rows = cur.fetchall()
            childcare_summary["centres_count"] = len(cc_rows)
            childcare_summary["total_spaces"] = sum(int(r["totspace"] or 0) for r in cc_rows)
            cwelcc_rows = [r for r in cc_rows if bool(r.get("cwelcc_flag"))]
            childcare_summary["cwelcc_centres"] = len(cwelcc_rows)
            childcare_summary["cwelcc_spaces"] = sum(int(r["totspace"] or 0) for r in cwelcc_rows)
            childcare_summary["closest"] = [
                {
                    "centre_id": str(r["centre_id"]),
                    "name": str(r["name"]),
                    "address": str(r["address"] or ""),
                    "auspice": str(r["auspice"] or ""),
                    "totspace": int(r["totspace"] or 0),
                    "cwelcc_flag": bool(r.get("cwelcc_flag")),
                    "subsidy": bool(r.get("subsidy")),
                    "distance_km": _finite_float(float(r["dist_m"]) / 1000.0, 2) or 0.0,
                }
                for r in cc_rows[:5]
            ]

        # 4. Schools within 1.5 km
        if _table_exists(cur, "civic_schools"):
            cur.execute(
                """
                SELECT school_id, name, board, school_level, school_type, address, dist_m
                FROM (
                    SELECT school_id, name, board, school_level, school_type, address,
                           ST_Distance(
                               ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952),
                               ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                           ) AS dist_m
                    FROM civic_schools
                    WHERE lon IS NOT NULL AND lat IS NOT NULL
                ) sub
                WHERE dist_m <= 1500.0
                ORDER BY dist_m ASC
                """,
                (anchor_lon, anchor_lat),
            )
            sch_rows = cur.fetchall()
            by_lvl: dict[str, int] = defaultdict(int)
            for r in sch_rows:
                raw_lvl = str(r.get("school_level") or "").strip()
                raw_typ = str(r.get("school_type") or "").strip()
                lvl = (
                    raw_lvl
                    if raw_lvl and raw_lvl.lower() not in ("unspecified", "other", "none")
                    else (raw_typ or "School")
                )
                by_lvl[lvl] += 1
            schools_summary["count"] = len(sch_rows)
            schools_summary["by_level"] = dict(sorted(by_lvl.items(), key=lambda kv: (-kv[1], kv[0])))
            schools_summary["closest"] = [
                {
                    "school_id": str(r["school_id"]),
                    "name": str(r["name"]),
                    "board": str(r["board"] or ""),
                    "school_level": str(r["school_level"] or ""),
                    "school_type": str(r["school_type"] or ""),
                    "address": str(r["address"] or ""),
                    "distance_km": _finite_float(float(r["dist_m"]) / 1000.0, 2) or 0.0,
                }
                for r in sch_rows[:5]
            ]

        # 5. RentSafeTO Apartment Evaluations within 500 m
        if _table_exists(cur, "civic_rentsafe_buildings"):
            cur.execute(
                """
                SELECT rsn, site_address, current_score, confirmed_units, year_built, evaluation_year, dist_m
                FROM (
                    SELECT rsn, site_address, current_score, confirmed_units, year_built, evaluation_year,
                           ST_Distance(
                               ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952),
                               ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                           ) AS dist_m
                    FROM civic_rentsafe_buildings
                    WHERE jurisdiction_id = 'ca-on-toronto'
                      AND lon IS NOT NULL AND lat IS NOT NULL
                ) sub
                WHERE dist_m <= 500.0
                ORDER BY dist_m ASC
                """,
                (anchor_lon, anchor_lat),
            )
            rs_rows = cur.fetchall()
            scores = [float(r["current_score"]) for r in rs_rows if _finite_float(r.get("current_score")) is not None]
            rentsafe_summary["count"] = len(rs_rows)
            rentsafe_summary["avg_score"] = round(sum(scores) / len(scores), 1) if scores else None
            rentsafe_summary["below_65_count"] = sum(1 for s in scores if s < 65.0)
            closest_rs = [
                {
                    "rsn": str(r["rsn"]),
                    "site_address": str(r["site_address"]),
                    "current_score": _finite_float(r.get("current_score"), 1),
                    "confirmed_units": int(r["confirmed_units"]) if r.get("confirmed_units") is not None else None,
                    "year_built": int(r["year_built"]) if r.get("year_built") is not None else None,
                    "evaluation_year": int(r["evaluation_year"]) if r.get("evaluation_year") is not None else None,
                    "distance_m": int(round(float(r["dist_m"]))),
                }
                for r in rs_rows[:5]
            ]
            rentsafe_summary["closest"] = closest_rs

            # Flag exact apartment match if user entered a street number matching a nearby building
            m_num = re.match(r"^\s*(\d+)\b", q)
            if m_num and closest_rs:
                street_num = m_num.group(1)
                exact = next(
                    (
                        b
                        for b in closest_rs
                        if b["distance_m"] <= 150
                        and (
                            b["site_address"].strip().startswith(f"{street_num} ")
                            or b["distance_m"] <= 45
                        )
                    ),
                    None,
                )
                rentsafe_summary["exact_building"] = exact

    report_card = get_area_report_card(
        ward_number=None if loc.get("neighbourhood_name") else loc.get("ward_number"),
        neighbourhood=loc.get("neighbourhood_name"),
        dsn=dsn,
    )

    nearby = (
        {
            "anchor_lon": anchor_lon,
            "anchor_lat": anchor_lat,
            "anchor_source": anchor_source,
            "nearest_hospital": nearest_hospital,
            "nearest_er": nearest_er,
            "nearest_library": libraries_top3[0] if libraries_top3 else None,
            "libraries_top3": libraries_top3,
            "childcare_1500m": childcare_summary,
            "schools_1500m": schools_summary,
            "rentsafe_500m": rentsafe_summary,
        }
        if anchor_lon is not None and anchor_lat is not None and anchor_source is not None
        else None
    )

    return {
        "matched": True,
        "query": q,
        "location": loc,
        "anchor_source": anchor_source,
        "nearby": nearby,
        "report_card": report_card,
        "message": loc.get("message") or f"Unified dossier for {loc.get('resolved_label') or q}.",
    }


def get_toronto_address_dossier(query: str, *, dsn: str | None = None) -> dict[str, Any]:
    """Return a unified nearby-services + 13-domain report card dossier for a Toronto query."""
    q = str(query or "").strip()
    loc = locate_toronto_area(q, dsn=dsn)
    if not loc.get("matched"):
        return {
            "matched": False,
            "query": q,
            "location": loc,
            "anchor_source": None,
            "nearby": None,
            "report_card": None,
            "message": loc.get("message") or "Unable to match Toronto location.",
        }

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            anchor_lon, anchor_lat, anchor_source = _resolve_anchor_point(cur, loc)
            return _build_dossier_from_anchor(
                cur,
                loc,
                anchor_lon,
                anchor_lat,
                anchor_source,
                q,
                dsn=dsn,
            )


def get_toronto_point_dossier(
    lon: float,
    lat: float,
    label: str | None = None,
    *,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Fast PostGIS-only dossier lookup by lon/lat (zero Nominatim HTTP latency)."""
    f_lon = _finite_float(lon, 6)
    f_lat = _finite_float(lat, 6)
    q = str(label or "").strip() or f"{f_lat}, {f_lon}"
    if f_lon is None or f_lat is None:
        return {
            "matched": False,
            "query": q,
            "location": {
                "matched": False,
                "match_type": "invalid_coords",
                "query": q,
                "resolved_label": None,
                "lon": None,
                "lat": None,
                "ward_number": None,
                "ward_name": None,
                "neighbourhood_name": None,
                "area_code": None,
                "message": "Invalid coordinates.",
            },
            "anchor_source": None,
            "nearby": None,
            "report_card": None,
            "message": "Invalid coordinates.",
        }

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            ward_row, nb_row = _spatial_lookup_point(cur, f_lon, f_lat)
            if not ward_row and not nb_row:
                loc_miss = {
                    "matched": False,
                    "match_type": "out_of_bounds",
                    "query": q,
                    "resolved_label": None,
                    "lon": f_lon,
                    "lat": f_lat,
                    "ward_number": None,
                    "ward_name": None,
                    "neighbourhood_name": None,
                    "area_code": None,
                    "message": "Selected coordinates are outside City of Toronto boundaries.",
                }
                return {
                    "matched": False,
                    "query": q,
                    "location": loc_miss,
                    "anchor_source": None,
                    "nearby": None,
                    "report_card": None,
                    "message": loc_miss["message"],
                }

            w_num = int(ward_row["ward_number"]) if ward_row else None
            w_name = str(ward_row["ward_name"]) if ward_row else None
            nb_name = str(nb_row["area_name"]) if nb_row else None
            area_code = str(nb_row["area_code"]) if nb_row else None
            resolved_label = (
                str(label).strip()
                if label and str(label).strip()
                else (f"{nb_name} (Ward {w_num or '—'})" if nb_name else f"Ward {w_num}: {w_name}")
            )
            loc = {
                "matched": True,
                "match_type": "coordinates",
                "query": q,
                "resolved_label": resolved_label,
                "lon": f_lon,
                "lat": f_lat,
                "ward_number": w_num,
                "ward_name": w_name,
                "neighbourhood_name": nb_name,
                "area_code": area_code,
                "message": f"Located in {nb_name or 'Toronto'} (Ward {w_num or '—'}).",
            }
            return _build_dossier_from_anchor(
                cur,
                loc,
                f_lon,
                f_lat,
                "address",
                q,
                dsn=dsn,
            )
