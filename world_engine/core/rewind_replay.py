"""Phase 3 — Rewind & Replay Temporal Massing & CSA Z662 Encroachment Diff Engine.

Compares two observed 3D Massing snapshots in EPSG:2952 (e.g. 2018 vs 2025/2026),
reconciling footprints spatially (since historical shapefiles lack persistent IDs)
and separating genuine new construction / vertical tower redevelopments from minor
polygon boundary edits. Evaluates CSA Z662 Class Location progression along any
synthetic or Enterprise BYON pipeline segment.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel

from world_engine.config import (
    CLASS4_HEIGHT_PROXY_M,
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    TOOL_VERSION,
)
from world_engine.core.pipeline_audit import compute_recommended_class
from world_engine.db import get_connection

HISTORICAL_2018_SNAPSHOT_ID = "yonge-eglinton-2018-historical-v1"
VERTICAL_GROWTH_THRESHOLD_M = 6.0  # >= 6m (~2 storeys) vertical gain on an existing parcel = redevelopment


class SnapshotCorridorMetrics(BaseModel):
    snapshot_id: str
    total_study_buildings: int
    total_study_four_plus: int
    buildings_in_200m: int
    four_plus_in_200m: int
    buildings_in_pir: int
    four_plus_in_pir: int
    screened_class_location: int


class ChangedBuildingFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    properties: dict[str, Any]
    geometry: dict[str, Any]


class RewindDiffResponse(BaseModel):
    from_snapshot_id: str
    to_snapshot_id: str
    segment_id: str
    tenant_id: str
    data_classification: str
    pir_m: float
    from_metrics: SnapshotCorridorMetrics
    to_metrics: SnapshotCorridorMetrics
    net_buildings_200m_delta: int
    net_four_plus_200m_delta: int
    net_buildings_pir_delta: int
    class_location_changed: bool
    corridor_added_buildings: int
    corridor_vertical_redevelopments: int
    corridor_removed_footprints: int
    corridor_ambiguous_edits_flagged: int
    changed_features_4326: list[ChangedBuildingFeature]
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def _compute_snapshot_corridor_metrics(
    cur: Any,
    target_snapshot_id: str,
    pipe_wkt_2952: str,
    pir_m: float,
) -> SnapshotCorridorMetrics:
    cur.execute(
        """
        SELECT
            COUNT(*)::int AS total_study,
            COUNT(*) FILTER (WHERE estimated_four_plus_storeys)::int AS total_four_plus,
            COUNT(*) FILTER (
                WHERE ST_DWithin(footprint_2952, ST_GeomFromText(%s, 2952), %s)
            )::int AS b200,
            COUNT(*) FILTER (
                WHERE ST_DWithin(footprint_2952, ST_GeomFromText(%s, 2952), %s)
                  AND estimated_four_plus_storeys
            )::int AS fp200,
            COUNT(*) FILTER (
                WHERE ST_DWithin(footprint_2952, ST_GeomFromText(%s, 2952), %s)
            )::int AS bpir,
            COUNT(*) FILTER (
                WHERE ST_DWithin(footprint_2952, ST_GeomFromText(%s, 2952), %s)
                  AND estimated_four_plus_storeys
            )::int AS fppir
        FROM buildings_3d
        WHERE snapshot_id = %s
        """,
        (
            pipe_wkt_2952,
            CSA_Z662_CORRIDOR_M,
            pipe_wkt_2952,
            CSA_Z662_CORRIDOR_M,
            pipe_wkt_2952,
            pir_m,
            pipe_wkt_2952,
            pir_m,
            target_snapshot_id,
        ),
    )
    r = cur.fetchone()
    b200 = int(r["b200"])
    fp200 = int(r["fp200"])
    return SnapshotCorridorMetrics(
        snapshot_id=target_snapshot_id,
        total_study_buildings=int(r["total_study"]),
        total_study_four_plus=int(r["total_four_plus"]),
        buildings_in_200m=b200,
        four_plus_in_200m=fp200,
        buildings_in_pir=int(r["bpir"]),
        four_plus_in_pir=int(r["fppir"]),
        screened_class_location=compute_recommended_class(b200, fp200),
    )


def compare_corridor_snapshots(
    segment_id: str,
    from_snapshot_id: str = HISTORICAL_2018_SNAPSHOT_ID,
    to_snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> RewindDiffResponse:
    """Compare two 3D Massing snapshots along a pipeline segment's 200m corridor & PIR."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # Verify both snapshots exist
            cur.execute(
                "SELECT snapshot_id FROM snapshots WHERE snapshot_id IN (%s, %s)",
                (from_snapshot_id, to_snapshot_id),
            )
            found_snaps = {r["snapshot_id"] for r in cur.fetchall()}
            for req_s in (from_snapshot_id, to_snapshot_id):
                if req_s not in found_snaps:
                    raise KeyError(f"Snapshot not loaded in PostGIS: {req_s}")

            # Resolve pipeline geometry from to_snapshot_id (supports both synthetic_demo and newly uploaded BYON!)
            cur.execute(
                """
                SELECT segment_id, data_classification, pir_m,
                       ST_AsText(ST_Force2D(geom_3d_2952)) AS wkt_2d
                FROM pipeline_segments
                WHERE segment_id = %s AND snapshot_id = %s AND tenant_id = %s
                """,
                (segment_id, to_snapshot_id, tenant_id),
            )
            seg = cur.fetchone()
            if not seg:
                raise KeyError(f"Pipeline segment {segment_id} not found for tenant {tenant_id}")

            pipe_wkt = str(seg["wkt_2d"])
            pir_m = float(seg["pir_m"])
            data_class = str(seg["data_classification"])

            from_metrics = _compute_snapshot_corridor_metrics(cur, from_snapshot_id, pipe_wkt, pir_m)
            to_metrics = _compute_snapshot_corridor_metrics(cur, to_snapshot_id, pipe_wkt, pir_m)

            # Spatial footprint reconciliation inside 200m corridor (to_snapshot vs from_snapshot)
            cur.execute(
                """
                WITH pipe AS (
                    SELECT ST_GeomFromText(%s, 2952) AS g
                ),
                b_to AS (
                    SELECT
                        feature_id,
                        footprint_2952,
                        max_height_m,
                        estimated_four_plus_storeys,
                        ST_Area(footprint_2952) AS area_m2,
                        ST_DWithin(footprint_2952, (SELECT g FROM pipe), %s) AS in_pir
                    FROM buildings_3d
                    WHERE snapshot_id = %s
                      AND ST_DWithin(footprint_2952, (SELECT g FROM pipe), %s)
                )
                SELECT
                    bt.feature_id,
                    bt.max_height_m AS to_height_m,
                    bt.estimated_four_plus_storeys,
                    bt.in_pir,
                    COALESCE(m.overlap_ratio, 0.0) AS overlap_ratio,
                    m.from_height_m,
                    ST_AsGeoJSON(ST_Transform(bt.footprint_2952, 4326), 6)::json AS geom_4326
                FROM b_to bt
                LEFT JOIN LATERAL (
                    SELECT
                        (ST_Area(ST_Intersection(bt.footprint_2952, bf.footprint_2952)) / GREATEST(bt.area_m2, 0.1)) AS overlap_ratio,
                        bf.max_height_m AS from_height_m
                    FROM buildings_3d bf
                    WHERE bf.snapshot_id = %s
                      AND ST_Intersects(bt.footprint_2952, bf.footprint_2952)
                    ORDER BY ST_Area(ST_Intersection(bt.footprint_2952, bf.footprint_2952)) DESC
                    LIMIT 1
                ) m ON TRUE
                ORDER BY bt.feature_id
                """,
                (pipe_wkt, pir_m, to_snapshot_id, CSA_Z662_CORRIDOR_M, from_snapshot_id),
            )
            to_rows = cur.fetchall()

            # Count removed footprints in 200m corridor (present in from_snapshot, <15% covered in to_snapshot)
            cur.execute(
                """
                WITH pipe AS (
                    SELECT ST_GeomFromText(%s, 2952) AS g
                ),
                b_from AS (
                    SELECT feature_id, footprint_2952, ST_Area(footprint_2952) AS area_m2
                    FROM buildings_3d
                    WHERE snapshot_id = %s
                      AND ST_DWithin(footprint_2952, (SELECT g FROM pipe), %s)
                )
                SELECT COUNT(*)::int AS removed_cnt
                FROM b_from bf
                LEFT JOIN LATERAL (
                    SELECT (ST_Area(ST_Intersection(bf.footprint_2952, bt.footprint_2952)) / GREATEST(bf.area_m2, 0.1)) AS ov
                    FROM buildings_3d bt
                    WHERE bt.snapshot_id = %s
                      AND ST_Intersects(bf.footprint_2952, bt.footprint_2952)
                    ORDER BY ST_Area(ST_Intersection(bf.footprint_2952, bt.footprint_2952)) DESC
                    LIMIT 1
                ) m ON TRUE
                WHERE COALESCE(m.ov, 0.0) < 0.15
                """,
                (pipe_wkt, from_snapshot_id, CSA_Z662_CORRIDOR_M, to_snapshot_id),
            )
            removed_cnt = int(cur.fetchone()["removed_cnt"])

    added_cnt = 0
    vertical_cnt = 0
    ambiguous_cnt = 0
    changed_features: list[ChangedBuildingFeature] = []

    for r in to_rows:
        ov = float(r["overlap_ratio"] or 0.0)
        h_to = float(r["to_height_m"]) if r["to_height_m"] is not None else None
        h_from = float(r["from_height_m"]) if r["from_height_m"] is not None else None
        delta_h = round(h_to - h_from, 2) if (h_to is not None and h_from is not None) else None

        change_type: str | None = None
        if ov < 0.15:
            added_cnt += 1
            change_type = "added_building"
        elif delta_h is not None and delta_h >= VERTICAL_GROWTH_THRESHOLD_M:
            vertical_cnt += 1
            change_type = "vertical_redevelopment"
        elif ov < 0.65:
            ambiguous_cnt += 1

        if change_type is not None:
            changed_features.append(
                ChangedBuildingFeature(
                    id=r["feature_id"],
                    properties={
                        "feature_id": r["feature_id"],
                        "change_type": change_type,
                        "from_height_m": h_from,
                        "to_height_m": h_to,
                        "delta_height_m": delta_h,
                        "overlap_ratio": round(ov, 3),
                        "estimated_four_plus_storeys": bool(r["estimated_four_plus_storeys"]),
                        "in_pir": bool(r["in_pir"]),
                    },
                    geometry=r["geom_4326"],
                )
            )

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "segment_id": segment_id,
                "tenant_id": tenant_id,
                "from_snapshot_id": from_snapshot_id,
                "to_snapshot_id": to_snapshot_id,
                "corridor_m": CSA_Z662_CORRIDOR_M,
                "vertical_threshold_m": VERTICAL_GROWTH_THRESHOLD_M,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return RewindDiffResponse(
        from_snapshot_id=from_snapshot_id,
        to_snapshot_id=to_snapshot_id,
        segment_id=segment_id,
        tenant_id=tenant_id,
        data_classification=data_class,
        pir_m=round(pir_m, 2),
        from_metrics=from_metrics,
        to_metrics=to_metrics,
        net_buildings_200m_delta=to_metrics.buildings_in_200m - from_metrics.buildings_in_200m,
        net_four_plus_200m_delta=to_metrics.four_plus_in_200m - from_metrics.four_plus_in_200m,
        net_buildings_pir_delta=to_metrics.buildings_in_pir - from_metrics.buildings_in_pir,
        class_location_changed=to_metrics.screened_class_location != from_metrics.screened_class_location,
        corridor_added_buildings=added_cnt,
        corridor_vertical_redevelopments=vertical_cnt,
        corridor_removed_footprints=removed_cnt,
        corridor_ambiguous_edits_flagged=ambiguous_cnt,
        changed_features_4326=changed_features,
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=[
            "Historical 2018 vs. 2025/2026 footprints are reconciled via EPSG:2952 spatial overlap because 2018 shapefiles omit persistent building IDs.",
            f"Ambiguous boundary adjustments (15%–65% overlap with <{VERTICAL_GROWTH_THRESHOLD_M:.1f}m height delta: {ambiguous_cnt} structures) are explicitly quarantined from physical addition counts.",
            f"CSA Z662 Class 4 screening uses >= {CLASS4_HEIGHT_PROXY_M:.1f}m AVG_HEIGHT geometric proxy.",
        ],
    )
