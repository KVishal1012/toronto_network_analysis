"""Local-Only Phase 3 Open Data Sync CLI for ASTER Civic.

Syncs strictly against the local PostgreSQL + PostGIS instance (127.0.0.1:5433)
unless `--allow-remote` is explicitly provided. Never deploys or touches production.

Usage:
    .venv-world/bin/python -m world_engine.ingest.sync_phase3_local

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import json
import sys

from world_engine.config import get_database_url
from world_engine.core.jurisdictions import ensure_jurisdictions_seeded
from world_engine.core.phase3_pillars import (
    sync_climate_and_environment,
    sync_renters_and_mainstreet,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync ASTER Phase 3 official datasets locally.")
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="Allow running against a non-local database URL (disabled by default).",
    )
    parser.add_argument("--skip-climate", action="store_true", help="Skip ECCC/Beaches climate sync.")
    parser.add_argument("--skip-renters", action="store_true", help="Skip RentSafeTO/STR/DineSafe sync.")
    args = parser.parse_args()

    dsn = get_database_url()
    if not args.allow_remote and "127.0.0.1" not in dsn and "localhost" not in dsn:
        print(
            json.dumps(
                {
                    "status": "blocked",
                    "reason": "Refusing to sync to non-local DSN without --allow-remote.",
                }
            ),
            file=sys.stderr,
        )
        return 2

    jur_count = ensure_jurisdictions_seeded(dsn=dsn)
    result: dict[str, object] = {
        "status": "ok",
        "target": "local_postgis",
        "jurisdictions_seeded": jur_count,
    }

    if not args.skip_climate:
        result["climate"] = sync_climate_and_environment(dsn=dsn)
    if not args.skip_renters:
        result["renters"] = sync_renters_and_mainstreet(dsn=dsn)

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
