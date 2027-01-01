"""Automated pytest suite for Phase ON-2: Deep Municipal Adapters for Ottawa, Mississauga & Hamilton."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from api.index import app as vercel_app
from world_engine.api.main import app

client = TestClient(app)
v_client = TestClient(vercel_app)

ON2_EXPECTED = {
    "ca-on-ottawa": {"wards": 24, "has_311": True, "layers": ("libraries",)},
    "ca-on-mississauga": {"wards": 11, "has_311": False, "layers": ("libraries", "schools", "recreation")},
    "ca-on-hamilton": {"wards": 15, "has_311": False, "layers": ("libraries", "hospitals")},
}


def test_on2_meta_wards_and_honest_overview_renters() -> None:
    for jid, cfg in ON2_EXPECTED.items():
        rm = client.get(f"/v1/dashboard/meta?jurisdiction={jid}")
        assert rm.status_code == 200, f"meta failed for {jid}: {rm.text}"
        dm = rm.json()
        json.dumps(dm, allow_nan=False)
        assert len(dm["wards"]) == cfg["wards"], f"{jid} expected {cfg['wards']} wards, got {len(dm['wards'])}"
        assert len(dm["wards_geojson"]["features"]) == cfg["wards"]
        assert dm["neighbourhoods"] == []
        assert dm["active_jurisdiction"]["has_wards"] is True

        # Preserve ON-1 overview & renters contracts
        ro = client.get(f"/v1/dashboard/overview?jurisdiction={jid}")
        assert ro.status_code == 200
        do = ro.json()
        assert do["coverage_status"] == "federal_provincial"
        assert len(do["kpis"]) == 4
        assert do["ward_scorecard"] == []

        rr = client.get(f"/v1/dashboard/renters?jurisdiction={jid}")
        assert rr.status_code == 200
        assert rr.json()["coverage_status"] == "planned"


def test_on2_live_municipal_pillars_and_ward_filter() -> None:
    for jid, cfg in ON2_EXPECTED.items():
        for pillar in ("parks", "roads", "education"):
            r = client.get(f"/v1/dashboard/{pillar}?jurisdiction={jid}")
            assert r.status_code == 200, f"{jid} {pillar} failed: {r.text}"
            d = r.json()
            json.dumps(d, allow_nan=False)
            assert d["coverage_status"] == "live", f"{jid} {pillar} expected live, got {d.get('coverage_status')}"
            assert len(d["kpis"]) == 4
            assert len(d["by_ward"]) == cfg["wards"]

            # Ward filter check
            rw = client.get(f"/v1/dashboard/{pillar}?jurisdiction={jid}&ward=1")
            assert rw.status_code == 200
            dw = rw.json()
            json.dumps(dw, allow_nan=False)
            assert dw["scope"]["ward_number"] == 1

        ri = client.get(f"/v1/dashboard/infrastructure?jurisdiction={jid}")
        assert ri.status_code == 200
        di = ri.json()
        json.dumps(di, allow_nan=False)
        if cfg["has_311"]:
            assert di["coverage_status"] == "live"
            assert len(di["by_ward"]) == cfg["wards"]
            assert len(di["by_type"]) >= 5
            assert len(di["sr_monthly"]) >= 1
        else:
            assert di["coverage_status"] == "planned"


def test_on2_map_layers_ward_overlay_and_locate() -> None:
    for jid, cfg in ON2_EXPECTED.items():
        rl = client.get(f"/v1/civic/twin-layers?jurisdiction={jid}")
        assert rl.status_code == 200, f"layers failed for {jid}"
        dl = rl.json()
        json.dumps(dl, allow_nan=False)
        assert dl["total_features"] > 0
        for lkey in cfg["layers"]:
            assert dl["counts"][lkey] > 0, f"Expected non-zero {lkey} for {jid}"

        ro = client.get(f"/v1/civic/ward-metric-overlay?jurisdiction={jid}")
        assert ro.status_code == 200
        do = ro.json()
        json.dumps(do, allow_nan=False)
        assert len(do["features"]) == cfg["wards"]

        rloc = client.get(f"/v1/dashboard/locate?jurisdiction={jid}&q=Ward%201")
        assert rloc.status_code == 200
        dloc = rloc.json()
        assert dloc["matched"] is True
        assert dloc["ward_number"] == 1


def test_on2_vercel_serverless_parity_and_no_em_dashes() -> None:
    for path in (
        "/v1/dashboard/meta?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/parks?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/roads?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/education?jurisdiction=ca-on-ottawa",
        "/v1/dashboard/infrastructure?jurisdiction=ca-on-ottawa",
        "/v1/civic/twin-layers?jurisdiction=ca-on-mississauga",
        "/v1/civic/ward-metric-overlay?jurisdiction=ca-on-hamilton",
        "/v1/dashboard/locate?jurisdiction=ca-on-hamilton&q=Ward%202",
    ):
        r = v_client.get(path)
        assert r.status_code == 200, f"Vercel route failed: {path} -> {r.text}"
        payload = r.json()
        json.dumps(payload, allow_nan=False)
        if "/v1/dashboard/meta" in path:
            payload = {k: v for k, v in payload.items() if k != "datasets"}
        assert " — " not in json.dumps(payload, ensure_ascii=False), f"Found separator em dash in {path}"


def test_on2_sync_status_all_sha256_verified() -> None:
    r = client.get("/v1/dashboard/sync-status")
    assert r.status_code == 200
    s = r.json()
    assert s["total_datasets"] >= 89
    assert s["verified_sha256_count"] == s["total_datasets"]
