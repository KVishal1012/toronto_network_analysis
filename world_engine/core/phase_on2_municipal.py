"""Phase ON-2 Deep Municipal Adapters for Ottawa, Mississauga & Hamilton.

Ingests and serves verified official municipal open-data layers across:
  - Ottawa (24 Wards): Wards, Parks, Public Libraries, Cycling Network, 311 Current Year CSV
  - Mississauga (11 Wards): Wards, Parks, Civic POIs (schools, fire stations, rec), Cycling Network
  - Hamilton (15 Wards): Wards, Parks (Parks_OD), Libraries, Hospitals, Bikeways

Pure psycopg + httpx + stdlib (zero shapely/geopandas/duckdb) for Vercel serverless parity.
Zero synthetic data. Every ingested dataset records a real SHA-256 receipt in `datasets`.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections import defaultdict
from typing import Any

import httpx

from world_engine.core.jurisdictions import resolve_jurisdiction
from world_engine.db import get_connection

HTTP_HEADERS = {"User-Agent": "ASTER-Civic-ON2/1.0 (+official-municipal-open-data)"}

# Official verified municipal open data endpoints (Phase ON-2)
OTTAWA_WARDS_URL = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/Wards_2022_2026/FeatureServer/0"
OTTAWA_PARKS_URL = "https://maps.ottawa.ca/arcgis/rest/services/Parks_Inventory/MapServer/24"
OTTAWA_LIBRARIES_URL = "https://services.arcgis.com/G6F8XLCl5KtAlZ2G/arcgis/rest/services/Ottawa_Public_Library_Locations_2024/FeatureServer/0"
OTTAWA_CYCLING_URL = "https://maps.ottawa.ca/arcgis/rest/services/CyclingMap/MapServer/3"
OTTAWA_311_CSV_URL = "https://311opendatastorage.blob.core.windows.net/311data/311opendata_currentyear.csv"

MISSISSAUGA_WARDS_URL = "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/Ward_Boundaries/FeatureServer/2"
MISSISSAUGA_PARKS_URL = "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/Park_Boundary/FeatureServer/1"
MISSISSAUGA_POI_URL = "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/CITY_POI/FeatureServer/0"
MISSISSAUGA_CYCLING_URL = "https://services6.arcgis.com/hM5ymMLbxIyWTjn2/arcgis/rest/services/CyclingNetwork/FeatureServer/0"

HAMILTON_WARDS_URL = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Ward_Boundaries/FeatureServer/7"
HAMILTON_PARKS_URL = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Parks_OD/FeatureServer/6"
HAMILTON_LIBRARIES_URL = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Libraries/FeatureServer/1"
HAMILTON_HOSPITALS_URL = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/Hospitals/FeatureServer/14"
HAMILTON_BIKEWAYS_URL = "https://services.arcgis.com/rYz782eMbySr2srL/arcgis/rest/services/RoadSegment_Bikeways/FeatureServer/0"

# Verified GTA municipal endpoints (Step 1: remaining 7 GTA cities)
BRAMPTON_WARDS_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Local_Government/FeatureServer/3"
BRAMPTON_PARKS_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Parks/FeatureServer/1"
BRAMPTON_CYCLING_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Brampton_Plan_Schedule_3A_Active_Transportation_Network/FeatureServer/1"
BRAMPTON_SCHOOLS_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Local_Government/FeatureServer/1"
BRAMPTON_LIBS_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Local_Government/FeatureServer/5"
BRAMPTON_REC_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Local_Government/FeatureServer/6"
BRAMPTON_HOSP_URL = "https://services3.arcgis.com/rl7ACuZkiFsmDA2g/arcgis/rest/services/Planning_Local_Government/FeatureServer/9"

VAUGHAN_WARDS_URL = "https://services2.arcgis.com/9LnN9037wYhPG904/arcgis/rest/services/Ward/FeatureServer/0"
VAUGHAN_PARKS_URL = "https://services2.arcgis.com/9LnN9037wYhPG904/arcgis/rest/services/VAUGHAN_PARKS/FeatureServer/0"
VAUGHAN_LIBS_URL = "https://services2.arcgis.com/9LnN9037wYhPG904/arcgis/rest/services/Library/FeatureServer/0"
VAUGHAN_FIRE_URL = "https://services2.arcgis.com/9LnN9037wYhPG904/arcgis/rest/services/Fire_Stations/FeatureServer/0"
YORK_BIKE_PATH_URL = "https://ww8.yorkmaps.ca/arcgis/rest/services/OpenData/Society/MapServer/0"
YORK_FACILITIES_URL = "https://services1.arcgis.com/GzvOwaQBbX7KLiuG/arcgis/rest/services/CoolFacilities/FeatureServer/0"

MARKHAM_WARDS_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/Wards/FeatureServer/0"
MARKHAM_PARKS_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/Parks/FeatureServer/0"
MARKHAM_BIKES_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/Bicycle%20Routes/FeatureServer/0"
MARKHAM_TRAILS_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/Trails/FeatureServer/0"
MARKHAM_FACS_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/City%20Owned%20Facilities/FeatureServer/0"
MARKHAM_POIS_URL = "https://services3.arcgis.com/OWiFbQmr7Eu5DHn1/arcgis/rest/services/Fire%20Stations/FeatureServer/0"

RICHMOND_HILL_WARDS_URL = "https://services5.arcgis.com/cu2HFDk7AqvG7e31/arcgis/rest/services/Ward_Boundary_read/FeatureServer/0"
RICHMOND_HILL_PARKS_URL = "https://services5.arcgis.com/cu2HFDk7AqvG7e31/arcgis/rest/services/CRH_CommunityResources/FeatureServer/5"
RICHMOND_HILL_TRAILS_URL = "https://services5.arcgis.com/cu2HFDk7AqvG7e31/arcgis/rest/services/CRH_CommunityResources/FeatureServer/4"
RICHMOND_HILL_REC_URL = "https://services5.arcgis.com/cu2HFDk7AqvG7e31/arcgis/rest/services/CRH_CommunityResources/FeatureServer/3"
RICHMOND_HILL_OUTREC_URL = "https://services5.arcgis.com/cu2HFDk7AqvG7e31/arcgis/rest/services/CRH_CommunityResources/FeatureServer/2"

OAKVILLE_WARDS_URL = "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/Wards/FeatureServer/0"
OAKVILLE_PARKS_URL = "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/ParkInventory/FeatureServer/0"
OAKVILLE_CYCLING_URL = "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/TMP_Proposed_and_Existing_Cycleways/FeatureServer/0"
OAKVILLE_FACS_URL = "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/Town_Facility/FeatureServer/0"
OAKVILLE_SCHOOLS_URL = "https://services5.arcgis.com/QJebCdoMf4PF8fJP/arcgis/rest/services/School_Lands/FeatureServer/0"

BURLINGTON_WARDS_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/WardBoundaries/MapServer/0"
BURLINGTON_PARKS_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Parks/MapServer/0"
BURLINGTON_CYCLING_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/CyclingNetwork/MapServer/0"
BURLINGTON_LIBS_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Municipal_Services/MapServer/1"
BURLINGTON_ARENAS_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Municipal_Services/MapServer/6"
BURLINGTON_CC_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Municipal_Services/MapServer/7"
BURLINGTON_PLAY_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Municipal_Services/MapServer/3"
BURLINGTON_FIRE_URL = "https://mapping.burlington.ca/arcgisweb/rest/services/COB/Fire_Stations/MapServer/0"

OSHAWA_WARDS_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/11"
OSHAWA_PARKS_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/9"
OSHAWA_CYCLING_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/19"
OSHAWA_EDU_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/3"
OSHAWA_COMM_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/7"
OSHAWA_FIRE_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/OpenData/MapServer/16"
OSHAWA_POIS_URL = "https://map.oshawa.ca/arcgis/rest/services/Operational/PopularLayers/MapServer/0"

MUNICIPAL_CITIES = (
    "ca-on-ottawa",
    "ca-on-hamilton",
    "ca-on-mississauga",
    "ca-on-brampton",
    "ca-on-vaughan",
    "ca-on-markham",
    "ca-on-richmond-hill",
    "ca-on-oakville",
    "ca-on-burlington",
    "ca-on-oshawa",
)

_ON2_DDL = """
CREATE TABLE IF NOT EXISTS civic_city_wards (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    ward_name TEXT NOT NULL,
    councillor_name TEXT,
    sector_label TEXT,
    area_km2 DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    centroid_lon DOUBLE PRECISION,
    centroid_lat DOUBLE PRECISION,
    geom_4326 geometry(MultiPolygon, 4326) NOT NULL,
    PRIMARY KEY (jurisdiction_id, ward_number)
);
CREATE INDEX IF NOT EXISTS idx_civic_city_wards_geom ON civic_city_wards USING GIST (geom_4326);

CREATE TABLE IF NOT EXISTS civic_city_parks_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    park_count INT NOT NULL DEFAULT 0,
    parkland_ha DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    parkland_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    PRIMARY KEY (jurisdiction_id, ward_number)
);

CREATE TABLE IF NOT EXISTS civic_city_parks_by_class (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    park_class TEXT NOT NULL,
    park_count INT NOT NULL DEFAULT 0,
    hectares DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    PRIMARY KEY (jurisdiction_id, ward_number, park_class)
);

CREATE TABLE IF NOT EXISTS civic_city_civic_points (
    jurisdiction_id TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT,
    address TEXT,
    ward_number INT,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION,
    extra_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (jurisdiction_id, asset_id)
);
CREATE INDEX IF NOT EXISTS idx_civic_city_pts_jur_type ON civic_city_civic_points (jurisdiction_id, asset_type);
CREATE INDEX IF NOT EXISTS idx_civic_city_pts_jur_ward ON civic_city_civic_points (jurisdiction_id, ward_number);

CREATE TABLE IF NOT EXISTS civic_city_cycling_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    segment_count INT NOT NULL DEFAULT 0,
    length_km DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    PRIMARY KEY (jurisdiction_id, ward_number)
);

CREATE TABLE IF NOT EXISTS civic_city_cycling_by_type (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    infra_type TEXT NOT NULL,
    segment_count INT NOT NULL DEFAULT 0,
    length_km DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    PRIMARY KEY (jurisdiction_id, ward_number, infra_type)
);

CREATE TABLE IF NOT EXISTS civic_city_311_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    total_requests INT NOT NULL DEFAULT 0,
    open_requests INT NOT NULL DEFAULT 0,
    closed_requests INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, ward_number)
);

CREATE TABLE IF NOT EXISTS civic_city_311_by_type (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    request_type TEXT NOT NULL,
    request_count INT NOT NULL DEFAULT 0,
    open_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, ward_number, request_type)
);

CREATE TABLE IF NOT EXISTS civic_city_311_monthly (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    ward_number INT NOT NULL,
    total_requests INT NOT NULL DEFAULT 0,
    open_requests INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, year, month, ward_number)
);
"""


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan", "inf", "-inf", "n/a"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _parse_ward_num(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and math.isfinite(val):
        n = int(round(val))
        return n if 1 <= n <= 50 else None
    m = re.search(r"(\d+)", str(val))
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 50 else None


def _haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _polyline_length_km(geom: dict[str, Any] | None) -> float:
    if not geom:
        return 0.0
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    lines: list[list[list[float]]] = []
    if gtype == "LineString":
        lines = [coords]
    elif gtype == "MultiLineString":
        lines = coords
    else:
        return 0.0
    total_m = 0.0
    for line in lines:
        for i in range(1, len(line)):
            p0, p1 = line[i - 1], line[i]
            if len(p0) >= 2 and len(p1) >= 2:
                total_m += _haversine_m(float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]))
    return total_m / 1000.0


def _geom_centroid_wgs84(geom: dict[str, Any] | None) -> tuple[float | None, float | None]:
    if not geom:
        return (None, None)
    gtype = geom.get("type")
    coords = geom.get("coordinates")
    if not coords:
        return (None, None)
    if gtype == "Point" and len(coords) >= 2:
        return (float(coords[0]), float(coords[1]))
    pts: list[tuple[float, float]] = []
    if gtype == "LineString":
        if coords:
            mid = coords[len(coords) // 2]
            if len(mid) >= 2:
                return (float(mid[0]), float(mid[1]))
    elif gtype == "MultiLineString":
        for line in coords:
            if line:
                mid = line[len(line) // 2]
                if len(mid) >= 2:
                    return (float(mid[0]), float(mid[1]))
    elif gtype == "Polygon":
        ring = coords[0] if coords else []
        pts = [(float(p[0]), float(p[1])) for p in ring if len(p) >= 2]
    elif gtype == "MultiPolygon":
        for poly in coords:
            if poly and poly[0]:
                pts.extend((float(p[0]), float(p[1])) for p in poly[0] if len(p) >= 2)
    if not pts:
        return (None, None)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _polygon_area_ha(geom: dict[str, Any] | None) -> float:
    """Approximate planar area in hectares on WGS84 using local equirectangular projection."""
    if not geom:
        return 0.0
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    polys = [coords] if gtype == "Polygon" else (coords if gtype == "MultiPolygon" else [])
    if not polys:
        return 0.0

    def _ring_m2(ring: list[list[float]]) -> float:
        if len(ring) < 4:
            return 0.0
        lat0 = sum(float(p[1]) for p in ring if len(p) >= 2) / len(ring)
        cos_lat = math.cos(math.radians(lat0))
        kx = 111320.0 * cos_lat
        ky = 110540.0
        area = 0.0
        for i in range(len(ring) - 1):
            x1, y1 = float(ring[i][0]) * kx, float(ring[i][1]) * ky
            x2, y2 = float(ring[i + 1][0]) * kx, float(ring[i + 1][1]) * ky
            area += x1 * y2 - x2 * y1
        return abs(area) * 0.5

    total_m2 = 0.0
    for poly in polys:
        if not poly:
            continue
        outer = _ring_m2(poly[0])
        holes = sum(_ring_m2(h) for h in poly[1:])
        total_m2 += max(0.0, outer - holes)
    return total_m2 / 10000.0


def _arcgis_geom_to_geojson(g: dict[str, Any] | None) -> dict[str, Any] | None:
    if not g:
        return None
    if "x" in g and "y" in g and g["x"] is not None and g["y"] is not None:
        return {"type": "Point", "coordinates": [float(g["x"]), float(g["y"])]}
    if "paths" in g and g["paths"]:
        paths = g["paths"]
        if len(paths) == 1:
            return {"type": "LineString", "coordinates": paths[0]}
        return {"type": "MultiLineString", "coordinates": paths}
    if "rings" in g and g["rings"]:
        rings = g["rings"]
        if len(rings) == 1:
            return {"type": "Polygon", "coordinates": [rings[0]]}
        return {"type": "MultiPolygon", "coordinates": [[r] for r in rings]}
    return None


def _fetch_arcgis_geojson(
    service_url: str,
    *,
    out_fields: str = "*",
    page_size: int = 1000,
    max_features: int = 25000,
    timeout: float = 60.0,
) -> tuple[list[dict[str, Any]], str]:
    """Fetch all features from an ArcGIS FeatureServer/MapServer layer as GeoJSON features + SHA-256."""
    query_url = service_url.rstrip("/") + "/query"
    features: list[dict[str, Any]] = []
    hasher = hashlib.sha256()
    offset = 0
    use_geojson = True

    with httpx.Client(timeout=timeout, headers=HTTP_HEADERS, follow_redirects=True) as client:
        while offset < max_features:
            params: dict[str, Any] = {
                "where": "1=1",
                "outFields": out_fields,
                "outSR": "4326",
                "resultOffset": offset,
                "resultRecordCount": page_size,
                "f": "geojson" if use_geojson else "json",
            }
            resp = client.get(query_url, params=params)
            resp.raise_for_status()
            raw = resp.content
            data = json.loads(raw.decode("utf-8"))

            if use_geojson and "error" in data:
                use_geojson = False
                continue
            if "error" in data:
                raise RuntimeError(f"ArcGIS error from {service_url}: {data['error']}")

            hasher.update(raw)
            batch_raw = data.get("features") or []
            if not batch_raw:
                break

            if use_geojson:
                features.extend(batch_raw)
                exceeded = bool(
                    data.get("exceededTransferLimit")
                    or (data.get("properties") or {}).get("exceededTransferLimit")
                )
            else:
                for f in batch_raw:
                    features.append(
                        {
                            "type": "Feature",
                            "properties": f.get("attributes") or {},
                            "geometry": _arcgis_geom_to_geojson(f.get("geometry")),
                        }
                    )
                exceeded = bool(data.get("exceededTransferLimit"))

            offset += len(batch_raw)
            # Some older servers ignore exceededTransferLimit when returning full page_size
            if not exceeded and len(batch_raw) < page_size:
                break

    return features, hasher.hexdigest()


def _upsert_receipt(
    cur: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    content_sha256: str,
    source_crs: str,
    quality_notes: str,
) -> None:
    cur.execute(
        """
        INSERT INTO datasets (
            dataset_id, provider, title, source_url, license, content_sha256,
            source_crs, retrieved_at, quality_notes
        )
        VALUES (%s,%s,%s,%s,%s,%s,%s,NOW(),%s)
        ON CONFLICT (dataset_id) DO UPDATE SET
            provider = EXCLUDED.provider,
            title = EXCLUDED.title,
            source_url = EXCLUDED.source_url,
            license = EXCLUDED.license,
            content_sha256 = EXCLUDED.content_sha256,
            source_crs = EXCLUDED.source_crs,
            retrieved_at = NOW(),
            quality_notes = EXCLUDED.quality_notes
        """,
        (dataset_id, provider, title, source_url, license_name, content_sha256, source_crs, quality_notes),
    )


def _lookup_wards_for_points(cur: Any, jurisdiction_id: str, pts: list[tuple[float, float]]) -> list[int | None]:
    """Batch point-in-polygon ward lookup inside PostGIS for (lon, lat) pairs."""
    if not pts:
        return []
    out: list[int | None] = [None] * len(pts)
    chunk_size = 1500
    for start in range(0, len(pts), chunk_size):
        chunk = pts[start : start + chunk_size]
        values_sql = ",".join(["(%s::int, %s::float8, %s::float8)"] * len(chunk))
        params: list[Any] = [jurisdiction_id]
        for idx, (lon, lat) in enumerate(chunk):
            params.extend([idx, lon, lat])
        cur.execute(
            f"""
            WITH pts(idx, lon, lat) AS (VALUES {values_sql})
            SELECT p.idx, w.ward_number
            FROM pts p
            LEFT JOIN civic_city_wards w
              ON w.jurisdiction_id = %s
             AND ST_Intersects(ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326), w.geom_4326)
            """,
            [params[0]] + params[1:] if False else params[1:] + [params[0]],
        )
        for r in cur.fetchall():
            out[start + int(r["idx"])] = int(r["ward_number"]) if r["ward_number"] is not None else None
    return out


def _sync_wards(
    cur: Any,
    *,
    jurisdiction_id: str,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    ward_fn: Any,
) -> dict[str, Any]:
    features, sha = _fetch_arcgis_geojson(source_url, page_size=100)
    cur.execute("DELETE FROM civic_city_wards WHERE jurisdiction_id = %s", (jurisdiction_id,))
    inserted = 0
    for feat in features:
        geom = feat.get("geometry")
        if not geom:
            continue
        props = feat.get("properties") or {}
        ward_num, ward_name, councillor, sector = ward_fn(props)
        if ward_num is None:
            continue
        geom_json = json.dumps(geom)
        cur.execute(
            """
            INSERT INTO civic_city_wards (
                jurisdiction_id, ward_number, ward_name, councillor_name, sector_label,
                area_km2, centroid_lon, centroid_lat, geom_4326
            )
            VALUES (
                %s, %s, %s, %s, %s,
                ROUND((ST_Area(ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))::geography) / 1000000.0)::numeric, 3)::float,
                ST_X(ST_PointOnSurface(ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))))),
                ST_Y(ST_PointOnSurface(ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))))),
                ST_CollectionExtract(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)), 3)::geometry(MultiPolygon, 4326)
            )
            ON CONFLICT (jurisdiction_id, ward_number) DO UPDATE SET
                ward_name = EXCLUDED.ward_name,
                councillor_name = EXCLUDED.councillor_name,
                sector_label = EXCLUDED.sector_label,
                area_km2 = EXCLUDED.area_km2,
                centroid_lon = EXCLUDED.centroid_lon,
                centroid_lat = EXCLUDED.centroid_lat,
                geom_4326 = EXCLUDED.geom_4326
            """,
            (
                jurisdiction_id,
                ward_num,
                ward_name,
                councillor,
                sector,
                geom_json,
                geom_json,
                geom_json,
                geom_json,
            ),
        )
        inserted += 1
    _upsert_receipt(
        cur,
        dataset_id=dataset_id,
        provider=provider,
        title=title,
        source_url=source_url,
        license_name=license_name,
        content_sha256=sha,
        source_crs="WGS84 (EPSG:4326)",
        quality_notes=f"{inserted} official municipal ward boundaries loaded.",
    )
    return {"wards": inserted, "sha256": sha[:16]}


def _persist_parks_summary(
    cur: Any,
    *,
    jurisdiction_id: str,
    park_records: list[tuple[int | None, str, float]],
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    sha: str,
) -> dict[str, Any]:
    cur.execute(
        "SELECT ward_number, area_km2 FROM civic_city_wards WHERE jurisdiction_id = %s",
        (jurisdiction_id,),
    )
    ward_areas = {int(r["ward_number"]): float(r["area_km2"] or 0.0) for r in cur.fetchall()}

    by_ward: dict[int, list[float]] = defaultdict(lambda: [0, 0.0])
    by_class: dict[tuple[int, str], list[float]] = defaultdict(lambda: [0, 0.0])

    for wnum, pcls, area_ha in park_records:
        w = wnum if wnum in ward_areas else 0
        by_ward[w][0] += 1
        by_ward[w][1] += area_ha
        cls_clean = (pcls or "Park").strip()[:80]
        by_class[(w, cls_clean)][0] += 1
        by_class[(w, cls_clean)][1] += area_ha

    cur.execute("DELETE FROM civic_city_parks_ward_summary WHERE jurisdiction_id = %s", (jurisdiction_id,))
    cur.execute("DELETE FROM civic_city_parks_by_class WHERE jurisdiction_id = %s", (jurisdiction_id,))

    for wnum in sorted(set(ward_areas.keys()) | set(by_ward.keys())):
        if wnum == 0 and by_ward[0][0] == 0:
            continue
        cnt = int(by_ward[wnum][0])
        ha = round(by_ward[wnum][1], 2)
        akm2 = ward_areas.get(wnum, 0.0)
        pct = round((ha / 100.0) / akm2 * 100.0, 1) if akm2 > 0 else 0.0
        cur.execute(
            """
            INSERT INTO civic_city_parks_ward_summary (jurisdiction_id, ward_number, park_count, parkland_ha, parkland_pct)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (jurisdiction_id, wnum, cnt, ha, pct),
        )

    for (wnum, cls_name), (cnt, ha) in by_class.items():
        cur.execute(
            """
            INSERT INTO civic_city_parks_by_class (jurisdiction_id, ward_number, park_class, park_count, hectares)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (jurisdiction_id, wnum, cls_name, int(cnt), round(ha, 2)),
        )

    tot_ha = round(sum(r[2] for r in park_records), 1)
    _upsert_receipt(
        cur,
        dataset_id=dataset_id,
        provider=provider,
        title=title,
        source_url=source_url,
        license_name=license_name,
        content_sha256=sha,
        source_crs="WGS84 (EPSG:4326)",
        quality_notes=f"{len(park_records)} parks totaling {tot_ha:,.1f} ha aggregated by ward and class.",
    )
    return {"parks": len(park_records), "parkland_ha": tot_ha, "sha256": sha[:16]}


def _persist_cycling_summary(
    cur: Any,
    *,
    jurisdiction_id: str,
    seg_records: list[tuple[int | None, str, float]],
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    sha: str,
) -> dict[str, Any]:
    cur.execute(
        "SELECT ward_number FROM civic_city_wards WHERE jurisdiction_id = %s",
        (jurisdiction_id,),
    )
    valid_wards = {int(r["ward_number"]) for r in cur.fetchall()}

    by_ward: dict[int, list[float]] = defaultdict(lambda: [0, 0.0])
    by_type: dict[tuple[int, str], list[float]] = defaultdict(lambda: [0, 0.0])
    for wnum, itype, km in seg_records:
        w = wnum if wnum in valid_wards else 0
        by_ward[w][0] += 1
        by_ward[w][1] += km
        t_clean = (itype or "Bikeway").strip()[:80]
        by_type[(w, t_clean)][0] += 1
        by_type[(w, t_clean)][1] += km

    cur.execute("DELETE FROM civic_city_cycling_ward_summary WHERE jurisdiction_id = %s", (jurisdiction_id,))
    cur.execute("DELETE FROM civic_city_cycling_by_type WHERE jurisdiction_id = %s", (jurisdiction_id,))

    for wnum in sorted(valid_wards | set(by_ward.keys())):
        if wnum == 0 and by_ward[0][0] == 0:
            continue
        cur.execute(
            """
            INSERT INTO civic_city_cycling_ward_summary (jurisdiction_id, ward_number, segment_count, length_km)
            VALUES (%s, %s, %s, %s)
            """,
            (jurisdiction_id, wnum, int(by_ward[wnum][0]), round(by_ward[wnum][1], 2)),
        )

    for (wnum, t_name), (cnt, km) in by_type.items():
        cur.execute(
            """
            INSERT INTO civic_city_cycling_by_type (jurisdiction_id, ward_number, infra_type, segment_count, length_km)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (jurisdiction_id, wnum, t_name, int(cnt), round(km, 2)),
        )

    tot_km = round(sum(r[2] for r in seg_records), 1)
    _upsert_receipt(
        cur,
        dataset_id=dataset_id,
        provider=provider,
        title=title,
        source_url=source_url,
        license_name=license_name,
        content_sha256=sha,
        source_crs="WGS84 (EPSG:4326)",
        quality_notes=f"{len(seg_records)} cycling segments totaling {tot_km:,.1f} km.",
    )
    return {"segments": len(seg_records), "length_km": tot_km, "sha256": sha[:16]}


def _persist_civic_points(
    cur: Any,
    *,
    jurisdiction_id: str,
    rows: list[dict[str, Any]],
    asset_types_to_replace: tuple[str, ...],
) -> int:
    cur.execute(
        "DELETE FROM civic_city_civic_points WHERE jurisdiction_id = %s AND asset_type = ANY(%s)",
        (jurisdiction_id, list(asset_types_to_replace)),
    )
    for r in rows:
        cur.execute(
            """
            INSERT INTO civic_city_civic_points (
                jurisdiction_id, asset_id, asset_type, name, category, address,
                ward_number, lon, lat, extra_json
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (jurisdiction_id, asset_id) DO UPDATE SET
                asset_type = EXCLUDED.asset_type,
                name = EXCLUDED.name,
                category = EXCLUDED.category,
                address = EXCLUDED.address,
                ward_number = EXCLUDED.ward_number,
                lon = EXCLUDED.lon,
                lat = EXCLUDED.lat,
                extra_json = EXCLUDED.extra_json
            """,
            (
                jurisdiction_id,
                r["asset_id"],
                r["asset_type"],
                r["name"],
                r.get("category"),
                r.get("address"),
                r.get("ward_number"),
                r.get("lon"),
                r.get("lat"),
                json.dumps(r.get("extra") or {}),
            ),
        )
    return len(rows)


def _sync_ottawa_311(cur: Any) -> dict[str, Any]:
    """Stream Ottawa 311 current year CSV, compute exact SHA-256, and aggregate by ward/type/month."""
    hasher = hashlib.sha256()
    by_ward: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])  # total, open, closed
    by_type: dict[tuple[int, str], list[int]] = defaultdict(lambda: [0, 0])  # total, open
    by_month: dict[tuple[int, int, int], list[int]] = defaultdict(lambda: [0, 0])  # total, open

    total_rows = 0
    with httpx.Client(timeout=180.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
        with client.stream("GET", OTTAWA_311_CSV_URL) as resp:
            resp.raise_for_status()
            buf = io.StringIO()
            decoder_pending = b""
            header: list[str] | None = None
            col_idx: dict[str, int] = {}

            def _process_lines(lines: list[str]) -> None:
                nonlocal header, col_idx, total_rows
                reader = csv.reader(lines)
                for row in reader:
                    if not row:
                        continue
                    if header is None:
                        header = [h.lstrip("\ufeff").strip() for h in row]
                        for i, h in enumerate(header):
                            low = h.lower()
                            if low.startswith("status"):
                                col_idx["status"] = i
                            elif low.startswith("type"):
                                col_idx["type"] = i
                            elif low.startswith("opened date"):
                                col_idx["opened"] = i
                            elif low.startswith("ward"):
                                col_idx["ward"] = i
                        continue
                    total_rows += 1
                    st_raw = row[col_idx["status"]].strip() if "status" in col_idx and col_idx["status"] < len(row) else ""
                    is_closed = any(tok in st_raw.lower() for tok in ("closed", "resolved", "complete", "cancel", "fermé"))
                    tp_raw = row[col_idx["type"]].strip() if "type" in col_idx and col_idx["type"] < len(row) else "General"
                    tp_clean = tp_raw.split("|")[0].strip()[:90] or "General"
                    w_raw = row[col_idx["ward"]].strip() if "ward" in col_idx and col_idx["ward"] < len(row) else ""
                    wnum = _parse_ward_num(w_raw) or 0
                    if wnum > 24:
                        wnum = 0
                    by_ward[wnum][0] += 1
                    if is_closed:
                        by_ward[wnum][2] += 1
                    else:
                        by_ward[wnum][1] += 1
                    by_type[(wnum, tp_clean)][0] += 1
                    if not is_closed:
                        by_type[(wnum, tp_clean)][1] += 1
                    op_raw = row[col_idx["opened"]].strip() if "opened" in col_idx and col_idx["opened"] < len(row) else ""
                    m_dt = re.match(r"(\d{4})-(\d{2})", op_raw)
                    if m_dt:
                        yr, mo = int(m_dt.group(1)), int(m_dt.group(2))
                        if 2016 <= yr <= 2035 and 1 <= mo <= 12:
                            by_month[(yr, mo, wnum)][0] += 1
                            if not is_closed:
                                by_month[(yr, mo, wnum)][1] += 1

            partial = ""
            for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                hasher.update(chunk)
                combined = decoder_pending + chunk
                try:
                    text = combined.decode("utf-8")
                    decoder_pending = b""
                except UnicodeDecodeError as exc:
                    valid_len = exc.start
                    text = combined[:valid_len].decode("utf-8", errors="ignore")
                    decoder_pending = combined[valid_len:]
                text = partial + text
                if "\n" not in text:
                    partial = text
                    continue
                parts = text.splitlines()
                if not text.endswith("\n"):
                    partial = parts.pop()
                else:
                    partial = ""
                if parts:
                    _process_lines(parts)
            if partial.strip():
                _process_lines([partial])

    sha = hasher.hexdigest()
    jid = "ca-on-ottawa"
    cur.execute("DELETE FROM civic_city_311_ward_summary WHERE jurisdiction_id = %s", (jid,))
    cur.execute("DELETE FROM civic_city_311_by_type WHERE jurisdiction_id = %s", (jid,))
    cur.execute("DELETE FROM civic_city_311_monthly WHERE jurisdiction_id = %s", (jid,))

    for wnum, (tot, op, cl) in by_ward.items():
        cur.execute(
            """
            INSERT INTO civic_city_311_ward_summary (jurisdiction_id, ward_number, total_requests, open_requests, closed_requests)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (jid, wnum, tot, op, cl),
        )

    # Keep top 25 types per ward to stay compact while preserving exact ward totals
    grouped_types: dict[int, list[tuple[str, int, int]]] = defaultdict(list)
    for (wnum, tp_name), (tot, op) in by_type.items():
        grouped_types[wnum].append((tp_name, tot, op))
    for wnum, items in grouped_types.items():
        items.sort(key=lambda x: -x[1])
        for tp_name, tot, op in items[:25]:
            cur.execute(
                """
                INSERT INTO civic_city_311_by_type (jurisdiction_id, ward_number, request_type, request_count, open_count)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (jid, wnum, tp_name, tot, op),
            )

    for (yr, mo, wnum), (tot, op) in by_month.items():
        cur.execute(
            """
            INSERT INTO civic_city_311_monthly (jurisdiction_id, year, month, ward_number, total_requests, open_requests)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (jid, yr, mo, wnum, tot, op),
        )

    _upsert_receipt(
        cur,
        dataset_id="ottawa-311-current-year",
        provider="City of Ottawa Open Data",
        title="Ottawa 311 Service Requests (Current Year)",
        source_url=OTTAWA_311_CSV_URL,
        license_name="Open Government Licence - City of Ottawa",
        content_sha256=sha,
        source_crs="WGS84 (EPSG:4326)",
        quality_notes=f"{total_rows:,} Ottawa 311 service requests aggregated by ward, type, and month.",
    )
    return {"requests_311": total_rows, "sha256": sha[:16]}


def sync_ottawa_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Ottawa official wards, parks, libraries, cycling network, and 311 CSV."""
    jid = "ca-on-ottawa"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ottawa_ward(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wnum = _parse_ward_num(p.get("WARD"))
                wname = str(p.get("NAME") or f"Ward {wnum}").strip()
                sector = str(p.get("SECTOR_EN") or "").strip() or None
                return wnum, wname, None, sector

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="ottawa-wards",
                provider="City of Ottawa Open Data",
                title="Ottawa Wards (2022-2026)",
                source_url=OTTAWA_WARDS_URL,
                license_name="Open Government Licence - City of Ottawa",
                ward_fn=_ottawa_ward,
            )

            # Parks
            p_feats, p_sha = _fetch_arcgis_geojson(OTTAWA_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            missing_pts: list[tuple[int, float, float]] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                wnum = _parse_ward_num(props.get("WARD"))
                pcls = str(props.get("PARK_TYPE") or "Park").strip()
                area_ha = _polygon_area_ha(geom)
                idx = len(park_recs)
                park_recs.append((wnum, pcls, area_ha))
                if wnum is None:
                    cx, cy = _geom_centroid_wgs84(geom)
                    if cx is not None and cy is not None:
                        missing_pts.append((idx, cx, cy))
            if missing_pts:
                resolved = _lookup_wards_for_points(cur, jid, [(x, y) for _, x, y in missing_pts])
                for (idx, _, _), rw in zip(missing_pts, resolved):
                    if rw is not None:
                        park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="ottawa-parks",
                provider="City of Ottawa Open Data",
                title="Ottawa Parks Inventory",
                source_url=OTTAWA_PARKS_URL,
                license_name="Open Government Licence - City of Ottawa",
                sha=p_sha,
            )

            # Libraries
            l_feats, l_sha = _fetch_arcgis_geojson(OTTAWA_LIBRARIES_URL, page_size=500)
            lib_rows: list[dict[str, Any]] = []
            lib_pts: list[tuple[float, float]] = []
            for i, f in enumerate(l_feats):
                props = f.get("properties") or {}
                geom = f.get("geometry")
                lat = _safe_float(props.get("F_LATITUDE"))
                lon = _safe_float(props.get("F_LONGITUDE"))
                if lon is None or lat is None:
                    lon, lat = _geom_centroid_wgs84(geom)
                if lon is None or lat is None:
                    continue
                name = str(props.get("Name") or f"Ottawa Library {i+1}").strip()
                addr = str(props.get("Street_Address") or "").strip() or None
                postal = str(props.get("Postal_Code") or "").strip() or None
                lib_pts.append((lon, lat))
                lib_rows.append(
                    {
                        "asset_id": f"ott-lib-{i+1}",
                        "asset_type": "library",
                        "name": name,
                        "category": "Public Library",
                        "address": addr,
                        "lon": lon,
                        "lat": lat,
                        "extra": {"postal_code": postal} if postal else {},
                    }
                )
            lib_wards = _lookup_wards_for_points(cur, jid, lib_pts)
            for row, rw in zip(lib_rows, lib_wards):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=lib_rows, asset_types_to_replace=("library",))
            _upsert_receipt(
                cur,
                dataset_id="ottawa-libraries",
                provider="Ottawa Public Library / City of Ottawa",
                title="Ottawa Public Library Locations",
                source_url=OTTAWA_LIBRARIES_URL,
                license_name="Open Government Licence - City of Ottawa",
                content_sha256=l_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(lib_rows)} Ottawa Public Library branches loaded.",
            )
            out["libraries"] = {"count": len(lib_rows), "sha256": l_sha[:16]}

            # Cycling Network
            c_feats, c_sha = _fetch_arcgis_geojson(OTTAWA_CYCLING_URL, page_size=2000, max_features=20000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            cyc_pts: list[tuple[float, float]] = []
            cyc_idx: list[int] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("EXISTING_CYCLING_NETWORK") or "Cycling Route").strip()
                km = _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    cyc_idx.append(idx)
                    cyc_pts.append((cx, cy))
            cyc_wards = _lookup_wards_for_points(cur, jid, cyc_pts)
            for idx, rw in zip(cyc_idx, cyc_wards):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="ottawa-cycling-network",
                provider="City of Ottawa Open Data",
                title="Ottawa Cycling Network",
                source_url=OTTAWA_CYCLING_URL,
                license_name="Open Government Licence - City of Ottawa",
                sha=c_sha,
            )

            # 311 Current Year CSV
            out["requests_311"] = _sync_ottawa_311(cur)
        conn.commit()
    return out


def sync_mississauga_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Mississauga official wards, parks, civic POIs, and cycling network."""
    jid = "ca-on-mississauga"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _miss_ward(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wnum = _parse_ward_num(p.get("WARD"))
                councillor = str(p.get("COUNCILLOR") or "").strip() or None
                wname = f"Ward {wnum}" + (f" ({councillor})" if councillor else "")
                return wnum, wname, councillor, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="mississauga-wards",
                provider="City of Mississauga Open Data",
                title="Mississauga Ward Boundaries",
                source_url=MISSISSAUGA_WARDS_URL,
                license_name="Open Government Licence - City of Mississauga",
                ward_fn=_miss_ward,
            )

            # Parks
            p_feats, p_sha = _fetch_arcgis_geojson(MISSISSAUGA_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            missing_pts: list[tuple[int, float, float]] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                wnum = _parse_ward_num(props.get("WARD"))
                pcls = str(props.get("OWNER") or props.get("PARK_DESC") or "Park").strip()
                if len(pcls) > 36:
                    pcls = "Municipal Park"
                area_ha = _polygon_area_ha(geom)
                idx = len(park_recs)
                park_recs.append((wnum, pcls, area_ha))
                if wnum is None:
                    cx, cy = _geom_centroid_wgs84(geom)
                    if cx is not None and cy is not None:
                        missing_pts.append((idx, cx, cy))
            if missing_pts:
                resolved = _lookup_wards_for_points(cur, jid, [(x, y) for _, x, y in missing_pts])
                for (idx, _, _), rw in zip(missing_pts, resolved):
                    if rw is not None:
                        park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="mississauga-parks",
                provider="City of Mississauga Open Data",
                title="Mississauga Park Boundaries",
                source_url=MISSISSAUGA_PARKS_URL,
                license_name="Open Government Licence - City of Mississauga",
                sha=p_sha,
            )

            # Civic POIs -> libraries, schools, hospitals, emergency, recreation
            poi_feats, poi_sha = _fetch_arcgis_geojson(MISSISSAUGA_POI_URL, page_size=1000, max_features=6000)
            poi_rows: list[dict[str, Any]] = []
            poi_pts: list[tuple[float, float]] = []
            type_counts: dict[str, int] = defaultdict(int)
            for i, f in enumerate(poi_feats):
                props = f.get("properties") or {}
                geom = f.get("geometry")
                lon, lat = _geom_centroid_wgs84(geom)
                if lon is None or lat is None:
                    continue
                tdesc = str(props.get("TYPEDESC") or "").strip()
                ltype = str(props.get("LANDMARKTYPE") or "").strip()
                lname = str(props.get("LANDMARKNAME") or "").strip()
                joined = f"{tdesc} {ltype} {lname}".lower()

                if "library" in joined:
                    atype = "library"
                elif "school" in joined or "university" in joined or "college" in joined:
                    atype = "school"
                elif "hospital" in joined or "health" in joined or "clinic" in joined:
                    atype = "hospital"
                elif "fire" in joined or "police" in joined or "ems" in joined or "ambulance" in joined:
                    atype = "emergency"
                elif any(k in joined for k in ("community", "arena", "pool", "rink", "soccer", "playground", "basketball", "tennis", "golf", "recreation", "library")):
                    atype = "recreation"
                else:
                    continue

                addr_parts = [str(props.get("STNO") or "").strip(), str(props.get("STNAME") or "").strip(), str(props.get("SUFFIX") or "").strip()]
                addr = " ".join(p for p in addr_parts if p) or None
                type_counts[atype] += 1
                poi_pts.append((lon, lat))
                poi_rows.append(
                    {
                        "asset_id": f"miss-poi-{i+1}",
                        "asset_type": atype,
                        "name": lname or ltype or tdesc or "Civic Facility",
                        "category": ltype or tdesc or atype.title(),
                        "address": addr,
                        "lon": lon,
                        "lat": lat,
                        "extra": {"type_desc": tdesc} if tdesc else {},
                    }
                )
            poi_wards = _lookup_wards_for_points(cur, jid, poi_pts)
            for row, rw in zip(poi_rows, poi_wards):
                row["ward_number"] = rw
            _persist_civic_points(
                cur,
                jurisdiction_id=jid,
                rows=poi_rows,
                asset_types_to_replace=("library", "school", "hospital", "emergency", "recreation"),
            )
            _upsert_receipt(
                cur,
                dataset_id="mississauga-civic-pois",
                provider="City of Mississauga Open Data",
                title="Mississauga Civic Points of Interest",
                source_url=MISSISSAUGA_POI_URL,
                license_name="Open Government Licence - City of Mississauga",
                content_sha256=poi_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(poi_rows)} civic assets extracted ({dict(type_counts)}).",
            )
            out["civic_pois"] = {"count": len(poi_rows), "by_type": dict(type_counts), "sha256": poi_sha[:16]}

            # Cycling Network
            c_feats, c_sha = _fetch_arcgis_geojson(MISSISSAUGA_CYCLING_URL, page_size=1000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_missing: list[tuple[int, float, float]] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                wnum = _parse_ward_num(props.get("Ward"))
                itype = str(props.get("Network") or props.get("Route") or "Cycling Route").strip()
                len_raw = _safe_float(props.get("Length"))
                km = (len_raw / 1000.0) if (len_raw is not None and len_raw > 5.0) else _polyline_length_km(geom)
                idx = len(cyc_recs)
                cyc_recs.append((wnum, itype, km))
                if wnum is None:
                    cx, cy = _geom_centroid_wgs84(geom)
                    if cx is not None and cy is not None:
                        c_missing.append((idx, cx, cy))
            if c_missing:
                resolved = _lookup_wards_for_points(cur, jid, [(x, y) for _, x, y in c_missing])
                for (idx, _, _), rw in zip(c_missing, resolved):
                    if rw is not None:
                        cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="mississauga-cycling-network",
                provider="City of Mississauga Open Data",
                title="Mississauga Cycling Network",
                source_url=MISSISSAUGA_CYCLING_URL,
                license_name="Open Government Licence - City of Mississauga",
                sha=c_sha,
            )
        conn.commit()
    return out


def sync_hamilton_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Hamilton official wards, parks (Parks_OD), libraries, hospitals, and bikeways."""
    jid = "ca-on-hamilton"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ham_ward(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wnum = _parse_ward_num(p.get("WARD"))
                councillor = str(p.get("COUNCILLOR_NAME") or "").strip() or None
                wname = f"Ward {wnum}" + (f" ({councillor})" if councillor else "")
                return wnum, wname, councillor, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="hamilton-wards",
                provider="City of Hamilton Open Data",
                title="Hamilton Ward Boundaries",
                source_url=HAMILTON_WARDS_URL,
                license_name="Open Government Licence - City of Hamilton",
                ward_fn=_ham_ward,
            )

            # Parks (public Parks_OD layer)
            p_feats, p_sha = _fetch_arcgis_geojson(HAMILTON_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("PARK_CLASS") or props.get("TYPE") or "Park").strip()
                area_raw = _safe_float(props.get("AREA_HA"))
                area_ha = area_raw if (area_raw is not None and area_raw > 0) else _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, area_ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            p_wards = _lookup_wards_for_points(cur, jid, p_pts)
            for idx, rw in zip(p_idx, p_wards):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="hamilton-parks",
                provider="City of Hamilton Open Data",
                title="Hamilton Parks Inventory",
                source_url=HAMILTON_PARKS_URL,
                license_name="Open Government Licence - City of Hamilton",
                sha=p_sha,
            )

            # Libraries
            l_feats, l_sha = _fetch_arcgis_geojson(HAMILTON_LIBRARIES_URL, page_size=500)
            lib_rows: list[dict[str, Any]] = []
            lib_pts: list[tuple[float, float]] = []
            for i, f in enumerate(l_feats):
                props = f.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(f.get("geometry"))
                if lon is None or lat is None:
                    continue
                extra: dict[str, Any] = {}
                for k_src, k_dst in (
                    ("COMMUNITY", "community"),
                    ("BUILDING_SQ_FT", "sq_ft"),
                    ("HOLDINGS", "holdings"),
                    ("CIRCULATION", "circulation"),
                ):
                    if props.get(k_src) is not None:
                        extra[k_dst] = props[k_src]
                lib_pts.append((lon, lat))
                lib_rows.append(
                    {
                        "asset_id": f"ham-lib-{i+1}",
                        "asset_type": "library",
                        "name": str(props.get("NAME") or f"Hamilton Library {i+1}").strip(),
                        "category": "Public Library",
                        "address": str(props.get("ADDRESS") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": extra,
                    }
                )
            for row, rw in zip(lib_rows, _lookup_wards_for_points(cur, jid, lib_pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=lib_rows, asset_types_to_replace=("library",))
            _upsert_receipt(
                cur,
                dataset_id="hamilton-libraries",
                provider="City of Hamilton Open Data",
                title="Hamilton Public Library Branches",
                source_url=HAMILTON_LIBRARIES_URL,
                license_name="Open Government Licence - City of Hamilton",
                content_sha256=l_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(lib_rows)} Hamilton Public Library branches loaded.",
            )
            out["libraries"] = {"count": len(lib_rows), "sha256": l_sha[:16]}

            # Hospitals
            h_feats, h_sha = _fetch_arcgis_geojson(HAMILTON_HOSPITALS_URL, page_size=500)
            hosp_rows: list[dict[str, Any]] = []
            hosp_pts: list[tuple[float, float]] = []
            for i, f in enumerate(h_feats):
                props = f.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(f.get("geometry"))
                if lon is None or lat is None:
                    continue
                hosp_pts.append((lon, lat))
                hosp_rows.append(
                    {
                        "asset_id": f"ham-hosp-{i+1}",
                        "asset_type": "hospital",
                        "name": str(props.get("NAME") or f"Hamilton Hospital {i+1}").strip(),
                        "category": str(props.get("TYPE") or "Hospital").strip(),
                        "address": str(props.get("ADDRESS") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": {"community": props.get("COMMUNITY")} if props.get("COMMUNITY") else {},
                    }
                )
            for row, rw in zip(hosp_rows, _lookup_wards_for_points(cur, jid, hosp_pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=hosp_rows, asset_types_to_replace=("hospital",))
            _upsert_receipt(
                cur,
                dataset_id="hamilton-hospitals",
                provider="City of Hamilton Open Data",
                title="Hamilton Hospitals",
                source_url=HAMILTON_HOSPITALS_URL,
                license_name="Open Government Licence - City of Hamilton",
                content_sha256=h_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(hosp_rows)} Hamilton hospital sites loaded.",
            )
            out["hospitals"] = {"count": len(hosp_rows), "sha256": h_sha[:16]}

            # Bikeways
            b_feats, b_sha = _fetch_arcgis_geojson(HAMILTON_BIKEWAYS_URL, page_size=1500, max_features=12000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            b_pts: list[tuple[float, float]] = []
            b_idx: list[int] = []
            for f in b_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("TYPE") or props.get("STATUS") or "Bikeway").strip()
                len_m = _safe_float(props.get("LENGTH_IN_METRES"))
                km = (len_m / 1000.0) if (len_m is not None and len_m > 0) else _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    b_idx.append(idx)
                    b_pts.append((cx, cy))
            b_wards = _lookup_wards_for_points(cur, jid, b_pts)
            for idx, rw in zip(b_idx, b_wards):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="hamilton-bikeways",
                provider="City of Hamilton Open Data",
                title="Hamilton Bikeways Network",
                source_url=HAMILTON_BIKEWAYS_URL,
                license_name="Open Government Licence - City of Hamilton",
                sha=b_sha,
            )
        conn.commit()
    return out


def _classify_civic_type(text: str, default: str = "recreation") -> str:
    low = text.lower()
    if "library" in low or "biblioth" in low:
        return "library"
    if "school" in low or "university" in low or "college" in low or "academy" in low or "secondary" in low or "elementary" in low:
        return "school"
    if "hospital" in low or "health" in low or "clinic" in low or "medical" in low:
        return "hospital"
    if "fire" in low or "police" in low or "ems" in low or "paramedic" in low or "ambulance" in low:
        return "emergency"
    return default


def sync_brampton_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Brampton official wards, parks, cycling network, and civic points."""
    jid = "ca-on-brampton"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARD"))
                return wn, f"Ward {wn}", None, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="brampton-wards",
                provider="City of Brampton GeoHub",
                title="Brampton Ward Boundaries",
                source_url=BRAMPTON_WARDS_URL,
                license_name="Open Government Licence - City of Brampton",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(BRAMPTON_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("PARK_TYPE") or props.get("SUB_TYPE") or "Park").strip()
                ha_raw = _safe_float(props.get("AREA_HECTARES"))
                area_ha = ha_raw if (ha_raw is not None and ha_raw > 0) else _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, area_ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            for idx, rw in zip(p_idx, _lookup_wards_for_points(cur, jid, p_pts)):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="brampton-parks",
                provider="City of Brampton GeoHub",
                title="Brampton Parks Inventory",
                source_url=BRAMPTON_PARKS_URL,
                license_name="Open Government Licence - City of Brampton",
                sha=p_sha,
            )

            c_feats, c_sha = _fetch_arcgis_geojson(BRAMPTON_CYCLING_URL, page_size=2000, max_features=12000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("FACILITY_TYPE") or props.get("TRAIL_TYPE") or "Active Transportation").strip()
                len_m = _safe_float(props.get("LENGTH_M"))
                km = (len_m / 1000.0) if (len_m is not None and len_m > 0) else _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    c_idx.append(idx)
                    c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="brampton-cycling-network",
                provider="City of Brampton GeoHub",
                title="Brampton Active Transportation Network",
                source_url=BRAMPTON_CYCLING_URL,
                license_name="Open Government Licence - City of Brampton",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            for atype, url, nfld, cfld in (
                ("school", BRAMPTON_SCHOOLS_URL, "SCHOOL_NAME", "SCHOOL_TYPE"),
                ("library", BRAMPTON_LIBS_URL, "FACILITY_NAME", "TYPE"),
                ("recreation", BRAMPTON_REC_URL, "FACILITY_NAME", "TYPE"),
                ("hospital", BRAMPTON_HOSP_URL, "FACILITY_NAME", "TYPE"),
            ):
                feats, fsha = _fetch_arcgis_geojson(url, page_size=1000)
                sha_acc.update(fsha.encode("utf-8"))
                for i, feat in enumerate(feats):
                    props = feat.get("properties") or {}
                    lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                    if lon is None or lat is None:
                        continue
                    counts[atype] += 1
                    pts.append((lon, lat))
                    rows.append({
                        "asset_id": f"bramp-{atype}-{i+1}",
                        "asset_type": atype,
                        "name": str(props.get(nfld) or f"Brampton {atype.title()} {i+1}").strip(),
                        "category": str(props.get(cfld) or atype.title()).strip(),
                        "address": str(props.get("ADDRESS") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": {},
                    })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("school", "library", "recreation", "hospital"))
            _upsert_receipt(
                cur,
                dataset_id="brampton-civic-assets",
                provider="City of Brampton GeoHub",
                title="Brampton Schools, Libraries, Recreation & Hospitals",
                source_url=BRAMPTON_LIBS_URL,
                license_name="Open Government Licence - City of Brampton",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_vaughan_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Vaughan official wards, parks, libraries, fire stations & York Region bikeways."""
    jid = "ca-on-vaughan"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARD_NO"))
                councillor = str(p.get("COUNCILLOR") or "").strip() or None
                wname = f"Ward {wn}" + (f" ({councillor})" if councillor else "")
                return wn, wname, councillor, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="vaughan-wards",
                provider="City of Vaughan Open Data",
                title="Vaughan Ward Boundaries",
                source_url=VAUGHAN_WARDS_URL,
                license_name="Open Government Licence - City of Vaughan",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(VAUGHAN_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            missing_pts: list[tuple[int, float, float]] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                wn = _parse_ward_num(props.get("WARD"))
                pcls = str(props.get("PARK_TYP") or "Park").strip()
                ha = _polygon_area_ha(geom)
                idx = len(park_recs)
                park_recs.append((wn, pcls, ha))
                if wn is None:
                    cx, cy = _geom_centroid_wgs84(geom)
                    if cx is not None and cy is not None:
                        missing_pts.append((idx, cx, cy))
            if missing_pts:
                for (idx, _, _), rw in zip(missing_pts, _lookup_wards_for_points(cur, jid, [(x, y) for _, x, y in missing_pts])):
                    if rw is not None:
                        park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="vaughan-parks",
                provider="City of Vaughan Open Data",
                title="Vaughan Parks Inventory",
                source_url=VAUGHAN_PARKS_URL,
                license_name="Open Government Licence - City of Vaughan",
                sha=p_sha,
            )

            # Spatially filter York Region bikeways to Vaughan wards
            c_feats, c_sha = _fetch_arcgis_geojson(YORK_BIKE_PATH_URL, page_size=1000, max_features=10000)
            cyc_pts: list[tuple[float, float]] = []
            cyc_raw: list[tuple[str, float]] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                cx, cy = _geom_centroid_wgs84(geom)
                if cx is None or cy is None:
                    continue
                itype = str(props.get("BIKE_FACILITY_CLASS") or props.get("BIKE_FACILITY_SYSTEM") or "Bikeway").strip()
                len_m = _safe_float(props.get("ACTUAL_LENGTH"))
                km = (len_m / 1000.0) if (len_m is not None and len_m > 0) else _polyline_length_km(geom)
                cyc_pts.append((cx, cy))
                cyc_raw.append((itype, km))
            cyc_recs: list[tuple[int | None, str, float]] = []
            for (itype, km), rw in zip(cyc_raw, _lookup_wards_for_points(cur, jid, cyc_pts)):
                if rw is not None:
                    cyc_recs.append((rw, itype, km))
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="vaughan-cycling-network",
                provider="York Region & City of Vaughan Open Data",
                title="Vaughan Cycling Network",
                source_url=YORK_BIKE_PATH_URL,
                license_name="Open Government Licence - York Region",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            l_feats, l_sha = _fetch_arcgis_geojson(VAUGHAN_LIBS_URL, page_size=200)
            sha_acc.update(l_sha.encode("utf-8"))
            for i, feat in enumerate(l_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                addr = " ".join(str(props.get(k) or "").strip() for k in ("STREETNUMBER", "STREETNAME", "STREETSUFFIX")).strip() or None
                counts["library"] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"vgh-lib-{i+1}",
                    "asset_type": "library",
                    "name": str(props.get("FACILITYNAME") or f"Vaughan Library {i+1}").strip(),
                    "category": "Public Library",
                    "address": addr,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            f_feats, f_sha = _fetch_arcgis_geojson(VAUGHAN_FIRE_URL, page_size=200)
            sha_acc.update(f_sha.encode("utf-8"))
            for i, feat in enumerate(f_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                counts["emergency"] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"vgh-fire-{i+1}",
                    "asset_type": "emergency",
                    "name": str(props.get("Station_Name") or f"Vaughan Fire Station {i+1}").strip(),
                    "category": "Fire Station",
                    "address": str(props.get("Address") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            yk_feats, yk_sha = _fetch_arcgis_geojson(YORK_FACILITIES_URL, page_size=500)
            sha_acc.update(yk_sha.encode("utf-8"))
            for i, feat in enumerate(yk_feats):
                props = feat.get("properties") or {}
                if "vaughan" not in str(props.get("Municipality") or "").lower():
                    continue
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                nm = str(props.get("Facility_Name") or "Vaughan Community Facility").strip()
                tp = str(props.get("Type") or "").strip()
                atype = _classify_civic_type(f"{nm} {tp}", default="recreation")
                if atype == "library":
                    continue
                counts[atype] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"vgh-fac-{i+1}",
                    "asset_type": atype,
                    "name": nm,
                    "category": tp or "Community Facility",
                    "address": str(props.get("Address") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="vaughan-civic-assets",
                provider="City of Vaughan & York Region Open Data",
                title="Vaughan Libraries, Fire Stations & Community Facilities",
                source_url=VAUGHAN_LIBS_URL,
                license_name="Open Government Licence - City of Vaughan",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_markham_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Markham official wards, parks, cycling/trails, and civic facilities."""
    jid = "ca-on-markham"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARD"))
                councillor = str(p.get("COUNCILLOR") or "").strip() or None
                wname = f"Ward {wn}" + (f" ({councillor})" if councillor else "")
                return wn, wname, councillor, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="markham-wards",
                provider="City of Markham Open Data",
                title="Markham Ward Boundaries",
                source_url=MARKHAM_WARDS_URL,
                license_name="Open Government Licence - City of Markham",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(MARKHAM_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("USE_TYPE") or "Park").strip()
                ha = _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            for idx, rw in zip(p_idx, _lookup_wards_for_points(cur, jid, p_pts)):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="markham-parks",
                provider="City of Markham Open Data",
                title="Markham Parks Inventory",
                source_url=MARKHAM_PARKS_URL,
                license_name="Open Government Licence - City of Markham",
                sha=p_sha,
            )

            b_feats, b_sha = _fetch_arcgis_geojson(MARKHAM_BIKES_URL, page_size=1000)
            t_feats, t_sha = _fetch_arcgis_geojson(MARKHAM_TRAILS_URL, page_size=2000, max_features=10000)
            c_sha = hashlib.sha256((b_sha + t_sha).encode("utf-8")).hexdigest()
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for src_feats, default_cls in ((b_feats, "Bicycle Route"), (t_feats, "Trail")):
                for f in src_feats:
                    props = f.get("properties") or {}
                    geom = f.get("geometry")
                    itype = str(props.get("TYPE") or props.get("MATERIAL") or default_cls).strip()
                    km = _polyline_length_km(geom)
                    cx, cy = _geom_centroid_wgs84(geom)
                    idx = len(cyc_recs)
                    cyc_recs.append((None, itype, km))
                    if cx is not None and cy is not None:
                        c_idx.append(idx)
                        c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="markham-cycling-network",
                provider="City of Markham Open Data",
                title="Markham Bicycle Routes & Trails",
                source_url=MARKHAM_BIKES_URL,
                license_name="Open Government Licence - City of Markham",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            for prefix_id, url in (("fac", MARKHAM_FACS_URL), ("poi", MARKHAM_POIS_URL)):
                feats, fsha = _fetch_arcgis_geojson(url, page_size=500)
                sha_acc.update(fsha.encode("utf-8"))
                for i, feat in enumerate(feats):
                    props = feat.get("properties") or {}
                    lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                    if lon is None or lat is None:
                        continue
                    nm = str(props.get("NAME") or props.get("LABEL") or "Markham Facility").strip()
                    tp = str(props.get("TYPE") or "").strip()
                    atype = _classify_civic_type(f"{tp} {nm}", default="recreation")
                    counts[atype] += 1
                    pts.append((lon, lat))
                    rows.append({
                        "asset_id": f"mkm-{prefix_id}-{i+1}",
                        "asset_type": atype,
                        "name": nm,
                        "category": tp or atype.title(),
                        "address": str(props.get("ADDRESS") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": {},
                    })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "school", "hospital", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="markham-civic-assets",
                provider="City of Markham Open Data",
                title="Markham Civic Facilities, Libraries & Fire Stations",
                source_url=MARKHAM_FACS_URL,
                license_name="Open Government Licence - City of Markham",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_richmond_hill_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Richmond Hill official wards, parks, trails, and civic facilities."""
    jid = "ca-on-richmond-hill"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARD"))
                councillor = str(p.get("COUNCILOR") or "").strip() or None
                wname = f"Ward {wn}" + (f" ({councillor})" if councillor else "")
                return wn, wname, councillor, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="richmondhill-wards",
                provider="City of Richmond Hill Open Data",
                title="Richmond Hill Ward Boundaries",
                source_url=RICHMOND_HILL_WARDS_URL,
                license_name="Open Government Licence - City of Richmond Hill",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(RICHMOND_HILL_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("PAOS_CLASS") or props.get("OP_CLASS") or "Park").strip()
                ha = _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            for idx, rw in zip(p_idx, _lookup_wards_for_points(cur, jid, p_pts)):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="richmondhill-parks",
                provider="City of Richmond Hill Open Data",
                title="Richmond Hill Parks & Open Space",
                source_url=RICHMOND_HILL_PARKS_URL,
                license_name="Open Government Licence - City of Richmond Hill",
                sha=p_sha,
            )

            t_feats, t_sha = _fetch_arcgis_geojson(RICHMOND_HILL_TRAILS_URL, page_size=2000, max_features=8000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for f in t_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("PRIMARY_CLASSIFICATION") or props.get("TYPE") or "Trail").strip()
                km = _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    c_idx.append(idx)
                    c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="richmondhill-cycling-network",
                provider="City of Richmond Hill Open Data",
                title="Richmond Hill Trails & Active Network",
                source_url=RICHMOND_HILL_TRAILS_URL,
                license_name="Open Government Licence - City of Richmond Hill",
                sha=t_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            r_feats, r_sha = _fetch_arcgis_geojson(RICHMOND_HILL_REC_URL, page_size=500)
            sha_acc.update(r_sha.encode("utf-8"))
            for i, feat in enumerate(r_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                nm = str(props.get("FAC_NAME") or f"Recreation Centre {i+1}").strip()
                tp = str(props.get("TYPE") or "Recreation Centre").strip()
                atype = _classify_civic_type(f"{tp} {nm}", default="recreation")
                counts[atype] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"rh-rec-{i+1}",
                    "asset_type": atype,
                    "name": nm,
                    "category": tp,
                    "address": str(props.get("ADDRESS") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            o_feats, o_sha = _fetch_arcgis_geojson(RICHMOND_HILL_OUTREC_URL, page_size=1000)
            sha_acc.update(o_sha.encode("utf-8"))
            for i, feat in enumerate(o_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                nm = str(props.get("PARK_NAME") or props.get("ORF_SUBTYPE") or "Outdoor Recreation").strip()
                tp = str(props.get("ORF_TYPE") or "Outdoor Recreation").strip()
                counts["recreation"] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"rh-out-{i+1}",
                    "asset_type": "recreation",
                    "name": f"{nm} ({tp})" if tp and tp != nm else nm,
                    "category": tp,
                    "address": None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            yk_feats, yk_sha = _fetch_arcgis_geojson(YORK_FACILITIES_URL, page_size=500)
            sha_acc.update(yk_sha.encode("utf-8"))
            for i, feat in enumerate(yk_feats):
                props = feat.get("properties") or {}
                if "richmond hill" not in str(props.get("Municipality") or "").lower():
                    continue
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                nm = str(props.get("Facility_Name") or "Richmond Hill Facility").strip()
                tp = str(props.get("Type") or "").strip()
                atype = _classify_civic_type(f"{tp} {nm}", default="recreation")
                counts[atype] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"rh-yk-{i+1}",
                    "asset_type": atype,
                    "name": nm,
                    "category": tp or atype.title(),
                    "address": str(props.get("Address") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "school", "hospital", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="richmondhill-civic-assets",
                provider="City of Richmond Hill & York Region Open Data",
                title="Richmond Hill Community Facilities, Libraries & Recreation",
                source_url=RICHMOND_HILL_REC_URL,
                license_name="Open Government Licence - City of Richmond Hill",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_oakville_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Oakville official wards, parks, cycleways, town facilities, and school lands."""
    jid = "ca-on-oakville"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("Ward"))
                wname = str(p.get("FULL_NAME") or f"Ward {wn}").strip()
                return wn, wname, None, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="oakville-wards",
                provider="Town of Oakville Open Data",
                title="Oakville Ward Boundaries",
                source_url=OAKVILLE_WARDS_URL,
                license_name="Open Government Licence - Town of Oakville",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(OAKVILLE_PARKS_URL, page_size=1000)
            park_recs: list[tuple[int | None, str, float]] = []
            missing_pts: list[tuple[int, float, float]] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                wn = _parse_ward_num(props.get("ward"))
                pcls = str(props.get("class") or "Park").strip()
                ha_raw = _safe_float(props.get("area_hec"))
                ha = ha_raw if (ha_raw is not None and ha_raw > 0) else _polygon_area_ha(geom)
                idx = len(park_recs)
                park_recs.append((wn, pcls, ha))
                if wn is None:
                    cx, cy = _geom_centroid_wgs84(geom)
                    if cx is not None and cy is not None:
                        missing_pts.append((idx, cx, cy))
            if missing_pts:
                for (idx, _, _), rw in zip(missing_pts, _lookup_wards_for_points(cur, jid, [(x, y) for _, x, y in missing_pts])):
                    if rw is not None:
                        park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="oakville-parks",
                provider="Town of Oakville Open Data",
                title="Oakville Park Inventory",
                source_url=OAKVILLE_PARKS_URL,
                license_name="Open Government Licence - Town of Oakville",
                sha=p_sha,
            )

            c_feats, c_sha = _fetch_arcgis_geojson(OAKVILLE_CYCLING_URL, page_size=1000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("ROUTE") or props.get("Status") or "Cycleway").strip()
                km = _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    c_idx.append(idx)
                    c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="oakville-cycling-network",
                provider="Town of Oakville Open Data",
                title="Oakville Cycleways Network",
                source_url=OAKVILLE_CYCLING_URL,
                license_name="Open Government Licence - Town of Oakville",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            f_feats, f_sha = _fetch_arcgis_geojson(OAKVILLE_FACS_URL, page_size=1000)
            sha_acc.update(f_sha.encode("utf-8"))
            for i, feat in enumerate(f_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                nm = str(props.get("NAME") or "Oakville Facility").strip()
                desc = str(props.get("DESCRIPTIO") or "").strip()
                atype = _classify_civic_type(f"{nm} {desc}", default="recreation")
                counts[atype] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"oak-fac-{i+1}",
                    "asset_type": atype,
                    "name": nm,
                    "category": desc or atype.title(),
                    "address": str(props.get("ADDRESS") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            s_feats, s_sha = _fetch_arcgis_geojson(OAKVILLE_SCHOOLS_URL, page_size=500)
            sha_acc.update(s_sha.encode("utf-8"))
            for i, feat in enumerate(s_feats):
                props = feat.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                if lon is None or lat is None:
                    continue
                counts["school"] += 1
                pts.append((lon, lat))
                rows.append({
                    "asset_id": f"oak-sch-{i+1}",
                    "asset_type": "school",
                    "name": str(props.get("SCHOOLNAME") or f"Oakville School {i+1}").strip(),
                    "category": str(props.get("BOARD") or "School").strip(),
                    "address": None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "school", "hospital", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="oakville-civic-assets",
                provider="Town of Oakville Open Data",
                title="Oakville Town Facilities & Schools",
                source_url=OAKVILLE_FACS_URL,
                license_name="Open Government Licence - Town of Oakville",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_burlington_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Burlington official wards, parks, cycling network, and municipal facilities."""
    jid = "ca-on-burlington"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARD_NO_INTEGER") or p.get("WARD_NO"))
                return wn, f"Ward {wn}", None, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="burlington-wards",
                provider="City of Burlington Open Data",
                title="Burlington Ward Boundaries",
                source_url=BURLINGTON_WARDS_URL,
                license_name="Open Government Licence - City of Burlington",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(BURLINGTON_PARKS_URL, page_size=500)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("TYPE") or "Park").strip()
                ha = _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            for idx, rw in zip(p_idx, _lookup_wards_for_points(cur, jid, p_pts)):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="burlington-parks",
                provider="City of Burlington Open Data",
                title="Burlington Parks Inventory",
                source_url=BURLINGTON_PARKS_URL,
                license_name="Open Government Licence - City of Burlington",
                sha=p_sha,
            )

            c_feats, c_sha = _fetch_arcgis_geojson(BURLINGTON_CYCLING_URL, page_size=1000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("CycleType") or props.get("FACILITY") or "Cycling Route").strip()
                km = _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    c_idx.append(idx)
                    c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="burlington-cycling-network",
                provider="City of Burlington Open Data",
                title="Burlington Cycling Network",
                source_url=BURLINGTON_CYCLING_URL,
                license_name="Open Government Licence - City of Burlington",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            for atype, url, nfld, cat in (
                ("library", BURLINGTON_LIBS_URL, "NAME", "Public Library"),
                ("recreation", BURLINGTON_ARENAS_URL, "NAME", "Arena"),
                ("recreation", BURLINGTON_CC_URL, "NAME", "Community Centre"),
                ("recreation", BURLINGTON_PLAY_URL, "AM_SITENAME", "Playground"),
                ("emergency", BURLINGTON_FIRE_URL, "NAME", "Fire Station"),
            ):
                feats, fsha = _fetch_arcgis_geojson(url, page_size=500)
                sha_acc.update(fsha.encode("utf-8"))
                for i, feat in enumerate(feats):
                    props = feat.get("properties") or {}
                    lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                    if lon is None or lat is None:
                        continue
                    counts[atype] += 1
                    pts.append((lon, lat))
                    rows.append({
                        "asset_id": f"burl-{atype}-{cat.lower().replace(' ', '-')}-{i+1}",
                        "asset_type": atype,
                        "name": str(props.get(nfld) or f"Burlington {cat} {i+1}").strip(),
                        "category": cat,
                        "address": str(props.get("ADDRESS") or props.get("FULLADDR") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": {},
                    })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="burlington-civic-assets",
                provider="City of Burlington Open Data",
                title="Burlington Libraries, Fire Stations & Recreation Facilities",
                source_url=BURLINGTON_LIBS_URL,
                license_name="Open Government Licence - City of Burlington",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


def sync_oshawa_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Ingest Oshawa official wards, parks, cycling network, and civic facilities."""
    jid = "ca-on-oshawa"
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_ON2_DDL)

            def _ward_fn(p: dict[str, Any]) -> tuple[int | None, str, str | None, str | None]:
                wn = _parse_ward_num(p.get("WARDNUMBER"))
                return wn, f"Ward {wn}", None, None

            out["wards"] = _sync_wards(
                cur,
                jurisdiction_id=jid,
                dataset_id="oshawa-wards",
                provider="City of Oshawa Open Data",
                title="Oshawa Ward Boundaries",
                source_url=OSHAWA_WARDS_URL,
                license_name="Open Government Licence - City of Oshawa",
                ward_fn=_ward_fn,
            )

            p_feats, p_sha = _fetch_arcgis_geojson(OSHAWA_PARKS_URL, page_size=500)
            park_recs: list[tuple[int | None, str, float]] = []
            p_pts: list[tuple[float, float]] = []
            p_idx: list[int] = []
            for f in p_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                pcls = str(props.get("HOLDINGDES") or props.get("EXISTING_U") or "Park").strip()
                ha = _polygon_area_ha(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(park_recs)
                park_recs.append((None, pcls, ha))
                if cx is not None and cy is not None:
                    p_idx.append(idx)
                    p_pts.append((cx, cy))
            for idx, rw in zip(p_idx, _lookup_wards_for_points(cur, jid, p_pts)):
                if rw is not None:
                    park_recs[idx] = (rw, park_recs[idx][1], park_recs[idx][2])
            out["parks"] = _persist_parks_summary(
                cur,
                jurisdiction_id=jid,
                park_records=park_recs,
                dataset_id="oshawa-parks",
                provider="City of Oshawa Open Data",
                title="Oshawa Park Locations",
                source_url=OSHAWA_PARKS_URL,
                license_name="Open Government Licence - City of Oshawa",
                sha=p_sha,
            )

            c_feats, c_sha = _fetch_arcgis_geojson(OSHAWA_CYCLING_URL, page_size=2000, max_features=8000)
            cyc_recs: list[tuple[int | None, str, float]] = []
            c_pts: list[tuple[float, float]] = []
            c_idx: list[int] = []
            for f in c_feats:
                props = f.get("properties") or {}
                geom = f.get("geometry")
                itype = str(props.get("TYPE") or "Cycling Infrastructure").strip()
                km = _polyline_length_km(geom)
                cx, cy = _geom_centroid_wgs84(geom)
                idx = len(cyc_recs)
                cyc_recs.append((None, itype, km))
                if cx is not None and cy is not None:
                    c_idx.append(idx)
                    c_pts.append((cx, cy))
            for idx, rw in zip(c_idx, _lookup_wards_for_points(cur, jid, c_pts)):
                if rw is not None:
                    cyc_recs[idx] = (rw, cyc_recs[idx][1], cyc_recs[idx][2])
            out["cycling"] = _persist_cycling_summary(
                cur,
                jurisdiction_id=jid,
                seg_records=cyc_recs,
                dataset_id="oshawa-cycling-network",
                provider="City of Oshawa Open Data",
                title="Oshawa Cycling Infrastructure",
                source_url=OSHAWA_CYCLING_URL,
                license_name="Open Government Licence - City of Oshawa",
                sha=c_sha,
            )

            rows: list[dict[str, Any]] = []
            pts: list[tuple[float, float]] = []
            sha_acc = hashlib.sha256()
            counts: dict[str, int] = defaultdict(int)
            seen_names: set[tuple[str, str]] = set()
            for default_type, url in (
                ("school", OSHAWA_EDU_URL),
                ("recreation", OSHAWA_COMM_URL),
                ("emergency", OSHAWA_FIRE_URL),
                ("recreation", OSHAWA_POIS_URL),
            ):
                feats, fsha = _fetch_arcgis_geojson(url, page_size=1000)
                sha_acc.update(fsha.encode("utf-8"))
                for i, feat in enumerate(feats):
                    props = feat.get("properties") or {}
                    lon, lat = _geom_centroid_wgs84(feat.get("geometry"))
                    if lon is None or lat is None:
                        continue
                    nm = str(props.get("FULLNAME") or f"Oshawa Facility {i+1}").strip()
                    cat = str(props.get("CATEGORY2") or props.get("CATEGORY") or props.get("TYPE1") or "").strip()
                    atype = _classify_civic_type(f"{cat} {nm}", default=default_type) if url == OSHAWA_POIS_URL else default_type
                    if (atype, nm.lower()) in seen_names:
                        continue
                    seen_names.add((atype, nm.lower()))
                    counts[atype] += 1
                    pts.append((lon, lat))
                    rows.append({
                        "asset_id": f"osh-{atype}-{len(rows)+1}",
                        "asset_type": atype,
                        "name": nm,
                        "category": cat or atype.title(),
                        "address": str(props.get("ADDRESS") or "").strip() or None,
                        "lon": lon,
                        "lat": lat,
                        "extra": {},
                    })
            for row, rw in zip(rows, _lookup_wards_for_points(cur, jid, pts)):
                row["ward_number"] = rw
            _persist_civic_points(cur, jurisdiction_id=jid, rows=rows, asset_types_to_replace=("library", "school", "hospital", "emergency", "recreation"))
            _upsert_receipt(
                cur,
                dataset_id="oshawa-civic-assets",
                provider="City of Oshawa Open Data",
                title="Oshawa Schools, Libraries, Community Centres & Fire Stations",
                source_url=OSHAWA_POIS_URL,
                license_name="Open Government Licence - City of Oshawa",
                content_sha256=sha_acc.hexdigest(),
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(rows)} civic assets loaded ({dict(counts)}).",
            )
            out["civic_assets"] = {"count": len(rows), "by_type": dict(counts)}
        conn.commit()
    return out


# ---------------------------------------------------------------------------
# Runtime Query Builders (Pure psycopg + PostGIS SQL — serverless safe)
# ---------------------------------------------------------------------------

def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    return bool((cur.fetchone() or {}).get("reg"))


def _receipt_badge(cur: Any, dataset_id: str, fallback_source: str, title: str, coverage: str) -> dict[str, Any]:
    cur.execute(
        """
        SELECT provider, title, source_url, LEFT(content_sha256, 16) AS sha, retrieved_at
        FROM datasets
        WHERE dataset_id = %s
        """,
        (dataset_id,),
    )
    r = cur.fetchone() or {}
    return {
        "dataset_id": dataset_id,
        "source": r.get("provider") or fallback_source,
        "title": r.get("title") or title,
        "coverage": coverage,
        "synced_at": r["retrieved_at"].isoformat() if r.get("retrieved_at") else None,
        "sha256_prefix": r.get("sha"),
        "source_url": r.get("source_url"),
    }


def _city_prefix(jurisdiction_id: str) -> str:
    return {
        "ca-on-ottawa": "ottawa",
        "ca-on-mississauga": "mississauga",
        "ca-on-hamilton": "hamilton",
        "ca-on-brampton": "brampton",
        "ca-on-vaughan": "vaughan",
        "ca-on-markham": "markham",
        "ca-on-richmond-hill": "richmondhill",
        "ca-on-oakville": "oakville",
        "ca-on-burlington": "burlington",
        "ca-on-oshawa": "oshawa",
    }.get(jurisdiction_id, "city")


def get_city_wards_meta(jurisdiction_id: str, dsn: str | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return wards list and GeoJSON FeatureCollection for an ON-2 municipality."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if not _table_exists(cur, "civic_city_wards"):
                return [], {"type": "FeatureCollection", "features": []}
            cur.execute(
                """
                SELECT ward_number, ward_name, councillor_name, sector_label, area_km2,
                       centroid_lon, centroid_lat,
                       ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom_4326, 0.0007), 5) AS geom_json
                FROM civic_city_wards
                WHERE jurisdiction_id = %s
                ORDER BY ward_number
                """,
                (jurisdiction_id,),
            )
            features = []
            for r in cur.fetchall():
                wn = int(r["ward_number"])
                props = {
                    "ward_number": wn,
                    "ward_name": str(r["ward_name"]),
                    "ward_short_code": f"W{wn:02d}",
                    "area_km2": round(float(r["area_km2"] or 0.0), 2),
                    "centroid_lon": float(r["centroid_lon"]) if r["centroid_lon"] is not None else 0.0,
                    "centroid_lat": float(r["centroid_lat"]) if r["centroid_lat"] is not None else 0.0,
                }
                if r.get("councillor_name"):
                    props["councillor_name"] = str(r["councillor_name"])
                if r.get("sector_label"):
                    props["sector_label"] = str(r["sector_label"])
                features.append(
                    {
                        "type": "Feature",
                        "id": wn,
                        "properties": props,
                        "geometry": json.loads(r["geom_json"]) if r["geom_json"] else None,
                    }
                )
    return [f["properties"] for f in features], {"type": "FeatureCollection", "features": features}


def get_municipal_parks_pillar(
    jur: dict[str, Any],
    *,
    ward_number: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jid = jur["jurisdiction_id"]
    prefix = _city_prefix(jid)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name, ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(p.park_count, 0)::int AS green_space_count,
                       COALESCE(p.parkland_ha, 0.0)::float AS parkland_ha,
                       COALESCE(p.parkland_pct, 0.0)::float AS parkland_pct
                FROM civic_city_wards w
                LEFT JOIN civic_city_parks_ward_summary p
                  ON p.jurisdiction_id = w.jurisdiction_id AND p.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                ORDER BY parkland_ha DESC, w.ward_number
                """,
                (jid,),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT park_class AS name, SUM(park_count)::int AS count,
                       ROUND(SUM(hectares)::numeric, 1)::float AS hectares
                FROM civic_city_parks_by_class
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY park_class
                ORDER BY hectares DESC
                LIMIT 10
                """,
                (jid, ward_number, ward_number),
            )
            by_class = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(SUM(park_count), 0)::int AS cnt,
                       ROUND(COALESCE(SUM(parkland_ha), 0)::numeric, 1)::float AS ha
                FROM civic_city_parks_ward_summary
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                """,
                (jid, ward_number, ward_number),
            )
            tot = cur.fetchone() or {"cnt": 0, "ha": 0.0}

            cur.execute(
                """
                SELECT COUNT(*)::int AS rec_cnt
                FROM civic_city_civic_points
                WHERE jurisdiction_id = %s AND asset_type = 'recreation'
                  AND (%s::int IS NULL OR ward_number = %s::int)
                """,
                (jid, ward_number, ward_number),
            )
            rec_cnt = int((cur.fetchone() or {}).get("rec_cnt") or 0)

            badge = _receipt_badge(
                cur,
                f"{prefix}-parks",
                f"City of {jur['name']} Open Data",
                f"{jur['name']} Parks Inventory",
                "Official municipal inventory",
            )

    scoped_wards = [w for w in by_ward if w["ward_number"] == ward_number] if ward_number is not None else by_ward
    area_km2 = sum(float(w["area_km2"] or 0.0) for w in scoped_wards)
    tot_ha = float(tot["ha"] or 0.0)
    pct = round((tot_ha / 100.0) / area_km2 * 100.0, 1) if area_km2 > 0 else 0.0
    scope_label = f"Ward {ward_number}" if ward_number else f"All {len(by_ward)} {jur['name']} Wards"

    return {
        "pillar": "parks",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": f"Official {jur['name']} parkland boundaries aggregated across {len(by_ward)} wards.",
        },
        "kpis": [
            {"id": "parkland_ha", "label": "Total Parkland", "display_value": f"{tot_ha:,.0f} ha", "sublabel": f"{int(tot['cnt']):,} parks ({scope_label})", "provenance": badge},
            {"id": "parkland_pct", "label": "Parkland Coverage", "display_value": f"{pct}%", "sublabel": f"Share of {area_km2:,.1f} km2 land area", "provenance": badge},
            {"id": "park_classes", "label": "Park Categories", "display_value": f"{len(by_class):,}", "sublabel": f"Top: {by_class[0]['name']}" if by_class else "Parks", "provenance": badge},
            {"id": "park_rec", "label": "Recreation Assets", "display_value": f"{rec_cnt:,}" if rec_cnt else f"{len(by_ward)} wards", "sublabel": "Community centres, arenas & fields" if rec_cnt else "Ward-level coverage mapped", "provenance": badge},
        ],
        "by_ward": by_ward,
        "by_class": by_class,
        "provenance": {"parks": badge},
    }


def get_municipal_roads_pillar(
    jur: dict[str, Any],
    *,
    ward_number: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jid = jur["jurisdiction_id"]
    prefix = _city_prefix(jid)
    ds_id = "hamilton-bikeways" if jid == "ca-on-hamilton" else f"{prefix}-cycling-network"
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name, ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(c.segment_count, 0)::int AS segments,
                       ROUND(COALESCE(c.length_km, 0.0)::numeric, 1)::float AS km
                FROM civic_city_wards w
                LEFT JOIN civic_city_cycling_ward_summary c
                  ON c.jurisdiction_id = w.jurisdiction_id AND c.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                ORDER BY km DESC, w.ward_number
                """,
                (jid,),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT infra_type AS name, SUM(segment_count)::int AS segments,
                       ROUND(SUM(length_km)::numeric, 1)::float AS km
                FROM civic_city_cycling_by_type
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY infra_type
                ORDER BY km DESC
                LIMIT 10
                """,
                (jid, ward_number, ward_number),
            )
            by_type = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(SUM(segment_count), 0)::int AS segs,
                       ROUND(COALESCE(SUM(length_km), 0)::numeric, 1)::float AS km
                FROM civic_city_cycling_ward_summary
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                """,
                (jid, ward_number, ward_number),
            )
            tot = cur.fetchone() or {"segs": 0, "km": 0.0}

            badge = _receipt_badge(
                cur,
                ds_id,
                f"City of {jur['name']} Open Data",
                f"{jur['name']} Cycling & Bikeway Network",
                "Current municipal network",
            )

    top_ward = by_ward[0] if by_ward else None
    scoped_wards = [w for w in by_ward if w["ward_number"] == ward_number] if ward_number is not None else by_ward
    area_km2 = sum(float(w["area_km2"] or 0.0) for w in scoped_wards)
    density = round(float(tot["km"] or 0.0) / area_km2, 2) if area_km2 > 0 else 0.0

    return {
        "pillar": "roads",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": f"Official {jur['name']} active transportation & cycling network across {len(by_ward)} wards.",
        },
        "kpis": [
            {"id": "cycling_km", "label": "Cycling Network", "display_value": f"{float(tot['km']):,.1f} km", "sublabel": f"{int(tot['segs']):,} mapped segments", "provenance": badge},
            {"id": "cycling_density", "label": "Network Density", "display_value": f"{density:.2f} km/km2", "sublabel": f"Across {area_km2:,.1f} km2", "provenance": badge},
            {"id": "cycling_types", "label": "Facility Types", "display_value": f"{len(by_type):,}", "sublabel": f"Top: {by_type[0]['name']}" if by_type else "Bikeways", "provenance": badge},
            {"id": "top_ward_cycling", "label": "Leading Ward", "display_value": f"{top_ward['km']:,.1f} km" if top_ward else "—", "sublabel": f"Ward {top_ward['ward_number']}" if top_ward else "Citywide", "provenance": badge},
        ],
        "by_ward": by_ward,
        "by_type": by_type,
        "provenance": {"cycling": badge},
    }


def get_municipal_education_pillar(
    jur: dict[str, Any],
    *,
    ward_number: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jid = jur["jurisdiction_id"]
    prefix = _city_prefix(jid)
    if jid == "ca-on-mississauga":
        ds_id = "mississauga-civic-pois"
    elif jid in ("ca-on-ottawa", "ca-on-hamilton"):
        ds_id = f"{prefix}-libraries"
    else:
        ds_id = f"{prefix}-civic-assets"
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(p.asset_id) FILTER (WHERE p.asset_type = 'library')::int AS libraries,
                       COUNT(p.asset_id) FILTER (WHERE p.asset_type = 'school')::int AS schools,
                       COUNT(p.asset_id) FILTER (WHERE p.asset_type = 'recreation')::int AS recreation,
                       COUNT(p.asset_id) FILTER (WHERE p.asset_type = 'emergency')::int AS emergency,
                       COUNT(p.asset_id)::int AS total_assets
                FROM civic_city_wards w
                LEFT JOIN civic_city_civic_points p
                  ON p.jurisdiction_id = w.jurisdiction_id AND p.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                GROUP BY w.ward_number, w.ward_name
                ORDER BY total_assets DESC, w.ward_number
                """,
                (jid,),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT asset_id, asset_type, name, category, address, ward_number, lon, lat, extra_json
                FROM civic_city_civic_points
                WHERE jurisdiction_id = %s
                  AND asset_type IN ('library', 'school', 'recreation', 'emergency')
                  AND (%s::int IS NULL OR ward_number = %s::int)
                ORDER BY asset_type, name
                LIMIT 250
                """,
                (jid, ward_number, ward_number),
            )
            assets = [
                {
                    "asset_id": r["asset_id"],
                    "asset_type": r["asset_type"],
                    "name": r["name"],
                    "category": r["category"] or r["asset_type"].title(),
                    "address": r["address"],
                    "ward_number": r["ward_number"],
                    "lon": r["lon"],
                    "lat": r["lat"],
                    "extra": r["extra_json"] or {},
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT asset_type, COUNT(*)::int AS cnt
                FROM civic_city_civic_points
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY asset_type
                """,
                (jid, ward_number, ward_number),
            )
            counts = {str(r["asset_type"]): int(r["cnt"]) for r in cur.fetchall()}

            badge = _receipt_badge(
                cur,
                ds_id,
                f"City of {jur['name']} Open Data",
                f"{jur['name']} Libraries & Civic Facilities",
                "Current municipal directory",
            )

    lib_cnt = counts.get("library", 0)
    sch_cnt = counts.get("school", 0)
    rec_cnt = counts.get("recreation", 0)
    em_cnt = counts.get("emergency", 0)
    tot_circ = sum(int((a["extra"] or {}).get("circulation") or 0) for a in assets if a["asset_type"] == "library")

    kpis = []
    if lib_cnt > 0:
        kpis.append({"id": "edu_libraries", "label": "Public Libraries", "display_value": f"{lib_cnt:,}", "sublabel": f"{tot_circ:,} annual circulation" if tot_circ else "Official branch directory", "provenance": badge})
    if sch_cnt > 0:
        kpis.append({"id": "edu_schools", "label": "Schools & Campuses", "display_value": f"{sch_cnt:,}", "sublabel": "Mapped civic POI inventory", "provenance": badge})
    if rec_cnt > 0:
        kpis.append({"id": "edu_recreation", "label": "Recreation & Fields", "display_value": f"{rec_cnt:,}", "sublabel": "Arenas, rinks, pools & courts", "provenance": badge})
    if em_cnt > 0:
        kpis.append({"id": "edu_emergency", "label": "Fire & Emergency", "display_value": f"{em_cnt:,}", "sublabel": "Stations mapped by ward", "provenance": badge})
    if len(kpis) < 4:
        kpis.append({"id": "edu_wards", "label": "Wards Covered", "display_value": f"{len(by_ward)}", "sublabel": f"Official {jur['name']} boundaries", "provenance": badge})
    while len(kpis) < 4:
        kpis.append({"id": f"edu_extra_{len(kpis)}", "label": "Mapped Assets", "display_value": f"{sum(counts.values()):,}", "sublabel": "Total civic points", "provenance": badge})

    return {
        "pillar": "education",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": f"Official {jur['name']} libraries, schools, and community facilities mapped across {len(by_ward)} wards.",
        },
        "kpis": kpis[:4],
        "by_ward": by_ward,
        "assets": assets,
        "counts_by_type": counts,
        "provenance": {"facilities": badge},
    }


def get_municipal_infrastructure_pillar(
    jur: dict[str, Any],
    *,
    ward_number: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    jid = jur["jurisdiction_id"]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(s.total_requests, 0)::int AS requests_311,
                       COALESCE(s.open_requests, 0)::int AS open_311,
                       COALESCE(s.closed_requests, 0)::int AS closed_311
                FROM civic_city_wards w
                LEFT JOIN civic_city_311_ward_summary s
                  ON s.jurisdiction_id = w.jurisdiction_id AND s.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                ORDER BY requests_311 DESC, w.ward_number
                """,
                (jid,),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT request_type AS name, SUM(request_count)::int AS total,
                       SUM(open_count)::int AS open_cnt
                FROM civic_city_311_by_type
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY request_type
                ORDER BY total DESC
                LIMIT 12
                """,
                (jid, ward_number, ward_number),
            )
            by_type = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT year, month,
                       SUM(total_requests)::int AS total,
                       SUM(open_requests)::int AS open_cnt
                FROM civic_city_311_monthly
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY year, month
                ORDER BY year, month
                """,
                (jid, ward_number, ward_number),
            )
            monthly = [
                {"period": f"{r['year']}-{int(r['month']):02d}", "total": int(r["total"]), "open": int(r["open_cnt"])}
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT COALESCE(SUM(total_requests), 0)::int AS tot,
                       COALESCE(SUM(open_requests), 0)::int AS op,
                       COALESCE(SUM(closed_requests), 0)::int AS cl
                FROM civic_city_311_ward_summary
                WHERE jurisdiction_id = %s AND (%s::int IS NULL OR ward_number = %s::int)
                """,
                (jid, ward_number, ward_number),
            )
            tot = cur.fetchone() or {"tot": 0, "op": 0, "cl": 0}

            badge = _receipt_badge(
                cur,
                "ottawa-311-current-year",
                f"City of {jur['name']} Open Data",
                f"{jur['name']} 311 Service Requests",
                "Current year",
            )

    total_n = int(tot["tot"] or 0)
    open_n = int(tot["op"] or 0)
    closed_n = int(tot["cl"] or 0)
    close_pct = round((closed_n / total_n) * 100.0, 1) if total_n > 0 else 0.0
    top_ward = by_ward[0] if by_ward else None

    return {
        "pillar": "infrastructure",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": f"Current-year {jur['name']} 311 service requests aggregated across {len(by_ward)} wards.",
        },
        "kpis": [
            {"id": "sr_total", "label": "311 Service Requests", "display_value": f"{total_n:,}", "sublabel": f"{open_n:,} open requests", "provenance": badge},
            {"id": "sr_closed_pct", "label": "Resolution Rate", "display_value": f"{close_pct:.1f}%", "sublabel": f"{closed_n:,} closed / resolved", "provenance": badge},
            {"id": "sr_top_type", "label": "Top Request Type", "display_value": f"{by_type[0]['total']:,}" if by_type else "—", "sublabel": by_type[0]["name"] if by_type else "Citywide", "provenance": badge},
            {"id": "sr_top_ward", "label": "Highest-Volume Ward", "display_value": f"Ward {top_ward['ward_number']}" if top_ward else "—", "sublabel": f"{top_ward['requests_311']:,} requests" if top_ward else "Citywide", "provenance": badge},
        ],
        "by_ward": by_ward,
        "by_type": by_type,
        "sr_monthly": monthly,
        "provenance": {"requests_311": badge},
    }


def get_gta_overview_ward_scorecard(jurisdiction_id: str, dsn: str | None = None) -> list[dict[str, Any]]:
    """Return compact ward scorecard combining parkland, cycling km, civic assets & transit stops."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if not _table_exists(cur, "civic_city_wards"):
                return []
            has_transit = _table_exists(cur, "civic_city_transit_ward_summary")
            transit_join = (
                """
                LEFT JOIN civic_city_transit_ward_summary t
                  ON t.jurisdiction_id = w.jurisdiction_id AND t.ward_number = w.ward_number
                """
                if has_transit
                else ""
            )
            transit_col = "COALESCE(t.stop_count, 0)::int AS transit_stops," if has_transit else "0::int AS transit_stops,"
            cur.execute(
                f"""
                SELECT w.ward_number, w.ward_name,
                       ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(p.park_count, 0)::int AS park_count,
                       ROUND(COALESCE(p.parkland_ha, 0.0)::numeric, 1)::float AS parkland_ha,
                       COALESCE(p.parkland_pct, 0.0)::float AS parkland_pct,
                       ROUND(COALESCE(c.length_km, 0.0)::numeric, 1)::float AS cycling_km,
                       COALESCE(pts.cnt, 0)::int AS civic_assets,
                       {transit_col}
                       w.centroid_lon, w.centroid_lat
                FROM civic_city_wards w
                LEFT JOIN civic_city_parks_ward_summary p
                  ON p.jurisdiction_id = w.jurisdiction_id AND p.ward_number = w.ward_number
                LEFT JOIN civic_city_cycling_ward_summary c
                  ON c.jurisdiction_id = w.jurisdiction_id AND c.ward_number = w.ward_number
                LEFT JOIN (
                    SELECT ward_number, COUNT(*)::int AS cnt
                    FROM civic_city_civic_points
                    WHERE jurisdiction_id = %s AND ward_number IS NOT NULL
                    GROUP BY ward_number
                ) pts ON pts.ward_number = w.ward_number
                {transit_join}
                WHERE w.jurisdiction_id = %s
                ORDER BY w.ward_number
                """,
                (jurisdiction_id, jurisdiction_id),
            )
            return [dict(r) for r in cur.fetchall()]


def get_city_map_layers(
    jurisdiction_id: str,
    *,
    layers: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    limit_per_layer: int = 1200,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return GeoJSON Point FeatureCollections for an ON-2 municipality."""
    jur = resolve_jurisdiction(jurisdiction_id)
    supported = ("libraries", "schools", "hospitals", "recreation", "emergency")
    type_map = {
        "libraries": "library",
        "schools": "school",
        "hospitals": "hospital",
        "hospitals_er": "hospital",
        "recreation": "recreation",
        "emergency": "emergency",
    }
    if layers:
        active = [k for k in (s.strip().lower() for s in layers) if k in type_map]
        seen: set[str] = set()
        active = [k for k in active if not (k in seen or seen.add(k))]
    else:
        active = list(supported)

    out_layers: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}
    limit = max(1, min(int(limit_per_layer), 5000))

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for key in active:
                atype = type_map[key]
                sql = """
                    SELECT asset_id, name, category, address, ward_number, lon, lat, extra_json
                    FROM civic_city_civic_points
                    WHERE jurisdiction_id = %s AND asset_type = %s
                      AND lon IS NOT NULL AND lat IS NOT NULL
                """
                params: list[Any] = [jur["jurisdiction_id"], atype]
                if bbox:
                    west, south, east, north = bbox
                    sql += " AND lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s"
                    params.extend([float(west), float(east), float(south), float(north)])
                sql += " ORDER BY name LIMIT %s"
                params.append(limit)
                cur.execute(sql, params)
                feats = []
                for r in cur.fetchall():
                    props: dict[str, Any] = {
                        "id": r["asset_id"],
                        "name": r["name"],
                        "label": r["name"],
                        "category": r["category"] or atype.title(),
                        "address": r["address"] or "",
                        "ward_number": r["ward_number"],
                        "layer": key,
                    }
                    if r.get("extra_json"):
                        props.update({k: v for k, v in dict(r["extra_json"]).items() if v is not None})
                    feats.append(
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [float(r["lon"]), float(r["lat"])]},
                            "properties": props,
                        }
                    )
                out_layers[key] = {
                    "type": "FeatureCollection",
                    "total": len(feats),
                    "returned": len(feats),
                    "features": feats,
                }
                counts[key] = len(feats)

    return {
        "jurisdiction_id": jur["jurisdiction_id"],
        "jurisdiction_name": jur["name"],
        "layers": out_layers,
        "counts": counts,
        "total_features": sum(counts.values()),
    }


def get_city_ward_overlay(jurisdiction_id: str, dsn: str | None = None) -> dict[str, Any]:
    """Return ward-level choropleth overlay GeoJSON for an ON-2 municipality."""
    jur = resolve_jurisdiction(jurisdiction_id)
    jid = jur["jurisdiction_id"]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name, ROUND(w.area_km2::numeric, 2)::float AS area_km2,
                       COALESCE(p.parkland_pct, 0.0)::float AS parkland_pct,
                       COALESCE(p.parkland_ha, 0.0)::float AS parkland_ha,
                       COALESCE(c.length_km, 0.0)::float AS cycling_km,
                       COALESCE(pts.cnt, 0)::int AS civic_assets,
                       COALESCE(s.total_requests, 0)::int AS requests_311,
                       ST_AsGeoJSON(ST_SimplifyPreserveTopology(w.geom_4326, 0.0007), 5) AS geom_json
                FROM civic_city_wards w
                LEFT JOIN civic_city_parks_ward_summary p
                  ON p.jurisdiction_id = w.jurisdiction_id AND p.ward_number = w.ward_number
                LEFT JOIN civic_city_cycling_ward_summary c
                  ON c.jurisdiction_id = w.jurisdiction_id AND c.ward_number = w.ward_number
                LEFT JOIN (
                    SELECT ward_number, COUNT(*)::int AS cnt
                    FROM civic_city_civic_points
                    WHERE jurisdiction_id = %s AND ward_number IS NOT NULL
                    GROUP BY ward_number
                ) pts ON pts.ward_number = w.ward_number
                LEFT JOIN civic_city_311_ward_summary s
                  ON s.jurisdiction_id = w.jurisdiction_id AND s.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                ORDER BY w.ward_number
                """,
                (jid, jid),
            )
            features = []
            for r in cur.fetchall():
                wn = int(r["ward_number"])
                features.append(
                    {
                        "type": "Feature",
                        "id": wn,
                        "properties": {
                            "ward_number": wn,
                            "ward_name": str(r["ward_name"]),
                            "area_km2": float(r["area_km2"] or 0.0),
                            "parkland_pct": float(r["parkland_pct"] or 0.0),
                            "parkland_ha": float(r["parkland_ha"] or 0.0),
                            "cycling_km": float(r["cycling_km"] or 0.0),
                            "civic_assets": int(r["civic_assets"] or 0),
                            "requests_311": int(r["requests_311"] or 0),
                        },
                        "geometry": json.loads(r["geom_json"]) if r["geom_json"] else None,
                    }
                )
    return {
        "jurisdiction_id": jid,
        "type": "FeatureCollection",
        "wards": features,
        "features": features,
        "metrics": ["parkland_pct", "cycling_km", "civic_assets", "requests_311"],
    }


def locate_city_area(
    jurisdiction_id: str,
    query: str = "",
    *,
    lon: float | None = None,
    lat: float | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Locate a ward or address inside an ON-2 municipality via PostGIS or NRCan GeoGratis."""
    jur = resolve_jurisdiction(jurisdiction_id)
    jid = jur["jurisdiction_id"]
    clean_q = str(query or "").strip()

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1) Direct coordinates
            if lon is not None and lat is not None:
                cur.execute(
                    """
                    SELECT ward_number, ward_name
                    FROM civic_city_wards
                    WHERE jurisdiction_id = %s
                      AND ST_Intersects(ST_SetSRID(ST_MakePoint(%s, %s), 4326), geom_4326)
                    LIMIT 1
                    """,
                    (jid, float(lon), float(lat)),
                )
                w = cur.fetchone()
                if w:
                    return {
                        "matched": True,
                        "match_type": "coordinates",
                        "query": f"{lon},{lat}",
                        "resolved_label": f"Ward {w['ward_number']}: {w['ward_name']}",
                        "lon": float(lon),
                        "lat": float(lat),
                        "ward_number": int(w["ward_number"]),
                        "ward_name": str(w["ward_name"]),
                        "neighbourhood_name": None,
                        "area_code": None,
                    }
                return {
                    "matched": False,
                    "match_type": "outside_city",
                    "query": f"{lon},{lat}",
                    "resolved_label": None,
                    "lon": float(lon),
                    "lat": float(lat),
                    "ward_number": None,
                    "ward_name": None,
                    "neighbourhood_name": None,
                    "area_code": None,
                    "message": f"Coordinates are outside {jur['name']} ward boundaries.",
                }

            # 2) Direct Ward number or name match
            m_w = re.match(r"^(?:ward\s*)?(\d{1,2})$", clean_q, flags=re.IGNORECASE)
            if m_w:
                wn = int(m_w.group(1))
                cur.execute(
                    """
                    SELECT ward_number, ward_name, centroid_lon, centroid_lat
                    FROM civic_city_wards
                    WHERE jurisdiction_id = %s AND ward_number = %s
                    """,
                    (jid, wn),
                )
                w = cur.fetchone()
                if w:
                    return {
                        "matched": True,
                        "match_type": "ward",
                        "query": clean_q,
                        "resolved_label": f"Ward {w['ward_number']}: {w['ward_name']}",
                        "lon": float(w["centroid_lon"]) if w["centroid_lon"] is not None else None,
                        "lat": float(w["centroid_lat"]) if w["centroid_lat"] is not None else None,
                        "ward_number": int(w["ward_number"]),
                        "ward_name": str(w["ward_name"]),
                        "neighbourhood_name": None,
                        "area_code": None,
                    }

            if clean_q:
                cur.execute(
                    """
                    SELECT ward_number, ward_name, centroid_lon, centroid_lat
                    FROM civic_city_wards
                    WHERE jurisdiction_id = %s AND LOWER(ward_name) LIKE LOWER(%s)
                    ORDER BY ward_number
                    LIMIT 1
                    """,
                    (jid, f"%{clean_q}%"),
                )
                w = cur.fetchone()
                if w:
                    return {
                        "matched": True,
                        "match_type": "ward_name",
                        "query": clean_q,
                        "resolved_label": f"Ward {w['ward_number']}: {w['ward_name']}",
                        "lon": float(w["centroid_lon"]) if w["centroid_lon"] is not None else None,
                        "lat": float(w["centroid_lat"]) if w["centroid_lat"] is not None else None,
                        "ward_number": int(w["ward_number"]),
                        "ward_name": str(w["ward_name"]),
                        "neighbourhood_name": None,
                        "area_code": None,
                    }

    # 3) Official NRCan GeoGratis Geolocation API for address/postal code
    if not clean_q:
        return {"matched": False, "match_type": "empty", "query": "", "message": "Enter a ward number, ward name, postal code, or address."}
    try:
        search_q = clean_q if jur["name"].lower() in clean_q.lower() else f"{clean_q}, {jur['name']}, ON"
        with httpx.Client(timeout=8.0, headers=HTTP_HEADERS) as client:
            r = client.get("https://geogratis.gc.ca/services/geolocation/en/locate", params={"q": search_q})
            r.raise_for_status()
            items = r.json() if isinstance(r.json(), list) else []
        for item in items[:5]:
            geom = item.get("geometry") or {}
            coords = geom.get("coordinates") or []
            if len(coords) < 2:
                continue
            glon, glat = float(coords[0]), float(coords[1])
            bbox = jur.get("bbox") or [-180, -90, 180, 90]
            if not (bbox[0] <= glon <= bbox[2] and bbox[1] <= glat <= bbox[3]):
                continue
            with get_connection(dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT ward_number, ward_name
                        FROM civic_city_wards
                        WHERE jurisdiction_id = %s
                          AND ST_Intersects(ST_SetSRID(ST_MakePoint(%s, %s), 4326), geom_4326)
                        LIMIT 1
                        """,
                        (jid, glon, glat),
                    )
                    w = cur.fetchone()
            if w:
                title = str(item.get("title") or clean_q).replace(" — ", ": ")
                return {
                    "matched": True,
                    "match_type": "nrcan_geocoder",
                    "query": clean_q,
                    "resolved_label": f"{title} (Ward {w['ward_number']})",
                    "lon": round(glon, 6),
                    "lat": round(glat, 6),
                    "ward_number": int(w["ward_number"]),
                    "ward_name": str(w["ward_name"]),
                    "neighbourhood_name": None,
                    "area_code": None,
                }
    except Exception:
        pass

    return {
        "matched": False,
        "match_type": "not_found",
        "query": clean_q,
        "resolved_label": None,
        "lon": None,
        "lat": None,
        "ward_number": None,
        "ward_name": None,
        "neighbourhood_name": None,
        "area_code": None,
        "message": f"No matching ward or address found in {jur['name']}.",
    }


def sync_all_gta_municipal(dsn: str | None = None) -> dict[str, Any]:
    """Run official open-data syncs for all 7 remaining GTA municipalities locally."""
    return {
        "ca-on-brampton": sync_brampton_municipal(dsn=dsn),
        "ca-on-vaughan": sync_vaughan_municipal(dsn=dsn),
        "ca-on-markham": sync_markham_municipal(dsn=dsn),
        "ca-on-richmond-hill": sync_richmond_hill_municipal(dsn=dsn),
        "ca-on-oakville": sync_oakville_municipal(dsn=dsn),
        "ca-on-burlington": sync_burlington_municipal(dsn=dsn),
        "ca-on-oshawa": sync_oshawa_municipal(dsn=dsn),
    }


def sync_all_phase_on2(dsn: str | None = None) -> dict[str, Any]:
    """Run all municipal open-data syncs (ON-2 + full GTA) locally."""
    res = {
        "ca-on-ottawa": sync_ottawa_municipal(dsn=dsn),
        "ca-on-mississauga": sync_mississauga_municipal(dsn=dsn),
        "ca-on-hamilton": sync_hamilton_municipal(dsn=dsn),
    }
    res.update(sync_all_gta_municipal(dsn=dsn))
    return res


if __name__ == "__main__":
    import sys

    if "--gta" in sys.argv:
        print(json.dumps(sync_all_gta_municipal(), indent=2))
    else:
        print(json.dumps(sync_all_phase_on2(), indent=2))
