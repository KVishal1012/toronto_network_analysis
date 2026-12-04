"""Sprint D Tests — Citywide Building Permits, 158 Neighbourhoods & Scenario History.

Verifies:
  1. Citywide Active Building Permits (192k geocoded rows, filters, cost/unit aggregates, MVT).
  2. 158 Toronto Neighbourhoods table, sorting, MVT choropleth tiles, and Executive Brief API.
  3. Citywide Site Dossier enrichment (neighbourhood name + nearby active building permits within 150 m).
  4. PostGIS Scenario History list & delete lifecycle (GET /v1/scenarios + DELETE /v1/scenarios/{id}).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_citywide_permits_and_mvt_tiles() -> None:
    res = client.get("/v1/civic/permits?limit=10")
    assert res.status_code == 200
    body = res.json()
    assert body["total_matching"] > 100000
    assert body["total_est_cost_m"] > 1000.0
    assert len(body["rows"]) == 10

    gd = client.get("/v1/civic/permits?ground_disturbance_only=true&min_cost=5000000&limit=5")
    assert gd.status_code == 200
    gd_body = gd.json()
    assert 0 < gd_body["total_matching"] < body["total_matching"]
    for row in gd_body["rows"]:
        assert row["ground_disturbance_flag"] is True
        assert row["est_const_cost"] >= 5000000

    pbf = client.get("/v1/tiles/permits/14/4578/5976.pbf")
    assert pbf.status_code == 200
    assert pbf.headers.get("content-type") == "application/vnd.mapbox-vector-tile"
    assert len(pbf.content) > 1000

    pbf_low = client.get("/v1/tiles/permits/10/286/373.pbf")
    assert pbf_low.status_code == 204


def test_toronto_neighbourhoods_brief_and_mvt() -> None:
    lst = client.get("/v1/civic/neighbourhoods?sort_by=under_review_apps")
    assert lst.status_code == 200
    data = lst.json()
    assert data["total"] == 158
    assert len(data["rows"]) == 158
    first = data["rows"][0]
    assert first["under_review_apps"] >= data["rows"][-1]["under_review_apps"]

    brief_resp = client.get("/v1/civic/neighbourhoods/174")
    assert brief_resp.status_code == 200
    brief = brief_resp.json()
    assert brief["area_code"] == "174"
    assert len(brief["brief_sha256"]) == 64
    assert brief["active_permits"] > 0
    assert "Brief SHA-256" in brief["markdown"]

    missing = client.get("/v1/civic/neighbourhoods/99999")
    assert missing.status_code == 404

    nbhd_pbf = client.get("/v1/tiles/neighbourhoods/11/572/747.pbf")
    assert nbhd_pbf.status_code == 200
    assert nbhd_pbf.headers.get("content-type") == "application/vnd.mapbox-vector-tile"
    assert len(nbhd_pbf.content) > 1000


def test_site_dossier_includes_neighbourhood_and_nearby_permits() -> None:
    dossier = client.get("/v1/civic/site-dossier?lon=-79.3839&lat=43.6534").json()
    assert dossier["neighbourhood_name"]
    assert dossier["neighbourhood_code"]
    assert isinstance(dossier["nearby_permits"], list)
    assert len(dossier["nearby_permits"]) > 0
    assert dossier["building_permits_within_50m"] >= 0


def test_scenario_history_persist_list_and_delete() -> None:
    created_resp = client.post(
        "/v1/scenarios/shadow-housing",
        json={
            "lon": -79.3839,
            "lat": 43.6534,
            "height_m": 110.0,
            "width_m": 34.0,
            "depth_m": 26.0,
            "label": "Sprint D History Test Study",
            "date_preset": "spring_equinox",
            "selected_hour": 12.0,
            "persist": True,
        },
    )
    assert created_resp.status_code == 200
    sid = created_resp.json()["scenario_id"]

    listed = client.get("/v1/scenarios?scenario_type=shadow_housing&limit=20").json()
    assert any(s["scenario_id"] == sid for s in listed)

    deleted = client.delete(f"/v1/scenarios/{sid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    after = client.get("/v1/scenarios?scenario_type=shadow_housing&limit=50").json()
    assert all(s["scenario_id"] != sid for s in after)
