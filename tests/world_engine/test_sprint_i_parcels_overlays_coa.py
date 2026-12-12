"""Sprint I Integration Tests: 498k Property Parcels, 9 Overlays, Full CoA Precedents, MVTs & Data Health Audit."""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.ingest.audit_data_health import run_data_health_audit


def test_sprint_i_data_health_audit_passes() -> None:
    report = run_data_health_audit()
    assert report["status"] == "ok", f"Degraded health checks: {[c for c in report['checks'] if not c['ok']]}"
    assert report["table_counts"]["property_parcels"] > 400_000
    assert report["table_counts"]["coa_decisions"] > 25_000
    assert report["invalid_geometries"]["property_parcels"] == 0
    assert report["invalid_geometries"]["planning_overlays"] == 0
    for key in ("heritage", "mtsa", "secondary_plan", "sasp", "ravine", "hcd", "esa", "lot_coverage", "policy_area"):
        assert report["overlay_counts"].get(key, 0) > 0, f"Missing overlay count for {key}"


def test_sprint_i_site_dossier_parcel_overlays_and_coa_stats() -> None:
    client = TestClient(app)

    r_ye = client.get("/v1/civic/site-dossier", params={"lon": -79.3984, "lat": 43.7068})
    assert r_ye.status_code == 200
    d_ye = r_ye.json()
    assert d_ye["parcel"] is not None
    assert d_ye["parcel"]["lot_area_m2"] > 100.0
    assert d_ye["parcel"]["geometry_4326"] is not None
    assert d_ye["regulatory_overlays"]["in_mtsa"] is True
    for k in ("is_heritage", "in_hcd", "in_mtsa", "in_secondary_plan", "in_sasp", "in_ravine", "in_esa"):
        assert k in d_ye["regulatory_overlays"]
    assert d_ye["coa_precedent_stats"]["total_500m"] > 0
    assert d_ye["coa_precedent_stats"]["approval_rate_pct"] is not None

    r_ny = client.get("/v1/civic/site-dossier", params={"lon": -79.4136, "lat": 43.7675})
    assert r_ny.status_code == 200
    d_ny = r_ny.json()
    assert d_ny["parcel"] is not None and d_ny["parcel"]["lot_area_m2"] > 100.0
    assert d_ny["coa_precedent_stats"]["total_500m"] > 0

    r_health = client.get("/v1/civic/data-health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"


def test_sprint_i_vector_tiles_parcels_overlays_coa() -> None:
    client = TestClient(app)

    # Yonge & Eglinton (~ -79.3984, 43.7068): z16/18313/23901 (check neighboring tile if slippy grid varies)
    # Using exact z/x/y math: x = floor((lon+180)/360 * 2^z), y = floor((1 - ln(tan+sec)/pi)/2 * 2^z)
    import math

    lon, lat = -79.3984, 43.7068
    for layer, z in (("property_parcels", 16), ("planning_overlays", 13), ("coa_decisions", 14)):
        n = 1 << z
        tx = int((lon + 180.0) / 360.0 * n)
        lat_rad = math.radians(lat)
        ty = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
        resp = client.get(f"/v1/tiles/{layer}/{z}/{tx}/{ty}.pbf")
        assert resp.status_code == 200, f"{layer} failed with {resp.status_code}"
        assert len(resp.content) > 20, f"Expected non-empty protobuf MVT for {layer} at {z}/{tx}/{ty}"
