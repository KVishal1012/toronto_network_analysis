"""Seed an explicitly badged synthetic high-pressure urban gas pipeline corridor
under Yonge-Eglinton, snapped to real Toronto Centreline surface road edges.

NEVER represent these synthetic corridors as real utility blueprints. Every row
carries data_classification = 'synthetic_demo' and tenant_id = 'public_demo'.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from typing import Any

from shapely import wkt as shapely_wkt
from shapely.geometry import LineString, Point

from world_engine.config import DEFAULT_SNAPSHOT_ID, DEFAULT_TENANT_ID
from world_engine.db import get_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

SYNTHETIC_DATASET_ID = "synthetic-pipeline-ye-demo-v1"


def to_linestring_z(line_2d: LineString, z_depth_m: float) -> str:
    coords = [(float(x), float(y), float(z_depth_m)) for x, y in line_2d.coords]
    return LineString(coords).wkt


def seed_synthetic_corridor(
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Seed synthetic Eglinton & Yonge pipeline segments coupled to real surface road edges."""
    seed_signature = hashlib.sha256(f"{SYNTHETIC_DATASET_ID}:{snapshot_id}".encode("utf-8")).hexdigest()

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # Register synthetic dataset explicitly
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    licence_evidence_sha256, content_sha256, source_crs,
                    vertical_datum, quality_notes
                )
                VALUES (%s, %s, %s, NULL, %s, NULL, %s, 'EPSG:2952', 'Depth below local surface (synthetic)', %s)
                ON CONFLICT (dataset_id) DO UPDATE SET
                    content_sha256 = EXCLUDED.content_sha256,
                    quality_notes = EXCLUDED.quality_notes
                """,
                (
                    SYNTHETIC_DATASET_ID,
                    "Toronto Urban & Subsurface Intelligence (Synthetic Demo)",
                    "Synthetic Representative High-Pressure Urban Gas Main (Yonge-Eglinton)",
                    "All Rights Reserved — Synthetic Demo Asset",
                    seed_signature,
                    "SYNTHETIC DEMO DATA ONLY. Geometries follow public Toronto Centreline right-of-way for software demonstration; does NOT represent real Enbridge or utility blueprints.",
                ),
            )

            # Clean existing synthetic demo rows for idempotency
            cur.execute(
                "DELETE FROM integrity_anomalies WHERE snapshot_id = %s AND tenant_id = %s AND data_classification = 'synthetic_demo'",
                (snapshot_id, tenant_id),
            )
            cur.execute(
                "DELETE FROM pipeline_components WHERE snapshot_id = %s AND tenant_id = %s",
                (snapshot_id, tenant_id),
            )
            cur.execute(
                "DELETE FROM pipeline_segments WHERE snapshot_id = %s AND tenant_id = %s AND data_classification = 'synthetic_demo'",
                (snapshot_id, tenant_id),
            )

            # Query real Eglinton Ave and Yonge St edges near Yonge & Eglinton intersection
            cur.execute(
                """
                SELECT edge_id, street_name, length_m, ST_AsText(geom_2952) AS wkt,
                       ST_X(ST_Centroid(geom_2952)) AS cx, ST_Y(ST_Centroid(geom_2952)) AS cy
                FROM network_edges
                WHERE snapshot_id = %s
                  AND (UPPER(street_name) LIKE '%%EGLINTON AVE%%' OR UPPER(street_name) LIKE '%%YONGE ST%%')
                  AND length_m >= 40.0
                ORDER BY length_m DESC
                """,
                (snapshot_id,),
            )
            candidates = cur.fetchall()
            eglinton_edges = [r for r in candidates if "EGLINTON" in (r["street_name"] or "").upper()]
            yonge_edges = [r for r in candidates if "YONGE" in (r["street_name"] or "").upper()]

            if len(eglinton_edges) < 2 or len(yonge_edges) < 2:
                raise RuntimeError(
                    f"Insufficient real road edges found to anchor synthetic corridor "
                    f"(Eglinton={len(eglinton_edges)}, Yonge={len(yonge_edges)})"
                )

            # Sort Eglinton west->east and Yonge south->north; pick 2 representative central edges each
            eglinton_edges.sort(key=lambda r: r["cx"])
            yonge_edges.sort(key=lambda r: r["cy"])

            mid_e = len(eglinton_edges) // 2
            mid_y = len(yonge_edges) // 2
            chosen = [
                (
                    "SEG-YE-EGLINTON-01",
                    "Eglinton Ave High-Pressure Trunk (West Sector — Synthetic)",
                    eglinton_edges[max(0, mid_e - 1)],
                    406.4,   # 16-inch NPS
                    4200.0,  # 4200 kPa (~609 psi) -> PIR ~ 83.05m
                    9.5,
                    "CSA Z245.1 Gr 359",
                    1986,
                    2.4,
                    3,  # Reported Class 3 (designed so 3D audit can test Class 4 upgrade trigger!)
                ),
                (
                    "SEG-YE-EGLINTON-02",
                    "Eglinton Ave High-Pressure Trunk (East Sector — Synthetic)",
                    eglinton_edges[min(len(eglinton_edges) - 1, mid_e)],
                    406.4,
                    4200.0,
                    9.5,
                    "CSA Z245.1 Gr 359",
                    1986,
                    2.5,
                    4,
                ),
                (
                    "SEG-YE-YONGE-01",
                    "Yonge St Distribution Feeder (South Sector — Synthetic)",
                    yonge_edges[max(0, mid_y - 1)],
                    323.9,   # 12-inch NPS
                    2800.0,  # 2800 kPa (~406 psi) -> PIR ~ 54.05m
                    7.9,
                    "CSA Z245.1 Gr 290",
                    1992,
                    2.1,
                    3,
                ),
                (
                    "SEG-YE-YONGE-02",
                    "Yonge St Distribution Feeder (North Sector — Synthetic)",
                    yonge_edges[min(len(yonge_edges) - 1, mid_y)],
                    323.9,
                    2800.0,
                    7.9,
                    "CSA Z245.1 Gr 290",
                    1992,
                    2.2,
                    4,
                ),
            ]

            seeded_segments = []
            for (
                seg_id,
                corridor_name,
                edge,
                diam_mm,
                maop_kpa,
                wall_mm,
                grade,
                year,
                depth_m,
                rep_class,
            ) in chosen:
                line_2d = shapely_wkt.loads(edge["wkt"])
                line_3d_wkt = to_linestring_z(line_2d, -depth_m)

                cur.execute(
                    """
                    INSERT INTO pipeline_segments (
                        segment_id, snapshot_id, tenant_id, dataset_id, corridor_name,
                        data_classification, product_type, nominal_diameter_mm, maop_kpa,
                        wall_thickness_mm, material_grade, install_year, mean_depth_of_cover_m,
                        coupled_surface_edge_id, reported_class_location, geom_3d_2952
                    )
                    VALUES (%s, %s, %s, %s, %s, 'synthetic_demo', 'natural_gas', %s, %s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 2952))
                    RETURNING pir_m
                    """,
                    (
                        seg_id,
                        snapshot_id,
                        tenant_id,
                        SYNTHETIC_DATASET_ID,
                        corridor_name,
                        diam_mm,
                        maop_kpa,
                        wall_mm,
                        grade,
                        year,
                        depth_m,
                        edge["edge_id"],
                        rep_class,
                        line_3d_wkt,
                    ),
                )
                pir_m = float(cur.fetchone()["pir_m"])
                seeded_segments.append(
                    {
                        "segment_id": seg_id,
                        "coupled_surface_edge_id": edge["edge_id"],
                        "street_name": edge["street_name"],
                        "length_m": round(float(edge["length_m"]), 2),
                        "pir_m": round(pir_m, 2),
                    }
                )

                # Seed bounding isolation valves at both ends of each segment
                start_pt = Point(line_2d.coords[0][0], line_2d.coords[0][1], -depth_m)
                end_pt = Point(line_2d.coords[-1][0], line_2d.coords[-1][1], -depth_m)
                for suffix, pt, meas in (("V1", start_pt, 0.0), ("V2", end_pt, float(line_2d.length))):
                    cur.execute(
                        """
                        INSERT INTO pipeline_components (
                            component_id, segment_id, snapshot_id, tenant_id,
                            component_type, label, measure_m, geom_2952
                        )
                        VALUES (%s, %s, %s, %s, 'isolation_valve', %s, %s, ST_GeomFromText(%s, 2952))
                        ON CONFLICT (component_id) DO NOTHING
                        """,
                        (
                            f"VALVE-{seg_id}-{suffix}",
                            seg_id,
                            snapshot_id,
                            tenant_id,
                            f"Isolation Valve {seg_id} {suffix} (Synthetic)",
                            meas,
                            pt.wkt,
                        ),
                    )

            # Seed 2 representative ILI integrity anomalies (one requiring immediate Integrity Dig!)
            egl_line = shapely_wkt.loads(chosen[0][2]["wkt"])
            mid_egl = egl_line.interpolate(0.5, normalized=True)
            mid_egl_3d = Point(mid_egl.x, mid_egl.y, -2.4)

            cur.execute(
                """
                INSERT INTO integrity_anomalies (
                    anomaly_id, segment_id, snapshot_id, tenant_id, data_classification,
                    anomaly_type, measure_m, depth_pct, length_mm, estimated_repair_factor,
                    requires_integrity_dig, inspection_date, geom_2952
                )
                VALUES (%s, %s, %s, %s, 'synthetic_demo', 'metal_loss_external', %s, 62.0, 145.0, 1.08, TRUE, %s, ST_GeomFromText(%s, 2952))
                """,
                (
                    "ANOM-YE-01",
                    "SEG-YE-EGLINTON-01",
                    snapshot_id,
                    tenant_id,
                    round(egl_line.length * 0.5, 2),
                    date(2026, 9, 15),
                    mid_egl_3d.wkt,
                ),
            )

            yonge_line = shapely_wkt.loads(chosen[2][2]["wkt"])
            mid_yng = yonge_line.interpolate(0.45, normalized=True)
            mid_yng_3d = Point(mid_yng.x, mid_yng.y, -2.1)
            cur.execute(
                """
                INSERT INTO integrity_anomalies (
                    anomaly_id, segment_id, snapshot_id, tenant_id, data_classification,
                    anomaly_type, measure_m, depth_pct, length_mm, estimated_repair_factor,
                    requires_integrity_dig, inspection_date, geom_2952
                )
                VALUES (%s, %s, %s, %s, 'synthetic_demo', 'dent', %s, 4.2, 85.0, 0.84, FALSE, %s, ST_GeomFromText(%s, 2952))
                """,
                (
                    "ANOM-YE-02",
                    "SEG-YE-YONGE-01",
                    snapshot_id,
                    tenant_id,
                    round(yonge_line.length * 0.45, 2),
                    date(2026, 9, 15),
                    mid_yng_3d.wkt,
                ),
            )

        conn.commit()

    logging.info("Seeded %d synthetic pipeline segments and 2 anomalies", len(seeded_segments))
    return {"dataset_id": SYNTHETIC_DATASET_ID, "segments": seeded_segments, "anomalies": ["ANOM-YE-01", "ANOM-YE-02"]}


if __name__ == "__main__":
    seed_synthetic_corridor()
