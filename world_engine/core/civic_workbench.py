"""Citywide Toronto Civic GIS Workbench Engine.

Exposes the full City of Toronto datasets already verified on disk and in PostGIS:
  - 428,167 3D buildings from `data/buildings.duckdb` (streamed by map viewport bbox)
  - 525,371 Toronto One Address Repository points
  - 25,760 City of Toronto AIC Development Applications with filter facets
  - 11,719 Zoning By-law 569-2013 polygons & 2,528 Height Overlays
  - 2,489 citywide Toronto Road Restrictions (`data/roads/latest.json`)
  - 247 Municipal Energy Facilities & 37 Ontario EWRB 2024 Cohort Benchmarks
  - Citywide 2023 LiDAR Bare-Earth TIN elevation (`CGVD2013` metres)

Zero arbitrary SQL execution. Read-only, deterministic queries in EPSG:2952.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import secrets
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

import duckdb
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.ops import transform

from world_engine.config import DATA_DIR, DEFAULT_SNAPSHOT_ID, DISPLAY_SRID, METRIC_SRID, TOOL_VERSION
from world_engine.core.road_restrictions import (
    _capacity_penalty,
    _clean_source_field,
    _format_schedule,
    _parse_xml_fallback,
    classify_road_source,
)
from world_engine.core.terrain_elevation import sample_lidar_elevation, sample_terrain_profile
from world_engine.core.traffic_cameras import ensure_traffic_cameras_table, get_nearest_traffic_cameras
from world_engine.db import get_connection

TORONTO_WEST = -79.65
TORONTO_SOUTH = 43.57
TORONTO_EAST = -79.115
TORONTO_NORTH = 43.86

GTA_WEST = -80.35
GTA_SOUTH = 43.20
GTA_EAST = -78.30
GTA_NORTH = 44.55

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
BUILDINGS_DUCKDB_PATH = DATA_DIR / "buildings.duckdb"


def in_toronto_bounds(lon: float, lat: float) -> bool:
    return TORONTO_WEST <= lon <= TORONTO_EAST and TORONTO_SOUTH <= lat <= TORONTO_NORTH


def in_gta_bounds(lon: float, lat: float) -> bool:
    return GTA_WEST <= lon <= GTA_EAST and GTA_SOUTH <= lat <= GTA_NORTH


@lru_cache(maxsize=1)
def get_citywide_building_count() -> int:
    if not BUILDINGS_DUCKDB_PATH.exists():
        return 0
    with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as con:
        return int(con.execute("SELECT COUNT(*) FROM buildings").fetchone()[0])


@lru_cache(maxsize=1)
def load_citywide_road_restrictions_cached() -> dict[str, Any]:
    """Load and clean all citywide Toronto Road Restrictions from local verified snapshot."""
    latest_path = DATA_DIR / "roads" / "latest.json"
    if latest_path.exists():
        bundle = json.loads(latest_path.read_text(encoding="utf-8"))
    else:
        bundle = _parse_xml_fallback()

    raw_receipt = bundle.get("receipt", {})
    impact_counts = {"High": 0, "Medium": 0, "Low": 0}
    sources_set: set[str] = set()
    category_counts: dict[str, int] = {}
    cleaned_items: list[dict[str, Any]] = []

    for feat in bundle.get("features", []):
        props = feat.get("properties") or {}
        rid = str(feat.get("id") or props.get("ID") or "").strip()
        geom = feat.get("geometry")
        if not rid or not geom:
            continue

        lon: float | None = None
        lat: float | None = None
        coords = geom.get("coordinates")
        if geom.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
            lon, lat = float(coords[0]), float(coords[1])
        elif geom.get("type") == "LineString" and isinstance(coords, list) and coords:
            mid = coords[len(coords) // 2]
            if len(mid) >= 2:
                lon, lat = float(mid[0]), float(mid[1])
        if lon is None or lat is None:
            try:
                lon = float(props.get("Longitude"))
                lat = float(props.get("Latitude"))
            except (TypeError, ValueError):
                continue

        max_imp_raw = str(props.get("MaxImpact") or "Low").strip()
        imp_norm = max_imp_raw.capitalize() if max_imp_raw.capitalize() in impact_counts else "Low"
        impact_counts[imp_norm] += 1

        raw_work_evt = str(props.get("WorkEventType") or "")
        clean_source = _clean_source_field(props.get("Source") or raw_work_evt)
        clean_work_evt = _clean_source_field(raw_work_evt or props.get("Source"))
        source_category = classify_road_source(clean_source, clean_work_evt)
        sources_set.add(clean_source)
        category_counts[source_category] = category_counts.get(source_category, 0) + 1
        penalty = _capacity_penalty(max_imp_raw)

        row_props = {
            "id": rid,
            "road": str(props.get("Road") or "Unknown road").strip(),
            "name": str(props.get("Name") or rid).strip(),
            "source": clean_source,
            "source_category": source_category,
            "work_event_type": clean_work_evt,
            "contractor": str(props.get("Contractor") or "Unspecified").strip(),
            "max_impact": imp_norm,
            "curr_impact": str(props.get("CurrImpact") or imp_norm).strip().capitalize(),
            "directions_affected": str(props.get("DirectionsAffected") or "UNSPECIFIED").strip(),
            "schedule": _format_schedule(props),
            "description": str(props.get("Description") or "").strip(),
            "capacity_penalty": penalty,
            "lon": round(lon, 6),
            "lat": round(lat, 6),
        }
        cleaned_items.append(
            {
                "row": row_props,
                "feature": {
                    "type": "Feature",
                    "id": rid,
                    "geometry": geom,
                    "properties": row_props,
                },
            }
        )

    source_categories = [
        {"value": cat, "count": cnt}
        for cat, cnt in sorted(category_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "total": len(cleaned_items),
        "impact_counts": impact_counts,
        "sources": sorted(sources_set),
        "source_categories": source_categories,
        "receipt": {
            "name": raw_receipt.get("name", "Road Restrictions"),
            "sha256": raw_receipt.get("sha256", ""),
            "retrieved_at": raw_receipt.get("retrieved_at"),
            "source_url": raw_receipt.get("url"),
        },
        "items": cleaned_items,
    }


def get_civic_summary(dsn: str | None = None) -> dict[str, Any]:
    """Return citywide Toronto record counts and filter facets for the Civic Workbench."""
    road_bundle = load_citywide_road_restrictions_cached()
    bldg_count = get_citywide_building_count()

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS n FROM address_points")
            addr_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM zoning_areas")
            zone_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM zoning_height_overlays")
            height_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM planning_applications")
            app_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM planning_applications WHERE status = 'Under Review'")
            under_review_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM energy_facilities")
            energy_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM energy_cohorts")
            cohort_cnt = int(cur.fetchone()["n"])

            cur.execute(
                """
                SELECT ward_name
                FROM planning_applications
                WHERE ward_name IS NOT NULL AND ward_name <> ''
                GROUP BY ward_name
                ORDER BY ward_name ASC
                """
            )
            wards = [str(r["ward_name"]) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT status, COUNT(*)::int AS n
                FROM planning_applications
                WHERE status IS NOT NULL AND status <> ''
                GROUP BY status
                ORDER BY n DESC
                LIMIT 25
                """
            )
            statuses = [{"value": str(r["status"]), "count": int(r["n"])} for r in cur.fetchall()]

            cur.execute(
                """
                SELECT application_type, COUNT(*)::int AS n
                FROM planning_applications
                WHERE application_type IS NOT NULL AND application_type <> ''
                GROUP BY application_type
                ORDER BY n DESC
                """
            )
            app_types = [{"value": str(r["application_type"]), "count": int(r["n"])} for r in cur.fetchall()]

            cur.execute(
                """
                SELECT DISTINCT property_type
                FROM energy_facilities
                WHERE property_type IS NOT NULL AND property_type <> ''
                ORDER BY property_type ASC
                """
            )
            energy_types = [str(r["property_type"]) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS permit_cnt,
                    ROUND((COALESCE(SUM(est_const_cost), 0) / 1000000.0)::numeric, 1)::float AS est_cost_m
                FROM citywide_building_permits
                """
            )
            cw_perm = cur.fetchone()
            cur.execute("SELECT COUNT(*)::int AS n FROM toronto_neighbourhoods")
            nbhd_cnt = int(cur.fetchone()["n"])
            cur.execute("SELECT COUNT(*)::int AS n FROM traffic_cameras")
            cam_cnt = int(cur.fetchone()["n"])
            cur.execute(
                """
                SELECT permit_type, COUNT(*)::int AS n
                FROM citywide_building_permits
                WHERE permit_type IS NOT NULL AND permit_type <> ''
                GROUP BY permit_type
                ORDER BY n DESC
                LIMIT 20
                """
            )
            permit_types = [{"value": str(r["permit_type"]), "count": int(r["n"])} for r in cur.fetchall()]

    freshness = get_dataset_freshness(dsn)
    return {
        "city": "City of Toronto",
        "tool_version": TOOL_VERSION,
        "bounds_4326": [TORONTO_WEST, TORONTO_SOUTH, TORONTO_EAST, TORONTO_NORTH],
        "counts": {
            "buildings_3d_citywide": bldg_count,
            "address_points": addr_cnt,
            "zoning_areas": zone_cnt,
            "zoning_height_overlays": height_cnt,
            "planning_applications": app_cnt,
            "planning_applications_under_review": under_review_cnt,
            "citywide_building_permits": int(cw_perm["permit_cnt"]),
            "citywide_permits_est_const_cost_m": float(cw_perm["est_cost_m"] or 0.0),
            "toronto_neighbourhoods": nbhd_cnt,
            "road_restrictions_citywide": road_bundle["total"],
            "road_restrictions_high_impact": road_bundle["impact_counts"]["High"],
            "traffic_cameras": cam_cnt,
            "energy_facilities": energy_cnt,
            "energy_cohorts": cohort_cnt,
        },
        "facets": {
            "wards": wards,
            "statuses": statuses,
            "application_types": app_types,
            "permit_types": permit_types,
            "road_sources": road_bundle["sources"],
            "road_source_categories": road_bundle["source_categories"],
            "energy_property_types": energy_types,
        },
        "freshness": freshness,
    }


def get_dataset_freshness(dsn: str | None = None) -> dict[str, Any]:
    """Return per-dataset provenance, record counts, and latest open-data vs synthetic dates."""
    road_bundle = load_citywide_road_restrictions_cached()
    bldg_count = get_citywide_building_count()

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT dataset_id, provider, title, license, content_sha256,
                       published_at::text AS published_at,
                       retrieved_at::text AS retrieved_at,
                       quality_notes
                FROM datasets
                ORDER BY retrieved_at DESC, dataset_id ASC
                """
            )
            datasets_rows = [dict(r) for r in cur.fetchall()]

            cur.execute(
                "SELECT COUNT(*)::int AS cnt, MAX(date_submitted)::text AS latest FROM planning_applications"
            )
            app_stats = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*)::int AS cnt, MAX(issued_date)::text AS latest FROM citywide_building_permits"
            )
            perm_stats = cur.fetchone()
            cur.execute("SELECT COUNT(*)::int AS cnt FROM toronto_neighbourhoods")
            nbhd_cnt = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*)::int AS cnt FROM energy_facilities")
            energy_cnt = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*)::int AS cnt FROM zoning_areas")
            zone_cnt = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*)::int AS cnt, MAX(updated_at)::text AS latest FROM traffic_cameras")
            cam_stats = cur.fetchone()
            cur.execute("SELECT to_regclass('public.property_parcels') AS p_tbl, to_regclass('public.planning_overlays') AS ov_tbl, to_regclass('public.coa_decisions') AS coa_tbl")
            spr_tbls = cur.fetchone() or {}
            parcel_cnt = 0
            overlay_cnt = 0
            coa_cnt = 0
            if spr_tbls.get("p_tbl"):
                cur.execute("SELECT COUNT(*)::int AS cnt FROM property_parcels")
                parcel_cnt = int(cur.fetchone()["cnt"])
            if spr_tbls.get("ov_tbl"):
                cur.execute("SELECT COUNT(*)::int AS cnt FROM planning_overlays")
                overlay_cnt = int(cur.fetchone()["cnt"])
            if spr_tbls.get("coa_tbl"):
                cur.execute("SELECT COUNT(*)::int AS cnt FROM coa_decisions")
                coa_cnt = int(cur.fetchone()["cnt"])
            cur.execute(
                """
                SELECT run_id, started_at::text AS started_at, finished_at::text AS finished_at, mode, datasets_updated
                FROM open_data_sync_runs
                ORDER BY started_at DESC
                LIMIT 1
                """
            )
            last_sync_row = cur.fetchone()
            cur.execute(
                """
                SELECT COUNT(*)::int AS cnt
                FROM pipeline_segments
                WHERE data_classification = 'synthetic_demo'
                """
            )
            synth_row = cur.fetchone()
            synth_cnt = int(synth_row["cnt"]) if synth_row else 0

    by_id = {d["dataset_id"]: d for d in datasets_rows}

    def _retrieved_for(*candidates: str) -> str | None:
        for cid in candidates:
            item = by_id.get(cid)
            if item and item.get("retrieved_at"):
                return str(item["retrieved_at"])[:10]
        return None

    road_retrieved = str(road_bundle["receipt"].get("retrieved_at") or "")[:10] or None

    official_datasets = [
        {
            "key": "planning_applications",
            "title": "Development Applications (AIC)",
            "provider": "City of Toronto Open Data",
            "provenance_tier": "official_open_data",
            "record_count": int(app_stats["cnt"]),
            "as_of": _retrieved_for("toronto-aic-applications", "toronto-dev-applications-2026", "toronto_planning_applications", "toronto_aic") or app_stats["latest"],
            "notes": f"Latest application submitted {app_stats['latest'] or 'verified'} across all 25 wards.",
        },
        {
            "key": "citywide_building_permits",
            "title": "Active Building Permits (Geocoded)",
            "provider": "City of Toronto Open Data",
            "provenance_tier": "official_open_data",
            "record_count": int(perm_stats["cnt"]),
            "as_of": _retrieved_for("toronto-building-permits-active", "toronto_active_building_permits", "sprint_d_permits") or perm_stats["latest"],
            "notes": f"Latest issued permit {perm_stats['latest'] or 'verified'}; joined to City of Toronto Address Points.",
        },
        {
            "key": "toronto_neighbourhoods",
            "title": "Toronto 158 Official Neighbourhoods",
            "provider": "City of Toronto Social Development",
            "provenance_tier": "official_open_data",
            "record_count": nbhd_cnt,
            "as_of": _retrieved_for("toronto-neighbourhoods", "toronto_neighbourhoods", "sprint_d_neighbourhoods") or "2026-12-03",
            "notes": "158 boundary polygons with pre-aggregated PostGIS activity metrics.",
        },
        {
            "key": "property_parcels",
            "title": "Property Boundaries (Cadastral Parcels)",
            "provider": "City of Toronto Open Data",
            "provenance_tier": "official_open_data",
            "record_count": parcel_cnt,
            "as_of": _retrieved_for("toronto-property-boundaries") or "Official Cadastral",
            "notes": "Citywide parcel polygons with PostGIS metric lot area, perimeter, frontage & depth.",
        },
        {
            "key": "planning_overlays",
            "title": "Regulatory Overlays (Heritage, HCD, MTSA, SP, SASP, Ravine, ESA)",
            "provider": "City of Toronto City Planning",
            "provenance_tier": "official_open_data",
            "record_count": overlay_cnt,
            "as_of": _retrieved_for("toronto-heritage-register", "toronto-mtsa-overlays", "toronto-secondary-plans", "toronto-ravine-protection") or "Official Overlays",
            "notes": "9 spatial overlay categories including Heritage Register, HCD, MTSA, Secondary Plans, SASP, Ravine RNFP, ESA & Lot Coverage.",
        },
        {
            "key": "coa_decisions",
            "title": "Committee of Adjustment Minor Variance Decisions",
            "provider": "City of Toronto City Planning",
            "provenance_tier": "official_open_data",
            "record_count": coa_cnt,
            "as_of": _retrieved_for("toronto-coa-applications") or "Official CoA Decisions",
            "notes": "Active and closed Committee of Adjustment decisions since 2017 for 500 m precedent rate calculation.",
        },
        {
            "key": "road_restrictions",
            "title": "Road Restrictions & Work Events",
            "provider": "City of Toronto Transportation Services",
            "provenance_tier": "official_open_data",
            "record_count": int(road_bundle["total"]),
            "as_of": road_retrieved or "Local Snapshot",
            "notes": f"SHA-256: {str(road_bundle['receipt'].get('sha256') or '')[:12]}",
        },
        {
            "key": "traffic_cameras",
            "title": "RESCU Traffic Cameras (Live Snapshots)",
            "provider": "City of Toronto Transportation Services",
            "provenance_tier": "official_open_data",
            "record_count": int(cam_stats["cnt"]),
            "as_of": _retrieved_for("toronto-traffic-cameras") or (str(cam_stats["latest"])[:10] if cam_stats["latest"] else "Official RESCU"),
            "notes": "Intersection cameras with live JPEG snapshots from opendata.toronto.ca.",
        },
        {
            "key": "zoning_areas",
            "title": "Zoning By-law 569-2013 & Height Overlays",
            "provider": "City of Toronto City Planning",
            "provenance_tier": "official_open_data",
            "record_count": zone_cnt,
            "as_of": _retrieved_for("toronto-zoning-bylaw-569-2013", "toronto_zoning", "toronto_zoning_569_2013") or "Official By-law 569-2013",
            "notes": "Parcel zoning codes, FSI, density, and height overlay limits.",
        },
        {
            "key": "buildings_3d",
            "title": "3D Massing & 2023 Bare-Earth LiDAR",
            "provider": "City of Toronto Open Data",
            "provenance_tier": "official_open_data",
            "record_count": bldg_count,
            "as_of": _retrieved_for("toronto-3d-massing-2025") or "2023 LiDAR / Massing",
            "notes": "Citywide 3D building footprints and CGVD2013 ground elevation.",
        },
        {
            "key": "energy_facilities",
            "title": "Municipal Energy Facilities & 2024 Ontario EWRB",
            "provider": "City of Toronto & Ontario Ministry of Energy",
            "provenance_tier": "official_open_data",
            "record_count": energy_cnt,
            "as_of": _retrieved_for("toronto-municipal-energy-2024", "ontario-ewrb-2024", "toronto_energy_facilities", "ontario_ewrb_2024") or "2024 EWRB Reporting Year",
            "notes": "Reported energy, gas, water, and GHG benchmarks.",
        },
    ]

    last_sync_run = dict(last_sync_row) if last_sync_row else None

    synthetic_layers = [
        {
            "key": "subsurface_pipeline_demo",
            "title": "Underground High-Pressure Pipeline Demo Corridor",
            "provider": "ASTER Synthetic Reference / Customer BYON Upload",
            "provenance_tier": "synthetic_demo",
            "record_count": synth_cnt,
            "as_of": "Deterministic Model",
            "notes": "Clearly tagged synthetic reference line used to demonstrate CSA Z662 / 200 m encroachment screening; replace with customer GeoJSON/Shapefile upload.",
        },
        {
            "key": "scenarios_engine",
            "title": "Shadow, Housing Yield & 15-Min / EMS Access Models",
            "provider": "ASTER Geometric & NetworkX Solver",
            "provenance_tier": "synthetic_demo",
            "record_count": 0,
            "as_of": "On-Demand Compute",
            "notes": "Real-time calculations derived from official 3D buildings, zoning, Centreline road network, and GTFS schedules.",
        },
    ]

    summary_candidates = [str(d["as_of"]) for d in official_datasets if d["as_of"] and str(d["as_of"])[:4].isdigit()]
    summary_as_of = max(summary_candidates) if summary_candidates else "Verified Local Snapshot"

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary_as_of": summary_as_of,
        "last_sync_run": last_sync_run,
        "official_datasets": official_datasets,
        "synthetic_layers": synthetic_layers,
        "datasets_table": datasets_rows,
    }


def query_citywide_buildings(
    *,
    west: float,
    south: float,
    east: float,
    north: float,
    limit: int = 2500,
) -> dict[str, Any]:
    """Stream viewport 3D building footprints from citywide DuckDB (428,167 buildings)."""
    span_lon = abs(east - west)
    span_lat = abs(north - south)
    if span_lon > 0.08 or span_lat > 0.06:
        return {
            "type": "FeatureCollection",
            "snapshot_id": "toronto-citywide-2025",
            "segment_filter": None,
            "returned": 0,
            "zoom_required": True,
            "features": [],
        }
    if not BUILDINGS_DUCKDB_PATH.exists():
        return {
            "type": "FeatureCollection",
            "snapshot_id": "toronto-citywide-2025",
            "segment_filter": None,
            "returned": 0,
            "zoom_required": False,
            "features": [],
        }

    safe_limit = max(1, min(4000, int(limit)))
    with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as con:
        rows = con.execute(
            """
            SELECT id, height_m, height_source, building_source, geometry_json
            FROM buildings
            WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
            ORDER BY COALESCE(height_m, 0) DESC, id ASC
            LIMIT ?
            """,
            [west, east, south, north, safe_limit],
        ).fetchall()

    features: list[dict[str, Any]] = []
    for bid, height_m, height_source, building_source, geom_json in rows:
        try:
            geom = json.loads(geom_json)
        except Exception:
            continue
        h = float(height_m) if height_m is not None and float(height_m) > 0 else None
        fid = f"citywide:{bid}"
        features.append(
            {
                "type": "Feature",
                "id": fid,
                "properties": {
                    "feature_id": fid,
                    "max_height_m": h,
                    "height_source": height_source,
                    "building_source": building_source,
                    "estimated_four_plus_storeys": bool(h is not None and h >= 12.0),
                    "height_confidence": "measured_massing" if h is not None else "missing",
                    "in_pir": False,
                    "in_200m_corridor": False,
                },
                "geometry": geom,
            }
        )

    return {
        "type": "FeatureCollection",
        "snapshot_id": "toronto-citywide-2025",
        "segment_filter": None,
        "returned": len(features),
        "zoom_required": False,
        "features": features,
    }


def query_planning_applications(
    *,
    q: str | None = None,
    ward: str | None = None,
    status: str | None = None,
    app_type: str | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    limit: int = 150,
    offset: int = 0,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Filter, search, and paginate real City of Toronto AIC development applications."""
    clauses = ["TRUE"]
    params: list[Any] = []

    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(address ILIKE %s OR application_num ILIKE %s OR description ILIKE %s OR ward_name ILIKE %s)")
        params.extend([like, like, like, like])
    if ward and ward.strip():
        clauses.append("ward_name = %s")
        params.append(ward.strip())
    if status and status.strip():
        clauses.append("status = %s")
        params.append(status.strip())
    if app_type and app_type.strip():
        clauses.append("application_type = %s")
        params.append(app_type.strip())
    if None not in (west, south, east, north):
        clauses.append("lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s")
        params.extend([float(west), float(east), float(south), float(north)])  # type: ignore[arg-type]

    where_sql = " AND ".join(clauses)
    safe_limit = max(1, min(500, int(limit)))
    safe_offset = max(0, int(offset))

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*)::int AS total FROM planning_applications WHERE {where_sql}", params)
            total_matching = int(cur.fetchone()["total"])

            cur.execute(
                f"""
                SELECT
                    application_id, application_num, application_type, status,
                    address, ward_name, date_submitted, description, application_url,
                    lon::float AS lon, lat::float AS lat
                FROM planning_applications
                WHERE {where_sql}
                ORDER BY date_submitted DESC NULLS LAST, application_num DESC
                LIMIT %s OFFSET %s
                """,
                [*params, safe_limit, safe_offset],
            )
            db_rows = cur.fetchall()

    rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    for r in db_rows:
        row_obj = {
            "application_id": str(r["application_id"]),
            "application_num": str(r["application_num"]),
            "application_type": r["application_type"],
            "status": r["status"],
            "address": r["address"],
            "ward_name": r["ward_name"],
            "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
            "description": r["description"],
            "application_url": r["application_url"],
            "lon": round(float(r["lon"]), 6),
            "lat": round(float(r["lat"]), 6),
        }
        rows.append(row_obj)
        features.append(
            {
                "type": "Feature",
                "id": row_obj["application_id"],
                "geometry": {"type": "Point", "coordinates": [row_obj["lon"], row_obj["lat"]]},
                "properties": row_obj,
            }
        )

    return {
        "total_matching": total_matching,
        "returned": len(rows),
        "offset": safe_offset,
        "features": {"type": "FeatureCollection", "returned": len(features), "features": features},
        "rows": rows,
    }


def query_citywide_road_restrictions(
    *,
    q: str | None = None,
    impact: str | None = None,
    source: str | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    limit: int = 250,
) -> dict[str, Any]:
    """Filter and return citywide Toronto Road Restrictions (2,489 records)."""
    bundle = load_citywide_road_restrictions_cached()
    q_low = q.strip().lower() if q and q.strip() else None
    imp_norm = impact.strip().capitalize() if impact and impact.strip() else None
    src_norm = source.strip().lower() if source and source.strip() else None
    has_bbox = None not in (west, south, east, north)

    matched_rows: list[dict[str, Any]] = []
    matched_feats: list[dict[str, Any]] = []
    filtered_impacts = {"High": 0, "Medium": 0, "Low": 0}

    for item in bundle["items"]:
        rp = item["row"]
        if imp_norm and rp["max_impact"] != imp_norm:
            continue
        if src_norm:
            if src_norm != rp["source_category"].lower() and src_norm not in rp["source"].lower():
                continue
        if has_bbox and not (
            float(west) <= rp["lon"] <= float(east) and float(south) <= rp["lat"] <= float(north)  # type: ignore[arg-type]
        ):
            continue
        if q_low:
            hay = f"{rp['road']} {rp['name']} {rp['contractor']} {rp['source']} {rp['description']}".lower()
            if q_low not in hay:
                continue

        filtered_impacts[rp["max_impact"]] = filtered_impacts.get(rp["max_impact"], 0) + 1
        matched_rows.append(rp)
        matched_feats.append(item["feature"])

    # Prioritize High -> Medium -> Low for operational clarity
    order_rank = {"High": 0, "Medium": 1, "Low": 2}
    paired = sorted(zip(matched_rows, matched_feats), key=lambda pair: (order_rank.get(pair[0]["max_impact"], 3), pair[0]["road"]))
    safe_limit = max(1, min(1000, int(limit)))
    sliced = paired[:safe_limit]

    return {
        "total_matching": len(matched_rows),
        "returned": len(sliced),
        "impact_counts": filtered_impacts,
        "receipt": bundle["receipt"],
        "features": {
            "type": "FeatureCollection",
            "returned": len(sliced),
            "features": [p[1] for p in sliced],
        },
        "rows": [p[0] for p in sliced],
    }


def query_citywide_energy(
    *,
    q: str | None = None,
    property_type: str | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return citywide Toronto municipal energy reporting facilities and 2024 EWRB cohorts."""
    clauses = ["TRUE"]
    params: list[Any] = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(name ILIKE %s OR address ILIKE %s OR property_type ILIKE %s OR region ILIKE %s)")
        params.extend([like, like, like, like])
    if property_type and property_type.strip():
        clauses.append("property_type = %s")
        params.append(property_type.strip())
    if None not in (west, south, east, north):
        clauses.append("lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s")
        params.extend([float(west), float(east), float(south), float(north)])  # type: ignore[arg-type]

    where_sql = " AND ".join(clauses)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS total FROM energy_facilities")
            total_fac = int(cur.fetchone()["total"])

            cur.execute(
                f"""
                SELECT facility_id, publisher_id, name, address, property_type, region,
                       lon::float AS lon, lat::float AS lat
                FROM energy_facilities
                WHERE {where_sql}
                ORDER BY name ASC
                """,
                params,
            )
            fac_rows = cur.fetchall()

            cur.execute(
                """
                SELECT cohort_id, property_type, reporting_year, reporting_records,
                       median_site_eui, median_gas_intensity, median_electricity_intensity,
                       median_water_intensity, median_ghg_intensity
                FROM energy_cohorts
                ORDER BY reporting_records DESC
                """
            )
            cohorts = cur.fetchall()

    rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    for r in fac_rows:
        row_obj = {
            "facility_id": str(r["facility_id"]),
            "publisher_id": r["publisher_id"],
            "name": str(r["name"]),
            "address": r["address"],
            "property_type": r["property_type"],
            "region": r["region"],
            "lon": round(float(r["lon"]), 6),
            "lat": round(float(r["lat"]), 6),
        }
        rows.append(row_obj)
        features.append(
            {
                "type": "Feature",
                "id": row_obj["facility_id"],
                "geometry": {"type": "Point", "coordinates": [row_obj["lon"], row_obj["lat"]]},
                "properties": row_obj,
            }
        )

    return {
        "total_facilities": total_fac,
        "returned": len(rows),
        "features": {"type": "FeatureCollection", "returned": len(features), "features": features},
        "facilities": rows,
        "cohorts": cohorts,
    }


def _find_citywide_building_at(lon: float, lat: float, feature_id: str | None = None) -> dict[str, Any] | None:
    if not BUILDINGS_DUCKDB_PATH.exists():
        return None
    raw_id = None
    if feature_id:
        raw_id = feature_id.replace("citywide:", "").replace("bldg:2025-", "").replace("bldg:2018-", "")

    with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as con:
        rows = []
        if raw_id:
            rows = con.execute(
                "SELECT id, height_m, height_source, building_source, geometry_json FROM buildings WHERE id = ? LIMIT 1",
                [raw_id],
            ).fetchall()
        if not rows:
            pad = 0.00045
            rows = con.execute(
                """
                SELECT id, height_m, height_source, building_source, geometry_json
                FROM buildings
                WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
                ORDER BY COALESCE(height_m, 0) DESC
                LIMIT 25
                """,
                [lon - pad, lon + pad, lat - pad, lat + pad],
            ).fetchall()

    if not rows:
        return None

    pt_4326 = Point(lon, lat)
    pt_2952 = transform(TO_METRIC, pt_4326)
    best_row = None
    best_dist = 25.0

    for bid, height_m, height_source, building_source, geom_json in rows:
        try:
            g4326 = shape(json.loads(geom_json))
        except Exception:
            continue
        if raw_id and str(bid) == raw_id:
            best_row = (bid, height_m, height_source, building_source, g4326)
            break
        if g4326.contains(pt_4326):
            best_row = (bid, height_m, height_source, building_source, g4326)
            break
        d_m = transform(TO_METRIC, g4326).distance(pt_2952)
        if d_m < best_dist:
            best_dist = d_m
            best_row = (bid, height_m, height_source, building_source, g4326)

    if not best_row:
        return None
    bid, height_m, height_source, building_source, g4326 = best_row
    g2952 = transform(TO_METRIC, g4326)
    h = round(float(height_m), 2) if height_m is not None and float(height_m) > 0 else None
    return {
        "feature_id": feature_id or f"citywide:{bid}",
        "source_building_id": str(bid),
        "max_height_m": h,
        "estimated_storeys": max(1, int(round(h / 3.1))) if h is not None else None,
        "footprint_area_m2": round(float(g2952.area), 1),
        "height_source": height_source,
        "building_source": building_source,
    }


def get_citywide_site_dossier(
    *,
    lon: float,
    lat: float,
    feature_id: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Build a complete citywide Zoning, Massing, Development, Road Ops & Energy dossier for any Toronto/GTA point."""
    if not in_gta_bounds(lon, lat):
        raise ValueError("Location lies outside Greater Toronto Area bounds.")

    x_m, y_m = TO_METRIC(lon, lat)
    bldg = _find_citywide_building_at(lon, lat, feature_id=feature_id) if in_toronto_bounds(lon, lat) else None
    lidar = sample_lidar_elevation(lon, lat)
    terrain_relief = sample_terrain_profile(lon, lat, 60.0) if lidar.elevation_cgvd2013_m is not None else None

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1. Nearest official Toronto address point within 65 m
            cur.execute(
                """
                SELECT full_address, municipality,
                       ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 1)::float AS dist_m
                FROM address_points
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 65.0)
                ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                LIMIT 1
                """,
                (x_m, y_m, x_m, y_m, x_m, y_m),
            )
            addr_row = cur.fetchone()

            # 2. Zoning By-law 569-2013 & Height Overlay at site (or within 25 m if click was on sidewalk edge)
            cur.execute(
                """
                SELECT zn_zone, zn_holding, fsi_total, density, units, attributes
                FROM zoning_areas
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 20.0)
                ORDER BY ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC
                LIMIT 1
                """,
                (x_m, y_m, x_m, y_m),
            )
            z_row = cur.fetchone()

            cur.execute(
                """
                SELECT ht_label_m, ht_stories, ht_string
                FROM zoning_height_overlays
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 20.0)
                ORDER BY ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC,
                         ht_label_m DESC NULLS LAST
                LIMIT 1
                """,
                (x_m, y_m, x_m, y_m),
            )
            zh_row = cur.fetchone()

            # 3. Nearby AIC Development Applications within 350 m
            cur.execute(
                """
                SELECT application_id, application_num, application_type, status, address,
                       ward_name, date_submitted, description, application_url, lon::float, lat::float,
                       ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                FROM planning_applications
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 350.0)
                ORDER BY ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC,
                         date_submitted DESC NULLS LAST
                LIMIT 8
                """,
                (x_m, y_m, x_m, y_m, x_m, y_m),
            )
            nearby_apps = [
                {
                    "application_id": str(r["application_id"]),
                    "application_num": str(r["application_num"]),
                    "application_type": r["application_type"],
                    "status": r["status"],
                    "address": r["address"],
                    "ward_name": r["ward_name"],
                    "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
                    "description": r["description"],
                    "application_url": r["application_url"],
                    "lon": round(float(r["lon"]), 6),
                    "lat": round(float(r["lat"]), 6),
                    "distance_m": float(r["distance_m"]),
                }
                for r in cur.fetchall()
            ]

            # 4. Citywide Active Building Permits within 50 m & detailed list within 150 m
            cur.execute(
                """
                SELECT COUNT(*)::int AS cnt
                FROM citywide_building_permits
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 50.0)
                """,
                (x_m, y_m),
            )
            permits_50m = int(cur.fetchone()["cnt"])

            cur.execute(
                """
                SELECT
                    permit_id, permit_num, permit_type, work_type, status,
                    issued_date, address, builder_name, est_const_cost,
                    dwelling_units_created, ground_disturbance_flag,
                    ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                FROM citywide_building_permits
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 150.0)
                ORDER BY ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC,
                         COALESCE(est_const_cost, 0) DESC,
                         issued_date DESC NULLS LAST
                LIMIT 8
                """,
                (x_m, y_m, x_m, y_m, x_m, y_m),
            )
            nearby_permits = [
                {
                    "permit_id": str(r["permit_id"]),
                    "permit_num": str(r["permit_num"]),
                    "permit_type": str(r["permit_type"]),
                    "work_type": r["work_type"],
                    "status": str(r["status"]),
                    "issued_date": r["issued_date"].isoformat() if r["issued_date"] else None,
                    "address": r["address"],
                    "builder_name": r["builder_name"],
                    "est_const_cost": float(r["est_const_cost"]) if r["est_const_cost"] is not None else None,
                    "dwelling_units_created": int(r["dwelling_units_created"] or 0),
                    "ground_disturbance_flag": bool(r["ground_disturbance_flag"]),
                    "distance_m": float(r["distance_m"]),
                }
                for r in cur.fetchall()
            ]
            active_permits_150m_cost_m = round(
                sum((p["est_const_cost"] or 0.0) for p in nearby_permits) / 1_000_000.0,
                2,
            )

            # 4b. Neighbourhood Lookup (158 Official City of Toronto Neighbourhoods)
            cur.execute(
                """
                SELECT area_code, area_name
                FROM toronto_neighbourhoods
                WHERE ST_Intersects(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))
                LIMIT 1
                """,
                (x_m, y_m),
            )
            nbhd_row = cur.fetchone()

            # 5. Nearby Civic & Municipal Energy Facilities within 1,000 m
            cur.execute(
                """
                SELECT facility_id, name, address, property_type, lon::float, lat::float,
                       ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                FROM energy_facilities
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 1000.0)
                ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                LIMIT 8
                """,
                (x_m, y_m, x_m, y_m, x_m, y_m),
            )
            nearby_facilities = [
                {
                    "facility_id": str(r["facility_id"]),
                    "name": str(r["name"]),
                    "address": r["address"],
                    "property_type": r["property_type"],
                    "lon": round(float(r["lon"]), 6),
                    "lat": round(float(r["lat"]), 6),
                    "distance_m": float(r["distance_m"]),
                }
                for r in cur.fetchall()
            ]

            # 6. Ontario EWRB 2024 Cohort Benchmark
            nearest_ptype = (
                nearby_facilities[0]["property_type"]
                if nearby_facilities and nearby_facilities[0]["distance_m"] <= 55.0 and nearby_facilities[0]["property_type"]
                else ("Multifamily Housing" if bldg and (bldg["max_height_m"] or 0) >= 12.0 else "Office")
            )
            cur.execute(
                """
                SELECT property_type, reporting_year, reporting_records,
                       median_site_eui, median_gas_intensity, median_electricity_intensity, median_ghg_intensity
                FROM energy_cohorts
                WHERE property_type = %s
                ORDER BY reporting_records DESC
                LIMIT 1
                """,
                (nearest_ptype,),
            )
            ec_row = cur.fetchone()
            if not ec_row:
                cur.execute(
                    """
                    SELECT property_type, reporting_year, reporting_records,
                           median_site_eui, median_gas_intensity, median_electricity_intensity, median_ghg_intensity
                    FROM energy_cohorts
                    ORDER BY reporting_records DESC
                    LIMIT 1
                    """
                )
                ec_row = cur.fetchone()

            # 6b. Cadastral Property Parcel Lookup + Regulatory Overlays (9 types) + CoA Precedents
            parcel_info: dict[str, Any] | None = None
            heritage_records: list[dict[str, Any]] = []
            hcd_records: list[dict[str, Any]] = []
            mtsa_records: list[dict[str, Any]] = []
            secondary_plan_records: list[dict[str, Any]] = []
            sasp_records: list[dict[str, Any]] = []
            ravine_records: list[dict[str, Any]] = []
            esa_records: list[dict[str, Any]] = []
            overlay_coverage_pct: float | None = None
            overlay_policy_area: str | None = None
            nearby_coa: list[dict[str, Any]] = []
            coa_precedent_stats: dict[str, Any] | None = None

            cur.execute(
                """
                SELECT to_regclass('public.property_parcels') AS parcel_tbl,
                       to_regclass('public.planning_overlays') AS ov_tbl,
                       to_regclass('public.coa_decisions') AS coa_tbl
                """
            )
            reg_tbls = cur.fetchone()
            if reg_tbls and reg_tbls["parcel_tbl"]:
                try:
                    cur.execute(
                        """
                        SELECT parcel_id, feature_type, stated_area_raw,
                               area_m2::float AS area_m2,
                               perimeter_m::float AS perimeter_m,
                               est_frontage_m::float AS est_frontage_m,
                               est_depth_m::float AS est_depth_m,
                               ST_AsGeoJSON(ST_Transform(geom_2952, 4326), 6) AS geometry_json
                        FROM property_parcels
                        WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 15.0)
                        ORDER BY
                            (ST_Contains(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))
                             AND COALESCE(feature_type, '') NOT IN ('ROAD', 'RESERVE')
                             AND area_m2 >= 80) DESC,
                            ST_Contains(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) DESC,
                            (COALESCE(feature_type, '') NOT IN ('ROAD', 'RESERVE') AND area_m2 >= 120) DESC,
                            ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC
                        LIMIT 1
                        """,
                        (x_m, y_m, x_m, y_m, x_m, y_m, x_m, y_m),
                    )
                    pr = cur.fetchone()
                    if pr and pr["area_m2"] is not None:
                        parcel_info = {
                            "parcel_id": str(pr["parcel_id"]),
                            "feature_type": pr["feature_type"],
                            "lot_area_m2": float(pr["area_m2"]),
                            "perimeter_m": float(pr["perimeter_m"]) if pr["perimeter_m"] is not None else None,
                            "est_frontage_m": float(pr["est_frontage_m"]) if pr["est_frontage_m"] is not None else None,
                            "est_depth_m": float(pr["est_depth_m"]) if pr["est_depth_m"] is not None else None,
                            "stated_area_raw": pr["stated_area_raw"],
                            "geometry_4326": json.loads(pr["geometry_json"]) if pr.get("geometry_json") else None,
                        }
                except Exception:  # noqa: BLE001
                    parcel_info = None

            if reg_tbls and reg_tbls["ov_tbl"]:
                cur.execute(
                    """
                    SELECT overlay_id, overlay_type, name, designation, reference_code,
                           ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                    FROM planning_overlays
                    WHERE (overlay_type = 'heritage' AND ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 30.0))
                       OR (overlay_type <> 'heritage' AND ST_Intersects(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)))
                    ORDER BY overlay_type ASC, distance_m ASC
                    LIMIT 25
                    """,
                    (x_m, y_m, x_m, y_m, x_m, y_m),
                )
                for r in cur.fetchall():
                    otype = str(r["overlay_type"])
                    item = {
                        "overlay_id": str(r["overlay_id"]),
                        "name": str(r["name"]),
                        "designation": r["designation"],
                        "reference_code": r["reference_code"],
                        "distance_m": float(r["distance_m"]),
                    }
                    if otype == "heritage":
                        heritage_records.append(item)
                    elif otype == "hcd":
                        hcd_records.append(item)
                    elif otype == "mtsa":
                        mtsa_records.append(item)
                    elif otype == "secondary_plan":
                        secondary_plan_records.append(item)
                    elif otype == "sasp":
                        sasp_records.append(item)
                    elif otype == "ravine":
                        ravine_records.append(item)
                    elif otype == "esa":
                        esa_records.append(item)
                    elif otype == "lot_coverage" and overlay_coverage_pct is None and r["reference_code"]:
                        try:
                            overlay_coverage_pct = float(r["reference_code"])
                        except ValueError:
                            pass
                    elif otype == "policy_area" and overlay_policy_area is None and r["reference_code"]:
                        overlay_policy_area = str(r["reference_code"]).strip()

            if reg_tbls and reg_tbls["coa_tbl"]:
                cur.execute(
                    """
                    SELECT
                        COUNT(*)::int AS total_500m,
                        COUNT(*) FILTER (WHERE decision ILIKE '%%approv%%' OR decision ILIKE '%%accept%%')::int AS approved_500m,
                        COUNT(*) FILTER (WHERE decision ILIKE '%%refus%%')::int AS refused_500m,
                        COUNT(*) FILTER (WHERE hearing_date >= CURRENT_DATE - INTERVAL '24 months')::int AS recent_24m_count
                    FROM coa_decisions
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 500.0)
                    """,
                    (x_m, y_m),
                )
                cstat = cur.fetchone()
                if cstat:
                    total_500m = int(cstat["total_500m"])
                    approved_500m = int(cstat["approved_500m"])
                    refused_500m = int(cstat["refused_500m"])
                    decided = approved_500m + refused_500m
                    coa_precedent_stats = {
                        "radius_m": 500,
                        "total_500m": total_500m,
                        "approved_500m": approved_500m,
                        "refused_500m": refused_500m,
                        "other_500m": max(0, total_500m - decided),
                        "approval_rate_pct": round((100.0 * approved_500m) / decided, 1) if decided > 0 else None,
                        "recent_24m_count": int(cstat["recent_24m_count"]),
                    }
                cur.execute(
                    """
                    SELECT coa_id, reference_num, address, hearing_date, decision, application_type, description,
                           lon::float, lat::float,
                           ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                    FROM coa_decisions
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 500.0)
                    ORDER BY hearing_date DESC NULLS LAST,
                             ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC
                    LIMIT 8
                    """,
                    (x_m, y_m, x_m, y_m, x_m, y_m),
                )
                for r in cur.fetchall():
                    nearby_coa.append(
                        {
                            "coa_id": str(r["coa_id"]),
                            "reference_num": str(r["reference_num"]),
                            "address": r["address"],
                            "hearing_date": r["hearing_date"].isoformat() if r["hearing_date"] else None,
                            "decision": r["decision"],
                            "application_type": r["application_type"],
                            "description": r["description"],
                            "lon": round(float(r["lon"]), 6),
                            "lat": round(float(r["lat"]), 6),
                            "distance_m": float(r["distance_m"]),
                        }
                    )

    # 7. Nearby Citywide Road Restrictions within 350 m
    road_bundle = load_citywide_road_restrictions_cached()
    nearby_roads: list[dict[str, Any]] = []
    for item in road_bundle["items"]:
        rp = item["row"]
        rx, ry = TO_METRIC(rp["lon"], rp["lat"])
        dist = math.hypot(rx - x_m, ry - y_m)
        if dist <= 350.0:
            nearby_roads.append({**rp, "distance_m": round(dist, 0)})
    nearby_roads.sort(key=lambda r: (r["distance_m"], r["road"]))
    nearby_roads = nearby_roads[:8]
    nearby_cameras = get_nearest_traffic_cameras(lon, lat, radius_m=1500.0, limit=2, dsn=dsn)

    matched_address = str(addr_row["full_address"]) if addr_row else None
    ward_name = next((a["ward_name"] for a in nearby_apps if a.get("ward_name")), None)
    neighbourhood_name = str(nbhd_row["area_name"]) if nbhd_row else None
    neighbourhood_code = str(nbhd_row["area_code"]) if nbhd_row else None

    gta_context: dict[str, Any] | None = None
    if not neighbourhood_name:
        with get_connection(dsn) as conn2:
            with conn2.cursor() as cur2:
                if not matched_address:
                    cur2.execute(
                        """
                        SELECT full_address, municipality_name
                        FROM gta_addresses
                        WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 120.0)
                        ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                        LIMIT 1
                        """,
                        (x_m, y_m, x_m, y_m),
                    )
                    ga = cur2.fetchone()
                    if ga:
                        matched_address = f"{ga['full_address']}, {ga['municipality_name']}"
                cur2.execute(
                    """
                    SELECT municipality_id, name, region, area_km2, app_count, address_count, coverage_tier, licence
                    FROM gta_municipalities
                    WHERE ST_Intersects(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))
                    LIMIT 1
                    """,
                    (x_m, y_m),
                )
                gm = cur2.fetchone()
                if gm:
                    cur2.execute(
                        """
                        SELECT
                            gta_app_id, municipality_name, file_num, app_type, status, address,
                            description, date_received, lon::float AS lon, lat::float AS lat,
                            ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                        FROM gta_planning_applications
                        WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 1500.0)
                        ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                        LIMIT 8
                        """,
                        (x_m, y_m, x_m, y_m, x_m, y_m),
                    )
                    near_gta_apps = [dict(r) for r in cur2.fetchall()]
                    gta_context = {
                        "municipality_id": str(gm["municipality_id"]),
                        "name": str(gm["name"]),
                        "region": str(gm["region"]),
                        "area_km2": float(gm["area_km2"] or 0.0),
                        "app_count": int(gm["app_count"] or 0),
                        "address_count": int(gm["address_count"] or 0),
                        "coverage_tier": str(gm["coverage_tier"]),
                        "licence": str(gm["licence"]),
                        "nearby_gta_applications": near_gta_apps,
                    }
                    if not ward_name:
                        ward_name = f"{gm['name']} ({gm['region']})"

    payload_hash = hashlib.sha256(
        json.dumps(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "address": matched_address,
                "neighbourhood_code": neighbourhood_code,
                "zoning": z_row["zn_zone"] if z_row else None,
                "height_cap": zh_row["ht_label_m"] if zh_row else None,
                "apps": [a["application_num"] for a in nearby_apps],
                "permits": [p["permit_num"] for p in nearby_permits],
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    title = matched_address or (bldg["feature_id"] if bldg else f"Toronto Site ({lon:.5f}, {lat:.5f})")
    md_lines = [
        f"# City of Toronto Site Dossier — {title}",
        "",
        f"- **Coordinates (WGS84):** `{lat:.6f}, {lon:.6f}` (Metric `EPSG:2952`: `{x_m:.1f} E, {y_m:.1f} N`)",
        f"- **Ward / Neighbourhood:** {ward_name or 'Toronto'}"
        + (f" · {neighbourhood_name} (#{neighbourhood_code})" if neighbourhood_name else ""),
        f"- **Zoning By-law 569-2013:** `{z_row['zn_zone'] if z_row else 'Outside zone layer'}`"
        + (f" · FSI Cap: `{z_row['fsi_total']}`" if z_row and z_row["fsi_total"] is not None else "")
        + (f" · Max Height Overlay: `{zh_row['ht_label_m']} m`" if zh_row and zh_row["ht_label_m"] is not None else ""),
        f"- **2023 Bare-Earth LiDAR Ground:** `{lidar.elevation_cgvd2013_m} m CGVD2013`"
        if lidar.elevation_cgvd2013_m is not None
        else "- **2023 Bare-Earth LiDAR Ground:** Outside TIN",
    ]
    if parcel_info:
        dims = (
            f" · Est. `{parcel_info['est_frontage_m']}m × {parcel_info['est_depth_m']}m`"
            if parcel_info.get("est_frontage_m") and parcel_info.get("est_depth_m")
            else ""
        )
        md_lines.append(
            f"- **Cadastral Property Parcel (`{parcel_info['parcel_id']}`):** Lot Area `{parcel_info['lot_area_m2']:,.1f} m²`{dims}"
        )
    active_ov_notes: list[str] = []
    if heritage_records:
        active_ov_notes.append(f"Heritage Register ({len(heritage_records)})")
    if hcd_records:
        active_ov_notes.append(f"HCD ({', '.join(h['name'] for h in hcd_records)})")
    if mtsa_records:
        active_ov_notes.append(f"MTSA ({', '.join(m['name'] for m in mtsa_records)})")
    if secondary_plan_records:
        active_ov_notes.append(f"Secondary Plan ({', '.join(s['name'] for s in secondary_plan_records)})")
    if sasp_records:
        active_ov_notes.append(f"SASP ({', '.join(s['reference_code'] or s['name'] for s in sasp_records[:3])})")
    if ravine_records:
        active_ov_notes.append("Ravine RNFP (Ch. 658)")
    if esa_records:
        active_ov_notes.append(f"ESA ({', '.join(e['name'] for e in esa_records)})")
    if active_ov_notes:
        md_lines.append(f"- **Regulatory Overlays:** {' · '.join(active_ov_notes)}")
    if coa_precedent_stats and coa_precedent_stats["total_500m"] > 0:
        rate = (
            f"{coa_precedent_stats['approval_rate_pct']}% approved"
            if coa_precedent_stats["approval_rate_pct"] is not None
            else "recorded"
        )
        md_lines.append(
            f"- **Committee of Adjustment (500 m):** `{coa_precedent_stats['total_500m']}` precedents ({rate}; `{coa_precedent_stats['approved_500m']}` approved, `{coa_precedent_stats['refused_500m']}` refused)"
        )
    if bldg:
        md_lines.append(
            f"- **Existing Building Massing:** Height `{bldg['max_height_m']} m` (~{bldg['estimated_storeys']} floors) · Footprint `{bldg['footprint_area_m2']} m²` (`{bldg['building_source']}`)"
        )
    if nearby_apps:
        md_lines.extend(["", "## Nearby Development Applications (within 350 m)"])
        for a in nearby_apps:
            md_lines.append(
                f"- **{a['application_num']}** ({a['application_type'] or 'App'} · {a['status'] or 'Recorded'} · {int(a['distance_m'])} m): {a['address'] or ''} — {a['description'] or ''}"
            )
    if nearby_permits:
        md_lines.extend(["", "## Nearby Active Building Permits (within 150 m)"])
        for p in nearby_permits:
            cost_str = f" · ${p['est_const_cost']:,.0f}" if p["est_const_cost"] is not None else ""
            md_lines.append(
                f"- **{p['permit_num']}** ({p['permit_type']} · {p['status']} · {int(p['distance_m'])} m{cost_str}): {p['address'] or ''}"
            )
    if nearby_roads:
        md_lines.extend(["", "## Nearby Road Restrictions (within 350 m)"])
        for rr in nearby_roads:
            md_lines.append(
                f"- **{rr['road']}** [{rr['max_impact']}] ({int(rr['distance_m'])} m) — {rr['name']} ({rr['schedule']})"
            )
    if nearby_facilities:
        md_lines.extend(["", "## Civic Amenities & Facilities (within 1 km)"])
        for fac in nearby_facilities:
            md_lines.append(
                f"- **{fac['name']}** ({fac['property_type'] or 'Facility'} · {int(fac['distance_m'])} m)"
            )
    md_lines.extend(["", f"Dossier Receipt SHA-256: `{payload_hash}`"])

    z_attrs = dict(z_row.get("attributes") or {}) if z_row else {}
    zn_string = str(z_attrs.get("ZN_STRING") or "").strip() or None
    has_exception = str(z_attrs.get("ZN_EXCPTN") or "").strip().upper() == "Y"
    exc_no_raw = z_attrs.get("EXCPTN_NO")
    exception_number = int(exc_no_raw) if exc_no_raw not in (None, "", -1, -1.0) else None
    bylaw_chapter = str(z_attrs.get("ZBL_CHAPT") or "").strip() or None
    bylaw_section = str(z_attrs.get("ZBL_SECTN") or "").strip() or None
    bylaw_exc_ref = str(z_attrs.get("ZBL_EXCPTN") or "").strip() or None
    holding_id_raw = z_attrs.get("HOLDING_ID")
    holding_id = str(holding_id_raw).strip() if holding_id_raw not in (None, "", -1) else None
    cov_raw = z_attrs.get("COVERAGE")
    coverage_pct = float(cov_raw) if cov_raw is not None and float(cov_raw) > 0 else overlay_coverage_pct
    prcnt_res_raw = z_attrs.get("PRCNT_RES")
    prcnt_res = float(prcnt_res_raw) if prcnt_res_raw is not None and float(prcnt_res_raw) > 0 else None
    prcnt_comm_raw = z_attrs.get("PRCNT_COMM")
    prcnt_comm = float(prcnt_comm_raw) if prcnt_comm_raw is not None and float(prcnt_comm_raw) > 0 else None
    bylaw_url = (
        f"https://www.toronto.ca/zoning/bylaw_amendments/ZBL_NewProvision_Chapter{bylaw_chapter}.htm"
        if bylaw_chapter
        else "https://www.toronto.ca/city-government/planning-development/zoning-by-law-preliminary-zoning-reviews/zoning-by-law-569-2013-2/"
    )

    return {
        "lon": round(lon, 6),
        "lat": round(lat, 6),
        "matched_address": matched_address,
        "ward_name": ward_name,
        "neighbourhood_name": neighbourhood_name,
        "neighbourhood_code": neighbourhood_code,
        "parcel": parcel_info,
        "zoning": {
            "zn_zone": z_row["zn_zone"] if z_row else None,
            "zn_holding": z_row["zn_holding"] if z_row else None,
            "fsi_total": float(z_row["fsi_total"]) if z_row and z_row["fsi_total"] is not None else None,
            "density": float(z_row["density"]) if z_row and z_row["density"] is not None else None,
            "units": int(z_row["units"]) if z_row and z_row["units"] is not None else None,
            "height_cap_m": float(zh_row["ht_label_m"]) if zh_row and zh_row["ht_label_m"] is not None else None,
            "height_cap_stories": int(zh_row["ht_stories"]) if zh_row and zh_row["ht_stories"] is not None else None,
            "height_label": zh_row["ht_string"] if zh_row else None,
            "zn_string": zn_string,
            "has_exception": has_exception,
            "exception_number": exception_number,
            "bylaw_chapter": bylaw_chapter,
            "bylaw_section": bylaw_section,
            "bylaw_exception_ref": bylaw_exc_ref,
            "holding_id": holding_id,
            "coverage_pct": coverage_pct,
            "policy_area": overlay_policy_area,
            "prcnt_res": prcnt_res,
            "prcnt_comm": prcnt_comm,
            "bylaw_url": bylaw_url,
        },
        "regulatory_overlays": {
            "is_heritage": len(heritage_records) > 0,
            "heritage_records": heritage_records,
            "in_hcd": len(hcd_records) > 0,
            "hcd_names": [h["name"] for h in hcd_records],
            "hcd_records": hcd_records,
            "in_mtsa": len(mtsa_records) > 0,
            "mtsa_names": [m["name"] for m in mtsa_records],
            "mtsa_records": mtsa_records,
            "in_secondary_plan": len(secondary_plan_records) > 0,
            "secondary_plan_names": [s["name"] for s in secondary_plan_records],
            "secondary_plan_records": secondary_plan_records,
            "in_sasp": len(sasp_records) > 0,
            "sasp_codes": [s["reference_code"] or s["name"] for s in sasp_records],
            "sasp_records": sasp_records,
            "in_ravine": len(ravine_records) > 0,
            "ravine_records": ravine_records,
            "in_esa": len(esa_records) > 0,
            "esa_names": [e["name"] for e in esa_records],
            "esa_records": esa_records,
        },
        "coa_precedent_stats": coa_precedent_stats,
        "nearby_coa_decisions": nearby_coa,
        "building": bldg,
        "lidar_elevation": lidar.model_dump(),
        "terrain_relief": terrain_relief,
        "gta_context": gta_context,
        "building_permits_within_50m": permits_50m,
        "active_permits_150m_cost_m": active_permits_150m_cost_m,
        "nearby_applications": nearby_apps,
        "nearby_permits": nearby_permits,
        "nearby_road_restrictions": nearby_roads,
        "nearby_traffic_cameras": nearby_cameras,
        "nearby_civic_facilities": nearby_facilities,
        "energy_benchmark": (
            {
                "property_type": str(ec_row["property_type"]),
                "reporting_year": int(ec_row["reporting_year"]),
                "reporting_records": int(ec_row["reporting_records"]),
                "median_site_eui_gj_m2": ec_row["median_site_eui"],
                "median_gas_gj_m2": ec_row["median_gas_intensity"],
                "median_electricity_gj_m2": ec_row["median_electricity_intensity"],
                "median_ghg_kgco2e_m2": ec_row["median_ghg_intensity"],
            }
            if ec_row
            else None
        ),
        "dossier_sha256": payload_hash,
        "markdown": "\n".join(md_lines),
    }


def compare_citywide_sites(
    sites: list[dict[str, Any]],
    dsn: str | None = None,
) -> dict[str, Any]:
    """Build a side-by-side structured comparison across 2-4 City of Toronto sites."""
    if len(sites) < 2 or len(sites) > 4:
        raise ValueError("Site comparison requires between 2 and 4 Toronto sites.")

    compared: list[dict[str, Any]] = []
    for item in sites:
        lon = float(item["lon"])
        lat = float(item["lat"])
        label = str(item.get("label") or "").strip()
        feature_id = item.get("feature_id")
        dossier = get_citywide_site_dossier(lon=lon, lat=lat, feature_id=feature_id, dsn=dsn)

        z_cap = dossier["zoning"]["height_cap_m"]
        b_height = dossier["building"]["max_height_m"] if dossier.get("building") else None
        height_headroom_m = (
            round(float(z_cap) - float(b_height), 1)
            if z_cap is not None and b_height is not None
            else None
        )
        apps = dossier.get("nearby_applications") or []
        roads = dossier.get("nearby_road_restrictions") or []
        facs = dossier.get("nearby_civic_facilities") or []
        display_label = (
            label
            or dossier.get("matched_address")
            or (dossier["building"]["feature_id"] if dossier.get("building") else None)
            or f"Toronto Site ({lon:.4f}, {lat:.4f})"
        )

        compared.append(
            {
                **dossier,
                "display_label": display_label,
                "height_headroom_m": height_headroom_m,
                "nearby_apps_count": len(apps),
                "under_review_apps_count": sum(1 for a in apps if a.get("status") == "Under Review"),
                "nearby_roads_count": len(roads),
                "high_impact_roads_count": sum(1 for r in roads if r.get("max_impact") == "High"),
                "nearest_facility_name": facs[0]["name"] if facs else None,
                "nearest_facility_m": facs[0]["distance_m"] if facs else None,
            }
        )

    comparison_sha = hashlib.sha256(
        json.dumps(
            {
                "site_hashes": [s["dossier_sha256"] for s in compared],
                "labels": [s["display_label"] for s in compared],
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    headers = ["Metric"] + [s["display_label"] for s in compared]
    md_rows = [
        ("Coordinates (WGS84)", [f"{s['lat']:.5f}, {s['lon']:.5f}" for s in compared]),
        ("Ward", [s.get("ward_name") or "Toronto" for s in compared]),
        ("Zoning By-law 569-2013", [s["zoning"]["zn_zone"] or "—" for s in compared]),
        (
            "FSI Cap",
            [f"{s['zoning']['fsi_total']}" if s["zoning"]["fsi_total"] is not None else "—" for s in compared],
        ),
        (
            "Height Cap (m)",
            [f"{s['zoning']['height_cap_m']} m" if s["zoning"]["height_cap_m"] is not None else "—" for s in compared],
        ),
        (
            "Existing Massing",
            [
                f"{s['building']['max_height_m']} m ({s['building']['footprint_area_m2']:,.0f} m²)"
                if s.get("building") and s["building"]["max_height_m"] is not None
                else (f"{s['building']['footprint_area_m2']:,.0f} m²" if s.get("building") else "Open lot / No building")
                for s in compared
            ],
        ),
        (
            "Vertical Headroom to Cap",
            [
                f"{s['height_headroom_m']:+.1f} m" if s["height_headroom_m"] is not None else "—"
                for s in compared
            ],
        ),
        (
            "2023 LiDAR Elevation",
            [
                f"{s['lidar_elevation']['elevation_cgvd2013_m']:.1f} m CGVD2013"
                if s["lidar_elevation"].get("elevation_cgvd2013_m") is not None
                else "Outside TIN"
                for s in compared
            ],
        ),
        (
            "Nearby AIC Apps (350m)",
            [f"{s['nearby_apps_count']} ({s['under_review_apps_count']} Under Review)" for s in compared],
        ),
        (
            "Road Restrictions (350m)",
            [f"{s['nearby_roads_count']} ({s['high_impact_roads_count']} High)" for s in compared],
        ),
        (
            "Nearest Civic Facility",
            [
                f"{s['nearest_facility_name']} ({int(s['nearest_facility_m'])} m)"
                if s.get("nearest_facility_name") and s.get("nearest_facility_m") is not None
                else "None in 1 km"
                for s in compared
            ],
        ),
        (
            "2024 EWRB Median EUI / GHG",
            [
                f"{s['energy_benchmark']['median_site_eui_gj_m2']:.2f} GJ/m² · {s['energy_benchmark']['median_ghg_kgco2e_m2']:.1f} kgCO₂e/m²"
                if s.get("energy_benchmark")
                and s["energy_benchmark"].get("median_site_eui_gj_m2") is not None
                and s["energy_benchmark"].get("median_ghg_kgco2e_m2") is not None
                else "—"
                for s in compared
            ],
        ),
    ]

    md_lines = [
        "# ASTER Civic — City of Toronto Side-by-Side Site Comparison",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for metric_label, vals in md_rows:
        escaped_vals = [str(v).replace("|", "/") for v in vals]
        md_lines.append("| " + " | ".join([metric_label, *escaped_vals]) + " |")
    md_lines.extend(["", f"Comparison SHA-256: `{comparison_sha}`"])

    return {
        "count": len(compared),
        "comparison_sha256": comparison_sha,
        "tool_version": TOOL_VERSION,
        "sites": compared,
        "markdown": "\n".join(md_lines),
    }


def query_citywide_permits(
    *,
    q: str | None = None,
    permit_type: str | None = None,
    status: str | None = None,
    ground_disturbance_only: bool = False,
    min_cost: float | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    limit: int = 150,
    offset: int = 0,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Filter, search, and summarize all citywide Active Building Permits."""
    clauses = ["TRUE"]
    params: list[Any] = []

    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(address ILIKE %s OR permit_num ILIKE %s OR description ILIKE %s OR builder_name ILIKE %s)"
        )
        params.extend([like, like, like, like])
    if permit_type and permit_type.strip():
        clauses.append("permit_type = %s")
        params.append(permit_type.strip())
    if status and status.strip():
        clauses.append("status = %s")
        params.append(status.strip())
    if ground_disturbance_only:
        clauses.append("ground_disturbance_flag = TRUE")
    if min_cost is not None and min_cost > 0:
        clauses.append("est_const_cost >= %s")
        params.append(float(min_cost))
    if None not in (west, south, east, north):
        clauses.append("lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s")
        params.extend([float(west), float(east), float(south), float(north)])  # type: ignore[arg-type]

    where_sql = " AND ".join(clauses)
    safe_limit = max(1, min(500, int(limit)))
    safe_offset = max(0, int(offset))

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    COUNT(*)::int AS total,
                    ROUND((COALESCE(SUM(est_const_cost), 0) / 1000000.0)::numeric, 1)::float AS cost_m,
                    COALESCE(SUM(dwelling_units_created), 0)::int AS units_created
                FROM citywide_building_permits
                WHERE {where_sql}
                """,
                params,
            )
            agg = cur.fetchone()

            cur.execute(
                f"""
                SELECT
                    permit_id, permit_num, permit_type, structure_type, work_type, status,
                    application_date, issued_date, address, postal, description, builder_name,
                    dwelling_units_created, dwelling_units_lost, est_const_cost,
                    ground_disturbance_flag, lon::float AS lon, lat::float AS lat
                FROM citywide_building_permits
                WHERE {where_sql}
                ORDER BY COALESCE(est_const_cost, 0) DESC, issued_date DESC NULLS LAST, permit_id ASC
                LIMIT %s OFFSET %s
                """,
                [*params, safe_limit, safe_offset],
            )
            db_rows = cur.fetchall()

    rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    for r in db_rows:
        row_obj = {
            "permit_id": str(r["permit_id"]),
            "permit_num": str(r["permit_num"]),
            "permit_type": str(r["permit_type"]),
            "structure_type": r["structure_type"],
            "work_type": r["work_type"],
            "status": str(r["status"]),
            "application_date": r["application_date"].isoformat() if r["application_date"] else None,
            "issued_date": r["issued_date"].isoformat() if r["issued_date"] else None,
            "address": r["address"],
            "postal": r["postal"],
            "description": r["description"],
            "builder_name": r["builder_name"],
            "dwelling_units_created": int(r["dwelling_units_created"] or 0),
            "dwelling_units_lost": int(r["dwelling_units_lost"] or 0),
            "est_const_cost": float(r["est_const_cost"]) if r["est_const_cost"] is not None else None,
            "ground_disturbance_flag": bool(r["ground_disturbance_flag"]),
            "lon": round(float(r["lon"]), 6),
            "lat": round(float(r["lat"]), 6),
        }
        rows.append(row_obj)
        features.append(
            {
                "type": "Feature",
                "id": row_obj["permit_id"],
                "geometry": {"type": "Point", "coordinates": [row_obj["lon"], row_obj["lat"]]},
                "properties": row_obj,
            }
        )

    return {
        "total_matching": int(agg["total"]),
        "total_est_cost_m": float(agg["cost_m"] or 0.0),
        "total_dwelling_units_created": int(agg["units_created"] or 0),
        "returned": len(rows),
        "offset": safe_offset,
        "features": {"type": "FeatureCollection", "returned": len(features), "features": features},
        "rows": rows,
    }


ALLOWED_NBHD_SORTS = {
    "under_review_apps": "under_review_apps DESC, active_permits DESC, area_name ASC",
    "active_permits": "active_permits DESC, est_const_cost_total DESC, area_name ASC",
    "est_const_cost_m": "est_const_cost_total DESC, active_permits DESC, area_name ASC",
    "dwelling_units_created": "dwelling_units_created DESC, active_permits DESC, area_name ASC",
    "high_impact_roads_count": "high_impact_roads_count DESC, active_permits DESC, area_name ASC",
    "area_name": "area_name ASC",
}


def list_toronto_neighbourhoods(
    *,
    q: str | None = None,
    sort_by: str = "under_review_apps",
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return all 158 City of Toronto Neighbourhoods with pre-aggregated civic intelligence."""
    clauses = ["TRUE"]
    params: list[Any] = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(area_name ILIKE %s OR area_code ILIKE %s OR COALESCE(classification, '') ILIKE %s)")
        params.extend([like, like, like])
    where_sql = " AND ".join(clauses)
    order_sql = ALLOWED_NBHD_SORTS.get(sort_by, ALLOWED_NBHD_SORTS["under_review_apps"])

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    area_code, area_name, classification, area_km2,
                    centroid_lon::float AS centroid_lon, centroid_lat::float AS centroid_lat,
                    total_apps, under_review_apps, active_permits,
                    ROUND((est_const_cost_total / 1000000.0)::numeric, 1)::float AS est_const_cost_m,
                    dwelling_units_created, civic_facilities_count, high_impact_roads_count
                FROM toronto_neighbourhoods
                WHERE {where_sql}
                ORDER BY {order_sql}
                """,
                params,
            )
            rows = cur.fetchall()

    items = [
        {
            "area_code": str(r["area_code"]),
            "area_name": str(r["area_name"]),
            "classification": r["classification"],
            "area_km2": float(r["area_km2"]),
            "centroid_lon": round(float(r["centroid_lon"]), 6),
            "centroid_lat": round(float(r["centroid_lat"]), 6),
            "total_apps": int(r["total_apps"]),
            "under_review_apps": int(r["under_review_apps"]),
            "active_permits": int(r["active_permits"]),
            "est_const_cost_m": float(r["est_const_cost_m"] or 0.0),
            "dwelling_units_created": int(r["dwelling_units_created"]),
            "civic_facilities_count": int(r["civic_facilities_count"]),
            "high_impact_roads_count": int(r["high_impact_roads_count"]),
        }
        for r in rows
    ]
    return {
        "total": len(items),
        "rows": items,
    }


def get_neighbourhood_brief(area_code: str, dsn: str | None = None) -> dict[str, Any]:
    """Return an executive civic brief for one City of Toronto Neighbourhood."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    area_code, area_name, classification, area_km2,
                    centroid_lon::float AS centroid_lon, centroid_lat::float AS centroid_lat,
                    total_apps, under_review_apps, active_permits,
                    ROUND((est_const_cost_total / 1000000.0)::numeric, 1)::float AS est_const_cost_m,
                    dwelling_units_created, civic_facilities_count, high_impact_roads_count
                FROM toronto_neighbourhoods
                WHERE area_code = %s
                """,
                (area_code,),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Neighbourhood '{area_code}' not found.")

            cur.execute(
                """
                SELECT p.application_id, p.application_num, p.application_type, p.status,
                       p.address, p.date_submitted, p.description, p.lon::float AS lon, p.lat::float AS lat
                FROM planning_applications p
                JOIN toronto_neighbourhoods n ON n.area_code = %s
                WHERE ST_Intersects(n.geom_2952, p.geom_2952)
                ORDER BY (p.status = 'Under Review') DESC, p.date_submitted DESC NULLS LAST
                LIMIT 8
                """,
                (area_code,),
            )
            top_apps = [
                {
                    "application_id": str(r["application_id"]),
                    "application_num": str(r["application_num"]),
                    "application_type": r["application_type"],
                    "status": r["status"],
                    "address": r["address"],
                    "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
                    "description": r["description"],
                    "lon": round(float(r["lon"]), 6),
                    "lat": round(float(r["lat"]), 6),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT p.permit_id, p.permit_num, p.permit_type, p.status, p.address,
                       p.est_const_cost, p.dwelling_units_created, p.builder_name,
                       p.lon::float AS lon, p.lat::float AS lat
                FROM citywide_building_permits p
                JOIN toronto_neighbourhoods n ON n.area_code = %s
                WHERE ST_Intersects(n.geom_2952, p.geom_2952)
                ORDER BY COALESCE(p.est_const_cost, 0) DESC, p.issued_date DESC NULLS LAST
                LIMIT 8
                """,
                (area_code,),
            )
            top_permits = [
                {
                    "permit_id": str(r["permit_id"]),
                    "permit_num": str(r["permit_num"]),
                    "permit_type": str(r["permit_type"]),
                    "status": str(r["status"]),
                    "address": r["address"],
                    "est_const_cost": float(r["est_const_cost"]) if r["est_const_cost"] is not None else None,
                    "dwelling_units_created": int(r["dwelling_units_created"] or 0),
                    "builder_name": r["builder_name"],
                    "lon": round(float(r["lon"]), 6),
                    "lat": round(float(r["lat"]), 6),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT f.facility_id, f.name, f.property_type, f.address,
                       f.lon::float AS lon, f.lat::float AS lat
                FROM energy_facilities f
                JOIN toronto_neighbourhoods n ON n.area_code = %s
                WHERE ST_Intersects(n.geom_2952, f.geom_2952)
                ORDER BY f.name ASC
                LIMIT 6
                """,
                (area_code,),
            )
            facilities = [
                {
                    "facility_id": str(r["facility_id"]),
                    "name": str(r["name"]),
                    "property_type": r["property_type"],
                    "address": r["address"],
                    "lon": round(float(r["lon"]), 6),
                    "lat": round(float(r["lat"]), 6),
                }
                for r in cur.fetchall()
            ]

    brief_sha = hashlib.sha256(
        json.dumps(
            {
                "area_code": str(row["area_code"]),
                "under_review_apps": int(row["under_review_apps"]),
                "active_permits": int(row["active_permits"]),
                "est_const_cost_m": float(row["est_const_cost_m"] or 0.0),
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    md_lines = [
        f"# City of Toronto Neighbourhood Brief — {row['area_name']} (#{row['area_code']})",
        "",
        f"- **Area:** `{row['area_km2']} km²` · Designation: `{row['classification'] or 'City of Toronto Neighbourhood'}`",
        f"- **Development Pipeline:** `{row['total_apps']}` AIC records (`{row['under_review_apps']}` Under Review)",
        f"- **Active Construction:** `{row['active_permits']:,}` active permits · Est. Construction Value `${float(row['est_const_cost_m'] or 0.0):,.1f}M` · `+{int(row['dwelling_units_created']):,}` dwelling units proposed/created",
        f"- **Civic Operations:** `{row['civic_facilities_count']}` municipal facilities · `{row['high_impact_roads_count']}` High-Impact road restrictions",
    ]
    if top_apps:
        md_lines.extend(["", "## Key AIC Development Applications"])
        for a in top_apps:
            md_lines.append(f"- **{a['application_num']}** ({a['application_type']} · {a['status']}): {a['address'] or ''}")
    if top_permits:
        md_lines.extend(["", "## Largest Active Building Permits"])
        for p in top_permits:
            c = f"${p['est_const_cost']:,.0f}" if p["est_const_cost"] is not None else "Cost unrecorded"
            md_lines.append(f"- **{p['permit_num']}** ({p['permit_type']} · {c}): {p['address'] or ''}")
    md_lines.extend(["", f"Brief SHA-256: `{brief_sha}`"])

    return {
        "area_code": str(row["area_code"]),
        "area_name": str(row["area_name"]),
        "classification": row["classification"],
        "area_km2": float(row["area_km2"]),
        "centroid_lon": round(float(row["centroid_lon"]), 6),
        "centroid_lat": round(float(row["centroid_lat"]), 6),
        "total_apps": int(row["total_apps"]),
        "under_review_apps": int(row["under_review_apps"]),
        "active_permits": int(row["active_permits"]),
        "est_const_cost_m": float(row["est_const_cost_m"] or 0.0),
        "dwelling_units_created": int(row["dwelling_units_created"]),
        "civic_facilities_count": int(row["civic_facilities_count"]),
        "high_impact_roads_count": int(row["high_impact_roads_count"]),
        "top_applications": top_apps,
        "top_permits": top_permits,
        "facilities": facilities,
        "brief_sha256": brief_sha,
        "tool_version": TOOL_VERSION,
        "markdown": "\n".join(md_lines),
    }


def get_gta_summary(dsn: str | None = None) -> dict[str, Any]:
    """Return all 25 Greater Toronto Area municipalities with verified coverage tiers & counts."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    municipality_id, name, region, area_km2, lon::float AS lon, lat::float AS lat,
                    app_count, address_count, coverage_tier, licence
                FROM gta_municipalities
                ORDER BY (name = 'Toronto') DESC, app_count DESC, address_count DESC, name ASC
                """
            )
            rows = [dict(r) for r in cur.fetchall()]
    return {
        "total_municipalities": len(rows),
        "total_gta_apps": sum(int(r.get("app_count") or 0) for r in rows if r["name"] != "Toronto"),
        "total_gta_addresses": sum(int(r.get("address_count") or 0) for r in rows if r["name"] != "Toronto"),
        "municipalities": rows,
    }


def query_gta_applications(
    *,
    municipality: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 120,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Filter official GTA planning applications (Brampton & Milton)."""
    clauses = ["TRUE"]
    params: list[Any] = []
    if municipality and municipality.strip():
        clauses.append("municipality_name ILIKE %s")
        params.append(municipality.strip())
    if status and status.strip():
        clauses.append("status ILIKE %s")
        params.append(f"%{status.strip()}%")
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(address ILIKE %s OR file_num ILIKE %s OR COALESCE(description, '') ILIKE %s)")
        params.extend([like, like, like])
    safe_limit = max(1, min(500, int(limit)))
    where_sql = " AND ".join(clauses)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*)::int AS total FROM gta_planning_applications WHERE {where_sql}", params)
            total = int(cur.fetchone()["total"])
            cur.execute(
                f"""
                SELECT
                    gta_app_id, municipality_id, municipality_name, file_num, app_type,
                    status, address, description, date_received, lon::float AS lon, lat::float AS lat, licence
                FROM gta_planning_applications
                WHERE {where_sql}
                ORDER BY date_received DESC NULLS LAST, file_num ASC
                LIMIT %s
                """,
                [*params, safe_limit],
            )
            rows = [dict(r) for r in cur.fetchall()]
    return {"total_matching": total, "returned": len(rows), "rows": rows}


def compute_parcel_assembly(
    *,
    points: list[tuple[float, float]] | None = None,
    parcel_ids: list[str] | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Assemble 1-8 cadastral parcels in PostGIS (EPSG:2952 union, combined envelope & overlays)."""
    resolved_ids: list[str] = []
    parcel_rows: list[dict[str, Any]] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if parcel_ids:
                for pid in parcel_ids[:8]:
                    cur.execute(
                        """
                        SELECT
                            parcel_id, feature_type, area_m2::float AS area_m2,
                            est_frontage_m::float AS est_frontage_m, est_depth_m::float AS est_depth_m,
                            ST_X(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lon,
                            ST_Y(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lat
                        FROM property_parcels
                        WHERE parcel_id = %s
                        """,
                        (str(pid).strip(),),
                    )
                    r = cur.fetchone()
                    if r and r["parcel_id"] not in resolved_ids:
                        resolved_ids.append(str(r["parcel_id"]))
                        parcel_rows.append(dict(r))

            if points:
                for lon, lat in points[:8]:
                    x_m, y_m = TO_METRIC(float(lon), float(lat))
                    cur.execute(
                        """
                        SELECT
                            parcel_id, feature_type, area_m2::float AS area_m2,
                            est_frontage_m::float AS est_frontage_m, est_depth_m::float AS est_depth_m,
                            ST_X(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lon,
                            ST_Y(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lat
                        FROM property_parcels
                        WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 18.0)
                        ORDER BY ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952)) ASC,
                                 area_m2 ASC NULLS LAST
                        LIMIT 1
                        """,
                        (x_m, y_m, x_m, y_m),
                    )
                    r = cur.fetchone()
                    if r and str(r["parcel_id"]) not in resolved_ids:
                        resolved_ids.append(str(r["parcel_id"]))
                        parcel_rows.append(dict(r))

            if not resolved_ids:
                raise ValueError("No cadastral property parcels matched the selected coordinates.")

            # Attach nearest address per parcel
            for item in parcel_rows:
                px_m, py_m = TO_METRIC(float(item["lon"]), float(item["lat"]))
                cur.execute(
                    """
                    SELECT full_address
                    FROM address_points
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 45.0)
                    ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                    LIMIT 1
                    """,
                    (px_m, py_m, px_m, py_m),
                )
                ar = cur.fetchone()
                item["address"] = str(ar["full_address"]) if ar else None

            # Compute exact PostGIS metric union + oriented envelope dimensions + merged GeoJSON
            cur.execute(
                """
                WITH unioned AS (
                    SELECT ST_UnaryUnion(ST_Collect(geom_2952)) AS geom
                    FROM property_parcels
                    WHERE parcel_id = ANY(%s)
                ),
                env AS (
                    SELECT
                        geom,
                        ST_OrientedEnvelope(geom) AS obb,
                        ST_NumGeometries(ST_Multi(geom)) AS num_parts
                    FROM unioned
                ),
                edges AS (
                    SELECT
                        geom,
                        num_parts,
                        ST_Distance(ST_PointN(ST_ExteriorRing(obb), 1), ST_PointN(ST_ExteriorRing(obb), 2)) AS s1,
                        ST_Distance(ST_PointN(ST_ExteriorRing(obb), 2), ST_PointN(ST_ExteriorRing(obb), 3)) AS s2
                    FROM env
                )
                SELECT
                    ROUND(ST_Area(geom)::numeric, 2)::float AS combined_area_m2,
                    ROUND(ST_Perimeter(geom)::numeric, 2)::float AS combined_perimeter_m,
                    ROUND(LEAST(s1, s2)::numeric, 2)::float AS est_frontage_m,
                    ROUND(GREATEST(s1, s2)::numeric, 2)::float AS est_depth_m,
                    (num_parts = 1) AS is_contiguous,
                    ST_X(ST_Transform(ST_Centroid(geom), 4326))::float AS centroid_lon,
                    ST_Y(ST_Transform(ST_Centroid(geom), 4326))::float AS centroid_lat,
                    ST_AsGeoJSON(ST_Transform(geom, 4326)) AS geom_geojson
                FROM edges
                """,
                (resolved_ids,),
            )
            agg = cur.fetchone()

            # Intersect union geometry with zoning_areas, height overlays & planning_overlays
            cur.execute(
                """
                WITH unioned AS (
                    SELECT ST_UnaryUnion(ST_Collect(geom_2952)) AS geom
                    FROM property_parcels
                    WHERE parcel_id = ANY(%s)
                )
                SELECT DISTINCT zn_zone, zn_holding, fsi_total
                FROM zoning_areas, unioned
                WHERE ST_Intersects(zoning_areas.geom_2952, unioned.geom)
                  AND ST_Area(ST_Intersection(zoning_areas.geom_2952, unioned.geom)) > 5.0
                """,
                (resolved_ids,),
            )
            z_rows = cur.fetchall()

            cur.execute(
                """
                WITH unioned AS (
                    SELECT ST_UnaryUnion(ST_Collect(geom_2952)) AS geom
                    FROM property_parcels
                    WHERE parcel_id = ANY(%s)
                )
                SELECT
                    MAX(ht_label_m)::float AS max_height_cap_m,
                    MIN(ht_label_m)::float AS min_height_cap_m
                FROM zoning_height_overlays, unioned
                WHERE ST_Intersects(zoning_height_overlays.geom_2952, unioned.geom)
                """,
                (resolved_ids,),
            )
            h_row = cur.fetchone() or {}

            cur.execute(
                """
                WITH unioned AS (
                    SELECT ST_UnaryUnion(ST_Collect(geom_2952)) AS geom
                    FROM property_parcels
                    WHERE parcel_id = ANY(%s)
                )
                SELECT overlay_type, name, reference_code
                FROM planning_overlays, unioned
                WHERE ST_DWithin(planning_overlays.geom_2952, unioned.geom, 1.0)
                """,
                (resolved_ids,),
            )
            ov_rows = cur.fetchall()

    ov_types = {str(r["overlay_type"]) for r in ov_rows}
    fsi_vals = [float(z["fsi_total"]) for z in z_rows if z.get("fsi_total") is not None]
    zoning_codes = sorted({str(z["zn_zone"]) for z in z_rows if z.get("zn_zone")})

    sorted_ids = sorted(resolved_ids)
    assembly_sha = hashlib.sha256(
        json.dumps(
            {
                "parcel_ids": sorted_ids,
                "combined_area_m2": float(agg["combined_area_m2"]),
                "is_contiguous": bool(agg["is_contiguous"]),
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "parcel_count": len(parcel_rows),
        "parcels": parcel_rows,
        "combined_area_m2": float(agg["combined_area_m2"]),
        "combined_area_sqft": round(float(agg["combined_area_m2"]) * 10.76391, 1),
        "combined_perimeter_m": float(agg["combined_perimeter_m"]),
        "est_frontage_m": float(agg["est_frontage_m"]),
        "est_depth_m": float(agg["est_depth_m"]),
        "is_contiguous": bool(agg["is_contiguous"]),
        "centroid_lon": round(float(agg["centroid_lon"]), 6),
        "centroid_lat": round(float(agg["centroid_lat"]), 6),
        "zoning_codes": zoning_codes,
        "min_fsi_cap": min(fsi_vals) if fsi_vals else None,
        "max_fsi_cap": max(fsi_vals) if fsi_vals else None,
        "min_height_cap_m": float(h_row["min_height_cap_m"]) if h_row.get("min_height_cap_m") is not None else None,
        "max_height_cap_m": float(h_row["max_height_cap_m"]) if h_row.get("max_height_cap_m") is not None else None,
        "overlay_flags": {
            "is_heritage": "heritage" in ov_types,
            "in_hcd": "hcd" in ov_types,
            "in_mtsa": "mtsa" in ov_types,
            "in_secondary_plan": "secondary_plan" in ov_types,
            "in_sasp": "sasp" in ov_types,
            "in_ravine": "ravine" in ov_types,
            "in_esa": "esa" in ov_types,
        },
        "merged_geometry_4326": json.loads(agg["geom_geojson"]) if agg.get("geom_geojson") else None,
        "assembly_sha256": assembly_sha,
    }


def ensure_shared_dossier_table(conn: Any) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS shared_dossier_snapshots (
                share_id TEXT PRIMARY KEY,
                created_by_user_id TEXT,
                org_id TEXT,
                title TEXT NOT NULL,
                lon DOUBLE PRECISION NOT NULL,
                lat DOUBLE PRECISION NOT NULL,
                payload_json JSONB NOT NULL,
                brand_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                payload_sha256 TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS idx_shared_dossiers_created ON shared_dossier_snapshots (created_at DESC);
            """
        )
    conn.commit()


def create_shared_dossier_snapshot(
    *,
    title: str,
    lon: float,
    lat: float,
    payload: dict[str, Any],
    brand: dict[str, Any] | None = None,
    created_by_user_id: str | None = None,
    org_id: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Persist an immutable SHA-256-verified shareable client dossier snapshot."""
    clean_title = (title or "").strip() or f"Toronto Site ({lat:.4f}, {lon:.4f})"
    clean_brand = brand or {}
    canonical = json.dumps(
        {"title": clean_title, "lon": round(float(lon), 6), "lat": round(float(lat), 6), "payload": payload, "brand": clean_brand},
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    share_id = f"sh-{secrets.token_urlsafe(7).replace('_', '').replace('-', '')[:10]}"

    with get_connection(dsn) as conn:
        ensure_shared_dossier_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO shared_dossier_snapshots (
                    share_id, created_by_user_id, org_id, title, lon, lat,
                    payload_json, brand_json, payload_sha256
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                RETURNING created_at
                """,
                (
                    share_id,
                    created_by_user_id,
                    org_id,
                    clean_title,
                    round(float(lon), 6),
                    round(float(lat), 6),
                    json.dumps(payload),
                    json.dumps(clean_brand),
                    digest,
                ),
            )
            created_row = cur.fetchone()
        conn.commit()

    return {
        "share_id": share_id,
        "title": clean_title,
        "lon": round(float(lon), 6),
        "lat": round(float(lat), 6),
        "payload_sha256": digest,
        "created_at": created_row["created_at"].isoformat() if created_row else datetime.now(timezone.utc).isoformat(),
    }


def get_shared_dossier_snapshot(share_id: str, dsn: str | None = None) -> dict[str, Any]:
    """Fetch a frozen shared client dossier snapshot and verify its SHA-256 digest."""
    with get_connection(dsn) as conn:
        ensure_shared_dossier_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT share_id, title, lon, lat, payload_json, brand_json, payload_sha256, created_at
                FROM shared_dossier_snapshots
                WHERE share_id = %s
                """,
                (share_id.strip(),),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Shared dossier '{share_id}' not found.")

    canonical = json.dumps(
        {
            "title": str(row["title"]),
            "lon": round(float(row["lon"]), 6),
            "lat": round(float(row["lat"]), 6),
            "payload": dict(row["payload_json"]),
            "brand": dict(row["brand_json"] or {}),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    recomputed = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "share_id": str(row["share_id"]),
        "title": str(row["title"]),
        "lon": float(row["lon"]),
        "lat": float(row["lat"]),
        "payload": dict(row["payload_json"]),
        "brand": dict(row["brand_json"] or {}),
        "payload_sha256": str(row["payload_sha256"]),
        "verified": recomputed == str(row["payload_sha256"]),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }
