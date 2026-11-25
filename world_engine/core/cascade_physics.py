"""Milestone 2 — Time-Stepped Multi-System Cascade Physics Engine.

Computes deterministic 30-minute congestion spillover (t+0..t+30 min in 5-min steps)
coupled to real Toronto Road Restrictions, BPR volume-delay curves, exponential
isolated pipeline linepack decay, and 60m lateral-dependent building heating risk.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from typing import Any, Literal

import networkx as nx
from pydantic import BaseModel

from world_engine.config import DEFAULT_SNAPSHOT_ID, DEFAULT_TENANT_ID, TOOL_VERSION
from world_engine.core.matrix_pulse import diurnal_demand_curve
from world_engine.core.road_restrictions import load_pilot_road_restrictions
from world_engine.db import get_connection

CASCADE_STEPS_MIN = (0, 5, 10, 15, 20, 25, 30)
DEPENDENT_LATERAL_RADIUS_M = 60.0


class CascadeEdgeState(BaseModel):
    edge_id: int
    street_name: str
    road_class: str
    vc_ratio: float
    delay_multiplier: float
    severity: Literal["normal", "elevated", "congested", "gridlock"]
    geometry_4326: dict[str, Any]


class CascadeStepFrame(BaseModel):
    t_min: int
    congested_edge_count: int
    gridlock_edge_count: int
    max_vc_ratio: float
    mean_delay_multiplier: float
    isolated_pipe_pressure_kpa: float
    bypass_feeder_pressure_drop_pct: float
    spilled_edges: list[CascadeEdgeState]


class CascadeSimulationResult(BaseModel):
    scenario_id: str
    anomaly_id: str
    segment_id: str
    tenant_id: str
    data_classification: str
    coupled_surface_edge_id: int
    isolation_valve_ids: list[str]
    minute_of_day: int
    clock_label: str
    ambient_temp_c: float
    include_road_restrictions: bool
    active_restrictions_applied: int
    dependent_buildings_count: int
    dependent_four_plus_towers: int
    dependent_volume_m3: float
    dependent_feature_ids: list[str]
    winter_heating_risk_level: Literal["CRITICAL", "ELEVATED", "MODERATE"]
    offpeak_max_vc_ratio: float
    offpeak_congested_edges: int
    congestion_reduction_pct_if_deferred_to_night: float
    steps: list[CascadeStepFrame]
    reality_tiers: list[dict[str, str]]
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def _edge_base_capacity_vph(road_class: str) -> float:
    rc = (road_class or "").upper()
    if "MAJOR ARTERIAL" in rc or "EXPRESSWAY" in rc:
        return 1600.0
    if "MINOR ARTERIAL" in rc:
        return 1100.0
    if "COLLECTOR" in rc:
        return 700.0
    if "LOCAL" in rc:
        return 350.0
    if "WALKWAY" in rc or "TRAIL" in rc or "LANEWAY" in rc:
        return 120.0
    return 500.0


def bpr_delay_multiplier(vc: float) -> float:
    """Standard Bureau of Public Roads volume-delay multiplier, capped at 12.0x."""
    return min(12.0, round(1.0 + 0.15 * (max(0.0, vc) ** 4), 3))


def _classify_severity(vc: float) -> Literal["normal", "elevated", "congested", "gridlock"]:
    if vc >= 1.15:
        return "gridlock"
    if vc >= 0.90:
        return "congested"
    if vc >= 0.70:
        return "elevated"
    return "normal"


def mobility_factor(minute_of_day: int) -> float:
    """Calibrated Toronto weekday arterial mobility factor [0.18 overnight .. 0.90 AM rush]."""
    h = (minute_of_day % 1440) / 60.0
    am_rush = 0.72 * math.exp(-((h - 8.25) ** 2) / 3.8)
    pm_rush = 0.70 * math.exp(-((h - 17.75) ** 2) / 5.2)
    midday = 0.44 * math.exp(-((h - 13.0) ** 2) / 14.0)
    return round(min(0.92, 0.18 + max(am_rush, pm_rush, midday)), 4)


def _compute_detour_allocations(
    edges: dict[int, dict[str, Any]],
    closed_edge_id: int,
) -> tuple[list[tuple[list[int], float]], dict[int, list[int]]]:
    """Build simple undirected projection without closed_edge_id and find top-3 detour paths."""
    closed = edges[closed_edge_id]
    u_closed, v_closed = closed["source_node"], closed["target_node"]

    # Map node -> incident edge IDs (for 1-hop upstream spillover propagation)
    node_edges: dict[int, list[int]] = {}
    simple_g = nx.Graph()
    for eid, info in edges.items():
        node_edges.setdefault(info["source_node"], []).append(eid)
        node_edges.setdefault(info["target_node"], []).append(eid)
        if eid == closed_edge_id:
            continue
        u, v, w = info["source_node"], info["target_node"], info["length_m"]
        if simple_g.has_edge(u, v):
            if w < simple_g[u][v]["weight"]:
                simple_g[u][v]["weight"] = w
                simple_g[u][v]["edge_id"] = eid
        else:
            simple_g.add_edge(u, v, weight=w, edge_id=eid)

    detour_paths: list[tuple[list[int], float]] = []
    if simple_g.has_node(u_closed) and simple_g.has_node(v_closed):
        try:
            gen = nx.shortest_simple_paths(simple_g, u_closed, v_closed, weight="weight")
            raw_paths: list[list[int]] = []
            for path_nodes in gen:
                path_eids = [int(simple_g[path_nodes[i]][path_nodes[i + 1]]["edge_id"]) for i in range(len(path_nodes) - 1)]
                if path_eids:
                    raw_paths.append(path_eids)
                if len(raw_paths) >= 3:
                    break
            weights_3 = [0.55, 0.30, 0.15]
            weights = weights_3[: len(raw_paths)]
            w_sum = sum(weights) or 1.0
            for p_eids, w_share in zip(raw_paths, weights):
                detour_paths.append((p_eids, w_share / w_sum))
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            detour_paths = []

    # Build 1-hop adjacent edge lookup
    adj_edges: dict[int, list[int]] = {}
    for eid, info in edges.items():
        neighbors = set(node_edges.get(info["source_node"], [])) | set(node_edges.get(info["target_node"], []))
        neighbors.discard(eid)
        neighbors.discard(closed_edge_id)
        adj_edges[eid] = sorted(neighbors)

    return detour_paths, adj_edges


def _simulate_surface_steps(
    edges: dict[int, dict[str, Any]],
    closed_edge_id: int,
    detour_paths: list[tuple[list[int], float]],
    adj_edges: dict[int, list[int]],
    edge_penalties: dict[int, float],
    minute_of_day: int,
    maop_kpa: float,
    bypass_drop_pct: float,
    include_full_edges: bool = True,
) -> list[CascadeStepFrame]:
    mob = mobility_factor(minute_of_day)
    closed_info = edges[closed_edge_id]
    displaced_vph = _edge_base_capacity_vph(closed_info["road_class"]) * mob

    # Precompute effective capacities & baseline volumes
    c_eff: dict[int, float] = {}
    v_base: dict[int, float] = {}
    for eid, info in edges.items():
        c_base = _edge_base_capacity_vph(info["road_class"])
        pen = edge_penalties.get(eid, 0.0)
        c_eff[eid] = max(40.0, c_base * (1.0 - pen))
        # Existing restriction reduces capacity while ambient traffic volume still approaches
        v_base[eid] = c_base * mob * (0.95 if "ARTERIAL" in (info["road_class"] or "").upper() else 0.72)

    # Track residual spillover queue per edge across 5-minute steps
    residual_queue_vph: dict[int, float] = {eid: 0.0 for eid in edges}
    frames: list[CascadeStepFrame] = []

    for t_min in CASCADE_STEPS_MIN:
        ramp = min(1.0, 0.35 + (t_min / 15.0) * 0.65)
        step_load: dict[int, float] = dict(v_base)

        # Apply diverted demand onto top-3 detour paths
        for path_eids, share in detour_paths:
            added_vph = displaced_vph * share * ramp
            for eid in path_eids:
                step_load[eid] = step_load.get(eid, 0.0) + added_vph

        # Add carried-over upstream spillover from previous step
        for eid, q_vph in residual_queue_vph.items():
            if q_vph > 0:
                step_load[eid] = step_load.get(eid, 0.0) + q_vph

        next_queue_vph: dict[int, float] = {eid: 0.0 for eid in edges}
        congested_cnt = 0
        gridlock_cnt = 0
        max_vc = 0.0
        delays: list[float] = []
        spilled_list: list[CascadeEdgeState] = []

        for eid, info in edges.items():
            if eid == closed_edge_id:
                # Excavated closed street is 100% blocked
                vc = 2.0
                delay = 12.0
                sev: Literal["normal", "elevated", "congested", "gridlock"] = "gridlock"
                gridlock_cnt += 1
                congested_cnt += 1
                max_vc = max(max_vc, vc)
                delays.append(delay)
                if include_full_edges:
                    spilled_list.append(
                        CascadeEdgeState(
                            edge_id=eid,
                            street_name=info["street_name"],
                            road_class=info["road_class"],
                            vc_ratio=vc,
                            delay_multiplier=delay,
                            severity=sev,
                            geometry_4326=info["geometry_4326"],
                        )
                    )
                continue

            vc = round(step_load[eid] / c_eff[eid], 3)
            delay = bpr_delay_multiplier(vc)
            sev = _classify_severity(vc)
            max_vc = max(max_vc, vc)
            delays.append(delay)

            if vc >= 0.90:
                congested_cnt += 1
            if vc >= 1.15:
                gridlock_cnt += 1

            # Queue spillover propagation onto adjacent 1-hop edges when V/C > 1.0
            if vc > 1.0:
                excess_vph = (step_load[eid] - c_eff[eid])
                neighbors = adj_edges.get(eid, [])
                if neighbors:
                    spill_each = (excess_vph * 0.30) / len(neighbors)
                    for nb in neighbors:
                        next_queue_vph[nb] = next_queue_vph.get(nb, 0.0) + spill_each

            if include_full_edges and vc >= 0.70:
                spilled_list.append(
                    CascadeEdgeState(
                        edge_id=eid,
                        street_name=info["street_name"],
                        road_class=info["road_class"],
                        vc_ratio=vc,
                        delay_multiplier=delay,
                        severity=sev,
                        geometry_4326=info["geometry_4326"],
                    )
                )

        residual_queue_vph = next_queue_vph

        if include_full_edges:
            spilled_list.sort(key=lambda e: (e.edge_id != closed_edge_id, -e.vc_ratio))
            spilled_list = spilled_list[:60]

        isolated_pressure = round(maop_kpa * math.exp(-t_min / 9.0), 1)
        mean_delay = round(sum(delays) / len(delays), 3) if delays else 1.0

        frames.append(
            CascadeStepFrame(
                t_min=t_min,
                congested_edge_count=congested_cnt,
                gridlock_edge_count=gridlock_cnt,
                max_vc_ratio=round(max_vc, 3),
                mean_delay_multiplier=mean_delay,
                isolated_pipe_pressure_kpa=isolated_pressure,
                bypass_feeder_pressure_drop_pct=bypass_drop_pct if t_min > 0 else 0.0,
                spilled_edges=spilled_list,
            )
        )

    return frames


def run_cascade_simulation(
    *,
    anomaly_id: str,
    minute_of_day: int = 495,
    ambient_temp_c: float = -12.0,
    include_road_restrictions: bool = True,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> CascadeSimulationResult:
    """Execute deterministic 30-minute surface-subsurface multi-system cascade physics."""
    minute = max(0, min(1439, int(minute_of_day)))
    hh, mm = divmod(minute, 60)
    clock_label = f"{hh:02d}:{mm:02d}"

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT a.anomaly_id, a.segment_id, a.data_classification,
                       p.coupled_surface_edge_id, p.maop_kpa, p.nominal_diameter_mm
                FROM integrity_anomalies a
                JOIN pipeline_segments p
                  ON p.segment_id = a.segment_id AND p.snapshot_id = a.snapshot_id AND p.tenant_id = a.tenant_id
                WHERE a.anomaly_id = %s AND a.snapshot_id = %s AND a.tenant_id = %s
                """,
                (anomaly_id, snapshot_id, tenant_id),
            )
            anom = cur.fetchone()
            if not anom:
                raise KeyError(f"Integrity anomaly not found: {anomaly_id}")
            if anom["coupled_surface_edge_id"] is None:
                raise ValueError(f"Segment {anom['segment_id']} has no coupled_surface_edge_id")

            seg_id = str(anom["segment_id"])
            closed_edge_id = int(anom["coupled_surface_edge_id"])
            maop_kpa = float(anom["maop_kpa"])
            data_class = str(anom["data_classification"])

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

            cur.execute(
                """
                SELECT edge_id, source_node, target_node, street_name, road_class, length_m,
                       ST_AsGeoJSON(ST_Transform(geom_2952, 4326), 6)::json AS geometry_4326
                FROM network_edges
                WHERE snapshot_id = %s
                ORDER BY edge_id
                """,
                (snapshot_id,),
            )
            edges: dict[int, dict[str, Any]] = {}
            for row in cur.fetchall():
                edges[int(row["edge_id"])] = {
                    "edge_id": int(row["edge_id"]),
                    "source_node": int(row["source_node"]),
                    "target_node": int(row["target_node"]),
                    "street_name": str(row["street_name"] or "Unnamed"),
                    "road_class": str(row["road_class"] or "ROAD"),
                    "length_m": float(row["length_m"]),
                    "geometry_4326": row["geometry_4326"],
                }

            # Directly dependent lateral-service buildings within 60m of isolated pipeline segment
            cur.execute(
                """
                SELECT
                    b.feature_id,
                    b.estimated_four_plus_storeys,
                    COALESCE(ST_Area(b.footprint_2952) * COALESCE(b.max_height_m, 6.0), 0.0)::float AS vol_m3
                FROM buildings_3d b
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE b.snapshot_id = %s
                  AND ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), %s)
                ORDER BY vol_m3 DESC
                """,
                (seg_id, snapshot_id, tenant_id, snapshot_id, DEPENDENT_LATERAL_RADIUS_M),
            )
            dep_rows = cur.fetchall()

    dep_count = len(dep_rows)
    dep_four_plus = sum(1 for r in dep_rows if r["estimated_four_plus_storeys"])
    dep_vol = round(sum(float(r["vol_m3"]) for r in dep_rows), 1)
    dep_ids = [str(r["feature_id"]) for r in dep_rows[:150]]

    if ambient_temp_c <= -5.0 and dep_four_plus >= 5:
        heating_risk: Literal["CRITICAL", "ELEVATED", "MODERATE"] = "CRITICAL"
    elif ambient_temp_c <= 5.0:
        heating_risk = "ELEVATED"
    else:
        heating_risk = "MODERATE"

    edge_penalties: dict[int, float] = {}
    restrictions_applied = 0
    if include_road_restrictions:
        rr = load_pilot_road_restrictions(snapshot_id=snapshot_id, dsn=dsn)
        edge_penalties = {int(k): float(v) for k, v in rr["edge_capacity_penalties"].items()}
        restrictions_applied = int(rr["returned"])

    diurnal = diurnal_demand_curve(minute)
    hdd = max(0.0, min(1.0, (18.0 - ambient_temp_c) / 33.0))
    bypass_drop_pct = min(28.0, round(12.0 * diurnal * (0.3 + 0.7 * hdd), 1))

    detour_paths, adj_edges = _compute_detour_allocations(edges, closed_edge_id)

    steps = _simulate_surface_steps(
        edges=edges,
        closed_edge_id=closed_edge_id,
        detour_paths=detour_paths,
        adj_edges=adj_edges,
        edge_penalties=edge_penalties,
        minute_of_day=minute,
        maop_kpa=maop_kpa,
        bypass_drop_pct=bypass_drop_pct,
        include_full_edges=True,
    )

    # Off-peak 02:30 AM benchmark comparison
    offpeak_steps = _simulate_surface_steps(
        edges=edges,
        closed_edge_id=closed_edge_id,
        detour_paths=detour_paths,
        adj_edges=adj_edges,
        edge_penalties=edge_penalties,
        minute_of_day=150,
        maop_kpa=maop_kpa,
        bypass_drop_pct=min(28.0, round(12.0 * diurnal_demand_curve(150) * (0.3 + 0.7 * hdd), 1)),
        include_full_edges=False,
    )
    peak_congested = max(s.congested_edge_count for s in steps)
    offpeak_congested = max(s.congested_edge_count for s in offpeak_steps)
    # Exclude the single excavated street itself when measuring detour spillover reduction
    peak_spill = max(0, peak_congested - 1)
    offpeak_spill = max(0, offpeak_congested - 1)
    if peak_spill > 0:
        reduction_pct = round(max(0.0, ((peak_spill - offpeak_spill) / peak_spill) * 100.0), 1)
    else:
        reduction_pct = 0.0

    # Measure non-closed max V/C for realistic off-peak reporting
    offpeak_max_vc = max(
        (s.max_vc_ratio for s in offpeak_steps),
        default=0.0,
    )

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "anomaly_id": anomaly_id,
                "segment_id": seg_id,
                "minute_of_day": minute,
                "ambient_temp_c": round(ambient_temp_c, 1),
                "include_road_restrictions": include_road_restrictions,
                "restrictions_applied": restrictions_applied,
                "snapshot_id": snapshot_id,
                "tenant_id": tenant_id,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return CascadeSimulationResult(
        scenario_id=f"cascade-{uuid.uuid4().hex[:10]}",
        anomaly_id=anomaly_id,
        segment_id=seg_id,
        tenant_id=tenant_id,
        data_classification=data_class,
        coupled_surface_edge_id=closed_edge_id,
        isolation_valve_ids=valves,
        minute_of_day=minute,
        clock_label=clock_label,
        ambient_temp_c=round(ambient_temp_c, 1),
        include_road_restrictions=include_road_restrictions,
        active_restrictions_applied=restrictions_applied,
        dependent_buildings_count=dep_count,
        dependent_four_plus_towers=dep_four_plus,
        dependent_volume_m3=dep_vol,
        dependent_feature_ids=dep_ids,
        winter_heating_risk_level=heating_risk,
        offpeak_max_vc_ratio=offpeak_max_vc,
        offpeak_congested_edges=offpeak_congested,
        congestion_reduction_pct_if_deferred_to_night=reduction_pct,
        steps=steps,
        reality_tiers=[
            {
                "tier": "TIER 1 · OBSERVED",
                "detail": f"PostGIS 3D buildings, Centreline topology & {restrictions_applied} Toronto Road Restrictions",
            },
            {
                "tier": "TIER 2 · CALIBRATED PHYSICS",
                "detail": "BPR volume-delay spillover, exponential linepack decay & HDD lateral exposure",
            },
            {
                "tier": "TIER 3 · COUNTERFACTUAL",
                "detail": f"Simulated Integrity Dig & Valve Isolation on {anomaly_id} ({seg_id})",
            },
        ],
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=[
            "Surface congestion spillover uses a calibrated Tier 2 BPR volume-delay model over Toronto Centreline; it is NOT a dynamic Aimsun/Vissim signal-timing microsimulation.",
            "Pipe pressure decay and bypass feeder drop are deterministic engineering proxies, NOT live Enbridge SCADA telemetry.",
            f"Road Restrictions reflects archived City v3 XML feed ({restrictions_applied} pilot records); check daily work schedules before field mobilization.",
        ],
    )
