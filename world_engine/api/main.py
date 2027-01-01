"""Typed FastAPI service exposing verified Spatial World State & Integrity Scenarios.

Run locally on loopback port 8050:
    .venv-world/bin/uvicorn world_engine.api.main:app --host 127.0.0.1 --port 8050

Zero arbitrary SQL execution. Every metric returns explicit provenance, data
classification badges, and deterministic SHA-256 input hashes.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from world_engine.config import (
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    METRIC_SRID,
    PERMIT_CRITICAL_RADIUS_M,
    ROOT_DIR,
    TOOL_VERSION,
    WORLD_SOURCE_DIR,
    YONGE_EGLINTON_PILOT,
)
from world_engine.core.accessibility_sim import AccessibilityMode, AccessibilityResult, simulate_accessibility
from world_engine.core.byon_upload import (
    ByonUploadResult,
    TenantSummaryItem,
    ingest_byon_upload,
    list_available_tenants,
)
from world_engine.core.billing import (
    PLAN_CATALOG,
    QuotaExceededError,
    check_and_record_usage,
    create_stripe_checkout_session,
    handle_stripe_webhook_event,
    set_org_plan,
    verify_stripe_signature,
)
from world_engine.core.cascade_physics import CascadeSimulationResult, run_cascade_simulation
from world_engine.core.bikeshare_live import get_live_bikeshare_feed
from world_engine.core.civic_copilot import ask_civic_copilot
from world_engine.core.civic_address_dossier import get_toronto_address_dossier, get_toronto_point_dossier
from world_engine.core.civic_twin_layers import get_civic_twin_layers, get_ward_civic_metric_overlay
from world_engine.core.civic_dashboard import (
    get_dashboard_meta,
    get_dashboard_overview,
    get_pillar_hospitals,
    get_pillar_infrastructure,
    get_pillar_parks,
    get_pillar_roads,
    get_pillar_transit,
    get_pillar_waste,
    get_sync_status,
    get_year_comparison,
)
from world_engine.core.civic_locate import locate_toronto_area, locate_toronto_point
from world_engine.core.civic_qa import answer_civic_question
from world_engine.core.civic_report_card import compare_two_areas, get_area_report_card
from world_engine.core.er_wait_times import get_er_wait_times_summary
from world_engine.core.jurisdictions import DEFAULT_JURISDICTION_ID, get_jurisdictions_catalog
from world_engine.core.phase2_pillars import get_pillar_housing, get_pillar_safety
from world_engine.core.phase3_pillars import (
    get_live_climate_snapshot,
    get_pillar_climate,
    get_pillar_renters,
)
from world_engine.core.phase4_toronto import (
    get_pillar_education,
    get_pillar_finances,
    get_pillar_governance,
)
from world_engine.core.civic_digest import get_civic_change_digest, get_project_change_digest
from world_engine.core.digest_notifier import render_project_digest_email
from world_engine.core.civic_workbench import (
    compare_citywide_sites,
    compute_parcel_assembly,
    create_shared_dossier_snapshot,
    get_civic_summary,
    get_citywide_site_dossier,
    get_dataset_freshness,
    get_gta_summary,
    get_neighbourhood_brief,
    get_shared_dossier_snapshot,
    list_toronto_neighbourhoods,
    query_citywide_buildings,
    query_citywide_energy,
    query_citywide_permits,
    query_citywide_road_restrictions,
    query_gta_applications,
    query_planning_applications,
)
from world_engine.core.live_transit import get_live_ttc_feed
from world_engine.core.project_watchlist import (
    add_civic_project_item,
    create_civic_project,
    delete_civic_project,
    delete_civic_project_item,
    get_civic_project,
    list_civic_projects,
    render_civic_project_markdown,
    watch_site_radius,
)
from world_engine.core.traffic_cameras import fetch_camera_snapshot_bytes, query_traffic_cameras
from world_engine.core.workspace_auth import (
    confirm_password_reset,
    create_org_invite,
    get_org_summary,
    get_user_by_token,
    login_user,
    logout_session,
    register_user,
    request_password_reset,
    update_org_branding,
)
from world_engine.ingest.audit_data_health import run_data_health_audit
from world_engine.ingest.refresh_open_data import apply_live_open_data_sync
from world_engine.core.scenario_history import delete_saved_scenario, list_saved_scenarios
from world_engine.core.evidence_brief import EvidenceBriefResponse, generate_evidence_brief
from world_engine.core.matrix_pulse import (
    MatrixTelemetryResponse,
    build_or_load_gtfs_pilot_schedule,
    compute_matrix_telemetry,
)
from world_engine.core.network_ripple import (
    IntegrityDigRippleResult,
    RoadClosureRippleResult,
    simulate_integrity_dig,
    simulate_road_closure,
)
from world_engine.core.pipeline_audit import CorridorAuditResult, audit_corridor_class_location
from world_engine.core.rewind_replay import (
    HISTORICAL_2018_SNAPSHOT_ID,
    RewindDiffResponse,
    compare_corridor_snapshots,
)
from world_engine.core.road_restrictions import load_pilot_road_restrictions
from world_engine.core.shadow_housing import ShadowHousingResult, simulate_shadow_and_housing
from world_engine.core.terrain_elevation import (
    TerrainElevationResult,
    sample_lidar_elevation,
    sample_terrain_profile,
)
from world_engine.core.tiles3d import build_toronto_3dtile_glb, build_toronto_tileset_json
from world_engine.core.unified_ontology import (
    BuildingProfile360,
    UnifiedSearchItem,
    get_building_profile_360,
    get_energy_facilities_geojson,
    get_planning_applications_geojson,
    get_zoning_geojson,
    unified_search,
)
from world_engine.core.vector_tiles import ALLOWED_TILE_LAYERS, render_vector_tile
from world_engine.core.what_if_massing import ProposedMassingResult, simulate_proposed_massing
from world_engine.db import get_connection

app = FastAPI(
    title="Toronto Urban & Subsurface Intelligence API",
    version=TOOL_VERSION,
    description=(
        "Deterministic 3D Surface + Subsurface Spatial World Engine for Toronto. "
        "Supports CSA Z662 / PIR pipeline integrity audits, Rewind & Replay temporal "
        "encroachment diffs, Enterprise BYON GeoJSON/Shapefile tenant uploads, 3D What-If "
        "proposed massing simulations, coupled Integrity Dig ripples, and SHA-256 "
        "signed Evidence Brief exports."
    ),
)

_CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "WORLD_CORS_ORIGINS",
        "http://127.0.0.1:5180,http://localhost:5180",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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


class ProposedMassingRequest(BaseModel):
    lon: float
    lat: float
    width_m: float = 38.0
    depth_m: float = 28.0
    height_m: float = 115.0
    rotation_deg: float = 16.0
    label: str = "Hypothetical 35-Storey Transit Tower"
    segment_id: str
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


class CascadeRequest(BaseModel):
    anomaly_id: str
    minute_of_day: int = Field(495, ge=0, le=1439)
    ambient_temp_c: float = Field(-12.0, ge=-35.0, le=45.0)
    include_road_restrictions: bool = True
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID


class ShadowHousingRequest(BaseModel):
    lon: float
    lat: float
    width_m: float = 38.0
    depth_m: float = 28.0
    height_m: float = 120.0
    rotation_deg: float = 16.0
    label: str = "Hypothetical 38-Storey Transit Tower"
    date_preset: str = "spring_equinox"
    selected_hour: float = 12.0
    floor_to_floor_m: float = 3.1
    efficiency_ratio: float = 0.82
    avg_unit_area_m2: float = 65.0
    lot_area_m2: float | None = None
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID
    persist: bool = True


class AccessibilityRequest(BaseModel):
    lon: float
    lat: float
    origin_label: str = "Yonge & Eglinton"
    mode: AccessibilityMode = "walk"
    include_road_restrictions: bool = True
    extra_disabled_edge_ids: list[int] = Field(default_factory=list)
    minute_of_day: int = Field(495, ge=0, le=1439)
    snapshot_id: str = DEFAULT_SNAPSHOT_ID
    tenant_id: str = DEFAULT_TENANT_ID
    persist: bool = True


class SiteComparisonInput(BaseModel):
    lon: float
    lat: float
    label: str | None = None
    feature_id: str | None = None


class SiteComparisonRequest(BaseModel):
    sites: list[SiteComparisonInput] = Field(..., min_length=2, max_length=4)


class CivicProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field("", max_length=600)
    ward_focus: str | None = Field(None, max_length=120)
    visibility: str = Field("team", pattern="^(team|org|private)$")
    alert_frequency: str = Field("none", pattern="^(none|weekly|daily)$")


class CivicAskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


class AuthRegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field(..., min_length=2, max_length=120)
    role: str = Field("planner", pattern="^(planner|developer|resident|admin)$")
    org_name: str | None = Field(None, max_length=120)
    invite_code: str | None = Field(None, max_length=40)


class AuthLoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=1, max_length=128)


class OrgBrandingRequest(BaseModel):
    brand_display_name: str = Field(..., min_length=2, max_length=120)
    brand_logo_url: str | None = Field(None, max_length=160_000)
    brand_accent_hex: str | None = Field(None, max_length=16)


class ParcelAssemblyRequest(BaseModel):
    points: list[tuple[float, float]] = Field(default_factory=list, max_length=8)
    parcel_ids: list[str] = Field(default_factory=list, max_length=8)


class SharedDossierCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    lon: float
    lat: float
    payload: dict[str, Any]
    brand: dict[str, Any] = Field(default_factory=dict)


class WatchRadiusRequest(BaseModel):
    lon: float
    lat: float
    label: str = Field(..., min_length=1, max_length=240)
    radius_m: float = Field(500.0, ge=100.0, le=2500.0)
    frequency: str = Field("weekly", pattern="^(daily|weekly)$")


class OrgInviteRequest(BaseModel):
    invited_email: str | None = Field(None, max_length=160)


class PasswordResetRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=160)


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(..., min_length=6, max_length=160)
    new_password: str = Field(..., min_length=8, max_length=128)


class CheckoutRequest(BaseModel):
    plan_tier: str = Field(..., pattern="^(pilot|pro|firm)$")
    success_url: str = Field("http://127.0.0.1:5180/world.html?billing=success", max_length=400)
    cancel_url: str = Field("http://127.0.0.1:5180/world.html?billing=cancel", max_length=400)


class AdminPlanRequest(BaseModel):
    plan_tier: str = Field(..., pattern="^(free|pilot|pro|firm|enterprise)$")
    seat_limit: int | None = Field(None, ge=1, le=500)


def _extract_session_token(request: Request) -> str | None:
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip() or None
    cookie_tok = request.cookies.get("aster_session")
    return cookie_tok.strip() if cookie_tok and cookie_tok.strip() else None


def _resolve_current_user(request: Request) -> dict[str, Any] | None:
    return get_user_by_token(_extract_session_token(request))


class CivicProjectItemCreateRequest(BaseModel):
    item_type: str = Field(..., pattern="^(site|neighbourhood|application|permit)$")
    label: str = Field(..., min_length=1, max_length=240)
    subtitle: str | None = Field(None, max_length=240)
    lon: float
    lat: float
    ref_id: str | None = Field(None, max_length=120)
    notes: str = Field("", max_length=2000)
    tags: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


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


@app.get("/v1/tenants", response_model=list[TenantSummaryItem])
def get_tenants(snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID)) -> list[TenantSummaryItem]:
    return list_available_tenants(snapshot_id=snapshot_id)


@app.post("/v1/byon/upload", response_model=ByonUploadResult)
async def upload_byon_network(
    request: Request,
    tenant_id: str = Query(..., description="Isolated enterprise tenant identifier (e.g. utility_alpha)"),
    filename: str = Query("corridor.geojson", description="Uploaded file name (.geojson, .json, or .zip shapefile)"),
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
) -> ByonUploadResult:
    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty upload body.")
    try:
        return ingest_byon_upload(
            tenant_id=tenant_id,
            filename=filename,
            raw_bytes=raw_bytes,
            snapshot_id=snapshot_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/study-area/summary")
def study_area_summary(
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> dict[str, Any]:
    qa_path = WORLD_SOURCE_DIR / "qa-report.json"
    qa_report = json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.exists() else None
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s", (snapshot_id,))
            b_cnt = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*)::int AS cnt FROM network_edges WHERE snapshot_id = %s", (DEFAULT_SNAPSHOT_ID,))
            e_cnt = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*)::int AS cnt FROM building_permits WHERE snapshot_id = %s", (DEFAULT_SNAPSHOT_ID,))
            p_cnt = cur.fetchone()["cnt"]
            cur.execute(
                "SELECT COUNT(*)::int AS cnt FROM pipeline_segments WHERE snapshot_id = %s AND tenant_id = %s",
                (DEFAULT_SNAPSHOT_ID, tenant_id),
            )
            pipe_cnt = cur.fetchone()["cnt"]
    return {
        "snapshot_id": snapshot_id,
        "tenant_id": tenant_id,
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
            "Synthetic subsurface pipeline corridors are demonstration fixtures; Enterprise BYON layers are tenant-isolated.",
        ],
        "qa_report": qa_report,
    }


@app.get("/v1/buildings")
def list_buildings(
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    segment_id: str | None = Query(None, description="Optional pipeline segment ID to flag PIR and 200m corridor exposure"),
    pipeline_snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID, description="Snapshot holding the pipeline geometry"),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
    limit: int = Query(6500, ge=1, le=10000),
) -> dict[str, Any]:
    """Return bounded Yonge-Eglinton 3D building footprints for any historical or current snapshot."""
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
                    (CSA_Z662_CORRIDOR_M, segment_id, pipeline_snapshot_id, tenant_id, snapshot_id, limit),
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


@app.get("/v1/rewind/diff", response_model=RewindDiffResponse)
def get_rewind_diff(
    segment_id: str = Query(...),
    from_snapshot_id: str = Query(HISTORICAL_2018_SNAPSHOT_ID),
    to_snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> RewindDiffResponse:
    try:
        return compare_corridor_snapshots(
            segment_id=segment_id,
            from_snapshot_id=from_snapshot_id,
            to_snapshot_id=to_snapshot_id,
            tenant_id=tenant_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/scenarios/proposed-massing", response_model=ProposedMassingResult)
def run_proposed_massing_scenario(req: ProposedMassingRequest) -> ProposedMassingResult:
    try:
        return simulate_proposed_massing(
            lon=req.lon,
            lat=req.lat,
            width_m=req.width_m,
            depth_m=req.depth_m,
            height_m=req.height_m,
            rotation_deg=req.rotation_deg,
            label=req.label,
            segment_id=req.segment_id,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist=req.persist,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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


@app.get("/v1/matrix/transit-schedule")
def get_matrix_transit_schedule() -> dict[str, Any]:
    """Return cached weekday TTC GTFS trajectories traversing the Yonge-Eglinton pilot bounds."""
    return build_or_load_gtfs_pilot_schedule()


@app.get("/v1/matrix/telemetry", response_model=MatrixTelemetryResponse)
def get_matrix_telemetry(
    minute_of_day: int = Query(480, ge=0, le=1439),
    ambient_temp_c: float = Query(-10.0, ge=-35.0, le=45.0),
    segment_id: str = Query("SEG-YE-EGLINTON-01"),
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> MatrixTelemetryResponse:
    return compute_matrix_telemetry(
        minute_of_day=minute_of_day,
        ambient_temp_c=ambient_temp_c,
        segment_id=segment_id,
        snapshot_id=snapshot_id,
        tenant_id=tenant_id,
    )


@app.get("/v1/road-restrictions")
def get_road_restrictions(snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID)) -> dict[str, Any]:
    """Return verified Toronto Road Restrictions v3 intersecting the Yonge-Eglinton pilot bounds."""
    return load_pilot_road_restrictions(snapshot_id=snapshot_id)


@app.post("/v1/scenarios/cascade", response_model=CascadeSimulationResult)
def run_cascade_physics(req: CascadeRequest) -> CascadeSimulationResult:
    try:
        return run_cascade_simulation(
            anomaly_id=req.anomaly_id,
            minute_of_day=req.minute_of_day,
            ambient_temp_c=req.ambient_temp_c,
            include_road_restrictions=req.include_road_restrictions,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/search", response_model=list[UnifiedSearchItem])
def search_unified_objects(
    q: str = Query(..., min_length=2),
    limit: int = Query(12, ge=1, le=30),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> list[UnifiedSearchItem]:
    """Search across pipelines, municipal energy facilities, planning apps, and Toronto addresses."""
    return unified_search(q, limit=limit, tenant_id=tenant_id)


@app.get("/v1/objects/building/{feature_id}", response_model=BuildingProfile360)
def get_unified_building_object(
    feature_id: str,
    snapshot_id: str = Query(DEFAULT_SNAPSHOT_ID),
    segment_id: str | None = Query(None),
    tenant_id: str = Query(DEFAULT_TENANT_ID),
) -> BuildingProfile360:
    """Return 360-degree linked spatial profile for a 3D building."""
    try:
        return get_building_profile_360(
            feature_id,
            snapshot_id=snapshot_id,
            segment_id=segment_id,
            tenant_id=tenant_id,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/terrain/elevation", response_model=TerrainElevationResult)
def get_lidar_elevation(
    lon: float = Query(..., ge=-80.5, le=-78.5),
    lat: float = Query(..., ge=43.4, le=44.1),
) -> TerrainElevationResult:
    """Sample verified 2023 City of Toronto bare-earth LiDAR TIN elevation (CGVD2013 m)."""
    return sample_lidar_elevation(lon, lat)


@app.get("/v1/terrain/profile")
def get_lidar_terrain_profile(
    lon: float = Query(..., ge=-80.5, le=-78.5),
    lat: float = Query(..., ge=43.4, le=44.1),
    radius_m: float = Query(60.0, ge=10.0, le=500.0),
) -> dict[str, Any]:
    """Sample a 3x3 LiDAR elevation relief grid around (lon, lat) in CGVD2013 metres."""
    return sample_terrain_profile(lon, lat, radius_m)


@app.get("/v1/3dtiles/toronto/tileset.json")
def get_toronto_3dtiles_tileset() -> Response:
    """Serve OGC 3D Tiles 1.1 hierarchical quadtree for City of Toronto buildings."""
    payload = json.dumps(build_toronto_tileset_json(), separators=(",", ":"))
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/v1/3dtiles/toronto/tile/{z}/{x}/{y}.glb")
def get_toronto_3dtile_glb(z: int, x: int, y: int) -> Response:
    """Serve binary glTF 2.0 (.glb) 3D building massing tile."""
    try:
        blob = build_toronto_3dtile_glb(z, x, y)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=blob,
        media_type="model/gltf-binary",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/v1/gta/summary")
def gta_summary() -> dict[str, Any]:
    """Return all 25 Greater Toronto Area municipalities and coverage tiers."""
    return get_gta_summary()


@app.get("/v1/gta/applications")
def gta_applications(
    municipality: str | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(120, ge=1, le=500),
) -> dict[str, Any]:
    """Query verified GTA municipal development applications (Brampton & Milton)."""
    return query_gta_applications(municipality=municipality, status=status, q=q, limit=limit)


@app.get("/v1/planning/zoning")
def get_zoning_layer(
    west: float = Query(YONGE_EGLINTON_PILOT.west),
    south: float = Query(YONGE_EGLINTON_PILOT.south),
    east: float = Query(YONGE_EGLINTON_PILOT.east),
    north: float = Query(YONGE_EGLINTON_PILOT.north),
    limit: int = Query(450, ge=1, le=1200),
) -> dict[str, Any]:
    """Return Zoning By-law 569-2013 polygons with height caps inside bbox."""
    return get_zoning_geojson(west=west, south=south, east=east, north=north, limit=limit)


@app.get("/v1/planning/applications")
def get_planning_applications_layer(
    west: float = Query(YONGE_EGLINTON_PILOT.west),
    south: float = Query(YONGE_EGLINTON_PILOT.south),
    east: float = Query(YONGE_EGLINTON_PILOT.east),
    north: float = Query(YONGE_EGLINTON_PILOT.north),
    limit: int = Query(250, ge=1, le=1000),
) -> dict[str, Any]:
    """Return City of Toronto Development Applications inside bbox."""
    return get_planning_applications_geojson(west=west, south=south, east=east, north=north, limit=limit)


@app.get("/v1/energy/facilities")
def get_energy_facilities_layer() -> dict[str, Any]:
    """Return municipal energy facilities and citywide Ontario EWRB cohort medians."""
    return get_energy_facilities_geojson()


@app.post("/v1/scenarios/shadow-housing", response_model=ShadowHousingResult)
def run_shadow_housing_scenario(req: ShadowHousingRequest) -> ShadowHousingResult:
    try:
        return simulate_shadow_and_housing(
            lon=req.lon,
            lat=req.lat,
            width_m=req.width_m,
            depth_m=req.depth_m,
            height_m=req.height_m,
            rotation_deg=req.rotation_deg,
            label=req.label,
            date_preset=req.date_preset,
            selected_hour=req.selected_hour,
            floor_to_floor_m=req.floor_to_floor_m,
            efficiency_ratio=req.efficiency_ratio,
            avg_unit_area_m2=req.avg_unit_area_m2,
            lot_area_m2=req.lot_area_m2,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist=req.persist,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/scenarios/accessibility", response_model=AccessibilityResult)
def run_accessibility_scenario(req: AccessibilityRequest) -> AccessibilityResult:
    try:
        return simulate_accessibility(
            lon=req.lon,
            lat=req.lat,
            origin_label=req.origin_label,
            mode=req.mode,
            include_road_restrictions=req.include_road_restrictions,
            extra_disabled_edge_ids=req.extra_disabled_edge_ids,
            minute_of_day=req.minute_of_day,
            snapshot_id=req.snapshot_id,
            tenant_id=req.tenant_id,
            persist=req.persist,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Citywide Toronto Civic GIS Workbench Endpoints (/v1/civic/*)
# ---------------------------------------------------------------------------


@app.get("/v1/civic/summary")
def civic_summary() -> dict[str, Any]:
    """Return citywide Toronto record counts and filter facets."""
    return get_civic_summary()


@app.get("/v1/civic/buildings")
def civic_buildings(
    west: float = Query(...),
    south: float = Query(...),
    east: float = Query(...),
    north: float = Query(...),
    limit: int = Query(2500, ge=1, le=4000),
) -> dict[str, Any]:
    """Stream citywide 3D building footprints for the requested map viewport."""
    return query_citywide_buildings(west=west, south=south, east=east, north=north, limit=limit)


@app.get("/v1/civic/applications")
def civic_applications(
    q: str | None = Query(None),
    ward: str | None = Query(None),
    status: str | None = Query(None),
    app_type: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    limit: int = Query(150, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Filter, search, and paginate real City of Toronto AIC development applications."""
    return query_planning_applications(
        q=q,
        ward=ward,
        status=status,
        app_type=app_type,
        west=west,
        south=south,
        east=east,
        north=north,
        limit=limit,
        offset=offset,
    )


@app.get("/v1/civic/road-restrictions")
def civic_road_restrictions(
    q: str | None = Query(None),
    impact: str | None = Query(None),
    source: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    limit: int = Query(250, ge=1, le=1000),
) -> dict[str, Any]:
    """Filter all 2,489 citywide Toronto Road Restrictions."""
    return query_citywide_road_restrictions(
        q=q,
        impact=impact,
        source=source,
        west=west,
        south=south,
        east=east,
        north=north,
        limit=limit,
    )


@app.get("/v1/civic/energy")
def civic_energy(
    q: str | None = Query(None),
    property_type: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
) -> dict[str, Any]:
    """Filter citywide Municipal Energy Facilities and 2024 Ontario EWRB cohorts."""
    return query_citywide_energy(
        q=q,
        property_type=property_type,
        west=west,
        south=south,
        east=east,
        north=north,
    )


@app.get("/v1/civic/site-dossier")
def civic_site_dossier(
    request: Request,
    lon: float = Query(...),
    lat: float = Query(...),
    feature_id: str | None = Query(None),
) -> dict[str, Any]:
    """Resolve full Zoning, Massing, LiDAR, AIC Applications, Road Ops & EWRB dossier for any Toronto point."""
    user = _resolve_current_user(request)
    actor = user["email"] if user else (request.client.host if request.client else "anonymous")
    try:
        check_and_record_usage(
            actor_key=actor,
            org_id=user.get("org_id") if user else None,
            plan_tier=user.get("plan_tier", "free") if user else "free",
            event_type="site_dossier",
        )
    except QuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    try:
        return get_citywide_site_dossier(lon=lon, lat=lat, feature_id=feature_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/civic/parcel-assembly")
def civic_parcel_assembly(req: ParcelAssemblyRequest) -> dict[str, Any]:
    """Assemble 1-8 property parcels into a single unioned cadastral land assembly & overlay summary."""
    try:
        return compute_parcel_assembly(points=req.points or None, parcel_ids=req.parcel_ids or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/civic/shared-dossiers")
def civic_create_shared_dossier(req: SharedDossierCreateRequest, request: Request) -> dict[str, Any]:
    """Persist an immutable SHA-256-verified shareable client dossier snapshot."""
    user = _resolve_current_user(request)
    return create_shared_dossier_snapshot(
        title=req.title,
        lon=req.lon,
        lat=req.lat,
        payload=req.payload,
        brand=req.brand,
        created_by_user_id=user["user_id"] if user else None,
        org_id=user.get("org_id") if user else None,
    )


@app.get("/v1/civic/shared-dossiers/{share_id}")
def civic_get_shared_dossier(share_id: str) -> dict[str, Any]:
    """Retrieve a frozen shareable client dossier snapshot with SHA-256 verification status."""
    try:
        return get_shared_dossier_snapshot(share_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/civic/watch-radius")
def civic_watch_radius(req: WatchRadiusRequest, request: Request) -> dict[str, Any]:
    """Subscribe a parcel/site to automated 500 m radius development, permit & CoA alerts."""
    user = _resolve_current_user(request)
    return watch_site_radius(
        lon=req.lon,
        lat=req.lat,
        label=req.label,
        radius_m=req.radius_m,
        frequency=req.frequency,
        owner_email=user["email"] if user else None,
        org_id=user.get("org_id") if user else None,
    )


@app.post("/v1/civic/compare-sites")
def civic_compare_sites(req: SiteComparisonRequest) -> dict[str, Any]:
    """Compare 2 to 4 Toronto sites side-by-side across Zoning, Massing, LiDAR, AIC & Energy."""
    try:
        return compare_citywide_sites([s.model_dump() for s in req.sites])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/tiles/{layer}/{z}/{x}/{y}.pbf")
def get_vector_tile(
    layer: str,
    z: int,
    x: int,
    y: int,
    status: str | None = Query(None),
    ward: str | None = Query(None),
    app_type: str | None = Query(None),
    permit_type: str | None = Query(None),
    ground_disturbance: bool = Query(False),
) -> Response:
    """Serve PostGIS ST_AsMVT / DuckDB Mapbox Vector Tiles (.pbf) for citywide 60 FPS layers."""
    if layer not in ALLOWED_TILE_LAYERS:
        raise HTTPException(status_code=404, detail=f"Unknown vector tile layer '{layer}'.")
    try:
        payload = render_vector_tile(
            layer,
            z,
            x,
            y,
            status=status,
            ward=ward,
            app_type=app_type,
            permit_type=permit_type,
            ground_disturbance=ground_disturbance,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    headers = {"Cache-Control": "public, max-age=300"}
    if not payload:
        return Response(status_code=204, headers=headers)
    return Response(content=payload, media_type="application/vnd.mapbox-vector-tile", headers=headers)


@app.get("/v1/civic/permits")
def civic_permits(
    q: str | None = Query(None),
    permit_type: str | None = Query(None),
    status: str | None = Query(None),
    ground_disturbance_only: bool = Query(False),
    min_cost: float | None = Query(None, ge=0),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    limit: int = Query(150, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    """Filter, search, and summarize all citywide Toronto Active Building Permits."""
    return query_citywide_permits(
        q=q,
        permit_type=permit_type,
        status=status,
        ground_disturbance_only=ground_disturbance_only,
        min_cost=min_cost,
        west=west,
        south=south,
        east=east,
        north=north,
        limit=limit,
        offset=offset,
    )


@app.get("/v1/civic/neighbourhoods")
def civic_neighbourhoods(
    q: str | None = Query(None),
    sort_by: str = Query("under_review_apps"),
) -> dict[str, Any]:
    """List all 158 City of Toronto Neighbourhoods with pre-aggregated civic activity stats."""
    return list_toronto_neighbourhoods(q=q, sort_by=sort_by)


@app.get("/v1/civic/neighbourhoods/{area_code}")
def civic_neighbourhood_detail(area_code: str) -> dict[str, Any]:
    """Return an executive brief for one City of Toronto Neighbourhood."""
    try:
        return get_neighbourhood_brief(area_code)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/scenarios")
def list_scenarios_endpoint(
    scenario_type: str | None = Query(None),
    tenant_id: str | None = Query(None),
    limit: int = Query(30, ge=1, le=100),
) -> list[dict[str, Any]]:
    """List recent saved simulation scenarios from PostGIS with latest KPI summary."""
    return list_saved_scenarios(scenario_type=scenario_type, tenant_id=tenant_id, limit=limit)


@app.delete("/v1/scenarios/{scenario_id}")
def delete_scenario_endpoint(scenario_id: str) -> dict[str, Any]:
    """Delete a saved scenario from PostGIS by ID."""
    if not delete_saved_scenario(scenario_id):
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    return {"deleted": True, "scenario_id": scenario_id}


@app.get("/v1/civic/freshness")
def civic_freshness() -> dict[str, Any]:
    """Return per-dataset provenance, retrieval timestamps, and official vs. synthetic tags."""
    return get_dataset_freshness()


@app.get("/v1/civic/data-health")
def civic_data_health() -> dict[str, Any]:
    """Run automated table completeness, geometry validity, SHA-256 receipt, and benchmark dossier audit."""
    return run_data_health_audit()


@app.get("/v1/civic/projects")
def civic_projects_list(request: Request) -> list[dict[str, Any]]:
    """List team-shared, org-scoped, and user-private PostGIS civic projects & watchlists."""
    user = _resolve_current_user(request)
    return list_civic_projects(
        current_user_email=user["email"] if user else None,
        current_org_id=user.get("org_id") if user else None,
    )


@app.post("/v1/civic/projects")
def civic_projects_create(req: CivicProjectCreateRequest, request: Request) -> dict[str, Any]:
    """Create a named team, org-scoped, or private civic watchlist project in PostGIS."""
    user = _resolve_current_user(request)
    try:
        return create_civic_project(
            name=req.name,
            description=req.description,
            ward_focus=req.ward_focus,
            owner_email=user["email"] if user else None,
            org_id=user.get("org_id") if user else None,
            visibility=req.visibility,
            alert_frequency=req.alert_frequency,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/civic/projects/{project_id}")
def civic_project_get(project_id: str, request: Request) -> dict[str, Any]:
    """Get a single civic project and all pinned items."""
    user = _resolve_current_user(request)
    try:
        return get_civic_project(
            project_id,
            current_user_email=user["email"] if user else None,
            current_org_id=user.get("org_id") if user else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/v1/civic/projects/{project_id}")
def civic_project_delete(project_id: str) -> dict[str, Any]:
    """Delete a saved civic project."""
    if not delete_civic_project(project_id):
        raise HTTPException(status_code=404, detail=f"Civic project '{project_id}' not found.")
    return {"deleted": True, "project_id": project_id}


@app.post("/v1/civic/projects/{project_id}/items")
def civic_project_add_item(project_id: str, req: CivicProjectItemCreateRequest) -> dict[str, Any]:
    """Pin a site, neighbourhood, application, or permit into a civic project."""
    try:
        return add_civic_project_item(
            project_id,
            item_type=req.item_type,
            label=req.label,
            subtitle=req.subtitle,
            lon=req.lon,
            lat=req.lat,
            ref_id=req.ref_id,
            notes=req.notes,
            tags=req.tags,
            metrics=req.metrics,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/v1/civic/projects/{project_id}/items/{item_id}")
def civic_project_remove_item(project_id: str, item_id: str) -> dict[str, Any]:
    """Remove an item from a civic project."""
    if not delete_civic_project_item(project_id, item_id):
        raise HTTPException(status_code=404, detail=f"Item '{item_id}' not found in '{project_id}'.")
    return {"deleted": True, "project_id": project_id, "item_id": item_id}


@app.get("/v1/civic/projects/{project_id}/brief.md")
def civic_project_brief_markdown(project_id: str, request: Request) -> Response:
    """Download a shareable Markdown Civic Project Brief."""
    user = _resolve_current_user(request)
    try:
        md = render_civic_project_markdown(
            project_id,
            current_user_email=user["email"] if user else None,
            current_org_id=user.get("org_id") if user else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=md,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="civic-project-{project_id}.md"'},
    )


@app.get("/v1/civic/projects/{project_id}/digest")
def civic_project_digest_endpoint(
    project_id: str,
    request: Request,
    days: int = Query(90, ge=1, le=365),
) -> dict[str, Any]:
    """Return newest planning filings and permits near items in a civic project."""
    user = _resolve_current_user(request)
    try:
        return get_project_change_digest(
            project_id,
            days=days,
            current_user_email=user["email"] if user else None,
            current_org_id=user.get("org_id") if user else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/v1/civic/projects/{project_id}/digest-preview")
def civic_project_digest_preview(
    project_id: str,
    request: Request,
    days: int = Query(7, ge=1, le=90),
) -> dict[str, Any]:
    """Render HTML & text weekly email digest preview for a pinned project."""
    user = _resolve_current_user(request)
    try:
        return render_project_digest_email(
            project_id,
            days=days,
            current_user_email=user["email"] if user else None,
            current_org_id=user.get("org_id") if user else None,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/v1/civic/ask")
def civic_copilot_ask(req: CivicAskRequest, request: Request) -> dict[str, Any]:
    """Answer natural-language planning, mobility, permit & parcel queries strictly from PostGIS."""
    user = _resolve_current_user(request)
    actor = user["email"] if user else (request.client.host if request.client else "anonymous")
    try:
        check_and_record_usage(
            actor_key=actor,
            org_id=user.get("org_id") if user else None,
            plan_tier=user.get("plan_tier", "free") if user else "free",
            event_type="copilot_ask",
        )
    except QuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    try:
        return ask_civic_copilot(req.question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/civic/digest")
def civic_citywide_digest(
    days: int = Query(30, ge=1, le=365),
    ward: str | None = Query(None),
) -> dict[str, Any]:
    """Return rolling civic change feed (newest AIC filings, building permits & high-impact closures)."""
    return get_civic_change_digest(days=days, ward=ward)


@app.post("/v1/auth/register")
def auth_register(req: AuthRegisterRequest, response: Response) -> dict[str, Any]:
    """Create a workspace user account (with personal/joined organization) and HttpOnly session cookie."""
    try:
        user, token = register_user(
            email=req.email,
            password=req.password,
            display_name=req.display_name,
            role=req.role,
            org_name=req.org_name,
            invite_code=req.invite_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    response.set_cookie(
        key="aster_session",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=14 * 86400,
        path="/",
    )
    return {"user": user, "token": token}


@app.post("/v1/auth/login")
def auth_login(req: AuthLoginRequest, response: Response) -> dict[str, Any]:
    """Sign in to workspace account and set an HttpOnly session cookie."""
    try:
        user, token = login_user(email=req.email, password=req.password)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    response.set_cookie(
        key="aster_session",
        value=token,
        httponly=True,
        samesite="lax",
        max_age=14 * 86400,
        path="/",
    )
    return {"user": user, "token": token}


@app.post("/v1/auth/logout")
def auth_logout(request: Request, response: Response) -> dict[str, Any]:
    """Revoke active session token and clear session cookie."""
    tok = _extract_session_token(request)
    logout_session(tok)
    response.delete_cookie("aster_session", path="/")
    return {"logged_out": True}


@app.get("/v1/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    """Return current authenticated workspace user or anonymous indicator."""
    user = _resolve_current_user(request)
    return {"authenticated": user is not None, "user": user}


@app.post("/v1/auth/password-reset/request")
def auth_password_reset_request(req: PasswordResetRequest) -> dict[str, Any]:
    """Generate a single-use password reset token (dispatched cleanly without leaking account existence)."""
    tok = request_password_reset(req.email)
    return {
        "requested": True,
        "dev_reset_token": tok if os.environ.get("WORLD_EXPOSE_RESET_TOKEN", "0") == "1" else None,
    }


@app.post("/v1/auth/password-reset/confirm")
def auth_password_reset_confirm(req: PasswordResetConfirmRequest) -> dict[str, Any]:
    """Confirm password reset using single-use token."""
    try:
        ok = confirm_password_reset(req.token, req.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not ok:
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token.")
    return {"reset": True}


@app.get("/v1/org/me")
def org_me(request: Request) -> dict[str, Any]:
    """Return active organization metadata and members for the signed-in user."""
    user = _resolve_current_user(request)
    if not user or not user.get("org_id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return get_org_summary(str(user["org_id"]))


@app.patch("/v1/org/branding")
def org_update_branding(req: OrgBrandingRequest, request: Request) -> dict[str, Any]:
    """Update white-label firm name, logo & accent printed on Pre-App Screening PDFs & Site Dossiers."""
    user = _resolve_current_user(request)
    if not user or not user.get("org_id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        return update_org_branding(
            str(user["org_id"]),
            req.brand_display_name,
            brand_logo_url=req.brand_logo_url,
            brand_accent_hex=req.brand_accent_hex,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/v1/org/invites")
def org_create_invite(req: OrgInviteRequest, request: Request) -> dict[str, Any]:
    """Generate a 7-day single-use team invite code for the user's organization."""
    user = _resolve_current_user(request)
    if not user or not user.get("org_id"):
        raise HTTPException(status_code=401, detail="Authentication required.")
    return create_org_invite(
        str(user["org_id"]),
        user["email"],
        invited_email=req.invited_email,
    )


@app.get("/v1/billing/plans")
def billing_plans() -> dict[str, Any]:
    """Return commercial pricing tiers and seat/quota entitlements."""
    return {"plans": list(PLAN_CATALOG.values())}


@app.post("/v1/billing/checkout")
def billing_checkout(req: CheckoutRequest, request: Request) -> dict[str, Any]:
    """Create a Stripe Checkout session (or Founding Partner contact response if Stripe keys unset)."""
    user = _resolve_current_user(request)
    if not user or not user.get("org_id"):
        raise HTTPException(status_code=401, detail="Sign in first to upgrade your organization plan.")
    return create_stripe_checkout_session(
        org_id=str(user["org_id"]),
        user_email=user["email"],
        plan_tier=req.plan_tier,
        success_url=req.success_url,
        cancel_url=req.cancel_url,
    )


@app.post("/v1/billing/webhook")
async def billing_webhook(request: Request) -> dict[str, Any]:
    """Verify Stripe webhook signature and apply subscription plan changes."""
    payload_bytes = await request.body()
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
    if secret:
        sig = request.headers.get("stripe-signature", "")
        if not verify_stripe_signature(payload_bytes, sig, secret):
            raise HTTPException(status_code=400, detail="Invalid Stripe signature.")
    try:
        event = json.loads(payload_bytes.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Malformed webhook JSON.") from exc
    return handle_stripe_webhook_event(event)


@app.post("/v1/admin/orgs/{org_id}/plan")
def admin_set_org_plan(org_id: str, req: AdminPlanRequest, request: Request) -> dict[str, Any]:
    """Admin-gated endpoint to provision Founding Partner Pilot or Enterprise tiers."""
    admin_tok = os.environ.get("WORLD_ADMIN_TOKEN", "").strip()
    supplied = (request.headers.get("x-admin-token") or "").strip()
    if not admin_tok or supplied != admin_tok:
        raise HTTPException(status_code=403, detail="Invalid or missing X-Admin-Token.")
    try:
        return set_org_plan(org_id=org_id, plan_tier=req.plan_tier, seat_limit=req.seat_limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/v1/civic/ttc/live")
def civic_ttc_live(
    route_id: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    force_refresh: bool = Query(False),
) -> dict[str, Any]:
    """Stream official live TTC GTFS-RT surface vehicle positions and service alerts."""
    return get_live_ttc_feed(
        route_id=route_id,
        west=west,
        south=south,
        east=east,
        north=north,
        force_refresh=force_refresh,
    )


@app.get("/v1/civic/traffic-cameras")
def civic_traffic_cameras(
    q: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    limit: int = Query(350, ge=1, le=600),
) -> dict[str, Any]:
    """Query City of Toronto RESCU Traffic Cameras from PostGIS."""
    return query_traffic_cameras(
        q=q,
        west=west,
        south=south,
        east=east,
        north=north,
        limit=limit,
    )


@app.get("/v1/civic/traffic-cameras/{camera_id}/snapshot.jpg")
def civic_traffic_camera_snapshot(camera_id: str) -> Response:
    """Proxy live JPEG snapshot from official City of Toronto RESCU camera registry."""
    try:
        jpg_bytes, ctype = fetch_camera_snapshot_bytes(camera_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"Live camera snapshot unavailable: {exc}") from exc
    return Response(
        content=jpg_bytes,
        media_type=ctype,
        headers={"Cache-Control": "public, max-age=20"},
    )


@app.get("/v1/civic/bikeshare-live")
def civic_bikeshare_live(
    force_refresh: bool = Query(False),
    limit: int = Query(1200, ge=1, le=2000),
) -> dict[str, Any]:
    """Return live Bike Share Toronto GBFS station availability."""
    return get_live_bikeshare_feed(force_refresh=force_refresh, limit=limit)


@app.get("/v1/civic/er-wait-times")
def civic_er_wait_times(
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    force_refresh: bool = Query(False),
) -> dict[str, Any]:
    """Return official Ontario Health (HQO) Emergency Department wait times across Toronto EDs."""
    return get_er_wait_times_summary(
        ward_number=ward,
        neighbourhood=neighbourhood,
        force_refresh=force_refresh,
    )


@app.get("/v1/dashboard/sync-status")
def dashboard_sync_status(limit: int = Query(12, ge=1, le=50)) -> dict[str, Any]:
    """Return recent scheduled/manual open-data sync runs and SHA-256 receipt totals."""
    return get_sync_status(limit=limit)


@app.get("/v1/dashboard/jurisdictions")
def dashboard_jurisdictions() -> dict[str, Any]:
    """Return Canadian jurisdictions catalog and per-pillar coverage matrix."""
    return get_jurisdictions_catalog()


@app.get("/v1/dashboard/meta")
def dashboard_meta(jurisdiction: str = Query(DEFAULT_JURISDICTION_ID)) -> dict[str, Any]:
    """Return 25 wards GeoJSON, 158 neighbourhoods, jurisdictions, individual years, and dataset provenance receipts."""
    return get_dashboard_meta(jurisdiction_id=jurisdiction)


@app.get("/v1/dashboard/ask")
def dashboard_ask(
    q: str = Query(..., min_length=1, max_length=320),
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    pillar: str | None = Query(None),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    """Answer natural-language civic questions strictly from verified Postgres records."""
    return answer_civic_question(
        q,
        jurisdiction_id=jurisdiction,
        pillar=pillar,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year=year,
    )


@app.get("/v1/dashboard/compare-years")
def dashboard_compare_years(
    year_a: int = Query(..., ge=1990, le=2035),
    year_b: int = Query(..., ge=1990, le=2035),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
) -> dict[str, Any]:
    """Compare two individual years side-by-side across all civic pillars."""
    return get_year_comparison(
        year_a=year_a,
        year_b=year_b,
        ward_number=ward,
        neighbourhood=neighbourhood,
    )


@app.get("/v1/dashboard/overview")
def dashboard_overview(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    """Return cross-pillar executive KPIs, 25-ward & 158-neighbourhood scorecards, live ops strip, and real signals."""
    return get_dashboard_overview(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/roads")
def dashboard_roads(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_roads(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/transit")
def dashboard_transit(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_transit(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/waste")
def dashboard_waste(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_waste(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/infrastructure")
def dashboard_infrastructure(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_infrastructure(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/hospitals")
def dashboard_hospitals(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_hospitals(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/parks")
def dashboard_parks(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_parks(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/safety")
def dashboard_safety(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_safety(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/housing")
def dashboard_housing(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_housing(jurisdiction_id=jurisdiction, ward_number=ward, neighbourhood=neighbourhood, year_from=year_from, year_to=year_to)


@app.get("/v1/dashboard/climate")
def dashboard_climate(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_climate(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/renters")
def dashboard_renters(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_renters(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/finances")
def dashboard_finances(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_finances(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/education")
def dashboard_education(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_education(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/governance")
def dashboard_governance(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_governance(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/civic/climate-live")
def civic_climate_live(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    force_refresh: bool = Query(False),
) -> dict[str, Any]:
    return get_live_climate_snapshot(jurisdiction_id=jurisdiction, force_refresh=force_refresh)


@app.get("/v1/dashboard/locate")
def dashboard_locate(
    q: str | None = Query(None, max_length=200),
    lon: float | None = Query(None, ge=-180.0, le=180.0),
    lat: float | None = Query(None, ge=-90.0, le=90.0),
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
) -> dict[str, Any]:
    if jurisdiction and jurisdiction != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, locate_city_area
        if jurisdiction in MUNICIPAL_CITIES:
            return locate_city_area(jurisdiction, q or "", lon=lon, lat=lat)
    if lon is not None and lat is not None:
        return locate_toronto_point(lon, lat)
    return locate_toronto_area(q or "")


@app.get("/v1/dashboard/address-dossier")
def dashboard_address_dossier(
    q: str | None = Query(None, max_length=200),
    lon: float | None = Query(None),
    lat: float | None = Query(None),
    label: str | None = Query(None, max_length=200),
) -> dict[str, Any]:
    if lon is not None and lat is not None:
        return get_toronto_point_dossier(lon, lat, label=label)
    if q and q.strip():
        return get_toronto_address_dossier(q)
    return {
        "matched": False,
        "query": "",
        "location": None,
        "anchor_source": None,
        "nearby": None,
        "report_card": None,
        "message": "Provide q or lon & lat.",
    }


@app.get("/v1/civic/twin-layers")
def civic_twin_layers(
    layers: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    limit: int = Query(1200, ge=1, le=5000),
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
) -> dict[str, Any]:
    layer_list = [s.strip() for s in layers.split(",") if s.strip()] if layers else None
    bbox = (
        (west, south, east, north)
        if None not in (west, south, east, north)
        else None
    )
    if jurisdiction and jurisdiction != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_city_map_layers
        if jurisdiction in MUNICIPAL_CITIES:
            return get_city_map_layers(jurisdiction, layers=layer_list, bbox=bbox, limit_per_layer=limit)
    return get_civic_twin_layers(layers=layer_list, bbox=bbox, limit_per_layer=limit)


@app.get("/v1/civic/ward-metric-overlay")
def civic_ward_metric_overlay(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
) -> dict[str, Any]:
    if jurisdiction and jurisdiction != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_city_ward_overlay
        if jurisdiction in MUNICIPAL_CITIES:
            return get_city_ward_overlay(jurisdiction)
    return get_ward_civic_metric_overlay()


@app.get("/v1/dashboard/report-card")
def dashboard_report_card(
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
) -> dict[str, Any]:
    return get_area_report_card(ward_number=ward, neighbourhood=neighbourhood)


@app.get("/v1/dashboard/compare-areas")
def dashboard_compare_areas(
    level: str = Query("ward"),
    area_a: str = Query(...),
    area_b: str = Query(...),
) -> dict[str, Any]:
    return compare_two_areas(level=level, area_a=area_a, area_b=area_b)


@app.post("/v1/civic/sync")
def civic_sync_open_data(datasets: str = Query("cameras")) -> dict[str, Any]:
    """Run an idempotent live sync for supported City of Toronto Open Data datasets."""
    requested = [s.strip() for s in datasets.split(",") if s.strip()]
    return apply_live_open_data_sync(requested)


_DIST_WORLD_DIR = Path(ROOT_DIR) / "dist-world"
if os.environ.get("WORLD_SERVE_STATIC", "0") == "1" and (_DIST_WORLD_DIR / "world.html").exists():
    if (_DIST_WORLD_DIR / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(_DIST_WORLD_DIR / "assets")), name="world_assets")
    if (_DIST_WORLD_DIR / "cesium").exists():
        app.mount("/cesium", StaticFiles(directory=str(_DIST_WORLD_DIR / "cesium")), name="world_cesium")

    @app.get("/", include_in_schema=False)
    @app.get("/world.html", include_in_schema=False)
    def serve_world_entry() -> FileResponse:
        return FileResponse(str(_DIST_WORLD_DIR / "world.html"))
