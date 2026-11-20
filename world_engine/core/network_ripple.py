"""Deterministic City Ripple scenario engine (Surface Road Closures & Coupled Integrity Digs).

Every scenario clones an immutable baseline NetworkX graph weighted strictly in
EPSG:2952 metres. Disconnected destinations explicitly return status="UNREACHABLE"
(never zero distance).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Literal

import networkx as nx
from pydantic import BaseModel

from world_engine.config import DEFAULT_SNAPSHOT_ID, DEFAULT_TENANT_ID, TOOL_VERSION
from world_engine.core.pipeline_audit import CorridorAuditResult, audit_corridor_class_location
from world_engine.db import get_connection


class PairRippleDelta(BaseModel):
    origin_node: int
    target_node: int
    baseline_status: Literal["REACHABLE", "UNREACHABLE"]
    scenario_status: Literal["REACHABLE", "UNREACHABLE"]
    baseline_distance_m: float | None
    scenario_distance_m: float | None
    delta_distance_m: float | None


class RoadClosureRippleResult(BaseModel):
    scenario_id: str
    snapshot_id: str
    disabled_edge_ids: list[int]
    disabled_streets: list[str]
    evaluated_pairs: int
    affected_pairs: int
    newly_unreachable_pairs: int
    max_detour_m: float | None
    mean_detour_m: float | None
    pair_results: list[PairRippleDelta]
    tool_version: str
    input_hash_sha256: str
    limitations_note: str


class IntegrityDigRippleResult(BaseModel):
    scenario_id: str
    anomaly_id: str
    segment_id: str
    data_classification: str
    isolation_valve_ids: list[str]
    coupled_surface_edge_id: int
    surface_ripple: RoadClosureRippleResult
    corridor_audit: CorridorAuditResult
    tool_version: str
    input_hash_sha256: str


def build_baseline_graph(
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    dsn: str | None = None,
) -> tuple[nx.MultiGraph, dict[int, tuple[int, int, str, float]]]:
    """Load an immutable baseline road graph from PostGIS network_edges."""
    G = nx.MultiGraph()
    edge_meta: dict[int, tuple[int, int, str, float]] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT edge_id, source_node, target_node, street_name, length_m
                FROM network_edges
                WHERE snapshot_id = %s
                ORDER BY edge_id
                """,
                (snapshot_id,),
            )
            for row in cur.fetchall():
                eid = int(row["edge_id"])
                u = int(row["source_node"])
                v = int(row["target_node"])
                length_m = float(row["length_m"])
                street = str(row["street_name"] or "Unnamed")
                G.add_edge(u, v, key=eid, edge_id=eid, weight=length_m, street_name=street)
                edge_meta[eid] = (u, v, street, length_m)
    return G, edge_meta


def evaluate_edge_closure_on_graph(
    baseline_graph: nx.MultiGraph,
    edge_meta: dict[int, tuple[int, int, str, float]],
    disabled_edge_ids: list[int],
    od_pairs: list[tuple[int, int]],
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    scenario_id: str | None = None,
) -> RoadClosureRippleResult:
    """Pure deterministic graph evaluation (does not mutate baseline_graph)."""
    scenario_graph = baseline_graph.copy()
    disabled_streets: list[str] = []
    for eid in sorted(set(disabled_edge_ids)):
        if eid not in edge_meta:
            raise KeyError(f"Edge ID {eid} does not exist in snapshot {snapshot_id}")
        u, v, street, _ = edge_meta[eid]
        if scenario_graph.has_edge(u, v, key=eid):
            scenario_graph.remove_edge(u, v, key=eid)
        disabled_streets.append(street)

    pair_results: list[PairRippleDelta] = []
    detours: list[float] = []
    affected = 0
    newly_unreachable = 0

    for origin, target in od_pairs:
        try:
            base_dist = float(nx.shortest_path_length(baseline_graph, origin, target, weight="weight"))
            base_status: Literal["REACHABLE", "UNREACHABLE"] = "REACHABLE"
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            base_dist = None
            base_status = "UNREACHABLE"

        try:
            scen_dist = float(nx.shortest_path_length(scenario_graph, origin, target, weight="weight"))
            scen_status: Literal["REACHABLE", "UNREACHABLE"] = "REACHABLE"
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            scen_dist = None
            scen_status = "UNREACHABLE"

        delta: float | None = None
        if base_status == "REACHABLE" and scen_status == "UNREACHABLE":
            newly_unreachable += 1
            affected += 1
        elif base_dist is not None and scen_dist is not None:
            delta = round(scen_dist - base_dist, 2)
            if abs(delta) > 0.01:
                affected += 1
                detours.append(delta)

        pair_results.append(
            PairRippleDelta(
                origin_node=origin,
                target_node=target,
                baseline_status=base_status,
                scenario_status=scen_status,
                baseline_distance_m=round(base_dist, 2) if base_dist is not None else None,
                scenario_distance_m=round(scen_dist, 2) if scen_dist is not None else None,
                delta_distance_m=delta,
            )
        )

    payload_hash = hashlib.sha256(
        json.dumps(
            {
                "snapshot_id": snapshot_id,
                "disabled_edge_ids": sorted(set(disabled_edge_ids)),
                "od_pairs": od_pairs,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return RoadClosureRippleResult(
        scenario_id=scenario_id or f"scen-{uuid.uuid4().hex[:12]}",
        snapshot_id=snapshot_id,
        disabled_edge_ids=sorted(set(disabled_edge_ids)),
        disabled_streets=disabled_streets,
        evaluated_pairs=len(od_pairs),
        affected_pairs=affected,
        newly_unreachable_pairs=newly_unreachable,
        max_detour_m=round(max(detours), 2) if detours else None,
        mean_detour_m=round(sum(detours) / len(detours), 2) if detours else None,
        pair_results=pair_results,
        tool_version=TOOL_VERSION,
        input_hash_sha256=payload_hash,
        limitations_note=(
            "Topological shortest-path distance in EPSG:2952 metres on Toronto Centreline graph. "
            "Does NOT model signal timing, dynamic traffic congestion, turn restrictions, or transit headways."
        ),
    )


def default_local_od_pairs(
    G: nx.MultiGraph,
    anchor_u: int,
    anchor_v: int,
    max_neighbors: int = 8,
) -> list[tuple[int, int]]:
    """Select deterministic local OD pairs traversing around (anchor_u, anchor_v)."""
    pairs: list[tuple[int, int]] = [(anchor_u, anchor_v)]
    u_neighbors = sorted(n for n in G.neighbors(anchor_u) if n != anchor_v)[:max_neighbors]
    v_neighbors = sorted(n for n in G.neighbors(anchor_v) if n != anchor_u)[:max_neighbors]
    for nu in u_neighbors:
        pairs.append((nu, anchor_v))
    for nv in v_neighbors:
        pairs.append((anchor_u, nv))
    return pairs


def simulate_road_closure(
    disabled_edge_ids: list[int],
    od_pairs: list[tuple[int, int]] | None = None,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    persist: bool = True,
    dsn: str | None = None,
) -> RoadClosureRippleResult:
    """Run a deterministic surface road closure scenario and optionally persist receipts."""
    G, edge_meta = build_baseline_graph(snapshot_id=snapshot_id, dsn=dsn)
    if not disabled_edge_ids:
        raise ValueError("At least one edge_id must be specified")
    first_u, first_v, _, _ = edge_meta[disabled_edge_ids[0]]
    pairs = od_pairs if od_pairs is not None else default_local_od_pairs(G, first_u, first_v)
    result = evaluate_edge_closure_on_graph(G, edge_meta, disabled_edge_ids, pairs, snapshot_id=snapshot_id)

    if persist:
        _persist_scenario_result(
            scenario_id=result.scenario_id,
            snapshot_id=snapshot_id,
            tenant_id=tenant_id,
            scenario_type="road_closure",
            title=f"Road Closure Ripple ({', '.join(result.disabled_streets[:2])})",
            assumptions={"disabled_edge_ids": result.disabled_edge_ids, "evaluated_pairs": result.evaluated_pairs},
            changes=[
                ("network_edges", str(eid), "disable_edge", {"street": street})
                for eid, street in zip(result.disabled_edge_ids, result.disabled_streets)
            ],
            metric_name="mean_detour_m",
            metric_value=result.mean_detour_m,
            metric_unit="metres",
            affected_ids=[str(eid) for eid in result.disabled_edge_ids],
            input_hash=result.input_hash_sha256,
            limitations_note=result.limitations_note,
            dsn=dsn,
        )
    return result


def simulate_integrity_dig(
    anomaly_id: str,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    persist: bool = True,
    dsn: str | None = None,
) -> IntegrityDigRippleResult:
    """Coupled Subsurface-to-Surface Cascade: ILI anomaly -> valve isolation -> surface road closure."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.anomaly_id, a.segment_id, a.data_classification,
                       p.coupled_surface_edge_id
                FROM integrity_anomalies a
                JOIN pipeline_segments p
                  ON p.segment_id = a.segment_id AND p.snapshot_id = a.snapshot_id AND p.tenant_id = a.tenant_id
                WHERE a.anomaly_id = %s AND a.snapshot_id = %s AND a.tenant_id = %s
                """,
                (anomaly_id, snapshot_id, tenant_id),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Integrity anomaly not found: {anomaly_id}")
            if row["coupled_surface_edge_id"] is None:
                raise ValueError(f"Segment {row['segment_id']} has no coupled_surface_edge_id")

            seg_id = str(row["segment_id"])
            coupled_edge_id = int(row["coupled_surface_edge_id"])
            data_class = str(row["data_classification"])

            cur.execute(
                """
                SELECT component_id
                FROM pipeline_components
                WHERE segment_id = %s AND snapshot_id = %s AND tenant_id = %s
                  AND component_type = 'isolation_valve'
                ORDER BY measure_m ASC
                """,
                (seg_id, snapshot_id, tenant_id),
            )
            valves = [str(r["component_id"]) for r in cur.fetchall()]

    audit = audit_corridor_class_location(seg_id, snapshot_id=snapshot_id, tenant_id=tenant_id, dsn=dsn)
    G, edge_meta = build_baseline_graph(snapshot_id=snapshot_id, dsn=dsn)
    u, v, _, _ = edge_meta[coupled_edge_id]
    pairs = default_local_od_pairs(G, u, v)
    scenario_id = f"dig-{uuid.uuid4().hex[:12]}"
    surface_ripple = evaluate_edge_closure_on_graph(
        G,
        edge_meta,
        [coupled_edge_id],
        pairs,
        snapshot_id=snapshot_id,
        scenario_id=scenario_id,
    )

    combined_hash = hashlib.sha256(
        json.dumps(
            {
                "anomaly_id": anomaly_id,
                "segment_id": seg_id,
                "surface_hash": surface_ripple.input_hash_sha256,
                "audit_hash": audit.input_hash_sha256,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    if persist:
        _persist_scenario_result(
            scenario_id=scenario_id,
            snapshot_id=snapshot_id,
            tenant_id=tenant_id,
            scenario_type="integrity_dig_closure",
            title=f"Integrity Dig Cascade ({anomaly_id} / {seg_id})",
            assumptions={
                "anomaly_id": anomaly_id,
                "segment_id": seg_id,
                "data_classification": data_class,
                "coupled_surface_edge_id": coupled_edge_id,
                "isolation_valve_ids": valves,
            },
            changes=[
                ("integrity_anomalies", anomaly_id, "excavate_anomaly", {"segment_id": seg_id}),
                ("pipeline_segments", seg_id, "isolate_segment", {"valves": valves}),
                ("network_edges", str(coupled_edge_id), "disable_edge", {"reason": "integrity_dig"}),
            ],
            metric_name="integrity_dig_mean_detour_m",
            metric_value=surface_ripple.mean_detour_m,
            metric_unit="metres",
            affected_ids=[seg_id, str(coupled_edge_id), *valves],
            input_hash=combined_hash,
            limitations_note=surface_ripple.limitations_note,
            dsn=dsn,
        )

    return IntegrityDigRippleResult(
        scenario_id=scenario_id,
        anomaly_id=anomaly_id,
        segment_id=seg_id,
        data_classification=data_class,
        isolation_valve_ids=valves,
        coupled_surface_edge_id=coupled_edge_id,
        surface_ripple=surface_ripple,
        corridor_audit=audit,
        tool_version=TOOL_VERSION,
        input_hash_sha256=combined_hash,
    )


def _persist_scenario_result(
    *,
    scenario_id: str,
    snapshot_id: str,
    tenant_id: str,
    scenario_type: str,
    title: str,
    assumptions: dict[str, Any],
    changes: list[tuple[str, str, str, dict[str, Any]]],
    metric_name: str,
    metric_value: float | None,
    metric_unit: str,
    affected_ids: list[str],
    input_hash: str,
    limitations_note: str,
    dsn: str | None = None,
) -> None:
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO scenarios (scenario_id, baseline_snapshot_id, tenant_id, scenario_type, title, assumptions)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (scenario_id) DO NOTHING
                """,
                (scenario_id, snapshot_id, tenant_id, scenario_type, title, json.dumps(assumptions)),
            )
            for target_table, target_id, action, payload in changes:
                cur.execute(
                    """
                    INSERT INTO scenario_changes (scenario_id, target_table, target_id, action, change_payload)
                    VALUES (%s, %s, %s, %s, %s::jsonb)
                    """,
                    (scenario_id, target_table, target_id, action, json.dumps(payload)),
                )
            cur.execute(
                """
                INSERT INTO scenario_results (
                    scenario_id, metric_name, metric_value, metric_unit,
                    affected_feature_ids, tool_version, input_hash_sha256,
                    confidence_flag, limitations_note
                )
                VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, 'deterministic_topological', %s)
                """,
                (
                    scenario_id,
                    metric_name,
                    metric_value,
                    metric_unit,
                    json.dumps(affected_ids),
                    TOOL_VERSION,
                    input_hash,
                    limitations_note,
                ),
            )
        conn.commit()
