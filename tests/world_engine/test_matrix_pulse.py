"""Verification tests for Milestone 1: Real-Data Matrix Pulse Engine.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.matrix_pulse import build_or_load_gtfs_pilot_schedule


def test_gtfs_schedule_extraction_has_real_yonge_eglinton_trips() -> None:
    """Verify real weekday TTC GTFS trajectories traversing Yonge-Eglinton bounds."""
    sched = build_or_load_gtfs_pilot_schedule()
    assert sched["reality_tier"] == "TIER 2 · SCHEDULED GTFS"
    assert sched["summary"]["weekday_trips_in_pilot"] > 500

    routes = {tr["route"] for tr in sched["trajectories"]}
    modes = {tr["mode"] for tr in sched["trajectories"]}
    assert "subway" in modes
    assert "bus" in modes
    assert "1" in routes  # Line 1 Yonge-University

    for tr in sched["trajectories"][:250]:
        assert tr["t0"] <= tr["t1"]
        assert len(tr["pts"]) >= 2


def test_matrix_transit_schedule_endpoint_returns_ogl_provenance() -> None:
    client = TestClient(app)
    resp = client.get("/v1/matrix/transit-schedule")
    assert resp.status_code == 200
    body = resp.json()
    assert body["reality_tier"] == "TIER 2 · SCHEDULED GTFS"
    assert "Open Government Licence" in body["source"]["licence"]
    assert len(body["trajectories"]) > 500


def test_matrix_telemetry_winter_rush_exceeds_summer_overnight() -> None:
    client = TestClient(app)

    # 08:15 AM (-15C winter cold snap rush hour)
    r_rush = client.get(
        "/v1/matrix/telemetry",
        params={"minute_of_day": 8 * 60 + 15, "ambient_temp_c": -15.0, "segment_id": "SEG-YE-EGLINTON-01"},
    )
    assert r_rush.status_code == 200, r_rush.text
    rush = r_rush.json()

    # 02:30 AM (+20C mild summer overnight)
    r_night = client.get(
        "/v1/matrix/telemetry",
        params={"minute_of_day": 2 * 60 + 30, "ambient_temp_c": 20.0, "segment_id": "SEG-YE-EGLINTON-01"},
    )
    assert r_night.status_code == 200, r_night.text
    night = r_night.json()

    assert rush["estimated_feeder_utilization_pct"] > night["estimated_feeder_utilization_pct"]
    assert rush["corridor_thermal_load_index"] > night["corridor_thermal_load_index"]
    assert rush["active_ttc_vehicles_now"] > night["active_ttc_vehicles_now"]
    assert "HIGH-IMPACT WINDOW" in rush["dig_window_advisory"]
    assert "OPTIMAL MAINTENANCE WINDOW" in night["dig_window_advisory"]
    assert len(rush["reality_tiers"]) == 3
    assert len(rush["input_hash_sha256"]) == 64
