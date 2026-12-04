"""Scenario History & Replay Service for PostGIS Persisted Simulations.

Lists and manages persisted deterministic runs (`shadow_housing`, `accessibility_isochrone`,
`proposed_massing`, `integrity_dig_closure`, etc.) with their latest KPI results and
deterministic SHA-256 hashes.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from typing import Any

from world_engine.db import get_connection


def list_saved_scenarios(
    *,
    scenario_type: str | None = None,
    tenant_id: str | None = None,
    limit: int = 30,
    dsn: str | None = None,
) -> list[dict[str, Any]]:
    """Return recent saved scenarios from PostGIS joined with their latest KPI result."""
    clauses = ["TRUE"]
    params: list[Any] = []

    if scenario_type and scenario_type.strip():
        clauses.append("s.scenario_type = %s")
        params.append(scenario_type.strip())
    if tenant_id and tenant_id.strip():
        clauses.append("s.tenant_id = %s")
        params.append(tenant_id.strip())

    where_sql = " AND ".join(clauses)
    safe_limit = max(1, min(100, int(limit)))

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    s.scenario_id,
                    s.baseline_snapshot_id,
                    s.tenant_id,
                    s.scenario_type,
                    s.title,
                    s.assumptions,
                    s.created_at,
                    r.metric_name,
                    r.metric_value,
                    r.metric_unit,
                    r.baseline_value,
                    r.delta_value,
                    r.input_hash_sha256
                FROM scenarios s
                LEFT JOIN LATERAL (
                    SELECT
                        metric_name,
                        metric_value,
                        metric_unit,
                        baseline_value,
                        delta_value,
                        input_hash_sha256
                    FROM scenario_results r
                    WHERE r.scenario_id = s.scenario_id
                    ORDER BY r.result_id DESC
                    LIMIT 1
                ) r ON TRUE
                WHERE {where_sql}
                ORDER BY s.created_at DESC, s.scenario_id DESC
                LIMIT %s
                """,
                [*params, safe_limit],
            )
            rows = cur.fetchall()

    return [
        {
            "scenario_id": str(r["scenario_id"]),
            "baseline_snapshot_id": str(r["baseline_snapshot_id"]),
            "tenant_id": str(r["tenant_id"]),
            "scenario_type": str(r["scenario_type"]),
            "title": str(r["title"]),
            "assumptions": r["assumptions"] or {},
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "metric_name": r["metric_name"],
            "metric_value": float(r["metric_value"]) if r["metric_value"] is not None else None,
            "metric_unit": r["metric_unit"],
            "baseline_value": float(r["baseline_value"]) if r["baseline_value"] is not None else None,
            "delta_value": float(r["delta_value"]) if r["delta_value"] is not None else None,
            "input_hash_sha256": r["input_hash_sha256"],
        }
        for r in rows
    ]


def delete_saved_scenario(scenario_id: str, dsn: str | None = None) -> bool:
    """Delete a saved scenario (and cascaded changes/results) by ID."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM scenarios WHERE scenario_id = %s RETURNING scenario_id",
                (scenario_id,),
            )
            deleted = cur.fetchone() is not None
        conn.commit()
    return deleted
