"""Deterministic CSA Z662 Class Location, PIR Hazard Exposure, and Permit Encroachment Audits.

All distance calculations execute in PostgreSQL/PostGIS using EPSG:2952 (metres).
Zero values are invented or interpolated.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel

from world_engine.config import (
    CLASS4_HEIGHT_PROXY_M,
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    PERMIT_CRITICAL_RADIUS_M,
    PERMIT_ENCROACHMENT_RADIUS_M,
    TOOL_VERSION,
)
from world_engine.db import get_connection


class PermitHit(BaseModel):
    permit_id: str
    permit_num: str
    permit_type: str
    work_type: str | None
    status: str
    address: str | None
    ground_disturbance_flag: bool
    distance_m: float


class CorridorAuditResult(BaseModel):
    segment_id: str
    snapshot_id: str
    tenant_id: str
    corridor_name: str
    data_classification: str
    classification_badge: str
    nominal_diameter_mm: float
    maop_kpa: float
    pir_m: float
    reported_class_location: int | None
    recommended_class_location: int
    class_upgrade_review_triggered: bool
    corridor_half_width_m: float
    buildings_in_200m_corridor: int
    four_plus_storey_proxy_in_200m: int
    missing_height_buildings_in_200m: int
    buildings_in_pir: int
    four_plus_storey_proxy_in_pir: int
    active_permits_within_30m: int
    ground_disturbance_permits_within_30m: int
    active_permits_within_200m: int
    critical_permit_hits: list[PermitHit]
    watercourse_crossings: list[str]
    anomalies_count: int
    integrity_dig_required_count: int
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def compute_recommended_class(
    buildings_200m: int,
    four_plus_200m: int,
) -> int:
    """Deterministic CSA Z662 screening heuristic using 3D building massing proxies.

    - Class 4: Prevalence of 4+ storey buildings (screened as >= 10 structures >= 12.0m within 200m)
    - Class 3: >= 46 dwelling/building units within 200m corridor
    - Class 2: 11..45 buildings within 200m corridor
    - Class 1: <= 10 buildings within 200m corridor
    """
    if four_plus_200m >= 10:
        return 4
    if buildings_200m >= 46:
        return 3
    if buildings_200m >= 11:
        return 2
    return 1


def audit_corridor_class_location(
    segment_id: str,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> CorridorAuditResult:
    """Execute deterministic PostGIS CSA Z662 + PIR + Permit Encroachment audit."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT segment_id, snapshot_id, tenant_id, corridor_name, data_classification,
                       nominal_diameter_mm, maop_kpa, pir_m, reported_class_location
                FROM pipeline_segments
                WHERE segment_id = %s AND snapshot_id = %s AND tenant_id = %s
                """,
                (segment_id, snapshot_id, tenant_id),
            )
            seg = cur.fetchone()
            if not seg:
                raise KeyError(f"Pipeline segment not found: {segment_id} (snapshot={snapshot_id}, tenant={tenant_id})")

            pir_m = float(seg["pir_m"])

            # 1. Buildings within 200m CSA Z662 assessment corridor
            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS total_buildings,
                    COUNT(*) FILTER (WHERE b.estimated_four_plus_storeys)::int AS four_plus_count,
                    COUNT(*) FILTER (WHERE b.max_height_m IS NULL)::int AS missing_height_count
                FROM buildings_3d b
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE b.snapshot_id = %s
                  AND ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), %s)
                """,
                (segment_id, snapshot_id, tenant_id, snapshot_id, CSA_Z662_CORRIDOR_M),
            )
            b200 = cur.fetchone()

            # 2. Buildings intersecting deterministic Potential Impact Radius (PIR)
            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS total_pir_buildings,
                    COUNT(*) FILTER (WHERE b.estimated_four_plus_storeys)::int AS four_plus_pir
                FROM buildings_3d b
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE b.snapshot_id = %s
                  AND ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), p.pir_m)
                """,
                (segment_id, snapshot_id, tenant_id, snapshot_id),
            )
            bpir = cur.fetchone()

            # 3. Active Building Permits within 30m (critical) and 200m (encroachment)
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE ST_DWithin(bp.geom_2952, ST_Force2D(p.geom_3d_2952), %s))::int AS within_30m,
                    COUNT(*) FILTER (WHERE ST_DWithin(bp.geom_2952, ST_Force2D(p.geom_3d_2952), %s) AND bp.ground_disturbance_flag)::int AS gd_within_30m,
                    COUNT(*)::int AS within_200m
                FROM building_permits bp
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE bp.snapshot_id = %s
                  AND ST_DWithin(bp.geom_2952, ST_Force2D(p.geom_3d_2952), %s)
                """,
                (
                    PERMIT_CRITICAL_RADIUS_M,
                    PERMIT_CRITICAL_RADIUS_M,
                    segment_id,
                    snapshot_id,
                    tenant_id,
                    snapshot_id,
                    PERMIT_ENCROACHMENT_RADIUS_M,
                ),
            )
            p_counts = cur.fetchone()

            cur.execute(
                """
                SELECT
                    bp.permit_id, bp.permit_num, bp.permit_type, bp.work_type, bp.status,
                    bp.address, bp.ground_disturbance_flag,
                    ROUND(ST_Distance(bp.geom_2952, ST_Force2D(p.geom_3d_2952))::numeric, 2)::float AS distance_m
                FROM building_permits bp
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE bp.snapshot_id = %s
                  AND ST_DWithin(bp.geom_2952, ST_Force2D(p.geom_3d_2952), %s)
                ORDER BY distance_m ASC, bp.permit_id ASC
                LIMIT 25
                """,
                (segment_id, snapshot_id, tenant_id, snapshot_id, PERMIT_CRITICAL_RADIUS_M),
            )
            critical_hits = [PermitHit(**row) for row in cur.fetchall()]

            # 4. Watercourse crossings within 15m of centerline
            cur.execute(
                """
                SELECT COALESCE(f.name, f.feature_id) AS water_name
                FROM features f
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE f.snapshot_id = %s
                  AND f.feature_type = 'waterbody'
                  AND ST_DWithin(f.geom_2952, ST_Force2D(p.geom_3d_2952), 15.0)
                ORDER BY water_name
                """,
                (segment_id, snapshot_id, tenant_id, snapshot_id),
            )
            water_crossings = [r["water_name"] for r in cur.fetchall()]

            # 5. Linked integrity anomalies
            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS total_anomalies,
                    COUNT(*) FILTER (WHERE requires_integrity_dig)::int AS dig_required
                FROM integrity_anomalies
                WHERE segment_id = %s AND snapshot_id = %s AND tenant_id = %s
                """,
                (segment_id, snapshot_id, tenant_id),
            )
            anoms = cur.fetchone()

    buildings_200m = int(b200["total_buildings"])
    four_plus_200m = int(b200["four_plus_count"])
    recommended = compute_recommended_class(buildings_200m, four_plus_200m)
    reported = seg["reported_class_location"]
    upgrade_triggered = reported is not None and recommended > int(reported)

    badge = (
        "SYNTHETIC DEMO CORRIDOR"
        if seg["data_classification"] == "synthetic_demo"
        else ("CUSTOMER ASSET LAYER" if seg["data_classification"] == "customer_confidential" else "PUBLIC MACRO CORRIDOR")
    )

    hash_payload = json.dumps(
        {
            "segment_id": segment_id,
            "snapshot_id": snapshot_id,
            "tenant_id": tenant_id,
            "corridor_m": CSA_Z662_CORRIDOR_M,
            "pir_m": round(pir_m, 4),
            "tool_version": TOOL_VERSION,
        },
        sort_keys=True,
    )
    input_hash = hashlib.sha256(hash_payload.encode("utf-8")).hexdigest()

    disclosures = [
        f"Asset classification: {badge} ({seg['data_classification']}).",
        f"Class 4 building count uses a >= {CLASS4_HEIGHT_PROXY_M:.1f}m roof-height geometric proxy from Toronto 3D Massing (not verified interior floor counts; field verification required for regulatory CSA Z662 filings).",
        "Active Building Permits represent administrative municipal records, not confirmed physical excavation or Ontario One Call locates.",
        "TRCA regulated flood plain polygons are excluded pending commercial licensing; watercourse crossings reflect OGL-Toronto surface water layers only.",
    ]

    return CorridorAuditResult(
        segment_id=segment_id,
        snapshot_id=snapshot_id,
        tenant_id=tenant_id,
        corridor_name=seg["corridor_name"],
        data_classification=seg["data_classification"],
        classification_badge=badge,
        nominal_diameter_mm=float(seg["nominal_diameter_mm"]),
        maop_kpa=float(seg["maop_kpa"]),
        pir_m=round(pir_m, 2),
        reported_class_location=reported,
        recommended_class_location=recommended,
        class_upgrade_review_triggered=upgrade_triggered,
        corridor_half_width_m=CSA_Z662_CORRIDOR_M,
        buildings_in_200m_corridor=buildings_200m,
        four_plus_storey_proxy_in_200m=four_plus_200m,
        missing_height_buildings_in_200m=int(b200["missing_height_count"]),
        buildings_in_pir=int(bpir["total_pir_buildings"]),
        four_plus_storey_proxy_in_pir=int(bpir["four_plus_pir"]),
        active_permits_within_30m=int(p_counts["within_30m"]),
        ground_disturbance_permits_within_30m=int(p_counts["gd_within_30m"]),
        active_permits_within_200m=int(p_counts["within_200m"]),
        critical_permit_hits=critical_hits,
        watercourse_crossings=water_crossings,
        anomalies_count=int(anoms["total_anomalies"]),
        integrity_dig_required_count=int(anoms["dig_required"]),
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=disclosures,
    )
