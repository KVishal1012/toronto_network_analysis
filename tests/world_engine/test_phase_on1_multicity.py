"""Automated pytest suite for Phase ON-1: Ontario-wide ERs, FIR, CMHC Housing & StatCan CSI."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.index import app as vercel_app
from world_engine.api.main import app
from world_engine.core.jurisdictions import CANADIAN_JURISDICTIONS

client = TestClient(app)
v_client = TestClient(vercel_app)

ONTARIO_NON_TORONTO = [
    j["jurisdiction_id"]
    for j in CANADIAN_JURISDICTIONS
    if j["province_code"] == "ON" and j["jurisdiction_id"] != "ca-on-toronto"
]
CANADA_NON_ONTARIO = [
    j["jurisdiction_id"]
    for j in CANADIAN_JURISDICTIONS
    if j["province_code"] != "ON"
]


def test_ontario_hospitals_and_finances_all_13_cities() -> None:
    assert len(ONTARIO_NON_TORONTO) == 12
    for jid in ONTARIO_NON_TORONTO:
        rh = client.get(f"/v1/dashboard/hospitals?jurisdiction={jid}")
        assert rh.status_code == 200, f"hospitals failed for {jid}: {rh.text}"
        dh = rh.json()
        json.dumps(dh, allow_nan=False)
        assert dh["coverage_status"] == "federal_provincial"
        assert len(dh["kpis"]) == 4
        assert len(dh["er_wait_times"]["hospitals_latest"]) >= 1
        assert len(dh["city_benchmark"]) == 13

        rf = client.get(f"/v1/dashboard/finances?jurisdiction={jid}")
        assert rf.status_code == 200, f"finances failed for {jid}: {rf.text}"
        df = rf.json()
        json.dumps(df, allow_nan=False)
        assert df["coverage_status"] == "federal_provincial"
        assert len(df["kpis"]) == 4
        assert len(df["fir_annual"]) >= 4
        assert len(df["fir_by_category"]) >= 5
        assert len(df["city_benchmark"]) == 13


def test_cmhc_housing_all_18_and_statcan_csi_honest_coverage() -> None:
    for jid in [*ONTARIO_NON_TORONTO, *CANADA_NON_ONTARIO]:
        rh = client.get(f"/v1/dashboard/housing?jurisdiction={jid}")
        assert rh.status_code == 200, f"housing failed for {jid}: {rh.text}"
        dh = rh.json()
        json.dumps(dh, allow_nan=False)
        assert dh["coverage_status"] == "federal_provincial"
        assert len(dh["kpis"]) == 4
        assert len(dh["cmhc_annual"]) >= 8
        assert len(dh["city_benchmark"]) == 18

        rs = client.get(f"/v1/dashboard/safety?jurisdiction={jid}")
        assert rs.status_code == 200, f"safety failed for {jid}: {rs.text}"
        ds = rs.json()
        json.dumps(ds, allow_nan=False)
        if jid == "ca-on-oshawa":
            # StatCan Table 35-10-0026 does not publish a separate Oshawa CMA series
            assert ds["coverage_status"] == "planned"
        else:
            assert ds["coverage_status"] == "federal_provincial"
            assert len(ds["kpis"]) == 4
            assert len(ds["csi_annual"]) >= 8
            assert len(ds["city_benchmark"]) >= 16


def test_phase_on1_vercel_serverless_parity() -> None:
    for path in (
        "/v1/dashboard/overview?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/hospitals?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/housing?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/safety?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/finances?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/overview?jurisdiction=ca-bc-vancouver",
        "/v1/dashboard/housing?jurisdiction=ca-bc-vancouver",
        "/v1/dashboard/safety?jurisdiction=ca-bc-vancouver",
        "/v1/dashboard/finances?jurisdiction=ca-bc-vancouver",
    ):
        r = v_client.get(path)
        assert r.status_code == 200, f"Vercel route failed: {path} -> {r.text}"
        json.dumps(r.json(), allow_nan=False)

    assert v_client.get("/v1/dashboard/finances?jurisdiction=ca-bc-vancouver").json()["coverage_status"] == "planned"


def test_phase_on1_sync_status_all_sha256_verified() -> None:
    r = client.get("/v1/dashboard/sync-status")
    assert r.status_code == 200
    s = r.json()
    assert s["total_datasets"] >= 75
    assert s["verified_sha256_count"] == s["total_datasets"]
