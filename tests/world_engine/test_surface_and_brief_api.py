"""Verification tests for Phase 1 surface GeoJSON layers, metric PIR/corridor zones,
and SHA-256-signed Evidence Brief export.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.config import DEFAULT_SNAPSHOT_ID


def test_buildings_endpoint_with_segment_corridor_and_pir_flags() -> None:
    client = TestClient(app)
    resp = client.get(
        "/v1/buildings",
        params={"snapshot_id": DEFAULT_SNAPSHOT_ID, "segment_id": "SEG-YE-EGLINTON-01", "limit": 500},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["type"] == "FeatureCollection"
    assert body["segment_filter"] == "SEG-YE-EGLINTON-01"
    assert body["returned"] == 500
    f0 = body["features"][0]
    assert "in_pir" in f0["properties"]
    assert "in_200m_corridor" in f0["properties"]
    assert f0["geometry"]["type"] in ("Polygon", "MultiPolygon")


def test_roads_and_permits_endpoints_return_epsg4326_geojson() -> None:
    client = TestClient(app)

    r_roads = client.get("/v1/roads", params={"snapshot_id": DEFAULT_SNAPSHOT_ID})
    assert r_roads.status_code == 200
    roads = r_roads.json()
    assert roads["returned"] > 200
    lon, lat = roads["features"][0]["geometry"]["coordinates"][0]
    assert -80.0 < lon < -79.0 and 43.0 < lat < 44.0

    r_permits = client.get(
        "/v1/permits",
        params={"snapshot_id": DEFAULT_SNAPSHOT_ID, "segment_id": "SEG-YE-EGLINTON-01", "ground_disturbance_only": True},
    )
    assert r_permits.status_code == 200
    permits = r_permits.json()
    assert permits["returned"] > 50
    p0 = permits["features"][0]["properties"]
    assert p0["ground_disturbance_flag"] is True
    assert p0["distance_to_segment_m"] is not None


def test_pipelines_include_metric_pir_buffer_and_valves() -> None:
    client = TestClient(app)
    resp = client.get("/v1/pipelines")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["components"]) >= 8
    seg = data["features"][0]
    assert seg["zones"]["pir_buffer_4326"]["type"] in ("Polygon", "MultiPolygon")
    assert seg["zones"]["corridor_200m_4326"]["type"] in ("Polygon", "MultiPolygon")


def test_evidence_brief_export_is_deterministic_and_sha256_signed() -> None:
    client = TestClient(app)
    r1 = client.post(
        "/v1/brief/export",
        json={"segment_id": "SEG-YE-EGLINTON-01", "anomaly_id": "ANOM-YE-01"},
    )
    r2 = client.post(
        "/v1/brief/export",
        json={"segment_id": "SEG-YE-EGLINTON-01", "anomaly_id": "ANOM-YE-01"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    b1, b2 = r1.json(), r2.json()
    # Cryptographic brief hash must be 100% deterministic across runs for identical inputs
    assert b1["brief_sha256"] == b2["brief_sha256"]
    assert len(b1["brief_sha256"]) == 64
    assert "SYNTHETIC DEMO CORRIDOR" in b1["markdown"]
    assert "Open Government Licence – Toronto" in b1["markdown"]
    assert "ANOM-YE-01" in b1["markdown"]
    assert len(b1["dataset_receipts"]) >= 4
