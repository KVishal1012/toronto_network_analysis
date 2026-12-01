"""Phase 1 Unified ASTER + Digital Twin Ontology Tests.

Verifies that Toronto Address Repository, Zoning By-law 569-2013 & Height Overlays,
Development Applications, Ontario EWRB Energy Cohorts & Facilities, 2023 LiDAR TIN
Elevation (CGVD2013), 360-degree Building Object resolution, and Zoning-aware 3D
What-If Tower Massing operate end-to-end against PostgreSQL/PostGIS and FastAPI.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_unified_search_returns_toronto_addresses_and_pipelines() -> None:
    resp = client.get("/v1/search", params={"q": "2300 Yonge"})
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) >= 1
    assert any(i["kind"] == "address" and "YONGE" in i["label"].upper() for i in items)

    pipe_resp = client.get("/v1/search", params={"q": "SEG-YE-EGLINTON"})
    assert pipe_resp.status_code == 200
    pipe_items = pipe_resp.json()
    assert any(i["kind"] == "pipeline" and i["id"] == "SEG-YE-EGLINTON-01" for i in pipe_items)


def test_lidar_tin_elevation_returns_verified_cgvd2013_metres() -> None:
    resp = client.get("/v1/terrain/elevation", params={"lon": -79.3984, "lat": 43.7068})
    assert resp.status_code == 200
    data = resp.json()
    assert data["vertical_datum"] == "CGVD2013"
    assert data["horizontal_crs"] == "EPSG:2952"
    assert data["elevation_cgvd2013_m"] is not None
    assert 140.0 <= data["elevation_cgvd2013_m"] <= 195.0
    assert data["source_sha256"]


def test_building_360_profile_links_aster_zoning_lidar_energy_and_pipeline() -> None:
    resp = client.get(
        "/v1/objects/building/bldg:2025-180190",
        params={"segment_id": "SEG-YE-EGLINTON-01"},
    )
    assert resp.status_code == 200
    prof = resp.json()
    assert prof["feature_id"] == "bldg:2025-180190"
    assert prof["zoning_code"] == "CR"
    assert prof["zoning_height_cap_m"] == 61.0
    assert prof["lidar_elevation"]["elevation_cgvd2013_m"] is not None
    assert prof["energy_benchmark"] is not None
    assert prof["energy_benchmark"]["reporting_year"] == 2024
    assert prof["distance_to_pipeline_m"] is not None


def test_planning_and_energy_layers_return_verified_collections() -> None:
    z = client.get("/v1/planning/zoning").json()
    assert z["type"] == "FeatureCollection"
    assert z["returned"] > 20

    apps = client.get("/v1/planning/applications").json()
    assert apps["type"] == "FeatureCollection"
    assert apps["returned"] > 10

    energy = client.get("/v1/energy/facilities").json()
    assert energy["type"] == "FeatureCollection"
    assert len(energy["cohorts"]) == 37


def test_proposed_massing_checks_zoning_cap_and_lidar_elevation() -> None:
    prof = client.get(
        "/v1/objects/building/bldg:2025-180190",
        params={"segment_id": "SEG-YE-EGLINTON-01"},
    ).json()

    resp = client.post(
        "/v1/scenarios/proposed-massing",
        json={
            "lon": prof["lon"],
            "lat": prof["lat"],
            "width_m": 38,
            "depth_m": 28,
            "height_m": 120,
            "segment_id": "SEG-YE-EGLINTON-01",
            "persist": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["badge"] == "HYPOTHETICAL"
    assert body["zoning_code"] == "CR"
    assert body["zoning_height_cap_m"] == 61.0
    assert body["exceeds_zoning_height_cap"] is True
    assert body["ground_elevation_cgvd2013_m"] is not None
    assert 140.0 <= body["ground_elevation_cgvd2013_m"] <= 195.0
