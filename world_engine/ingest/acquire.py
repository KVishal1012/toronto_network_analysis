"""Acquire Toronto Open Data packages with SHA-256 and publisher licence evidence.

Reuses verified local ASTER archives where present (3D Massing 2025, TCL v2,
Neighbourhoods, Addresses) and acquires missing commercial-core datasets
(Active Building Permits, Waterbodies, and 3D Massing historical catalogue).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from world_engine.config import DATA_DIR, WORLD_SOURCE_DIR

CATALOG_BASE = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id="
ALLOWED_HOSTS = (
    "https://ckan0.cf.opendata.inter.prod-toronto.ca/",
    "https://open.toronto.ca/",
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def download_verified(url: str, directory: Path) -> tuple[Path, str]:
    """Download an official HTTPS resource into a content-addressed file."""
    if not url.startswith(ALLOWED_HOSTS):
        raise ValueError(f"Refusing non-allowlisted source host: {url}")
    directory.mkdir(parents=True, exist_ok=True)
    tmp = directory / "download.tmp"
    subprocess.run(
        [
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--max-time",
            "300",
            "--retry",
            "2",
            url,
            "--output",
            str(tmp),
        ],
        check=True,
    )
    digest = sha256_file(tmp)
    target = directory / digest
    tmp.replace(target)
    return target, digest


def fetch_ckan_package_and_licence(slug: str, directory: Path) -> tuple[dict[str, Any], str, str]:
    """Fetch CKAN package JSON + portal licence webpage HTML and verify OGL-Toronto."""
    meta_path, meta_hash = download_verified(CATALOG_BASE + slug, directory)
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    if not payload.get("success"):
        raise ValueError(f"CKAN package lookup failed for {slug}")
    page_url = f"https://open.toronto.ca/dataset/{slug}/"
    lic_path, lic_hash = download_verified(page_url, directory)
    html = lic_path.read_text(encoding="utf-8", errors="replace")
    if "Open Government Licence" not in html:
        raise ValueError(f"Expected Open Government Licence evidence on {page_url}")
    return payload["result"], meta_hash, lic_hash


def pick_best_resource(resources: list[dict[str, Any]], preferred_formats: tuple[str, ...]) -> dict[str, Any]:
    """Pick the best matching resource preferring 4326 GeoJSON, then CSV/JSON."""
    for fmt in preferred_formats:
        # Prefer explicit 4326 GeoJSON when format is geojson
        if fmt.lower() == "geojson":
            for r in resources:
                name = str(r.get("name", "")).lower()
                rfmt = str(r.get("format", "")).lower()
                if rfmt == "geojson" and "4326" in name:
                    return r
        for r in resources:
            rfmt = str(r.get("format", "")).lower()
            if rfmt == fmt.lower():
                return r
    raise ValueError(
        f"No resource matching formats {preferred_formats}; available: "
        f"{[(r.get('name'), r.get('format')) for r in resources]}"
    )


def link_existing_local_sources() -> dict[str, dict[str, Any]]:
    """Reference already-verified local Toronto Open Data archives without duplicating bytes."""
    linked: dict[str, dict[str, Any]] = {}

    buildings_manifest_path = DATA_DIR / "buildings-manifest.json"
    buildings_db_path = DATA_DIR / "buildings.duckdb"
    if buildings_manifest_path.exists() and buildings_db_path.exists():
        bm = json.loads(buildings_manifest_path.read_text(encoding="utf-8"))
        linked["buildings_3d_2025"] = {
            "dataset_id": "toronto-3d-massing-2025",
            "provider": bm.get("publisher", "City of Toronto / City Planning"),
            "title": bm.get("name", "Toronto 3D Massing 2025"),
            "source_url": bm.get("url"),
            "page": bm.get("page"),
            "license": bm.get("licence", "Open Government Licence – Toronto"),
            "licence_evidence_sha256": None,
            "content_sha256": bm["sha256"],
            "source_crs": bm.get("source_crs", "EPSG:3857"),
            "storage_crs": bm.get("storage_crs", "EPSG:4326"),
            "retrieved_at": bm.get("retrieved_at"),
            "local_path": str(buildings_db_path),
            "storage_kind": "duckdb",
            "quality_notes": bm.get("limitation"),
        }

    planning_acq_path = DATA_DIR / "planning-source" / "acquisition.json"
    if planning_acq_path.exists():
        pa = json.loads(planning_acq_path.read_text(encoding="utf-8"))
        sources = pa.get("sources", {})
        for local_key, ds_id in (
            ("streets", "toronto-centreline-v2"),
            ("neighbourhoods", "toronto-neighbourhoods"),
            ("addresses", "toronto-address-points"),
        ):
            if local_key in sources:
                s = sources[local_key]
                file_path = DATA_DIR / "planning-source" / s["path"]
                if file_path.exists():
                    linked[local_key] = {
                        "dataset_id": ds_id,
                        "provider": s.get("publisher", "City of Toronto"),
                        "title": s["name"],
                        "source_url": s["url"],
                        "page": s["page"],
                        "license": s.get("licence", "Open Government Licence – Toronto"),
                        "licence_evidence_sha256": s.get("licence_evidence_sha256"),
                        "metadata_sha256": s.get("metadata_sha256"),
                        "content_sha256": s["sha256"],
                        "source_crs": "EPSG:4326",
                        "retrieved_at": s.get("retrieved_at"),
                        "source_modified_at": s.get("source_modified_at"),
                        "local_path": str(file_path),
                        "storage_kind": "geojson",
                        "quality_notes": s.get("licence_basis"),
                    }
    return linked


def acquire_world_sources(fetch_remote: bool = True) -> dict[str, Any]:
    """Build or refresh data/world-source/acquisition.json with immutable receipts."""
    WORLD_SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    receipts: dict[str, Any] = {
        "acquired_at": utc_now_iso(),
        "sources": link_existing_local_sources(),
        "massing_catalogue_vintages": [],
        "warnings": [],
    }

    if not fetch_remote:
        out = WORLD_SOURCE_DIR / "acquisition.json"
        out.write_text(json.dumps(receipts, indent=2), encoding="utf-8")
        return receipts

    # 1. Active Building Permits (OGL-Toronto)
    try:
        slug = "building-permits-active-permits"
        logging.info("Acquiring CKAN package: %s", slug)
        pkg, meta_hash, lic_hash = fetch_ckan_package_and_licence(slug, WORLD_SOURCE_DIR)
        res = pick_best_resource(pkg.get("resources", []), ("geojson", "csv", "json"))
        data_path, data_hash = download_verified(res["url"], WORLD_SOURCE_DIR)
        receipts["sources"]["active_permits"] = {
            "dataset_id": "toronto-building-permits-active",
            "provider": "City of Toronto",
            "title": res.get("name") or "Building Permits - Active Permits",
            "source_url": res["url"],
            "page": f"https://open.toronto.ca/dataset/{slug}/",
            "resource_id": res["id"],
            "format": str(res.get("format", "")).lower(),
            "license": "Open Government Licence – Toronto",
            "api_licence": pkg.get("license_title"),
            "licence_evidence_sha256": lic_hash,
            "metadata_sha256": meta_hash,
            "content_sha256": data_hash,
            "source_crs": "tabular_or_4326",
            "retrieved_at": utc_now_iso(),
            "source_modified_at": res.get("last_modified") or res.get("datastore_cache_last_update"),
            "local_path": str(data_path),
            "storage_kind": str(res.get("format", "csv")).lower(),
            "quality_notes": "Administrative permit record only; does not confirm physical excavation or utility locate status.",
        }
    except Exception as exc:
        logging.warning("Active permits acquisition failed: %s", exc)
        receipts["warnings"].append(f"active_permits: {exc}")

    # 2. Topographic Mapping — Waterbodies / Rivers (OGL-Toronto)
    for slug in ("topographic-mapping-waterbodies-rivers", "topographic-mapping-watercourses"):
        try:
            logging.info("Acquiring CKAN package: %s", slug)
            pkg, meta_hash, lic_hash = fetch_ckan_package_and_licence(slug, WORLD_SOURCE_DIR)
            res = pick_best_resource(pkg.get("resources", []), ("geojson", "shp", "zip"))
            data_path, data_hash = download_verified(res["url"], WORLD_SOURCE_DIR)
            receipts["sources"]["waterbodies"] = {
                "dataset_id": "toronto-waterbodies-rivers",
                "provider": "City of Toronto",
                "title": res.get("name") or "Topographic Mapping - Waterbodies/Rivers",
                "source_url": res["url"],
                "page": f"https://open.toronto.ca/dataset/{slug}/",
                "resource_id": res["id"],
                "format": str(res.get("format", "")).lower(),
                "license": "Open Government Licence – Toronto",
                "api_licence": pkg.get("license_title"),
                "licence_evidence_sha256": lic_hash,
                "metadata_sha256": meta_hash,
                "content_sha256": data_hash,
                "source_crs": "EPSG:4326",
                "retrieved_at": utc_now_iso(),
                "source_modified_at": res.get("last_modified"),
                "local_path": str(data_path),
                "storage_kind": str(res.get("format", "geojson")).lower(),
                "quality_notes": "Surface watercourse context only; TRCA flood plain polygons excluded pending commercial licence.",
            }
            break
        except Exception as exc:
            logging.warning("Waterbodies lookup for %s failed: %s", slug, exc)
            receipts["warnings"].append(f"{slug}: {exc}")

    # 3. 3D Massing Catalogue Inspection (Catalogue historical Q2 2026 vintages for Phase 3)
    try:
        slug = "3d-massing"
        logging.info("Inspecting CKAN 3D Massing catalogue for historical vintages")
        pkg, meta_hash, lic_hash = fetch_ckan_package_and_licence(slug, WORLD_SOURCE_DIR)
        receipts["massing_catalogue_meta_sha256"] = meta_hash
        receipts["massing_catalogue_licence_sha256"] = lic_hash
        receipts["massing_catalogue_vintages"] = [
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "format": r.get("format"),
                "last_modified": r.get("last_modified"),
                "url": r.get("url"),
            }
            for r in pkg.get("resources", [])
        ]
    except Exception as exc:
        logging.warning("3D Massing catalogue inspection failed: %s", exc)
        receipts["warnings"].append(f"3d-massing-catalogue: {exc}")

    out = WORLD_SOURCE_DIR / "acquisition.json"
    tmp = WORLD_SOURCE_DIR / "acquisition.tmp"
    tmp.write_text(json.dumps(receipts, indent=2), encoding="utf-8")
    tmp.replace(out)
    logging.info("Wrote acquisition receipt to %s", out)
    return receipts


if __name__ == "__main__":
    acquire_world_sources(fetch_remote=True)
