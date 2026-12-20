"""Mapbox Vector Tile (MVT .pbf) Engine for Citywide Toronto Civic Layers.

Generates crisp, compressed/protobuf vector tiles via PostGIS `ST_AsMVT` and
`ST_TileEnvelope` for:
  - `planning_applications` (25,760 citywide AIC records, filterable by status/ward/type)
  - `zoning_areas` (11,719 Zoning By-law 569-2013 polygons)
  - `energy_facilities` (247 municipal energy & civic facilities)
  - `buildings` (428,167 citywide Toronto 3D building footprints from DuckDB)

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import math
from typing import Any

import duckdb

from world_engine.core.civic_workbench import (
    BUILDINGS_DUCKDB_PATH,
    TORONTO_EAST,
    TORONTO_NORTH,
    TORONTO_SOUTH,
    TORONTO_WEST,
)
from world_engine.db import get_connection

ALLOWED_TILE_LAYERS: dict[str, int] = {
    "gta_municipalities": 7,
    "gta_applications": 9,
    "energy_facilities": 9,
    "neighbourhoods": 9,
    "planning_applications": 10,
    "zoning_areas": 11,
    "planning_overlays": 11,
    "permits": 12,
    "coa_decisions": 12,
    "buildings": 13,
    "property_parcels": 15,
}

GTA_WEST = -80.35
GTA_SOUTH = 43.20
GTA_EAST = -78.30
GTA_NORTH = 44.55


def validate_tile_coords(z: int, x: int, y: int) -> None:
    if z < 0 or z > 22:
        raise ValueError(f"Tile zoom {z} out of range [0, 22].")
    max_idx = 1 << z
    if x < 0 or x >= max_idx or y < 0 or y >= max_idx:
        raise ValueError(f"Tile coordinate ({z}/{x}/{y}) out of range [0, {max_idx - 1}].")


def tile_to_bbox_4326(z: int, x: int, y: int, pad_ratio: float = 0.03) -> tuple[float, float, float, float]:
    """Convert slippy map tile z/x/y into padded (west, south, east, north) EPSG:4326 bounds."""
    validate_tile_coords(z, x, y)
    n = float(1 << z)
    west = (x / n) * 360.0 - 180.0
    east = ((x + 1) / n) * 360.0 - 180.0
    north = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y + 1) / n))))
    if pad_ratio > 0:
        dx = (east - west) * pad_ratio
        dy = (north - south) * pad_ratio
        west -= dx
        east += dx
        south -= dy
        north += dy
    return west, south, east, north


def _tile_intersects_toronto(z: int, x: int, y: int) -> bool:
    west, south, east, north = tile_to_bbox_4326(z, x, y, pad_ratio=0.05)
    return not (east < TORONTO_WEST or west > TORONTO_EAST or north < TORONTO_SOUTH or south > TORONTO_NORTH)


def _tile_intersects_gta(z: int, x: int, y: int) -> bool:
    west, south, east, north = tile_to_bbox_4326(z, x, y, pad_ratio=0.05)
    return not (east < GTA_WEST or west > GTA_EAST or north < GTA_SOUTH or south > GTA_NORTH)


def render_vector_tile(
    layer: str,
    z: int,
    x: int,
    y: int,
    *,
    status: str | None = None,
    ward: str | None = None,
    app_type: str | None = None,
    permit_type: str | None = None,
    ground_disturbance: bool = False,
    dsn: str | None = None,
) -> bytes:
    """Render a Mapbox Vector Tile (.pbf) for the given citywide Toronto layer."""
    if layer not in ALLOWED_TILE_LAYERS:
        raise KeyError(f"Unknown vector tile layer '{layer}'.")
    validate_tile_coords(z, x, y)
    if z < ALLOWED_TILE_LAYERS[layer]:
        return b""
    in_bounds = _tile_intersects_gta(z, x, y) if layer.startswith("gta_") else _tile_intersects_toronto(z, x, y)
    if not in_bounds:
        return b""

    if layer == "buildings":
        return _render_buildings_tile(z, x, y, dsn=dsn)

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if layer == "planning_applications":
                clauses = ["geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)"]
                params: list[Any] = [z, x, y]
                if status and status.strip():
                    clauses.append("status = %s")
                    params.append(status.strip())
                if ward and ward.strip():
                    clauses.append("ward_name = %s")
                    params.append(ward.strip())
                if app_type and app_type.strip():
                    clauses.append("application_type = %s")
                    params.append(app_type.strip())
                where_sql = " AND ".join(clauses)
                sql = f"""
                    SELECT ST_AsMVT(q, 'planning_applications', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            application_id,
                            application_num,
                            application_type,
                            status,
                            address,
                            ward_name,
                            date_submitted::text AS date_submitted,
                            lon::float AS lon,
                            lat::float AS lat,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                256,
                                true
                            ) AS geom
                        FROM planning_applications
                        WHERE {where_sql}
                    ) AS q
                    WHERE q.geom IS NOT NULL
                """
                cur.execute(sql, [z, x, y, *params])
            elif layer == "neighbourhoods":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'neighbourhoods', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            area_code,
                            area_name,
                            classification,
                            area_km2,
                            total_apps,
                            under_review_apps,
                            active_permits,
                            ROUND((est_const_cost_total / 1000000.0)::numeric, 1)::float AS est_const_cost_m,
                            dwelling_units_created,
                            high_impact_roads_count,
                            civic_facilities_count,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                256,
                                true
                            ) AS geom
                        FROM toronto_neighbourhoods
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "permits":
                clauses = ["geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)"]
                params = [z, x, y]
                if permit_type and permit_type.strip():
                    clauses.append("permit_type = %s")
                    params.append(permit_type.strip())
                if ground_disturbance:
                    clauses.append("ground_disturbance_flag = TRUE")
                where_sql = " AND ".join(clauses)
                cur.execute(
                    f"""
                    SELECT ST_AsMVT(q, 'permits', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            permit_id,
                            permit_num,
                            permit_type,
                            status,
                            address,
                            est_const_cost,
                            dwelling_units_created,
                            ground_disturbance_flag,
                            lon::float AS lon,
                            lat::float AS lat,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                256,
                                true
                            ) AS geom
                        FROM citywide_building_permits
                        WHERE {where_sql}
                        ORDER BY COALESCE(est_const_cost, 0) DESC, permit_id ASC
                        LIMIT 2500
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    [z, x, y, *params],
                )
            elif layer == "zoning_areas":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'zoning_areas', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            zone_id,
                            zn_zone,
                            zn_holding,
                            fsi_total::float AS fsi_total,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                256,
                                true
                            ) AS geom
                        FROM zoning_areas
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "property_parcels":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'property_parcels', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            parcel_id,
                            feature_type,
                            area_m2::float AS area_m2,
                            est_frontage_m::float AS est_frontage_m,
                            est_depth_m::float AS est_depth_m,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                128,
                                true
                            ) AS geom
                        FROM property_parcels
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                        LIMIT 3000
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "planning_overlays":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'planning_overlays', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            overlay_id,
                            overlay_type,
                            name,
                            designation,
                            reference_code,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                128,
                                true
                            ) AS geom
                        FROM planning_overlays
                        WHERE overlay_type IN ('mtsa', 'hcd', 'secondary_plan', 'sasp', 'ravine', 'esa')
                          AND geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "coa_decisions":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'coa_decisions', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            coa_id,
                            reference_num,
                            address,
                            decision,
                            application_type,
                            hearing_date::text AS hearing_date,
                            lon::float AS lon,
                            lat::float AS lat,
                            CASE
                                WHEN decision ILIKE '%%approv%%' OR decision ILIKE '%%accept%%' THEN 'approved'
                                WHEN decision ILIKE '%%refus%%' THEN 'refused'
                                ELSE 'other'
                            END AS outcome_bucket,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                128,
                                true
                            ) AS geom
                        FROM coa_decisions
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                        ORDER BY hearing_date DESC NULLS LAST
                        LIMIT 2500
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "gta_municipalities":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'gta_municipalities', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            municipality_id,
                            name,
                            region,
                            area_km2,
                            app_count,
                            address_count,
                            coverage_tier,
                            lon::float AS lon,
                            lat::float AS lat,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                128,
                                true
                            ) AS geom
                        FROM gta_municipalities
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            elif layer == "gta_applications":
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'gta_applications', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            gta_app_id,
                            municipality_name,
                            file_num,
                            app_type,
                            status,
                            address,
                            date_received,
                            lon::float AS lon,
                            lat::float AS lat,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                128,
                                true
                            ) AS geom
                        FROM gta_planning_applications
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                        LIMIT 2000
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )
            else:
                cur.execute(
                    """
                    SELECT ST_AsMVT(q, 'energy_facilities', 4096, 'geom') AS mvt
                    FROM (
                        SELECT
                            facility_id,
                            name,
                            property_type,
                            address,
                            lon::float AS lon,
                            lat::float AS lat,
                            ST_AsMVTGeom(
                                ST_Transform(geom_2952, 3857),
                                ST_TileEnvelope(%s, %s, %s),
                                4096,
                                256,
                                true
                            ) AS geom
                        FROM energy_facilities
                        WHERE geom_2952 && ST_Transform(ST_TileEnvelope(%s, %s, %s), 2952)
                    ) AS q
                    WHERE q.geom IS NOT NULL
                    """,
                    (z, x, y, z, x, y),
                )

            row = cur.fetchone()
            raw = row["mvt"] if row else None
            return bytes(raw) if raw else b""


def _render_buildings_tile(z: int, x: int, y: int, *, dsn: str | None = None) -> bytes:
    if not BUILDINGS_DUCKDB_PATH.exists():
        return b""
    west, south, east, north = tile_to_bbox_4326(z, x, y, pad_ratio=0.04)
    with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as con:
        rows = con.execute(
            """
            SELECT id, height_m, building_source, geometry_json
            FROM buildings
            WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
            ORDER BY COALESCE(height_m, 0) DESC
            LIMIT 3500
            """,
            [west, east, south, north],
        ).fetchall()

    if not rows:
        return b""

    records_json = json.dumps(
        [
            {
                "id": str(bid),
                "height_m": round(float(hm), 2) if hm is not None and float(hm) > 0 else None,
                "building_source": bsrc,
                "geometry_json": gjson,
            }
            for bid, hm, bsrc, gjson in rows
            if gjson
        ]
    )

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH env AS (
                    SELECT ST_TileEnvelope(%s, %s, %s) AS box
                ),
                raw_rows AS (
                    SELECT
                        r.id,
                        r.height_m,
                        r.building_source,
                        ST_SetSRID(ST_GeomFromGeoJSON(r.geometry_json), 4326) AS g4326
                    FROM jsonb_to_recordset(%s::jsonb) AS r(
                        id text,
                        height_m double precision,
                        building_source text,
                        geometry_json text
                    )
                ),
                mvt_rows AS (
                    SELECT
                        'citywide:' || rr.id AS feature_id,
                        rr.height_m,
                        (COALESCE(rr.height_m, 0) >= 12.0) AS four_plus,
                        rr.building_source,
                        ST_AsMVTGeom(
                            ST_Transform(
                                CASE
                                    WHEN ST_IsValid(rr.g4326) THEN rr.g4326
                                    ELSE ST_CollectionExtract(ST_MakeValid(rr.g4326), 3)
                                END,
                                3857
                            ),
                            env.box,
                            4096,
                            128,
                            true
                        ) AS geom
                    FROM raw_rows rr, env
                    WHERE rr.g4326 IS NOT NULL AND NOT ST_IsEmpty(rr.g4326)
                )
                SELECT ST_AsMVT(mvt_rows, 'buildings', 4096, 'geom') AS mvt
                FROM mvt_rows
                WHERE geom IS NOT NULL
                """,
                (z, x, y, records_json),
            )
            row = cur.fetchone()
            raw = row["mvt"] if row else None
            return bytes(raw) if raw else b""
