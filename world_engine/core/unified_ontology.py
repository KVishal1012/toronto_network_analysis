"""Unified Spatial Ontology Queries — Addresses, Zoning, Planning, EWRB Energy & 360° Objects.

Connects ASTER's verified City of Toronto datasets inside PostGIS (`EPSG:2952`)
with the Digital Twin's 3D massing, LiDAR elevation, and pipeline safety layers.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from world_engine.config import (
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    YONGE_EGLINTON_PILOT,
)
from world_engine.core.rewind_replay import HISTORICAL_2018_SNAPSHOT_ID
from world_engine.core.terrain_elevation import TerrainElevationResult, sample_lidar_elevation
from world_engine.db import get_connection


class UnifiedSearchItem(BaseModel):
    kind: str  # 'address' | 'pipeline' | 'planning' | 'energy'
    id: str
    label: str
    subtitle: str
    lon: float
    lat: float
    in_pilot_bounds: bool


class NearbyPlanningApp(BaseModel):
    application_id: str
    application_num: str
    application_type: str | None
    status: str | None
    address: str | None
    date_submitted: str | None
    description: str | None
    application_url: str | None
    distance_m: float


class EnergyBenchmarkSummary(BaseModel):
    matched_facility_name: str | None
    matched_facility_distance_m: float | None
    property_type: str
    reporting_year: int
    reporting_records: int
    median_site_eui_gj_m2: float | None
    median_gas_gj_m2: float | None
    median_electricity_gj_m2: float | None
    median_ghg_kgco2e_m2: float | None
    limitation: str


class BuildingProfile360(BaseModel):
    feature_id: str
    snapshot_id: str
    lon: float
    lat: float
    max_height_m: float | None
    height_source: str | None
    estimated_four_plus_storeys: bool
    historical_2018_height_m: float | None
    height_delta_since_2018_m: float | None
    matched_address: str | None
    zoning_code: str | None
    zoning_holding: str | None
    zoning_fsi_total: float | None
    zoning_height_cap_m: float | None
    zoning_height_cap_stories: int | None
    lidar_elevation: TerrainElevationResult
    nearest_pipeline_id: str | None
    distance_to_pipeline_m: float | None
    in_pir: bool
    in_200m_corridor: bool
    active_permits_within_35m: int
    nearby_planning_applications: list[NearbyPlanningApp]
    energy_benchmark: EnergyBenchmarkSummary | None
    disclosures: list[str]


def _in_pilot(lon: float, lat: float) -> bool:
    return (
        YONGE_EGLINTON_PILOT.west <= lon <= YONGE_EGLINTON_PILOT.east
        and YONGE_EGLINTON_PILOT.south <= lat <= YONGE_EGLINTON_PILOT.north
    )


def unified_search(
    q: str,
    *,
    limit: int = 12,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> list[UnifiedSearchItem]:
    """Search across pipelines, energy facilities, planning apps, and Toronto address points."""
    term = " ".join(q.strip().split())
    if len(term) < 2:
        return []

    like_term = f"%{term}%"
    prefix_term = f"{term.lower()}%"
    results: list[UnifiedSearchItem] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1. Pipeline segments
            cur.execute(
                """
                SELECT
                    segment_id,
                    corridor_name,
                    ST_X(ST_Centroid(ST_Transform(ST_Force2D(geom_3d_2952), 4326))) AS lon,
                    ST_Y(ST_Centroid(ST_Transform(ST_Force2D(geom_3d_2952), 4326))) AS lat
                FROM pipeline_segments
                WHERE tenant_id = %s
                  AND (segment_id ILIKE %s OR corridor_name ILIKE %s)
                LIMIT 3
                """,
                (tenant_id, like_term, like_term),
            )
            for r in cur.fetchall():
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="pipeline",
                        id=str(r["segment_id"]),
                        label=str(r["segment_id"]),
                        subtitle=f"Pipeline Corridor · {r['corridor_name']}",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=_in_pilot(lon, lat),
                    )
                )

            # 2. Municipal Energy Facilities
            cur.execute(
                """
                SELECT facility_id, name, address, property_type, lon, lat
                FROM energy_facilities
                WHERE name ILIKE %s OR address ILIKE %s
                LIMIT 3
                """,
                (like_term, like_term),
            )
            for r in cur.fetchall():
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="energy",
                        id=str(r["facility_id"]),
                        label=str(r["name"]),
                        subtitle=f"Energy Facility · {r['address'] or r['property_type'] or 'Toronto'}",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=_in_pilot(lon, lat),
                    )
                )

            # 3. Planning Applications
            cur.execute(
                """
                SELECT application_id, application_num, status, address, lon, lat
                FROM planning_applications
                WHERE address ILIKE %s OR application_num ILIKE %s
                ORDER BY date_submitted DESC NULLS LAST
                LIMIT 3
                """,
                (like_term, like_term),
            )
            for r in cur.fetchall():
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="planning",
                        id=str(r["application_id"]),
                        label=f"{r['address'] or r['application_num']}",
                        subtitle=f"Dev App {r['application_num']} · {r['status'] or 'Status recorded'}",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=_in_pilot(lon, lat),
                    )
                )

            # 4. GTA Municipalities & Planning Filings
            cur.execute(
                """
                SELECT municipality_id, name, region, app_count, address_count, lon, lat
                FROM gta_municipalities
                WHERE name ILIKE %s OR region ILIKE %s
                ORDER BY (name ILIKE %s) DESC, app_count DESC, address_count DESC
                LIMIT 3
                """,
                (like_term, like_term, prefix_term),
            )
            for r in cur.fetchall():
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="gta_municipality",
                        id=str(r["municipality_id"]),
                        label=f"{r['name']} ({r['region']})",
                        subtitle=f"GTA Municipality · {int(r['app_count']):,} apps · {int(r['address_count']):,} addresses",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=False,
                    )
                )

            cur.execute(
                """
                SELECT gta_app_id, municipality_name, file_num, app_type, status, address, lon, lat
                FROM gta_planning_applications
                WHERE address ILIKE %s OR file_num ILIKE %s OR municipality_name ILIKE %s
                ORDER BY file_num ASC
                LIMIT 3
                """,
                (like_term, like_term, prefix_term),
            )
            for r in cur.fetchall():
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="gta_application",
                        id=str(r["gta_app_id"]),
                        label=str(r["address"] or r["file_num"]),
                        subtitle=f"{r['municipality_name']} {r['app_type'] or 'Filing'} · {r['file_num']} ({r['status'] or 'Recorded'})",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=False,
                    )
                )

            # 5. Toronto Address Points (fast prefix index first, then full-text fallback)
            rem = max(2, limit - len(results))
            cur.execute(
                """
                SELECT address_point_id, full_address, municipality, lon, lat
                FROM address_points
                WHERE lower(full_address) LIKE %s
                ORDER BY
                    (lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s) DESC,
                    length(full_address) ASC
                LIMIT %s
                """,
                (
                    prefix_term,
                    YONGE_EGLINTON_PILOT.west,
                    YONGE_EGLINTON_PILOT.east,
                    YONGE_EGLINTON_PILOT.south,
                    YONGE_EGLINTON_PILOT.north,
                    rem,
                ),
            )
            addr_rows = cur.fetchall()
            if len(addr_rows) < rem:
                cur.execute(
                    """
                    SELECT address_point_id, full_address, municipality, lon, lat
                    FROM address_points
                    WHERE to_tsvector('simple', full_address) @@ plainto_tsquery('simple', %s)
                    ORDER BY (lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s) DESC
                    LIMIT %s
                    """,
                    (
                        term,
                        YONGE_EGLINTON_PILOT.west,
                        YONGE_EGLINTON_PILOT.east,
                        YONGE_EGLINTON_PILOT.south,
                        YONGE_EGLINTON_PILOT.north,
                        rem - len(addr_rows),
                    ),
                )
                seen_ids = {r["address_point_id"] for r in addr_rows}
                for r in cur.fetchall():
                    if r["address_point_id"] not in seen_ids:
                        addr_rows.append(r)

            for r in addr_rows:
                lon, lat = float(r["lon"]), float(r["lat"])
                results.append(
                    UnifiedSearchItem(
                        kind="address",
                        id=str(r["address_point_id"]),
                        label=str(r["full_address"]),
                        subtitle=f"{r['municipality']} Address Point · OGL-Toronto",
                        lon=round(lon, 6),
                        lat=round(lat, 6),
                        in_pilot_bounds=_in_pilot(lon, lat),
                    )
                )

            # 6. GTA Address Points fallback if headroom remains
            if len(results) < limit:
                cur.execute(
                    """
                    SELECT gta_addr_id, municipality_name, full_address, lon, lat
                    FROM gta_addresses
                    WHERE full_address ILIKE %s
                    ORDER BY length(full_address) ASC
                    LIMIT %s
                    """,
                    (f"{term}%", max(2, limit - len(results))),
                )
                for r in cur.fetchall():
                    lon, lat = float(r["lon"]), float(r["lat"])
                    results.append(
                        UnifiedSearchItem(
                            kind="gta_address",
                            id=str(r["gta_addr_id"]),
                            label=f"{r['full_address']}, {r['municipality_name']}",
                            subtitle=f"GTA Address Point · {r['municipality_name']}",
                            lon=round(lon, 6),
                            lat=round(lat, 6),
                            in_pilot_bounds=False,
                        )
                    )

    return results[:limit]


def get_building_profile_360(
    feature_id: str,
    *,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    segment_id: str | None = None,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> BuildingProfile360:
    """Resolve the 360-degree linked spatial profile for a 3D building."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    b.feature_id,
                    b.max_height_m,
                    b.height_source,
                    b.estimated_four_plus_storeys,
                    ST_X(ST_Transform(ST_Centroid(b.footprint_2952), 4326)) AS lon,
                    ST_Y(ST_Transform(ST_Centroid(b.footprint_2952), 4326)) AS lat,
                    ST_AsText(b.footprint_2952) AS fp_wkt
                FROM buildings_3d b
                WHERE b.feature_id = %s AND b.snapshot_id = %s
                """,
                (feature_id, snapshot_id),
            )
            bldg = cur.fetchone()
            if not bldg:
                raise KeyError(f"Building {feature_id} not found in snapshot {snapshot_id}")

            lon = float(bldg["lon"])
            lat = float(bldg["lat"])
            fp_wkt = str(bldg["fp_wkt"])

            # Historical 2018 overlap check
            hist_h: float | None = None
            cur.execute(
                """
                SELECT b18.max_height_m
                FROM buildings_3d b18
                WHERE b18.snapshot_id = %s
                  AND ST_Intersects(b18.footprint_2952, ST_GeomFromText(%s, 2952))
                ORDER BY ST_Area(ST_Intersection(b18.footprint_2952, ST_GeomFromText(%s, 2952))) DESC
                LIMIT 1
                """,
                (HISTORICAL_2018_SNAPSHOT_ID, fp_wkt, fp_wkt),
            )
            h18 = cur.fetchone()
            if h18 and h18["max_height_m"] is not None:
                hist_h = float(h18["max_height_m"])

            cur_h = float(bldg["max_height_m"]) if bldg["max_height_m"] is not None else None
            delta_h = round(cur_h - hist_h, 2) if cur_h is not None and hist_h is not None else None

            # Matched nearest address within 35 m
            cur.execute(
                """
                SELECT full_address
                FROM address_points
                WHERE ST_DWithin(geom_2952, ST_Centroid(ST_GeomFromText(%s, 2952)), 35.0)
                ORDER BY ST_Distance(geom_2952, ST_Centroid(ST_GeomFromText(%s, 2952))) ASC
                LIMIT 1
                """,
                (fp_wkt, fp_wkt),
            )
            addr_row = cur.fetchone()

            # Intersecting Zoning + Height Overlay (full footprint overlap ordered by area)
            cur.execute(
                """
                WITH fp AS (SELECT ST_GeomFromText(%s, 2952) AS g)
                SELECT z.zn_zone, z.zn_holding, z.fsi_total
                FROM zoning_areas z, fp
                WHERE ST_Intersects(z.geom_2952, fp.g)
                ORDER BY ST_Area(ST_Intersection(z.geom_2952, fp.g)) DESC
                LIMIT 1
                """,
                (fp_wkt,),
            )
            z_row = cur.fetchone()

            cur.execute(
                """
                WITH fp AS (SELECT ST_GeomFromText(%s, 2952) AS g)
                SELECT h.ht_label_m, h.ht_stories
                FROM zoning_height_overlays h, fp
                WHERE ST_Intersects(h.geom_2952, fp.g)
                ORDER BY h.ht_label_m DESC NULLS LAST
                LIMIT 1
                """,
                (fp_wkt,),
            )
            zh_row = cur.fetchone()

            # Active permits within 35 m
            cur.execute(
                """
                SELECT COUNT(*)::int AS n
                FROM building_permits
                WHERE snapshot_id = %s
                  AND ST_DWithin(geom_2952, ST_GeomFromText(%s, 2952), 35.0)
                """,
                (snapshot_id, fp_wkt),
            )
            perm_cnt = int(cur.fetchone()["n"])

            # Nearby planning applications within 120 m
            cur.execute(
                """
                SELECT
                    application_id,
                    application_num,
                    application_type,
                    status,
                    address,
                    date_submitted,
                    description,
                    application_url,
                    ROUND(ST_Distance(geom_2952, ST_GeomFromText(%s, 2952))::numeric, 1)::float AS distance_m
                FROM planning_applications
                WHERE ST_DWithin(geom_2952, ST_GeomFromText(%s, 2952), 120.0)
                ORDER BY ST_Distance(geom_2952, ST_GeomFromText(%s, 2952)) ASC, date_submitted DESC NULLS LAST
                LIMIT 5
                """,
                (fp_wkt, fp_wkt, fp_wkt),
            )
            apps = [
                NearbyPlanningApp(
                    application_id=str(r["application_id"]),
                    application_num=str(r["application_num"]),
                    application_type=r["application_type"],
                    status=r["status"],
                    address=r["address"],
                    date_submitted=r["date_submitted"].isoformat() if r["date_submitted"] else None,
                    description=r["description"],
                    application_url=r["application_url"],
                    distance_m=float(r["distance_m"]),
                )
                for r in cur.fetchall()
            ]

            # Pipeline exposure
            pipe_filter = "WHERE p.tenant_id = %s AND p.snapshot_id = %s"
            pipe_params: list[Any] = [fp_wkt, CSA_Z662_CORRIDOR_M, tenant_id, snapshot_id]
            if segment_id:
                pipe_filter += " AND p.segment_id = %s"
                pipe_params.append(segment_id)
            cur.execute(
                f"""
                WITH fp AS (SELECT ST_GeomFromText(%s, 2952) AS g)
                SELECT
                    p.segment_id,
                    ROUND(ST_Distance(ST_Force2D(p.geom_3d_2952), fp.g)::numeric, 2)::float AS dist_m,
                    ST_DWithin(ST_Force2D(p.geom_3d_2952), fp.g, p.pir_m) AS in_pir,
                    ST_DWithin(ST_Force2D(p.geom_3d_2952), fp.g, %s) AS in_200m
                FROM pipeline_segments p, fp
                {pipe_filter}
                ORDER BY ST_Distance(ST_Force2D(p.geom_3d_2952), fp.g) ASC
                LIMIT 1
                """,
                pipe_params,
            )
            p_row = cur.fetchone()

            # Matched nearby energy facility OR Toronto EWRB cohort benchmark
            cur.execute(
                """
                SELECT
                    name,
                    property_type,
                    ROUND(ST_Distance(geom_2952, ST_Centroid(ST_GeomFromText(%s, 2952)))::numeric, 1)::float AS dist_m
                FROM energy_facilities
                WHERE ST_DWithin(geom_2952, ST_Centroid(ST_GeomFromText(%s, 2952)), 65.0)
                ORDER BY ST_Distance(geom_2952, ST_Centroid(ST_GeomFromText(%s, 2952))) ASC
                LIMIT 1
                """,
                (fp_wkt, fp_wkt, fp_wkt),
            )
            ef_row = cur.fetchone()
            inferred_type = (
                ef_row["property_type"]
                if ef_row and ef_row["property_type"]
                else ("Multifamily Housing" if bldg["estimated_four_plus_storeys"] else "Office")
            )
            cur.execute(
                """
                SELECT
                    property_type,
                    reporting_year,
                    reporting_records,
                    median_site_eui,
                    median_gas_intensity,
                    median_electricity_intensity,
                    median_ghg_intensity
                FROM energy_cohorts
                WHERE property_type = %s
                ORDER BY reporting_records DESC
                LIMIT 1
                """,
                (inferred_type,),
            )
            ec_row = cur.fetchone()
            if not ec_row:
                cur.execute(
                    """
                    SELECT
                        property_type,
                        reporting_year,
                        reporting_records,
                        median_site_eui,
                        median_gas_intensity,
                        median_electricity_intensity,
                        median_ghg_intensity
                    FROM energy_cohorts
                    ORDER BY reporting_records DESC
                    LIMIT 1
                    """
                )
                ec_row = cur.fetchone()

            energy_bench = (
                EnergyBenchmarkSummary(
                    matched_facility_name=str(ef_row["name"]) if ef_row else None,
                    matched_facility_distance_m=float(ef_row["dist_m"]) if ef_row else None,
                    property_type=str(ec_row["property_type"]),
                    reporting_year=int(ec_row["reporting_year"]),
                    reporting_records=int(ec_row["reporting_records"]),
                    median_site_eui_gj_m2=ec_row["median_site_eui"],
                    median_gas_gj_m2=ec_row["median_gas_intensity"],
                    median_electricity_gj_m2=ec_row["median_electricity_intensity"],
                    median_ghg_kgco2e_m2=ec_row["median_ghg_intensity"],
                    limitation=(
                        "Toronto-wide 2024 EWRB cohort median benchmark for comparable property type; "
                        "not building-level utility billing or forecast."
                    ),
                )
                if ec_row
                else None
            )

    lidar = sample_lidar_elevation(lon, lat)

    return BuildingProfile360(
        feature_id=str(bldg["feature_id"]),
        snapshot_id=snapshot_id,
        lon=round(lon, 6),
        lat=round(lat, 6),
        max_height_m=cur_h,
        height_source=bldg["height_source"],
        estimated_four_plus_storeys=bool(bldg["estimated_four_plus_storeys"]),
        historical_2018_height_m=hist_h,
        height_delta_since_2018_m=delta_h,
        matched_address=str(addr_row["full_address"]) if addr_row else None,
        zoning_code=str(z_row["zn_zone"]) if z_row else None,
        zoning_holding=z_row["zn_holding"] if z_row else None,
        zoning_fsi_total=float(z_row["fsi_total"]) if z_row and z_row["fsi_total"] is not None else None,
        zoning_height_cap_m=float(zh_row["ht_label_m"]) if zh_row and zh_row["ht_label_m"] is not None else None,
        zoning_height_cap_stories=int(zh_row["ht_stories"]) if zh_row and zh_row["ht_stories"] is not None else None,
        lidar_elevation=lidar,
        nearest_pipeline_id=str(p_row["segment_id"]) if p_row else None,
        distance_to_pipeline_m=float(p_row["dist_m"]) if p_row else None,
        in_pir=bool(p_row["in_pir"]) if p_row else False,
        in_200m_corridor=bool(p_row["in_200m"]) if p_row else False,
        active_permits_within_35m=perm_cnt,
        nearby_planning_applications=apps,
        energy_benchmark=energy_bench,
        disclosures=[
            "3D building heights use OGL-Toronto AVG_HEIGHT; >=12m Class 4 status is a geometric proxy.",
            "Zoning & Planning applications retain official publisher labels and require bylaw verification.",
            "2023 LiDAR ground elevation is bare-earth CGVD2013; EWRB values are citywide cohort medians.",
        ],
    )


def get_zoning_geojson(
    *,
    west: float = YONGE_EGLINTON_PILOT.west,
    south: float = YONGE_EGLINTON_PILOT.south,
    east: float = YONGE_EGLINTON_PILOT.east,
    north: float = YONGE_EGLINTON_PILOT.north,
    limit: int = 450,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return Zoning By-law 569-2013 polygons enriched with max height cap inside bbox."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH bbox AS (
                    SELECT ST_Transform(ST_MakeEnvelope(%s, %s, %s, %s, 4326), 2952) AS g
                )
                SELECT
                    z.zone_id,
                    z.zn_zone,
                    z.gen_zone,
                    z.zn_holding,
                    z.fsi_total,
                    (
                        SELECT MAX(h.ht_label_m)
                        FROM zoning_height_overlays h
                        WHERE ST_Intersects(h.geom_2952, z.geom_2952)
                    ) AS ht_label_m,
                    ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(z.geom_2952, 0.8), 4326)) AS geom_json
                FROM zoning_areas z, bbox
                WHERE ST_Intersects(z.geom_2952, bbox.g)
                LIMIT %s
                """,
                (west, south, east, north, limit),
            )
            features = []
            for r in cur.fetchall():
                features.append(
                    {
                        "type": "Feature",
                        "geometry": json.loads(r["geom_json"]),
                        "properties": {
                            "zone_id": r["zone_id"],
                            "zn_zone": r["zn_zone"],
                            "gen_zone": r["gen_zone"],
                            "zn_holding": r["zn_holding"],
                            "fsi_total": r["fsi_total"],
                            "ht_label_m": r["ht_label_m"],
                        },
                    }
                )
    return {"type": "FeatureCollection", "returned": len(features), "features": features}


def get_planning_applications_geojson(
    *,
    west: float = YONGE_EGLINTON_PILOT.west,
    south: float = YONGE_EGLINTON_PILOT.south,
    east: float = YONGE_EGLINTON_PILOT.east,
    north: float = YONGE_EGLINTON_PILOT.north,
    limit: int = 250,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return Development Applications inside bbox as GeoJSON."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH bbox AS (
                    SELECT ST_Transform(ST_MakeEnvelope(%s, %s, %s, %s, 4326), 2952) AS g
                )
                SELECT
                    a.application_id,
                    a.application_num,
                    a.application_type,
                    a.status,
                    a.address,
                    a.ward_name,
                    a.date_submitted,
                    a.description,
                    a.application_url,
                    a.lon,
                    a.lat
                FROM planning_applications a, bbox
                WHERE ST_Intersects(a.geom_2952, bbox.g)
                ORDER BY a.date_submitted DESC NULLS LAST
                LIMIT %s
                """,
                (west, south, east, north, limit),
            )
            features = []
            for r in cur.fetchall():
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                        "properties": {
                            "application_id": r["application_id"],
                            "application_num": r["application_num"],
                            "application_type": r["application_type"],
                            "status": r["status"],
                            "address": r["address"],
                            "ward_name": r["ward_name"],
                            "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
                            "description": r["description"],
                            "application_url": r["application_url"],
                        },
                    }
                )
    return {"type": "FeatureCollection", "returned": len(features), "features": features}


def get_energy_facilities_geojson(
    *,
    west: float = YONGE_EGLINTON_PILOT.west - 0.015,
    south: float = YONGE_EGLINTON_PILOT.south - 0.015,
    east: float = YONGE_EGLINTON_PILOT.east + 0.015,
    north: float = YONGE_EGLINTON_PILOT.north + 0.015,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return municipal energy reporting facilities inside expanded bbox + citywide EWRB cohorts."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH bbox AS (
                    SELECT ST_Transform(ST_MakeEnvelope(%s, %s, %s, %s, 4326), 2952) AS g
                )
                SELECT facility_id, publisher_id, name, address, property_type, region, lon, lat
                FROM energy_facilities, bbox
                WHERE ST_Intersects(geom_2952, bbox.g)
                ORDER BY name ASC
                """,
                (west, south, east, north),
            )
            features = [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                    "properties": {
                        "facility_id": r["facility_id"],
                        "publisher_id": r["publisher_id"],
                        "name": r["name"],
                        "address": r["address"],
                        "property_type": r["property_type"],
                        "region": r["region"],
                    },
                }
                for r in cur.fetchall()
            ]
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
    return {
        "type": "FeatureCollection",
        "returned": len(features),
        "features": features,
        "cohorts": cohorts,
    }
