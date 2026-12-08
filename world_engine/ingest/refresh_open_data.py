"""Open Data Freshness Auditor & Idempotent Live Sync CLI.

Usage:
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only --json
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-ckan
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --apply --datasets roads,cameras

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import shape

from world_engine.config import DATA_DIR
from world_engine.core.civic_workbench import (
    get_dataset_freshness,
    load_citywide_road_restrictions_cached,
)
from world_engine.core.traffic_cameras import (
    ensure_traffic_cameras_table,
    sync_traffic_cameras_from_ckan,
)
from world_engine.db import get_connection

CKAN_PACKAGES: dict[str, str] = {
    "development_applications": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=development-applications",
    "building_permits": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=building-permits-active-permits",
    "neighbourhoods": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=neighbourhoods",
    "road_restrictions": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=road-restrictions",
    "traffic_cameras": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=traffic-cameras",
}

ROAD_RESTRICTIONS_XML_URL = (
    "https://secure.toronto.ca/opendata/cart/road_restrictions/v3?format=xml&stream=n"
)


def _file_sha256_prefix(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def sync_road_restrictions_live(*, timeout_s: float = 15.0) -> dict[str, Any]:
    """Download official City of Toronto Road Restrictions XML v3 and refresh data/roads/latest.json."""
    resp = httpx.get(ROAD_RESTRICTIONS_XML_URL, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    payload = resp.content
    digest = hashlib.sha256(payload).hexdigest()
    root = ET.fromstring(payload)

    features: list[dict[str, Any]] = []
    for item in root:
        row = {e.tag: (e.text or "") for e in item}
        rid = row.pop("Id", "")
        if not rid:
            continue
        try:
            lon = float(row.get("Longitude", ""))
            lat = float(row.get("Latitude", ""))
        except ValueError:
            continue
        geom: dict[str, Any] = {"type": "Point", "coordinates": [lon, lat]}
        try:
            coords = json.loads("[" + row.get("GeoPolyline", "") + "]")
            if len(coords) >= 2 and shape({"type": "LineString", "coordinates": coords}).is_valid:
                geom = {"type": "LineString", "coordinates": coords}
        except Exception:
            pass
        features.append({"type": "Feature", "id": rid, "geometry": geom, "properties": {**row, "ID": rid}})

    if not features:
        raise RuntimeError("Road Restrictions XML v3 returned 0 valid features.")

    now_iso = datetime.now(timezone.utc).isoformat()
    bundle = {
        "type": "FeatureCollection",
        "features": features,
        "receipt": {
            "name": "Road Restrictions",
            "page": "https://open.toronto.ca/dataset/road-restrictions/",
            "url": ROAD_RESTRICTIONS_XML_URL,
            "checked_at": now_iso,
            "retrieved_at": now_iso,
            "status": "available",
            "sha256": digest,
            "transport": "Official XML v3 live sync",
            "records_out": len(features),
        },
    }
    roads_dir = DATA_DIR / "roads"
    roads_dir.mkdir(parents=True, exist_ok=True)
    latest_path = roads_dir / "latest.json"
    latest_path.write_text(json.dumps(bundle), encoding="utf-8")
    load_citywide_road_restrictions_cached.cache_clear()

    return {
        "dataset": "roads",
        "records": len(features),
        "sha256_prefix": digest[:16],
        "retrieved_at": now_iso,
    }


def _sync_ckan_package_metadata(package_id: str, dataset_id: str, title: str, dsn: str | None = None) -> dict[str, Any]:
    """Query Toronto Open Data CKAN package metadata and update dataset provenance timestamps."""
    url = f"https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id={package_id}"
    resp = httpx.get(url, timeout=12.0, follow_redirects=True)
    resp.raise_for_status()
    pkg = resp.json().get("result") or {}
    modified = pkg.get("metadata_modified")
    last_refreshed = pkg.get("last_refreshed")
    resources = pkg.get("resources") or []
    primary_url = str(resources[0].get("url")) if resources and resources[0].get("url") else url

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    content_sha256, source_crs, retrieved_at, quality_notes
                )
                VALUES (
                    %s, 'City of Toronto Open Data', %s, %s, 'Open Government Licence - Toronto',
                    %s, 'EPSG:4326', NOW(), %s
                )
                ON CONFLICT (dataset_id) DO UPDATE SET
                    source_url = EXCLUDED.source_url,
                    retrieved_at = NOW(),
                    quality_notes = EXCLUDED.quality_notes
                """,
                (
                    dataset_id,
                    title,
                    primary_url,
                    hashlib.sha256(primary_url.encode("utf-8")).hexdigest(),
                    f"CKAN metadata_modified={modified}, last_refreshed={last_refreshed}",
                ),
            )
        conn.commit()

    return {
        "dataset": dataset_id,
        "metadata_modified": modified,
        "last_refreshed": last_refreshed,
        "primary_url": primary_url,
    }


def apply_live_open_data_sync(datasets: list[str] | None = None, dsn: str | None = None) -> dict[str, Any]:
    """Run idempotent live sync for selected City of Toronto Open Data datasets and record receipt."""
    selected = [d.strip().lower() for d in (datasets or ["roads", "cameras"]) if d.strip()]
    run_id = f"sync_{uuid.uuid4().hex[:10]}"
    results: dict[str, Any] = {}
    errors: dict[str, str] = {}
    updated: list[str] = []

    if "cameras" in selected:
        try:
            results["cameras"] = sync_traffic_cameras_from_ckan(dsn=dsn)
            updated.append("cameras")
        except Exception as exc:  # noqa: BLE001
            errors["cameras"] = str(exc)

    if "roads" in selected:
        try:
            results["roads"] = sync_road_restrictions_live()
            updated.append("roads")
        except Exception as exc:  # noqa: BLE001
            errors["roads"] = str(exc)

    if "applications" in selected:
        try:
            results["applications"] = _sync_ckan_package_metadata(
                "development-applications",
                "toronto-aic-applications",
                "Development Applications (AIC)",
                dsn=dsn,
            )
            updated.append("applications")
        except Exception as exc:  # noqa: BLE001
            errors["applications"] = str(exc)

    if "permits" in selected:
        try:
            results["permits"] = _sync_ckan_package_metadata(
                "building-permits-active-permits",
                "toronto-building-permits-active",
                "Active Building Permits",
                dsn=dsn,
            )
            updated.append("permits")
        except Exception as exc:  # noqa: BLE001
            errors["permits"] = str(exc)

    if "metadata" in selected:
        results["metadata"] = run_freshness_audit(check_ckan=True)["upstream_ckan"]
        updated.append("metadata")

    with get_connection(dsn) as conn:
        ensure_traffic_cameras_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO open_data_sync_runs (run_id, finished_at, mode, datasets_updated, summary_json)
                VALUES (%s, NOW(), 'apply', %s::jsonb, %s::jsonb)
                """,
                (run_id, json.dumps(updated), json.dumps({"results": results, "errors": errors})),
            )
        conn.commit()

    return {
        "status": "ok" if not errors else "partial",
        "run_id": run_id,
        "datasets_requested": selected,
        "datasets_updated": updated,
        "results": results,
        "errors": errors,
    }


def run_freshness_audit(*, check_ckan: bool = False, timeout_s: float = 8.0) -> dict[str, Any]:
    """Audit local PostGIS & snapshot freshness and optionally check upstream Toronto CKAN metadata."""
    freshness = get_dataset_freshness()
    local_files = {
        "roads_latest_json": {
            "exists": (DATA_DIR / "roads" / "latest.json").exists(),
            "sha256_prefix": _file_sha256_prefix(DATA_DIR / "roads" / "latest.json"),
        },
        "buildings_duckdb": {
            "exists": (DATA_DIR / "buildings.duckdb").exists(),
            "size_mb": round((DATA_DIR / "buildings.duckdb").stat().st_size / (1024 * 1024), 2)
            if (DATA_DIR / "buildings.duckdb").exists()
            else 0.0,
        },
    }

    upstream: dict[str, Any] = {}
    if check_ckan:
        for key, url in CKAN_PACKAGES.items():
            try:
                resp = httpx.get(url, timeout=timeout_s)
                resp.raise_for_status()
                pkg = resp.json().get("result") or {}
                upstream[key] = {
                    "ok": True,
                    "metadata_modified": pkg.get("metadata_modified"),
                    "last_refreshed": pkg.get("last_refreshed"),
                }
            except Exception as exc:  # noqa: BLE001
                upstream[key] = {"ok": False, "error": str(exc)}

    return {
        "status": "ok",
        "summary_as_of": freshness["summary_as_of"],
        "official_datasets": freshness["official_datasets"],
        "synthetic_layers": freshness["synthetic_layers"],
        "local_files": local_files,
        "upstream_ckan": upstream,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit or sync City of Toronto Open Data for ASTER Civic Twin.")
    parser.add_argument("--check-only", action="store_true", help="Audit local PostGIS and snapshot dates (default).")
    parser.add_argument("--check-ckan", action="store_true", help="Query Toronto Open Data CKAN package metadata.")
    parser.add_argument("--apply", action="store_true", help="Download and apply live updates into PostGIS/snapshots.")
    parser.add_argument(
        "--datasets",
        default="roads,cameras",
        help="Comma-separated datasets for --apply (roads,cameras,metadata).",
    )
    parser.add_argument("--json", action="store_true", help="Print structured JSON output.")
    args = parser.parse_args(argv)

    if args.apply:
        report = apply_live_open_data_sync([s.strip() for s in str(args.datasets).split(",") if s.strip()])
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"Sync run {report['run_id']} ({report['status']}): updated {report['datasets_updated']}")
            if report["errors"]:
                print(f"  Errors: {report['errors']}")
        return 0

    report = run_freshness_audit(check_ckan=args.check_ckan)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"ASTER Civic Twin Open Data Audit (as of {report['summary_as_of']})")
        for ds in report["official_datasets"]:
            print(f"  - [Official] {ds['title']}: {ds['record_count']:,} records · as of {ds['as_of']}")
        for ds in report["synthetic_layers"]:
            print(f"  - [Simulated] {ds['title']}: {ds['as_of']}")
        if report["upstream_ckan"]:
            print("Upstream CKAN check:")
            for k, v in report["upstream_ckan"].items():
                print(f"  - {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
