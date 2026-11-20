"""Pipeline integrity formula, CSA Z662 Class Location, and classification badge tests.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import math

import pytest

from world_engine.config import DEFAULT_SNAPSHOT_ID, PIR_METRIC_CONSTANT
from world_engine.core.pipeline_audit import audit_corridor_class_location, compute_recommended_class
from world_engine.db import get_connection


@pytest.mark.parametrize(
    "diam_in,maop_psi",
    [
        (16.0, 609.158),   # 406.4 mm @ 4200 kPa
        (12.75, 406.106),  # 323.9 mm @ 2800 kPa
        (24.0, 1000.0),    # High-pressure transmission benchmark
    ],
)
def test_metric_pir_matches_imperial_asme_b31_8s(diam_in: float, maop_psi: float) -> None:
    """Verify metric PIR constant matches ASME B31.8S imperial PIR = 0.69 * d * sqrt(p)."""
    imperial_pir_m = 0.69 * diam_in * math.sqrt(maop_psi) * 0.3048
    diam_mm = diam_in * 25.4
    maop_kpa = maop_psi * 6.894757293168
    metric_pir_m = PIR_METRIC_CONSTANT * diam_mm * math.sqrt(maop_kpa)
    assert abs(metric_pir_m - imperial_pir_m) < 0.05


def test_postgis_generated_pir_matches_python_formula() -> None:
    """Verify PostGIS generated pir_m column agrees with exact ASME B31.8S metric formula."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT segment_id, nominal_diameter_mm, maop_kpa, pir_m, data_classification
                FROM pipeline_segments
                WHERE snapshot_id = %s
                """,
                (DEFAULT_SNAPSHOT_ID,),
            )
            rows = cur.fetchall()
            assert len(rows) >= 4
            for row in rows:
                expected = PIR_METRIC_CONSTANT * float(row["nominal_diameter_mm"]) * math.sqrt(float(row["maop_kpa"]))
                assert abs(float(row["pir_m"]) - expected) < 0.01
                assert row["data_classification"] == "synthetic_demo"


def test_csa_z662_class_location_thresholds() -> None:
    assert compute_recommended_class(buildings_200m=5, four_plus_200m=0) == 1
    assert compute_recommended_class(buildings_200m=25, four_plus_200m=2) == 2
    assert compute_recommended_class(buildings_200m=60, four_plus_200m=4) == 3
    assert compute_recommended_class(buildings_200m=80, four_plus_200m=12) == 4


def test_live_corridor_audit_surfaces_synthetic_badge_and_class4_upgrade() -> None:
    """Audit SEG-YE-EGLINTON-01 (seeded as reported Class 3 under dense Midtown Yonge-Eglinton)."""
    audit = audit_corridor_class_location("SEG-YE-EGLINTON-01", snapshot_id=DEFAULT_SNAPSHOT_ID)
    assert audit.data_classification == "synthetic_demo"
    assert audit.classification_badge == "SYNTHETIC DEMO CORRIDOR"
    assert audit.buildings_in_200m_corridor > 0
    assert audit.buildings_in_pir > 0
    assert audit.four_plus_storey_proxy_in_200m >= 10
    assert audit.recommended_class_location == 4
    assert audit.class_upgrade_review_triggered is True
    assert len(audit.input_hash_sha256) == 64
    assert any("12.0m roof-height geometric proxy" in d for d in audit.disclosures)
