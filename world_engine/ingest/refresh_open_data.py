"""Open Data Freshness Auditor & Optional CKAN Update Checker.

Usage:
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only --json
    .venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-ckan

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx

from world_engine.config import DATA_DIR
from world_engine.core.civic_workbench import get_dataset_freshness

CKAN_PACKAGES: dict[str, str] = {
    "development_applications": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=development-applications",
    "building_permits": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=building-permits-active-permits",
    "neighbourhoods": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=neighbourhoods",
    "road_restrictions": "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show?id=road-restrictions",
}


def _file_sha256_prefix(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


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
    parser = argparse.ArgumentParser(description="Audit City of Toronto Open Data freshness for ASTER Civic Twin.")
    parser.add_argument("--check-only", action="store_true", help="Audit local PostGIS and snapshot dates (default).")
    parser.add_argument("--check-ckan", action="store_true", help="Query Toronto Open Data CKAN package metadata.")
    parser.add_argument("--json", action="store_true", help="Print structured JSON output.")
    args = parser.parse_args(argv)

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
