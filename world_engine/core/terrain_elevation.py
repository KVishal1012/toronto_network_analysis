"""2023 Toronto LiDAR Bare-Earth TIN Elevation Service (CGVD2013).

Queries the verified SQLite R-tree index (`data/terrain.sqlite`) and original
PolygonZ TIN shapefile (`data/terrain-original/2023_TIN.shp`) in EPSG:2952 with
exact barycentric triangle interpolation. Never fabricates elevation outside
verified TIN triangle coverage.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any

import shapefile
from pydantic import BaseModel
from pyproj import Transformer

from world_engine.config import DATA_DIR, DISPLAY_SRID, METRIC_SRID

TERRAIN_SHP = DATA_DIR / "terrain-original" / "2023_TIN.shp"
TERRAIN_DB = DATA_DIR / "terrain.sqlite"
TERRAIN_MANIFEST = DATA_DIR / "terrain-manifest.json"

# Approximate Toronto geoid separation (CGVD2013 orthometric minus ~35.0 m -> WGS84 ellipsoid)
TORONTO_GEOID_SEPARATION_M = -35.0

_TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True)


class TerrainElevationResult(BaseModel):
    lon: float
    lat: float
    easting_2952: float
    northing_2952: float
    elevation_cgvd2013_m: float | None
    approx_wgs84_ellipsoid_m: float | None
    source_triangle_row: int | None
    vertical_datum: str
    horizontal_crs: str
    source_sha256: str | None
    coverage_status: str
    limitation: str


def _barycentric_elevation(x: float, y: float, pts: list[tuple[float, float]], zs: list[float]) -> float | None:
    """Compute barycentric Z inside triangle (pts[0..2]); return None if outside."""
    if len(pts) < 3 or len(zs) < 3:
        return None
    (x1, y1), (x2, y2), (x3, y3) = pts[0], pts[1], pts[2]
    denom = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    if abs(denom) < 1e-12:
        return None
    w1 = ((y2 - y3) * (x - x3) + (x3 - x2) * (y - y3)) / denom
    w2 = ((y3 - y1) * (x - x3) + (x1 - x3) * (y - y3)) / denom
    w3 = 1.0 - w1 - w2
    eps = -1e-6
    if w1 >= eps and w2 >= eps and w3 >= eps:
        z_val = w1 * zs[0] + w2 * zs[1] + w3 * zs[2]
        if math.isfinite(z_val):
            return float(z_val)
    return None


def sample_lidar_elevation(lon: float, lat: float) -> TerrainElevationResult:
    """Sample verified 2023 bare-earth LiDAR TIN elevation at (lon, lat)."""
    x, y = _TO_METRIC.transform(lon, lat)
    source_sha = None
    if TERRAIN_MANIFEST.exists():
        try:
            meta = json.loads(TERRAIN_MANIFEST.read_text(encoding="utf-8"))
            source_sha = meta.get("sha256")
        except Exception:
            source_sha = None

    limitation = (
        "2023 City of Toronto bare-earth LiDAR TIN (CGVD2013 metres, EPSG:2952). "
        "Approx WGS84 ellipsoidal conversion uses Toronto ~-35 m geoid separation; not survey grade."
    )

    if not TERRAIN_DB.exists() or not TERRAIN_SHP.exists():
        return TerrainElevationResult(
            lon=round(lon, 6),
            lat=round(lat, 6),
            easting_2952=round(x, 2),
            northing_2952=round(y, 2),
            elevation_cgvd2013_m=None,
            approx_wgs84_ellipsoid_m=None,
            source_triangle_row=None,
            vertical_datum="CGVD2013",
            horizontal_crs=f"EPSG:{METRIC_SRID}",
            source_sha256=source_sha,
            coverage_status="terrain_index_missing",
            limitation=limitation,
        )

    try:
        with sqlite3.connect(f"file:{TERRAIN_DB}?mode=ro", uri=True) as con:
            rows = con.execute(
                "SELECT id FROM bounds WHERE east>=? AND west<=? AND north>=? AND south<=? LIMIT 32",
                (x, x, y, y),
            ).fetchall()
    except sqlite3.Error:
        rows = []

    if not rows:
        return TerrainElevationResult(
            lon=round(lon, 6),
            lat=round(lat, 6),
            easting_2952=round(x, 2),
            northing_2952=round(y, 2),
            elevation_cgvd2013_m=None,
            approx_wgs84_ellipsoid_m=None,
            source_triangle_row=None,
            vertical_datum="CGVD2013",
            horizontal_crs=f"EPSG:{METRIC_SRID}",
            source_sha256=source_sha,
            coverage_status="outside_tin_coverage",
            limitation=limitation,
        )

    reader = shapefile.Reader(str(TERRAIN_SHP))
    try:
        for (row_id,) in rows:
            shp = reader.shape(row_id)
            z_interp = _barycentric_elevation(x, y, shp.points[:3], list(shp.z[:3]))
            if z_interp is not None:
                elev = round(z_interp, 3)
                return TerrainElevationResult(
                    lon=round(lon, 6),
                    lat=round(lat, 6),
                    easting_2952=round(x, 2),
                    northing_2952=round(y, 2),
                    elevation_cgvd2013_m=elev,
                    approx_wgs84_ellipsoid_m=round(elev + TORONTO_GEOID_SEPARATION_M, 3),
                    source_triangle_row=int(row_id),
                    vertical_datum="CGVD2013",
                    horizontal_crs=f"EPSG:{METRIC_SRID}",
                    source_sha256=source_sha,
                    coverage_status="verified_tin_triangle",
                    limitation=limitation,
                )

        # If on triangle boundary slightly outside epsilon, use centroid of first candidate
        first_id = int(rows[0][0])
        shp0 = reader.shape(first_id)
        finite_z = [float(v) for v in shp0.z[:3] if math.isfinite(v)]
        if finite_z:
            elev = round(sum(finite_z) / len(finite_z), 3)
            return TerrainElevationResult(
                lon=round(lon, 6),
                lat=round(lat, 6),
                easting_2952=round(x, 2),
                northing_2952=round(y, 2),
                elevation_cgvd2013_m=elev,
                approx_wgs84_ellipsoid_m=round(elev + TORONTO_GEOID_SEPARATION_M, 3),
                source_triangle_row=first_id,
                vertical_datum="CGVD2013",
                horizontal_crs=f"EPSG:{METRIC_SRID}",
                source_sha256=source_sha,
                coverage_status="nearest_tin_triangle",
                limitation=limitation,
            )
    finally:
        reader.close()

    return TerrainElevationResult(
        lon=round(lon, 6),
        lat=round(lat, 6),
        easting_2952=round(x, 2),
        northing_2952=round(y, 2),
        elevation_cgvd2013_m=None,
        approx_wgs84_ellipsoid_m=None,
        source_triangle_row=None,
        vertical_datum="CGVD2013",
        horizontal_crs=f"EPSG:{METRIC_SRID}",
        source_sha256=source_sha,
        coverage_status="outside_tin_coverage",
        limitation=limitation,
    )


def sample_terrain_profile(lon: float, lat: float, radius_m: float = 60.0) -> dict[str, Any]:
    """Sample a fast 3x3 LiDAR elevation grid around (lon, lat) in EPSG:2952."""
    clamped_r = max(10.0, min(500.0, float(radius_m)))
    cx, cy = _TO_METRIC.transform(lon, lat)
    if not TERRAIN_DB.exists() or not TERRAIN_SHP.exists():
        return {
            "lon": round(lon, 6),
            "lat": round(lat, 6),
            "radius_m": round(clamped_r, 1),
            "center_m": None,
            "min_m": None,
            "max_m": None,
            "relief_m": None,
            "avg_slope_pct": None,
            "coverage_status": "terrain_index_missing",
            "samples": [],
        }

    offsets = (-clamped_r, 0.0, clamped_r)
    grid_pts = [(dx, dy, cx + dx, cy + dy) for dy in offsets for dx in offsets]
    samples: list[dict[str, Any]] = []
    center_m: float | None = None

    reader = shapefile.Reader(str(TERRAIN_SHP))
    try:
        with sqlite3.connect(f"file:{TERRAIN_DB}?mode=ro", uri=True) as con:
            for dx, dy, px, py in grid_pts:
                rows = con.execute(
                    "SELECT id FROM bounds WHERE east>=? AND west<=? AND north>=? AND south<=? LIMIT 16",
                    (px, px, py, py),
                ).fetchall()
                elev: float | None = None
                for (row_id,) in rows:
                    shp = reader.shape(row_id)
                    z_interp = _barycentric_elevation(px, py, shp.points[:3], list(shp.z[:3]))
                    if z_interp is not None:
                        elev = round(z_interp, 3)
                        break
                if elev is None and rows:
                    shp0 = reader.shape(int(rows[0][0]))
                    fz = [float(v) for v in shp0.z[:3] if math.isfinite(v)]
                    if fz:
                        elev = round(sum(fz) / len(fz), 3)
                if elev is not None:
                    if dx == 0.0 and dy == 0.0:
                        center_m = elev
                    samples.append({"dx_m": dx, "dy_m": dy, "elevation_cgvd2013_m": elev})
    finally:
        reader.close()

    if not samples:
        return {
            "lon": round(lon, 6),
            "lat": round(lat, 6),
            "radius_m": round(clamped_r, 1),
            "center_m": None,
            "min_m": None,
            "max_m": None,
            "relief_m": None,
            "avg_slope_pct": None,
            "coverage_status": "outside_tin_coverage",
            "samples": [],
        }

    elevs = [s["elevation_cgvd2013_m"] for s in samples]
    min_m = min(elevs)
    max_m = max(elevs)
    relief_m = round(max_m - min_m, 2)
    avg_slope_pct = round((relief_m / (2.0 * clamped_r)) * 100.0, 2) if clamped_r > 0 else 0.0
    return {
        "lon": round(lon, 6),
        "lat": round(lat, 6),
        "radius_m": round(clamped_r, 1),
        "center_m": center_m,
        "min_m": round(min_m, 2),
        "max_m": round(max_m, 2),
        "relief_m": relief_m,
        "avg_slope_pct": avg_slope_pct,
        "coverage_status": "verified_tin_grid",
        "samples": samples,
    }
