"""Commercial licensing governance, data provenance, and API contract tests.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.config import DEFAULT_SNAPSHOT_ID, ROOT_DIR
from world_engine.db import get_connection


def test_commercial_license_boundary_on_branch() -> None:
    license_text = (ROOT_DIR / "LICENSE").read_text(encoding="utf-8")
    assert "PROPRIETARY COMMERCIAL LICENSE" in license_text
    assert "world_engine/" in license_text
    assert "All Rights Reserved" in license_text


def test_every_ingested_dataset_has_licence_and_sha256() -> None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT dataset_id, license, content_sha256, retrieved_at FROM datasets")
            rows = cur.fetchall()
            assert len(rows) >= 4
            for row in rows:
                assert row["license"] and len(row["license"].strip()) > 0
                assert row["content_sha256"] and len(row["content_sha256"]) == 64
                assert row["retrieved_at"] is not None
                # Ensure TRCA flood plain data is never silently ingested without commercial licence
                assert "trca" not in row["dataset_id"].lower()


def test_api_health_snapshots_summary_and_pipelines() -> None:
    client = TestClient(app)

    r_health = client.get("/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["metric_srid"] == 2952

    r_snaps = client.get("/v1/snapshots")
    assert r_snaps.status_code == 200
    snap_ids = [s["snapshot_id"] for s in r_snaps.json()["snapshots"]]
    assert DEFAULT_SNAPSHOT_ID in snap_ids

    r_sum = client.get("/v1/study-area/summary")
    assert r_sum.status_code == 200
    summary = r_sum.json()
    assert summary["counts"]["buildings_3d"] > 1000
    assert summary["counts"]["network_edges"] > 200
    assert summary["counts"]["pipeline_segments"] >= 4
    assert any("Open Government Licence – Toronto" in a for a in summary["attributions"])

    r_pipes = client.get("/v1/pipelines")
    assert r_pipes.status_code == 200
    fc = r_pipes.json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) >= 4
    assert len(fc["anomalies"]) >= 2
