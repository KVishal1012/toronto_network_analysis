"""Sprint B Signature Civic Simulator Tests.

Verifies:
  1. 3D Shadow, Sun-Access & Housing Yield Simulator (NOAA solar geometry, cast shadows,
     zoning height/FSI checks, pro-forma housing unit yield, EWRB GHG estimate, LiDAR TIN, FastAPI).
  2. 15-Minute City & EMS/Fire Accessibility Simulator (Walk 5/10/15m, Cycle 3/6/10m, EMS 2/4/6m
     network isochrones, road restriction slowdown monotonicity, civic facilities reachability, FastAPI).
"""
from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from world_engine.api.main import app
from world_engine.core.accessibility_sim import simulate_accessibility
from world_engine.core.shadow_housing import compute_solar_position, simulate_shadow_and_housing

client = TestClient(app)


def test_noaa_solar_position_seasonal_elevation_order_toronto() -> None:
    lat, lon = 43.7068, -79.3984
    summer_elev, _ = compute_solar_position(lat, lon, "2026-06-21", 12.5, -4)
    equinox_elev, _ = compute_solar_position(lat, lon, "2026-03-21", 12.5, -4)
    winter_elev, _ = compute_solar_position(lat, lon, "2026-12-21", 12.0, -5)

    assert summer_elev > equinox_elev > winter_elev
    assert 60.0 <= summer_elev <= 75.0
    assert 40.0 <= equinox_elev <= 52.0
    assert 18.0 <= winter_elev <= 26.0
    # Morning sun is East (<180), late afternoon sun is West (>180)
    _, am_az = compute_solar_position(lat, lon, "2026-06-21", 9.0, -4)
    _, pm_az = compute_solar_position(lat, lon, "2026-06-21", 17.0, -4)
    assert am_az < 130.0
    assert pm_az > 230.0


def test_shadow_and_housing_yield_simulator_and_api() -> None:
    prof = client.get("/v1/objects/building/bldg:2025-180190").json()
    lot_lon, lot_lat = prof["lon"], prof["lat"]

    r1 = simulate_shadow_and_housing(
        lon=lot_lon,
        lat=lot_lat,
        width_m=38.0,
        depth_m=28.0,
        height_m=120.0,
        date_preset="spring_equinox",
        selected_hour=12.0,
        persist=False,
    )
    r2 = simulate_shadow_and_housing(
        lon=lot_lon,
        lat=lot_lat,
        width_m=38.0,
        depth_m=28.0,
        height_m=120.0,
        date_preset="spring_equinox",
        selected_hour=12.0,
        persist=False,
    )
    assert r1.badge == "HYPOTHETICAL"
    assert r1.input_hash_sha256 == r2.input_hash_sha256
    assert len(r1.hourly_frames) == 10
    assert r1.selected_frame.shadow_area_m2 > 500.0
    assert r1.cumulative_sweep_area_m2 >= r1.selected_frame.shadow_area_m2
    assert r1.ground_elevation_cgvd2013_m is not None
    assert r1.zoning_code == "CR"
    assert r1.zoning_height_cap_m == 61.0
    assert r1.exceeds_zoning_height_cap is True

    mix = r1.housing_yield.unit_mix
    assert mix["studio_1br"] + mix["two_br"] + mix["three_br_family"] == r1.housing_yield.estimated_total_units
    assert r1.housing_yield.estimated_total_units > 100
    assert r1.housing_yield.estimated_annual_ghg_tonnes is not None

    resp = client.post(
        "/v1/scenarios/shadow-housing",
        json={
            "lon": lot_lon,
            "lat": lot_lat,
            "width_m": 38.0,
            "depth_m": 28.0,
            "height_m": 120.0,
            "date_preset": "winter_solstice",
            "selected_hour": 14.0,
            "persist": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["date_iso"] == "2026-12-21"
    assert body["selected_frame"]["shadow_area_m2"] > r1.selected_frame.shadow_area_m2

    with pytest.raises(ValueError):
        simulate_shadow_and_housing(lon=-79.10, lat=43.70, persist=False)


def test_accessibility_walk_cycle_ems_and_api() -> None:
    walk_res = simulate_accessibility(
        lon=-79.3985,
        lat=43.7066,
        origin_label="Yonge & Eglinton",
        mode="walk",
        include_road_restrictions=True,
        persist=False,
    )
    walk_repeat = simulate_accessibility(
        lon=-79.3985,
        lat=43.7066,
        origin_label="Yonge & Eglinton",
        mode="walk",
        include_road_restrictions=True,
        persist=False,
    )
    assert walk_res.input_hash_sha256 == walk_repeat.input_hash_sha256
    assert [b.minutes for b in walk_res.bands] == [5, 10, 15]
    # Monotonic band sizes & building coverage
    assert walk_res.bands[0].scenario_area_km2 <= walk_res.bands[1].scenario_area_km2 <= walk_res.bands[2].scenario_area_km2
    assert (
        walk_res.bands[0].scenario_buildings_reached
        <= walk_res.bands[1].scenario_buildings_reached
        <= walk_res.bands[2].scenario_buildings_reached
    )
    # Road restrictions never expand catchment vs baseline
    for band in walk_res.bands:
        assert band.scenario_area_km2 <= band.baseline_area_km2 + 1e-6

    assert len(walk_res.civic_destinations) >= 10
    assert any("Fire Station 134" in d.name for d in walk_res.civic_destinations)
    assert 0.0 <= walk_res.civic_access_score_scenario <= 100.0

    # EMS/Fire mode from Fire Station 134 during morning rush
    ems_resp = client.post(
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
    )
    assert ems_resp.status_code == 200
    ems = ems_resp.json()
    assert [b["minutes"] for b in ems["bands"]] == [2, 4, 6]
    assert ems["target_benchmark_min"] == 4
    assert ems["bands"][1]["scenario_area_km2"] <= ems["bands"][1]["baseline_area_km2"] + 1e-6
    assert ems["target_coverage_pct_scenario"] > 0.0

    # Cycle mode smoke check
    cycle_res = simulate_accessibility(
        lon=-79.3985,
        lat=43.7066,
        mode="cycle",
        include_road_restrictions=False,
        persist=False,
    )
    assert [b.minutes for b in cycle_res.bands] == [3, 6, 10]
    assert cycle_res.bands[2].scenario_area_km2 == cycle_res.bands[2].baseline_area_km2
