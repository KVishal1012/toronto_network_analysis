"""Cross-Pillar Ward / Neighbourhood Civic Report Card & Side-by-Side Area Comparison.

Computes verified percentile rankings across 8 City of Toronto & Ontario domains
and compares any two Wards (1–25) or Neighbourhoods (1–158) strictly from Postgres.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from typing import Any

from world_engine.db import get_connection


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    return bool((cur.fetchone() or {}).get("reg"))


def _ward_domain_matrix(cur: Any) -> list[dict[str, Any]]:
    has_safety = _table_exists(cur, "civic_safety_neighbourhood_annual")
    has_housing = _table_exists(cur, "civic_affordable_housing_pipeline")
    has_rentsafe = _table_exists(cur, "civic_rentsafe_buildings")
    has_str = _table_exists(cur, "civic_str_ward_summary")
    has_childcare = _table_exists(cur, "civic_childcare_centres")
    has_schools = _table_exists(cur, "civic_schools")
    has_libraries = _table_exists(cur, "civic_library_branches")

    safety_cte = (
        """
        SELECT ward_number, COALESCE(SUM(incident_count), 0)::int AS crime_total
        FROM civic_safety_neighbourhood_annual
        WHERE ward_number IS NOT NULL AND year >= 2016
        GROUP BY ward_number
        """
        if has_safety
        else "SELECT NULL::int AS ward_number, 0::int AS crime_total WHERE FALSE"
    )
    housing_cte = (
        """
        SELECT ward_number, COALESCE(SUM(affordable_homes), 0)::int AS affordable_homes
        FROM civic_affordable_housing_pipeline
        WHERE ward_number IS NOT NULL
        GROUP BY ward_number
        """
        if has_housing
        else "SELECT NULL::int AS ward_number, 0::int AS affordable_homes WHERE FALSE"
    )
    rentsafe_cte = (
        """
        SELECT ward_number, ROUND(AVG(current_score)::numeric, 1)::float AS rentsafe_avg_score
        FROM civic_rentsafe_buildings
        WHERE jurisdiction_id = 'ca-on-toronto' AND ward_number IS NOT NULL
        GROUP BY ward_number
        """
        if has_rentsafe
        else "SELECT NULL::int AS ward_number, 0.0::float AS rentsafe_avg_score WHERE FALSE"
    )
    str_cte = (
        """
        SELECT ward_number, COALESCE(SUM(active_count), 0)::int AS str_active
        FROM civic_str_ward_summary
        WHERE jurisdiction_id = 'ca-on-toronto'
        GROUP BY ward_number
        """
        if has_str
        else "SELECT NULL::int AS ward_number, 0::int AS str_active WHERE FALSE"
    )
    cc_cte = (
        """
        SELECT ward_number, COALESCE(SUM(totspace), 0)::int AS childcare_spaces
        FROM civic_childcare_centres
        WHERE ward_number IS NOT NULL
        GROUP BY ward_number
        """
        if has_childcare
        else "SELECT NULL::int AS ward_number, 0::int AS childcare_spaces WHERE FALSE"
    )
    sch_cte = (
        """
        SELECT ward_number, COUNT(*)::int AS schools_count
        FROM civic_schools
        WHERE ward_number IS NOT NULL
        GROUP BY ward_number
        """
        if has_schools
        else "SELECT NULL::int AS ward_number, 0::int AS schools_count WHERE FALSE"
    )
    lib_cte = (
        """
        SELECT ward_number, COUNT(*)::int AS library_branches
        FROM civic_library_branches
        WHERE ward_number IS NOT NULL
        GROUP BY ward_number
        """
        if has_libraries
        else "SELECT NULL::int AS ward_number, 0::int AS library_branches WHERE FALSE"
    )

    cur.execute(
        f"""
        WITH w AS (
            SELECT ward_number, ward_name, ROUND(area_km2::numeric, 2)::float AS area_km2
            FROM toronto_wards
        ),
        ksi AS (
            SELECT ward_number, COUNT(*)::int AS collisions
            FROM civic_ksi_collisions WHERE ward_number IS NOT NULL AND year >= 2016 GROUP BY ward_number
        ),
        cyc AS (
            SELECT ward_number, ROUND(COALESCE(SUM(length_km), 0)::numeric, 1)::float AS cycling_km
            FROM civic_cycling_network WHERE ward_number IS NOT NULL GROUP BY ward_number
        ),
        waste AS (
            SELECT ward_number, COUNT(*)::int AS waste_bins
            FROM civic_waste_assets WHERE ward_number IS NOT NULL GROUP BY ward_number
        ),
        sr AS (
            SELECT ward_number, COALESCE(SUM(request_count), 0)::int AS requests_311
            FROM civic_311_monthly_summary WHERE ward_number BETWEEN 1 AND 25 AND year >= 2016 GROUP BY ward_number
        ),
        hlth AS (
            SELECT ward_number, COUNT(*)::int AS health_facilities
            FROM civic_health_facilities WHERE ward_number IS NOT NULL GROUP BY ward_number
        ),
        gs AS (
            SELECT ward_number, ROUND((COALESCE(SUM(area_m2), 0) / 10000.0)::numeric, 1)::float AS parkland_ha
            FROM civic_green_spaces WHERE ward_number IS NOT NULL GROUP BY ward_number
        ),
        tr AS (
            SELECT ward_number, COALESCE(SUM(tree_count), 0)::int AS street_trees
            FROM civic_street_trees_ward_summary WHERE ward_number BETWEEN 1 AND 25 GROUP BY ward_number
        ),
        saf AS ({safety_cte}),
        hsg AS ({housing_cte}),
        rs AS ({rentsafe_cte}),
        str_t AS ({str_cte}),
        cc AS ({cc_cte}),
        sch AS ({sch_cte}),
        lib AS ({lib_cte})
        SELECT w.ward_number, w.ward_name, w.area_km2,
               COALESCE(ksi.collisions, 0) AS collisions,
               COALESCE(cyc.cycling_km, 0.0) AS cycling_km,
               COALESCE(waste.waste_bins, 0) AS waste_bins,
               COALESCE(sr.requests_311, 0) AS requests_311,
               COALESCE(hlth.health_facilities, 0) AS health_facilities,
               COALESCE(gs.parkland_ha, 0.0) AS parkland_ha,
               CASE WHEN w.area_km2 > 0
                    THEN ROUND(((COALESCE(gs.parkland_ha, 0.0) / 100.0) / w.area_km2 * 100.0)::numeric, 1)::float
                    ELSE 0.0 END AS parkland_pct,
               COALESCE(tr.street_trees, 0) AS street_trees,
               COALESCE(saf.crime_total, 0) AS crime_total,
               COALESCE(hsg.affordable_homes, 0) AS affordable_homes,
               COALESCE(rs.rentsafe_avg_score, 0.0) AS rentsafe_avg_score,
               COALESCE(str_t.str_active, 0) AS str_active,
               COALESCE(cc.childcare_spaces, 0) AS childcare_spaces,
               COALESCE(sch.schools_count, 0) AS schools_count,
               COALESCE(lib.library_branches, 0) AS library_branches
        FROM w
        LEFT JOIN ksi ON ksi.ward_number = w.ward_number
        LEFT JOIN cyc ON cyc.ward_number = w.ward_number
        LEFT JOIN waste ON waste.ward_number = w.ward_number
        LEFT JOIN sr ON sr.ward_number = w.ward_number
        LEFT JOIN hlth ON hlth.ward_number = w.ward_number
        LEFT JOIN gs ON gs.ward_number = w.ward_number
        LEFT JOIN tr ON tr.ward_number = w.ward_number
        LEFT JOIN saf ON saf.ward_number = w.ward_number
        LEFT JOIN hsg ON hsg.ward_number = w.ward_number
        LEFT JOIN rs ON rs.ward_number = w.ward_number
        LEFT JOIN str_t ON str_t.ward_number = w.ward_number
        LEFT JOIN cc ON cc.ward_number = w.ward_number
        LEFT JOIN sch ON sch.ward_number = w.ward_number
        LEFT JOIN lib ON lib.ward_number = w.ward_number
        ORDER BY w.ward_number
        """
    )
    return [dict(r) for r in cur.fetchall()]


def _neighbourhood_domain_matrix(cur: Any) -> list[dict[str, Any]]:
    has_safety = _table_exists(cur, "civic_safety_neighbourhood_annual")
    has_housing = _table_exists(cur, "civic_affordable_housing_pipeline")
    has_childcare = _table_exists(cur, "civic_childcare_centres")
    has_schools = _table_exists(cur, "civic_schools")
    has_libraries = _table_exists(cur, "civic_library_branches")

    safety_cte = (
        """
        SELECT neighbourhood_name, COALESCE(SUM(incident_count), 0)::int AS crime_total
        FROM civic_safety_neighbourhood_annual
        WHERE neighbourhood_name IS NOT NULL AND year >= 2016
        GROUP BY neighbourhood_name
        """
        if has_safety
        else "SELECT NULL::text AS neighbourhood_name, 0::int AS crime_total WHERE FALSE"
    )
    housing_cte = (
        """
        SELECT neighbourhood_name, COALESCE(SUM(affordable_homes), 0)::int AS affordable_homes
        FROM civic_affordable_housing_pipeline
        WHERE neighbourhood_name IS NOT NULL
        GROUP BY neighbourhood_name
        """
        if has_housing
        else "SELECT NULL::text AS neighbourhood_name, 0::int AS affordable_homes WHERE FALSE"
    )
    cc_cte = (
        """
        SELECT neighbourhood_name, COALESCE(SUM(totspace), 0)::int AS childcare_spaces
        FROM civic_childcare_centres
        WHERE neighbourhood_name IS NOT NULL
        GROUP BY neighbourhood_name
        """
        if has_childcare
        else "SELECT NULL::text AS neighbourhood_name, 0::int AS childcare_spaces WHERE FALSE"
    )
    sch_cte = (
        """
        SELECT neighbourhood_name, COUNT(*)::int AS schools_count
        FROM civic_schools
        WHERE neighbourhood_name IS NOT NULL
        GROUP BY neighbourhood_name
        """
        if has_schools
        else "SELECT NULL::text AS neighbourhood_name, 0::int AS schools_count WHERE FALSE"
    )
    lib_cte = (
        """
        SELECT neighbourhood_name, COUNT(*)::int AS library_branches
        FROM civic_library_branches
        WHERE neighbourhood_name IS NOT NULL
        GROUP BY neighbourhood_name
        """
        if has_libraries
        else "SELECT NULL::text AS neighbourhood_name, 0::int AS library_branches WHERE FALSE"
    )

    cur.execute(
        f"""
        WITH n AS (
            SELECT area_code, area_name, ROUND(area_km2::numeric, 2)::float AS area_km2,
                   (SELECT w.ward_number FROM toronto_wards w
                    WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w.geom_2952) LIMIT 1) AS ward_number
            FROM toronto_neighbourhoods tn
        ),
        ksi AS (
            SELECT neighbourhood_name, COUNT(*)::int AS collisions
            FROM civic_ksi_collisions WHERE neighbourhood_name IS NOT NULL AND year >= 2016 GROUP BY neighbourhood_name
        ),
        cyc AS (
            SELECT neighbourhood_name, ROUND(COALESCE(SUM(length_km), 0)::numeric, 1)::float AS cycling_km
            FROM civic_cycling_network WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
        ),
        waste AS (
            SELECT neighbourhood_name, COUNT(*)::int AS waste_bins
            FROM civic_waste_assets WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
        ),
        wm AS (
            SELECT neighbourhood_name, COUNT(*)::int AS watermain_breaks
            FROM civic_watermain_breaks WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
        ),
        hlth AS (
            SELECT neighbourhood_name, COUNT(*)::int AS health_facilities
            FROM civic_health_facilities WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
        ),
        gs AS (
            SELECT neighbourhood_name, ROUND((COALESCE(SUM(area_m2), 0) / 10000.0)::numeric, 1)::float AS parkland_ha
            FROM civic_green_spaces WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
        ),
        saf AS ({safety_cte}),
        hsg AS ({housing_cte}),
        cc AS ({cc_cte}),
        sch AS ({sch_cte}),
        lib AS ({lib_cte})
        SELECT n.area_code, n.area_name, n.ward_number, n.area_km2,
               COALESCE(ksi.collisions, 0) AS collisions,
               COALESCE(cyc.cycling_km, 0.0) AS cycling_km,
               COALESCE(waste.waste_bins, 0) AS waste_bins,
               COALESCE(wm.watermain_breaks, 0) AS watermain_breaks,
               COALESCE(hlth.health_facilities, 0) AS health_facilities,
               COALESCE(gs.parkland_ha, 0.0) AS parkland_ha,
               CASE WHEN n.area_km2 > 0
                    THEN ROUND(((COALESCE(gs.parkland_ha, 0.0) / 100.0) / n.area_km2 * 100.0)::numeric, 1)::float
                    ELSE 0.0 END AS parkland_pct,
               COALESCE(saf.crime_total, 0) AS crime_total,
               COALESCE(hsg.affordable_homes, 0) AS affordable_homes,
               COALESCE(cc.childcare_spaces, 0) AS childcare_spaces,
               COALESCE(sch.schools_count, 0) AS schools_count,
               COALESCE(lib.library_branches, 0) AS library_branches
        FROM n
        LEFT JOIN ksi ON ksi.neighbourhood_name = n.area_name
        LEFT JOIN cyc ON cyc.neighbourhood_name = n.area_name
        LEFT JOIN waste ON waste.neighbourhood_name = n.area_name
        LEFT JOIN wm ON wm.neighbourhood_name = n.area_name
        LEFT JOIN hlth ON hlth.neighbourhood_name = n.area_name
        LEFT JOIN gs ON gs.neighbourhood_name = n.area_name
        LEFT JOIN saf ON saf.neighbourhood_name = n.area_name
        LEFT JOIN hsg ON hsg.neighbourhood_name = n.area_name
        LEFT JOIN cc ON cc.neighbourhood_name = n.area_name
        LEFT JOIN sch ON sch.neighbourhood_name = n.area_name
        LEFT JOIN lib ON lib.neighbourhood_name = n.area_name
        ORDER BY n.area_name
        """
    )
    return [dict(r) for r in cur.fetchall()]


def _domain_specs(is_ward: bool) -> list[dict[str, Any]]:
    specs = [
        {"id": "collisions", "pillar": "roads", "label": "Road Safety (Collisions)", "unit": "", "decimals": 0, "higher_is_better": False, "note": "2016–present serious & fatal"},
        {"id": "cycling_km", "pillar": "roads", "label": "Cycling Network", "unit": " km", "decimals": 1, "higher_is_better": True, "note": "Bike lanes & multi-use paths"},
        {"id": "crime_total", "pillar": "safety", "label": "Public Safety (Major Crime)", "unit": "", "decimals": 0, "higher_is_better": False, "note": "2016–present TPS incidents"},
        {"id": "affordable_homes", "pillar": "housing", "label": "Affordable Housing Pipeline", "unit": " homes", "decimals": 0, "higher_is_better": True, "note": "Approved & completed pipeline"},
        {"id": "waste_bins", "pillar": "waste", "label": "Public Litter Bins", "unit": "", "decimals": 0, "higher_is_better": True, "note": "Street & park receptacles"},
        {
            "id": "requests_311" if is_ward else "watermain_breaks",
            "pillar": "infrastructure",
            "label": "311 Service Requests" if is_ward else "Watermain Breaks (1990–2016)",
            "unit": "",
            "decimals": 0,
            "higher_is_better": False if not is_ward else None,
            "note": "2016–2026 requests" if is_ward else "Historical pipe breaks",
        },
        {"id": "health_facilities", "pillar": "hospitals", "label": "Health Facilities", "unit": "", "decimals": 0, "higher_is_better": True, "note": "Hospitals, clinics, EMS"},
        {"id": "parkland_pct", "pillar": "parks", "label": "Green Space Share", "unit": "%", "decimals": 1, "higher_is_better": True, "note": "Share of total land area"},
        {"id": "childcare_spaces", "pillar": "education", "label": "Licensed Childcare Spaces", "unit": "", "decimals": 0, "higher_is_better": True, "note": "Licensed infant to school-age capacity"},
        {"id": "schools_count", "pillar": "education", "label": "Schools", "unit": "", "decimals": 0, "higher_is_better": True, "note": "Public, Catholic, French & Private"},
        {"id": "library_branches", "pillar": "education", "label": "Public Library Branches", "unit": "", "decimals": 0, "higher_is_better": True, "note": "Toronto Public Library locations"},
    ]
    if is_ward:
        specs.extend(
            [
                {"id": "rentsafe_avg_score", "pillar": "renters", "label": "Avg RentSafeTO Score", "unit": "%", "decimals": 1, "higher_is_better": True, "note": "Apartment building audit score"},
                {"id": "str_active", "pillar": "renters", "label": "Active Short-Term Rentals", "unit": "", "decimals": 0, "higher_is_better": None, "note": "Registered ML&S operators"},
            ]
        )
    return specs


def _fmt_val(val: float, decimals: int, unit: str) -> str:
    if decimals > 0:
        return f"{val:,.{decimals}f}{unit}"
    return f"{int(round(val)):,}{unit}"


def _build_scored_metrics(
    target: dict[str, Any],
    population: list[dict[str, Any]],
    is_ward: bool,
) -> list[dict[str, Any]]:
    n_total = len(population)
    out: list[dict[str, Any]] = []
    for spec in _domain_specs(is_ward):
        fid = spec["id"]
        val = float(target.get(fid) or 0.0)
        vals = [float(r.get(fid) or 0.0) for r in population]
        avg_val = sum(vals) / n_total if n_total else 0.0
        hib = spec["higher_is_better"]

        if hib is True:
            rank = 1 + sum(1 for v in vals if v > val)
        elif hib is False:
            rank = 1 + sum(1 for v in vals if v < val)
        else:
            rank = 1 + sum(1 for v in vals if v > val)

        percentile = int(round(((n_total - rank) / max(1, n_total - 1)) * 100)) if n_total > 1 else 50
        out.append(
            {
                "id": fid,
                "pillar": spec["pillar"],
                "label": spec["label"],
                "value": round(val, spec["decimals"]) if spec["decimals"] > 0 else int(round(val)),
                "display_value": _fmt_val(val, spec["decimals"], spec["unit"]),
                "toronto_avg": round(avg_val, max(1, spec["decimals"])),
                "display_avg": _fmt_val(avg_val, max(1, spec["decimals"]), spec["unit"]),
                "rank": rank,
                "total_areas": n_total,
                "percentile": percentile,
                "higher_is_better": hib,
                "note": spec["note"],
            }
        )
    return out


def get_area_report_card(
    *,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return a cross-pillar Civic Report Card with ranks & percentiles vs Toronto."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if neighbourhood:
                matrix = _neighbourhood_domain_matrix(cur)
                target = next((r for r in matrix if str(r["area_name"]).lower() == neighbourhood.strip().lower()), None)
                if not target:
                    target = next((r for r in matrix if neighbourhood.strip().lower() in str(r["area_name"]).lower()), matrix[0])
                metrics = _build_scored_metrics(target, matrix, is_ward=False)
                scored = [m["percentile"] for m in metrics if m["higher_is_better"] is not None]
                overall = int(round(sum(scored) / len(scored))) if scored else 50
                strengths = [m["label"] for m in sorted(metrics, key=lambda x: -x["percentile"]) if m["higher_is_better"] is not None][:3]
                watch = [m["label"] for m in sorted(metrics, key=lambda x: x["percentile"]) if m["higher_is_better"] is not None][:2]
                return {
                    "level": "neighbourhood",
                    "area_label": str(target["area_name"]),
                    "ward_number": target.get("ward_number"),
                    "neighbourhood_name": str(target["area_name"]),
                    "area_km2": float(target["area_km2"]),
                    "total_areas": len(matrix),
                    "overall_score": overall,
                    "metrics": metrics,
                    "strengths": strengths,
                    "watch_areas": watch,
                    "sources": [
                        "City of Toronto Open Data (Collisions, Cycling, Housing, Solid Waste, Watermains, Parks)",
                        "Toronto Police Service Major Crime Indicators",
                        "Ontario Ministry of Health",
                    ],
                }

            w_num = int(ward_number) if ward_number is not None else 10
            matrix = _ward_domain_matrix(cur)
            target = next((r for r in matrix if int(r["ward_number"]) == w_num), matrix[0])
            metrics = _build_scored_metrics(target, matrix, is_ward=True)
            scored = [m["percentile"] for m in metrics if m["higher_is_better"] is not None]
            overall = int(round(sum(scored) / len(scored))) if scored else 50
            strengths = [m["label"] for m in sorted(metrics, key=lambda x: -x["percentile"]) if m["higher_is_better"] is not None][:3]
            watch = [m["label"] for m in sorted(metrics, key=lambda x: x["percentile"]) if m["higher_is_better"] is not None][:2]
            return {
                "level": "ward",
                "area_label": f"Ward {target['ward_number']}: {target['ward_name']}",
                "ward_number": int(target["ward_number"]),
                "neighbourhood_name": None,
                "area_km2": float(target["area_km2"]),
                "total_areas": len(matrix),
                "overall_score": overall,
                "metrics": metrics,
                "strengths": strengths,
                "watch_areas": watch,
                "sources": [
                    "City of Toronto Open Data (Collisions, Cycling, Housing, Solid Waste, 311, Parks)",
                    "Toronto Police Service Major Crime Indicators",
                    "Ontario Ministry of Health",
                ],
            }


def compare_two_areas(
    *,
    level: str,
    area_a: str,
    area_b: str,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Compare any 2 Toronto Wards or 2 Neighbourhoods side-by-side across all 8 civic domains."""
    use_nbhd = str(level).strip().lower() == "neighbourhood"
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if use_nbhd:
                matrix = _neighbourhood_domain_matrix(cur)
                row_a = next((r for r in matrix if str(r["area_name"]).lower() == area_a.strip().lower()), matrix[0])
                row_b = next((r for r in matrix if str(r["area_name"]).lower() == area_b.strip().lower()), matrix[1])
                lbl_a = str(row_a["area_name"])
                lbl_b = str(row_b["area_name"])
                specs = _domain_specs(is_ward=False)
                ma = {m["id"]: m for m in _build_scored_metrics(row_a, matrix, is_ward=False)}
                mb = {m["id"]: m for m in _build_scored_metrics(row_b, matrix, is_ward=False)}
            else:
                matrix = _ward_domain_matrix(cur)
                wa = int(area_a) if str(area_a).strip().isdigit() else 10
                wb = int(area_b) if str(area_b).strip().isdigit() else 14
                row_a = next((r for r in matrix if int(r["ward_number"]) == wa), matrix[0])
                row_b = next((r for r in matrix if int(r["ward_number"]) == wb), matrix[1])
                lbl_a = f"Ward {row_a['ward_number']}: {row_a['ward_name']}"
                lbl_b = f"Ward {row_b['ward_number']}: {row_b['ward_name']}"
                specs = _domain_specs(is_ward=True)
                ma = {m["id"]: m for m in _build_scored_metrics(row_a, matrix, is_ward=True)}
                mb = {m["id"]: m for m in _build_scored_metrics(row_b, matrix, is_ward=True)}

    rows: list[dict[str, Any]] = []
    for spec in specs:
        fid = spec["id"]
        va = float(ma[fid]["value"])
        vb = float(mb[fid]["value"])
        diff = round(va - vb, spec["decimals"]) if spec["decimals"] > 0 else int(round(va - vb))
        rows.append(
            {
                "id": fid,
                "pillar": spec["pillar"],
                "label": spec["label"],
                "value_a": ma[fid]["value"],
                "value_b": mb[fid]["value"],
                "display_a": ma[fid]["display_value"],
                "display_b": mb[fid]["display_value"],
                "rank_a": ma[fid]["rank"],
                "rank_b": mb[fid]["rank"],
                "percentile_a": ma[fid]["percentile"],
                "percentile_b": mb[fid]["percentile"],
                "diff": diff,
                "higher_is_better": spec["higher_is_better"],
            }
        )

    return {
        "level": "neighbourhood" if use_nbhd else "ward",
        "area_a": area_a,
        "area_b": area_b,
        "label_a": lbl_a,
        "label_b": lbl_b,
        "area_km2_a": float(row_a["area_km2"]),
        "area_km2_b": float(row_b["area_km2"]),
        "total_areas": len(matrix),
        "metrics": rows,
        "sources": [
            "City of Toronto Open Data",
            "Toronto Police Service Major Crime Indicators",
            "Ontario Ministry of Health",
        ],
    }
