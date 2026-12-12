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
import csv
import hashlib
import io
import json
import uuid
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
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
from world_engine.ingest.load_planning_overlays import sync_planning_overlays_from_ckan
from world_engine.ingest.load_property_boundaries import sync_property_boundaries_from_ckan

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


def _parse_iso_date(val: Any) -> date | None:
    s = str(val or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def sync_planning_applications_live(*, dsn: str | None = None, limit_rows: int = 2000) -> dict[str, Any]:
    """Incrementally upsert newest Toronto AIC development applications from CKAN datastore."""
    pkg_url = CKAN_PACKAGES["development_applications"]
    pkg = httpx.get(pkg_url, timeout=15.0, follow_redirects=True).json().get("result") or {}
    resources = pkg.get("resources") or []
    ds_res = next((r for r in resources if r.get("datastore_active")), None)
    if not ds_res:
        return _sync_ckan_package_metadata("development-applications", "toronto-aic-applications", "Development Applications (AIC)", dsn=dsn)

    rid = str(ds_res["id"])
    ds_resp = httpx.get(
        f"https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/datastore_search?resource_id={rid}&limit={limit_rows}&sort=_id%20desc",
        timeout=25.0,
        follow_redirects=True,
    )
    ds_resp.raise_for_status()
    records = (ds_resp.json().get("result") or {}).get("records") or []
    rows_to_upsert: list[tuple[Any, ...]] = []
    for r in records:
        app_num = str(r.get("APPLICATION_NUMBER") or r.get("REFERENCE_FILE#") or "").strip()
        if not app_num:
            continue
        geom_raw = r.get("geometry")
        lon = r.get("LONGITUDE") or r.get("LON")
        lat = r.get("LATITUDE") or r.get("LAT")
        if geom_raw and isinstance(geom_raw, dict):
            coords = geom_raw.get("coordinates")
            if isinstance(coords, list) and len(coords) >= 2:
                lon, lat = coords[0], coords[1]
        try:
            lon_f = float(lon)
            lat_f = float(lat)
        except (TypeError, ValueError):
            continue
        app_id = str(r.get("_id") or app_num)
        street_num = str(r.get("STREET_NUM") or "").strip()
        street_name = str(r.get("STREET_NAME") or "").strip()
        addr = str(r.get("ADDRESS") or f"{street_num} {street_name}".strip() or app_num)
        rows_to_upsert.append(
            (
                app_id,
                "toronto-aic-applications",
                app_num,
                str(r.get("APPLICATION_TYPE") or "").strip() or None,
                str(r.get("STATUS") or "Under Review").strip(),
                _parse_iso_date(r.get("DATE_SUBMITTED")),
                addr,
                str(r.get("WARD_NAME") or "").strip() or None,
                str(r.get("DESCRIPTION") or "").strip()[:800] or None,
                str(r.get("APPLICATION_URL") or "").strip() or None,
                lon_f,
                lat_f,
                lon_f,
                lat_f,
            )
        )

    upserted = 0
    if rows_to_upsert:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO planning_applications (
                        application_id, dataset_id, application_num, application_type, status,
                        date_submitted, address, ward_name, description, application_url, lon, lat, geom_2952
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                    )
                    ON CONFLICT (application_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        description = COALESCE(EXCLUDED.description, planning_applications.description),
                        application_url = COALESCE(EXCLUDED.application_url, planning_applications.application_url)
                    """,
                    rows_to_upsert,
                )
                cur.execute(
                    """
                    UPDATE datasets SET retrieved_at = NOW(), quality_notes = %s
                    WHERE dataset_id = 'toronto-aic-applications'
                    """,
                    (f"Incremental CKAN upsert ({len(rows_to_upsert):,} rows checked)",),
                )
            conn.commit()
        upserted = len(rows_to_upsert)

    return {"dataset": "toronto-aic-applications", "mode": "full_upsert", "upserted": upserted}


def sync_building_permits_live(*, dsn: str | None = None, limit_rows: int = 2000) -> dict[str, Any]:
    """Incrementally upsert active Toronto Building Permits via CKAN CSV + address_points geocoding."""
    pkg_url = CKAN_PACKAGES["building_permits"]
    pkg = httpx.get(pkg_url, timeout=15.0, follow_redirects=True).json().get("result") or {}
    resources = pkg.get("resources") or []
    csv_res = next(
        (r for r in resources if "CSV" in str(r.get("format") or "").upper() and r.get("url")),
        None,
    )
    if not csv_res:
        return _sync_ckan_package_metadata("building-permits-active-permits", "toronto-building-permits-active", "Active Building Permits", dsn=dsn)

    resp = httpx.get(str(csv_res["url"]), timeout=35.0, follow_redirects=True)
    resp.raise_for_status()
    rows_to_upsert: list[tuple[Any, ...]] = []
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT address_point_id, lon::float AS lon, lat::float AS lat, full_address FROM address_points")
            by_geo = {str(r["address_point_id"]): (float(r["lon"]), float(r["lat"]), str(r["full_address"])) for r in cur.fetchall()}

        reader = csv.DictReader(io.StringIO(resp.text))
        for rec in reader:
            pnum = str(rec.get("PERMIT_NUM") or "").strip()
            gid = str(rec.get("GEO_ID") or "").strip()
            hit = by_geo.get(gid)
            if not pnum or not hit:
                continue
            lon_f, lat_f, full_addr = hit
            ptype = str(rec.get("PERMIT_TYPE") or "Building Permit").strip()
            work = str(rec.get("WORK") or "").strip()
            gd = any(k in f"{ptype} {work}".upper() for k in ("NEW BUILDING", "DEMOLITION", "EXCAVATION", "SHORING", "FOUNDATION"))
            try:
                cost = float(rec["EST_CONST_COST"]) if rec.get("EST_CONST_COST") else None
            except ValueError:
                cost = None
            try:
                units_c = int(float(rec.get("DWELLING_UNITS_CREATED") or 0))
            except ValueError:
                units_c = 0
            try:
                units_l = int(float(rec.get("DWELLING_UNITS_LOST") or 0))
            except ValueError:
                units_l = 0
            rows_to_upsert.append(
                (
                    f"perm-{pnum}",
                    "toronto-building-permits-active",
                    pnum,
                    ptype,
                    str(rec.get("STRUCTURE_TYPE") or "").strip() or None,
                    work or None,
                    str(rec.get("STATUS") or "Active").strip(),
                    _parse_iso_date(rec.get("APPLICATION_DATE")),
                    _parse_iso_date(rec.get("ISSUED_DATE")),
                    full_addr,
                    str(rec.get("POSTAL") or "").strip() or None,
                    gid,
                    str(rec.get("DESCRIPTION") or "").strip()[:600] or None,
                    str(rec.get("BUILDER_NAME") or "").strip() or None,
                    units_c,
                    units_l,
                    cost,
                    gd,
                    lon_f,
                    lat_f,
                    lon_f,
                    lat_f,
                )
            )
            if len(rows_to_upsert) >= limit_rows:
                break

        if rows_to_upsert:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO citywide_building_permits (
                        permit_id, dataset_id, permit_num, permit_type, structure_type, work_type, status,
                        application_date, issued_date, address, postal, geo_id, description, builder_name,
                        dwelling_units_created, dwelling_units_lost, est_const_cost, ground_disturbance_flag,
                        lon, lat, geom_2952
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                    )
                    ON CONFLICT (permit_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        issued_date = COALESCE(EXCLUDED.issued_date, citywide_building_permits.issued_date),
                        est_const_cost = COALESCE(EXCLUDED.est_const_cost, citywide_building_permits.est_const_cost)
                    """,
                    rows_to_upsert,
                )
                cur.execute(
                    """
                    UPDATE datasets SET retrieved_at = NOW(), quality_notes = %s
                    WHERE dataset_id = 'toronto-building-permits-active'
                    """,
                    (f"Incremental CKAN CSV upsert ({len(rows_to_upsert):,} rows checked)",),
                )
            conn.commit()
    return {"dataset": "toronto-building-permits-active", "mode": "full_upsert", "upserted": len(rows_to_upsert)}


def apply_live_open_data_sync(
    datasets: list[str] | None = None,
    dsn: str | None = None,
    *,
    full_upsert: bool = False,
) -> dict[str, Any]:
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
            results["applications"] = (
                sync_planning_applications_live(dsn=dsn)
                if full_upsert
                else _sync_ckan_package_metadata(
                    "development-applications",
                    "toronto-aic-applications",
                    "Development Applications (AIC)",
                    dsn=dsn,
                )
            )
            updated.append("applications")
        except Exception as exc:  # noqa: BLE001
            errors["applications"] = str(exc)

    if "permits" in selected:
        try:
            results["permits"] = (
                sync_building_permits_live(dsn=dsn)
                if full_upsert
                else _sync_ckan_package_metadata(
                    "building-permits-active-permits",
                    "toronto-building-permits-active",
                    "Active Building Permits",
                    dsn=dsn,
                )
            )
            updated.append("permits")
        except Exception as exc:  # noqa: BLE001
            errors["permits"] = str(exc)

    if "overlays" in selected:
        try:
            results["overlays"] = sync_planning_overlays_from_ckan(dsn=dsn)
            updated.append("overlays")
        except Exception as exc:  # noqa: BLE001
            errors["overlays"] = str(exc)

    if "parcels" in selected:
        try:
            results["parcels"] = sync_property_boundaries_from_ckan(dsn=dsn)
            updated.append("parcels")
        except Exception as exc:  # noqa: BLE001
            errors["parcels"] = str(exc)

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
        help="Comma-separated datasets for --apply (roads,cameras,applications,permits,overlays,parcels,metadata).",
    )
    parser.add_argument("--full-upsert", action="store_true", help="Perform incremental row-level upserts for applications/permits.")
    parser.add_argument("--include-parcels", action="store_true", help="Include 498k Property Boundaries shapefile sync during --apply.")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output.")
    args = parser.parse_args(argv)

    if args.apply:
        ds_list = [s.strip() for s in str(args.datasets).split(",") if s.strip()]
        if args.include_parcels and "parcels" not in ds_list:
            ds_list.append("parcels")
        report = apply_live_open_data_sync(
            ds_list,
            full_upsert=bool(args.full_upsert),
        )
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
