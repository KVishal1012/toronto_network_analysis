"""Typed FastAPI service exposing verified Spatial World State & Integrity Scenarios.

Run locally on loopback port 8050:
    .venv-world/bin/uvicorn world_engine.api.main:app --host 127.0.0.1 --port 8050

Zero arbitrary SQL execution. Every metric returns explicit provenance, data
classification badges, and deterministic SHA-256 input hashes.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from world_engine.config import (
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    METRIC_SRID,
    TOOL_VERSION,
    WORLD_SOURCE_DIR,
)
from world_engine.core.network_ripple import (
    IntegrityDigRippleResult,
    RoadClosureRippleResult,
    simulate_integrity_dig,
    simulate_road_closure,
)
from world_engine.core.pipeline_audit import CorridorAuditResult, audit_corridor_class_location
from world_engine.db import get_connection

app = FastAPI(
    title="Toronto Urban & Subsurface Intelligence API",
    version=TOOL_VERSION,
    description=(
        "Deterministic 3D Surface + Subsurface Spatial World Engine for Toronto. "
        "Supports CSA Z662 / PIR pipeline integrity audits, active permit encroachment "
        "screening, and coupled Integrity Dig road-closure ripple simulations."
    ),
)


class RoadClosureRequest(BaseModel):
    disabled_edge_ids: list[int] = Field(..., min_length=1)
    od_pairs: list[tuple[int, int]] | None = None
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID
    persist: bool = True


class IntegrityDigRequest(BaseModel):
    anomaly_id: str
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID
    persist: bool = True


@app.get("/v1/health")
def health() -> dict[str, Any]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version() AS pg_version, PostGIS_Version() AS postgis_version")
            ver = cur.fetchone()
            cur.execute("SELECT COUNT(*)::int AS cnt FROM snapshots")
            snap_cnt = cur.fetchone()["cnt"]
    return {
        "status": "ok",
        "tool_version": TOOL_VERSION,
        "metric_srid": METRIC_SRID,
        "postgresql": ver["pg_version"],
        "postgis": ver["postgis_version"],
        "snapshots_loaded": snap_cnt,
    }


@app.get("/v1/snapshots")
def list_snapshots() -> dict[str, Any]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT snapshot_id, label, effective_date::text, study_area_name, notes,
                       ROUND((ST_Area(study_bounds_2952) / 1000000.0)::numeric, 4)::float AS area_km2
                FROM snapshots
                ORDER BY effective_date DESC, snapshot_id
                """
            )
            snaps = cur.fetchall()
            cur.execute(
                """
                SELECT dataset_id, provider, title, license, content_sha256,
                       licence_evidence_sha256, source_crs, retrieved_at::text, quality_notes
                FROM datasets
                ORDER BY dataset_id
                """
            )
            datasets = cur.fetchall()
    return {"snapshots": snaps, "datasets": datasets}


@app.get("/v1/study-area/summary")
def study_area_summary(snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID)) -> dict[str, Any]:
    qa_path = WORLD_SOURCE_DIR / "qa-report.json"
    qa_report = json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.exists() else None
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s", (snapshot_id,))
            b_cnt = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*)::int AS cnt FROM network_edges WHERE snapshot_id = %s", (snapshot_id,))
            e_cnt = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*)::int AS cnt FROM building_permits WHERE snapshot_id = %s", (snapshot_id,))
            p_cnt = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*)::int AS cnt FROM pipeline_segments WHERE snapshot_id = %s", (snapshot_id,))
            pipe_cnt = cur.fetchone()["cnt"]
    return {
        "snapshot_id": snapshot_id,
        "counts": {
            "buildings_3d": b_cnt,
            "network_edges": e_cnt,
            "building_permits": p_cnt,
            "pipeline_segments": pipe_cnt,
        },
        "attributions": [
            "Contains information licensed under the Open Government Licence – Toronto.",
            "Synthetic subsurface pipeline corridors are demonstration fixtures only.",
        ],
        "qa_report": qa_report,
    }


@app.get("/v1/pipelines")
def list_pipelines(
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> dict[str, Any]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT segment_id, corridor_name, data_classification, tenant_id,
                       product_type, nominal_diameter_mm, maop_kpa,
                       ROUND(pir_m::numeric, 2)::float AS pir_m,
                       mean_depth_of_cover_m, coupled_surface_edge_id, reported_class_location,
                       ST_AsGeoJSON(ST_Transform(ST_Force2D(geom_3d_2952), 4326))::json AS geometry_4326
                FROM pipeline_segments
                WHERE snapshot_id = %s AND tenant_id = %s
                ORDER BY segment_id
                """,
                (snapshot_id, tenant_id),
            )
            rows = cur.fetchall()
            cur.execute(
                """
                SELECT anomaly_id, segment_id, data_classification, anomaly_type,
                       measure_m, depth_pct, length_mm, estimated_repair_factor,
                       requires_integrity_dig, inspection_date::text,
                       ST_AsGeoJSON(ST_Transform(ST_Force2D(geom_2952), 4326))::json AS geometry_4326
                FROM integrity_anomalies
                WHERE snapshot_id = %s AND tenant_id = %s
                ORDER BY anomaly_id
                """,
                (snapshot_id, tenant_id),
            )
            anomalies = cur.fetchall()

    features = [
        {
            "type": "Feature",
            "id": r["segment_id"],
            "properties": {k: v for k, v in r.items() if k != "geometry_4326"},
            "geometry": r["geometry_4326"],
        }
        for r in rows
    ]
    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "tenant_id": tenant_id,
        "features": features,
        "anomalies": anomalies,
    }


@app.get("/v1/pipelines/{segment_id}/audit", response_model=CorridorAuditResult)
def get_pipeline_audit(
    segment_id: str,
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> CorridorAuditResult:
    try:
        return audit_corridor_class_location(segment_id, snapshot_id=snapshot_id, tenant_id=tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/scenarios/road-closure", response_model=RoadClosureRippleResult)
def run_road_closure_scenario(req: RoadClosureRequest) -> RoadClosureRippleResult:
    try:
        return simulate_road_closure(
            disabled_edge_ids=req.disabled_edge_ids,
            od_pairs=req.od_pairs,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist=req.persist,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/scenarios/integrity-dig", response_model=IntegrityDigRippleResult)
def run_integrity_dig_scenario(req: IntegrityDigRequest) -> IntegrityDigRippleResult:
    try:
        return simulate_integrity_dig(
            anomaly_id=req.anomaly_id,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist=req.persist,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
