"""Lightweight Vercel Python ASGI Entrypoint for ASTER Civic Dashboard.

Exposes only the Civic Dashboard & live municipal/provincial feed endpoints
using pure psycopg + httpx + Pydantic + FastAPI (zero heavy geo binaries).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import os
from typing import Any

import psycopg
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from world_engine.core.bikeshare_live import get_live_bikeshare_feed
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
from world_engine.core.live_transit import get_live_ttc_feed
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
from world_engine.core.serverless_sync import (
    fetch_camera_snapshot_serverless,
    list_traffic_cameras_serverless,
)
from world_engine.db import get_connection

_DB_ENV_KEYS = (
    "WORLD_DATABASE_URL",
    "DATABASE_URL",
    "POSTGRES_URL",
    "POSTGRES_URL_NON_POOLING",
)


def _has_remote_db_env() -> bool:
    return any(bool((os.environ.get(key) or "").strip()) for key in _DB_ENV_KEYS)


app = FastAPI(
    title="ASTER Civic — Toronto Public Data Dashboard API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.exception_handler(psycopg.OperationalError)
async def _handle_db_unavailable(_request: Request, exc: psycopg.OperationalError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "error": "database_unavailable",
            "message": (
                "ASTER Civic database is not configured or temporarily unreachable. "
                "Attach Neon Postgres in Vercel Storage (DATABASE_URL / WORLD_DATABASE_URL) "
                "and run deploy/migrate_civic_to_neon.sh."
            ),
            "detail": str(exc).splitlines()[0][:240],
        },
    )


@app.get("/v1/health")
def health() -> dict[str, Any]:
    configured = _has_remote_db_env()
    if os.environ.get("VERCEL") and not configured:
        return {
            "status": "ok",
            "service": "aster-civic",
            "database_configured": False,
            "database_connected": False,
            "message": (
                "Attach Neon Postgres in Vercel Storage (DATABASE_URL / WORLD_DATABASE_URL) "
                "and run deploy/migrate_civic_to_neon.sh."
            ),
        }

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 AS ok")
                cur.fetchone()
        return {
            "status": "ok",
            "service": "aster-civic",
            "database_configured": True,
            "database_connected": True,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "degraded",
            "service": "aster-civic",
            "database_configured": configured or True,
            "database_connected": False,
            "error": str(exc).splitlines()[0][:240],
        }


@app.get("/v1/dashboard/jurisdictions")
def dashboard_jurisdictions() -> dict[str, Any]:
    return get_jurisdictions_catalog()


@app.get("/v1/dashboard/meta")
def dashboard_meta(jurisdiction: str = Query(DEFAULT_JURISDICTION_ID)) -> dict[str, Any]:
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
    return get_pillar_roads(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/transit")
def dashboard_transit(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_transit(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/waste")
def dashboard_waste(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_waste(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/infrastructure")
def dashboard_infrastructure(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_infrastructure(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/hospitals")
def dashboard_hospitals(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_hospitals(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/parks")
def dashboard_parks(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_parks(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/safety")
def dashboard_safety(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_safety(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


@app.get("/v1/dashboard/housing")
def dashboard_housing(
    jurisdiction: str = Query(DEFAULT_JURISDICTION_ID),
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    year_from: int | None = Query(None, ge=1990, le=2040),
    year_to: int | None = Query(None, ge=1990, le=2040),
) -> dict[str, Any]:
    return get_pillar_housing(
        jurisdiction_id=jurisdiction,
        ward_number=ward,
        neighbourhood=neighbourhood,
        year_from=year_from,
        year_to=year_to,
    )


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


@app.get("/v1/civic/traffic-cameras")
def civic_traffic_cameras(
    q: str | None = Query(None),
    limit: int = Query(350, ge=1, le=600),
) -> dict[str, Any]:
    return list_traffic_cameras_serverless(q=q, limit=limit)


@app.get("/v1/civic/traffic-cameras/{camera_id}/snapshot.jpg")
def civic_traffic_camera_snapshot(camera_id: str) -> Response:
    try:
        raw, ctype = fetch_camera_snapshot_serverless(camera_id)
        return Response(
            content=raw,
            media_type=ctype,
            headers={"Cache-Control": "public, max-age=15"},
        )
    except KeyError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=502, content={"error": f"Camera snapshot unavailable: {exc}"})


@app.get("/v1/dashboard/sync-status")
def dashboard_sync_status(limit: int = Query(12, ge=1, le=50)) -> dict[str, Any]:
    return get_sync_status(limit=limit)


@app.get("/v1/civic/er-wait-times")
def civic_er_wait_times(
    ward: int | None = Query(None, ge=1, le=25),
    neighbourhood: str | None = Query(None),
    force_refresh: bool = Query(False),
) -> dict[str, Any]:
    return get_er_wait_times_summary(
        ward_number=ward,
        neighbourhood=neighbourhood,
        force_refresh=force_refresh,
    )


@app.get("/v1/civic/bikeshare-live")
def civic_bikeshare_live(
    force_refresh: bool = Query(False),
    limit: int = Query(1200, ge=1, le=2000),
) -> dict[str, Any]:
    return get_live_bikeshare_feed(force_refresh=force_refresh, limit=limit)


@app.get("/v1/civic/ttc/live")
def civic_ttc_live(
    route_id: str | None = Query(None),
    west: float | None = Query(None),
    south: float | None = Query(None),
    east: float | None = Query(None),
    north: float | None = Query(None),
    force_refresh: bool = Query(False),
) -> dict[str, Any]:
    return get_live_ttc_feed(
        route_id=route_id,
        west=west,
        south=south,
        east=east,
        north=north,
        force_refresh=force_refresh,
    )
