"""Local-Only Phase 4 Open Data Sync CLI for ASTER Toronto Completion.

Syncs Operating Budget (2019–2026), Childcare/Schools/Libraries, and
City Council Voting Records + Lobbyist Registry strictly against local PostGIS (127.0.0.1:5433)
unless `--allow-remote` is explicitly provided. Never deploys or touches production.

Usage:
    .venv-world/bin/python -m world_engine.ingest.sync_phase4_toronto_local

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import json
import sys

from world_engine.config import get_database_url
from world_engine.core.phase4_toronto import (
    sync_toronto_education,
    sync_toronto_finances,
    sync_toronto_governance,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync ASTER Phase 4 Toronto datasets locally.")
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="Allow running against a non-local database URL (disabled by default).",
    )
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

    out = {
        "status": "ok",
        "target": "local_postgis",
        "finances": sync_toronto_finances(dsn=dsn),
        "education": sync_toronto_education(dsn=dsn),
        "governance": sync_toronto_governance(dsn=dsn),
    }
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
