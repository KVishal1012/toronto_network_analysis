"""Centralized configuration for the Toronto Urban & Subsurface Intelligence engine.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
WORLD_SOURCE_DIR = DATA_DIR / "world-source"
SCHEMA_PATH = ROOT_DIR / "docs" / "toronto-3d-intelligence" / "SCHEMA.sql"

METRIC_SRID = 2952  # NAD83(CSRS) / MTM zone 10 (metres)
DISPLAY_SRID = 4326  # WGS 84 (lon, lat)

TOOL_VERSION = "world_engine-0.1.0"
DEFAULT_SNAPSHOT_ID = "yonge-eglinton-2026-pilot-v1"
DEFAULT_TENANT_ID = "public_demo"

# Deterministic CSA Z662 / ASME B31.8S & Permit Encroachment Parameters
CSA_Z662_CORRIDOR_M = 200.0
CLASS4_HEIGHT_PROXY_M = 12.0  # Disclosed geometric proxy for 4+ storeys (~3 m/storey)
PERMIT_CRITICAL_RADIUS_M = 30.0  # Critical excavation / ground disturbance screening zone
PERMIT_ENCROACHMENT_RADIUS_M = 200.0  # Corridor encroachment screening zone
PIR_METRIC_CONSTANT = 0.00315334  # Exact SI conversion of 0.69 * d(in) * sqrt(p(psi)) -> metres


@dataclass(frozen=True)
class StudyArea:
    study_area_id: str
    name: str
    west: float
    south: float
    east: float
    north: float


YONGE_EGLINTON_PILOT = StudyArea(
    study_area_id="yonge-eglinton-pilot-v1",
    name="Yonge-Eglinton Midtown Pilot Corridor",
    west=-79.4120,
    south=43.6970,
    east=-79.3850,
    north=43.7160,
)


def get_database_url() -> str:
    """Return PostgreSQL/PostGIS DSN (checks hosted env vars before local fallback)."""
    for var in ("WORLD_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING"):
        val = (os.environ.get(var) or "").strip()
        if val:
            return val
    return "postgresql://127.0.0.1:5433/toronto_world"
