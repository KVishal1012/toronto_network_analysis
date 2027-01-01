"""Automated pytest suite for the Toronto Civic Operations Dashboard API & Official Data Integrity."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.ingest.audit_data_health import run_data_health_audit

client = TestClient(app)


def test_data_health_audit_includes_dashboard_tables() -> None:
    report = run_data_health_audit()
    assert report["status"] == "ok", f"Audit degraded: {[c for c in report['checks'] if not c['ok']]}"
    assert report["table_counts"]["toronto_wards"] == 25
    assert report["invalid_geometries"]["toronto_wards"] == 0
    assert report["invalid_geometries"]["civic_green_spaces"] == 0
    assert report["table_counts"]["civic_ksi_collisions"] > 5000
    assert report["table_counts"]["civic_ttc_delays"] > 100000
    assert report["table_counts"]["civic_311_monthly_summary"] > 50000
    assert report["table_counts"]["civic_health_facilities"] > 500
    assert report["table_counts"]["civic_street_trees_ward_summary"] > 1000


def test_dashboard_meta_and_provenance() -> None:
    resp = client.get("/v1/dashboard/meta")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["wards"]) == 25
    assert len(data["wards_geojson"]["features"]) == 25
    assert len(data["neighbourhoods"]) == 158
    assert len(data["neighbourhood_items"]) == 158
    assert len(data["neighbourhoods_geojson"]["features"]) == 158
    assert all(i.get("ward_number") is not None for i in data["neighbourhood_items"])
    assert len(data["datasets"]) >= 20
    assert all(d.get("sha256_prefix") for d in data["datasets"])


def test_dashboard_overview_and_all_pillars_citywide_and_filtered() -> None:
    endpoints = [
        "/v1/dashboard/overview",
        "/v1/dashboard/roads",
        "/v1/dashboard/transit",
        "/v1/dashboard/waste",
        "/v1/dashboard/infrastructure",
        "/v1/dashboard/hospitals",
        "/v1/dashboard/parks",
    ]
    for path in endpoints:
        r_city = client.get(path)
        assert r_city.status_code == 200, f"{path} failed: {r_city.text}"
        payload = r_city.json()
        # Enforce zero NaN / Infinity in serialized JSON
        json.dumps(payload, allow_nan=False)
        assert payload.get("kpis"), f"{path} returned empty KPIs"
        assert payload.get("provenance"), f"{path} missing provenance"

        r_w10 = client.get(f"{path}?ward=10&year_from=2024&year_to=2025")
        assert r_w10.status_code == 200, f"{path} ward filter failed: {r_w10.text}"
        w_payload = r_w10.json()
        json.dumps(w_payload, allow_nan=False)
        assert w_payload["scope"]["ward_number"] == 10

        r_nbhd = client.get(f"{path}?neighbourhood=Yonge-Eglinton")
        assert r_nbhd.status_code == 200, f"{path} neighbourhood filter failed: {r_nbhd.text}"
        n_payload = r_nbhd.json()
        json.dumps(n_payload, allow_nan=False)
        assert n_payload["scope"]["neighbourhood"] == "Yonge-Eglinton"
        assert n_payload["scope"].get("note")


def test_dashboard_overview_scorecard_has_25_wards() -> None:
    resp = client.get("/v1/dashboard/overview")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["ward_scorecard"]) == 25
    assert len(data["neighbourhood_scorecard"]) == 158
    assert len(data["signals"]) >= 3


def test_bikeshare_live_endpoint_schema() -> None:
    resp = client.get("/v1/civic/bikeshare-live?limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert data["source_status"] in ("live", "cached", "unavailable")
    assert "stations_total" in data["summary"]
    assert "bikes_available" in data["summary"]
    assert len(data["stations"]) <= 5


def test_er_wait_times_and_sync_status_endpoints() -> None:
    r_er = client.get("/v1/civic/er-wait-times")
    assert r_er.status_code == 200
    er = r_er.json()
    json.dumps(er, allow_nan=False)
    assert er["latest_period"] is not None
    assert len(er["hospitals_latest"]) == 16
    assert "PIA" in er["ontario_benchmark"]
    assert len(er["monthly_trend"]) >= 6

    r_hosp = client.get("/v1/dashboard/hospitals")
    assert r_hosp.status_code == 200
    hosp = r_hosp.json()
    assert len(hosp["er_wait_times"]["hospitals_latest"]) == 16

    r_sync = client.get("/v1/dashboard/sync-status")
    assert r_sync.status_code == 200
    sync_data = r_sync.json()
    assert sync_data["total_datasets"] >= 50
    assert sync_data["verified_sha256_count"] == sync_data["total_datasets"]
    assert len(sync_data["runs"]) >= 1


def test_meta_available_years_and_compare_years_endpoint() -> None:
    r_meta = client.get("/v1/dashboard/meta")
    assert r_meta.status_code == 200
    meta = r_meta.json()
    assert isinstance(meta.get("available_years"), list)
    assert 2025 in meta["available_years"]
    assert 2024 in meta["available_years"]
    assert "roads" in (meta.get("pillar_years") or {})
    assert "transit" in (meta.get("pillar_years") or {})

    for suffix in ("", "&ward=10", "&neighbourhood=Yonge-Eglinton"):
        resp = client.get(f"/v1/dashboard/compare-years?year_a=2025&year_b=2024{suffix}")
        assert resp.status_code == 200, f"compare-years failed ({suffix}): {resp.text}"
        payload = resp.json()
        json.dumps(payload, allow_nan=False)
        assert payload["year_a"] == 2025
        assert payload["year_b"] == 2024
        assert len(payload["metrics"]) >= 10
        assert len(payload["monthly_series"]["roads"]) == 12
        assert len(payload["monthly_series"]["roads_fatal"]) == 12
        assert len(payload["monthly_series"]["roads_ped"]) == 12
        assert len(payload["monthly_series"]["roads_cyc"]) == 12
        assert len(payload["monthly_series"]["transit"]) == 12
        assert len(payload["monthly_series"]["transit_subway"]) == 12
        assert len(payload["monthly_series"]["infrastructure_open"]) == 12
        assert len(payload["monthly_series"]["hospitals_er"]) == 12

    # Comparing 2025 vs 2022 now includes backfilled 311 requests in 2022, while ER wait times (2025+) remain null for 2022
    r_gap = client.get("/v1/dashboard/compare-years?year_a=2025&year_b=2022")
    assert r_gap.status_code == 200
    gap = r_gap.json()
    json.dumps(gap, allow_nan=False)
    sr_metric = next(m for m in gap["metrics"] if m["id"] == "infra_311_total")
    assert sr_metric["value_a"] is not None
    assert sr_metric["value_b"] is not None and sr_metric["value_b"] > 100_000
    assert sr_metric["has_both"] is True
    er_metric = next(m for m in gap["metrics"] if m["id"] == "hospitals_er_pia")
    assert er_metric["value_a"] is not None
    assert er_metric["value_b"] is None
    assert er_metric["has_both"] is False
    rider_metric = next(m for m in gap["metrics"] if m["id"] == "transit_ridership")
    assert rider_metric["value_a"] is not None
    assert len(gap["monthly_series"]["transit_ridership"]) == 12


def test_enriched_roads_transit_and_waste_datasets() -> None:
    r_roads = client.get("/v1/dashboard/roads")
    assert r_roads.status_code == 200
    roads = r_roads.json()
    json.dumps(roads, allow_nan=False)
    assert roads["cycling_summary"]["total_km"] > 100
    assert roads["cycling_summary"]["segments"] > 500
    assert roads["traffic_volumes"]["total_sites"] > 1000
    assert len(roads["traffic_volumes"]["busiest_corridors"]) > 0

    r_transit = client.get("/v1/dashboard/transit")
    assert r_transit.status_code == 200
    transit = r_transit.json()
    json.dumps(transit, allow_nan=False)
    assert len(transit["ridership_monthly"]) >= 24
    assert transit["ridership_latest"]["monthly_rides"] > 10_000_000
    assert any(m["mode"] == "lrt" for m in transit["by_mode"])

    r_waste = client.get("/v1/dashboard/waste")
    assert r_waste.status_code == 200
    waste = r_waste.json()
    json.dumps(waste, allow_nan=False)
    assert waste["park_waste_summary"]["total_sites"] > 1000
    assert waste["park_waste_summary"]["total_litter_bins"] > 1000
    assert len(waste["park_waste_summary"]["top_parks"]) > 0


def test_vercel_api_entrypoint_health_and_routes(monkeypatch) -> None:
    from api.index import app as vercel_app

    v_client = TestClient(vercel_app)
    r_ok = v_client.get("/v1/health")
    assert r_ok.status_code == 200
    ok_data = r_ok.json()
    assert ok_data["status"] == "ok"
    assert ok_data["database_connected"] is True

    # Simulate Vercel runtime before Neon Postgres is attached
    for key in ("WORLD_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "POSTGRES_URL_NON_POOLING"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    r_unconfigured = v_client.get("/v1/health")
    assert r_unconfigured.status_code == 200
    unconf = r_unconfigured.json()
    assert unconf["status"] == "ok"
    assert unconf["database_configured"] is False
    assert unconf["database_connected"] is False


def test_year_floor_2016_and_start_year_fallback() -> None:
    r_meta = client.get("/v1/dashboard/meta")
    assert r_meta.status_code == 200
    meta = r_meta.json()
    assert min(meta["available_years"]) >= 2016
    assert meta["pillar_years"]["parks"] == []
    for pname, yrs in meta["pillar_years"].items():
        assert all(int(y) >= 2016 for y in yrs), f"Pre-2016 year leaked in {pname}: {yrs}"

    # Year 2016 must have real non-zero records for Roads, Transit, Waste, Infrastructure (311), Hospitals
    for path in (
        "/v1/dashboard/roads?year_from=2016&year_to=2016",
        "/v1/dashboard/transit?year_from=2016&year_to=2016",
        "/v1/dashboard/waste?year_from=2016&year_to=2016",
        "/v1/dashboard/infrastructure?year_from=2016&year_to=2016",
        "/v1/dashboard/hospitals?year_from=2016&year_to=2016",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed: {resp.text}"
        payload = resp.json()
        json.dumps(payload, allow_nan=False)
        if path.startswith("/v1/dashboard/infrastructure"):
            assert len(payload["sr_monthly"]) >= 6
            assert int(payload["kpis"][0]["display_value"].replace(",", "")) > 0
        if path.startswith("/v1/dashboard/transit"):
            assert int(payload["kpis"][0]["display_value"].replace(",", "")) > 0
        if path.startswith("/v1/dashboard/waste"):
            assert len(payload["sw_311_monthly"]) >= 6

    # Requesting 2010 must fall back to the start year (>= 2016) instead of returning empty charts
    r_old = client.get("/v1/dashboard/infrastructure?year_from=2010&year_to=2010")
    assert r_old.status_code == 200
    old_infra = r_old.json()
    assert len(old_infra["sr_monthly"]) >= 6
    assert "starts in 2016" in (old_infra["scope"].get("note") or "").lower()

    # Hospitals requested in 2026 must fall back cleanly to 2025 for EMS metrics with a note
    r_h26 = client.get("/v1/dashboard/hospitals?year_from=2026&year_to=2026")
    assert r_h26.status_code == 200
    h26 = r_h26.json()
    assert len(h26["ems_response_trend"]) >= 1
    assert "2025" in (h26["scope"].get("note") or "")


def test_deep_dive_qa_parity_and_single_year_accuracy() -> None:
    # 1. Overview 311 total must match Infrastructure 311 total (including unmapped 2016-2017 legacy wards)
    ov_all = client.get("/v1/dashboard/overview").json()
    in_all = client.get("/v1/dashboard/infrastructure").json()
    ov_sr = next(k for k in ov_all["kpis"] if k["id"] == "infra_311")["display_value"]
    in_sr = next(k for k in in_all["kpis"] if k["id"] == "sr_total")["display_value"]
    assert ov_sr == in_sr

    ov_16 = client.get("/v1/dashboard/overview?year_from=2016&year_to=2016").json()
    in_16 = client.get("/v1/dashboard/infrastructure?year_from=2016&year_to=2016").json()
    ov_16_sr = next(k for k in ov_16["kpis"] if k["id"] == "infra_311")["display_value"]
    in_16_sr = next(k for k in in_16["kpis"] if k["id"] == "sr_total")["display_value"]
    assert ov_16_sr == in_16_sr == "406,291"
    assert in_16["highlighted_watermain_year"] == 2016
    assert next(k for k in in_16["kpis"] if k["id"] == "watermain")["display_value"] == "883"
    assert len(in_16["watermain_trend"]) >= 25

    # 2. Roads single-year returns 12 monthly points + speed-monitored busiest corridors,
    #    and excludes discontinued Ontario ASE speed cameras.
    roads_24 = client.get("/v1/dashboard/roads?year_from=2024&year_to=2024").json()
    assert len(roads_24["monthly_trend"]) == 12
    assert sum(m["fatal"] + m["non_fatal"] for m in roads_24["monthly_trend"]) > 0
    assert roads_24["traffic_volumes"]["busiest_corridors"][0]["avg_speed"] is not None
    roads_kpi_ids = {k["id"] for k in roads_24["kpis"]}
    roads_kpi_labels = {k["label"] for k in roads_24["kpis"]}
    assert "ase_cams" not in roads_kpi_ids
    assert "Speed Cameras" not in roads_kpi_labels
    assert "cycling_network" in roads_kpi_ids
    assert all(p.get("category") != "ASE Camera" for p in roads_24["map_points"])

    # 3. Transit top causes are case/alias deduplicated
    transit_all = client.get("/v1/dashboard/transit").json()
    causes = [c["cause"] for c in transit_all["top_causes"]]
    assert "ON DIVERSION" not in causes
    assert "OTHER" not in causes

    # 4. Waste collection schedule covers all 11 years 2016-2026 including 2023 & 2024
    waste_24 = client.get("/v1/dashboard/waste?year_from=2024&year_to=2024").json()
    sched_years = {int(r["year"]) for r in waste_24["schedule_by_year"]}
    assert {2016, 2023, 2024, 2025, 2026}.issubset(sched_years)
    assert waste_24["highlighted_year"] == 2024

    # 5. Hospitals single-year 2024 keeps full trend & reflects 2024 CTAS_1 KPI
    hosp_24 = client.get("/v1/dashboard/hospitals?year_from=2024&year_to=2024").json()
    assert len(hosp_24["ems_response_trend"]) >= 9
    assert hosp_24["highlighted_year"] == 2024
    ctas_kpi = next(k for k in hosp_24["kpis"] if k["id"] == "ems_ctas1")
    assert "(2024)" in ctas_kpi["sublabel"]


def test_grounded_civic_qa_ask_endpoint_and_vercel_parity() -> None:
    from api.index import app as vercel_app

    v_client = TestClient(vercel_app)
    queries = [
        ("Which hospital has the shortest ER wait time?", "er_wait_times", "hospitals"),
        ("Compare Ward 10 vs Ward 14", "compare_areas", "overview"),
        ("Which ward had the biggest drop in collisions from 2023 to 2024?", "compare_years", "roads"),
        ("Which ward has the most parkland?", "ranking_wards", "parks"),
        ("What are the top TTC delay causes?", "pillar_summary", "transit"),
        ("Summarize Yonge-Eglinton", "area_profile", "overview"),
        ("How many speed cameras are in Toronto?", "unsupported", "roads"),
    ]
    for q, exp_intent, exp_pillar in queries:
        r_main = client.get("/v1/dashboard/ask", params={"q": q})
        assert r_main.status_code == 200, f"/v1/dashboard/ask failed for '{q}': {r_main.text}"
        data = r_main.json()
        json.dumps(data, allow_nan=False)
        assert data["intent"] == exp_intent, f"Expected intent {exp_intent} for '{q}', got {data['intent']}"
        assert data["headline"] and data["answer"]
        assert data["sources"]
        if exp_pillar:
            assert data["navigate"]["pillar"] == exp_pillar

        r_vercel = v_client.get("/v1/dashboard/ask", params={"q": q})
        assert r_vercel.status_code == 200, f"Vercel /v1/dashboard/ask failed for '{q}': {r_vercel.text}"
        v_data = r_vercel.json()
        json.dumps(v_data, allow_nan=False)
        assert v_data["intent"] == exp_intent
        assert v_data["headline"] == data["headline"]


def test_bikeshare_ebikes_dynamic_cameras_and_serverless_schedule_sync(monkeypatch) -> None:
    from world_engine.core import bikeshare_live, civic_qa, serverless_sync
    from world_engine.db import get_connection
    from api.sync_civic import app as sync_app

    # 1. Bike Share Toronto GBFS v1 exposes e-bikes under num_bikes_available_types
    fake_info = {
        "data": {
            "stations": [
                {"station_id": "7000", "name": "Fort York / Capreol Ct", "lat": 43.6398, "lon": -79.3959, "capacity": 25},
                {"station_id": "7001", "name": "Wellesley Station", "lat": 43.6649, "lon": -79.3835, "capacity": 19},
            ]
        }
    }
    fake_status = {
        "data": {
            "stations": [
                {
                    "station_id": "7000",
                    "num_bikes_available": 14,
                    "num_bikes_available_types": {"mechanical": 11, "ebike": 3},
                    "num_docks_available": 11,
                    "is_renting": 1,
                },
                {
                    "station_id": "7001",
                    "num_bikes_available": 8,
                    "num_bikes_available_types": {"mechanical": 6, "ebike": 2},
                    "num_docks_available": 10,
                    "is_renting": 1,
                },
            ]
        }
    }
    monkeypatch.setattr(
        bikeshare_live,
        "_fetch_json",
        lambda url, timeout_s=8.0: fake_info if "station_information" in url else fake_status,
    )
    bs = bikeshare_live.get_live_bikeshare_feed(force_refresh=True, limit=10)
    assert bs["source_status"] == "live"
    assert bs["summary"]["bikes_available"] == 22
    assert bs["summary"]["ebikes_available"] == 5
    assert bs["summary"]["mechanical_available"] == 17
    # Clear synthetic monkeypatch state before subsequent tests
    bikeshare_live._STATE["payload"] = None
    bikeshare_live._STATE["status_ts"] = 0.0

    # 2. Speed-camera policy response reads traffic camera count dynamically (no hardcoded 336)
    monkeypatch.setattr(civic_qa, "_traffic_camera_count", lambda dsn=None: 412)
    qa_resp = civic_qa.answer_civic_question("Are there speed cameras in Toronto?")
    assert "412" in qa_resp["answer"]
    assert qa_resp["highlights"][1]["value"] == "412 live"

    # 3. Private schedule sync endpoint (api/sync_civic.py) executes sync & deduplicates executionId
    monkeypatch.setattr(
        serverless_sync,
        "sync_ontario_er_wait_times",
        lambda dsn=None: {"dataset": "ontario-health-ed-wait-times", "rows_upserted": 884},
    )
    monkeypatch.setattr(
        serverless_sync,
        "sync_traffic_cameras_serverless",
        lambda dsn=None: {"dataset": "toronto-traffic-cameras", "upserted": 336},
    )
    s_client = TestClient(sync_app)
    exec_id = "test_exec_idempotent_001"
    run_id = f"vercel-sched-{exec_id}"
    try:
        r1 = s_client.post("/", headers={"x-vercel-schedule-execution-id": exec_id})
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["status"] == "ok"
        assert d1["run_id"] == run_id
        assert set(d1["datasets_updated"]) == {"ontario-health-ed-wait-times", "toronto-traffic-cameras"}

        r2 = s_client.post("/", headers={"x-vercel-schedule-execution-id": exec_id})
        assert r2.status_code == 200
        assert r2.json()["status"] == "skipped_duplicate"
    finally:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM open_data_sync_runs WHERE run_id = %s", (run_id,))
            conn.commit()


def test_phase2_safety_housing_locate_report_card_compare_cameras_and_weekly_sync(monkeypatch) -> None:
    from api.index import app as vercel_app
    from api.sync_weekly import app as weekly_sync_app
    from world_engine.core import serverless_sync
    from world_engine.db import get_connection

    v_client = TestClient(vercel_app)

    # 1. Public Safety (/v1/dashboard/safety) — citywide, single-year & neighbourhood + Vercel parity
    r_saf = client.get("/v1/dashboard/safety")
    assert r_saf.status_code == 200, r_saf.text
    saf = r_saf.json()
    json.dumps(saf, allow_nan=False)
    assert saf["pillar"] == "safety"
    assert saf["kpis"] and saf["monthly_trend"] and saf["by_category"] and saf["by_premises"]
    assert len(saf["by_ward"]) == 25
    assert len(saf["by_neighbourhood"]) == 158
    r_saf_nbhd = client.get("/v1/dashboard/safety?neighbourhood=Yonge-Eglinton&year_from=2024&year_to=2024")
    assert r_saf_nbhd.status_code == 200
    assert r_saf_nbhd.json()["scope"]["neighbourhood"] == "Yonge-Eglinton"
    assert v_client.get("/v1/dashboard/safety?ward=10").status_code == 200

    # 2. Housing & Shelter (/v1/dashboard/housing) — citywide, ward & Vercel parity
    r_hsg = client.get("/v1/dashboard/housing")
    assert r_hsg.status_code == 200, r_hsg.text
    hsg = r_hsg.json()
    json.dumps(hsg, allow_nan=False)
    assert hsg["pillar"] == "housing"
    assert hsg["kpis"] and hsg["shelter_monthly"] and hsg["social_quarterly"]
    assert len(hsg["pipeline_by_ward"]) == 25
    assert hsg["map_points"]
    assert v_client.get("/v1/dashboard/housing?ward=10").status_code == 200

    # 3. Find My Neighbourhood / Ward / Postal / Address / GPS (/v1/dashboard/locate)
    r_loc_w = client.get("/v1/dashboard/locate", params={"q": "Ward 10"})
    assert r_loc_w.status_code == 200
    assert r_loc_w.json()["matched"] is True
    assert r_loc_w.json()["ward_number"] == 10
    assert r_loc_w.json()["lon"] is not None and r_loc_w.json()["lat"] is not None

    r_loc_n = v_client.get("/v1/dashboard/locate", params={"q": "Yonge-Eglinton"})
    assert r_loc_n.status_code == 200
    loc_n = r_loc_n.json()
    assert loc_n["matched"] is True
    assert loc_n["neighbourhood_name"] == "Yonge-Eglinton"
    assert loc_n["lon"] is not None and loc_n["lat"] is not None

    r_loc_fsa = client.get("/v1/dashboard/locate", params={"q": "M4W"})
    assert r_loc_fsa.status_code == 200
    loc_fsa = r_loc_fsa.json()
    assert loc_fsa["matched"] is True
    assert loc_fsa["ward_number"] is not None
    assert loc_fsa["lon"] is not None and loc_fsa["lat"] is not None

    r_loc_pc = client.get("/v1/dashboard/locate", params={"q": "M5V 2T6"})
    assert r_loc_pc.status_code == 200
    loc_pc = r_loc_pc.json()
    assert loc_pc["matched"] is True
    assert loc_pc["ward_number"] is not None

    r_loc_addr = client.get("/v1/dashboard/locate", params={"q": "100 Queen St W"})
    assert r_loc_addr.status_code == 200
    loc_addr = r_loc_addr.json()
    assert loc_addr["matched"] is True
    assert loc_addr["ward_number"] == 10

    r_loc_pt = v_client.get("/v1/dashboard/locate", params={"lon": -79.3984, "lat": 43.7068})
    assert r_loc_pt.status_code == 200
    loc_pt = r_loc_pt.json()
    assert loc_pt["matched"] is True
    assert loc_pt["neighbourhood_name"] == "Yonge-Eglinton"

    r_loc_out = v_client.get("/v1/dashboard/locate", params={"lon": -73.5673, "lat": 45.5017})
    assert r_loc_out.status_code == 200
    loc_out = r_loc_out.json()
    assert loc_out["matched"] is False
    assert loc_out["match_type"] == "outside_toronto"

    # 4. 8-Domain Report Card (/v1/dashboard/report-card)
    r_rc_w = client.get("/v1/dashboard/report-card", params={"ward": 10})
    assert r_rc_w.status_code == 200
    rc_w = r_rc_w.json()
    json.dumps(rc_w, allow_nan=False)
    assert rc_w["level"] == "ward"
    assert rc_w["ward_number"] == 10
    assert len(rc_w["metrics"]) >= 8

    r_rc_n = v_client.get("/v1/dashboard/report-card", params={"neighbourhood": "Yonge-Eglinton"})
    assert r_rc_n.status_code == 200
    rc_n = r_rc_n.json()
    assert rc_n["level"] == "neighbourhood"
    assert rc_n["neighbourhood_name"] == "Yonge-Eglinton"
    assert len(rc_n["metrics"]) >= 8

    # 5. Side-by-Side Area Comparison (/v1/dashboard/compare-areas)
    r_cmp = client.get("/v1/dashboard/compare-areas", params={"level": "ward", "area_a": "10", "area_b": "14"})
    assert r_cmp.status_code == 200
    cmp_d = r_cmp.json()
    json.dumps(cmp_d, allow_nan=False)
    assert cmp_d["level"] == "ward"
    assert len(cmp_d["metrics"]) >= 8
    assert v_client.get("/v1/dashboard/compare-areas", params={"level": "ward", "area_a": "10", "area_b": "14"}).status_code == 200

    # 6. Traffic Cameras Serverless Parity (/v1/civic/traffic-cameras)
    r_cam_main = client.get("/v1/civic/traffic-cameras", params={"limit": 5})
    r_cam_vercel = v_client.get("/v1/civic/traffic-cameras", params={"limit": 5})
    assert r_cam_main.status_code == 200
    assert r_cam_vercel.status_code == 200
    assert len(r_cam_vercel.json()["rows"]) == 5

    # 7. Ask ASTER Civic Phase 2 Public Safety & Housing Grounded Q&A
    r_qa_saf = client.get("/v1/dashboard/ask", params={"q": "What are the major crime trends in Toronto?"})
    assert r_qa_saf.status_code == 200
    qa_saf = r_qa_saf.json()
    assert qa_saf["intent"] == "pillar_summary"
    assert qa_saf["navigate"]["pillar"] == "safety"

    r_qa_hsg = client.get("/v1/dashboard/ask", params={"q": "What is the current affordable housing pipeline?"})
    assert r_qa_hsg.status_code == 200
    qa_hsg = r_qa_hsg.json()
    assert qa_hsg["intent"] == "pillar_summary"
    assert qa_hsg["navigate"]["pillar"] == "housing"

    # 8. Weekly Schedule Worker (api/sync_weekly.py) execution & executionId deduplication
    monkeypatch.setattr(
        serverless_sync,
        "sync_public_safety_tps",
        lambda dsn=None: {"dataset": "toronto-tps-major-crime", "monthly_rows": 645},
    )
    monkeypatch.setattr(
        serverless_sync,
        "sync_housing_toronto",
        lambda dsn=None: {"shelter_rows": 820, "pipeline_projects": 284},
    )
    monkeypatch.setattr(
        serverless_sync,
        "_refresh_ckan_metadata_receipts",
        lambda cur: ["toronto-ksi-collisions", "toronto-ttc-subway-delays"],
    )
    w_client = TestClient(weekly_sync_app)
    exec_id = "test_weekly_exec_idempotent_001"
    run_id = f"vercel-weekly-{exec_id}"
    try:
        rw1 = w_client.post("/", headers={"x-vercel-schedule-execution-id": exec_id})
        assert rw1.status_code == 200, rw1.text
        dw1 = rw1.json()
        assert dw1["status"] == "ok"
        assert dw1["run_id"] == run_id
        assert "toronto-tps-major-crime" in dw1["datasets_updated"]
        assert "toronto-shelter-flow" in dw1["datasets_updated"]

        rw2 = w_client.post("/", headers={"x-vercel-schedule-execution-id": exec_id})
        assert rw2.status_code == 200
        assert rw2.json()["status"] == "skipped_duplicate"
    finally:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM open_data_sync_runs WHERE run_id = %s", (run_id,))
            conn.commit()
