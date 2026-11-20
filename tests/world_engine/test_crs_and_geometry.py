"""CRS accuracy and geometry QA verification tests.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import math

from pyproj import Geod, Transformer

from world_engine.config import DEFAULT_SNAPSHOT_ID, DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection


def test_epsg_2952_metric_distance_matches_geodesic() -> None:
    """Verify EPSG:2952 planar distance agrees with WGS84 ellipsoid geodesic across Yonge-Eglinton."""
    to_metric = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True)
    geod = Geod(ellps="WGS84")

    # Yonge & Eglinton to Yonge & Davisville (~1.1 km)
    p1_ll = (-79.3984, 43.7068)
    p2_ll = (-79.3971, 43.6977)
    _, _, geod_dist_m = geod.inv(p1_ll[0], p1_ll[1], p2_ll[0], p2_ll[1])

    x1, y1 = to_metric.transform(*p1_ll)
    x2, y2 = to_metric.transform(*p2_ll)
    mtm_dist_m = math.hypot(x2 - x1, y2 - y1)

    assert abs(mtm_dist_m - geod_dist_m) < 0.5, f"Expected <0.5m delta, got {abs(mtm_dist_m - geod_dist_m):.3f}m"


def test_missing_heights_never_inferred_as_four_plus_storeys() -> None:
    """Ensure NULL building heights are never coerced to 0 or flagged as Class 4 (4+ storeys)."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)::int AS bad_rows
                FROM buildings_3d
                WHERE snapshot_id = %s
                  AND (
                      (max_height_m IS NULL AND estimated_four_plus_storeys = TRUE)
                      OR (max_height_m IS NOT NULL AND max_height_m <= 0)
                  )
                """,
                (DEFAULT_SNAPSHOT_ID,),
            )
            assert cur.fetchone()["bad_rows"] == 0


def test_all_loaded_geometries_are_valid_in_epsg_2952() -> None:
    """Verify PostGIS buildings and road edges are strictly valid EPSG:2952 geometries."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS total,
                    COUNT(*) FILTER (WHERE NOT ST_IsValid(footprint_2952) OR ST_SRID(footprint_2952) <> 2952)::int AS invalid_cnt
                FROM buildings_3d
                WHERE snapshot_id = %s
                """,
                (DEFAULT_SNAPSHOT_ID,),
            )
            b = cur.fetchone()
            assert b["total"] > 1000
            assert b["invalid_cnt"] == 0

            cur.execute(
                """
                SELECT
                    COUNT(*)::int AS total,
                    COUNT(*) FILTER (WHERE NOT ST_IsValid(geom_2952) OR ST_SRID(geom_2952) <> 2952 OR length_m <= 0)::int AS invalid_cnt
                FROM network_edges
                WHERE snapshot_id = %s
                """,
                (DEFAULT_SNAPSHOT_ID,),
            )
            e = cur.fetchone()
            assert e["total"] > 200
            assert e["invalid_cnt"] == 0
