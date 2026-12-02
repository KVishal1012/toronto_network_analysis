"""3D Shadow, Sun-Access & Housing Yield Simulator (Signature Urban Planning Engine).

Evaluates hypothetical tower massings against City of Toronto benchmark solar dates
(Spring/Autumn Equinox, Summer/Winter Solstice) in metric EPSG:2952 coordinates:
  - NOAA solar position -> cast shadow polygons for 09:00..18:00 + cumulative sweep
  - PostGIS intersections with existing buildings, Open Space ('^O') zoning, & civic facilities
  - Zoning By-law 569-2013 height cap & FSI checks + 2023 LiDAR ground elevation
  - Pro-forma housing unit yield (1BR/2BR/3BR mix), resident estimate, & Ontario EWRB GHG proxy

Always badged 'HYPOTHETICAL' with SHA-256 evidence hashing.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel
from pyproj import Transformer
from shapely.affinity import rotate, translate
from shapely.geometry import MultiPolygon, Polygon, box, mapping, shape
from shapely.ops import transform, unary_union

import duckdb

from world_engine.config import (
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    DISPLAY_SRID,
    METRIC_SRID,
    TOOL_VERSION,
)
from world_engine.core.civic_workbench import BUILDINGS_DUCKDB_PATH, in_toronto_bounds
from world_engine.core.terrain_elevation import sample_lidar_elevation
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
TO_DISPLAY = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True).transform

BENCHMARK_DATES: dict[str, tuple[str, int, str]] = {
    "spring_equinox": ("2026-03-21", -4, "Spring Equinox (Mar 21 — Toronto Official Benchmark)"),
    "summer_solstice": ("2026-06-21", -4, "Summer Solstice (Jun 21)"),
    "autumn_equinox": ("2026-09-21", -4, "Autumn Equinox (Sep 21 — Toronto Official Benchmark)"),
    "winter_solstice": ("2026-12-21", -5, "Winter Solstice (Dec 21)"),
}


class HourlyShadowFrame(BaseModel):
    hour_local: float
    clock_label: str
    solar_elevation_deg: float
    solar_azimuth_deg: float
    shadow_length_m: float
    shadow_area_m2: float
    shadow_feature_4326: dict[str, Any] | None


class HousingYieldEstimate(BaseModel):
    estimated_storeys: int
    floor_to_floor_m: float
    footprint_area_m2: float
    gross_floor_area_m2: float
    net_residential_area_m2: float
    efficiency_ratio: float
    avg_unit_area_m2: float
    estimated_total_units: int
    unit_mix: dict[str, int]
    estimated_residents: int
    effective_lot_area_m2: float
    lot_area_source: str
    implied_fsi: float
    zoning_fsi_cap: float | None
    exceeds_zoning_fsi: bool | None
    estimated_annual_ghg_tonnes: float | None
    ewrb_ghg_intensity_used: float | None


class ShadowHousingResult(BaseModel):
    scenario_id: str
    badge: str
    label: str
    snapshot_id: str
    tenant_id: str
    lon: float
    lat: float
    width_m: float
    depth_m: float
    height_m: float
    rotation_deg: float
    date_preset: str
    date_iso: str
    date_label: str
    utc_offset_hours: int
    selected_hour: float
    zoning_code: str | None
    zoning_height_cap_m: float | None
    exceeds_zoning_height_cap: bool | None
    height_over_cap_m: float | None
    ground_elevation_cgvd2013_m: float | None
    replaced_existing_buildings: int
    housing_yield: HousingYieldEstimate
    hourly_frames: list[HourlyShadowFrame]
    selected_frame: HourlyShadowFrame
    cumulative_sweep_area_m2: float
    shaded_buildings_at_selected_hour: int
    shaded_buildings_in_sweep: int
    shaded_building_ids_at_hour: list[str]
    shaded_open_space_m2_at_hour: float
    shaded_open_space_m2_sweep: float
    shaded_civic_facilities: list[str]
    proposed_feature_4326: dict[str, Any]
    cumulative_sweep_feature_4326: dict[str, Any] | None
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def _format_hour_clock(hour_local: float) -> str:
    total_min = int(round(hour_local * 60.0)) % 1440
    return f"{total_min // 60:02d}:{total_min % 60:02d}"


def compute_solar_position(
    lat_deg: float,
    lon_deg: float,
    date_iso: str,
    local_hour: float,
    utc_offset_hours: int,
) -> tuple[float, float]:
    """Deterministic NOAA solar elevation and azimuth (degrees clockwise from true North)."""
    base_dt = datetime.fromisoformat(date_iso)
    utc_dt = base_dt + timedelta(hours=float(local_hour) - float(utc_offset_hours))

    # Julian Day from Unix epoch (1970-01-01T00:00:00Z = JD 2440587.5)
    epoch = datetime(1970, 1, 1, 0, 0, 0)
    days_since_epoch = (utc_dt - epoch).total_seconds() / 86400.0
    jd = 2440587.5 + days_since_epoch
    t = (jd - 2451545.0) / 36525.0

    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)

    m_rad = math.radians(m)
    l0_rad = math.radians(l0)
    center = (
        math.sin(m_rad) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2.0 * m_rad) * (0.019993 - 0.000101 * t)
        + math.sin(3.0 * m_rad) * 0.000289
    )
    true_long = l0 + center
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))

    obliq0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    obliq = obliq0 + 0.00256 * math.cos(math.radians(omega))

    obliq_rad = math.radians(obliq)
    app_rad = math.radians(app_long)
    decl_rad = math.asin(max(-1.0, min(1.0, math.sin(obliq_rad) * math.sin(app_rad))))

    y = math.tan(obliq_rad / 2.0) ** 2
    eq_time_min = 4.0 * math.degrees(
        y * math.sin(2.0 * l0_rad)
        - 2.0 * e * math.sin(m_rad)
        + 4.0 * e * y * math.sin(m_rad) * math.cos(2.0 * l0_rad)
        - 0.5 * y * y * math.sin(4.0 * l0_rad)
        - 1.25 * e * e * math.sin(2.0 * m_rad)
    )

    utc_minutes = (utc_dt.hour * 60.0) + utc_dt.minute + (utc_dt.second / 60.0)
    true_solar_min = (utc_minutes + eq_time_min + 4.0 * lon_deg) % 1440.0
    ha_deg = true_solar_min / 4.0 - 180.0
    if ha_deg < -180.0:
        ha_deg += 360.0

    lat_rad = math.radians(lat_deg)
    ha_rad = math.radians(ha_deg)

    cos_z = (
        math.sin(lat_rad) * math.sin(decl_rad)
        + math.cos(lat_rad) * math.cos(decl_rad) * math.cos(ha_rad)
    )
    cos_z = max(-1.0, min(1.0, cos_z))
    zenith_rad = math.acos(cos_z)
    elevation_deg = 90.0 - math.degrees(zenith_rad)

    denom = math.cos(lat_rad) * math.sin(zenith_rad)
    if abs(denom) < 1e-9:
        azimuth_deg = 180.0
    else:
        cos_az = max(-1.0, min(1.0, (math.sin(lat_rad) * cos_z - math.sin(decl_rad)) / denom))
        az_offset = math.degrees(math.acos(cos_az))
        if ha_deg > 0.0:
            azimuth_deg = (az_offset + 180.0) % 360.0
        else:
            azimuth_deg = (540.0 - az_offset) % 360.0

    return round(elevation_deg, 2), round(azimuth_deg, 2)


def project_shadow_polygon_2952(
    footprint_2952: Polygon,
    height_m: float,
    elevation_deg: float,
    azimuth_deg: float,
) -> tuple[Polygon | MultiPolygon | None, float]:
    """Project directional cast shadow polygon in EPSG:2952 metres (excluding tower footprint)."""
    if elevation_deg <= 1.0 or height_m <= 0.0:
        return None, 0.0

    shadow_len = min(height_m / math.tan(math.radians(elevation_deg)), 1200.0)
    shadow_az_rad = math.radians((azimuth_deg + 180.0) % 360.0)
    dx = shadow_len * math.sin(shadow_az_rad)
    dy = shadow_len * math.cos(shadow_az_rad)

    shifted = translate(footprint_2952, xoff=dx, yoff=dy)
    cast_shadow = footprint_2952.union(shifted).convex_hull.difference(footprint_2952)
    if cast_shadow.is_empty:
        return None, 0.0
    return cast_shadow, round(shadow_len, 2)


def _to_geojson_feature(
    geom_2952: Polygon | MultiPolygon | None,
    properties: dict[str, Any],
) -> dict[str, Any] | None:
    if geom_2952 is None or geom_2952.is_empty:
        return None
    geom_4326 = transform(TO_DISPLAY, geom_2952)
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": mapping(geom_4326),
    }


def _build_shadow_frame(
    footprint_2952: Polygon,
    lon: float,
    lat: float,
    height_m: float,
    date_iso: str,
    local_hour: float,
    utc_offset_hours: int,
) -> tuple[HourlyShadowFrame, Polygon | MultiPolygon | None]:
    elev_deg, az_deg = compute_solar_position(lat, lon, date_iso, local_hour, utc_offset_hours)
    shadow_2952, shadow_len = project_shadow_polygon_2952(footprint_2952, height_m, elev_deg, az_deg)
    clock = _format_hour_clock(local_hour)
    area_m2 = round(float(shadow_2952.area), 1) if shadow_2952 is not None else 0.0
    feat = _to_geojson_feature(
        shadow_2952,
        {
            "hour_local": local_hour,
            "clock_label": clock,
            "solar_elevation_deg": elev_deg,
            "solar_azimuth_deg": az_deg,
            "shadow_length_m": shadow_len,
            "shadow_area_m2": area_m2,
        },
    )
    frame = HourlyShadowFrame(
        hour_local=round(local_hour, 2),
        clock_label=clock,
        solar_elevation_deg=elev_deg,
        solar_azimuth_deg=az_deg,
        shadow_length_m=shadow_len,
        shadow_area_m2=area_m2,
        shadow_feature_4326=feat,
    )
    return frame, shadow_2952


def simulate_shadow_and_housing(
    *,
    lon: float,
    lat: float,
    width_m: float = 38.0,
    depth_m: float = 28.0,
    height_m: float = 120.0,
    rotation_deg: float = 16.0,
    label: str = "Hypothetical 38-Storey Transit Tower",
    date_preset: str = "spring_equinox",
    selected_hour: float = 12.0,
    floor_to_floor_m: float = 3.1,
    efficiency_ratio: float = 0.82,
    avg_unit_area_m2: float = 65.0,
    lot_area_m2: float | None = None,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    persist: bool = True,
    dsn: str | None = None,
) -> ShadowHousingResult:
    """Compute hourly 3D cast shadows, sun-access impacts, and pro-forma housing yield."""
    if not in_toronto_bounds(lon, lat):
        raise ValueError("Shadow & housing anchor must lie within City of Toronto bounds.")
    if not (5.0 <= width_m <= 250.0 and 5.0 <= depth_m <= 250.0 and 3.0 <= height_m <= 400.0):
        raise ValueError("Dimensions out of bounds (width/depth: 5–250 m, height: 3–400 m).")
    if not (6.0 <= selected_hour <= 20.0):
        raise ValueError("Selected hour must be between 6.0 and 20.0.")
    if date_preset not in BENCHMARK_DATES:
        raise ValueError(f"Unsupported date_preset '{date_preset}'. Choose from {sorted(BENCHMARK_DATES)}.")
    if not (2.4 <= floor_to_floor_m <= 6.0 and 0.50 <= efficiency_ratio <= 0.95 and 25.0 <= avg_unit_area_m2 <= 250.0):
        raise ValueError("Invalid pro-forma floorplate parameters.")

    date_iso, utc_offset_hours, date_label = BENCHMARK_DATES[date_preset]
    cx, cy = TO_METRIC(lon, lat)
    rect_2952 = box(cx - width_m / 2.0, cy - depth_m / 2.0, cx + width_m / 2.0, cy + depth_m / 2.0)
    if abs(rotation_deg) > 0.01:
        rect_2952 = rotate(rect_2952, rotation_deg, origin="centroid")
    prop_wkt = rect_2952.wkt

    hourly_frames: list[HourlyShadowFrame] = []
    hourly_geoms: list[Polygon | MultiPolygon] = []
    for hr in range(9, 19):
        frame, sgeom = _build_shadow_frame(
            rect_2952, lon, lat, height_m, date_iso, float(hr), utc_offset_hours
        )
        hourly_frames.append(frame)
        if sgeom is not None:
            hourly_geoms.append(sgeom)

    # Reuse matching hourly frame if selected_hour lands on an integer in [9, 18]
    matched_idx = next((i for i, f in enumerate(hourly_frames) if abs(f.hour_local - selected_hour) < 1e-6), None)
    if matched_idx is not None:
        selected_frame = hourly_frames[matched_idx]
        _, sel_shadow_2952 = _build_shadow_frame(
            rect_2952, lon, lat, height_m, date_iso, float(selected_hour), utc_offset_hours
        )
    else:
        selected_frame, sel_shadow_2952 = _build_shadow_frame(
            rect_2952, lon, lat, height_m, date_iso, float(selected_hour), utc_offset_hours
        )

    sweep_2952 = unary_union(hourly_geoms) if hourly_geoms else None
    sweep_area_m2 = round(float(sweep_2952.area), 1) if sweep_2952 is not None else 0.0
    sweep_feature_4326 = _to_geojson_feature(
        sweep_2952,
        {"kind": "cumulative_shadow_sweep", "window": "09:00-18:00", "area_m2": sweep_area_m2},
    )

    zoning_code: str | None = None
    zoning_cap_m: float | None = None
    zoning_fsi_cap: float | None = None
    replaced_cnt = 0
    shaded_hour_ids: list[str] = []
    shaded_sweep_cnt = 0
    shaded_open_hour_m2 = 0.0
    shaded_open_sweep_m2 = 0.0
    shaded_facilities: list[str] = []
    ewrb_ghg_intensity: float | None = None

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # Replaced footprints
            cur.execute(
                """
                SELECT COUNT(*)::int AS replaced_all
                FROM buildings_3d
                WHERE snapshot_id = %s
                  AND ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))
                """,
                (snapshot_id, prop_wkt),
            )
            replaced_cnt = int(cur.fetchone()["replaced_all"])

            # Shaded buildings at selected_hour (net out replaced existing structures)
            if sel_shadow_2952 is not None and not sel_shadow_2952.is_empty:
                sel_wkt = sel_shadow_2952.wkt
                cur.execute(
                    """
                    SELECT feature_id
                    FROM buildings_3d
                    WHERE snapshot_id = %s
                      AND ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))
                      AND NOT ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))
                    ORDER BY feature_id
                    LIMIT 400
                    """,
                    (snapshot_id, sel_wkt, prop_wkt),
                )
                shaded_hour_ids = [str(r["feature_id"]) for r in cur.fetchall()]

                cur.execute(
                    """
                    SELECT COALESCE(SUM(ST_Area(ST_Intersection(geom_2952, ST_GeomFromText(%s, 2952)))), 0)::float AS open_m2
                    FROM zoning_areas
                    WHERE zn_zone ~ '^O'
                      AND ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                    """,
                    (sel_wkt, sel_wkt),
                )
                shaded_open_hour_m2 = round(float(cur.fetchone()["open_m2"]), 1)

            # Cumulative sweep impacts
            if sweep_2952 is not None and not sweep_2952.is_empty:
                sweep_wkt = sweep_2952.wkt
                cur.execute(
                    """
                    SELECT COUNT(*)::int AS cnt
                    FROM buildings_3d
                    WHERE snapshot_id = %s
                      AND ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))
                      AND NOT ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))
                    """,
                    (snapshot_id, sweep_wkt, prop_wkt),
                )
                shaded_sweep_cnt = int(cur.fetchone()["cnt"])

                cur.execute(
                    """
                    SELECT COALESCE(SUM(ST_Area(ST_Intersection(geom_2952, ST_GeomFromText(%s, 2952)))), 0)::float AS open_m2
                    FROM zoning_areas
                    WHERE zn_zone ~ '^O'
                      AND ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                    """,
                    (sweep_wkt, sweep_wkt),
                )
                shaded_open_sweep_m2 = round(float(cur.fetchone()["open_m2"]), 1)

                cur.execute(
                    """
                    SELECT DISTINCT name
                    FROM energy_facilities
                    WHERE ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                    ORDER BY name ASC
                    LIMIT 20
                    """,
                    (sweep_wkt,),
                )
                shaded_facilities = [str(r["name"]) for r in cur.fetchall()]

            # Zoning & height overlay under proposed tower footprint
            cur.execute(
                """
                SELECT zn_zone, fsi_total
                FROM zoning_areas
                WHERE ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                ORDER BY ST_Area(ST_Intersection(geom_2952, ST_GeomFromText(%s, 2952))) DESC
                LIMIT 1
                """,
                (prop_wkt, prop_wkt),
            )
            zr = cur.fetchone()
            if zr:
                zoning_code = str(zr["zn_zone"])
                if zr["fsi_total"] is not None:
                    zoning_fsi_cap = float(zr["fsi_total"])

            cur.execute(
                """
                SELECT ht_label_m
                FROM zoning_height_overlays
                WHERE ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                ORDER BY ht_label_m DESC NULLS LAST
                LIMIT 1
                """,
                (prop_wkt,),
            )
            hr = cur.fetchone()
            if hr and hr["ht_label_m"] is not None:
                zoning_cap_m = float(hr["ht_label_m"])

            # EWRB GHG benchmark for Multifamily Housing
            cur.execute(
                """
                SELECT median_ghg_intensity
                FROM energy_cohorts
                WHERE property_type = 'Multifamily Housing'
                  AND median_ghg_intensity IS NOT NULL
                ORDER BY reporting_records DESC
                LIMIT 1
                """
            )
            ec = cur.fetchone()
            if not ec:
                cur.execute(
                    """
                    SELECT median_ghg_intensity
                    FROM energy_cohorts
                    WHERE median_ghg_intensity IS NOT NULL
                    ORDER BY reporting_records DESC
                    LIMIT 1
                    """
                )
                ec = cur.fetchone()
            if ec and ec["median_ghg_intensity"] is not None:
                ewrb_ghg_intensity = round(float(ec["median_ghg_intensity"]), 2)

    # Citywide fallback via 428k DuckDB buildings for sites outside the Yonge-Eglinton PostGIS subset
    if replaced_cnt == 0 and not shaded_hour_ids and shaded_sweep_cnt == 0 and BUILDINGS_DUCKDB_PATH.exists():
        prop_4326 = transform(TO_DISPLAY, rect_2952)
        sel_4326 = transform(TO_DISPLAY, sel_shadow_2952) if sel_shadow_2952 is not None and not sel_shadow_2952.is_empty else None
        sweep_4326 = transform(TO_DISPLAY, sweep_2952) if sweep_2952 is not None and not sweep_2952.is_empty else None
        q_poly = sweep_4326 if sweep_4326 is not None else prop_4326
        minx, miny, maxx, maxy = q_poly.bounds
        with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as dcon:
            drows = dcon.execute(
                """
                SELECT id, geometry_json
                FROM buildings
                WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
                LIMIT 3000
                """,
                [minx, maxx, miny, maxy],
            ).fetchall()
        for bid, gj in drows:
            try:
                bg = shape(json.loads(gj))
            except Exception:
                continue
            if bg.intersects(prop_4326):
                replaced_cnt += 1
                continue
            if sel_4326 is not None and bg.intersects(sel_4326) and len(shaded_hour_ids) < 400:
                shaded_hour_ids.append(f"citywide:{bid}")
            if sweep_4326 is not None and bg.intersects(sweep_4326):
                shaded_sweep_cnt += 1

    exceeds_cap: bool | None = None
    over_cap_m: float | None = None
    if zoning_cap_m is not None:
        exceeds_cap = height_m > zoning_cap_m
        over_cap_m = round(height_m - zoning_cap_m, 2)

    lidar = sample_lidar_elevation(lon, lat)

    footprint_area_m2 = round(float(rect_2952.area), 1)
    estimated_storeys = max(1, int(round(height_m / floor_to_floor_m)))
    gfa_m2 = round(footprint_area_m2 * estimated_storeys, 1)
    net_res_m2 = round(gfa_m2 * efficiency_ratio, 1)
    total_units = max(1, int(round(net_res_m2 / avg_unit_area_m2)))
    three_br = int(round(total_units * 0.10))
    two_br = int(round(total_units * 0.35))
    studio_1br = max(0, total_units - two_br - three_br)
    estimated_residents = max(1, int(round(total_units * 1.75)))

    if lot_area_m2 is not None and lot_area_m2 > 0:
        eff_lot_area = round(float(lot_area_m2), 1)
        lot_src = "User-specified lot area"
    else:
        eff_lot_area = round(footprint_area_m2 / 0.60, 1)
        lot_src = "Assumed podium lot (60% tower coverage)"

    implied_fsi = round(gfa_m2 / eff_lot_area, 2) if eff_lot_area > 0 else 0.0
    exceeds_fsi = (implied_fsi > zoning_fsi_cap) if zoning_fsi_cap is not None and zoning_fsi_cap > 0 else None
    est_annual_ghg_tonnes = (
        round((gfa_m2 * ewrb_ghg_intensity) / 1000.0, 1) if ewrb_ghg_intensity is not None else None
    )

    housing_yield = HousingYieldEstimate(
        estimated_storeys=estimated_storeys,
        floor_to_floor_m=floor_to_floor_m,
        footprint_area_m2=footprint_area_m2,
        gross_floor_area_m2=gfa_m2,
        net_residential_area_m2=net_res_m2,
        efficiency_ratio=efficiency_ratio,
        avg_unit_area_m2=avg_unit_area_m2,
        estimated_total_units=total_units,
        unit_mix={
            "studio_1br": studio_1br,
            "two_br": two_br,
            "three_br_family": three_br,
        },
        estimated_residents=estimated_residents,
        effective_lot_area_m2=eff_lot_area,
        lot_area_source=lot_src,
        implied_fsi=implied_fsi,
        zoning_fsi_cap=zoning_fsi_cap,
        exceeds_zoning_fsi=exceeds_fsi,
        estimated_annual_ghg_tonnes=est_annual_ghg_tonnes,
        ewrb_ghg_intensity_used=ewrb_ghg_intensity,
    )

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "width_m": round(width_m, 2),
                "depth_m": round(depth_m, 2),
                "height_m": round(height_m, 2),
                "rotation_deg": round(rotation_deg, 2),
                "date_preset": date_preset,
                "selected_hour": round(selected_hour, 2),
                "floor_to_floor_m": floor_to_floor_m,
                "efficiency_ratio": efficiency_ratio,
                "avg_unit_area_m2": avg_unit_area_m2,
                "lot_area_m2": lot_area_m2,
                "snapshot_id": snapshot_id,
                "tenant_id": tenant_id,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    scenario_id = f"shadow-{uuid.uuid4().hex[:10]}"
    rect_4326 = transform(TO_DISPLAY, rect_2952)
    proposed_feature_4326 = {
        "type": "Feature",
        "id": f"hypothetical:{scenario_id}",
        "properties": {
            "scenario_id": scenario_id,
            "badge": "HYPOTHETICAL",
            "label": label,
            "height_m": height_m,
            "width_m": width_m,
            "depth_m": depth_m,
            "estimated_total_units": total_units,
            "gross_floor_area_m2": gfa_m2,
        },
        "geometry": mapping(rect_4326),
    }

    if persist:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO scenarios (scenario_id, baseline_snapshot_id, tenant_id, scenario_type, title, assumptions)
                    VALUES (%s, %s, %s, 'shadow_housing', %s, %s::jsonb)
                    ON CONFLICT (scenario_id) DO NOTHING
                    """,
                    (
                        scenario_id,
                        snapshot_id,
                        tenant_id,
                        f"HYPOTHETICAL Shadow & Yield: {label} ({height_m}m · {date_preset})",
                        json.dumps(
                            {
                                "lon": lon,
                                "lat": lat,
                                "width_m": width_m,
                                "depth_m": depth_m,
                                "height_m": height_m,
                                "date_preset": date_preset,
                                "selected_hour": selected_hour,
                            }
                        ),
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_changes (scenario_id, target_table, target_id, action, change_payload)
                    VALUES (%s, 'buildings_3d', %s, 'evaluate_shadow_housing', %s::jsonb)
                    """,
                    (scenario_id, f"hypothetical:{scenario_id}", json.dumps(proposed_feature_4326)),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_results (
                        scenario_id, metric_name, metric_value, metric_unit,
                        baseline_value, delta_value, affected_feature_ids,
                        tool_version, input_hash_sha256, confidence_flag, limitations_note
                    )
                    VALUES (%s, 'cumulative_shadow_sweep_m2', %s, 'm2', NULL, NULL, %s::jsonb, %s, %s, 'deterministic_solar_geometry', %s)
                    """,
                    (
                        scenario_id,
                        sweep_area_m2,
                        json.dumps(shaded_hour_ids[:50]),
                        TOOL_VERSION,
                        input_hash,
                        "HYPOTHETICAL massing shadow sweep computed on flat datum in EPSG:2952 using NOAA solar angles and pro-forma yield assumptions.",
                    ),
                )
            conn.commit()

    return ShadowHousingResult(
        scenario_id=scenario_id,
        badge="HYPOTHETICAL",
        label=label,
        snapshot_id=snapshot_id,
        tenant_id=tenant_id,
        lon=round(lon, 6),
        lat=round(lat, 6),
        width_m=width_m,
        depth_m=depth_m,
        height_m=height_m,
        rotation_deg=rotation_deg,
        date_preset=date_preset,
        date_iso=date_iso,
        date_label=date_label,
        utc_offset_hours=utc_offset_hours,
        selected_hour=round(selected_hour, 2),
        zoning_code=zoning_code,
        zoning_height_cap_m=zoning_cap_m,
        exceeds_zoning_height_cap=exceeds_cap,
        height_over_cap_m=over_cap_m,
        ground_elevation_cgvd2013_m=lidar.elevation_cgvd2013_m,
        replaced_existing_buildings=replaced_cnt,
        housing_yield=housing_yield,
        hourly_frames=hourly_frames,
        selected_frame=selected_frame,
        cumulative_sweep_area_m2=sweep_area_m2,
        shaded_buildings_at_selected_hour=len(shaded_hour_ids),
        shaded_buildings_in_sweep=shaded_sweep_cnt,
        shaded_building_ids_at_hour=shaded_hour_ids,
        shaded_open_space_m2_at_hour=shaded_open_hour_m2,
        shaded_open_space_m2_sweep=shaded_open_sweep_m2,
        shaded_civic_facilities=shaded_facilities,
        proposed_feature_4326=proposed_feature_4326,
        cumulative_sweep_feature_4326=sweep_feature_4326,
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=[
            "HYPOTHETICAL STUDY ONLY — does not modify official PostGIS baseline records.",
            "Shadows computed via NOAA solar azimuth/elevation projected onto flat EPSG:2952 terrain datum; does not model surrounding building roof occlusion.",
            "Housing yield is a pro-forma massing estimate (floor-to-floor height, net efficiency, and avg unit area); annual GHG uses 2024 Ontario EWRB citywide Multifamily median.",
        ],
    )
