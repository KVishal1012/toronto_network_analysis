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
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    METRIC_SRID,
    PERMIT_CRITICAL_RADIUS_M,
    TOOL_VERSION,
    WORLD_SOURCE_DIR,
    YONGE_EGLINTON_PILOT,
)
from world_engine.core.evidence_brief import EvidenceBriefResponse, generate_evidence_brief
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
        "screening, coupled Integrity Dig road-closure ripple simulations, and SHA-256 "
        "signed Evidence Brief exports."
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


class EvidenceBriefRequest(BaseModel):
    segment_id: str | None = None
    anomaly_id: str | None = None
    disabled_edge_ids: list[int] | None = None
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID
    persist_scenarios: bool = False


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
        "study_area": {
            "id": YONGE_EGLINTON_PILOT.study_area_id,
            "name": YONGE_EGLINTON_PILOT.name,
            "bbox_4326": [
                YONGE_EGLINTON_PILOT.west,
                YONGE_EGLINTON_PILOT.south,
                YONGE_EGLINTON_PILOT.east,
                YONGE_EGLINTON_PILOT.north,
            ],
        },
        "counts": {
            "buildings_3d": b_cnt,
            "network_edges": e_cnt,
            "building_permits": p_cnt,
            "pipeline_segments": pipe_cnt,
        },
        "attributions": [
            "Contains information licensed under the Open Government Licence – Toronto.",
            "Toronto 3D Massing is provided by City Planning as an illustrative context model (not survey-grade).",
            "Synthetic subsurface pipeline corridors are demonstration fixtures only.",
        ],
        "qa_report": qa_report,
    }


@app.get("/v1/buildings")
def list_buildings(
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    segment_id: str | None = Query(None, description="Optional pipeline segment ID to flag PIR and 200m corridor exposure"),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
    limit: int = Query(6500, ge=1, le=10000),
) -> dict[str, Any]:
    """Return bounded Yonge-Eglinton 3D building footprints with height and corridor exposure flags."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            if segment_id:
                cur.execute(
                    """
                    SELECT
                        b.feature_id,
                        b.max_height_m,
                        b.height_source,
                        b.building_source,
                        b.estimated_four_plus_storeys,
                        b.height_confidence,
                        ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), p.pir_m) AS in_pir,
                        ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), %s) AS in_200m_corridor,
                        ST_AsGeoJSON(ST_Transform(b.footprint_2952, 4326), 6)::json AS geometry_4326
                    FROM buildings_3d b
                    JOIN pipeline_segments p
                      ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                    WHERE b.snapshot_id = %s
                    ORDER BY b.feature_id
                    LIMIT %s
                    """,
                    (CSA_Z662_CORRIDOR_M, segment_id, snapshot_id, tenant_id, snapshot_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        b.feature_id,
                        b.max_height_m,
                        b.height_source,
                        b.building_source,
                        b.estimated_four_plus_storeys,
                        b.height_confidence,
                        FALSE AS in_pir,
                        FALSE AS in_200m_corridor,
                        ST_AsGeoJSON(ST_Transform(b.footprint_2952, 4326), 6)::json AS geometry_4326
                    FROM buildings_3d b
                    WHERE b.snapshot_id = %s
                    ORDER BY b.feature_id
                    LIMIT %s
                    """,
                    (snapshot_id, limit),
                )
            rows = cur.fetchall()

    features = [
        {
            "type": "Feature",
            "id": r["feature_id"],
            "properties": {
                "feature_id": r["feature_id"],
                "max_height_m": r["max_height_m"],
                "height_source": r["height_source"],
                "building_source": r["building_source"],
                "estimated_four_plus_storeys": r["estimated_four_plus_storeys"],
                "height_confidence": r["height_confidence"],
                "in_pir": bool(r["in_pir"]),
                "in_200m_corridor": bool(r["in_200m_corridor"]),
            },
            "geometry": r["geometry_4326"],
        }
        for r in rows
    ]
    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "segment_filter": segment_id,
        "returned": len(features),
        "features": features,
    }


@app.get("/v1/roads")
def list_roads(snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID)) -> dict[str, Any]:
    """Return routable Toronto Centreline edges in EPSG:4326 for 2D/3D selection and closure simulation."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    edge_id,
                    source_centreline_id,
                    street_name,
                    road_class,
                    source_node,
                    target_node,
                    ROUND(length_m::numeric, 2)::float AS length_m,
                    pedestrian_allowed,
                    vehicle_allowed,
                    ST_AsGeoJSON(ST_Transform(geom_2952, 4326), 6)::json AS geometry_4326
                FROM network_edges
                WHERE snapshot_id = %s
                ORDER BY edge_id
                """,
                (snapshot_id,),
            )
            rows = cur.fetchall()

    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "returned": len(rows),
        "features": [
            {
                "type": "Feature",
                "id": r["edge_id"],
                "properties": {k: v for k, v in r.items() if k != "geometry_4326"},
                "geometry": r["geometry_4326"],
            }
            for r in rows
        ],
    }


@app.get("/v1/permits")
def list_permits(
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    segment_id: str | None = Query(None),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
    ground_disturbance_only: bool = Query(False),
    limit: int = Query(1500, ge=1, le=5000),
) -> dict[str, Any]:
    """Return Active Building Permits in EPSG:4326, optionally annotated with distance to a pipeline segment."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            if segment_id:
                cur.execute(
                    """
                    SELECT
                        bp.permit_id,
                        bp.permit_num,
                        bp.permit_type,
                        bp.work_type,
                        bp.status,
                        bp.issued_date::text AS issued_date,
                        bp.address,
                        bp.ground_disturbance_flag,
                        ROUND(ST_Distance(bp.geom_2952, ST_Force2D(p.geom_3d_2952))::numeric, 2)::float AS distance_to_segment_m,
                        ST_DWithin(bp.geom_2952, ST_Force2D(p.geom_3d_2952), %s) AS within_30m_critical,
                        ST_AsGeoJSON(ST_Transform(bp.geom_2952, 4326), 6)::json AS geometry_4326
                    FROM building_permits bp
                    JOIN pipeline_segments p
                      ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                    WHERE bp.snapshot_id = %s
                      AND (NOT %s OR bp.ground_disturbance_flag = TRUE)
                    ORDER BY distance_to_segment_m ASC, bp.permit_id ASC
                    LIMIT %s
                    """,
                    (
                        PERMIT_CRITICAL_RADIUS_M,
                        segment_id,
                        snapshot_id,
                        tenant_id,
                        snapshot_id,
                        ground_disturbance_only,
                        limit,
                    ),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        bp.permit_id,
                        bp.permit_num,
                        bp.permit_type,
                        bp.work_type,
                        bp.status,
                        bp.issued_date::text AS issued_date,
                        bp.address,
                        bp.ground_disturbance_flag,
                        NULL::float AS distance_to_segment_m,
                        FALSE AS within_30m_critical,
                        ST_AsGeoJSON(ST_Transform(bp.geom_2952, 4326), 6)::json AS geometry_4326
                    FROM building_permits bp
                    WHERE bp.snapshot_id = %s
                      AND (NOT %s OR bp.ground_disturbance_flag = TRUE)
                    ORDER BY bp.ground_disturbance_flag DESC, bp.permit_id ASC
                    LIMIT %s
                    """,
                    (snapshot_id, ground_disturbance_only, limit),
                )
            rows = cur.fetchall()

    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "returned": len(rows),
        "features": [
            {
                "type": "Feature",
                "id": r["permit_id"],
                "properties": {k: v for k, v in r.items() if k != "geometry_4326"},
                "geometry": r["geometry_4326"],
            }
            for r in rows
        ],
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
                       ST_AsGeoJSON(ST_Transform(ST_Force2D(geom_3d_2952), 4326), 6)::json AS geometry_4326,
                       ST_AsGeoJSON(ST_Transform(ST_Buffer(ST_Force2D(geom_3d_2952), pir_m), 4326), 6)::json AS pir_buffer_4326,
                       ST_AsGeoJSON(ST_Transform(ST_Buffer(ST_Force2D(geom_3d_2952), %s), 4326), 6)::json AS corridor_200m_4326
                FROM pipeline_segments
                WHERE snapshot_id = %s AND tenant_id = %s
                ORDER BY segment_id
                """,
                (CSA_Z662_CORRIDOR_M, snapshot_id, tenant_id),
            )
            rows = cur.fetchall()
            cur.execute(
                """
                SELECT anomaly_id, segment_id, data_classification, anomaly_type,
                       measure_m, depth_pct, length_mm, estimated_repair_factor,
                       requires_integrity_dig, inspection_date::text,
                       ST_AsGeoJSON(ST_Transform(ST_Force2D(geom_2952), 4326), 6)::json AS geometry_4326
                FROM integrity_anomalies
                WHERE snapshot_id = %s AND tenant_id = %s
                ORDER BY anomaly_id
                """,
                (snapshot_id, tenant_id),
            )
            anomalies = cur.fetchall()
            cur.execute(
                """
                SELECT component_id, segment_id, component_type, label,
                       measure_m, operational_status,
                       ST_AsGeoJSON(ST_Transform(ST_Force2D(geom_2952), 4326), 6)::json AS geometry_4326
                FROM pipeline_components
                WHERE snapshot_id = %s AND tenant_id = %s
                ORDER BY component_id
                """,
                (snapshot_id, tenant_id),
            )
            components = cur.fetchall()

    features = [
        {
            "type": "Feature",
            "id": r["segment_id"],
            "properties": {
                k: v
                for k, v in r.items()
                if k not in ("geometry_4326", "pir_buffer_4326", "corridor_200m_4326")
            },
            "geometry": r["geometry_4326"],
            "zones": {
                "pir_buffer_4326": r["pir_buffer_4326"],
                "corridor_200m_4326": r["corridor_200m_4326"],
            },
        }
        for r in rows
    ]
    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "tenant_id": tenant_id,
        "features": features,
        "anomalies": anomalies,
        "components": components,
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


@app.post("/v1/brief/export", response_model=EvidenceBriefResponse)
def export_evidence_brief(req: EvidenceBriefRequest) -> EvidenceBriefResponse:
    try:
        return generate_evidence_brief(
            segment_id=req.segment_id,
            anomaly_id=req.anomaly_id,
            disabled_edge_ids=req.disabled_edge_ids,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist_scenarios=req.persist_scenarios,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
