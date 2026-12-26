"""Serverless Civic Scheduled Sync Helpers (Zero Heavy Geo Dependencies).

Runs inside Vercel Serverless Functions (api/sync_civic.py) using only pure
httpx + psycopg + PostGIS SQL (ST_Transform) so Neon Postgres stays current:
  - Ontario Health Emergency Department wait times (16 Toronto EDs + Ontario Benchmark)
  - City of Toronto Traffic Cameras CKAN feed

Includes idempotent execution tracking via `open_data_sync_runs`.
Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

import httpx

from world_engine.core.er_wait_times import sync_ontario_er_wait_times
from world_engine.db import get_connection

CKAN_TRAFFIC_CAMERAS_URL = (
    "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=traffic-cameras"
)
RESCU_IMAGE_BASE = "https://opendata.toronto.ca/transportation/tmc/rescucameraimages/CameraImages/"
ALLOWED_CAMERA_PREFIX = "https://opendata.toronto.ca/transportation/tmc/rescucameraimages/"


def _safe_camera_image_url(number: str, raw_url: str | None = None) -> str:
    candidate = str(raw_url or "").strip()
    if candidate.startswith(ALLOWED_CAMERA_PREFIX):
        return candidate
    digits = "".join(ch for ch in str(number) if ch.isalnum()) or "8005"
    return f"{RESCU_IMAGE_BASE}loc{digits}.jpg"


def sync_traffic_cameras_serverless(
    dsn: str | None = None,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Fetch official City of Toronto Traffic Cameras from CKAN and upsert via PostGIS ST_Transform."""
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

    parsed_rows: list[tuple[Any, ...]] = []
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
            (
                f"cam-{num}",
                num,
                name,
                main_road,
                cross_road,
                props.get("District") or props.get("DISTRICT"),
                _safe_camera_image_url(num, props.get("ImageUrl") or props.get("IMAGEURL")),
                json.dumps(directions),
                lon,
                lat,
                lon,
                lat,
            )
        )

    if not parsed_rows:
        raise RuntimeError("CKAN traffic-cameras payload returned 0 valid camera coordinates.")

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if len(parsed_rows) >= 50:
                cur.execute("DELETE FROM traffic_cameras")
            cur.executemany(
                """
                INSERT INTO traffic_cameras (
                    camera_id, number, name, main_road, cross_road, district,
                    image_url, direction_views, lon, lat, geom_2952, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s::jsonb, %s, %s,
                    ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952),
                    NOW()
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
                parsed_rows,
            )
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    content_sha256, source_crs, retrieved_at, quality_notes
                )
                VALUES (
                    'toronto-traffic-cameras',
                    'City of Toronto Open Data',
                    'Traffic Cameras List (RESCU)',
                    %s,
                    'Open Government Licence - Toronto',
                    %s,
                    'EPSG:4326',
                    NOW(),
                    %s
                )
                ON CONFLICT (dataset_id) DO UPDATE SET
                    source_url = EXCLUDED.source_url,
                    content_sha256 = EXCLUDED.content_sha256,
                    retrieved_at = NOW(),
                    quality_notes = EXCLUDED.quality_notes
                """,
                (
                    target_url,
                    digest,
                    f"Synced {len(parsed_rows)} live traffic camera nodes from Toronto Open Data CKAN",
                ),
            )
        conn.commit()

    return {
        "dataset": "toronto-traffic-cameras",
        "upserted": len(parsed_rows),
        "source_url": target_url,
        "sha256_prefix": digest[:16],
    }


def run_serverless_civic_sync(
    *,
    execution_id: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Run idempotent scheduled civic data sync into Neon / PostGIS."""
    clean_exec = re_sanitize_exec_id(execution_id) if execution_id else None
    run_id = f"vercel-sched-{clean_exec[:36]}" if clean_exec else f"vercel-sched-{uuid.uuid4().hex[:12]}"

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            if clean_exec:
                cur.execute(
                    "SELECT run_id, finished_at FROM open_data_sync_runs WHERE run_id = %s",
                    (run_id,),
                )
                existing = cur.fetchone()
                if existing and existing.get("finished_at") is not None:
                    return {
                        "status": "skipped_duplicate",
                        "run_id": run_id,
                        "datasets_updated": [],
                        "results": {},
                        "errors": {},
                    }
            cur.execute(
                """
                INSERT INTO open_data_sync_runs (run_id, started_at, mode, datasets_updated, summary_json)
                VALUES (%s, NOW(), 'vercel_schedule', '[]'::jsonb, '{}'::jsonb)
                ON CONFLICT (run_id) DO UPDATE SET started_at = NOW()
                """,
                (run_id,),
            )
        conn.commit()

    results: dict[str, Any] = {}
    errors: dict[str, str] = {}
    updated: list[str] = []

    try:
        results["ontario_er_wait_times"] = sync_ontario_er_wait_times(dsn=dsn)
        updated.append("ontario-health-ed-wait-times")
    except Exception as exc:  # noqa: BLE001
        errors["ontario_er_wait_times"] = str(exc)[:300]

    try:
        results["traffic_cameras"] = sync_traffic_cameras_serverless(dsn=dsn)
        updated.append("toronto-traffic-cameras")
    except Exception as exc:  # noqa: BLE001
        errors["traffic_cameras"] = str(exc)[:300]

    status = "ok" if not errors else ("partial" if updated else "error")

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE open_data_sync_runs
                SET finished_at = NOW(),
                    datasets_updated = %s::jsonb,
                    summary_json = %s::jsonb
                WHERE run_id = %s
                """,
                (
                    json.dumps(updated),
                    json.dumps({"status": status, "results": results, "errors": errors}),
                    run_id,
                ),
            )
        conn.commit()

    return {
        "status": status,
        "run_id": run_id,
        "datasets_updated": updated,
        "results": results,
        "errors": errors,
    }


def re_sanitize_exec_id(raw: str) -> str:
    return "".join(ch for ch in str(raw) if ch.isalnum() or ch in ("-", "_")) or uuid.uuid4().hex[:12]
