"""Sprint C Scale, Citywide Accessibility & Multi-Site Comparison Tests.

Verifies:
  1. Mapbox Vector Tiles (.pbf) via PostGIS ST_AsMVT & DuckDB buildings across Toronto
     (planning_applications + filter params, zoning_areas, energy_facilities, buildings, zoom/bounds guards).
  2. Citywide 15-Minute City & EMS/Fire Accessibility across Toronto neighborhoods outside
     the Yonge-Eglinton pilot (Downtown City Hall Walk, Scarborough Civic Centre EMS).
  3. Side-by-Side Watchlist Comparison API (POST /v1/civic/compare-sites) for 2-4 sites.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_vector_tiles_citywide_mvt_and_guards() -> None:
    # Downtown / Midtown Toronto at zoom 13 -> x=2289, y=2988
    apps = client.get("/v1/tiles/planning_applications/13/2289/2988.pbf")
    assert apps.status_code == 200
    assert apps.headers.get("content-type") == "application/vnd.mapbox-vector-tile"
    assert len(apps.content) > 500

    apps_filtered = client.get("/v1/tiles/planning_applications/13/2289/2988.pbf?status=Under+Review")
    assert apps_filtered.status_code == 200
    assert 0 < len(apps_filtered.content) < len(apps.content)

    zoning = client.get("/v1/tiles/zoning_areas/13/2289/2988.pbf")
    assert zoning.status_code == 200
    assert zoning.headers.get("content-type") == "application/vnd.mapbox-vector-tile"
    assert len(zoning.content) > 500

    energy = client.get("/v1/tiles/energy_facilities/12/1144/1494.pbf")
    assert energy.status_code == 200
    assert len(energy.content) > 100

    bldgs = client.get("/v1/tiles/buildings/14/4578/5976.pbf")
    assert bldgs.status_code == 200
    assert bldgs.headers.get("content-type") == "application/vnd.mapbox-vector-tile"
    assert len(bldgs.content) > 1000

    # Min-zoom guard for buildings (< 13 returns 204 No Content)
    bldgs_low_z = client.get("/v1/tiles/buildings/10/286/373.pbf")
    assert bldgs_low_z.status_code == 204

    # Out-of-Toronto tile returns 204 No Content
    far_away = client.get("/v1/tiles/planning_applications/13/0/0.pbf")
    assert far_away.status_code == 204

    # Unknown layer returns 404
    unknown = client.get("/v1/tiles/nonexistent/13/2289/2988.pbf")
    assert unknown.status_code == 404


def test_citywide_accessibility_downtown_and_scarborough() -> None:
    city_hall_resp = client.post(
        "/v1/scenarios/accessibility",
        json={
            "lon": -79.3839,
            "lat": 43.6534,
            "origin_label": "Toronto City Hall",
            "mode": "walk",
            "include_road_restrictions": True,
            "persist": False,
        },
    )
    assert city_hall_resp.status_code == 200
    ch = city_hall_resp.json()
    assert ch["coverage_scope"] == "toronto_citywide"
    assert [b["minutes"] for b in ch["bands"]] == [5, 10, 15]
    assert ch["bands"][0]["scenario_area_km2"] <= ch["bands"][1]["scenario_area_km2"] <= ch["bands"][2]["scenario_area_km2"]
    assert ch["bands"][2]["scenario_buildings_reached"] > 500
    assert ch["transit_stops_within_5min_baseline"] > 0
    assert 0.0 <= ch["civic_access_score_scenario"] <= 100.0

    scarb_resp = client.post(
        "/v1/scenarios/accessibility",
        json={
            "lon": -79.2578,
            "lat": 43.7731,
            "origin_label": "Scarborough Civic Centre",
            "mode": "ems_drive",
            "include_road_restrictions": True,
            "minute_of_day": 495,
            "persist": False,
        },
    )
    assert scarb_resp.status_code == 200
    sc = scarb_resp.json()
    assert sc["coverage_scope"] == "toronto_citywide"
    assert [b["minutes"] for b in sc["bands"]] == [2, 4, 6]
    assert sc["bands"][1]["scenario_buildings_reached"] > 100
    assert 0.0 <= sc["civic_access_score_scenario"] <= 100.0

    outside = client.post(
        "/v1/scenarios/accessibility",
        json={
            "lon": -79.10,
            "lat": 43.70,
            "origin_label": "Outside Toronto",
            "mode": "walk",
            "persist": False,
        },
    )
    assert outside.status_code == 400


def test_civic_compare_sites_api_and_validation() -> None:
    payload = {
        "sites": [
            {"lon": -79.3839, "lat": 43.6534, "label": "Toronto City Hall"},
            {"lon": -79.3984, "lat": 43.7068, "label": "Yonge & Eglinton"},
            {"lon": -79.2578, "lat": 43.7731, "label": "Scarborough Civic"},
        ]
    }
    resp = client.post("/v1/civic/compare-sites", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 3
    assert len(data["sites"]) == 3
    assert len(data["comparison_sha256"]) == 64
    assert "Toronto City Hall" in data["markdown"]
    assert "Zoning By-law 569-2013" in data["markdown"]
    for site in data["sites"]:
        assert "zoning" in site
        assert "lidar_elevation" in site
        assert isinstance(site["nearby_apps_count"], int)

    # Fewer than 2 or more than 4 sites fails Pydantic validation (422)
    too_few = client.post("/v1/civic/compare-sites", json={"sites": [payload["sites"][0]]})
    assert too_few.status_code == 422
    too_many = client.post(
        "/v1/civic/compare-sites",
        json={"sites": [*payload["sites"], payload["sites"][0], payload["sites"][1]]},
    )
    assert too_many.status_code == 422


def test_accessibility_calibration_guards() -> None:
    import sqlite3
    from world_engine.core.citywide_network import ensure_citywide_network_cache

    db_path = ensure_citywide_network_cache()
    con = sqlite3.connect(str(db_path))
    try:
        bad_ped = con.execute(
            "SELECT COUNT(*) FROM edges WHERE pedestrian_allowed = 1 AND (road_class LIKE '%EXPRESSWAY%' OR road_class LIKE '%RAMP%')"
        ).fetchone()[0]
        bad_lane = con.execute(
            "SELECT COUNT(*) FROM edges WHERE vehicle_allowed = 1 AND road_class LIKE '%LANEWAY%'"
        ).fetchone()[0]
        bad_class = con.execute(
            "SELECT COUNT(*) FROM edges WHERE road_class LIKE '%PENDING%' OR road_class LIKE '%GEOSTATISTICAL%'"
        ).fetchone()[0]
    finally:
        con.close()

    assert bad_ped == 0, f"Found {bad_ped} expressway/ramp edges allowing pedestrians"
    assert bad_lane == 0, f"Found {bad_lane} laneway edges allowing EMS/fire vehicles"
    assert bad_class == 0, f"Found {bad_class} unbuilt/geostatistical edges in network graph"

    # Fire Station 134 EMS should expand well past 4m to 6m (not clipped by pilot box) & zero transit_stops_5m
    fs_ems = client.post(
        "/v1/scenarios/accessibility",
        json={
            "lon": -79.39977,
            "lat": 43.70966,
            "origin_label": "Fire Station 134",
            "mode": "ems_drive",
            "include_road_restrictions": True,
            "minute_of_day": 495,
            "persist": False,
        },
    ).json()
    assert fs_ems["coverage_scope"] == "toronto_citywide"
    assert fs_ems["transit_stops_within_5min_scenario"] == 0
    assert fs_ems["bands"][2]["scenario_area_km2"] > fs_ems["bands"][1]["scenario_area_km2"] * 1.5

    # City Hall walk should see >= 8 nearby TTC stop points & higher score than suburban Scarborough site
    ch_walk = client.post(
        "/v1/scenarios/accessibility",
        json={"lon": -79.3839, "lat": 43.6534, "origin_label": "City Hall", "mode": "walk", "persist": False},
    ).json()
    sc_walk = client.post(
        "/v1/scenarios/accessibility",
        json={"lon": -79.30573, "lat": 43.77098, "origin_label": "Scarborough Site", "mode": "walk", "persist": False},
    ).json()
    assert ch_walk["transit_stops_within_5min_baseline"] >= 8
    assert ch_walk["civic_access_score_scenario"] > sc_walk["civic_access_score_scenario"]

    # Substations/garages should never be misclassified as transit_hub
    ye_walk = client.post(
        "/v1/scenarios/accessibility",
        json={"lon": -79.3984, "lat": 43.7068, "origin_label": "Yonge & Eglinton", "mode": "walk", "persist": False},
    ).json()
    hub_names = [d["name"] for d in ye_walk["civic_destinations"] if d["category"] == "transit_hub"]
    assert all("Substation" not in name and "Garage" not in name for name in hub_names)
