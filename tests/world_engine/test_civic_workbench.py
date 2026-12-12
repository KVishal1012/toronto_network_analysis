"""Citywide Toronto Civic GIS Workbench Integration Tests.

Verifies real citywide datasets across all of Toronto (outside Yonge-Eglinton too):
  - 428k 3D buildings from DuckDB
  - 525k+ addresses & 25k+ AIC development applications
  - 1,000+ live citywide Toronto Road Restrictions
  - 247 Municipal Energy Facilities & 37 Ontario EWRB cohorts
  - Full Citywide Site Dossier & Citywide Shadow/Housing Yield at Downtown City Hall
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_civic_summary_returns_citywide_counts_and_facets() -> None:
    resp = client.get("/v1/civic/summary")
    assert resp.status_code == 200
    body = resp.json()
    counts = body["counts"]
    assert counts["buildings_3d_citywide"] > 400000
    assert counts["address_points"] > 500000
    assert counts["planning_applications"] > 20000
    assert counts["road_restrictions_citywide"] > 1000
    assert counts["energy_facilities"] == 247
    assert counts["energy_cohorts"] == 37
    assert len(body["facets"]["wards"]) >= 20
    assert len(body["facets"]["statuses"]) >= 5


def test_civic_buildings_streams_downtown_toronto_from_duckdb() -> None:
    resp = client.get(
        "/v1/civic/buildings",
        params={"west": -79.392, "south": 43.646, "east": -79.376, "north": 43.658, "limit": 500},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["zoom_required"] is False
    assert body["returned"] >= 100
    assert body["features"][0]["properties"]["feature_id"].startswith("citywide:")


def test_civic_applications_and_road_restrictions_filters() -> None:
    apps = client.get(
        "/v1/civic/applications",
        params={"status": "Under Review", "ward": "Toronto Centre", "limit": 25},
    )
    assert apps.status_code == 200
    apps_body = apps.json()
    assert apps_body["total_matching"] >= 10
    assert all(r["status"] == "Under Review" for r in apps_body["rows"])
    assert all(r["ward_name"] == "Toronto Centre" for r in apps_body["rows"])

    roads = client.get("/v1/civic/road-restrictions", params={"impact": "High", "limit": 50})
    assert roads.status_code == 200
    roads_body = roads.json()
    assert roads_body["total_matching"] >= 100
    assert all(r["max_impact"] == "High" for r in roads_body["rows"])

    energy = client.get("/v1/civic/energy")
    assert energy.status_code == 200
    energy_body = energy.json()
    assert energy_body["returned"] == 247
    assert len(energy_body["cohorts"]) == 37


def test_citywide_site_dossier_and_shadow_housing_work_downtown_toronto() -> None:
    # Toronto City Hall (Downtown Toronto — outside Yonge-Eglinton pilot!)
    lon, lat = -79.3839, 43.6534
    dos = client.get("/v1/civic/site-dossier", params={"lon": lon, "lat": lat})
    assert dos.status_code == 200
    dossier = dos.json()
    assert dossier["matched_address"] is not None
    assert dossier["lidar_elevation"]["elevation_cgvd2013_m"] is not None
    assert len(dossier["nearby_applications"]) >= 1
    assert len(dossier["nearby_civic_facilities"]) >= 1
    assert dossier["dossier_sha256"]
    assert "City of Toronto Site Dossier" in dossier["markdown"]

    shadow = client.post(
        "/v1/scenarios/shadow-housing",
        json={
            "lon": lon,
            "lat": lat,
            "width_m": 40.0,
            "depth_m": 30.0,
            "height_m": 135.0,
            "date_preset": "spring_equinox",
            "selected_hour": 12.0,
            "persist": False,
        },
    )
    assert shadow.status_code == 200
    sh = shadow.json()
    assert sh["housing_yield"]["estimated_total_units"] > 200
    assert sh["shaded_buildings_in_sweep"] >= 1
