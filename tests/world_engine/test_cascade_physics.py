"""Verification tests for Milestone 2: Live Road Restrictions & Time-Stepped Cascade Physics.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app


def test_road_restrictions_loads_real_yonge_eglinton_closures() -> None:
    client = TestClient(app)
    resp = client.get("/v1/road-restrictions")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["type"] == "FeatureCollection"
    assert body["returned"] >= 20
    assert body["receipt"]["sha256"] and len(body["receipt"]["sha256"]) == 64

    sources = {f["properties"]["source"] for f in body["features"]}
    assert any(s in sources for s in ("Toronto Water", "Toronto Hydro", "Other", "Transportation Services"))
    # Ensure XML JSON tabledata prefix was cleaned
    assert all(not s.startswith("{") for s in sources)
    # Ensure at least some pilot restrictions matched PostGIS network_edges
    assert any(len(f["properties"]["matched_edge_ids"]) > 0 for f in body["features"])


def test_cascade_physics_rush_hour_exceeds_overnight_spillover() -> None:
    client = TestClient(app)

    # 1. 08:15 AM (-15C winter rush hour)
    r_rush = client.post(
        "/v1/scenarios/cascade",
        json={
            "anomaly_id": "ANOM-YE-01",
            "minute_of_day": 8 * 60 + 15,
            "ambient_temp_c": -15.0,
            "include_road_restrictions": True,
        },
    )
    assert r_rush.status_code == 200, r_rush.text
    rush = r_rush.json()

    # 2. 02:30 AM (+20C summer overnight)
    r_night = client.post(
        "/v1/scenarios/cascade",
        json={
            "anomaly_id": "ANOM-YE-01",
            "minute_of_day": 2 * 60 + 30,
            "ambient_temp_c": 20.0,
            "include_road_restrictions": True,
        },
    )
    assert r_night.status_code == 200, r_night.text
    night = r_night.json()

    # Verify 7-step wave (0..30 min) & monotonic isolated pipe pressure bleed-down
    assert [s["t_min"] for s in rush["steps"]] == [0, 5, 10, 15, 20, 25, 30]
    pressures = [s["isolated_pipe_pressure_kpa"] for s in rush["steps"]]
    assert all(pressures[i] > pressures[i + 1] for i in range(len(pressures) - 1))

    # Rush hour congestion spillover must strictly exceed 02:30 AM overnight
    assert rush["steps"][-1]["congested_edge_count"] > night["steps"][-1]["congested_edge_count"]
    assert rush["congestion_reduction_pct_if_deferred_to_night"] > 0.0

    # Heating risk & dependent buildings
    assert rush["dependent_buildings_count"] > 0
    assert rush["winter_heating_risk_level"] == "CRITICAL"
    assert night["winter_heating_risk_level"] == "MODERATE"
    assert len(rush["input_hash_sha256"]) == 64


def test_cascade_respects_road_restrictions_toggle() -> None:
    client = TestClient(app)
    r_with = client.post(
        "/v1/scenarios/cascade",
        json={"anomaly_id": "ANOM-YE-01", "minute_of_day": 495, "ambient_temp_c": -12.0, "include_road_restrictions": True},
    ).json()
    r_without = client.post(
        "/v1/scenarios/cascade",
        json={"anomaly_id": "ANOM-YE-01", "minute_of_day": 495, "ambient_temp_c": -12.0, "include_road_restrictions": False},
    ).json()

    assert r_with["active_restrictions_applied"] >= 20
    assert r_without["active_restrictions_applied"] == 0
    assert r_with["input_hash_sha256"] != r_without["input_hash_sha256"]
