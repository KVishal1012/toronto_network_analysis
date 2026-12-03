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
)
from world_engine.core.terrain_elevation import sample_lidar_elevation
from world_engine.db import get_connection

TORONTO_WEST = -79.65
TORONTO_SOUTH = 43.57
TORONTO_EAST = -79.115
TORONTO_NORTH = 43.86

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
BUILDINGS_DUCKDB_PATH = DATA_DIR / "buildings.duckdb"


def in_toronto_bounds(lon: float, lat: float) -> bool:
    return TORONTO_WEST <= lon <= TORONTO_EAST and TORONTO_SOUTH <= lat <= TORONTO_NORTH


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
        sources_set.add(clean_source)
        penalty = _capacity_penalty(max_imp_raw)

        row_props = {
            "id": rid,
            "road": str(props.get("Road") or "Unknown road").strip(),
            "name": str(props.get("Name") or rid).strip(),
            "source": clean_source,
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

    return {
        "total": len(cleaned_items),
        "impact_counts": impact_counts,
        "sources": sorted(sources_set),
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
            "road_restrictions_citywide": road_bundle["total"],
            "road_restrictions_high_impact": road_bundle["impact_counts"]["High"],
            "energy_facilities": energy_cnt,
            "energy_cohorts": cohort_cnt,
        },
        "facets": {
            "wards": wards,
            "statuses": statuses,
            "application_types": app_types,
            "road_sources": road_bundle["sources"],
            "energy_property_types": energy_types,
        },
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
        if src_norm and src_norm not in rp["source"].lower():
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
    """Build a complete citywide Zoning, Massing, Development, Road Ops & Energy dossier for any Toronto point."""
    if not in_toronto_bounds(lon, lat):
        raise ValueError("Location lies outside City of Toronto bounds.")

    x_m, y_m = TO_METRIC(lon, lat)
    bldg = _find_citywide_building_at(lon, lat, feature_id=feature_id)
    lidar = sample_lidar_elevation(lon, lat)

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
                SELECT zn_zone, zn_holding, fsi_total, density, units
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

            # 4. Active Building Permits within 50 m (pilot coverage)
            cur.execute(
                """
                SELECT COUNT(*)::int AS cnt
                FROM building_permits
                WHERE snapshot_id = %s
                  AND ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 50.0)
                """,
                (DEFAULT_SNAPSHOT_ID, x_m, y_m),
            )
            permits_50m = int(cur.fetchone()["cnt"])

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

    matched_address = str(addr_row["full_address"]) if addr_row else None
    ward_name = next((a["ward_name"] for a in nearby_apps if a.get("ward_name")), None)

    payload_hash = hashlib.sha256(
        json.dumps(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "address": matched_address,
                "zoning": z_row["zn_zone"] if z_row else None,
                "height_cap": zh_row["ht_label_m"] if zh_row else None,
                "apps": [a["application_num"] for a in nearby_apps],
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
        f"- **Ward (nearest AIC record):** {ward_name or 'Toronto'}",
        f"- **Zoning By-law 569-2013:** `{z_row['zn_zone'] if z_row else 'Outside zone layer'}`"
        + (f" · FSI Cap: `{z_row['fsi_total']}`" if z_row and z_row["fsi_total"] is not None else "")
        + (f" · Max Height Overlay: `{zh_row['ht_label_m']} m`" if zh_row and zh_row["ht_label_m"] is not None else ""),
        f"- **2023 Bare-Earth LiDAR Ground:** `{lidar.elevation_cgvd2013_m} m CGVD2013`"
        if lidar.elevation_cgvd2013_m is not None
        else "- **2023 Bare-Earth LiDAR Ground:** Outside TIN",
    ]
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

    return {
        "lon": round(lon, 6),
        "lat": round(lat, 6),
        "matched_address": matched_address,
        "ward_name": ward_name,
        "zoning": {
            "zn_zone": z_row["zn_zone"] if z_row else None,
            "zn_holding": z_row["zn_holding"] if z_row else None,
            "fsi_total": float(z_row["fsi_total"]) if z_row and z_row["fsi_total"] is not None else None,
            "density": float(z_row["density"]) if z_row and z_row["density"] is not None else None,
            "units": int(z_row["units"]) if z_row and z_row["units"] is not None else None,
            "height_cap_m": float(zh_row["ht_label_m"]) if zh_row and zh_row["ht_label_m"] is not None else None,
            "height_cap_stories": int(zh_row["ht_stories"]) if zh_row and zh_row["ht_stories"] is not None else None,
            "height_label": zh_row["ht_string"] if zh_row else None,
        },
        "building": bldg,
        "lidar_elevation": lidar.model_dump(),
        "building_permits_within_50m": permits_50m,
        "nearby_applications": nearby_apps,
        "nearby_road_restrictions": nearby_roads,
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
