"""15-Minute City & EMS/Fire Accessibility Isochrone Engine.

Computes deterministic shortest-time network isochrones (Walk 5/10/15m, Cycle 3/6/10m,
EMS/Fire 2/4/6m) across the PostGIS EPSG:2952 Toronto Centreline graph, measuring:
  - Baseline vs. Scenario (active Toronto Road Restrictions + optional street closures)
  - Reachable 3D building count & % of pilot corridor buildings
  - Civic destination travel times (Fire Station 134, Police #53, Libraries, Community Centres, Parks, TTC Hubs)
  - Transit stop reachability within 5 minutes + deterministic 0–100 Civic Access Score

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from functools import lru_cache
from typing import Any, Literal

import duckdb
import networkx as nx
from pydantic import BaseModel
from pyproj import Transformer
from shapely import wkt as shapely_wkt
from shapely.geometry import Point, mapping
from shapely.ops import transform, unary_union
from shapely.prepared import prep

from world_engine.config import (
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    DISPLAY_SRID,
    METRIC_SRID,
    TOOL_VERSION,
    YONGE_EGLINTON_PILOT,
)
from world_engine.core.cascade_physics import mobility_factor
from world_engine.core.civic_workbench import (
    BUILDINGS_DUCKDB_PATH,
    in_toronto_bounds,
    load_citywide_road_restrictions_cached,
)
from world_engine.core.citywide_network import load_citywide_window
from world_engine.core.matrix_pulse import build_or_load_gtfs_pilot_schedule
from world_engine.core.road_restrictions import load_pilot_road_restrictions
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
TO_DISPLAY = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True).transform

AccessibilityMode = Literal["walk", "cycle", "ems_drive"]
CivicCategory = Literal["emergency", "library_community", "park_recreation", "transit_hub"]

MODE_CONFIGS: dict[str, dict[str, Any]] = {
    "walk": {
        "mode_label": "15-Minute Walkshed",
        "cutoffs": (5, 10, 15),
        "target_benchmark_min": 15,
        "base_speed_mps": 4.8 / 3.6,
        "restriction_slowdown": 0.08,
    },
    "cycle": {
        "mode_label": "10-Minute Cycling Catchment",
        "cutoffs": (3, 6, 10),
        "target_benchmark_min": 10,
        "base_speed_mps": 15.0 / 3.6,
        "restriction_slowdown": 0.40,
    },
    "ems_drive": {
        "mode_label": "EMS / Fire Apparatus Response",
        "cutoffs": (2, 4, 6),
        "target_benchmark_min": 4,
        "base_speed_mps": None,
        "restriction_slowdown": 1.4,  # multiplied by diurnal mobility_factor(minute_of_day)
    },
}

_THEORETICAL_MAX_KM2: dict[str, float] = {
    "walk": math.pi * (1.2**2),        # 15 min @ 4.8 km/h -> 1.2 km radius (~4.524 km2)
    "cycle": math.pi * (2.5**2),       # 10 min @ 15.0 km/h -> 2.5 km radius (~19.635 km2)
    "ems_drive": math.pi * (2.533**2), # 4 min @ 38 km/h urban avg -> 2.533 km (~20.16 km2)
}


class IsochroneBand(BaseModel):
    minutes: int
    baseline_area_km2: float
    scenario_area_km2: float
    area_delta_pct: float
    baseline_buildings_reached: int
    scenario_buildings_reached: int
    buildings_delta: int
    baseline_geometry_4326: dict[str, Any] | None
    scenario_geometry_4326: dict[str, Any] | None


class CivicDestinationAccess(BaseModel):
    destination_id: str
    name: str
    category: CivicCategory
    lon: float
    lat: float
    baseline_travel_min: float | None
    scenario_travel_min: float | None
    delay_sec: float | None
    baseline_status: Literal["REACHABLE", "UNREACHABLE"]
    scenario_status: Literal["REACHABLE", "UNREACHABLE"]
    within_target_baseline: bool
    within_target_scenario: bool


class AccessibilityResult(BaseModel):
    scenario_id: str
    snapshot_id: str
    tenant_id: str
    coverage_scope: Literal["yonge_eglinton_pilot", "toronto_citywide"] = "yonge_eglinton_pilot"
    mode: AccessibilityMode
    mode_label: str
    target_benchmark_min: int
    origin_lon: float
    origin_lat: float
    origin_label: str
    snapped_node_id: int
    snap_distance_m: float
    minute_of_day: int
    clock_label: str
    include_road_restrictions: bool
    active_restrictions_applied: int
    disabled_edge_ids: list[int]
    total_pilot_buildings: int
    target_coverage_pct_baseline: float
    target_coverage_pct_scenario: float
    target_coverage_delta_pct: float
    civic_access_score_baseline: float
    civic_access_score_scenario: float
    transit_stops_within_5min_baseline: int
    transit_stops_within_5min_scenario: int
    bands: list[IsochroneBand]
    civic_destinations: list[CivicDestinationAccess]
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def _ems_speed_mps(road_class: str) -> float:
    rc = (road_class or "").upper()
    if "EXPRESSWAY RAMP" in rc:
        return 35.0 / 3.6
    if "EXPRESSWAY" in rc:
        return 65.0 / 3.6
    if "MAJOR ARTERIAL" in rc:
        return 45.0 / 3.6
    if "MINOR ARTERIAL" in rc:
        return 38.0 / 3.6
    if "COLLECTOR" in rc:
        return 30.0 / 3.6
    if "LOCAL" in rc:
        return 22.0 / 3.6
    return 18.0 / 3.6


def _edge_allowed_for_mode(mode: AccessibilityMode, pedestrian_allowed: bool, vehicle_allowed: bool) -> bool:
    if mode == "walk":
        return pedestrian_allowed
    if mode == "cycle":
        return pedestrian_allowed or vehicle_allowed
    return vehicle_allowed


def _categorize_civic_facility(name: str, property_type: str | None) -> CivicCategory | None:
    nm = (name or "").lower()
    pt = (property_type or "").lower()
    if (
        any(
            skip in nm or skip in pt
            for skip in (
                "parking",
                "carpark",
                "yard",
                "comm tower",
                "substation",
                "garage",
                "depot",
                "pumping",
                "maintenance",
            )
        )
        or nm.startswith("2200 yonge")
    ):
        return None
    if "fire station" in nm or "fire station" in pt or "police" in nm or "police" in pt:
        return "emergency"
    if (
        "library" in nm
        or "library" in pt
        or "school" in nm
        or "community centre" in nm
        or "community center" in nm
        or "civic centre" in nm
        or "civic center" in nm
        or "city hall" in nm
    ):
        return "library_community"
    if (
        "park" in nm
        or "parkette" in nm
        or "square" in nm
        or "recreation" in nm
        or "recreation" in pt
        or "lawn bowling" in nm
        or "pool" in nm
        or "arena" in nm
    ):
        return "park_recreation"
    if "subway" in nm or "station" in nm or "terminal" in pt:
        return "transit_hub"
    return None


@lru_cache(maxsize=1)
def _load_pilot_gtfs_stop_points_2952() -> tuple[tuple[float, float], ...]:
    """Extract deduplicated TTC stop coordinates inside the pilot bounds (cached offline)."""
    sched = build_or_load_gtfs_pilot_schedule()
    unique_4326: set[tuple[float, float]] = set()
    for traj in sched.get("trajectories", []):
        for pt in traj.get("pts", []):
            if len(pt) < 3:
                continue
            lon, lat = float(pt[1]), float(pt[2])
            if (
                YONGE_EGLINTON_PILOT.west <= lon <= YONGE_EGLINTON_PILOT.east
                and YONGE_EGLINTON_PILOT.south <= lat <= YONGE_EGLINTON_PILOT.north
            ):
                unique_4326.add((round(lon, 4), round(lat, 4)))
    pts_2952 = []
    for lon, lat in sorted(unique_4326):
        x, y = TO_METRIC(lon, lat)
        pts_2952.append((x, y))
    return tuple(pts_2952)


def _nearest_node(x: float, y: float, nodes_xy: dict[int, tuple[float, float]]) -> tuple[int, float]:
    best_nid = -1
    best_d2 = float("inf")
    for nid, (nx_m, ny_m) in nodes_xy.items():
        d2 = (x - nx_m) ** 2 + (y - ny_m) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_nid = nid
    return best_nid, round(math.sqrt(best_d2), 2)


def _build_band_shed_2952(
    origin_xy: tuple[float, float],
    dist_sec: dict[int, float],
    edges: list[dict[str, Any]],
    cutoff_sec: float,
):
    """Construct an EPSG:2952 catchment polygon around reached network edges + origin."""
    reached_geoms = [Point(origin_xy[0], origin_xy[1]).buffer(55.0, quad_segs=6)]
    for e in edges:
        tu = dist_sec.get(e["u"])
        tv = dist_sec.get(e["v"])
        if tu is not None and tv is not None and tu <= cutoff_sec and tv <= cutoff_sec:
            reached_geoms.append(e["geom_2952"].buffer(55.0, cap_style=1, quad_segs=5))
    merged = unary_union(reached_geoms)
    if merged.is_empty:
        return None
    return merged.simplify(4.0, preserve_topology=True)


def _compute_civic_score_for_state(
    destinations: list[CivicDestinationAccess],
    transit_5min_count: int,
    *,
    mode: AccessibilityMode,
    efficiency_pct: float,
    area_retention_ratio: float,
    scenario: bool,
) -> float:
    if mode == "ems_drive":
        eff_ratio = min(1.0, max(0.0, efficiency_pct) / 60.0)
        if destinations:
            hits = sum(
                1 for d in destinations if (d.within_target_scenario if scenario else d.within_target_baseline)
            )
            dest_ratio = hits / len(destinations)
        else:
            dest_ratio = max(0.0, min(1.0, area_retention_ratio))
        return round(70.0 * eff_ratio + 30.0 * dest_ratio, 1)

    eff_ratio = min(1.0, max(0.0, efficiency_pct) / 65.0)
    stop_ratio = min(1.0, max(0, transit_5min_count) / 12.0)
    if destinations:
        hits = sum(
            1 for d in destinations if (d.within_target_scenario if scenario else d.within_target_baseline)
        )
        dest_ratio = hits / len(destinations)
        return round(40.0 * eff_ratio + 30.0 * stop_ratio + 30.0 * dest_ratio, 1)
    return round(55.0 * eff_ratio + 45.0 * stop_ratio, 1)


CITYWIDE_MODE_RADIUS_M: dict[str, float] = {
    "walk": 1850.0,
    "cycle": 3300.0,
    "ems_drive": 5200.0,
}


def _match_citywide_road_penalties(
    ox: float,
    oy: float,
    radius_m: float,
    edges: list[dict[str, Any]],
    *,
    mode: AccessibilityMode = "walk",
) -> tuple[dict[int, float], int]:
    """Map currently active citywide Toronto Road Restrictions inside the window to adjacent graph edges."""
    rr_bundle = load_citywide_road_restrictions_cached()
    window_rr: list[tuple[float, float, float]] = []
    for item in rr_bundle["items"]:
        rp = item["row"]
        curr_imp = str(rp.get("curr_impact") or rp.get("max_impact") or "").strip().lower()
        if curr_imp not in ("high", "medium"):
            continue
        if mode == "walk":
            text = f"{rp.get('description') or ''} {rp.get('work_event_type') or ''}".lower()
            if curr_imp != "high" or not any(tok in text for tok in ("sidewalk", "pedestrian", "full", "closed")):
                continue
        rx, ry = TO_METRIC(rp["lon"], rp["lat"])
        if abs(rx - ox) <= radius_m and abs(ry - oy) <= radius_m:
            window_rr.append((rx, ry, float(rp["capacity_penalty"])))

    penalties: dict[int, float] = {}
    if not window_rr:
        return penalties, 0

    for e in edges:
        ex0, ey0, ex1, ey1 = e["bounds"]
        for rx, ry, pen in window_rr:
            if ex0 - 25.0 <= rx <= ex1 + 25.0 and ey0 - 25.0 <= ry <= ey1 + 25.0:
                if e["geom_2952"].distance(Point(rx, ry)) <= 25.0:
                    eid = e["edge_id"]
                    if pen > penalties.get(eid, 0.0):
                        penalties[eid] = pen
    return penalties, len(window_rr)


def _load_duckdb_window_building_points_2952(
    ox: float,
    oy: float,
    radius_m: float,
) -> list[Point]:
    """Load citywide building centroids within the analysis window from DuckDB."""
    if not BUILDINGS_DUCKDB_PATH.exists():
        return []
    w_lon, s_lat = TO_DISPLAY(ox - radius_m, oy - radius_m)
    e_lon, n_lat = TO_DISPLAY(ox + radius_m, oy + radius_m)
    with duckdb.connect(str(BUILDINGS_DUCKDB_PATH), read_only=True) as con:
        rows = con.execute(
            """
            SELECT 0.5 * (west + east) AS cx, 0.5 * (south + north) AS cy
            FROM buildings
            WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
            """,
            [w_lon, e_lon, s_lat, n_lat],
        ).fetchall()
    pts: list[Point] = []
    for cx_lon, cy_lat in rows:
        bx, by = TO_METRIC(float(cx_lon), float(cy_lat))
        pts.append(Point(bx, by))
    return pts


def simulate_accessibility(
    *,
    lon: float,
    lat: float,
    origin_label: str = "Yonge & Eglinton",
    mode: AccessibilityMode = "walk",
    include_road_restrictions: bool = True,
    extra_disabled_edge_ids: list[int] | None = None,
    minute_of_day: int = 495,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    persist: bool = True,
    dsn: str | None = None,
) -> AccessibilityResult:
    """Compute 15-minute / EMS-response network isochrones & civic accessibility deltas."""
    if mode not in MODE_CONFIGS:
        raise ValueError(f"Unsupported mode '{mode}'. Choose from {list(MODE_CONFIGS)}.")
    if not in_toronto_bounds(lon, lat):
        raise ValueError("Accessibility origin must lie within City of Toronto bounds.")

    disabled_set = sorted(set(extra_disabled_edge_ids or []))
    disabled_lookup = set(disabled_set)
    in_pilot = bool(disabled_set) and (
        YONGE_EGLINTON_PILOT.west - 0.005 <= lon <= YONGE_EGLINTON_PILOT.east + 0.005
        and YONGE_EGLINTON_PILOT.south - 0.005 <= lat <= YONGE_EGLINTON_PILOT.north + 0.005
    )
    coverage_scope: Literal["yonge_eglinton_pilot", "toronto_citywide"] = (
        "yonge_eglinton_pilot" if in_pilot else "toronto_citywide"
    )

    cfg = MODE_CONFIGS[mode]
    cutoffs: tuple[int, ...] = cfg["cutoffs"]
    target_min: int = int(cfg["target_benchmark_min"])

    slowdown_coeff = float(cfg["restriction_slowdown"])
    if mode == "ems_drive":
        slowdown_coeff *= mobility_factor(minute_of_day)

    ox, oy = TO_METRIC(lon, lat)
    window_radius_m = CITYWIDE_MODE_RADIUS_M[mode]

    edge_penalties: dict[int, float] = {}
    restrictions_applied = 0
    all_nodes_xy: dict[int, tuple[float, float]] = {}
    parsed_edges: list[dict[str, Any]] = []
    window_ttc_stops: list[tuple[float, float]] = []
    citywide_bldg_pts: list[Point] = []
    total_pilot_buildings = 0
    raw_facs: list[dict[str, Any]] = []

    if in_pilot:
        if include_road_restrictions:
            rr_bundle = load_pilot_road_restrictions(snapshot_id=snapshot_id, dsn=dsn)
            edge_penalties = {int(k): float(v) for k, v in rr_bundle.get("edge_capacity_penalties", {}).items()}
            restrictions_applied = int(rr_bundle.get("returned", 0))

        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT node_id, ST_X(geom_2952)::float AS x, ST_Y(geom_2952)::float AS y
                    FROM network_nodes
                    WHERE snapshot_id = %s
                    """,
                    (snapshot_id,),
                )
                all_nodes_xy = {
                    int(r["node_id"]): (float(r["x"]), float(r["y"])) for r in cur.fetchall()
                }

                cur.execute(
                    """
                    SELECT
                        edge_id,
                        source_node,
                        target_node,
                        road_class,
                        length_m::float AS length_m,
                        pedestrian_allowed,
                        vehicle_allowed,
                        ST_AsText(geom_2952) AS wkt_2952
                    FROM network_edges
                    WHERE snapshot_id = %s
                    ORDER BY edge_id
                    """,
                    (snapshot_id,),
                )
                for row in cur.fetchall():
                    parsed_edges.append(
                        {
                            "edge_id": int(row["edge_id"]),
                            "u": int(row["source_node"]),
                            "v": int(row["target_node"]),
                            "road_class": str(row["road_class"] or ""),
                            "length_m": float(row["length_m"]),
                            "pedestrian_allowed": bool(row["pedestrian_allowed"]),
                            "vehicle_allowed": bool(row["vehicle_allowed"]),
                            "geom_2952": shapely_wkt.loads(str(row["wkt_2952"])),
                        }
                    )

                cur.execute("SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s", (snapshot_id,))
                total_pilot_buildings = int(cur.fetchone()["cnt"])

                cur.execute(
                    """
                    SELECT
                        facility_id,
                        name,
                        property_type,
                        lon::float AS lon,
                        lat::float AS lat,
                        ST_X(geom_2952)::float AS x,
                        ST_Y(geom_2952)::float AS y
                    FROM energy_facilities
                    WHERE ST_Intersects(
                        geom_2952,
                        ST_Transform(ST_MakeEnvelope(%s, %s, %s, %s, 4326), 2952)
                    )
                    ORDER BY name ASC
                    """,
                    (
                        YONGE_EGLINTON_PILOT.west,
                        YONGE_EGLINTON_PILOT.south,
                        YONGE_EGLINTON_PILOT.east,
                        YONGE_EGLINTON_PILOT.north,
                    ),
                )
                raw_facs = cur.fetchall()
        window_ttc_stops = list(_load_pilot_gtfs_stop_points_2952())
    else:
        net_win = load_citywide_window(ox, oy, window_radius_m)
        all_nodes_xy = net_win["nodes_xy"]
        parsed_edges = net_win["edges"]
        window_ttc_stops = net_win["ttc_stops_2952"]
        if include_road_restrictions:
            edge_penalties, restrictions_applied = _match_citywide_road_penalties(
                ox, oy, window_radius_m, parsed_edges, mode=mode
            )
        citywide_bldg_pts = _load_duckdb_window_building_points_2952(ox, oy, window_radius_m)
        total_pilot_buildings = len(citywide_bldg_pts)

        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        facility_id,
                        name,
                        property_type,
                        lon::float AS lon,
                        lat::float AS lat,
                        ST_X(geom_2952)::float AS x,
                        ST_Y(geom_2952)::float AS y
                    FROM energy_facilities
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), %s)
                    ORDER BY geom_2952 <-> ST_SetSRID(ST_MakePoint(%s, %s), 2952)
                    LIMIT 40
                    """,
                    (ox, oy, window_radius_m, ox, oy),
                )
                raw_facs = cur.fetchall()

    # Build immutable baseline & scenario graphs
    G_base = nx.MultiGraph()
    G_scen = nx.MultiGraph()
    allowed_edges: list[dict[str, Any]] = []

    for row in parsed_edges:
        eid = int(row["edge_id"])
        u = int(row["u"])
        v = int(row["v"])
        ped = bool(row["pedestrian_allowed"])
        veh = bool(row["vehicle_allowed"])
        if not _edge_allowed_for_mode(mode, ped, veh):
            continue

        length_m = float(row["length_m"])
        speed_mps = (
            float(cfg["base_speed_mps"]) if cfg["base_speed_mps"] is not None else _ems_speed_mps(str(row["road_class"] or ""))
        )
        base_sec = length_m / max(0.5, speed_mps)
        pen = edge_penalties.get(eid, 0.0)
        scen_sec = base_sec * (1.0 + pen * slowdown_coeff)

        allowed_edges.append({"edge_id": eid, "u": u, "v": v, "geom_2952": row["geom_2952"]})

        G_base.add_edge(u, v, key=eid, edge_id=eid, travel_sec=base_sec)
        if eid not in disabled_lookup:
            G_scen.add_edge(u, v, key=eid, edge_id=eid, travel_sec=scen_sec)

    if G_base.number_of_nodes() == 0:
        raise ValueError(f"No routable network edges available for mode '{mode}' near ({lon:.4f}, {lat:.4f}).")

    active_nodes_xy = {nid: all_nodes_xy[nid] for nid in G_base.nodes() if nid in all_nodes_xy}
    snapped_node_id, snap_distance_m = _nearest_node(ox, oy, active_nodes_xy)
    origin_node_xy = active_nodes_xy[snapped_node_id]

    dijkstra_cutoff_sec = float(max(cutoffs)) * 60.0 + 300.0
    base_dist = nx.single_source_dijkstra_path_length(
        G_base, snapped_node_id, cutoff=dijkstra_cutoff_sec, weight="travel_sec"
    )
    scen_dist = (
        nx.single_source_dijkstra_path_length(
            G_scen, snapped_node_id, cutoff=dijkstra_cutoff_sec, weight="travel_sec"
        )
        if G_scen.has_node(snapped_node_id)
        else {}
    )

    # Evaluate isochrone bands + exact building counts
    bands: list[IsochroneBand] = []
    if in_pilot:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                for t_min in cutoffs:
                    cutoff_sec = float(t_min) * 60.0
                    base_shed = _build_band_shed_2952(origin_node_xy, base_dist, allowed_edges, cutoff_sec)
                    scen_shed = _build_band_shed_2952(
                        origin_node_xy,
                        scen_dist,
                        [e for e in allowed_edges if e["edge_id"] not in disabled_lookup],
                        cutoff_sec,
                    )

                    base_area_km2 = round(float(base_shed.area) / 1_000_000.0, 3) if base_shed is not None else 0.0
                    scen_area_km2 = round(float(scen_shed.area) / 1_000_000.0, 3) if scen_shed is not None else 0.0
                    area_delta_pct = (
                        round(((scen_area_km2 - base_area_km2) / base_area_km2) * 100.0, 1)
                        if base_area_km2 > 0
                        else 0.0
                    )

                    base_bldgs = 0
                    if base_shed is not None and not base_shed.is_empty:
                        cur.execute(
                            "SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s AND ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))",
                            (snapshot_id, base_shed.wkt),
                        )
                        base_bldgs = int(cur.fetchone()["cnt"])

                    scen_bldgs = 0
                    if scen_shed is not None and not scen_shed.is_empty:
                        cur.execute(
                            "SELECT COUNT(*)::int AS cnt FROM buildings_3d WHERE snapshot_id = %s AND ST_Intersects(footprint_2952, ST_GeomFromText(%s, 2952))",
                            (snapshot_id, scen_shed.wkt),
                        )
                        scen_bldgs = int(cur.fetchone()["cnt"])

                    bands.append(
                        IsochroneBand(
                            minutes=t_min,
                            baseline_area_km2=base_area_km2,
                            scenario_area_km2=scen_area_km2,
                            area_delta_pct=area_delta_pct,
                            baseline_buildings_reached=base_bldgs,
                            scenario_buildings_reached=scen_bldgs,
                            buildings_delta=scen_bldgs - base_bldgs,
                            baseline_geometry_4326=(
                                {
                                    "type": "Feature",
                                    "properties": {"minutes": t_min, "variant": "baseline"},
                                    "geometry": mapping(transform(TO_DISPLAY, base_shed)),
                                }
                                if base_shed is not None
                                else None
                            ),
                            scenario_geometry_4326=(
                                {
                                    "type": "Feature",
                                    "properties": {"minutes": t_min, "variant": "scenario"},
                                    "geometry": mapping(transform(TO_DISPLAY, scen_shed)),
                                }
                                if scen_shed is not None
                                else None
                            ),
                        )
                    )
    else:
        for t_min in cutoffs:
            cutoff_sec = float(t_min) * 60.0
            base_shed = _build_band_shed_2952(origin_node_xy, base_dist, allowed_edges, cutoff_sec)
            scen_shed = _build_band_shed_2952(
                origin_node_xy,
                scen_dist,
                [e for e in allowed_edges if e["edge_id"] not in disabled_lookup],
                cutoff_sec,
            )

            base_area_km2 = round(float(base_shed.area) / 1_000_000.0, 3) if base_shed is not None else 0.0
            scen_area_km2 = round(float(scen_shed.area) / 1_000_000.0, 3) if scen_shed is not None else 0.0
            area_delta_pct = (
                round(((scen_area_km2 - base_area_km2) / base_area_km2) * 100.0, 1)
                if base_area_km2 > 0
                else 0.0
            )

            base_bldgs = 0
            if base_shed is not None and not base_shed.is_empty:
                prep_base = prep(base_shed)
                base_bldgs = sum(1 for pt in citywide_bldg_pts if prep_base.contains(pt))

            scen_bldgs = 0
            if scen_shed is not None and not scen_shed.is_empty:
                prep_scen = prep(scen_shed)
                scen_bldgs = sum(1 for pt in citywide_bldg_pts if prep_scen.contains(pt))

            bands.append(
                IsochroneBand(
                    minutes=t_min,
                    baseline_area_km2=base_area_km2,
                    scenario_area_km2=scen_area_km2,
                    area_delta_pct=area_delta_pct,
                    baseline_buildings_reached=base_bldgs,
                    scenario_buildings_reached=scen_bldgs,
                    buildings_delta=scen_bldgs - base_bldgs,
                    baseline_geometry_4326=(
                        {
                            "type": "Feature",
                            "properties": {"minutes": t_min, "variant": "baseline"},
                            "geometry": mapping(transform(TO_DISPLAY, base_shed)),
                        }
                        if base_shed is not None
                        else None
                    ),
                    scenario_geometry_4326=(
                        {
                            "type": "Feature",
                            "properties": {"minutes": t_min, "variant": "scenario"},
                            "geometry": mapping(transform(TO_DISPLAY, scen_shed)),
                        }
                        if scen_shed is not None
                        else None
                    ),
                )
            )

    # Evaluate civic destination travel times
    civic_destinations: list[CivicDestinationAccess] = []
    for fac in raw_facs:
        cat = _categorize_civic_facility(str(fac["name"]), fac["property_type"])
        if cat is None:
            continue
        dest_node, dest_snap_m = _nearest_node(float(fac["x"]), float(fac["y"]), active_nodes_xy)
        if dest_snap_m > 350.0:
            continue
        walk_off_net_sec = dest_snap_m / (4.8 / 3.6 if mode != "ems_drive" else 6.0)

        b_sec = base_dist.get(dest_node)
        s_sec = scen_dist.get(dest_node)
        b_total_sec = (b_sec + walk_off_net_sec) if b_sec is not None else None
        s_total_sec = (s_sec + walk_off_net_sec) if s_sec is not None else None

        b_min = round(b_total_sec / 60.0, 2) if b_total_sec is not None else None
        s_min = round(s_total_sec / 60.0, 2) if s_total_sec is not None else None
        delay_sec = round(s_total_sec - b_total_sec, 1) if (b_total_sec is not None and s_total_sec is not None) else None

        civic_destinations.append(
            CivicDestinationAccess(
                destination_id=str(fac["facility_id"]),
                name=str(fac["name"]),
                category=cat,
                lon=round(float(fac["lon"]), 6),
                lat=round(float(fac["lat"]), 6),
                baseline_travel_min=b_min,
                scenario_travel_min=s_min,
                delay_sec=delay_sec,
                baseline_status="REACHABLE" if b_min is not None else "UNREACHABLE",
                scenario_status="REACHABLE" if s_min is not None else "UNREACHABLE",
                within_target_baseline=(b_min is not None and b_min <= target_min),
                within_target_scenario=(s_min is not None and s_min <= target_min),
            )
        )

    # TTC transit stops within 5 minutes (meaningful only for active modes walk/cycle)
    stops_base_5m = 0
    stops_scen_5m = 0
    if mode != "ems_drive":
        seen_stop_cells: set[tuple[int, int]] = set()
        for sx, sy in window_ttc_stops:
            if math.hypot(sx - ox, sy - oy) > 1200.0:
                continue
            cell = (int(round(sx / 25.0)), int(round(sy / 25.0)))
            if cell in seen_stop_cells:
                continue
            snid, sdist = _nearest_node(sx, sy, active_nodes_xy)
            if sdist > 150.0:
                continue
            seen_stop_cells.add(cell)
            if snid in base_dist and (base_dist[snid] + sdist / 1.333) <= 300.0:
                stops_base_5m += 1
            if snid in scen_dist and (scen_dist[snid] + sdist / 1.333) <= 300.0:
                stops_scen_5m += 1

    target_band = next((b for b in bands if b.minutes == target_min), bands[-1])
    max_area_km2 = _THEORETICAL_MAX_KM2[mode]
    cov_base = round(min(100.0, (target_band.baseline_area_km2 / max_area_km2) * 100.0), 1) if max_area_km2 > 0 else 0.0
    cov_scen = round(min(100.0, (target_band.scenario_area_km2 / max_area_km2) * 100.0), 1) if max_area_km2 > 0 else 0.0
    retention_ratio = (
        min(1.0, target_band.scenario_area_km2 / target_band.baseline_area_km2)
        if target_band.baseline_area_km2 > 0
        else 1.0
    )

    score_base = _compute_civic_score_for_state(
        civic_destinations,
        stops_base_5m,
        mode=mode,
        efficiency_pct=cov_base,
        area_retention_ratio=1.0,
        scenario=False,
    )
    score_scen = _compute_civic_score_for_state(
        civic_destinations,
        stops_scen_5m,
        mode=mode,
        efficiency_pct=cov_scen,
        area_retention_ratio=retention_ratio,
        scenario=True,
    )

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "mode": mode,
                "include_road_restrictions": include_road_restrictions,
                "disabled_edge_ids": disabled_set,
                "minute_of_day": minute_of_day,
                "snapshot_id": snapshot_id,
                "tenant_id": tenant_id,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    scenario_id = f"access-{uuid.uuid4().hex[:10]}"

    if persist:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO scenarios (scenario_id, baseline_snapshot_id, tenant_id, scenario_type, title, assumptions)
                    VALUES (%s, %s, %s, 'accessibility_isochrone', %s, %s::jsonb)
                    ON CONFLICT (scenario_id) DO NOTHING
                    """,
                    (
                        scenario_id,
                        snapshot_id,
                        tenant_id,
                        f"{cfg['mode_label']} from {origin_label}",
                        json.dumps(
                            {
                                "lon": lon,
                                "lat": lat,
                                "mode": mode,
                                "include_road_restrictions": include_road_restrictions,
                                "disabled_edge_ids": disabled_set,
                                "minute_of_day": minute_of_day,
                            }
                        ),
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_changes (scenario_id, target_table, target_id, action, change_payload)
                    VALUES (%s, 'network_edges', %s, 'evaluate_accessibility', %s::jsonb)
                    """,
                    (
                        scenario_id,
                        str(snapped_node_id),
                        json.dumps({"mode": mode, "disabled_edge_ids": disabled_set}),
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_results (
                        scenario_id, metric_name, metric_value, metric_unit,
                        baseline_value, delta_value, affected_feature_ids,
                        tool_version, input_hash_sha256, confidence_flag, limitations_note
                    )
                    VALUES (%s, 'civic_access_score', %s, 'score_0_100', %s, %s, %s::jsonb, %s, %s, 'deterministic_graph_isochrone', %s)
                    """,
                    (
                        scenario_id,
                        score_scen,
                        score_base,
                        round(score_scen - score_base, 1),
                        json.dumps([str(eid) for eid in disabled_set]),
                        TOOL_VERSION,
                        input_hash,
                        "Deterministic Dijkstra isochrones on Toronto Centreline graph in EPSG:2952; assumes unimpeded signals and excludes turn bans.",
                    ),
                )
            conn.commit()

    extra_disclosures: list[str] = [
        "Citywide network excludes unbuilt/boundary lines (PENDING/GEOSTATISTICAL), blocks pedestrians on expressways/ramps, and blocks fire apparatus on laneways.",
        "Reach % measures Network Reachability Efficiency (pedshed ratio: isochrone area / theoretical crow-fly travel circle) for citywide comparability.",
        "Road restriction slowdown applies currently active High/Medium restrictions only (Walk mode responds only to active High-impact sidewalk/full closures).",
        "EMS/Fire 4-minute target reflects NFPA 1710 travel-time benchmark (excludes turnout/dispatch time and intersection signal preemption).",
    ]
    if not civic_destinations:
        extra_disclosures.append(
            "0 municipal EWRB civic facilities fall within this analysis window; Civic Access Score reflects network reachability & transit access."
        )

    return AccessibilityResult(
        scenario_id=scenario_id,
        snapshot_id=snapshot_id,
        tenant_id=tenant_id,
        coverage_scope=coverage_scope,
        mode=mode,
        mode_label=cfg["mode_label"],
        target_benchmark_min=target_min,
        origin_lon=round(lon, 6),
        origin_lat=round(lat, 6),
        origin_label=origin_label,
        snapped_node_id=snapped_node_id,
        snap_distance_m=snap_distance_m,
        minute_of_day=minute_of_day,
        clock_label=f"{(minute_of_day % 1440) // 60:02d}:{(minute_of_day % 1440) % 60:02d}",
        include_road_restrictions=include_road_restrictions,
        active_restrictions_applied=restrictions_applied,
        disabled_edge_ids=disabled_set,
        total_pilot_buildings=total_pilot_buildings,
        target_coverage_pct_baseline=cov_base,
        target_coverage_pct_scenario=cov_scen,
        target_coverage_delta_pct=round(cov_scen - cov_base, 1),
        civic_access_score_baseline=score_base,
        civic_access_score_scenario=score_scen,
        transit_stops_within_5min_baseline=stops_base_5m,
        transit_stops_within_5min_scenario=stops_scen_5m,
        bands=bands,
        civic_destinations=civic_destinations,
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=[
            "Deterministic shortest-time Dijkstra paths in EPSG:2952 on Toronto Centreline v2"
            + (
                " (citywide road graph + DuckDB 3D Massing + TTC GTFS stops)."
                if coverage_scope == "toronto_citywide"
                else " (PostGIS pilot corridor graph)."
            ),
            *extra_disclosures,
        ],
    )
