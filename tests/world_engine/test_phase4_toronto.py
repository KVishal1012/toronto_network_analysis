"""Automated pytest suite for ASTER Phase 4: Toronto Finances, Education/Libraries, Governance & 13-Domain Report Card."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from world_engine.api.main import app

client = TestClient(app)


def test_finances_pillar_toronto_and_planned() -> None:
    r = client.get("/v1/dashboard/finances")
    assert r.status_code == 200
    d = r.json()
    json.dumps(d, allow_nan=False)
    assert d["pillar"] == "finances"
    assert d["coverage_status"] == "live"
    assert len(d["kpis"]) == 4
    assert len(d["operating_annual"]) >= 6
    assert len(d["operating_by_program"]) >= 20
    assert len(d["capital_by_program"]) >= 10
    assert d["provenance"]["operating"]["sha256_prefix"]

    r_ott = client.get("/v1/dashboard/finances?jurisdiction=ca-on-ottawa")
    assert r_ott.status_code == 200
    assert r_ott.json()["coverage_status"] == "federal_provincial"
    assert len(r_ott.json()["fir_annual"]) >= 4

    r_van = client.get("/v1/dashboard/finances?jurisdiction=ca-bc-vancouver")
    assert r_van.status_code == 200
    assert r_van.json()["coverage_status"] == "planned"


def test_education_pillar_citywide_ward_and_neighbourhood() -> None:
    r = client.get("/v1/dashboard/education")
    assert r.status_code == 200
    d = r.json()
    json.dumps(d, allow_nan=False)
    assert d["pillar"] == "education"
    assert d["coverage_status"] == "live"
    assert len(d["kpis"]) == 4
    assert len(d["childcare_by_ward"]) == 25
    assert len(d["schools_by_ward"]) == 25
    assert len(d["libraries_by_ward"]) == 25
    assert len(d["branches_table"]) >= 90
    assert len(d["library_annual"]) >= 5
    assert len(d["centres_table"]) >= 100
    assert d["provenance"]["childcare"]["sha256_prefix"]

    r_w10 = client.get("/v1/dashboard/education?ward=10")
    assert r_w10.status_code == 200
    json.dumps(r_w10.json(), allow_nan=False)
    assert r_w10.json()["scope"]["ward_number"] == 10

    r_nb = client.get("/v1/dashboard/education?neighbourhood=Yonge-Eglinton")
    assert r_nb.status_code == 200
    json.dumps(r_nb.json(), allow_nan=False)
    assert r_nb.json()["scope"]["neighbourhood"] == "Yonge-Eglinton"


def test_governance_pillar_council_lobbying_and_equity() -> None:
    r = client.get("/v1/dashboard/governance")
    assert r.status_code == 200
    d = r.json()
    json.dumps(d, allow_nan=False)
    assert d["pillar"] == "governance"
    assert d["coverage_status"] == "live"
    assert len(d["kpis"]) == 4
    assert len(d["council_annual"]) >= 5
    assert len(d["council_members"]) >= 25
    assert len(d["lobbyist_subjects"]) >= 10
    assert len(d["ward_311_equity"]) == 25
    assert d["provenance"]["council"]["sha256_prefix"]
    assert d["provenance"]["lobbyist"]["sha256_prefix"]


def test_upgraded_report_card_and_ask_civic_phase4() -> None:
    rc_w10 = client.get("/v1/dashboard/report-card?ward=10")
    assert rc_w10.status_code == 200
    w10 = rc_w10.json()
    json.dumps(w10, allow_nan=False)
    assert len(w10["metrics"]) >= 11
    ids = {m["id"] for m in w10["metrics"]}
    assert {"childcare_spaces", "schools_count", "library_branches", "rentsafe_avg_score"} <= ids

    rc_nb = client.get("/v1/dashboard/report-card?neighbourhood=Yonge-Eglinton")
    assert rc_nb.status_code == 200
    assert len(rc_nb.json()["metrics"]) >= 10

    for q in (
        "Summarize Toronto operating budget",
        "Summarize Toronto childcare, schools, and libraries",
        "Summarize City Council voting and lobbyist activity",
    ):
        resp = client.get("/v1/dashboard/ask", params={"q": q})
        assert resp.status_code == 200
        ans = resp.json()
        json.dumps(ans, allow_nan=False)
        assert ans["intent"] == "pillar_summary"
        assert len(ans["highlights"]) >= 3


def test_sync_status_all_sha256_verified_phase4() -> None:
    resp = client.get("/v1/dashboard/sync-status")
    assert resp.status_code == 200
    s = resp.json()
    assert s["total_datasets"] >= 77
    assert s["verified_sha256_count"] == s["total_datasets"]


def test_address_dossier_neighbourhood_and_ward() -> None:
    for query, exp_level in (("Yonge-Eglinton", "neighbourhood"), ("Ward 10", "ward")):
        resp = client.get("/v1/dashboard/address-dossier", params={"q": query})
        assert resp.status_code == 200
        d = resp.json()
        json.dumps(d, allow_nan=False)
        assert d["matched"] is True
        assert d["anchor_source"] in ("neighbourhood_centroid", "ward_centroid", "address")
        nearby = d["nearby"]
        assert nearby is not None
        assert nearby["nearest_er"] is not None
        assert nearby["nearest_library"] is not None
        assert nearby["childcare_1500m"]["centres_count"] > 0
        assert nearby["schools_1500m"]["count"] > 0
        assert nearby["rentsafe_500m"]["count"] >= 0
        rc = d["report_card"]
        assert rc is not None
        assert rc["level"] == exp_level
        if exp_level == "ward":
            assert len(rc["metrics"]) == 13
        else:
            assert len(rc["metrics"]) >= 11

    miss = client.get("/v1/dashboard/address-dossier", params={"q": "zzznonexistentplace999"})
    assert miss.status_code == 200
    assert miss.json()["matched"] is False


def test_overview_phase34_signals_and_6_kpis() -> None:
    resp = client.get("/v1/dashboard/overview")
    assert resp.status_code == 200
    d = resp.json()
    json.dumps(d, allow_nan=False)
    assert len(d["kpis"]) == 6
    sig_pillars = {s["pillar"] for s in d["signals"]}
    assert {"climate", "renters", "finances", "education", "governance"} <= sig_pillars


def test_year_comparison_includes_phase34() -> None:
    resp = client.get("/v1/dashboard/compare-years", params={"year_a": 2025, "year_b": 2024})
    assert resp.status_code == 200
    d = resp.json()
    json.dumps(d, allow_nan=False)
    by_id = {m["id"]: m for m in d["metrics"]}
    for mid in (
        "climate_heat_days",
        "climate_storm_days",
        "finances_gross_b",
        "education_lib_visits",
        "governance_council_motions",
    ):
        assert mid in by_id, f"Missing {mid} in compare-years"
    assert by_id["finances_gross_b"]["value_a"] is not None
    assert by_id["finances_gross_b"]["value_b"] is not None
    assert by_id["climate_heat_days"]["value_a"] is not None
    assert "climate_precip" in d["monthly_series"]
    assert "climate_temp" in d["monthly_series"]
    assert len(d["monthly_series"]["climate_precip"]) == 12


def test_civic_twin_layers_endpoint_all_6_layers() -> None:
    from api.index import app as vercel_app

    r = client.get("/v1/civic/twin-layers")
    assert r.status_code == 200
    d = r.json()
    json.dumps(d, allow_nan=False)
    expected = {"rentsafe", "hospitals_er", "childcare", "schools", "libraries", "affordable_housing"}
    assert expected <= set(d["layers"].keys())
    for key in expected:
        fc = d["layers"][key]
        assert fc["type"] == "FeatureCollection"
        assert fc["returned"] > 0, f"Expected non-empty layer {key}"
        assert fc["returned"] == len(fc["features"])

    # Midtown bbox check
    r_box = client.get(
        "/v1/civic/twin-layers",
        params={
            "layers": "rentsafe,hospitals_er,childcare",
            "west": -79.42,
            "south": 43.69,
            "east": -79.38,
            "north": 43.72,
            "limit": 500,
        },
    )
    assert r_box.status_code == 200
    d_box = r_box.json()
    assert set(d_box["layers"].keys()) == {"rentsafe", "hospitals_er", "childcare"}
    assert d_box["layers"]["rentsafe"]["returned"] > 0
    assert d_box["layers"]["childcare"]["returned"] > 0

    # Serverless api/index.py route parity
    v_client = TestClient(vercel_app)
    vr = v_client.get("/v1/civic/twin-layers", params={"layers": "libraries,hospitals_er"})
    assert vr.status_code == 200
    assert vr.json()["layers"]["libraries"]["returned"] >= 90


def test_point_address_dossier_coordinates() -> None:
    r = client.get(
        "/v1/dashboard/address-dossier",
        params={"lon": -79.3984, "lat": 43.7068, "label": "Yonge & Eglinton"},
    )
    assert r.status_code == 200
    d = r.json()
    json.dumps(d, allow_nan=False)
    assert d["matched"] is True
    assert d["anchor_source"] == "address"
    assert d["nearby"]["nearest_er"] is not None
    assert d["nearby"]["nearest_library"] is not None
    assert d["nearby"]["childcare_1500m"]["centres_count"] > 0
    assert d["nearby"]["schools_1500m"]["count"] > 0
    assert d["nearby"]["rentsafe_500m"]["count"] > 0
    assert len(d["report_card"]["metrics"]) >= 11


def test_ward_metric_overlay_endpoint() -> None:
    from api.index import app as vercel_app

    for app_client in (client, TestClient(vercel_app)):
        r = app_client.get("/v1/civic/ward-metric-overlay")
        assert r.status_code == 200
        d = r.json()
        json.dumps(d, allow_nan=False)
        assert d["type"] == "FeatureCollection"
        assert d["total"] == 25
        assert len(d["features"]) == 25
        expected_metrics = {
            "crime_total",
            "rentsafe_avg_score",
            "parkland_pct",
            "requests_311",
            "childcare_spaces",
            "collisions",
        }
        assert expected_metrics <= set(d["metrics"])
        assert expected_metrics <= set(d["ranges"].keys())
        sample_p = d["features"][0]["properties"]
        assert sample_p["ward_number"] >= 1
        assert sample_p["rentsafe_avg_score"] > 0
