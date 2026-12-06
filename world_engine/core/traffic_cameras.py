"""City of Toronto RESCU Traffic Cameras (PostGIS Registry, CKAN Sync & Snapshot Proxy).

Official City of Toronto Open Data dataset: `traffic-cameras`
Real-time camera snapshots hosted at:
  https://opendata.toronto.ca/transportation/tmc/rescucameraimages/CameraImages/loc<NUM>.jpg

Zero SSRF surface: snapshot proxy strictly looks up rows from PostGIS `traffic_cameras`
and validates the official `opendata.toronto.ca/transportation/tmc/rescucameraimages/` URL prefix.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

import httpx
from pyproj import Transformer

from world_engine.config import DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection

CKAN_TRAFFIC_CAMERAS_URL = (
    "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=traffic-cameras"
)
RESCU_IMAGE_BASE = "https://opendata.toronto.ca/transportation/tmc/rescucameraimages/CameraImages/"
ALLOWED_CAMERA_PREFIX = "https://opendata.toronto.ca/transportation/tmc/rescucameraimages/"

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform

_IMAGE_CACHE: dict[str, tuple[float, bytes, str]] = {}
_IMAGE_CACHE_TTL_SEC = 20.0

_DDL_SQL = """
CREATE TABLE IF NOT EXISTS traffic_cameras (
    camera_id TEXT PRIMARY KEY,
    number TEXT NOT NULL,
    name TEXT NOT NULL,
    main_road TEXT,
    cross_road TEXT,
    district TEXT,
    image_url TEXT NOT NULL,
    direction_views JSONB NOT NULL DEFAULT '{}'::jsonb,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_traffic_cameras_geom ON traffic_cameras USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS open_data_sync_runs (
    run_id TEXT PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    mode TEXT NOT NULL,
    datasets_updated JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb
);
"""

# Baseline verified City of Toronto RESCU cameras (replaced/augmented when CKAN sync runs)
_BASELINE_CAMERAS: list[dict[str, Any]] = [
    {"number": "8005", "name": "Yonge St / Eglinton Ave", "main_road": "Yonge St", "cross_road": "Eglinton Ave", "district": "Toronto and East York", "lon": -79.39836, "lat": 43.70678},
    {"number": "8018", "name": "Yonge St / Bloor St", "main_road": "Yonge St", "cross_road": "Bloor St", "district": "Toronto and East York", "lon": -79.38654, "lat": 43.67023},
    {"number": "8021", "name": "Yonge St / Dundas St", "main_road": "Yonge St", "cross_road": "Dundas St", "district": "Toronto and East York", "lon": -79.38025, "lat": 43.65611},
    {"number": "8023", "name": "Yonge St / Queen St", "main_road": "Yonge St", "cross_road": "Queen St", "district": "Toronto and East York", "lon": -79.37918, "lat": 43.65242},
    {"number": "8027", "name": "University Ave / Queen St", "main_road": "University Ave", "cross_road": "Queen St", "district": "Toronto and East York", "lon": -79.38641, "lat": 43.65047},
    {"number": "8031", "name": "Spadina Ave / Queen St W", "main_road": "Spadina Ave", "cross_road": "Queen St W", "district": "Toronto and East York", "lon": -79.39638, "lat": 43.64878},
    {"number": "8040", "name": "King St W / Bay St", "main_road": "King St W", "cross_road": "Bay St", "district": "Toronto and East York", "lon": -79.38033, "lat": 43.64852},
    {"number": "8045", "name": "Lake Shore Blvd W / Spadina Ave", "main_road": "Lake Shore Blvd W", "cross_road": "Spadina Ave", "district": "Toronto and East York", "lon": -79.39175, "lat": 43.63827},
    {"number": "8050", "name": "Lake Shore Blvd E / Jarvis St", "main_road": "Lake Shore Blvd E", "cross_road": "Jarvis St", "district": "Toronto and East York", "lon": -79.36932, "lat": 43.64351},
    {"number": "8061", "name": "Yonge St / Sheppard Ave", "main_road": "Yonge St", "cross_road": "Sheppard Ave", "district": "North York", "lon": -79.41095, "lat": 43.76152},
    {"number": "8069", "name": "Don Mills Rd / Eglinton Ave E", "main_road": "Don Mills Rd", "cross_road": "Eglinton Ave E", "district": "North York", "lon": -79.33891, "lat": 43.72094},
    {"number": "8075", "name": "Eglinton Ave W / Allen Rd", "main_road": "Eglinton Ave W", "cross_road": "Allen Rd", "district": "North York", "lon": -79.43571, "lat": 43.69918},
    {"number": "8084", "name": "Dufferin St / Bloor St W", "main_road": "Dufferin St", "cross_road": "Bloor St W", "district": "Toronto and East York", "lon": -79.43568, "lat": 43.66021},
    {"number": "8090", "name": "McCowan Rd / Ellesmere Rd", "main_road": "McCowan Rd", "cross_road": "Ellesmere Rd", "district": "Scarborough", "lon": -79.25165, "lat": 43.77456},
    {"number": "8097", "name": "Kipling Ave / Bloor St W", "main_road": "Kipling Ave", "cross_road": "Bloor St W", "district": "Etobicoke York", "lon": -79.53562, "lat": 43.64514},
]


def _safe_camera_image_url(number: str, raw_url: str | None = None) -> str:
    candidate = str(raw_url or "").strip()
    if candidate.startswith(ALLOWED_CAMERA_PREFIX):
        return candidate
    digits = "".join(ch for ch in str(number) if ch.isalnum()) or "8005"
    return f"{RESCU_IMAGE_BASE}loc{digits}.jpg"


def _upsert_camera_rows(conn: Any, rows: list[dict[str, Any]]) -> int:
    inserted = 0
    with conn.cursor() as cur:
        for r in rows:
            num = str(r["number"]).strip()
            cid = f"cam-{num}"
            lon = float(r["lon"])
            lat = float(r["lat"])
            x_m, y_m = TO_METRIC(lon, lat)
            image_url = _safe_camera_image_url(num, r.get("image_url"))
            cur.execute(
                """
                INSERT INTO traffic_cameras (
                    camera_id, number, name, main_road, cross_road, district,
                    image_url, direction_views, lon, lat, geom_2952, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s::jsonb, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 2952), NOW()
                )
                ON CONFLICT (camera_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    main_road = EXCLUDED.main_road,
                    cross_road = EXCLUDED.cross_road,
                    district = EXCLUDED.district,
                    image_url = EXCLUDED.image_url,
                    direction_views = EXCLUDED.direction_views,
                    lon = EXCLUDED.lon,
                    lat = EXCLUDED.lat,
                    geom_2952 = EXCLUDED.geom_2952,
                    updated_at = NOW()
                """,
                (
                    cid,
                    num,
                    str(r["name"]).strip(),
                    r.get("main_road"),
                    r.get("cross_road"),
                    r.get("district"),
                    image_url,
                    json.dumps(r.get("direction_views") or {}),
                    lon,
                    lat,
                    x_m,
                    y_m,
                ),
            )
            inserted += 1
    return inserted


def ensure_traffic_cameras_table(conn: Any) -> None:
    """Create `traffic_cameras` & `open_data_sync_runs` idempotently and seed baseline RESCU cameras if empty."""
    with conn.cursor() as cur:
        cur.execute(_DDL_SQL)
        cur.execute("SELECT COUNT(*)::int AS cnt FROM traffic_cameras")
        cnt = int(cur.fetchone()["cnt"])
    if cnt == 0:
        _upsert_camera_rows(conn, _BASELINE_CAMERAS)
    conn.commit()


def sync_traffic_cameras_from_ckan(dsn: str | None = None, timeout_s: float = 15.0) -> dict[str, Any]:
    """Fetch official City of Toronto Traffic Cameras GeoJSON/JSON from CKAN and upsert into PostGIS."""
    meta_resp = httpx.get(CKAN_TRAFFIC_CAMERAS_URL, timeout=timeout_s, follow_redirects=True)
    meta_resp.raise_for_status()
    pkg = meta_resp.json().get("result") or {}
    resources = pkg.get("resources") or []

    target_url: str | None = None
    for res in resources:
        fmt = str(res.get("format") or "").upper()
        rname = str(res.get("name") or "")
        url = str(res.get("url") or "")
        if fmt == "GEOJSON" and "4326" in f"{rname} {url}" and url:
            target_url = url
            break
    if not target_url:
        for fmt_pref in ("GEOJSON", "JSON"):
            for res in resources:
                fmt = str(res.get("format") or "").upper()
                url = str(res.get("url") or "")
                if fmt == fmt_pref and url:
                    target_url = url
                    break
            if target_url:
                break

    if not target_url:
        raise RuntimeError("No JSON/GeoJSON resource found in Toronto CKAN traffic-cameras package.")

    data_resp = httpx.get(target_url, timeout=timeout_s, follow_redirects=True)
    data_resp.raise_for_status()
    digest = hashlib.sha256(data_resp.content).hexdigest()
    payload = data_resp.json()

    parsed_rows: list[dict[str, Any]] = []
    for feat in payload.get("features") or []:
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates")
        if geom.get("type") == "MultiPoint" and isinstance(coords, list) and coords:
            coords = coords[0]
        if not isinstance(coords, list) or len(coords) < 2:
            continue
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (TypeError, ValueError):
            continue
        if not (-80.5 <= lon <= -78.5 and 43.2 <= lat <= 44.5):
            continue

        num = str(
            props.get("REC_ID")
            or props.get("Number")
            or props.get("NUMBER")
            or props.get("_id")
            or ""
        ).strip()
        if not num:
            continue

        main_road = str(props.get("MainRoad") or props.get("MAINROAD") or "").strip().title() or None
        cross_road = str(props.get("CrossRoad") or props.get("CROSSROAD") or "").strip().title() or None
        raw_name = props.get("Name") or props.get("NAME")
        if raw_name:
            name = str(raw_name).strip()
        elif main_road and cross_road:
            name = f"{main_road} / {cross_road}"
        else:
            name = main_road or cross_road or f"Camera {num}"

        directions: dict[str, str] = {}
        for k in (
            "D1", "D2", "D3", "D4",
            "Direction1", "Direction2", "Direction3", "Direction4",
            "DIRECTION1", "DIRECTION2", "DIRECTION3", "DIRECTION4",
        ):
            val = props.get(k)
            if val:
                directions[k] = str(val).strip()

        parsed_rows.append(
            {
                "number": num,
                "name": name,
                "main_road": main_road,
                "cross_road": cross_road,
                "district": props.get("District") or props.get("DISTRICT"),
                "image_url": _safe_camera_image_url(num, props.get("ImageUrl") or props.get("IMAGEURL")),
                "direction_views": directions,
                "lon": lon,
                "lat": lat,
            }
        )

    if not parsed_rows:
        raise RuntimeError("CKAN traffic-cameras payload returned 0 valid camera coordinates.")

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        if len(parsed_rows) >= 50:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM traffic_cameras")
        upserted = _upsert_camera_rows(conn, parsed_rows)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    content_sha256, source_crs, retrieved_at, quality_notes
                )
                VALUES (
                    'toronto-traffic-cameras',
                    'City of Toronto Transportation Services',
                    'RESCU Traffic Cameras (Live Snapshot Registry)',
                    %s,
                    'Open Government Licence - Toronto',
                    %s,
                    'EPSG:4326',
                    NOW(),
                    'Synced via CKAN traffic-cameras package.'
                )
                ON CONFLICT (dataset_id) DO UPDATE SET
                    source_url = EXCLUDED.source_url,
                    content_sha256 = EXCLUDED.content_sha256,
                    retrieved_at = NOW(),
                    quality_notes = EXCLUDED.quality_notes
                """,
                (target_url, digest),
            )
        conn.commit()

    return {
        "dataset": "traffic_cameras",
        "upserted": upserted,
        "sha256_prefix": digest[:16],
        "source_url": target_url,
    }


def _serialize_camera_row(r: dict[str, Any], distance_m: float | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "camera_id": str(r["camera_id"]),
        "number": str(r["number"]),
        "name": str(r["name"]),
        "main_road": r.get("main_road"),
        "cross_road": r.get("cross_road"),
        "district": r.get("district"),
        "image_url": str(r["image_url"]),
        "direction_views": dict(r.get("direction_views") or {}),
        "lon": round(float(r["lon"]), 6),
        "lat": round(float(r["lat"]), 6),
        "updated_at": r["updated_at"].isoformat() if r.get("updated_at") else None,
    }
    if distance_m is not None:
        out["distance_m"] = round(float(distance_m), 1)
    return out


def query_traffic_cameras(
    *,
    q: str | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    limit: int = 350,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Query Toronto RESCU traffic cameras from PostGIS."""
    clauses = ["TRUE"]
    params: list[Any] = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(name ILIKE %s OR main_road ILIKE %s OR cross_road ILIKE %s OR number ILIKE %s)")
        params.extend([like, like, like, like])
    if None not in (west, south, east, north):
        clauses.append("lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s")
        params.extend([float(west), float(east), float(south), float(north)])  # type: ignore[arg-type]

    where_sql = " AND ".join(clauses)
    safe_limit = max(1, min(600, int(limit)))

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS total FROM traffic_cameras")
            total = int(cur.fetchone()["total"])
            cur.execute(
                f"""
                SELECT camera_id, number, name, main_road, cross_road, district,
                       image_url, direction_views, lon, lat, updated_at
                FROM traffic_cameras
                WHERE {where_sql}
                ORDER BY name ASC
                LIMIT %s
                """,
                [*params, safe_limit],
            )
            db_rows = cur.fetchall()

    rows = [_serialize_camera_row(r) for r in db_rows]
    features = [
        {
            "type": "Feature",
            "id": r["camera_id"],
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": r,
        }
        for r in rows
    ]
    return {
        "total": total,
        "returned": len(rows),
        "rows": rows,
        "features": {
            "type": "FeatureCollection",
            "returned": len(features),
            "features": features,
        },
    }


def get_nearest_traffic_cameras(
    lon: float,
    lat: float,
    *,
    radius_m: float = 1500.0,
    limit: int = 3,
    dsn: str | None = None,
) -> list[dict[str, Any]]:
    """Return nearest official RESCU traffic cameras within `radius_m` of `(lon, lat)`."""
    x_m, y_m = TO_METRIC(lon, lat)
    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT camera_id, number, name, main_road, cross_road, district,
                       image_url, direction_views, lon, lat, updated_at,
                       ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::float AS dist_m
                FROM traffic_cameras
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), %s)
                ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952) ASC
                LIMIT %s
                """,
                (x_m, y_m, x_m, y_m, float(radius_m), x_m, y_m, max(1, min(10, int(limit)))),
            )
            rows = cur.fetchall()
    return [_serialize_camera_row(r, distance_m=float(r["dist_m"])) for r in rows]


def fetch_camera_snapshot_bytes(
    camera_id: str,
    *,
    dsn: str | None = None,
    timeout_s: float = 6.0,
) -> tuple[bytes, str]:
    """Fetch live JPEG snapshot for a verified PostGIS camera ID with 20s TTL cache."""
    now = time.monotonic()
    cached = _IMAGE_CACHE.get(camera_id)
    if cached and (now - cached[0]) <= _IMAGE_CACHE_TTL_SEC:
        return cached[1], cached[2]

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT image_url FROM traffic_cameras WHERE camera_id = %s", (camera_id,))
            row = cur.fetchone()
    if not row:
        raise KeyError(f"Traffic camera '{camera_id}' not found.")

    url = str(row["image_url"]).strip()
    if not url.startswith(ALLOWED_CAMERA_PREFIX):
        raise ValueError(f"Blocked untrusted camera image URL for '{camera_id}'.")

    resp = httpx.get(url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip() or "image/jpeg"
    _IMAGE_CACHE[camera_id] = (now, resp.content, ctype)
    return resp.content, ctype
