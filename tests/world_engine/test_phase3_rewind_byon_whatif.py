"""End-to-end verification tests for:
1. Phase 3 Rewind & Replay (2018 vs 2025 3D Massing & Encroachment Diff)
2. Enterprise BYON GeoJSON & Zipped Shapefile Uploads + Tenant Isolation
3. 3D What-If Proposed Tower Massing (non-destructive baseline preservation)

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import io
import json
import zipfile

import shapefile  # pyshp
from fastapi.testclient import TestClient
from pyproj import CRS

from world_engine.api.main import app
from world_engine.config import DEFAULT_SNAPSHOT_ID
from world_engine.core.rewind_replay import HISTORICAL_2018_SNAPSHOT_ID
from world_engine.db import get_connection


def _cleanup_test_tenant(tenant_id: str) -> None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM scenario_results WHERE scenario_id IN (SELECT scenario_id FROM scenarios WHERE tenant_id = %s)", (tenant_id,))
            cur.execute("DELETE FROM scenario_changes WHERE scenario_id IN (SELECT scenario_id FROM scenarios WHERE tenant_id = %s)", (tenant_id,))
            cur.execute("DELETE FROM scenarios WHERE tenant_id = %s", (tenant_id,))
            cur.execute("DELETE FROM integrity_anomalies WHERE tenant_id = %s", (tenant_id,))
            cur.execute("DELETE FROM pipeline_components WHERE tenant_id = %s", (tenant_id,))
            cur.execute("DELETE FROM pipeline_segments WHERE tenant_id = %s", (tenant_id,))
            cur.execute("DELETE FROM datasets WHERE dataset_id LIKE %s", (f"byon-{tenant_id}-%",))
        conn.commit()


def test_historical_2018_snapshot_and_rewind_diff() -> None:
    client = TestClient(app)

    r_2018 = client.get("/v1/buildings", params={"snapshot_id": HISTORICAL_2018_SNAPSHOT_ID, "limit": 100})
    assert r_2018.status_code == 200
    assert r_2018.json()["returned"] == 100

    r_diff = client.get(
        "/v1/rewind/diff",
        params={
            "segment_id": "SEG-YE-EGLINTON-01",
            "from_snapshot_id": HISTORICAL_2018_SNAPSHOT_ID,
            "to_snapshot_id": DEFAULT_SNAPSHOT_ID,
        },
    )
    assert r_diff.status_code == 200, r_diff.text
    diff = r_diff.json()
    assert diff["from_metrics"]["total_study_buildings"] > 5000
    assert diff["to_metrics"]["total_study_buildings"] > diff["from_metrics"]["total_study_buildings"]
    assert diff["to_metrics"]["total_study_four_plus"] > diff["from_metrics"]["total_study_four_plus"]
    assert (diff["corridor_added_buildings"] + diff["corridor_vertical_redevelopments"]) == len(
        diff["changed_features_4326"]
    )
    assert len(diff["input_hash_sha256"]) == 64


def test_byon_blocks_public_demo_overwrite_and_isolates_geojson_tenant() -> None:
    client = TestClient(app)
    test_tenant = "pytest_utility_geo"
    _cleanup_test_tenant(test_tenant)

    try:
        geojson_payload = json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "segment_id": "CUST-MAIN-01",
                            "corridor_name": "Roehampton Customer Trunk",
                            "nominal_diameter_mm": 406.4,
                            "maop_kpa": 4200.0,
                            "reported_class_location": 3,
                        },
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-79.3980, 43.7085], [-79.3925, 43.7096]],
                        },
                    },
                    {
                        "type": "Feature",
                        "properties": {
                            "anomaly_id": "CUST-ANOM-01",
                            "anomaly_type": "metal_loss_external",
                            "depth_pct": 55.0,
                            "requires_integrity_dig": True,
                        },
                        "geometry": {"type": "Point", "coordinates": [-79.3952, 43.7090]},
                    },
                ],
            }
        ).encode("utf-8")

        # 1. Must block overwriting public_demo
        r_blocked = client.post(
            "/v1/byon/upload?tenant_id=public_demo&filename=hack.geojson",
            content=geojson_payload,
        )
        assert r_blocked.status_code == 400

        # 2. Must accept isolated enterprise tenant upload and auto-couple to road edge
        r_ok = client.post(
            f"/v1/byon/upload?tenant_id={test_tenant}&filename=customer.geojson",
            content=geojson_payload,
        )
        assert r_ok.status_code == 200, r_ok.text
        up = r_ok.json()
        assert up["tenant_id"] == test_tenant
        assert up["data_classification"] == "customer_confidential"
        assert up["classification_badge"] == "CUSTOMER ASSET LAYER"
        assert up["segments_ingested"] == 1
        assert up["anomalies_ingested"] == 1
        assert up["auto_coupled_road_segments"] == 1
        seg_id = up["segment_ids"][0]

        # 3. Verify strict tenant isolation vs public_demo
        pub_pipes = client.get("/v1/pipelines?tenant_id=public_demo").json()
        assert all(f["properties"]["tenant_id"] == "public_demo" for f in pub_pipes["features"])
        assert seg_id not in [f["id"] for f in pub_pipes["features"]]

        # 4. Run live CSA Z662 audit + 2018->2025 Rewind Diff on the newly uploaded customer pipe!
        r_aud = client.get(f"/v1/pipelines/{seg_id}/audit", params={"tenant_id": test_tenant})
        assert r_aud.status_code == 200
        assert r_aud.json()["classification_badge"] == "CUSTOMER ASSET LAYER"

        r_rew = client.get("/v1/rewind/diff", params={"segment_id": seg_id, "tenant_id": test_tenant})
        assert r_rew.status_code == 200
    finally:
        _cleanup_test_tenant(test_tenant)


def test_byon_zipped_shapefile_upload_with_prj() -> None:
    client = TestClient(app)
    test_tenant = "pytest_utility_shp"
    _cleanup_test_tenant(test_tenant)

    try:
        shp_io, shx_io, dbf_io = io.BytesIO(), io.BytesIO(), io.BytesIO()
        w = shapefile.Writer(shp=shp_io, shx=shx_io, dbf=dbf_io)
        w.field("PIPE_ID", "C", size=24)
        w.field("DIAM_MM", "N", decimal=1)
        w.field("MAOP_KPA", "N", decimal=1)
        w.line([[[-79.3990, 43.7055], [-79.3945, 43.7064]]])
        w.record("SHP-PIPE-01", 323.9, 3100.0)
        w.close()

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("network.shp", shp_io.getvalue())
            zf.writestr("network.shx", shx_io.getvalue())
            zf.writestr("network.dbf", dbf_io.getvalue())
            zf.writestr("network.prj", CRS.from_epsg(4326).to_wkt())

        resp = client.post(
            f"/v1/byon/upload?tenant_id={test_tenant}&filename=network.zip",
            content=zip_buf.getvalue(),
        )
        assert resp.status_code == 200, resp.text
        res = resp.json()
        assert res["segments_ingested"] == 1
        assert res["classification_badge"] == "CUSTOMER ASSET LAYER"
    finally:
        _cleanup_test_tenant(test_tenant)


def test_proposed_massing_what_if_preserves_baseline_buildings() -> None:
    client = TestClient(app)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s", (DEFAULT_SNAPSHOT_ID,))
            before_count = cur.fetchone()["cnt"]

    resp = client.post(
        "/v1/scenarios/proposed-massing",
        json={
            "lon": -79.3992,
            "lat": 43.7066,
            "width_m": 40.0,
            "depth_m": 30.0,
            "height_m": 135.0,
            "label": "Pytest Hypothetical Tower",
            "segment_id": "SEG-YE-EGLINTON-01",
            "tenant_id": "public_demo",
            "persist": True,
        },
    )
    assert resp.status_code == 200, resp.text
    res = resp.json()
    assert res["badge"] == "HYPOTHETICAL"
    assert res["estimated_four_plus_storeys"] is True
    assert res["footprint_area_m2"] == 1200.0
    assert res["proposed_feature_4326"]["properties"]["badge"] == "HYPOTHETICAL"
    assert len(res["input_hash_sha256"]) == 64

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s", (DEFAULT_SNAPSHOT_ID,))
            after_count = cur.fetchone()["cnt"]
    assert after_count == before_count
