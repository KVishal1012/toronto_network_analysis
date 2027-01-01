"""Automated pytest suite for ASTER Phase 3: Multi-City Jurisdictions, Climate & Renters/Main Street."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_jurisdictions_catalog_and_coverage() -> None:
    resp = client.get("/v1/dashboard/jurisdictions")
    assert resp.status_code == 200
    data = resp.json()
    json.dumps(data, allow_nan=False)
    assert data["default_jurisdiction"] == "ca-on-toronto"
    assert data["total_jurisdictions"] >= 18
    assert set(data["groups"]) >= {"Toronto", "GTA", "Ontario", "Canada"}
    assert data["coverage_summary"]["live_climate_cities"] >= 15

    by_id = {j["jurisdiction_id"]: j for j in data["jurisdictions"]}
    assert by_id["ca-on-toronto"]["pillar_coverage"]["renters"] == "live"
    assert by_id["ca-on-toronto"]["pillar_coverage"]["climate"] == "live"
    assert by_id["ca-on-ottawa"]["pillar_coverage"]["climate"] == "federal_provincial"
    assert by_id["ca-on-ottawa"]["pillar_coverage"]["renters"] == "planned"
    assert by_id["ca-bc-vancouver"]["climate_months_synced"] >= 50


def test_climate_pillar_toronto_and_pan_canadian_cities() -> None:
    r_tor = client.get("/v1/dashboard/climate?jurisdiction=ca-on-toronto")
    assert r_tor.status_code == 200
    tor = r_tor.json()
    json.dumps(tor, allow_nan=False)
    assert tor["pillar"] == "climate"
    assert tor["coverage_status"] == "live"
    assert len(tor["kpis"]) == 4
    assert len(tor["annual_trend"]) >= 5
    assert len(tor["monthly_climate"]) >= 48
    assert len(tor["aqhi_live"]) >= 1
    assert len(tor["beach_water_quality"]["annual_summary"]) >= 5
    assert len(tor["city_benchmark"]) >= 15
    assert tor["provenance"]["climate"]["sha256_prefix"]

    for jid in ("ca-on-ottawa", "ca-bc-vancouver", "ca-ab-calgary", "ca-qc-montreal"):
        r_city = client.get(f"/v1/dashboard/climate?jurisdiction={jid}")
        assert r_city.status_code == 200, f"{jid} failed: {r_city.text}"
        payload = r_city.json()
        json.dumps(payload, allow_nan=False)
        assert payload["coverage_status"] == "federal_provincial"
        assert len(payload["kpis"]) == 4
        assert len(payload["annual_trend"]) >= 5
        assert payload["beach_water_quality"]["annual_summary"] == []


def test_climate_live_snapshot_endpoint() -> None:
    resp = client.get("/v1/civic/climate-live?jurisdiction=ca-on-toronto")
    assert resp.status_code == 200
    data = resp.json()
    json.dumps(data, allow_nan=False)
    assert data["jurisdiction_id"] == "ca-on-toronto"
    assert data["source_status"] == "live"
    assert len(data["aqhi_observations"]) >= 1


def test_renters_pillar_toronto_and_planned_non_toronto() -> None:
    r_tor = client.get("/v1/dashboard/renters")
    assert r_tor.status_code == 200
    tor = r_tor.json()
    json.dumps(tor, allow_nan=False)
    assert tor["pillar"] == "renters"
    assert tor["coverage_status"] == "live"
    assert len(tor["kpis"]) == 4
    assert len(tor["rentsafe_by_ward"]) == 25
    assert len(tor["rentsafe_buildings_table"]) > 100
    assert len(tor["str_by_ward"]) == 25
    assert len(tor["dinesafe_annual"]) >= 3
    assert len(tor["dinesafe_by_type"]) >= 5
    assert tor["provenance"]["rentsafe"]["sha256_prefix"]

    r_w10 = client.get("/v1/dashboard/renters?ward=10&year_from=2024&year_to=2025")
    assert r_w10.status_code == 200
    w10 = r_w10.json()
    json.dumps(w10, allow_nan=False)
    assert w10["scope"]["ward_number"] == 10

    r_nb = client.get("/v1/dashboard/renters?neighbourhood=Yonge-Eglinton")
    assert r_nb.status_code == 200
    nb = r_nb.json()
    json.dumps(nb, allow_nan=False)
    assert nb["scope"]["neighbourhood"] == "Yonge-Eglinton"
    assert nb["scope"]["containing_ward"] is not None

    r_ott = client.get("/v1/dashboard/renters?jurisdiction=ca-on-ottawa")
    assert r_ott.status_code == 200
    ott = r_ott.json()
    json.dumps(ott, allow_nan=False)
    assert ott["coverage_status"] == "planned"
    assert ott["kpis"] == []
    assert ott["coverage_notice"]["official_portal_url"] == "https://open.ottawa.ca"


def test_overview_non_toronto_honest_federal_coverage() -> None:
    resp = client.get("/v1/dashboard/overview?jurisdiction=ca-on-ottawa")
    assert resp.status_code == 200
    data = resp.json()
    json.dumps(data, allow_nan=False)
    assert data["coverage_status"] == "federal_provincial"
    assert data["jurisdiction"]["jurisdiction_id"] == "ca-on-ottawa"
    assert len(data["kpis"]) == 4
    assert data["ward_scorecard"] == []


def test_ask_civic_phase3_climate_and_renters() -> None:
    r1 = client.get("/v1/dashboard/ask", params={"q": "Summarize climate extremes and air quality", "jurisdiction": "ca-bc-vancouver"})
    assert r1.status_code == 200
    a1 = r1.json()
    json.dumps(a1, allow_nan=False)
    assert a1["intent"] == "pillar_summary"
    assert "Vancouver" in a1["headline"]
    assert len(a1["highlights"]) >= 3

    r2 = client.get("/v1/dashboard/ask", params={"q": "Summarize RentSafeTO, short-term rentals, and DineSafe"})
    assert r2.status_code == 200
    a2 = r2.json()
    json.dumps(a2, allow_nan=False)
    assert a2["intent"] == "pillar_summary"
    assert len(a2["highlights"]) == 4


def test_sync_status_all_sha256_verified() -> None:
    resp = client.get("/v1/dashboard/sync-status")
    assert resp.status_code == 200
    s = resp.json()
    assert s["total_datasets"] >= 70
    assert s["verified_sha256_count"] == s["total_datasets"]
