"""Deterministic City Ripple network closure and coupled Integrity Dig tests.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import networkx as nx
from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.config import DEFAULT_SNAPSHOT_ID
from world_engine.core.network_ripple import evaluate_edge_closure_on_graph


def _synthetic_fixture_graph() -> tuple[nx.MultiGraph, dict[int, tuple[int, int, str, float]]]:
    """Small fixture with both a detour loop (1-2-3-1) and a single bridge (3-4)."""
    G = nx.MultiGraph()
    edges = [
        (10, 1, 2, "Main St", 100.0),
        (11, 2, 3, "Cross St", 100.0),
        (12, 1, 3, "Detour Ave", 350.0),
        (13, 3, 4, "Bridge Rd", 200.0),
    ]
    meta = {}
    for eid, u, v, name, w in edges:
        G.add_edge(u, v, key=eid, edge_id=eid, weight=w, street_name=name)
        meta[eid] = (u, v, name, w)
    return G, meta


def test_reopening_edge_restores_exact_baseline_and_never_mutates_graph() -> None:
    G, meta = _synthetic_fixture_graph()
    orig_edge_count = G.number_of_edges()

    closed = evaluate_edge_closure_on_graph(G, meta, disabled_edge_ids=[10], od_pairs=[(1, 2), (1, 3)])
    assert G.number_of_edges() == orig_edge_count  # Baseline graph strictly immutable
    assert closed.affected_pairs == 2
    assert closed.newly_unreachable_pairs == 0
    # 1 -> 2 was 100m; detour 1 -> 3 -> 2 is 450m (+350m)
    assert closed.pair_results[0].baseline_distance_m == 100.0
    assert closed.pair_results[0].scenario_distance_m == 450.0
    assert closed.pair_results[0].delta_distance_m == 350.0

    reopened = evaluate_edge_closure_on_graph(G, meta, disabled_edge_ids=[], od_pairs=[(1, 2), (1, 3)])
    assert reopened.affected_pairs == 0
    assert reopened.pair_results[0].scenario_distance_m == 100.0
    assert reopened.pair_results[0].delta_distance_m == 0.0


def test_disconnected_bridge_returns_explicit_unreachable_not_zero() -> None:
    G, meta = _synthetic_fixture_graph()
    res = evaluate_edge_closure_on_graph(G, meta, disabled_edge_ids=[13], od_pairs=[(1, 4)])
    assert res.newly_unreachable_pairs == 1
    p = res.pair_results[0]
    assert p.baseline_status == "REACHABLE"
    assert p.baseline_distance_m == 400.0
    assert p.scenario_status == "UNREACHABLE"
    assert p.scenario_distance_m is None
    assert p.delta_distance_m is None


def test_live_integrity_dig_cascade_via_api() -> None:
    """Verify POST /v1/scenarios/integrity-dig couples ANOM-YE-01 to overlying Eglinton road edge."""
    client = TestClient(app)
    resp = client.post(
        "/v1/scenarios/integrity-dig",
        json={"anomaly_id": "ANOM-YE-01", "snapshot_id": DEFAULT_SNAPSHOT_ID, "persist": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["anomaly_id"] == "ANOM-YE-01"
    assert body["segment_id"] == "SEG-YE-EGLINTON-01"
    assert body["data_classification"] == "synthetic_demo"
    assert len(body["isolation_valve_ids"]) == 2
    assert body["coupled_surface_edge_id"] in body["surface_ripple"]["disabled_edge_ids"]
    assert body["surface_ripple"]["evaluated_pairs"] >= 1
    assert body["corridor_audit"]["classification_badge"] == "SYNTHETIC DEMO CORRIDOR"
    assert len(body["input_hash_sha256"]) == 64
