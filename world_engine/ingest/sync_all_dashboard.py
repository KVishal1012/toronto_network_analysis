"""Unified Scheduled Open Data Sync & Health Verification Orchestrator.

Modes:
  - fast: refreshes live Road Restrictions XML v3, RESCU Traffic Cameras, and
          Ontario Health (HQO) Emergency Department Wait Times (16 Toronto EDs + benchmark)
  - full: runs `fast` + full Civic Dashboard 6-pillar portal ingestion (`--refresh`)
          + automated data health & geometry audit (fails non-zero if degraded)

Usage:
    .venv-world/bin/python -m world_engine.ingest.sync_all_dashboard --mode fast --json
    .venv-world/bin/python -m world_engine.ingest.sync_all_dashboard --mode full --json

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from typing import Any

from psycopg.types.json import Jsonb

from world_engine.core.er_wait_times import sync_ontario_er_wait_times
from world_engine.db import apply_schema, get_connection
from world_engine.ingest.audit_data_health import run_data_health_audit
from world_engine.ingest.load_civic_dashboard import run_civic_dashboard_ingest
from world_engine.ingest.refresh_open_data import apply_live_open_data_sync


def run_sync_all_dashboard(*, mode: str = "fast", dsn: str | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    apply_schema(dsn)
    run_id = f"sync-dash-{uuid.uuid4().hex[:10]}"
    results: dict[str, Any] = {}
    datasets_updated: list[str] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO open_data_sync_runs (run_id, mode) VALUES (%s, %s)",
                (run_id, f"scheduled_{mode}"),
            )
        conn.commit()

    # Fast live/incremental official syncs
    live_sync = apply_live_open_data_sync(["roads", "cameras"])
    results["live_open_data"] = live_sync
    datasets_updated.extend(["roads", "cameras"])

    er_sync = sync_ontario_er_wait_times(dsn=dsn)
    results["ontario_er_wait_times"] = er_sync
    datasets_updated.append("ontario-health-ed-wait-times")

    audit_report: dict[str, Any] | None = None
    if mode == "full":
        dash_sync = run_civic_dashboard_ingest(["all"], dsn=dsn, refresh_cache=True)
        results["civic_dashboard"] = dash_sync
        datasets_updated.extend(["wards", "ksi", "ase", "ttc", "waste", "311", "watermain", "bridges", "capital", "mohserlo", "ambulance", "ems", "parks", "trees"])
        audit_report = run_data_health_audit(dsn=dsn)
        results["audit_status"] = audit_report.get("status")
        results["audit_checks"] = f"{audit_report.get('checks_passed')}/{audit_report.get('checks_total')}"

    elapsed = round(time.perf_counter() - t0, 2)
    payload = {"run_id": run_id, "mode": mode, "elapsed_s": elapsed, "results": results}

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE open_data_sync_runs
                SET finished_at = NOW(),
                    datasets_updated = %s,
                    summary_json = %s
                WHERE run_id = %s
                """,
                (Jsonb(datasets_updated), Jsonb(payload), run_id),
            )
        conn.commit()

    if audit_report is not None and audit_report.get("status") != "ok":
        failed = [c for c in audit_report.get("checks", []) if not c.get("ok")]
        raise RuntimeError(f"Data health audit degraded after full sync: {failed}")

    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Unified scheduled sync for Toronto Civic Operations Dashboard")
    parser.add_argument("--mode", choices=("fast", "full"), default="fast")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args()
    out = run_sync_all_dashboard(mode=args.mode)
    if args.json:
        print(json.dumps(out, indent=2, default=str))
    else:
        print(f"Sync {out['run_id']} ({out['mode']}) completed in {out['elapsed_s']}s: {list(out['results'].keys())}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"Sync failed: {exc}", file=sys.stderr)
        sys.exit(1)
