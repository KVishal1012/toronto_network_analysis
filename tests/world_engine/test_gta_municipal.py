"""Automated pytest suite for Toronto & full GTA (8 municipalities) open-data coverage and public visibility."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.index import app as vercel_app
from world_engine.api.main import app

client = TestClient(app)
v_client = TestClient(vercel_app)

GTA_EXPECTED = {
    "ca-on-mississauga": 11,
    "ca-on-brampton": 10,
    "ca-on-vaughan": 5,
    "ca-on-markham": 8,
    "ca-on-richmond-hill": 6,
    "ca-on-oakville": 7,
    "ca-on-burlington": 6,
    "ca-on-oshawa": 5,
}


def test_public_visibility_split_toronto_and_gta() -> None:
    r = client.get("/v1/dashboard/jurisdictions")
    assert r.status_code == 200
    d = r.json()
    jurs = d["jurisdictions"]
    assert len(jurs) == 18
    public_jurs = [j for j in jurs if j["public_visible"] is True]
    hidden_jurs = [j for j in jurs if j["public_visible"] is False]
    assert len(public_jurs) == 9, f"Expected 9 public (Toronto + 8 GTA), got {len(public_jurs)}"
    assert len(hidden_jurs) == 9, f"Expected 9 hidden non-GTA cities, got {len(hidden_jurs)}"
    public_ids = {j["jurisdiction_id"] for j in public_jurs}
    assert public_ids == {"ca-on-toronto", *GTA_EXPECTED.keys()}


def test_all_8_gta_cities_meta_pillars_maps_and_locate() -> None:
    for jid, expected_wards in GTA_EXPECTED.items():
        rm = client.get(f"/v1/dashboard/meta?jurisdiction={jid}")
        assert rm.status_code == 200, f"meta failed for {jid}: {rm.text}"
        dm = rm.json()
        json.dumps(dm, allow_nan=False)
        assert len(dm["wards"]) == expected_wards, f"{jid} expected {expected_wards} wards, got {len(dm['wards'])}"
        assert len(dm["wards_geojson"]["features"]) == expected_wards
        assert dm["active_jurisdiction"]["has_wards"] is True
        assert dm["active_jurisdiction"]["public_visible"] is True

        for pillar in ("parks", "roads", "education"):
            rp = client.get(f"/v1/dashboard/{pillar}?jurisdiction={jid}")
            assert rp.status_code == 200, f"{jid} {pillar} failed: {rp.text}"
            dp = rp.json()
            json.dumps(dp, allow_nan=False)
            assert dp["coverage_status"] == "live", f"{jid} {pillar} expected live"
            assert len(dp["kpis"]) == 4
            assert len(dp["by_ward"]) == expected_wards

        rl = client.get(f"/v1/civic/twin-layers?jurisdiction={jid}")
        assert rl.status_code == 200
        dl = rl.json()
        json.dumps(dl, allow_nan=False)
        assert dl["total_features"] > 0, f"Expected non-zero map features for {jid}"

        ro = client.get(f"/v1/civic/ward-metric-overlay?jurisdiction={jid}")
        assert ro.status_code == 200
        do = ro.json()
        json.dumps(do, allow_nan=False)
        assert len(do["features"]) == expected_wards

        rloc = client.get(f"/v1/dashboard/locate?jurisdiction={jid}&q=Ward%201")
        assert rloc.status_code == 200
        assert rloc.json()["matched"] is True
        assert rloc.json()["ward_number"] == 1


GTA_TRANSIT_LIVE = {
    "ca-on-mississauga": "MiWay",
    "ca-on-brampton": "Brampton Transit",
    "ca-on-oakville": "Oakville Transit",
    "ca-on-burlington": "Burlington Transit",
    "ca-on-oshawa": "Durham Region Transit",
}
GTA_TRANSIT_PLANNED = ("ca-on-vaughan", "ca-on-markham", "ca-on-richmond-hill")


def test_gta_transit_gtfs_live_and_york_honest_planned() -> None:
    for jid, agency_fragment in GTA_TRANSIT_LIVE.items():
        r = client.get(f"/v1/dashboard/transit?jurisdiction={jid}")
        assert r.status_code == 200, f"{jid} transit failed: {r.text}"
        d = r.json()
        json.dumps(d, allow_nan=False)
        assert d["coverage_status"] == "live", f"{jid} expected live transit"
        assert agency_fragment in d.get("agency_name", ""), f"Unexpected agency for {jid}: {d.get('agency_name')}"
        assert len(d["by_ward"]) == GTA_EXPECTED[jid]
        assert len(d["gta_top_routes"]) >= 10

    for jid in GTA_TRANSIT_PLANNED:
        r = client.get(f"/v1/dashboard/transit?jurisdiction={jid}")
        assert r.status_code == 200
        d = r.json()
        json.dumps(d, allow_nan=False)
        assert d["coverage_status"] == "planned", f"York Region {jid} must stay planned without YRT GTFS"


def test_gta_overview_ward_scorecard_and_schools_and_ask() -> None:
    for jid, expected_wards in GTA_EXPECTED.items():
        r = client.get(f"/v1/dashboard/overview?jurisdiction={jid}")
        assert r.status_code == 200
        d = r.json()
        json.dumps(d, allow_nan=False)
        assert d["ward_scorecard"] == [], "Keep ward_scorecard empty for non-Toronto Phase ON-1/ON-2 contract"
        assert len(d["gta_ward_scorecard"]) == expected_wards
        if jid in GTA_TRANSIT_LIVE:
            assert sum(w["transit_stops"] for w in d["gta_ward_scorecard"]) > 500

    for jid in ("ca-on-vaughan", "ca-on-burlington", "ca-on-markham", "ca-on-richmond-hill"):
        re_resp = client.get(f"/v1/dashboard/education?jurisdiction={jid}")
        assert re_resp.status_code == 200
        de = re_resp.json()
        assert sum(w.get("schools", 0) for w in de.get("by_ward", [])) >= 40, f"Expected >=40 schools for {jid}"
        assert any(k.get("id") == "edu_schools" for k in de.get("kpis", [])), f"Expected edu_schools KPI for {jid}"

    for question, expected_pillar in (
        ("Brampton Transit bus routes", "transit"),
        ("What is the 2BR rent in Mississauga?", "housing"),
        ("Parks and trails in Vaughan", "parks"),
    ):
        rq = client.get(f"/v1/dashboard/ask?jurisdiction=ca-on-brampton&q={question}")
        assert rq.status_code == 200, f"Ask failed: {rq.text}"
        dq = rq.json()
        json.dumps(dq, allow_nan=False)
        assert dq.get("answer"), f"Empty Ask answer for {question}"
        assert (dq.get("navigate") or {}).get("pillar") == expected_pillar


def test_gta_vercel_serverless_parity() -> None:
    for path in (
        "/v1/dashboard/meta?jurisdiction=ca-on-brampton",
        "/v1/dashboard/overview?jurisdiction=ca-on-mississauga",
        "/v1/dashboard/transit?jurisdiction=ca-on-brampton",
        "/v1/dashboard/parks?jurisdiction=ca-on-vaughan",
        "/v1/dashboard/roads?jurisdiction=ca-on-markham",
        "/v1/dashboard/education?jurisdiction=ca-on-oakville",
        "/v1/dashboard/ask?jurisdiction=ca-on-mississauga&q=MiWay%20transit%20routes",
        "/v1/civic/twin-layers?jurisdiction=ca-on-burlington",
        "/v1/civic/ward-metric-overlay?jurisdiction=ca-on-richmond-hill",
        "/v1/dashboard/locate?jurisdiction=ca-on-oshawa&q=Ward%201",
    ):
        r = v_client.get(path)
        assert r.status_code == 200, f"Vercel route failed: {path} -> {r.text}"
        json.dumps(r.json(), allow_nan=False)


def test_gta_sync_status_all_sha256_verified() -> None:
    r = client.get("/v1/dashboard/sync-status")
    assert r.status_code == 200
    s = r.json()
    assert s["total_datasets"] >= 124
    assert s["verified_sha256_count"] == s["total_datasets"]
