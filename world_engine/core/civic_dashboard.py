"""Read-Only Analytics Engine for the Toronto Civic Operations Dashboard.

Every KPI, time series, ranking, choropleth value, and map feature is computed
directly from verified official datasets in PostGIS (`127.0.0.1:5433`) plus
live official adapters (Road Restrictions XML v3, TTC GTFS-RT, Bike Share GBFS,
RESCU Traffic Cameras). Zero synthetic data or extrapolated ward splits.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import math
from typing import Any

from world_engine.core.bikeshare_live import get_live_bikeshare_feed
from world_engine.core.jurisdictions import (
    DEFAULT_JURISDICTION_ID,
    build_planned_pillar_response,
    get_jurisdictions_catalog,
    resolve_jurisdiction,
)
from world_engine.core.road_restrictions_live import load_citywide_road_restrictions_cached
from world_engine.core.er_wait_times import get_er_wait_times_summary
from world_engine.core.live_transit import get_live_ttc_feed
from world_engine.db import get_connection

_DASHBOARD_DATASET_IDS = (
    "toronto-city-wards",
    "toronto-ksi-collisions",
    "toronto-cycling-network",
    "toronto-traffic-volumes",
    "toronto-ttc-subway-delays",
    "toronto-ttc-bus-delays",
    "toronto-ttc-streetcar-delays",
    "toronto-ttc-lrt-delays",
    "toronto-ttc-ridership",
    "toronto-litter-bins",
    "toronto-street-receptacles",
    "toronto-park-waste-assets",
    "toronto-waste-schedule",
    "toronto-311-requests",
    "toronto-watermain-breaks",
    "toronto-bridges",
    "toronto-capital-budget",
    "ontario-general-hospitals",
    "ontario-mohserlo",
    "toronto-ambulance-stations",
    "toronto-ems-response-time",
    "toronto-prehospital-metrics",
    "ontario-health-ed-wait-times",
    "toronto-green-spaces",
    "toronto-park-facilities",
    "toronto-street-trees",
    "eccc-climate-daily",
    "eccc-aqhi-realtime",
    "eccc-hydrometric-realtime",
    "toronto-beaches-water-quality",
    "toronto-rentsafe-evaluations",
    "toronto-short-term-rentals",
    "toronto-dinesafe",
    "toronto-operating-budget",
    "toronto-childcare-centres",
    "toronto-school-locations",
    "toronto-library-branches",
    "toronto-library-usage",
    "toronto-council-voting-record",
    "toronto-lobbyist-registry",
)

MIN_DASHBOARD_YEAR = 2016


def _resolve_dataset_years(
    cur: Any,
    bounds_sql: str,
    year_from: int | None,
    year_to: int | None,
    *,
    label: str = "Dataset",
    min_floor: int = MIN_DASHBOARD_YEAR,
) -> tuple[int | None, int | None, str | None]:
    """Clamp queries to MIN_DASHBOARD_YEAR and fall back to a dataset's start/end year when empty."""
    cur.execute(bounds_sql, (min_floor,))
    row = cur.fetchone() or {}
    mn, mx = row.get("mn"), row.get("mx")
    if mn is None:
        return year_from, year_to, None
    ds_min = max(int(min_floor), int(mn))
    ds_max = int(mx) if mx is not None else ds_min
    if year_from is None and year_to is None:
        return ds_min, None, None
    eff_from = max(int(year_from), min_floor) if year_from is not None else ds_min
    eff_to = int(year_to) if year_to is not None else ds_max
    if eff_to < ds_min:
        return ds_min, ds_min, f"{label} starts in {ds_min}. Showing {ds_min}."
    if eff_from > ds_max:
        return ds_max, ds_max, f"{label} is published through {ds_max}. Showing {ds_max}."
    return max(eff_from, ds_min), min(eff_to, ds_max), None


def _merge_notes(base_note: str | None, extra_notes: list[str]) -> str | None:
    parts: list[str] = []
    if base_note:
        parts.append(base_note.strip())
    for note in extra_notes:
        clean = note.strip()
        if clean and clean not in parts:
            parts.append(clean)
    return " ".join(parts) if parts else None


_TTC_CAUSE_MAP = {
    "on diversion": "Diversion",
    "diversion": "Diversion",
    "other": "Other",
    "no operator available": "No Operator Available",
    "used as shuttle bus": "Used as Shuttle Bus",
    "general delay": "General Delay",
    "mechanical": "Mechanical",
    "operations - operator": "Operations - Operator",
    "investigation": "Investigation",
    "utilized off route": "Utilized Off Route",
    "late leaving garage": "Late Leaving Garage",
    "emergency services": "Emergency Services",
    "held by": "Held By",
    "security": "Security",
    "operations": "Operations",
    "collision - ttc": "Collision - TTC",
    "road blocked - non-ttc collision": "Road Blocked - Non-TTC Collision",
}


def _normalize_ttc_cause(raw: str | None) -> str:
    clean = " ".join(str(raw or "Unspecified").split()).strip()
    if not clean:
        return "Unspecified"
    mapped = _TTC_CAUSE_MAP.get(clean.lower())
    if mapped:
        return mapped
    return clean.title() if clean.isupper() else clean


def _num(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (ValueError, TypeError):
        return default


def _safe_float_opt(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (ValueError, TypeError):
        return None


def _pct_delta(curr: float, prev: float) -> float | None:
    if prev <= 0 or not math.isfinite(curr) or not math.isfinite(prev):
        return None
    return round(((curr - prev) / prev) * 100.0, 1)


def _get_dataset_receipts(cur: Any, ids: tuple[str, ...] | None = None) -> dict[str, dict[str, Any]]:
    target = ids or _DASHBOARD_DATASET_IDS
    cur.execute(
        """
        SELECT dataset_id, provider, title, source_url, license,
               LEFT(content_sha256, 16) AS sha256_prefix,
               source_crs, retrieved_at, quality_notes
        FROM datasets
        WHERE dataset_id = ANY(%s)
        ORDER BY dataset_id
        """,
        (list(target),),
    )
    out: dict[str, dict[str, Any]] = {}
    for row in cur.fetchall():
        out[str(row["dataset_id"])] = {
            "dataset_id": row["dataset_id"],
            "provider": row["provider"],
            "title": row["title"],
            "source_url": row["source_url"],
            "license": row["license"],
            "sha256_prefix": row["sha256_prefix"],
            "source_crs": row["source_crs"],
            "retrieved_at": row["retrieved_at"].isoformat() if row["retrieved_at"] else None,
            "quality_notes": row["quality_notes"],
        }
    return out


def _prov(receipts: dict[str, dict[str, Any]], dataset_id: str, coverage: str) -> dict[str, Any]:
    r = receipts.get(dataset_id) or {}
    return {
        "dataset_id": dataset_id,
        "source": r.get("provider") or "City of Toronto Open Data",
        "title": r.get("title") or dataset_id,
        "coverage": coverage,
        "synced_at": r.get("retrieved_at"),
        "sha256_prefix": r.get("sha256_prefix"),
        "source_url": r.get("source_url"),
    }


def _year_bounds_clause(col: str, year_from: int | None, year_to: int | None) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if year_from is not None:
        clauses.append(f"{col} >= %s")
        params.append(int(year_from))
    if year_to is not None:
        clauses.append(f"{col} <= %s")
        params.append(int(year_to))
    return (" AND ".join(clauses), params)


def _traffic_camera_count(dsn: str | None = None) -> int:
    try:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.traffic_cameras') AS reg")
                if not (cur.fetchone() or {}).get("reg"):
                    return 0
                cur.execute("SELECT COUNT(*)::int AS cnt FROM traffic_cameras")
                return int((cur.fetchone() or {}).get("cnt") or 0)
    except Exception:
        return 0


def _live_ops_snapshot(*, force_refresh: bool = False) -> dict[str, Any]:
    """Gather lightweight live ops strip across Road Restrictions, TTC, Bike Share, and Traffic Cams."""
    roads_data = load_citywide_road_restrictions_cached()
    items = roads_data.get("items") or []
    impact_counts = roads_data.get("impact_counts") or {}
    road_receipt = roads_data.get("receipt") or {}
    high_impact = int(impact_counts.get("High") or 0)

    ttc = get_live_ttc_feed(force_refresh=force_refresh)
    bikeshare = get_live_bikeshare_feed(force_refresh=force_refresh, limit=0)
    cam_total = _traffic_camera_count()

    return {
        "road_restrictions": {
            "active_total": int(roads_data.get("total") or len(items)),
            "high_impact": high_impact,
            "synced_at": road_receipt.get("retrieved_at"),
            "status": "live" if items else "unavailable",
        },
        "ttc": {
            "active_vehicles": int(ttc.get("total_vehicles") or len(ttc.get("vehicles") or [])),
            "active_alerts": int(ttc.get("total_alerts") or len(ttc.get("alerts") or [])),
            "status": ttc.get("live_status") or "unavailable",
            "fetched_at": ttc.get("fetched_at"),
        },
        "bikeshare": {
            "stations_total": int((bikeshare.get("summary") or {}).get("stations_total") or 0),
            "bikes_available": int((bikeshare.get("summary") or {}).get("bikes_available") or 0),
            "ebikes_available": int((bikeshare.get("summary") or {}).get("ebikes_available") or 0),
            "docks_available": int((bikeshare.get("summary") or {}).get("docks_available") or 0),
            "status": bikeshare.get("source_status") or "unavailable",
            "fetched_at": bikeshare.get("fetched_at"),
        },
        "traffic_cameras": {
            "total": cam_total,
            "status": "live" if cam_total > 0 else "unavailable",
        },
    }


def _ward_geojson_featurecollection(cur: Any) -> dict[str, Any]:
    cur.execute(
        """
        SELECT ward_number, ward_name, ward_short_code, area_km2,
               centroid_lon, centroid_lat,
               ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom_4326, 0.0008), 5) AS geom_json
        FROM toronto_wards
        ORDER BY ward_number
        """
    )
    features = []
    for row in cur.fetchall():
        features.append(
            {
                "type": "Feature",
                "id": int(row["ward_number"]),
                "properties": {
                    "ward_number": int(row["ward_number"]),
                    "ward_name": row["ward_name"],
                    "ward_short_code": row["ward_short_code"],
                    "area_km2": round(_num(row["area_km2"]), 2),
                    "centroid_lon": _num(row["centroid_lon"]),
                    "centroid_lat": _num(row["centroid_lat"]),
                },
                "geometry": json.loads(row["geom_json"]) if row["geom_json"] else None,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _neighbourhood_geojson_featurecollection(cur: Any) -> dict[str, Any]:
    cur.execute(
        """
        SELECT n.area_code, n.area_name, n.area_km2, n.centroid_lon, n.centroid_lat,
               w.ward_number,
               ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Transform(n.geom_2952, 4326), 0.0004), 5) AS geom_json
        FROM toronto_neighbourhoods n
        LEFT JOIN LATERAL (
            SELECT w2.ward_number
            FROM toronto_wards w2
            WHERE ST_Intersects(ST_PointOnSurface(n.geom_2952), w2.geom_2952)
            LIMIT 1
        ) w ON TRUE
        ORDER BY n.area_name
        """
    )
    features = []
    for row in cur.fetchall():
        features.append(
            {
                "type": "Feature",
                "id": str(row["area_code"]),
                "properties": {
                    "area_code": str(row["area_code"]),
                    "area_name": str(row["area_name"]),
                    "area_km2": round(_num(row["area_km2"]), 2),
                    "centroid_lon": _num(row["centroid_lon"]),
                    "centroid_lat": _num(row["centroid_lat"]),
                    "ward_number": int(row["ward_number"]) if row.get("ward_number") is not None else None,
                },
                "geometry": json.loads(row["geom_json"]) if row["geom_json"] else None,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _resolve_neighbourhood_ward(cur: Any, neighbourhood: str | None) -> tuple[str | None, int | None]:
    if not neighbourhood:
        return None, None
    name = neighbourhood.strip()
    if not name:
        return None, None
    cur.execute(
        """
        SELECT n.area_name, w.ward_number
        FROM toronto_neighbourhoods n
        LEFT JOIN LATERAL (
            SELECT w2.ward_number
            FROM toronto_wards w2
            WHERE ST_Intersects(ST_PointOnSurface(n.geom_2952), w2.geom_2952)
            LIMIT 1
        ) w ON TRUE
        WHERE LOWER(n.area_name) = LOWER(%s)
        LIMIT 1
        """,
        (name,),
    )
    row = cur.fetchone()
    if not row:
        return name, None
    return str(row["area_name"]), (int(row["ward_number"]) if row.get("ward_number") is not None else None)


def get_dashboard_meta(
    dsn: str | None = None,
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
) -> dict[str, Any]:
    """Return wards GeoJSON, neighbourhoods GeoJSON & list, jurisdictions catalog, year bounds, and dataset receipts."""
    active_jur = resolve_jurisdiction(jurisdiction_id)
    jur_catalog = get_jurisdictions_catalog(dsn)
    is_toronto_meta = active_jur["jurisdiction_id"] == DEFAULT_JURISDICTION_ID
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if is_toronto_meta:
                wards_fc = _ward_geojson_featurecollection(cur)
                wards_list = [f["properties"] for f in wards_fc["features"]]
                nbhds_fc = _neighbourhood_geojson_featurecollection(cur)
                nbhd_items = [
                    {
                        "area_code": f["properties"]["area_code"],
                        "area_name": f["properties"]["area_name"],
                        "ward_number": f["properties"]["ward_number"],
                        "area_km2": f["properties"]["area_km2"],
                    }
                    for f in nbhds_fc["features"]
                ]
                neighbourhoods = [i["area_name"] for i in nbhd_items]
            elif active_jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
                from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_city_wards_meta
                if active_jur["jurisdiction_id"] in MUNICIPAL_CITIES:
                    wards_list, wards_fc = get_city_wards_meta(active_jur["jurisdiction_id"], dsn=dsn)
                else:
                    wards_fc = {"type": "FeatureCollection", "features": []}
                    wards_list = []
                nbhds_fc = {"type": "FeatureCollection", "features": []}
                nbhd_items = []
                neighbourhoods = []

            cur.execute("SELECT DISTINCT year::int AS y FROM civic_ksi_collisions WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            ksi_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT year::int AS y FROM civic_ttc_delays WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            ttc_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT year::int AS y FROM civic_ttc_ridership WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            ridership_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT year::int AS y FROM civic_311_monthly_summary WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            sr_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT year::int AS y FROM civic_waste_schedule_summary WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            sched_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT break_year::int AS y FROM civic_watermain_breaks WHERE break_year IS NOT NULL ORDER BY y DESC")
            wm_years = [int(r["y"]) for r in cur.fetchall()]
            wm_years_recent = [y for y in wm_years if y >= MIN_DASHBOARD_YEAR]
            cur.execute("SELECT DISTINCT year::int AS y FROM civic_ems_performance WHERE year >= %s ORDER BY y DESC", (MIN_DASHBOARD_YEAR,))
            ems_years = [int(r["y"]) for r in cur.fetchall()]
            cur.execute(
                """
                SELECT DISTINCT LEFT(period_key, 4)::int AS y
                FROM civic_er_wait_times
                WHERE period_key ~ '^[0-9]{4}'
                  AND LEFT(period_key, 4)::int >= %s
                ORDER BY y DESC
                """,
                (MIN_DASHBOARD_YEAR,),
            )
            er_years = [int(r["y"]) for r in cur.fetchall()]

            safety_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_safety_monthly') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    "SELECT DISTINCT year::int AS y FROM civic_safety_monthly WHERE year >= %s ORDER BY y DESC",
                    (MIN_DASHBOARD_YEAR,),
                )
                safety_years = [int(r["y"]) for r in cur.fetchall()]

            housing_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_shelter_flow') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    "SELECT DISTINCT year::int AS y FROM civic_shelter_flow WHERE year >= %s ORDER BY y DESC",
                    (MIN_DASHBOARD_YEAR,),
                )
                housing_years = [int(r["y"]) for r in cur.fetchall()]

            climate_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT DISTINCT year::int AS y
                    FROM civic_climate_monthly
                    WHERE jurisdiction_id = %s AND year >= %s
                    ORDER BY y DESC
                    """,
                    (active_jur["jurisdiction_id"], MIN_DASHBOARD_YEAR),
                )
                climate_years = [int(r["y"]) for r in cur.fetchall()]

            renters_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_dinesafe_ward_summary') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT DISTINCT year::int AS y
                    FROM civic_dinesafe_ward_summary
                    WHERE jurisdiction_id = %s AND year >= %s
                    ORDER BY y DESC
                    """,
                    (active_jur["jurisdiction_id"], MIN_DASHBOARD_YEAR),
                )
                renters_years = [int(r["y"]) for r in cur.fetchall()]

            finances_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_operating_budget') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    "SELECT DISTINCT year::int AS y FROM civic_operating_budget WHERE year >= %s ORDER BY y DESC",
                    (MIN_DASHBOARD_YEAR,),
                )
                finances_years = [int(r["y"]) for r in cur.fetchall()]

            education_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_library_annual') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    "SELECT DISTINCT year::int AS y FROM civic_library_annual WHERE year >= %s ORDER BY y DESC",
                    (MIN_DASHBOARD_YEAR,),
                )
                education_years = [int(r["y"]) for r in cur.fetchall()]

            governance_years: list[int] = []
            cur.execute("SELECT to_regclass('public.civic_council_votes_annual') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    "SELECT DISTINCT year::int AS y FROM civic_council_votes_annual WHERE year >= %s ORDER BY y DESC",
                    (MIN_DASHBOARD_YEAR,),
                )
                governance_years = [int(r["y"]) for r in cur.fetchall()]

            available_years = sorted(
                set(ksi_years)
                | set(ttc_years)
                | set(ridership_years)
                | set(sr_years)
                | set(ems_years)
                | set(er_years)
                | set(safety_years)
                | set(housing_years)
                | set(climate_years)
                | set(renters_years)
                | set(finances_years)
                | set(education_years)
                | set(governance_years),
                reverse=True,
            )
            pillar_years = {
                "overview": available_years if active_jur["jurisdiction_id"] == DEFAULT_JURISDICTION_ID else climate_years,
                "roads": ksi_years,
                "transit": sorted(set(ttc_years) | set(ridership_years), reverse=True),
                "waste": sorted(set(sr_years) | set(sched_years), reverse=True),
                "infrastructure": sorted(set(sr_years) | set(wm_years_recent), reverse=True),
                "hospitals": sorted(set(ems_years) | set(er_years), reverse=True),
                "parks": [],
                "safety": safety_years,
                "housing": housing_years,
                "climate": climate_years,
                "renters": renters_years,
                "finances": finances_years,
                "education": education_years,
                "governance": governance_years,
            }

            ksi_yr = {"mn": min(ksi_years) if ksi_years else None, "mx": max(ksi_years) if ksi_years else None}
            ttc_yr = {"mn": min(ttc_years) if ttc_years else None, "mx": max(ttc_years) if ttc_years else None}
            sr_yr = {"mn": min(sr_years) if sr_years else None, "mx": max(sr_years) if sr_years else None}
            wm_yr = {"mn": min(wm_years) if wm_years else None, "mx": max(wm_years) if wm_years else None}
            ems_yr = {"mn": min(ems_years) if ems_years else None, "mx": max(ems_years) if ems_years else None}

            cur.execute("SELECT * FROM datasets WHERE dataset_id <> 'toronto-ase-cameras' ORDER BY retrieved_at DESC NULLS LAST, dataset_id")
            all_datasets = [
                {
                    "dataset_id": r["dataset_id"],
                    "provider": r["provider"],
                    "title": r["title"],
                    "source_url": r["source_url"],
                    "license": r["license"],
                    "sha256_prefix": str(r["content_sha256"] or "")[:16],
                    "source_crs": r["source_crs"],
                    "retrieved_at": r["retrieved_at"].isoformat() if r["retrieved_at"] else None,
                    "quality_notes": r["quality_notes"],
                }
                for r in cur.fetchall()
            ]

    return {
        "wards": wards_list,
        "wards_geojson": wards_fc,
        "neighbourhoods": neighbourhoods,
        "neighbourhood_items": nbhd_items,
        "neighbourhoods_geojson": nbhds_fc,
        "available_years": available_years,
        "pillar_years": pillar_years,
        "year_ranges": {
            "ksi": {"min": ksi_yr.get("mn"), "max": ksi_yr.get("mx")},
            "transit": {"min": ttc_yr.get("mn"), "max": ttc_yr.get("mx")},
            "requests_311": {"min": sr_yr.get("mn"), "max": sr_yr.get("mx")},
            "watermain": {"min": wm_yr.get("mn"), "max": wm_yr.get("mx")},
            "ems": {"min": ems_yr.get("mn"), "max": ems_yr.get("mx")},
        },
        "datasets": all_datasets,
        "live_ops": _live_ops_snapshot(),
        "active_jurisdiction": active_jur,
        "jurisdictions": jur_catalog["jurisdictions"],
        "coverage_summary": jur_catalog["coverage_summary"],
    }


def get_dashboard_overview(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Cross-pillar Executive Overview + 25-Ward & 158-Neighbourhood Scorecards + real civic signals."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase3_pillars import get_pillar_climate

        clim = get_pillar_climate(
            jurisdiction_id=jur["jurisdiction_id"],
            year_from=year_from,
            year_to=year_to,
            dsn=dsn,
        )
        if clim.get("coverage_status") == "planned":
            return build_planned_pillar_response("overview", jur)
        signals: list[dict[str, Any]] = []
        aqhi_list = clim.get("aqhi_live") or []
        if aqhi_list:
            top_a = aqhi_list[0]
            signals.append(
                {
                    "pillar": "climate",
                    "severity": "good" if (top_a.get("aqhi_value") or 0) <= 3 else "warn",
                    "title": f"Air Quality in {jur['name']}: AQHI {top_a.get('aqhi_value')} ({top_a.get('risk_level')})",
                    "detail": f"Live ECCC station {top_a.get('location_name')}.",
                    "ward_number": None,
                }
            )
        gauges = clim.get("hydrometric_gauges") or []
        if gauges:
            g0 = gauges[0]
            signals.append(
                {
                    "pillar": "climate",
                    "severity": "info",
                    "title": f"Watershed gauge {g0.get('station_name')}",
                    "detail": f"Water level {g0.get('water_level_m') or '—'} m · Discharge {g0.get('discharge_cms') or '—'} m³/s.",
                    "ward_number": None,
                }
            )
        from world_engine.core.phase_on1_multicity import get_non_toronto_overview_kpis
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_gta_overview_ward_scorecard
        overview_kpis = get_non_toronto_overview_kpis(jur, clim.get("kpis") or [], dsn=dsn)
        gta_ward_scorecard = (
            get_gta_overview_ward_scorecard(jur["jurisdiction_id"], dsn=dsn)
            if jur["jurisdiction_id"] in MUNICIPAL_CITIES
            else []
        )
        on_flag = jur.get("province_code") == "ON"
        if not gta_ward_scorecard:
            signals.append(
                {
                    "pillar": "overview",
                    "severity": "info",
                    "title": f"{jur['name']} local ward data coming soon",
                    "detail": (
                        f"{'Ontario Health ERs, municipal finances, ' if on_flag else ''}"
                        f"housing, crime & climate data are live via {jur['official_portal_url']}."
                    ),
                    "ward_number": None,
                }
            )
        return {
            "coverage_status": "federal_provincial",
            "jurisdiction": jur,
            "scope": {
                "jurisdiction_id": jur["jurisdiction_id"],
                "ward_number": ward_number,
                "neighbourhood": None,
                "containing_ward": None,
                "year_from": clim["scope"].get("year_from"),
                "year_to": clim["scope"].get("year_to"),
                "note": (
                    f"{jur['name']}, {jur['province_code']} local ward boundaries, parkland, cycling routes, community facilities"
                    + (", and transit" if jur["pillar_coverage"].get("transit") == "live" else "")
                    + " are live alongside provincial and national feeds."
                    if gta_ward_scorecard
                    else (
                        f"{jur['name']}, {jur['province_code']} is live for provincial and national indicators."
                    )
                ),
            },
            "live_ops": _live_ops_snapshot(),
            "kpis": overview_kpis,
            "ward_scorecard": [],
            "gta_ward_scorecard": gta_ward_scorecard,
            "neighbourhood_scorecard": [],
            "signals": signals,
            "provenance": (clim.get("provenance") or {}).get("climate"),
        }

    live = _live_ops_snapshot()
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(cur)
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_name else ward_number

            ksi_y0, ksi_y1, ksi_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ksi_collisions WHERE year >= %s",
                year_from,
                year_to,
                label="Collision records",
            )
            sr_y0, sr_y1, sr_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_311_monthly_summary WHERE year >= %s",
                year_from,
                year_to,
                label="311 Service Requests",
            )
            ttc_y0, ttc_y1, ttc_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ttc_delays WHERE year >= %s",
                year_from,
                year_to,
                label="TTC delay records",
            )
            ov_fallback_notes = [n for n in (ksi_note, ttc_note, sr_note) if n]

            # Per-ward scorecard combining all 6 pillars
            cur.execute(
                """
                WITH w AS (
                    SELECT ward_number, ward_name, area_km2 FROM toronto_wards
                ),
                ksi AS (
                    SELECT ward_number,
                           COUNT(*)::int AS ksi_total,
                           COUNT(*) FILTER (WHERE acclass ILIKE 'Fatal%%')::int AS ksi_fatal
                    FROM civic_ksi_collisions
                    WHERE ward_number IS NOT NULL
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY ward_number
                ),
                waste AS (
                    SELECT ward_number, COUNT(*)::int AS waste_bins
                    FROM civic_waste_assets WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                sr AS (
                    SELECT ward_number,
                           SUM(request_count)::int AS requests_311,
                           SUM(request_count) FILTER (WHERE division ILIKE '%%Solid Waste%%')::int AS waste_311,
                           SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled'))::int AS open_311
                    FROM civic_311_monthly_summary
                    WHERE ward_number BETWEEN 1 AND 25
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY ward_number
                ),
                wm AS (
                    SELECT ward_number, COUNT(*)::int AS watermain_breaks
                    FROM civic_watermain_breaks WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                br AS (
                    SELECT ward_number, COUNT(*)::int AS bridges
                    FROM civic_bridges WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                hlth AS (
                    SELECT ward_number,
                           COUNT(*)::int AS health_facilities,
                           COUNT(*) FILTER (WHERE facility_type = 'hospital')::int AS hospitals,
                           COUNT(*) FILTER (WHERE facility_type = 'ambulance_station')::int AS ambulance_stations
                    FROM civic_health_facilities WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                gs AS (
                    SELECT ward_number,
                           ROUND((SUM(area_m2) / 10000.0)::numeric, 1)::float AS parkland_ha
                    FROM civic_green_spaces WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                pf AS (
                    SELECT ward_number, COUNT(*)::int AS park_facilities
                    FROM civic_park_facilities WHERE ward_number IS NOT NULL GROUP BY ward_number
                ),
                tr AS (
                    SELECT ward_number, SUM(tree_count)::int AS street_trees
                    FROM civic_street_trees_ward_summary WHERE ward_number BETWEEN 1 AND 25 GROUP BY ward_number
                )
                SELECT
                    w.ward_number,
                    w.ward_name,
                    ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                    COALESCE(ksi.ksi_total, 0) AS ksi_total,
                    COALESCE(ksi.ksi_fatal, 0) AS ksi_fatal,
                    0::int AS ase_cameras,
                    COALESCE(waste.waste_bins, 0) AS waste_bins,
                    COALESCE(sr.requests_311, 0) AS requests_311,
                    COALESCE(sr.waste_311, 0) AS waste_311,
                    COALESCE(sr.open_311, 0) AS open_311,
                    COALESCE(wm.watermain_breaks, 0) AS watermain_breaks,
                    COALESCE(br.bridges, 0) AS bridges,
                    COALESCE(hlth.health_facilities, 0) AS health_facilities,
                    COALESCE(hlth.hospitals, 0) AS hospitals,
                    COALESCE(hlth.ambulance_stations, 0) AS ambulance_stations,
                    COALESCE(gs.parkland_ha, 0.0) AS parkland_ha,
                    CASE WHEN w.area_km2 > 0 THEN ROUND(((COALESCE(gs.parkland_ha, 0.0) / 100.0) / w.area_km2 * 100.0)::numeric, 1)::float ELSE 0.0 END AS parkland_pct,
                    COALESCE(pf.park_facilities, 0) AS park_facilities,
                    COALESCE(tr.street_trees, 0) AS street_trees
                FROM w
                LEFT JOIN ksi ON ksi.ward_number = w.ward_number
                LEFT JOIN waste ON waste.ward_number = w.ward_number
                LEFT JOIN sr ON sr.ward_number = w.ward_number
                LEFT JOIN wm ON wm.ward_number = w.ward_number
                LEFT JOIN br ON br.ward_number = w.ward_number
                LEFT JOIN hlth ON hlth.ward_number = w.ward_number
                LEFT JOIN gs ON gs.ward_number = w.ward_number
                LEFT JOIN pf ON pf.ward_number = w.ward_number
                LEFT JOIN tr ON tr.ward_number = w.ward_number
                ORDER BY w.ward_number
                """,
                (ksi_y0, ksi_y0, ksi_y1, ksi_y1, sr_y0, sr_y0, sr_y1, sr_y1),
            )
            ward_scorecard = [dict(r) for r in cur.fetchall()]

            # Per-neighbourhood scorecard (all 158 official Toronto neighbourhoods)
            cur.execute(
                """
                WITH n AS (
                    SELECT area_code, area_name, area_km2, active_permits, total_apps,
                           (SELECT w2.ward_number FROM toronto_wards w2 WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w2.geom_2952) LIMIT 1) AS ward_number
                    FROM toronto_neighbourhoods tn
                ),
                ksi AS (
                    SELECT neighbourhood_name,
                           COUNT(*)::int AS ksi_total,
                           COUNT(*) FILTER (WHERE acclass ILIKE 'Fatal%%')::int AS ksi_fatal
                    FROM civic_ksi_collisions
                    WHERE neighbourhood_name IS NOT NULL
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY neighbourhood_name
                ),
                waste AS (
                    SELECT neighbourhood_name, COUNT(*)::int AS waste_bins
                    FROM civic_waste_assets WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ),
                wm AS (
                    SELECT neighbourhood_name, COUNT(*)::int AS watermain_breaks
                    FROM civic_watermain_breaks WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ),
                br AS (
                    SELECT neighbourhood_name, COUNT(*)::int AS bridges
                    FROM civic_bridges WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ),
                hlth AS (
                    SELECT neighbourhood_name,
                           COUNT(*)::int AS health_facilities,
                           COUNT(*) FILTER (WHERE facility_type = 'hospital')::int AS hospitals,
                           COUNT(*) FILTER (WHERE facility_type = 'ambulance_station')::int AS ambulance_stations
                    FROM civic_health_facilities WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ),
                gs AS (
                    SELECT neighbourhood_name,
                           ROUND((SUM(area_m2) / 10000.0)::numeric, 1)::float AS parkland_ha
                    FROM civic_green_spaces WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ),
                pf AS (
                    SELECT neighbourhood_name, COUNT(*)::int AS park_facilities
                    FROM civic_park_facilities WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                )
                SELECT
                    n.area_code,
                    n.area_name,
                    n.ward_number,
                    ROUND(n.area_km2::numeric, 2)::float AS area_km2,
                    COALESCE(ksi.ksi_total, 0) AS ksi_total,
                    COALESCE(ksi.ksi_fatal, 0) AS ksi_fatal,
                    0::int AS ase_cameras,
                    COALESCE(waste.waste_bins, 0) AS waste_bins,
                    COALESCE(wm.watermain_breaks, 0) AS watermain_breaks,
                    COALESCE(br.bridges, 0) AS bridges,
                    COALESCE(hlth.health_facilities, 0) AS health_facilities,
                    COALESCE(hlth.hospitals, 0) AS hospitals,
                    COALESCE(hlth.ambulance_stations, 0) AS ambulance_stations,
                    COALESCE(gs.parkland_ha, 0.0) AS parkland_ha,
                    CASE WHEN n.area_km2 > 0 THEN ROUND(((COALESCE(gs.parkland_ha, 0.0) / 100.0) / n.area_km2 * 100.0)::numeric, 1)::float ELSE 0.0 END AS parkland_pct,
                    COALESCE(pf.park_facilities, 0) AS park_facilities,
                    COALESCE(n.active_permits, 0)::int AS active_permits,
                    COALESCE(n.total_apps, 0)::int AS total_apps
                FROM n
                LEFT JOIN ksi ON ksi.neighbourhood_name = n.area_name
                LEFT JOIN waste ON waste.neighbourhood_name = n.area_name
                LEFT JOIN wm ON wm.neighbourhood_name = n.area_name
                LEFT JOIN br ON br.neighbourhood_name = n.area_name
                LEFT JOIN hlth ON hlth.neighbourhood_name = n.area_name
                LEFT JOIN gs ON gs.neighbourhood_name = n.area_name
                LEFT JOIN pf ON pf.neighbourhood_name = n.area_name
                ORDER BY n.area_name
                """,
                (ksi_y0, ksi_y0, ksi_y1, ksi_y1),
            )
            neighbourhood_scorecard = [dict(r) for r in cur.fetchall()]

            # Totals for active scope (single neighbourhood, single ward, or citywide)
            scoped_wards = (
                [w for w in ward_scorecard if w["ward_number"] == eff_ward]
                if eff_ward is not None
                else ward_scorecard
            )
            scoped_nbhd = (
                next((x for x in neighbourhood_scorecard if x["area_name"].lower() == nbhd_name.lower()), None)
                if nbhd_name
                else None
            )

            if scoped_nbhd:
                sum_ksi = scoped_nbhd["ksi_total"]
                sum_fatal = scoped_nbhd["ksi_fatal"]
                sum_waste_bins = scoped_nbhd["waste_bins"]
                sum_health = scoped_nbhd["health_facilities"]
                sum_hospitals = scoped_nbhd["hospitals"]
                sum_parkland_ha = scoped_nbhd["parkland_ha"]
                parkland_pct = scoped_nbhd["parkland_pct"]
                nbhd_scope_note = (
                    f"Showing exact neighbourhood counts for {nbhd_name}. "
                    + (f"Ward-only datasets (311 requests, street trees) show containing Ward {eff_ward} context. " if eff_ward else "")
                    + "TTC delays, EMS compliance & Capital Budget are citywide."
                )
                sr_sub_suffix = f" · Ward {eff_ward} (ward-only)" if eff_ward else ""
                trees_label = f"Ward {eff_ward} trees" if eff_ward else "street trees"
            else:
                sum_ksi = sum(w["ksi_total"] for w in scoped_wards)
                sum_fatal = sum(w["ksi_fatal"] for w in scoped_wards)
                sum_waste_bins = sum(w["waste_bins"] for w in scoped_wards)
                sum_health = sum(w["health_facilities"] for w in scoped_wards)
                sum_hospitals = sum(w["hospitals"] for w in scoped_wards)
                sum_parkland_ha = round(sum(w["parkland_ha"] for w in scoped_wards), 1)
                sum_area_km2 = sum(w["area_km2"] for w in scoped_wards)
                parkland_pct = round((sum_parkland_ha / 100.0) / sum_area_km2 * 100.0, 1) if sum_area_km2 > 0 else 0.0
                nbhd_scope_note = None
                sr_sub_suffix = ""
                trees_label = "street trees"

            if eff_ward is None:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(request_count), 0)::int AS total,
                           COALESCE(SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_cnt
                    FROM civic_311_monthly_summary
                    WHERE (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    """,
                    (sr_y0, sr_y0, sr_y1, sr_y1),
                )
                sr_city = cur.fetchone() or {"total": 0, "open_cnt": 0}
                sum_311 = int(sr_city["total"])
                sum_open_311 = int(sr_city["open_cnt"])
            else:
                sum_311 = sum(w["requests_311"] for w in scoped_wards)
                sum_open_311 = sum(w["open_311"] for w in scoped_wards)
            sum_trees = sum(w["street_trees"] for w in scoped_wards)

            # TTC Delays summary (citywide — TTC logs don't include ward polygons)
            ttc_where, ttc_params = _year_bounds_clause("year", ttc_y0, ttc_y1)
            ttc_sql = f"SELECT COUNT(*)::int AS incidents, COALESCE(SUM(min_delay), 0)::int AS delay_min FROM civic_ttc_delays"
            if ttc_where:
                ttc_sql += f" WHERE {ttc_where}"
            cur.execute(ttc_sql, ttc_params)
            ttc_tot = cur.fetchone() or {"incidents": 0, "delay_min": 0}

            cur.execute(
                """
                SELECT line_or_route, SUM(min_delay)::int AS delay_min
                FROM civic_ttc_delays
                WHERE mode = 'subway' AND line_or_route IS NOT NULL
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                GROUP BY line_or_route
                ORDER BY delay_min DESC
                LIMIT 1
                """,
                (ttc_y0, ttc_y0, ttc_y1, ttc_y1),
            )
            top_subway_line = cur.fetchone()

            # Latest / scoped EMS CTAS 1 response time vs provincial target
            ems_ov_y0, ems_ov_y1, _ = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ems_performance WHERE metric_source = 'response_time_standard' AND year >= %s",
                year_from,
                year_to,
                label="Paramedic response standards",
            )
            cur.execute(
                """
                SELECT year, metric_name, metric_value, target_value
                FROM civic_ems_performance
                WHERE metric_source = 'response_time_standard'
                  AND category = 'Land Ambulance Services'
                  AND metric_name ILIKE 'CTAS 1%%'
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                ORDER BY year DESC
                LIMIT 1
                """,
                (ems_ov_y0, ems_ov_y0, ems_ov_y1, ems_ov_y1),
            )
            latest_ems = cur.fetchone()

            # Capital budget 10-yr total
            cur.execute("SELECT COALESCE(SUM(amount_thousands_cad), 0)::float AS total_k FROM civic_capital_budget")
            cap_total_b = round(_num((cur.fetchone() or {}).get("total_k")) / 1_000_000.0, 2)

            # KSI YoY delta using last two full years available
            if nbhd_name:
                cur.execute(
                    """
                    SELECT year, COUNT(*)::int AS cnt
                    FROM civic_ksi_collisions
                    WHERE neighbourhood_name = %s
                    GROUP BY year
                    ORDER BY year DESC
                    LIMIT 3
                    """,
                    (nbhd_name,),
                )
            else:
                cur.execute(
                    """
                    SELECT year, COUNT(*)::int AS cnt
                    FROM civic_ksi_collisions
                    WHERE (%s::int IS NULL OR ward_number = %s::int)
                    GROUP BY year
                    ORDER BY year DESC
                    LIMIT 3
                    """,
                    (eff_ward, eff_ward),
                )
            ksi_recent = cur.fetchall()
            ksi_yoy = None
            if len(ksi_recent) >= 2:
                ksi_yoy = _pct_delta(ksi_recent[1]["cnt"], ksi_recent[2]["cnt"]) if len(ksi_recent) >= 3 and ksi_recent[0]["cnt"] < ksi_recent[1]["cnt"] * 0.6 else _pct_delta(ksi_recent[0]["cnt"], ksi_recent[1]["cnt"])

            # Notable signals from real data
            signals: list[dict[str, Any]] = []
            if ward_scorecard:
                top_ksi_w = max(ward_scorecard, key=lambda x: x["ksi_total"])
                signals.append({
                    "pillar": "roads",
                    "severity": "warn",
                    "title": f"Most serious collisions: Ward {top_ksi_w['ward_number']}",
                    "detail": f"{top_ksi_w['ward_name']} recorded {top_ksi_w['ksi_total']:,} serious collisions ({top_ksi_w['ksi_fatal']} fatal).",
                    "ward_number": top_ksi_w["ward_number"],
                })
                top_311_w = max(ward_scorecard, key=lambda x: x["open_311"])
                signals.append({
                    "pillar": "infrastructure",
                    "severity": "info",
                    "title": f"Most open 311 requests: Ward {top_311_w['ward_number']}",
                    "detail": f"{top_311_w['ward_name']} has {top_311_w['open_311']:,} open service requests out of {top_311_w['requests_311']:,} total.",
                    "ward_number": top_311_w["ward_number"],
                })
                top_park_w = max(ward_scorecard, key=lambda x: x["parkland_pct"])
                signals.append({
                    "pillar": "parks",
                    "severity": "good",
                    "title": f"Highest green space share: Ward {top_park_w['ward_number']}",
                    "detail": f"{top_park_w['ward_name']} leads at {top_park_w['parkland_pct']}% parkland ({top_park_w['parkland_ha']:,.0f} ha).",
                    "ward_number": top_park_w["ward_number"],
                })
            if top_subway_line:
                signals.append({
                    "pillar": "transit",
                    "severity": "warn",
                    "title": f"Most delayed subway line: Line {top_subway_line['line_or_route']}",
                    "detail": f"{top_subway_line['delay_min']:,} total delay minutes logged on TTC subway.",
                    "ward_number": None,
                })
            if latest_ems:
                met = _num(latest_ems["metric_value"]) >= _num(latest_ems["target_value"])
                signals.append({
                    "pillar": "hospitals",
                    "severity": "good" if met else "warn",
                    "title": f"911 critical ambulance response ({latest_ems['year']}): {latest_ems['metric_value']}%",
                    "detail": f"Provincial target is {latest_ems['target_value']}% on time (8-minute life-threatening standard).",
                    "ward_number": None,
                })

            # Phase 3–4 civic signals (guarded by table existence, city/ward/neighbourhood scoped)
            cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT year::int AS yr,
                           COALESCE(SUM(extreme_heat_days), 0)::int AS heat_days,
                           COALESCE(SUM(heavy_rain_days), 0)::int AS storm_days,
                           ROUND(COALESCE(SUM(total_precip_mm), 0)::numeric, 0)::int AS precip_mm
                    FROM civic_climate_monthly
                    WHERE jurisdiction_id = 'ca-on-toronto'
                    GROUP BY year
                    HAVING COUNT(*) >= 6
                    ORDER BY year DESC
                    LIMIT 1
                    """
                )
                clim_r = cur.fetchone()
                if clim_r:
                    signals.append({
                        "pillar": "climate",
                        "severity": "warn" if int(clim_r["heat_days"]) >= 12 else "info",
                        "title": f"Climate extremes ({clim_r['yr']}): {int(clim_r['heat_days'])} heat days · {int(clim_r['storm_days'])} storm days",
                        "detail": f"Environment Canada logged {int(clim_r['precip_mm']):,} mm total Toronto precipitation in {clim_r['yr']}.",
                        "ward_number": None,
                    })

            cur.execute("SELECT to_regclass('public.civic_rentsafe_buildings') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT COUNT(*)::int AS bldgs,
                           ROUND(AVG(current_score)::numeric, 1)::float AS avg_score,
                           COUNT(*) FILTER (WHERE current_score < 65)::int AS low_cnt
                    FROM civic_rentsafe_buildings
                    WHERE jurisdiction_id = 'ca-on-toronto'
                      AND (%s::int IS NULL OR ward_number = %s::int)
                    """,
                    (eff_ward, eff_ward),
                )
                rs_r = cur.fetchone()
                if rs_r and int(rs_r["bldgs"] or 0) > 0:
                    avg_s = _num(rs_r["avg_score"])
                    low_c = int(rs_r["low_cnt"] or 0)
                    signals.append({
                        "pillar": "renters",
                        "severity": "warn" if low_c >= 25 else "info",
                        "title": f"RentSafeTO average building score: {avg_s:.1f}%",
                        "detail": f"{int(rs_r['bldgs']):,} evaluated apartment buildings ({low_c:,} below 65% audit threshold).",
                        "ward_number": eff_ward,
                    })

            cur.execute("SELECT to_regclass('public.civic_operating_budget') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT year::int AS yr,
                           ROUND((SUM(amount_cad) / 1000000000.0)::numeric, 2)::float AS gross_b
                    FROM civic_operating_budget
                    WHERE category_type = 'Expense'
                    GROUP BY year
                    ORDER BY year DESC
                    LIMIT 1
                    """
                )
                fin_r = cur.fetchone()
                if fin_r and fin_r.get("gross_b") is not None:
                    signals.append({
                        "pillar": "finances",
                        "severity": "info",
                        "title": f"{fin_r['yr']} Approved Operating Budget: ${float(fin_r['gross_b']):.2f}B",
                        "detail": "City of Toronto gross annual operating expenditure across all divisions & agencies.",
                        "ward_number": None,
                    })

            cur.execute("SELECT to_regclass('public.civic_childcare_centres') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT COUNT(*)::int AS centres,
                           COALESCE(SUM(totspace), 0)::int AS spaces,
                           COUNT(*) FILTER (WHERE cwelcc_flag)::int AS cwelcc_cnt
                    FROM civic_childcare_centres
                    WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                       OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                    """,
                    (nbhd_name, nbhd_name, nbhd_name, eff_ward, eff_ward),
                )
                cc_r = cur.fetchone()
                if cc_r and int(cc_r["centres"] or 0) > 0:
                    c_tot = int(cc_r["centres"])
                    c_cw = int(cc_r["cwelcc_cnt"] or 0)
                    cw_pct = round((c_cw / c_tot) * 100.0, 1) if c_tot > 0 else 0.0
                    signals.append({
                        "pillar": "education",
                        "severity": "good" if cw_pct >= 80.0 else "info",
                        "title": f"Licensed childcare: {int(cc_r['spaces'] or 0):,} spaces ({cw_pct}% $10/day)",
                        "detail": f"{c_cw:,} of {c_tot:,} licensed centres enrolled in the CWELCC fee-reduction program.",
                        "ward_number": eff_ward,
                    })

            cur.execute("SELECT to_regclass('public.civic_council_votes_annual') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute(
                    """
                    SELECT year::int AS yr, total_motions, attendance_pct
                    FROM civic_council_votes_annual
                    ORDER BY year DESC
                    LIMIT 1
                    """
                )
                gov_r = cur.fetchone()
                if gov_r:
                    signals.append({
                        "pillar": "governance",
                        "severity": "good" if float(gov_r["attendance_pct"] or 0) >= 85.0 else "info",
                        "title": f"City Council ({gov_r['yr']}): {float(gov_r['attendance_pct']):.1f}% vote attendance",
                        "detail": f"{int(gov_r['total_motions'] or 0):,} recorded roll-call votes logged in {gov_r['yr']}.",
                        "ward_number": None,
                    })

            kpis = [
                {
                    "id": "roads_ksi",
                    "pillar": "roads",
                    "label": "Serious Collisions",
                    "value": sum_ksi,
                    "display_value": f"{sum_ksi:,}",
                    "sublabel": f"{sum_fatal:,} fatal · {live['road_restrictions']['active_total']} live closures",
                    "delta_pct": ksi_yoy,
                    "delta_hint": "Year-over-year change (lower is better)",
                    "good_direction": "down",
                    "provenance": _prov(receipts, "toronto-ksi-collisions", "2016–present"),
                },
                {
                    "id": "transit_delays",
                    "pillar": "transit",
                    "label": "TTC Delay Minutes",
                    "value": int(ttc_tot["delay_min"]),
                    "display_value": f"{int(ttc_tot['delay_min']):,}",
                    "sublabel": f"{int(ttc_tot['incidents']):,} incidents · citywide",
                    "delta_pct": None,
                    "delta_hint": "2016–present (citywide)",
                    "good_direction": "down",
                    "provenance": _prov(receipts, "toronto-ttc-subway-delays", "2016–present"),
                },
                {
                    "id": "waste_bins",
                    "pillar": "waste",
                    "label": "Public Litter Bins",
                    "value": sum_waste_bins,
                    "display_value": f"{sum_waste_bins:,}",
                    "sublabel": "Street & park waste bins",
                    "delta_pct": None,
                    "delta_hint": "City of Toronto inventory",
                    "good_direction": "up",
                    "provenance": _prov(receipts, "toronto-litter-bins", "Current inventory"),
                },
                {
                    "id": "infra_311",
                    "pillar": "infrastructure",
                    "label": "311 Service Requests",
                    "value": sum_311,
                    "display_value": f"{sum_311:,}",
                    "sublabel": f"{sum_open_311:,} open{sr_sub_suffix} · ${cap_total_b:.1f}B capital budget",
                    "delta_pct": None,
                    "delta_hint": "2016–2026 official records",
                    "good_direction": "neutral",
                    "provenance": _prov(receipts, "toronto-311-requests", "2016–2026"),
                },
                {
                    "id": "health_facilities",
                    "pillar": "hospitals",
                    "label": "Health Facilities",
                    "value": sum_health,
                    "display_value": f"{sum_health:,}",
                    "sublabel": f"{sum_hospitals} hospitals · 911 on-time: {latest_ems['metric_value'] if latest_ems else '—'}%",
                    "delta_pct": None,
                    "delta_hint": "Ministry of Health & Toronto Paramedics",
                    "good_direction": "up",
                    "provenance": _prov(receipts, "ontario-mohserlo", "Official registry"),
                },
                {
                    "id": "parks_green",
                    "pillar": "parks",
                    "label": "Green Space & Parks",
                    "value": sum_parkland_ha,
                    "display_value": f"{sum_parkland_ha:,.1f} ha" if nbhd_name else f"{sum_parkland_ha:,.0f} ha",
                    "sublabel": f"{parkland_pct}% land share · {sum_trees:,} {trees_label}",
                    "delta_pct": None,
                    "delta_hint": "Measured park & green area",
                    "good_direction": "up",
                    "provenance": _prov(receipts, "toronto-green-spaces", "Official inventory"),
                },
            ]

    scope_obj: dict[str, Any] = {
        "ward_number": ward_number,
        "neighbourhood": nbhd_name,
        "containing_ward": nbhd_ward,
        "year_from": year_from,
        "year_to": year_to,
    }
    merged_ov_note = _merge_notes(nbhd_scope_note, ov_fallback_notes)
    if merged_ov_note:
        scope_obj["note"] = merged_ov_note

    return {
        "scope": scope_obj,
        "live_ops": live,
        "kpis": kpis,
        "ward_scorecard": ward_scorecard,
        "neighbourhood_scorecard": neighbourhood_scorecard,
        "signals": signals,
        "provenance": _prov(receipts, "toronto-city-wards", "25 Wards / 158 Neighbourhoods"),
    }


def get_pillar_roads(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_municipal_roads_pillar
        if jur["jurisdiction_id"] in MUNICIPAL_CITIES:
            return get_municipal_roads_pillar(jur, ward_number=ward_number, dsn=dsn)
        return build_planned_pillar_response("roads", jur)
    roads_data = load_citywide_road_restrictions_cached()
    live_items = roads_data.get("items") or []
    road_receipt = roads_data.get("receipt") or {}

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                ("toronto-ksi-collisions", "toronto-cycling-network", "toronto-traffic-volumes"),
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            ksi_y0, ksi_y1, ksi_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ksi_collisions WHERE year >= %s",
                year_from,
                year_to,
                label="Collision records",
            )
            w_clause = "1=1"
            params: list[Any] = []
            if nbhd_name:
                w_clause += " AND neighbourhood_name = %s"
                params.append(nbhd_name)
            elif ward_number is not None:
                w_clause += " AND ward_number = %s"
                params.append(ward_number)
            if ksi_y0 is not None:
                w_clause += " AND year >= %s"
                params.append(ksi_y0)
            if ksi_y1 is not None:
                w_clause += " AND year <= %s"
                params.append(ksi_y1)

            cur.execute(
                f"""
                SELECT
                    COUNT(*)::int AS total,
                    COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal,
                    COUNT(*) FILTER (WHERE involved_pedestrian)::int AS ped,
                    COUNT(*) FILTER (WHERE involved_cyclist)::int AS cyc,
                    COUNT(*) FILTER (WHERE involved_motorcycle)::int AS moto
                FROM civic_ksi_collisions
                WHERE {w_clause}
                """,
                params,
            )
            totals = cur.fetchone() or {"total": 0, "fatal": 0, "ped": 0, "cyc": 0, "moto": 0}

            cur.execute(
                f"""
                SELECT year,
                       COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal,
                       COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) <> 'fatal')::int AS non_fatal,
                       COUNT(*) FILTER (WHERE involved_pedestrian)::int AS pedestrian,
                       COUNT(*) FILTER (WHERE involved_cyclist)::int AS cyclist,
                       COUNT(*) FILTER (WHERE involved_automobile)::int AS automobile,
                       COUNT(*) FILTER (WHERE involved_motorcycle)::int AS motorcycle
                FROM civic_ksi_collisions
                WHERE {w_clause}
                GROUP BY year
                ORDER BY year
                """,
                params,
            )
            annual_trend = [dict(r) for r in cur.fetchall()]

            cur.execute(
                f"""
                SELECT month::int AS mo,
                       COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal,
                       COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) <> 'fatal')::int AS non_fatal,
                       COUNT(*) FILTER (WHERE involved_pedestrian)::int AS pedestrian,
                       COUNT(*) FILTER (WHERE involved_cyclist)::int AS cyclist,
                       COUNT(*) FILTER (WHERE involved_automobile)::int AS automobile,
                       COUNT(*) FILTER (WHERE involved_motorcycle)::int AS motorcycle
                FROM civic_ksi_collisions
                WHERE {w_clause} AND month BETWEEN 1 AND 12
                GROUP BY month
                ORDER BY month
                """,
                params,
            )
            mo_rows = {int(r["mo"]): dict(r) for r in cur.fetchall()}
            monthly_trend = [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "fatal": int((mo_rows.get(m) or {}).get("fatal", 0)),
                    "non_fatal": int((mo_rows.get(m) or {}).get("non_fatal", 0)),
                    "pedestrian": int((mo_rows.get(m) or {}).get("pedestrian", 0)),
                    "cyclist": int((mo_rows.get(m) or {}).get("cyclist", 0)),
                    "automobile": int((mo_rows.get(m) or {}).get("automobile", 0)),
                    "motorcycle": int((mo_rows.get(m) or {}).get("motorcycle", 0)),
                }
                for m in range(1, 13)
            ]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(k.cnt, 0)::int AS ksi_count,
                       COALESCE(k.fatal_cnt, 0)::int AS fatal_count
                FROM toronto_wards w
                LEFT JOIN (
                    SELECT ward_number, COUNT(*)::int AS cnt,
                           COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal_cnt
                    FROM civic_ksi_collisions
                    WHERE ward_number IS NOT NULL
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY ward_number
                ) k ON k.ward_number = w.ward_number
                ORDER BY ksi_count DESC
                """,
                (ksi_y0, ksi_y0, ksi_y1, ksi_y1),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COALESCE(k.cnt, 0)::int AS ksi_count,
                       COALESCE(k.fatal_cnt, 0)::int AS fatal_count
                FROM toronto_neighbourhoods n
                LEFT JOIN (
                    SELECT neighbourhood_name, COUNT(*)::int AS cnt,
                           COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal_cnt
                    FROM civic_ksi_collisions
                    WHERE neighbourhood_name IS NOT NULL
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY neighbourhood_name
                ) k ON k.neighbourhood_name = n.area_name
                ORDER BY ksi_count DESC
                """,
                (ksi_y0, ksi_y0, ksi_y1, ksi_y1),
            )
            by_neighbourhood = [dict(r) for r in cur.fetchall()]

            # Cycling Network enrichments (Ward / Neighbourhood scoped)
            cur.execute(
                """
                SELECT COALESCE(ROUND(SUM(length_km)::numeric, 1)::float, 0.0) AS total_km,
                       COUNT(*)::int AS segments
                FROM civic_cycling_network
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            cyc_tot = cur.fetchone() or {"total_km": 0.0, "segments": 0}
            cur.execute(
                """
                SELECT COALESCE(NULLIF(infra_type, ''), 'Cycling Route') AS name,
                       ROUND(SUM(length_km)::numeric, 1)::float AS km
                FROM civic_cycling_network
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY 1
                ORDER BY km DESC
                LIMIT 10
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            cyc_by_type = [dict(r) for r in cur.fetchall()]
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       ROUND(COALESCE(SUM(c.length_km), 0)::numeric, 1)::float AS km
                FROM toronto_wards w
                LEFT JOIN civic_cycling_network c ON c.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY km DESC
                """
            )
            cyc_by_ward = [dict(r) for r in cur.fetchall()]

            # Midblock Traffic Volumes & Speeds
            cur.execute(
                """
                SELECT COUNT(*)::int AS total_sites,
                       ROUND(AVG(avg_daily_vol)::numeric, 0)::int AS avg_daily_vol,
                       ROUND(AVG(avg_speed)::numeric, 1)::float AS avg_speed,
                       ROUND(AVG(p85_speed)::numeric, 1)::float AS avg_p85_speed
                FROM civic_traffic_volumes
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            tv_tot = cur.fetchone() or {"total_sites": 0, "avg_daily_vol": 0, "avg_speed": None, "avg_p85_speed": None}
            cur.execute(
                """
                SELECT count_id, location_name, avg_daily_vol, avg_weekday_vol,
                       ROUND(avg_speed::numeric, 1)::float AS avg_speed,
                       ROUND(p85_speed::numeric, 1)::float AS p85_speed,
                       ward_number, neighbourhood_name
                FROM civic_traffic_volumes
                WHERE avg_daily_vol IS NOT NULL
                  AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                    OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                ORDER BY (avg_speed IS NOT NULL) DESC, avg_daily_vol DESC
                LIMIT 12
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            tv_busiest = [dict(r) for r in cur.fetchall()]
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       ROUND(COALESCE(AVG(t.avg_daily_vol), 0)::numeric, 0)::int AS avg_daily_vol,
                       COUNT(t.count_id)::int AS sites
                FROM toronto_wards w
                LEFT JOIN civic_traffic_volumes t ON t.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY avg_daily_vol DESC
                """
            )
            tv_by_ward = [dict(r) for r in cur.fetchall()]

    # Live road restriction breakdowns
    by_severity: dict[str, int] = {}
    by_road_class: dict[str, int] = {}
    closures_table: list[dict[str, Any]] = []
    map_points: list[dict[str, Any]] = []
    for item in live_items:
        row = item.get("row") or {}
        imp = str(row.get("max_impact") or "Unspecified").strip()
        rcls = str(row.get("source_category") or row.get("work_event_type") or "Other").strip()
        by_severity[imp] = by_severity.get(imp, 0) + 1
        by_road_class[rcls] = by_road_class.get(rcls, 0) + 1
        lon = _safe_float_opt(row.get("lon"))
        lat = _safe_float_opt(row.get("lat"))
        if len(closures_table) < 120:
            closures_table.append({
                "id": str(row.get("id") or ""),
                "name": str(row.get("name") or row.get("road") or "Closure"),
                "road_class": rcls,
                "impact": imp,
                "type": str(row.get("work_event_type") or ""),
                "lon": lon,
                "lat": lat,
            })
        if lon is not None and lat is not None and len(map_points) < 250:
            map_points.append({
                "id": str(row.get("id") or ""),
                "label": str(row.get("name") or "Road Restriction"),
                "category": imp,
                "lon": lon,
                "lat": lat,
            })

    cam_total = _traffic_camera_count(dsn)
    scope_roads: dict[str, Any] = {"ward_number": ward_number, "neighbourhood": nbhd_name, "containing_ward": nbhd_ward, "year_from": year_from, "year_to": year_to}
    roads_note = _merge_notes(
        f"Serious collision counts, cycling routes, and traffic volume counts are exact for {nbhd_name}. Live road closures are citywide." if nbhd_name else None,
        [ksi_note] if ksi_note else [],
    )
    if roads_note:
        scope_roads["note"] = roads_note
    return {
        "pillar": "roads",
        "scope": scope_roads,
        "kpis": [
            {"id": "ksi_total", "label": "Serious & Fatal Collisions", "display_value": f"{totals['total']:,}", "sublabel": f"{totals['fatal']:,} fatal collisions", "provenance": _prov(receipts, "toronto-ksi-collisions", "2016–present")},
            {"id": "ksi_ped_cyc", "label": "Pedestrians & Cyclists", "display_value": f"{totals['ped'] + totals['cyc']:,}", "sublabel": f"{totals['ped']:,} pedestrians · {totals['cyc']:,} cyclists", "provenance": _prov(receipts, "toronto-ksi-collisions", "2016–present")},
            {"id": "cycling_network", "label": "Cycling Network", "display_value": f"{cyc_tot['total_km']:,.1f} km", "sublabel": f"{cyc_tot['segments']:,} bikeway segments · {tv_tot['total_sites']:,} traffic count sites", "provenance": _prov(receipts, "toronto-cycling-network", "Current network")},
            {"id": "live_closures", "label": "Active Road Closures", "display_value": f"{len(live_items):,}", "sublabel": f"{by_severity.get('High', 0)} high impact · {cam_total} traffic cameras", "provenance": {"dataset_id": "road-restrictions-v3", "source": "City of Toronto Live Feed", "title": "Live Road Restrictions", "coverage": "Live", "synced_at": road_receipt.get("retrieved_at"), "sha256_prefix": str(road_receipt.get("sha256") or "")[:16], "source_url": road_receipt.get("source_url")}},
        ],
        "annual_trend": annual_trend,
        "monthly_trend": monthly_trend,
        "by_ward": by_ward,
        "by_neighbourhood": by_neighbourhood,
        "cycling_summary": {
            "total_km": cyc_tot["total_km"],
            "segments": cyc_tot["segments"],
            "by_type": cyc_by_type,
            "by_ward": cyc_by_ward,
        },
        "traffic_volumes": {
            "total_sites": tv_tot["total_sites"],
            "avg_daily_vol": tv_tot["avg_daily_vol"],
            "avg_speed": tv_tot["avg_speed"],
            "avg_p85_speed": tv_tot["avg_p85_speed"],
            "busiest_corridors": tv_busiest,
            "by_ward": tv_by_ward,
        },
        "restrictions_by_severity": [{"name": k, "value": v} for k, v in sorted(by_severity.items(), key=lambda x: -x[1])],
        "restrictions_by_road_class": [{"name": k, "value": v} for k, v in sorted(by_road_class.items(), key=lambda x: -x[1])[:8]],
        "closures_table": closures_table,
        "map_points": map_points,
        "provenance": {
            "ksi": _prov(receipts, "toronto-ksi-collisions", "2016–present"),
            "cycling": _prov(receipts, "toronto-cycling-network", "Current network"),
            "traffic_volumes": _prov(receipts, "toronto-traffic-volumes", "Latest counts"),
        },
    }


def get_pillar_transit(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,  # Citywide transit datasets; retained for API uniformity
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_gta_transit import GTA_TRANSIT_CITIES, get_municipal_transit_pillar
        if jur["jurisdiction_id"] in GTA_TRANSIT_CITIES:
            return get_municipal_transit_pillar(jur, ward_number=ward_number, dsn=dsn)
        return build_planned_pillar_response("transit", jur)
    ttc_live = get_live_ttc_feed()
    bikeshare = get_live_bikeshare_feed(limit=300)

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                (
                    "toronto-ttc-subway-delays",
                    "toronto-ttc-bus-delays",
                    "toronto-ttc-streetcar-delays",
                    "toronto-ttc-lrt-delays",
                    "toronto-ttc-ridership",
                ),
            )
            ttc_y0, ttc_y1, ttc_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ttc_delays WHERE year >= %s",
                year_from,
                year_to,
                label="TTC delay records",
            )
            rider_y0, rider_y1, rider_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ttc_ridership WHERE measure_name = 'TTC Monthly Ridership' AND year >= %s",
                year_from,
                year_to,
                label="TTC ridership metrics",
            )
            yc, yp = _year_bounds_clause("year", ttc_y0, ttc_y1)
            where = f"WHERE {yc}" if yc else ""

            cur.execute(
                f"""
                SELECT mode, COUNT(*)::int AS incidents, COALESCE(SUM(min_delay), 0)::int AS delay_min,
                       ROUND(AVG(NULLIF(min_delay, 0))::numeric, 1)::float AS avg_delay_min
                FROM civic_ttc_delays {where}
                GROUP BY mode
                """,
                yp,
            )
            by_mode = {r["mode"]: dict(r) for r in cur.fetchall()}

            cur.execute(
                f"""
                SELECT year, month, mode,
                       COUNT(*)::int AS incidents,
                       COALESCE(SUM(min_delay), 0)::int AS delay_min
                FROM civic_ttc_delays {where}
                GROUP BY year, month, mode
                ORDER BY year, month
                """,
                yp,
            )
            monthly_map: dict[str, dict[str, Any]] = {}
            for r in cur.fetchall():
                ym = f"{r['year']}-{int(r['month']):02d}"
                if ym not in monthly_map:
                    monthly_map[ym] = {"period": ym, "subway_min": 0, "bus_min": 0, "streetcar_min": 0, "lrt_min": 0, "total_incidents": 0}
                key_m = f"{r['mode']}_min"
                monthly_map[ym][key_m] = monthly_map[ym].get(key_m, 0) + int(r["delay_min"])
                monthly_map[ym]["total_incidents"] += int(r["incidents"])
            monthly_trend = list(monthly_map.values())

            cur.execute(
                """
                SELECT period_key, year, month, value, target
                FROM civic_ttc_ridership
                WHERE measure_name = 'TTC Monthly Ridership'
                  AND month IS NOT NULL
                  AND year >= 2016
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                ORDER BY year, month
                """,
                (rider_y0, rider_y0, rider_y1, rider_y1),
            )
            ridership_monthly = [
                {
                    "period": r["period_key"],
                    "rides": int(round(r["value"])),
                    "target": int(round(r["target"])) if r.get("target") is not None else None,
                    "rides_m": round(float(r["value"]) / 1_000_000.0, 2),
                    "target_m": round(float(r["target"]) / 1_000_000.0, 2) if r.get("target") is not None else None,
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                """
                SELECT period_key, value
                FROM civic_ttc_ridership
                WHERE measure_name = 'TTC Average Weekday Ridership'
                  AND year >= 2016
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                ORDER BY year DESC, month DESC NULLS LAST
                LIMIT 1
                """,
                (rider_y0, rider_y0, rider_y1, rider_y1),
            )
            wkdy_row = cur.fetchone()
            ridership_latest = {
                "monthly_rides": ridership_monthly[-1]["rides"] if ridership_monthly else None,
                "weekday_rides": int(round(wkdy_row["value"])) if wkdy_row else None,
                "period": wkdy_row["period_key"] if wkdy_row else (ridership_monthly[-1]["period"] if ridership_monthly else None),
            }

            cur.execute(
                f"""
                SELECT COALESCE(NULLIF(incident_desc, ''), incident_code, 'Unspecified') AS cause,
                       mode,
                       COUNT(*)::int AS incidents,
                       COALESCE(SUM(min_delay), 0)::int AS delay_min
                FROM civic_ttc_delays {where}
                GROUP BY 1, 2
                ORDER BY delay_min DESC
                LIMIT 60
                """,
                yp,
            )
            merged_causes: dict[tuple[str, str], dict[str, Any]] = {}
            for r in cur.fetchall():
                ncause = _normalize_ttc_cause(r["cause"])
                ckey = (ncause, str(r["mode"]))
                if ckey not in merged_causes:
                    merged_causes[ckey] = {
                        "cause": ncause,
                        "mode": str(r["mode"]),
                        "incidents": 0,
                        "delay_min": 0,
                    }
                merged_causes[ckey]["incidents"] += int(r["incidents"])
                merged_causes[ckey]["delay_min"] += int(r["delay_min"])
            top_causes = sorted(merged_causes.values(), key=lambda x: -x["delay_min"])[:12]

            cur.execute(
                f"""
                SELECT mode, COALESCE(NULLIF(line_or_route, ''), 'Unspecified') AS route,
                       COUNT(*)::int AS incidents,
                       COALESCE(SUM(min_delay), 0)::int AS delay_min
                FROM civic_ttc_delays {where}
                GROUP BY mode, route
                ORDER BY delay_min DESC
                LIMIT 15
                """,
                yp,
            )
            top_routes = [dict(r) for r in cur.fetchall()]

    tot_incidents = sum(m["incidents"] for m in by_mode.values())
    tot_delay_min = sum(m["delay_min"] for m in by_mode.values())
    bs_sum = bikeshare.get("summary") or {}
    map_points = [
        {
            "id": f"bs:{s['station_id']}",
            "label": f"{s['name']} ({s['bikes_available']} bikes / {s['docks_available']} docks)",
            "category": "Bike Share",
            "lon": s["lon"],
            "lat": s["lat"],
        }
        for s in (bikeshare.get("stations") or [])[:200]
    ]

    transit_note = _merge_notes(
        "TTC delay records cover all of Toronto and are not broken down by ward or neighbourhood.",
        [n for n in (ttc_note, rider_note) if n],
    )
    return {
        "pillar": "transit",
        "scope": {"ward_number": ward_number, "neighbourhood": neighbourhood, "year_from": year_from, "year_to": year_to, "note": transit_note},
        "kpis": [
            {"id": "ttc_delay_min", "label": "TTC Delay Minutes", "display_value": f"{tot_delay_min:,}", "sublabel": f"{tot_incidents:,} total delay events", "provenance": _prov(receipts, "toronto-ttc-subway-delays", "2016–present")},
            {"id": "ttc_subway", "label": "Subway Delays", "display_value": f"{int((by_mode.get('subway') or {}).get('delay_min', 0)):,} min", "sublabel": f"Avg {(by_mode.get('subway') or {}).get('avg_delay_min', 0)} min per incident", "provenance": _prov(receipts, "toronto-ttc-subway-delays", "2016–present")},
            {"id": "ttc_live", "label": "Live TTC Vehicles", "display_value": f"{int(ttc_live.get('total_vehicles') or len(ttc_live.get('vehicles') or [])):,}", "sublabel": f"{int(ttc_live.get('total_alerts') or len(ttc_live.get('alerts') or []))} active alerts ({ttc_live.get('live_status')})", "provenance": {"dataset_id": "ttc-gtfs-rt", "source": "TTC Live Feed", "title": "Live Surface Vehicles & Alerts", "coverage": "Live", "synced_at": ttc_live.get("fetched_at"), "sha256_prefix": None, "source_url": "https://bustime.ttc.ca/gtfsrt/vehicles"}},
            {"id": "bikeshare", "label": "Bike Share Available", "display_value": f"{int(bs_sum.get('bikes_available') or 0):,}", "sublabel": f"{int(bs_sum.get('ebikes_available') or 0):,} e-bikes · {int(bs_sum.get('stations_total') or 0)} stations", "provenance": {"dataset_id": "bikeshare-gbfs", "source": "Bike Share Toronto Live", "title": "Live Station Status", "coverage": "Live", "synced_at": bikeshare.get("fetched_at"), "sha256_prefix": None, "source_url": bikeshare.get("source_url")}},
        ],
        "by_mode": list(by_mode.values()),
        "monthly_trend": monthly_trend,
        "ridership_monthly": ridership_monthly,
        "ridership_latest": ridership_latest,
        "top_causes": top_causes,
        "top_routes": top_routes,
        "live_alerts": (ttc_live.get("alerts") or [])[:15],
        "bikeshare": {
            "summary": bs_sum,
            "source_status": bikeshare.get("source_status"),
            "fetched_at": bikeshare.get("fetched_at"),
            "top_stations": (bikeshare.get("stations") or [])[:25],
        },
        "map_points": map_points,
        "provenance": {
            "subway": _prov(receipts, "toronto-ttc-subway-delays", "2016–present"),
            "bus": _prov(receipts, "toronto-ttc-bus-delays", "2016–present"),
            "streetcar": _prov(receipts, "toronto-ttc-streetcar-delays", "2016–present"),
            "lrt": _prov(receipts, "toronto-ttc-lrt-delays", "2025–present"),
            "ridership": _prov(receipts, "toronto-ttc-ridership", "2016–present"),
        },
    }


def get_pillar_waste(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        return build_planned_pillar_response("waste", jur)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur, ("toronto-litter-bins", "toronto-street-receptacles", "toronto-park-waste-assets", "toronto-waste-schedule", "toronto-311-requests", "toronto-capital-budget")
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_name else ward_number

            cur.execute(
                """
                SELECT COUNT(*)::int AS total_bins,
                       COUNT(*) FILTER (WHERE asset_type = 'litter_bin')::int AS litter_bins,
                       COUNT(*) FILTER (WHERE asset_type = 'street_receptacle')::int AS street_receptacles
                FROM civic_waste_assets
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            bin_tot = cur.fetchone() or {"total_bins": 0, "litter_bins": 0, "street_receptacles": 0}

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(a.asset_id)::int AS waste_bins
                FROM toronto_wards w
                LEFT JOIN civic_waste_assets a ON a.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY waste_bins DESC
                """
            )
            bins_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COUNT(a.asset_id)::int AS waste_bins
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_waste_assets a ON a.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY waste_bins DESC
                """
            )
            bins_by_neighbourhood = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(NULLIF(collection_freq, ''), 'Unspecified') AS freq,
                       COUNT(*)::int AS count
                FROM civic_waste_assets
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY 1
                ORDER BY count DESC
                LIMIT 10
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            by_freq = [dict(r) for r in cur.fetchall()]

            # Solid Waste 311 monthly trend & top request types (ward-level dataset)
            sw_y0, sw_y1, sw_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_311_monthly_summary WHERE year >= %s AND POSITION('solid waste' IN LOWER(division)) > 0",
                year_from,
                year_to,
                label="Solid Waste 311 requests",
            )
            sched_y0, sched_y1, sched_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_waste_schedule_summary WHERE year >= %s",
                year_from,
                year_to,
                label="Collection schedules",
            )
            sw_cond = "POSITION('solid waste' IN LOWER(division)) > 0"
            sw_params: list[Any] = []
            if eff_ward is not None:
                sw_cond += " AND ward_number = %s"
                sw_params.append(eff_ward)
            if sw_y0 is not None:
                sw_cond += " AND year >= %s"
                sw_params.append(sw_y0)
            if sw_y1 is not None:
                sw_cond += " AND year <= %s"
                sw_params.append(sw_y1)

            cur.execute(
                f"""
                SELECT year, month,
                       SUM(request_count)::int AS requests,
                       SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled'))::int AS open_requests
                FROM civic_311_monthly_summary
                WHERE {sw_cond}
                GROUP BY year, month
                ORDER BY year, month
                """,
                sw_params,
            )
            sw_monthly = [
                {"period": f"{r['year']}-{int(r['month']):02d}", "requests": r["requests"], "open_requests": r["open_requests"]}
                for r in cur.fetchall()
            ]
            sw_total = sum(r["requests"] for r in sw_monthly)

            cur.execute(
                f"""
                SELECT service_request_type AS name, SUM(request_count)::int AS value
                FROM civic_311_monthly_summary
                WHERE {sw_cond}
                GROUP BY 1
                ORDER BY value DESC
                LIMIT 12
                """,
                sw_params,
            )
            sw_categories = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT year,
                       SUM(garbage_pickups)::int AS garbage,
                       SUM(recycling_pickups)::int AS recycling,
                       SUM(green_bin_pickups)::int AS green_bin,
                       SUM(yard_waste_pickups)::int AS yard_waste
                FROM civic_waste_schedule_summary
                WHERE year >= 2016
                GROUP BY year
                ORDER BY year
                """
            )
            schedule_by_year = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT budget_year AS year, ROUND((SUM(amount_thousands_cad) / 1000.0)::numeric, 2)::float AS cad_millions
                FROM civic_capital_budget
                WHERE POSITION('solid waste' IN LOWER(program_name)) > 0
                GROUP BY budget_year
                ORDER BY budget_year
                """
            )
            sw_capital = [dict(r) for r in cur.fetchall()]
            sw_cap_total_m = round(sum(r["cad_millions"] for r in sw_capital), 1)

            cur.execute(
                """
                SELECT COUNT(*)::int AS total_sites,
                       COALESCE(SUM(litter_bin_count), 0)::int AS total_litter_bins,
                       COALESCE(SUM(recycling_bin_count), 0)::int AS total_recycling_bins
                FROM civic_park_waste_assets
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            pw_tot = cur.fetchone() or {"total_sites": 0, "total_litter_bins": 0, "total_recycling_bins": 0}
            pw_tot_bins = int(pw_tot["total_litter_bins"]) + int(pw_tot["total_recycling_bins"])
            pw_rec_pct = round((int(pw_tot["total_recycling_bins"]) / pw_tot_bins) * 100.0, 1) if pw_tot_bins > 0 else 0.0

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(p.litter_bin_count), 0)::int AS litter_bins,
                       COALESCE(SUM(p.recycling_bin_count), 0)::int AS recycling_bins
                FROM toronto_wards w
                LEFT JOIN civic_park_waste_assets p ON p.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY (COALESCE(SUM(p.litter_bin_count), 0) + COALESCE(SUM(p.recycling_bin_count), 0)) DESC
                """
            )
            pw_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT park_name, ward_number,
                       SUM(litter_bin_count)::int AS litter_bins,
                       SUM(recycling_bin_count)::int AS recycling_bins
                FROM civic_park_waste_assets
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY park_name, ward_number
                ORDER BY (SUM(litter_bin_count) + SUM(recycling_bin_count)) DESC
                LIMIT 12
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            pw_top_parks = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT asset_id, location_desc, collection_freq, lon, lat
                FROM civic_waste_assets
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                LIMIT 220
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            map_points = [
                {"id": r["asset_id"], "label": r["location_desc"] or "Waste Receptacle", "category": r["collection_freq"] or "Bin", "lon": r["lon"], "lat": r["lat"]}
                for r in cur.fetchall()
            ]

    scope_waste: dict[str, Any] = {"ward_number": ward_number, "neighbourhood": nbhd_name, "containing_ward": nbhd_ward, "year_from": year_from, "year_to": year_to}
    waste_base_note = (
        (
            f"Public litter bins are exact counts for {nbhd_name}. "
            + (f"Solid waste 311 requests are tracked at ward level and show Ward {eff_ward}. " if eff_ward else "")
            + "Collection schedules and capital budgets are citywide."
        )
        if nbhd_name
        else None
    )
    waste_note = _merge_notes(waste_base_note, [n for n in (sw_note, sched_note) if n])
    if waste_note:
        scope_waste["note"] = waste_note
    return {
        "pillar": "waste",
        "scope": scope_waste,
        "kpis": [
            {"id": "waste_bins", "label": "Public Litter Bins", "display_value": f"{bin_tot['total_bins']:,}", "sublabel": f"{bin_tot['litter_bins']:,} park bins · {bin_tot['street_receptacles']:,} street bins", "provenance": _prov(receipts, "toronto-litter-bins", "Current")},
            {"id": "waste_311", "label": "Solid Waste 311 Requests", "display_value": f"{sw_total:,}", "sublabel": f"Ward {eff_ward} context (ward-level)" if nbhd_name and eff_ward else "Missed pickups, bins, dumping", "provenance": _prov(receipts, "toronto-311-requests", "2016–2026")},
            {"id": "waste_sched", "label": "Collection Calendar Years", "display_value": f"{len(schedule_by_year)}", "sublabel": "Garbage · Recycling · Green Bin · Yard", "provenance": _prov(receipts, "toronto-waste-schedule", "2016–2026")},
            {"id": "waste_cap", "label": "10-Year Waste Capital Budget", "display_value": f"${sw_cap_total_m:,.1f}M", "sublabel": "Approved 2026–2035 citywide budget", "provenance": _prov(receipts, "toronto-capital-budget", "2026–2035")},
        ],
        "bins_by_ward": bins_by_ward,
        "bins_by_neighbourhood": bins_by_neighbourhood,
        "by_frequency": by_freq,
        "sw_311_monthly": sw_monthly,
        "sw_311_categories": sw_categories,
        "schedule_by_year": schedule_by_year,
        "highlighted_year": (sched_y1 if year_from is not None and year_from == year_to else None),
        "capital_plan": sw_capital,
        "park_waste_summary": {
            "total_sites": pw_tot["total_sites"],
            "total_litter_bins": pw_tot["total_litter_bins"],
            "total_recycling_bins": pw_tot["total_recycling_bins"],
            "recycling_share_pct": pw_rec_pct,
            "by_ward": pw_by_ward,
            "top_parks": pw_top_parks,
        },
        "map_points": map_points,
        "provenance": {
            "bins": _prov(receipts, "toronto-litter-bins", "Current"),
            "requests_311": _prov(receipts, "toronto-311-requests", "2016–2026"),
            "schedule": _prov(receipts, "toronto-waste-schedule", "2016–2026"),
            "capital": _prov(receipts, "toronto-capital-budget", "2026–2035"),
            "park_waste": _prov(receipts, "toronto-park-waste-assets", "Quarterly"),
        },
    }


def get_pillar_infrastructure(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        if jur["jurisdiction_id"] == "ca-on-ottawa":
            from world_engine.core.phase_on2_municipal import get_municipal_infrastructure_pillar
            return get_municipal_infrastructure_pillar(jur, ward_number=ward_number, dsn=dsn)
        return build_planned_pillar_response("infrastructure", jur)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur, ("toronto-311-requests", "toronto-watermain-breaks", "toronto-bridges", "toronto-capital-budget")
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_name else ward_number

            sr_y0, sr_y1, sr_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_311_monthly_summary WHERE year >= %s",
                year_from,
                year_to,
                label="311 Service Requests",
            )

            cond = "1=1"
            params: list[Any] = []
            if eff_ward is not None:
                cond += " AND ward_number = %s"
                params.append(eff_ward)
            if sr_y0 is not None:
                cond += " AND year >= %s"
                params.append(sr_y0)
            if sr_y1 is not None:
                cond += " AND year <= %s"
                params.append(sr_y1)

            cur.execute(
                f"""
                SELECT SUM(request_count)::int AS total,
                       SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled'))::int AS open_cnt
                FROM civic_311_monthly_summary WHERE {cond}
                """,
                params,
            )
            sr_tot = cur.fetchone() or {"total": 0, "open_cnt": 0}

            cur.execute(
                f"""
                SELECT year, month,
                       SUM(request_count)::int AS total,
                       SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled'))::int AS open_cnt
                FROM civic_311_monthly_summary WHERE {cond}
                GROUP BY year, month ORDER BY year, month
                """,
                params,
            )
            sr_monthly = [
                {"period": f"{r['year']}-{int(r['month']):02d}", "total": r["total"], "open": r["open_cnt"]}
                for r in cur.fetchall()
            ]

            cur.execute(
                f"""
                SELECT division AS name,
                       SUM(request_count)::int AS total,
                       SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled'))::int AS open_cnt
                FROM civic_311_monthly_summary WHERE {cond}
                GROUP BY 1 ORDER BY total DESC LIMIT 10
                """,
                params,
            )
            by_division = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.request_count), 0)::int AS requests_311,
                       COALESCE(SUM(s.request_count) FILTER (WHERE s.status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_311
                FROM toronto_wards w
                LEFT JOIN civic_311_monthly_summary s
                  ON s.ward_number = w.ward_number
                 AND (%s::int IS NULL OR s.year >= %s::int)
                 AND (%s::int IS NULL OR s.year <= %s::int)
                GROUP BY w.ward_number, w.ward_name
                ORDER BY requests_311 DESC
                """,
                (sr_y0, sr_y0, sr_y1, sr_y1),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            # Watermain breaks (always return full 1990-2016 archive curve so chart is never a single dot;
            # KPI reflects 2016 count when year=2016 is specifically selected)
            wm_base_cond = (
                "((%s::text IS NOT NULL AND neighbourhood_name = %s::text)"
                " OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))"
            )
            cur.execute(
                f"""
                SELECT break_year AS year, COUNT(*)::int AS breaks
                FROM civic_watermain_breaks
                WHERE {wm_base_cond}
                GROUP BY break_year ORDER BY break_year
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            wm_trend = [dict(r) for r in cur.fetchall()]
            if year_from is not None and year_to is not None and year_from == year_to == 2016:
                wm_total = sum(int(r["breaks"]) for r in wm_trend if int(r["year"]) == 2016)
                wm_sublabel = "Recorded in 2016 (archive ends 2016)"
            else:
                wm_total = sum(int(r["breaks"]) for r in wm_trend)
                wm_sublabel = "Historical record (1990–2016)"

            # Bridges by decade & condition
            cur.execute(
                """
                SELECT COUNT(*)::int AS total,
                       COUNT(*) FILTER (WHERE POSITION('good' IN LOWER(structure_type)) > 0)::int AS good_cnt,
                       COUNT(*) FILTER (WHERE POSITION('fair' IN LOWER(structure_type)) > 0)::int AS fair_cnt,
                       COUNT(*) FILTER (WHERE POSITION('poor' IN LOWER(structure_type)) > 0)::int AS poor_cnt
                FROM civic_bridges
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            br_tot = cur.fetchone() or {"total": 0, "good_cnt": 0, "fair_cnt": 0, "poor_cnt": 0}

            cur.execute(
                """
                SELECT (year_built / 10 * 10)::text || 's' AS decade, COUNT(*)::int AS count
                FROM civic_bridges
                WHERE year_built IS NOT NULL
                  AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                    OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                GROUP BY 1 ORDER BY 1
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            bridges_by_decade = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COALESCE(wm.cnt, 0)::int AS watermain_breaks,
                       COALESCE(br.cnt, 0)::int AS bridges,
                       COALESCE(n.active_permits, 0)::int AS active_permits
                FROM toronto_neighbourhoods n
                LEFT JOIN (
                    SELECT neighbourhood_name, COUNT(*)::int AS cnt
                    FROM civic_watermain_breaks WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ) wm ON wm.neighbourhood_name = n.area_name
                LEFT JOIN (
                    SELECT neighbourhood_name, COUNT(*)::int AS cnt
                    FROM civic_bridges WHERE neighbourhood_name IS NOT NULL GROUP BY neighbourhood_name
                ) br ON br.neighbourhood_name = n.area_name
                ORDER BY watermain_breaks DESC
                """
            )
            by_neighbourhood = [dict(r) for r in cur.fetchall()]

            # Capital budget 10-yr (citywide)
            cur.execute(
                """
                SELECT program_name AS name,
                       ROUND((SUM(amount_thousands_cad) / 1000.0)::numeric, 1)::float AS cad_millions
                FROM civic_capital_budget
                GROUP BY program_name ORDER BY cad_millions DESC LIMIT 12
                """
            )
            cap_by_program = [dict(r) for r in cur.fetchall()]
            cap_total_b = round(sum(r["cad_millions"] for r in cap_by_program) / 1000.0, 2)
            cur.execute("SELECT ROUND((SUM(amount_thousands_cad) / 1000000.0)::numeric, 2)::float AS total_b FROM civic_capital_budget")
            cap_all_b = _num((cur.fetchone() or {}).get("total_b"))

            permits_total = 0
            cur.execute("SELECT to_regclass('public.citywide_building_permits') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute("SELECT COUNT(*)::int AS cnt FROM citywide_building_permits")
                permits_total = int((cur.fetchone() or {}).get("cnt") or 0)
            energy_total = 0
            cur.execute("SELECT to_regclass('public.energy_facilities') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cur.execute("SELECT COUNT(*)::int AS cnt FROM energy_facilities")
                energy_total = int((cur.fetchone() or {}).get("cnt") or 0)

            cur.execute(
                """
                SELECT bridge_id, structure_name, structure_type, lon, lat
                FROM civic_bridges
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                LIMIT 180
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            map_points = [
                {"id": r["bridge_id"], "label": r["structure_name"] or "Bridge", "category": r["structure_type"] or "Structure", "lon": r["lon"], "lat": r["lat"]}
                for r in cur.fetchall()
            ]

    scope_infra: dict[str, Any] = {"ward_number": ward_number, "neighbourhood": nbhd_name, "containing_ward": nbhd_ward, "year_from": year_from, "year_to": year_to}
    infra_base_note = (
        (
            f"Watermain breaks and bridges are exact counts for {nbhd_name}. "
            + (f"311 requests are tracked at ward level and show Ward {eff_ward}. " if eff_ward else "")
            + "The 10-Year Capital Budget is citywide."
        )
        if nbhd_name
        else None
    )
    infra_note = _merge_notes(infra_base_note, [sr_note] if sr_note else [])
    if infra_note:
        scope_infra["note"] = infra_note
    return {
        "pillar": "infrastructure",
        "scope": scope_infra,
        "kpis": [
            {"id": "sr_total", "label": "311 Service Requests", "display_value": f"{sr_tot['total'] or 0:,}", "sublabel": f"{sr_tot['open_cnt'] or 0:,} open · Ward {eff_ward}" if nbhd_name and eff_ward else f"{sr_tot['open_cnt'] or 0:,} open requests", "provenance": _prov(receipts, "toronto-311-requests", "2016–2026")},
            {"id": "cap_plan", "label": "10-Year Capital Budget", "display_value": f"${cap_all_b:.1f}B", "sublabel": f"Top 12 programs: ${cap_total_b:.1f}B (citywide)", "provenance": _prov(receipts, "toronto-capital-budget", "2026–2035")},
            {"id": "watermain", "label": "Watermain Breaks", "display_value": f"{wm_total:,}", "sublabel": wm_sublabel, "provenance": _prov(receipts, "toronto-watermain-breaks", "1990–2016")},
            {"id": "bridges", "label": "Bridges & Culverts", "display_value": f"{br_tot['total']:,}", "sublabel": f"{br_tot['good_cnt']} good · {br_tot['fair_cnt']} fair · {br_tot['poor_cnt']} poor", "provenance": _prov(receipts, "toronto-bridges", "Current")},
        ],
        "sr_monthly": sr_monthly,
        "by_division": by_division,
        "by_ward": by_ward,
        "by_neighbourhood": by_neighbourhood,
        "watermain_trend": wm_trend,
        "highlighted_watermain_year": (2016 if year_from is not None and year_from == year_to == 2016 else None),
        "bridges_by_decade": bridges_by_decade,
        "capital_by_program": cap_by_program,
        "existing_assets": {"active_building_permits": permits_total, "municipal_energy_facilities": energy_total},
        "map_points": map_points,
        "provenance": {
            "requests_311": _prov(receipts, "toronto-311-requests", "2016–2026"),
            "watermain": _prov(receipts, "toronto-watermain-breaks", "1990–2016"),
            "bridges": _prov(receipts, "toronto-bridges", "Current"),
            "capital": _prov(receipts, "toronto-capital-budget", "2026–2035"),
        },
    }


def get_pillar_hospitals(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        if jur.get("province_code") == "ON":
            from world_engine.core.phase_on1_multicity import get_ontario_hospitals_pillar
            return get_ontario_hospitals_pillar(jur, year_from=year_from, year_to=year_to, dsn=dsn)
        return build_planned_pillar_response("hospitals", jur)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur, ("ontario-mohserlo", "ontario-general-hospitals", "toronto-ambulance-stations", "toronto-ems-response-time", "toronto-prehospital-metrics")
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)

            cur.execute(
                """
                SELECT facility_type AS name, COUNT(*)::int AS value
                FROM civic_health_facilities
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY 1 ORDER BY value DESC
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            by_type = [dict(r) for r in cur.fetchall()]
            type_map = {r["name"]: r["value"] for r in by_type}

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(h.facility_id)::int AS total,
                       COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'hospital')::int AS hospitals,
                       COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'ambulance_station')::int AS ambulance_stations
                FROM toronto_wards w
                LEFT JOIN civic_health_facilities h ON h.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY total DESC
                """
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COUNT(h.facility_id)::int AS total,
                       COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'hospital')::int AS hospitals,
                       COUNT(h.facility_id) FILTER (WHERE h.facility_type = 'ambulance_station')::int AS ambulance_stations
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_health_facilities h ON h.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY total DESC
                """
            )
            by_neighbourhood = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT facility_id, name, facility_type, address, hospital_group, ward_number, neighbourhood_name, lon, lat
                FROM civic_health_facilities
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                ORDER BY CASE facility_type WHEN 'hospital' THEN 0 WHEN 'ambulance_station' THEN 1 WHEN 'community_health' THEN 2 ELSE 3 END, name
                LIMIT 250
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            facilities_dir = [dict(r) for r in cur.fetchall()]

            # EMS Response time standard trend
            ems_y0, ems_y1, ems_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ems_performance WHERE metric_source = 'response_time_standard' AND year >= %s",
                year_from,
                year_to,
                label="Paramedic response standards",
            )
            ph_y0, ph_y1, ph_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_ems_performance WHERE metric_source = 'prehospital_care' AND year >= %s",
                year_from,
                year_to,
                label="Paramedic call volumes",
            )
            _, _, er_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(LEFT(period_key, 4)::int)::int AS mn, MAX(LEFT(period_key, 4)::int)::int AS mx FROM civic_er_wait_times WHERE period_key ~ '^[0-9]{4}' AND LEFT(period_key, 4)::int >= %s",
                year_from,
                year_to,
                label="Ontario Health ER wait times",
            )
            cur.execute(
                """
                SELECT year, metric_name, metric_value, target_value
                FROM civic_ems_performance
                WHERE metric_source = 'response_time_standard'
                  AND category = 'Land Ambulance Services'
                  AND year >= 2016
                ORDER BY year, metric_name
                """
            )
            rt_by_yr: dict[int, dict[str, Any]] = {}
            for r in cur.fetchall():
                yr = int(r["year"])
                if yr not in rt_by_yr:
                    rt_by_yr[yr] = {"year": yr}
                mn = str(r["metric_name"])
                if mn.startswith("SCA"):
                    rt_by_yr[yr]["SCA"] = _num(r["metric_value"])
                    rt_by_yr[yr]["SCA_target"] = _num(r["target_value"])
                elif mn.startswith("CTAS 1"):
                    rt_by_yr[yr]["CTAS_1"] = _num(r["metric_value"])
                    rt_by_yr[yr]["CTAS_1_target"] = _num(r["target_value"])
                elif mn.startswith("CTAS 2"):
                    rt_by_yr[yr]["CTAS_2"] = _num(r["metric_value"])
                    rt_by_yr[yr]["CTAS_2_target"] = _num(r["target_value"])
                elif mn.startswith("CTAS 3"):
                    rt_by_yr[yr]["CTAS_3"] = _num(r["metric_value"])
            ems_rt_trend = list(rt_by_yr.values())

            cur.execute(
                """
                SELECT year, metric_name, metric_value, unit
                FROM civic_ems_performance
                WHERE metric_source = 'prehospital_care'
                  AND year >= 2016
                ORDER BY year, metric_name
                """
            )
            ph_by_yr: dict[int, dict[str, Any]] = {}
            for r in cur.fetchall():
                yr = int(r["year"])
                if yr not in ph_by_yr:
                    ph_by_yr[yr] = {"year": yr}
                mn = str(r["metric_name"]).lower()
                if "request for service" in mn:
                    ph_by_yr[yr]["requests"] = int(_num(r["metric_value"]))
                elif "transport" in mn:
                    ph_by_yr[yr]["transports"] = int(_num(r["metric_value"]))
            prehospital_trend = list(ph_by_yr.values())

    er_wait_times = get_er_wait_times_summary(ward_number=ward_number, neighbourhood=neighbourhood, dsn=dsn)
    latest_rt = (
        next((row for row in ems_rt_trend if row["year"] == ems_y1), ems_rt_trend[-1])
        if ems_rt_trend
        else {}
    )
    hlth_highlight_yr = ems_y1 if year_from is not None and year_from == year_to else None
    map_points = [
        {"id": f["facility_id"], "label": f["name"], "category": f["facility_type"], "lon": f["lon"], "lat": f["lat"]}
        for f in facilities_dir
    ]

    scope_hlth: dict[str, Any] = {"ward_number": ward_number, "neighbourhood": nbhd_name, "containing_ward": nbhd_ward, "year_from": year_from, "year_to": year_to}
    hlth_note = _merge_notes(
        f"Hospital, clinic, and ambulance station counts are exact for {nbhd_name}. Ambulance response trends are citywide." if nbhd_name else None,
        [n for n in (ems_note, ph_note, er_note) if n],
    )
    if hlth_note:
        scope_hlth["note"] = hlth_note
    return {
        "pillar": "hospitals",
        "scope": scope_hlth,
        "kpis": [
            {"id": "hospitals", "label": "Hospital Sites", "display_value": f"{type_map.get('hospital', 0):,}", "sublabel": "Ontario Ministry of Health", "provenance": _prov(receipts, "ontario-mohserlo", "Official registry")},
            {"id": "all_health", "label": "Health Facilities", "display_value": f"{sum(type_map.values()):,}", "sublabel": f"{type_map.get('community_health', 0)} community · {type_map.get('ltc', 0)} long-term care", "provenance": _prov(receipts, "ontario-mohserlo", "Official registry")},
            {"id": "ems_stations", "label": "Ambulance Stations", "display_value": f"{type_map.get('ambulance_station', 0):,}", "sublabel": "Toronto Paramedic Services", "provenance": _prov(receipts, "toronto-ambulance-stations", "Current")},
            {"id": "ems_ctas1", "label": "911 Critical Response", "display_value": f"{latest_rt.get('CTAS_1', '—')}%", "sublabel": f"Target {latest_rt.get('CTAS_1_target', 75)}% ({latest_rt.get('year', '')}) · Avg ER doctor wait {er_wait_times.get('toronto_summary', {}).get('avg_pia_hrs') or '—'}h", "provenance": _prov(receipts, "toronto-ems-response-time", "2016–2025")},
        ],
        "by_type": by_type,
        "by_ward": by_ward,
        "by_neighbourhood": by_neighbourhood,
        "ems_response_trend": ems_rt_trend,
        "prehospital_trend": prehospital_trend,
        "highlighted_year": hlth_highlight_yr,
        "er_wait_times": er_wait_times,
        "facilities": [f for f in facilities_dir if f["facility_type"] in ("hospital", "ambulance_station", "community_health")][:120],
        "map_points": map_points,
        "provenance": {
            "mohserlo": _prov(receipts, "ontario-mohserlo", "Official registry"),
            "ambulance": _prov(receipts, "toronto-ambulance-stations", "Current"),
            "ems_rt": _prov(receipts, "toronto-ems-response-time", "2016–2025"),
            "prehospital": _prov(receipts, "toronto-prehospital-metrics", "2016–2025"),
            "er_wait_times": er_wait_times.get("provenance"),
        },
    }


def get_pillar_parks(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_municipal_parks_pillar
        if jur["jurisdiction_id"] in MUNICIPAL_CITIES:
            return get_municipal_parks_pillar(jur, ward_number=ward_number, dsn=dsn)
        return build_planned_pillar_response("parks", jur)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur, ("toronto-green-spaces", "toronto-park-facilities", "toronto-street-trees")
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_name else ward_number

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(ROUND((SUM(g.area_m2) / 10000.0)::numeric, 1)::float, 0.0) AS parkland_ha,
                       CASE WHEN w.area_km2 > 0
                            THEN ROUND(((COALESCE(SUM(g.area_m2), 0) / 1000000.0) / w.area_km2 * 100.0)::numeric, 1)::float
                            ELSE 0.0 END AS parkland_pct,
                       COUNT(g.space_id)::int AS green_space_count
                FROM toronto_wards w
                LEFT JOIN civic_green_spaces g ON g.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name, w.area_km2
                ORDER BY parkland_ha DESC
                """
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       ROUND(n.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(ROUND((SUM(g.area_m2) / 10000.0)::numeric, 1)::float, 0.0) AS parkland_ha,
                       CASE WHEN n.area_km2 > 0
                            THEN ROUND(((COALESCE(SUM(g.area_m2), 0) / 1000000.0) / n.area_km2 * 100.0)::numeric, 1)::float
                            ELSE 0.0 END AS parkland_pct,
                       COUNT(g.space_id)::int AS green_space_count
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_green_spaces g ON g.neighbourhood_name = n.area_name
                GROUP BY n.area_name, n.area_km2
                ORDER BY parkland_ha DESC
                """
            )
            by_neighbourhood = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(NULLIF(area_class, ''), 'Park') AS name,
                       COUNT(*)::int AS count,
                       ROUND((SUM(area_m2) / 10000.0)::numeric, 1)::float AS hectares
                FROM civic_green_spaces
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY 1 ORDER BY hectares DESC LIMIT 10
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            by_class = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(NULLIF(facility_type, ''), 'Park') AS name, COUNT(*)::int AS value
                FROM civic_park_facilities
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY 1 ORDER BY value DESC LIMIT 10
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            fac_by_type = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT amenities FROM civic_park_facilities
                WHERE amenities IS NOT NULL
                  AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                    OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            amenity_counts: dict[str, int] = {}
            for r in cur.fetchall():
                for part in str(r["amenities"]).split(","):
                    label = part.strip()
                    if label and label.lower() != "none":
                        amenity_counts[label] = amenity_counts.get(label, 0) + 1
            top_amenities = [
                {"name": k, "value": v}
                for k, v in sorted(amenity_counts.items(), key=lambda x: -x[1])[:12]
            ]

            cur.execute(
                """
                SELECT common_name AS species,
                       SUM(tree_count)::int AS count,
                       ROUND(AVG(avg_dbh_cm)::numeric, 1)::float AS avg_dbh_cm
                FROM civic_street_trees_ward_summary
                WHERE (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY 1 ORDER BY count DESC LIMIT 15
                """,
                (eff_ward, eff_ward),
            )
            top_species = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(SUM(tree_count), 0)::int AS total_trees,
                       ROUND(AVG(avg_dbh_cm)::numeric, 1)::float AS avg_dbh
                FROM civic_street_trees_ward_summary
                WHERE (%s::int IS NULL OR ward_number = %s::int)
                """,
                (eff_ward, eff_ward),
            )
            tree_tot = cur.fetchone() or {"total_trees": 0, "avg_dbh": 0.0}

            cur.execute(
                """
                SELECT facility_id, asset_name, facility_type, lon, lat
                FROM civic_park_facilities
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                LIMIT 220
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            map_points = [
                {"id": r["facility_id"], "label": r["asset_name"] or "Park", "category": r["facility_type"] or "Park", "lon": r["lon"], "lat": r["lat"]}
                for r in cur.fetchall()
            ]

    if nbhd_name:
        nb_match = next((x for x in by_neighbourhood if x["neighbourhood_name"].lower() == nbhd_name.lower()), None)
        tot_ha = nb_match["parkland_ha"] if nb_match else 0.0
        pct = nb_match["parkland_pct"] if nb_match else 0.0
        tot_gs = nb_match["green_space_count"] if nb_match else 0
    else:
        scoped = [w for w in by_ward if w["ward_number"] == ward_number] if ward_number is not None else by_ward
        tot_ha = round(sum(w["parkland_ha"] for w in scoped), 1)
        tot_area = sum(w["area_km2"] for w in scoped)
        pct = round((tot_ha / 100.0) / tot_area * 100.0, 1) if tot_area > 0 else 0.0
        tot_gs = sum(w["green_space_count"] for w in scoped)
    tot_pf = sum(r["value"] for r in fac_by_type)

    scope_parks: dict[str, Any] = {"ward_number": ward_number, "neighbourhood": nbhd_name, "containing_ward": nbhd_ward, "year_from": year_from, "year_to": year_to}
    if nbhd_name and eff_ward:
        scope_parks["note"] = f"Green space and park amenities are exact for {nbhd_name}. Street tree species totals are ward-level (showing Ward {eff_ward})."

    return {
        "pillar": "parks",
        "scope": scope_parks,
        "kpis": [
            {"id": "parkland_ha", "label": "Total Green Space", "display_value": f"{tot_ha:,.1f} ha" if nbhd_name else f"{tot_ha:,.0f} ha", "sublabel": f"{tot_gs:,} parks & green spaces", "provenance": _prov(receipts, "toronto-green-spaces", "Official inventory")},
            {"id": "parkland_pct", "label": "Green Space Coverage", "display_value": f"{pct}%", "sublabel": "Share of total land area", "provenance": _prov(receipts, "toronto-green-spaces", "Official inventory")},
            {"id": "park_fac", "label": "Parks & Rec Facilities", "display_value": f"{tot_pf:,}", "sublabel": f"{len(amenity_counts)} amenity types", "provenance": _prov(receipts, "toronto-park-facilities", "Current")},
            {"id": "street_trees", "label": "Street Trees", "display_value": f"{int(tree_tot['total_trees'] or 0):,}", "sublabel": f"Ward {eff_ward} · Avg trunk width {tree_tot['avg_dbh'] or 0} cm" if nbhd_name and eff_ward else f"Avg trunk width {tree_tot['avg_dbh'] or 0} cm", "provenance": _prov(receipts, "toronto-street-trees", "Current inventory")},
        ],
        "by_ward": by_ward,
        "by_neighbourhood": by_neighbourhood,
        "by_class": by_class,
        "facilities_by_type": fac_by_type,
        "top_amenities": top_amenities,
        "top_species": top_species,
        "map_points": map_points,
        "provenance": {
            "green_spaces": _prov(receipts, "toronto-green-spaces", "Official inventory"),
            "facilities": _prov(receipts, "toronto-park-facilities", "Current"),
            "trees": _prov(receipts, "toronto-street-trees", "Current inventory"),
        },
    }


def get_sync_status(dsn: str | None = None, *, limit: int = 12) -> dict[str, Any]:
    """Return recent automated/manual open-data sync runs and overall dataset receipt status."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT run_id, started_at, finished_at, mode, datasets_updated, summary_json
                FROM open_data_sync_runs
                ORDER BY started_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            runs = []
            for r in cur.fetchall():
                runs.append(
                    {
                        "run_id": r["run_id"],
                        "started_at": r["started_at"].isoformat() if r["started_at"] else None,
                        "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
                        "status": "completed" if r["finished_at"] else "running_or_incomplete",
                        "mode": r["mode"],
                        "datasets_updated": r["datasets_updated"] or [],
                        "summary": r["summary_json"] or {},
                    }
                )

            cur.execute(
                """
                SELECT COUNT(*)::int AS total_datasets,
                       COUNT(*) FILTER (WHERE content_sha256 IS NOT NULL AND content_sha256 <> '')::int AS verified_sha,
                       MAX(retrieved_at) AS latest_retrieved_at
                FROM datasets
                """
            )
            ds = cur.fetchone() or {"total_datasets": 0, "verified_sha": 0, "latest_retrieved_at": None}

    return {
        "total_datasets": int(ds["total_datasets"]),
        "verified_sha256_count": int(ds["verified_sha"]),
        "latest_retrieved_at": ds["latest_retrieved_at"].isoformat() if ds.get("latest_retrieved_at") else None,
        "runs": runs,
    }


_MONTH_LABELS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _compare_metric(
    metric_id: str,
    pillar: str,
    label: str,
    unit: str,
    value_a: float | int | None,
    value_b: float | int | None,
    good_direction: str,
    coverage_note: str,
    decimals: int = 0,
) -> dict[str, Any]:
    va = None if value_a is None else (round(float(value_a), decimals) if decimals > 0 else int(round(float(value_a))))
    vb = None if value_b is None else (round(float(value_b), decimals) if decimals > 0 else int(round(float(value_b))))
    if va is not None and vb is not None:
        raw_diff = float(va) - float(vb)
        diff: float | int = round(raw_diff, decimals) if decimals > 0 else int(round(raw_diff))
        pct_change = round(((float(va) - float(vb)) / float(vb)) * 100.0, 1) if float(vb) > 0 else None
        has_both = True
    else:
        diff = None  # type: ignore[assignment]
        pct_change = None
        has_both = False
    return {
        "id": metric_id,
        "pillar": pillar,
        "label": label,
        "unit": unit,
        "value_a": va,
        "value_b": vb,
        "diff": diff,
        "pct_change": pct_change,
        "good_direction": good_direction,
        "coverage_note": coverage_note,
        "has_both": has_both,
    }


def get_year_comparison(
    *,
    year_a: int,
    year_b: int,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Compare two individual years side-by-side across all civic pillars with monthly breakdowns."""
    years = (int(year_a), int(year_b))
    yr_list = [int(year_a), int(year_b)]

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_name else ward_number

            # 1. Verify which datasets actually publish data for year_a and year_b citywide
            def _covered(sql: str) -> set[int]:
                cur.execute(sql, (yr_list,))
                return {int(r["y"]) for r in cur.fetchall() if r.get("y") is not None}

            cov_ksi = _covered("SELECT DISTINCT year::int AS y FROM civic_ksi_collisions WHERE year = ANY(%s)")
            cov_ttc = _covered("SELECT DISTINCT year::int AS y FROM civic_ttc_delays WHERE year = ANY(%s)")
            cov_311 = _covered("SELECT DISTINCT year::int AS y FROM civic_311_monthly_summary WHERE year = ANY(%s)")
            cov_wm = _covered("SELECT DISTINCT break_year::int AS y FROM civic_watermain_breaks WHERE break_year = ANY(%s)")
            cov_ems = _covered("SELECT DISTINCT year::int AS y FROM civic_ems_performance WHERE metric_source = 'response_time_standard' AND year = ANY(%s)")
            cov_ph = _covered("SELECT DISTINCT year::int AS y FROM civic_ems_performance WHERE metric_source = 'prehospital_care' AND year = ANY(%s)")
            cov_er = _covered(
                "SELECT DISTINCT LEFT(period_key, 4)::int AS y FROM civic_er_wait_times WHERE period_key ~ '^[0-9]{4}' AND LEFT(period_key, 4)::int = ANY(%s)"
            )
            cov_rider = _covered(
                "SELECT DISTINCT year::int AS y FROM civic_ttc_ridership WHERE measure_name = 'TTC Monthly Ridership' AND month IS NOT NULL AND year = ANY(%s)"
            )

            # 2. Roads (KSI collisions, scoped to neighbourhood / ward / citywide)
            ksi_agg: dict[int, dict[str, int]] = {
                y: {"total": 0, "fatal": 0, "ped": 0, "cyc": 0} for y in years
            }
            roads_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            roads_fatal_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            roads_ped_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            roads_cyc_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            cur.execute(
                """
                SELECT year::int AS yr,
                       month::int AS mo,
                       COUNT(*)::int AS total,
                       COUNT(*) FILTER (WHERE LEFT(LOWER(acclass), 5) = 'fatal')::int AS fatal,
                       COUNT(*) FILTER (WHERE involved_pedestrian)::int AS ped,
                       COUNT(*) FILTER (WHERE involved_cyclist)::int AS cyc
                FROM civic_ksi_collisions
                WHERE year = ANY(%s)
                  AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                    OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                GROUP BY year, month
                """,
                (yr_list, nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                if y in ksi_agg:
                    ksi_agg[y]["total"] += int(r["total"])
                    ksi_agg[y]["fatal"] += int(r["fatal"])
                    ksi_agg[y]["ped"] += int(r["ped"])
                    ksi_agg[y]["cyc"] += int(r["cyc"])
                mo = int(r["mo"]) if r.get("mo") is not None else 0
                if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                    roads_monthly[mo][y] += int(r["total"])
                    roads_fatal_monthly[mo][y] += int(r["fatal"])
                    roads_ped_monthly[mo][y] += int(r["ped"])
                    roads_cyc_monthly[mo][y] += int(r["cyc"])

            # 3. Transit (TTC delays, citywide)
            ttc_agg: dict[int, dict[str, int]] = {
                y: {"delay_min": 0, "incidents": 0, "subway": 0, "bus": 0, "streetcar": 0} for y in years
            }
            transit_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            transit_subway_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            transit_bus_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            transit_streetcar_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            cur.execute(
                """
                SELECT year::int AS yr, month::int AS mo, mode,
                       COUNT(*)::int AS incidents,
                       COALESCE(SUM(min_delay), 0)::int AS delay_min
                FROM civic_ttc_delays
                WHERE year = ANY(%s)
                GROUP BY year, month, mode
                """,
                (yr_list,),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                mode = str(r["mode"] or "")
                dmin = int(r["delay_min"])
                if y in ttc_agg:
                    ttc_agg[y]["delay_min"] += dmin
                    ttc_agg[y]["incidents"] += int(r["incidents"])
                    if mode in ttc_agg[y]:
                        ttc_agg[y][mode] += dmin
                mo = int(r["mo"]) if r.get("mo") is not None else 0
                if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                    transit_monthly[mo][y] += dmin
                    if mode == "subway":
                        transit_subway_monthly[mo][y] += dmin
                    elif mode == "bus":
                        transit_bus_monthly[mo][y] += dmin
                    elif mode == "streetcar":
                        transit_streetcar_monthly[mo][y] += dmin

            # 4. 311 Infrastructure & Solid Waste (ward / citywide)
            sr_agg: dict[int, dict[str, int]] = {y: {"total": 0, "open": 0, "waste": 0} for y in years}
            infra_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            infra_open_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            waste_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            cur.execute(
                """
                SELECT year::int AS yr, month::int AS mo,
                       COALESCE(SUM(request_count), 0)::int AS total,
                       COALESCE(SUM(request_count) FILTER (WHERE status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_cnt,
                       COALESCE(SUM(request_count) FILTER (WHERE POSITION('solid waste' IN LOWER(division)) > 0), 0)::int AS waste_cnt
                FROM civic_311_monthly_summary
                WHERE year = ANY(%s)
                  AND ((%s::int IS NOT NULL AND ward_number = %s::int)
                    OR (%s::int IS NULL AND ward_number BETWEEN 1 AND 25))
                GROUP BY year, month
                """,
                (yr_list, eff_ward, eff_ward, eff_ward),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                if y in sr_agg:
                    sr_agg[y]["total"] += int(r["total"])
                    sr_agg[y]["open"] += int(r["open_cnt"])
                    sr_agg[y]["waste"] += int(r["waste_cnt"])
                mo = int(r["mo"]) if r.get("mo") is not None else 0
                if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                    infra_monthly[mo][y] += int(r["total"])
                    infra_open_monthly[mo][y] += int(r["open_cnt"])
                    waste_monthly[mo][y] += int(r["waste_cnt"])

            # 5. Watermain breaks (1990-2016)
            wm_agg: dict[int, int] = {y: 0 for y in years}
            cur.execute(
                """
                SELECT break_year::int AS yr, COUNT(*)::int AS cnt
                FROM civic_watermain_breaks
                WHERE break_year = ANY(%s)
                  AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                    OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                GROUP BY break_year
                """,
                (yr_list, nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            for r in cur.fetchall():
                wm_agg[int(r["yr"])] = int(r["cnt"])

            # 6. EMS & Prehospital (citywide)
            ems_agg: dict[int, dict[str, float | None]] = {
                y: {"ctas1": None, "ctas2": None, "calls": None, "transports": None} for y in years
            }
            cur.execute(
                """
                SELECT year::int AS yr, metric_source, metric_name, metric_value
                FROM civic_ems_performance
                WHERE year = ANY(%s)
                  AND (
                    metric_source = 'prehospital_care'
                    OR (metric_source = 'response_time_standard' AND category = 'Land Ambulance Services')
                  )
                """,
                (yr_list,),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                if y not in ems_agg:
                    continue
                ms = str(r["metric_source"])
                mn = str(r["metric_name"] or "")
                val = _safe_float_opt(r["metric_value"])
                if ms == "response_time_standard":
                    if mn.startswith("CTAS 1"):
                        ems_agg[y]["ctas1"] = val
                    elif mn.startswith("CTAS 2"):
                        ems_agg[y]["ctas2"] = val
                elif ms == "prehospital_care":
                    low = mn.lower()
                    if "request for service" in low:
                        ems_agg[y]["calls"] = val
                    elif "transport" in low:
                        ems_agg[y]["transports"] = val

            # 7. Ontario Health ED PIA mean wait times (yearly + monthly)
            er_agg: dict[int, float | None] = {y: None for y in years}
            er_monthly: dict[int, dict[int, float | None]] = {m: {int(year_a): None, int(year_b): None} for m in range(1, 13)}
            cur.execute(
                """
                SELECT LEFT(period_key, 4)::int AS yr,
                       ROUND(AVG(wait_mean_hrs)::numeric, 2)::float AS avg_pia
                FROM civic_er_wait_times
                WHERE org_id <> 0
                  AND result_type = 'PIA'
                  AND period_key ~ '^[0-9]{4}'
                  AND LEFT(period_key, 4)::int = ANY(%s)
                GROUP BY 1
                """,
                (yr_list,),
            )
            for r in cur.fetchall():
                er_agg[int(r["yr"])] = _safe_float_opt(r["avg_pia"])

            cur.execute(
                """
                SELECT LEFT(period_key, 4)::int AS yr,
                       SUBSTRING(period_key, 6, 2)::int AS mo,
                       ROUND(AVG(wait_mean_hrs)::numeric, 2)::float AS avg_pia
                FROM civic_er_wait_times
                WHERE org_id <> 0
                  AND result_type = 'PIA'
                  AND period_key ~ '^[0-9]{4}-[0-9]{2}'
                  AND LEFT(period_key, 4)::int = ANY(%s)
                GROUP BY 1, 2
                """,
                (yr_list,),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                mo = int(r["mo"]) if r.get("mo") is not None else 0
                if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                    er_monthly[mo][y] = _safe_float_opt(r["avg_pia"])

            # 8. TTC Monthly Ridership (citywide)
            rider_agg: dict[int, int] = {y: 0 for y in years}
            rider_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            cur.execute(
                """
                SELECT year::int AS yr,
                       month::int AS mo,
                       ROUND(value)::bigint AS rides
                FROM civic_ttc_ridership
                WHERE measure_name = 'TTC Monthly Ridership'
                  AND month IS NOT NULL
                  AND year = ANY(%s)
                """,
                (yr_list,),
            )
            for r in cur.fetchall():
                y = int(r["yr"])
                rides = int(r["rides"] or 0)
                if y in rider_agg:
                    rider_agg[y] += rides
                mo = int(r["mo"]) if r.get("mo") is not None else 0
                if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                    rider_monthly[mo][y] += rides

            # 9. Public Safety (TPS Major Crime Indicators)
            cov_safety: set[int] = set()
            safety_agg: dict[int, int] = {y: 0 for y in years}
            safety_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            cur.execute("SELECT to_regclass('public.civic_safety_monthly') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_safety = _covered("SELECT DISTINCT year::int AS y FROM civic_safety_monthly WHERE year = ANY(%s)")
                if nbhd_name or ward_number is not None:
                    cur.execute(
                        """
                        SELECT year::int AS yr, SUM(incident_count)::int AS cnt
                        FROM civic_safety_neighbourhood_annual
                        WHERE year = ANY(%s)
                          AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                            OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                        GROUP BY year
                        """,
                        (yr_list, nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
                    )
                    for r in cur.fetchall():
                        safety_agg[int(r["yr"])] = int(r["cnt"] or 0)
                cur.execute(
                    """
                    SELECT year::int AS yr, month::int AS mo, SUM(incident_count)::int AS cnt
                    FROM civic_safety_monthly
                    WHERE year = ANY(%s)
                    GROUP BY year, month
                    """,
                    (yr_list,),
                )
                for r in cur.fetchall():
                    y = int(r["yr"])
                    mo = int(r["mo"]) if r.get("mo") is not None else 0
                    cnt = int(r["cnt"] or 0)
                    if not (nbhd_name or ward_number is not None) and y in safety_agg:
                        safety_agg[y] += cnt
                    if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                        safety_monthly[mo][y] += cnt

            # 10. Housing & Shelter System Flow (citywide monthly)
            cov_housing: set[int] = set()
            homeless_monthly: dict[int, dict[int, int | None]] = {m: {int(year_a): None, int(year_b): None} for m in range(1, 13)}
            moved_monthly = {m: {int(year_a): 0, int(year_b): 0} for m in range(1, 13)}
            homeless_avg: dict[int, int | None] = {y: None for y in years}
            moved_tot: dict[int, int] = {y: 0 for y in years}
            cur.execute("SELECT to_regclass('public.civic_shelter_flow') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_housing = _covered("SELECT DISTINCT year::int AS y FROM civic_shelter_flow WHERE year = ANY(%s)")
                cur.execute(
                    """
                    SELECT year::int AS yr, month::int AS mo, actively_homeless, moved_to_housing
                    FROM civic_shelter_flow
                    WHERE population_group = 'All Population' AND year = ANY(%s)
                    """,
                    (yr_list,),
                )
                h_vals: dict[int, list[int]] = {y: [] for y in years}
                for r in cur.fetchall():
                    y = int(r["yr"])
                    mo = int(r["mo"]) if r.get("mo") is not None else 0
                    ah = int(r["actively_homeless"] or 0)
                    mv = int(r["moved_to_housing"] or 0)
                    if y in h_vals:
                        h_vals[y].append(ah)
                        moved_tot[y] += mv
                    if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                        homeless_monthly[mo][y] = ah
                        moved_monthly[mo][y] += mv
                for y, vals in h_vals.items():
                    if vals:
                        homeless_avg[y] = int(round(sum(vals) / len(vals)))

            # 11. Climate & Weather Extremes (Environment Canada Toronto stations, monthly + annual)
            cov_climate: set[int] = set()
            climate_heat: dict[int, int] = {y: 0 for y in years}
            climate_storm: dict[int, int] = {y: 0 for y in years}
            climate_precip: dict[int, float] = {y: 0.0 for y in years}
            climate_precip_monthly: dict[int, dict[int, float | None]] = {
                m: {int(year_a): None, int(year_b): None} for m in range(1, 13)
            }
            climate_temp_monthly: dict[int, dict[int, float | None]] = {
                m: {int(year_a): None, int(year_b): None} for m in range(1, 13)
            }
            cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_climate = _covered(
                    "SELECT DISTINCT year::int AS y FROM civic_climate_monthly WHERE jurisdiction_id = 'ca-on-toronto' AND year = ANY(%s)"
                )
                cur.execute(
                    """
                    SELECT year::int AS yr, month::int AS mo,
                           extreme_heat_days, heavy_rain_days, total_precip_mm, mean_temp_c
                    FROM civic_climate_monthly
                    WHERE jurisdiction_id = 'ca-on-toronto' AND year = ANY(%s)
                    """,
                    (yr_list,),
                )
                for r in cur.fetchall():
                    y = int(r["yr"])
                    mo = int(r["mo"]) if r.get("mo") is not None else 0
                    if y in climate_heat:
                        climate_heat[y] += int(r["extreme_heat_days"] or 0)
                        climate_storm[y] += int(r["heavy_rain_days"] or 0)
                        p_val = _safe_float_opt(r["total_precip_mm"])
                        if p_val is not None:
                            climate_precip[y] += p_val
                    if 1 <= mo <= 12 and y in (int(year_a), int(year_b)):
                        climate_precip_monthly[mo][y] = (
                            round(float(r["total_precip_mm"]), 1)
                            if _safe_float_opt(r["total_precip_mm"]) is not None
                            else None
                        )
                        climate_temp_monthly[mo][y] = (
                            round(float(r["mean_temp_c"]), 1)
                            if _safe_float_opt(r["mean_temp_c"]) is not None
                            else None
                        )

            # 12. Renters & Main Street (DineSafe conditional/closed inspections by ward/year)
            cov_renters: set[int] = set()
            dinesafe_issues: dict[int, int] = {y: 0 for y in years}
            cur.execute("SELECT to_regclass('public.civic_dinesafe_ward_summary') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_renters = _covered(
                    "SELECT DISTINCT year::int AS y FROM civic_dinesafe_ward_summary WHERE jurisdiction_id = 'ca-on-toronto' AND year = ANY(%s)"
                )
                cur.execute(
                    """
                    SELECT year::int AS yr, COALESCE(SUM(inspection_count), 0)::int AS issues
                    FROM civic_dinesafe_ward_summary
                    WHERE jurisdiction_id = 'ca-on-toronto'
                      AND status IN ('Conditional', 'Closed')
                      AND year = ANY(%s)
                      AND (%s::int IS NULL OR ward_number = %s::int)
                    GROUP BY year
                    """,
                    (yr_list, eff_ward, eff_ward),
                )
                for r in cur.fetchall():
                    dinesafe_issues[int(r["yr"])] = int(r["issues"] or 0)

            # 13. City Finances (Approved Gross Operating Budget $B)
            cov_finances: set[int] = set()
            finances_gross_b: dict[int, float] = {y: 0.0 for y in years}
            cur.execute("SELECT to_regclass('public.civic_operating_budget') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_finances = _covered(
                    "SELECT DISTINCT year::int AS y FROM civic_operating_budget WHERE category_type = 'Expense' AND year = ANY(%s)"
                )
                cur.execute(
                    """
                    SELECT year::int AS yr,
                           ROUND((SUM(amount_cad) / 1000000000.0)::numeric, 2)::float AS gross_b
                    FROM civic_operating_budget
                    WHERE category_type = 'Expense' AND year = ANY(%s)
                    GROUP BY year
                    """,
                    (yr_list,),
                )
                for r in cur.fetchall():
                    gb = _safe_float_opt(r["gross_b"])
                    if gb is not None:
                        finances_gross_b[int(r["yr"])] = gb

            # 14. Childcare & Libraries (TPL annual library visits & circulation)
            cov_education: set[int] = set()
            lib_visits: dict[int, int] = {y: 0 for y in years}
            lib_circ: dict[int, int] = {y: 0 for y in years}
            cur.execute("SELECT to_regclass('public.civic_library_annual') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_education = _covered("SELECT DISTINCT year::int AS y FROM civic_library_annual WHERE year = ANY(%s)")
                cur.execute(
                    """
                    SELECT year::int AS yr,
                           COALESCE(SUM(visits), 0)::bigint AS visits,
                           COALESCE(SUM(circulation), 0)::bigint AS circ
                    FROM civic_library_annual
                    WHERE year = ANY(%s)
                    GROUP BY year
                    """,
                    (yr_list,),
                )
                for r in cur.fetchall():
                    y = int(r["yr"])
                    lib_visits[y] = int(r["visits"] or 0)
                    lib_circ[y] = int(r["circ"] or 0)

            # 15. Governance (Toronto City Council recorded motions & attendance %)
            cov_governance: set[int] = set()
            council_motions: dict[int, int] = {y: 0 for y in years}
            council_att: dict[int, float] = {y: 0.0 for y in years}
            cur.execute("SELECT to_regclass('public.civic_council_votes_annual') AS reg")
            if (cur.fetchone() or {}).get("reg"):
                cov_governance = _covered("SELECT DISTINCT year::int AS y FROM civic_council_votes_annual WHERE year = ANY(%s)")
                cur.execute(
                    """
                    SELECT year::int AS yr, total_motions, attendance_pct
                    FROM civic_council_votes_annual
                    WHERE year = ANY(%s)
                    """,
                    (yr_list,),
                )
                for r in cur.fetchall():
                    y = int(r["yr"])
                    council_motions[y] = int(r["total_motions"] or 0)
                    att = _safe_float_opt(r["attendance_pct"])
                    if att is not None:
                        council_att[y] = round(att, 1)

    metrics = [
        _compare_metric(
            "roads_ksi",
            "roads",
            "Serious & Fatal Collisions",
            "",
            ksi_agg[year_a]["total"] if year_a in cov_ksi else None,
            ksi_agg[year_b]["total"] if year_b in cov_ksi else None,
            "down",
            "Filtered area",
        ),
        _compare_metric(
            "roads_fatal",
            "roads",
            "Fatal Collisions",
            "",
            ksi_agg[year_a]["fatal"] if year_a in cov_ksi else None,
            ksi_agg[year_b]["fatal"] if year_b in cov_ksi else None,
            "down",
            "Filtered area",
        ),
        _compare_metric(
            "roads_ped",
            "roads",
            "Pedestrians Involved",
            "",
            ksi_agg[year_a]["ped"] if year_a in cov_ksi else None,
            ksi_agg[year_b]["ped"] if year_b in cov_ksi else None,
            "down",
            "Filtered area",
        ),
        _compare_metric(
            "roads_cyc",
            "roads",
            "Cyclists Involved",
            "",
            ksi_agg[year_a]["cyc"] if year_a in cov_ksi else None,
            ksi_agg[year_b]["cyc"] if year_b in cov_ksi else None,
            "down",
            "Filtered area",
        ),
        _compare_metric(
            "transit_delay_min",
            "transit",
            "TTC Delay Minutes",
            " min",
            ttc_agg[year_a]["delay_min"] if year_a in cov_ttc else None,
            ttc_agg[year_b]["delay_min"] if year_b in cov_ttc else None,
            "down",
            "All Toronto",
        ),
        _compare_metric(
            "transit_incidents",
            "transit",
            "TTC Delay Events",
            "",
            ttc_agg[year_a]["incidents"] if year_a in cov_ttc else None,
            ttc_agg[year_b]["incidents"] if year_b in cov_ttc else None,
            "down",
            "All Toronto",
        ),
        _compare_metric(
            "transit_subway_min",
            "transit",
            "Subway Delay Minutes",
            " min",
            ttc_agg[year_a]["subway"] if year_a in cov_ttc else None,
            ttc_agg[year_b]["subway"] if year_b in cov_ttc else None,
            "down",
            "All Toronto",
        ),
        _compare_metric(
            "transit_ridership",
            "transit",
            "TTC Monthly Ridership Total",
            "",
            rider_agg[year_a] if year_a in cov_rider else None,
            rider_agg[year_b] if year_b in cov_rider else None,
            "up",
            "All Toronto",
        ),
        _compare_metric(
            "waste_311",
            "waste",
            "Solid Waste 311 Requests",
            "",
            sr_agg[year_a]["waste"] if year_a in cov_311 else None,
            sr_agg[year_b]["waste"] if year_b in cov_311 else None,
            "down",
            f"Ward {eff_ward}" if nbhd_name and eff_ward else ("Filtered ward" if eff_ward else "All Toronto"),
        ),
        _compare_metric(
            "infra_311_total",
            "infrastructure",
            "Total 311 Service Requests",
            "",
            sr_agg[year_a]["total"] if year_a in cov_311 else None,
            sr_agg[year_b]["total"] if year_b in cov_311 else None,
            "neutral",
            f"Ward {eff_ward}" if nbhd_name and eff_ward else ("Filtered ward" if eff_ward else "All Toronto"),
        ),
        _compare_metric(
            "infra_311_open",
            "infrastructure",
            "Open 311 Requests",
            "",
            sr_agg[year_a]["open"] if year_a in cov_311 else None,
            sr_agg[year_b]["open"] if year_b in cov_311 else None,
            "down",
            f"Ward {eff_ward}" if nbhd_name and eff_ward else ("Filtered ward" if eff_ward else "All Toronto"),
        ),
        _compare_metric(
            "infra_watermain",
            "infrastructure",
            "Watermain Breaks (1990–2016)",
            "",
            wm_agg[year_a] if year_a in cov_wm else None,
            wm_agg[year_b] if year_b in cov_wm else None,
            "down",
            "Filtered area",
        ),
        _compare_metric(
            "hospitals_ems_ctas1",
            "hospitals",
            "911 Critical Response On-Time",
            "%",
            ems_agg[year_a]["ctas1"] if year_a in cov_ems else None,
            ems_agg[year_b]["ctas1"] if year_b in cov_ems else None,
            "up",
            "All Toronto",
            decimals=1,
        ),
        _compare_metric(
            "hospitals_ambulance_calls",
            "hospitals",
            "Ambulance Emergency Calls",
            "",
            ems_agg[year_a]["calls"] if year_a in cov_ph else None,
            ems_agg[year_b]["calls"] if year_b in cov_ph else None,
            "neutral",
            "All Toronto",
        ),
        _compare_metric(
            "hospitals_er_pia",
            "hospitals",
            "Avg ER Doctor Wait",
            "h",
            er_agg[year_a] if year_a in cov_er else None,
            er_agg[year_b] if year_b in cov_er else None,
            "down",
            "16 Toronto EDs",
            decimals=2,
        ),
        _compare_metric(
            "safety_total",
            "safety",
            "Major Crime Incidents",
            "",
            safety_agg[year_a] if year_a in cov_safety else None,
            safety_agg[year_b] if year_b in cov_safety else None,
            "down",
            scope_label_hint := (nbhd_name or (f"Ward {ward_number}" if ward_number is not None else "All Toronto")),
        ),
        _compare_metric(
            "housing_homeless",
            "housing",
            "Avg Actively Homeless",
            "",
            homeless_avg[year_a] if year_a in cov_housing else None,
            homeless_avg[year_b] if year_b in cov_housing else None,
            "down",
            "All Toronto",
        ),
        _compare_metric(
            "housing_moved",
            "housing",
            "Moved to Permanent Housing",
            "",
            moved_tot[year_a] if year_a in cov_housing else None,
            moved_tot[year_b] if year_b in cov_housing else None,
            "up",
            "All Toronto",
        ),
        _compare_metric(
            "climate_heat_days",
            "climate",
            "Extreme Heat Days (≥30°C)",
            " days",
            climate_heat[year_a] if year_a in cov_climate else None,
            climate_heat[year_b] if year_b in cov_climate else None,
            "down",
            "Environment Canada",
        ),
        _compare_metric(
            "climate_storm_days",
            "climate",
            "Heavy Rain Days (≥20 mm)",
            " days",
            climate_storm[year_a] if year_a in cov_climate else None,
            climate_storm[year_b] if year_b in cov_climate else None,
            "down",
            "Environment Canada",
        ),
        _compare_metric(
            "climate_precip_mm",
            "climate",
            "Annual Precipitation",
            " mm",
            round(climate_precip[year_a]) if year_a in cov_climate else None,
            round(climate_precip[year_b]) if year_b in cov_climate else None,
            "neutral",
            "Environment Canada",
        ),
        _compare_metric(
            "renters_dinesafe_issues",
            "renters",
            "DineSafe Conditional / Closed",
            "",
            dinesafe_issues[year_a] if year_a in cov_renters else None,
            dinesafe_issues[year_b] if year_b in cov_renters else None,
            "down",
            f"Ward {eff_ward}" if eff_ward else "All Toronto",
        ),
        _compare_metric(
            "finances_gross_b",
            "finances",
            "Approved Operating Budget ($B)",
            "B",
            finances_gross_b[year_a] if year_a in cov_finances else None,
            finances_gross_b[year_b] if year_b in cov_finances else None,
            "neutral",
            "All Toronto",
            decimals=2,
        ),
        _compare_metric(
            "education_lib_visits",
            "education",
            "Public Library In-Person Visits",
            "",
            lib_visits[year_a] if year_a in cov_education else None,
            lib_visits[year_b] if year_b in cov_education else None,
            "up",
            "100 TPL branches",
        ),
        _compare_metric(
            "education_lib_circ",
            "education",
            "Public Library Circulation",
            "",
            lib_circ[year_a] if year_a in cov_education else None,
            lib_circ[year_b] if year_b in cov_education else None,
            "up",
            "100 TPL branches",
        ),
        _compare_metric(
            "governance_council_motions",
            "governance",
            "Council Roll-Call Votes",
            "",
            council_motions[year_a] if year_a in cov_governance else None,
            council_motions[year_b] if year_b in cov_governance else None,
            "neutral",
            "All Toronto",
        ),
        _compare_metric(
            "governance_council_attendance",
            "governance",
            "Council Vote Attendance",
            "%",
            council_att[year_a] if year_a in cov_governance else None,
            council_att[year_b] if year_b in cov_governance else None,
            "up",
            "All Toronto",
            decimals=1,
        ),
    ]

    def _build_monthly(src: dict[int, dict[int, int]], cov: set[int]) -> list[dict[str, Any]]:
        has_a = year_a in cov
        has_b = year_b in cov
        return [
            {
                "month": _MONTH_LABELS[m - 1],
                "value_a": src[m][year_a] if has_a else None,
                "value_b": src[m][year_b] if has_b else None,
            }
            for m in range(1, 13)
        ]

    scope_label = nbhd_name or (f"Ward {ward_number}" if ward_number is not None else "All Toronto")
    return {
        "year_a": int(year_a),
        "year_b": int(year_b),
        "scope": {
            "ward_number": ward_number,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "label": scope_label,
        },
        "metrics": metrics,
        "monthly_series": {
            "roads": _build_monthly(roads_monthly, cov_ksi),
            "roads_fatal": _build_monthly(roads_fatal_monthly, cov_ksi),
            "roads_ped": _build_monthly(roads_ped_monthly, cov_ksi),
            "roads_cyc": _build_monthly(roads_cyc_monthly, cov_ksi),
            "transit": _build_monthly(transit_monthly, cov_ttc),
            "transit_subway": _build_monthly(transit_subway_monthly, cov_ttc),
            "transit_bus": _build_monthly(transit_bus_monthly, cov_ttc),
            "transit_streetcar": _build_monthly(transit_streetcar_monthly, cov_ttc),
            "transit_ridership": _build_monthly(rider_monthly, cov_rider),
            "waste": _build_monthly(waste_monthly, cov_311),
            "infrastructure": _build_monthly(infra_monthly, cov_311),
            "infrastructure_open": _build_monthly(infra_open_monthly, cov_311),
            "hospitals_er": [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "value_a": er_monthly[m][year_a] if year_a in cov_er else None,
                    "value_b": er_monthly[m][year_b] if year_b in cov_er else None,
                }
                for m in range(1, 13)
            ],
            "safety": _build_monthly(safety_monthly, cov_safety),
            "housing_homeless": [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "value_a": homeless_monthly[m][year_a] if year_a in cov_housing else None,
                    "value_b": homeless_monthly[m][year_b] if year_b in cov_housing else None,
                }
                for m in range(1, 13)
            ],
            "housing_moved": _build_monthly(moved_monthly, cov_housing),
            "climate_precip": [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "value_a": climate_precip_monthly[m][year_a] if year_a in cov_climate else None,
                    "value_b": climate_precip_monthly[m][year_b] if year_b in cov_climate else None,
                }
                for m in range(1, 13)
            ],
            "climate_temp": [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "value_a": climate_temp_monthly[m][year_a] if year_a in cov_climate else None,
                    "value_b": climate_temp_monthly[m][year_b] if year_b in cov_climate else None,
                }
                for m in range(1, 13)
            ],
        },
    }
