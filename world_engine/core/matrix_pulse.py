"""Milestone 1 — Real-Data Matrix Pulse Engine (TTC GTFS Streams + Diurnal Thermal/Gas Telemetry).

Every moving transit stream and telemetry metric carries an explicit Reality Tier tag:
  - TIER 1 · OBSERVED: PostGIS 3D building volumes, streets, permits
  - TIER 2 · SCHEDULED / CALIBRATED: Official TTC GTFS weekday timetable (2026-11-04) +
    temperature-driven diurnal thermal/gas load proxy
  - TIER 3 · COUNTERFACTUAL: User-triggered Integrity Dig / Valve Isolation / What-If states

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import math
import zipfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from world_engine.config import (
    CSA_Z662_CORRIDOR_M,
    DATA_DIR,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    TOOL_VERSION,
    WORLD_SOURCE_DIR,
    YONGE_EGLINTON_PILOT,
)
from world_engine.db import get_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

GTFS_CACHE_PATH = WORLD_SOURCE_DIR / "ttc-yonge-eglinton-weekday.json"
GTFS_DIR_CANDIDATES = (
    DATA_DIR / "transport-source" / "20261113T225930149203Z",
    DATA_DIR / "transport-source",
)


class MatrixTelemetryResponse(BaseModel):
    minute_of_day: int
    clock_label: str
    ambient_temp_c: float
    segment_id: str
    tenant_id: str
    corridor_building_volume_m3: float
    diurnal_demand_factor: float
    heating_degree_factor: float
    corridor_thermal_load_index: float
    estimated_feeder_utilization_pct: float
    active_ttc_vehicles_now: int
    active_subway_trains_now: int
    active_surface_buses_now: int
    corridor_bus_departures_per_hour: int
    dig_window_advisory: str
    reality_tiers: list[dict[str, str]]
    tool_version: str
    input_hash_sha256: str


def _parse_gtfs_time_sec(text: str) -> int | None:
    parts = text.strip().split(":")
    if len(parts) != 3:
        return None
    try:
        h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
        sec = h * 3600 + m * 60 + s
        # Wrap post-midnight GTFS times (24:00..27:59) cleanly into 0..86399
        return sec % 86400
    except ValueError:
        return None


def _locate_gtfs_archive() -> tuple[Path, dict[str, Any]]:
    for d in GTFS_DIR_CANDIDATES:
        zpath = d / "merged.zip"
        rpath = d / "receipt.json"
        if zpath.exists():
            receipt = json.loads(rpath.read_text(encoding="utf-8")) if rpath.exists() else {}
            return zpath, receipt
    raise FileNotFoundError("No verified TTC GTFS merged.zip archive found under data/transport-source/")


def build_or_load_gtfs_pilot_schedule(force_rebuild: bool = False) -> dict[str, Any]:
    """Extract and cache real weekday TTC trips traversing the Yonge-Eglinton pilot bounds."""
    if GTFS_CACHE_PATH.exists() and not force_rebuild:
        return json.loads(GTFS_CACHE_PATH.read_text(encoding="utf-8"))

    zip_path, receipt = _locate_gtfs_archive()
    logging.info("Extracting real weekday TTC GTFS trajectories from %s ...", zip_path)

    # Expand pilot bounds slightly (~350m) so vehicles enter/exit smoothly across edges
    pad = 0.0035
    west = YONGE_EGLINTON_PILOT.west - pad
    south = YONGE_EGLINTON_PILOT.south - pad
    east = YONGE_EGLINTON_PILOT.east + pad
    north = YONGE_EGLINTON_PILOT.north + pad

    with zipfile.ZipFile(zip_path, "r") as zf:
        # 1. Pick primary Monday-Friday weekday service_ids
        weekday_services: set[str] = set()
        with io.TextIOWrapper(zf.open("calendar.txt"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if row.get("monday") == "1" and row.get("wednesday") == "1" and row.get("friday") == "1":
                    weekday_services.add(row["service_id"])
        if not weekday_services:
            weekday_services = {"1"}

        # 2. Load routes metadata (route_type: 1=Subway, 0=Tram/LRT, 3=Bus)
        routes: dict[str, dict[str, Any]] = {}
        with io.TextIOWrapper(zf.open("routes.txt"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                rtype = int(row.get("route_type") or 3)
                mode = "subway" if rtype == 1 else ("lrt_streetcar" if rtype == 0 else "bus")
                routes[row["route_id"]] = {
                    "short_name": (row.get("route_short_name") or row["route_id"]).strip(),
                    "long_name": (row.get("route_long_name") or "").strip(),
                    "mode": mode,
                }

        # 3. Filter stops inside padded Yonge-Eglinton bounds
        pilot_stops: dict[str, tuple[float, float, str]] = {}
        with io.TextIOWrapper(zf.open("stops.txt"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                try:
                    lat = float(row["stop_lat"])
                    lon = float(row["stop_lon"])
                except (KeyError, ValueError):
                    continue
                if west <= lon <= east and south <= lat <= north:
                    pilot_stops[row["stop_id"]] = (round(lon, 6), round(lat, 6), (row.get("stop_name") or "").strip())

        # 4. Map weekday trips -> route_id
        weekday_trips: dict[str, tuple[str, str]] = {}
        with io.TextIOWrapper(zf.open("trips.txt"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if row.get("service_id") in weekday_services:
                    weekday_trips[row["trip_id"]] = (
                        row["route_id"],
                        (row.get("trip_headsign") or "").strip(),
                    )

        # 5. Stream stop_times.txt and keep ordered segments inside Yonge-Eglinton
        trip_points: dict[str, list[tuple[int, int, float, float]]] = {}
        with io.TextIOWrapper(zf.open("stop_times.txt"), encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                sid = row.get("stop_id")
                if sid not in pilot_stops:
                    continue
                tid = row.get("trip_id")
                if tid not in weekday_trips:
                    continue
                tsec = _parse_gtfs_time_sec(row.get("departure_time") or row.get("arrival_time") or "")
                if tsec is None:
                    continue
                seq = int(row.get("stop_sequence") or 0)
                lon, lat, _ = pilot_stops[sid]
                trip_points.setdefault(tid, []).append((seq, tsec, lon, lat))

    # Build compact serializable trajectories (only trips with >= 2 monotonic stop points inside pilot)
    trajectories: list[dict[str, Any]] = []
    hourly_counts = [0] * 24
    route_counts: dict[str, int] = {}

    for tid, pts in trip_points.items():
        if len(pts) < 2:
            continue
        pts.sort(key=lambda x: x[0])
        # Enforce strictly non-decreasing timestamps (exclude midnight wrap splits cleanly)
        cleaned: list[list[float]] = []
        last_t = -1
        for _, tsec, lon, lat in pts:
            if tsec >= last_t:
                cleaned.append([tsec, lon, lat])
                last_t = tsec
        if len(cleaned) < 2 or (cleaned[-1][0] - cleaned[0][0]) > 5400:
            continue

        route_id, headsign = weekday_trips[tid]
        rmeta = routes.get(route_id, {"short_name": route_id, "long_name": "", "mode": "bus"})
        short = rmeta["short_name"]
        route_counts[short] = route_counts.get(short, 0) + 1
        start_hr = int(cleaned[0][0] // 3600) % 24
        hourly_counts[start_hr] += 1

        trajectories.append(
            {
                "trip_id": tid,
                "route": short,
                "mode": rmeta["mode"],
                "headsign": headsign,
                "t0": int(cleaned[0][0]),
                "t1": int(cleaned[-1][0]),
                # Compact [time_sec, lon, lat] waypoints
                "pts": cleaned,
            }
        )

    trajectories.sort(key=lambda tr: (tr["t0"], tr["route"], tr["trip_id"]))

    payload = {
        "reality_tier": "TIER 2 · SCHEDULED GTFS",
        "source": {
            "dataset": "Merged GTFS TTC Routes and Schedules",
            "licence": "Open Government Licence – Toronto",
            "source_modified_at": receipt.get("source_modified_at", "2026-11-04"),
            "archive_sha256": receipt.get("sha256", "local-gtfs"),
            "weekday_service_ids": sorted(weekday_services),
        },
        "summary": {
            "pilot_stops": len(pilot_stops),
            "weekday_trips_in_pilot": len(trajectories),
            "distinct_routes": len(route_counts),
            "top_routes": sorted(route_counts.items(), key=lambda kv: kv[1], reverse=True)[:12],
            "hourly_trip_starts": hourly_counts,
        },
        "trajectories": trajectories,
    }

    WORLD_SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    GTFS_CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")
    logging.info(
        "Cached %d real weekday TTC trajectories across %d routes in Yonge-Eglinton",
        len(trajectories),
        len(route_counts),
    )
    return payload


def diurnal_demand_curve(minute_of_day: int) -> float:
    """Smooth diurnal mixed residential/commercial thermal & urban activity multiplier [0.54..1.00]."""
    h = (minute_of_day % 1440) / 60.0
    # Morning peak ~08:00, evening peak ~19:00, overnight trough ~03:00
    morning = 0.34 * math.exp(-((h - 8.0) ** 2) / 5.5)
    evening = 0.28 * math.exp(-((h - 19.0) ** 2) / 7.0)
    midday = 0.16 * math.exp(-((h - 13.5) ** 2) / 14.0)
    base = 0.54
    return round(min(1.0, base + morning + evening + midday), 4)


def compute_matrix_telemetry(
    *,
    minute_of_day: int,
    ambient_temp_c: float,
    segment_id: str,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    dsn: str | None = None,
) -> MatrixTelemetryResponse:
    """Compute live time-of-day telemetry coupling GTFS active vehicles + corridor thermal/gas load."""
    minute = max(0, min(1439, int(minute_of_day)))
    sec_now = minute * 60
    hh, mm = divmod(minute, 60)
    clock_label = f"{hh:02d}:{mm:02d}"

    # 1. Observed PostGIS 3D building volume inside active segment's 200m corridor
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COALESCE(SUM(ST_Area(b.footprint_2952) * COALESCE(b.max_height_m, 6.0)), 0.0)::float AS vol_m3
                FROM buildings_3d b
                JOIN pipeline_segments p
                  ON p.segment_id = %s AND p.snapshot_id = %s AND p.tenant_id = %s
                WHERE b.snapshot_id = %s
                  AND ST_DWithin(b.footprint_2952, ST_Force2D(p.geom_3d_2952), %s)
                """,
                (segment_id, snapshot_id, tenant_id, snapshot_id, CSA_Z662_CORRIDOR_M),
            )
            row = cur.fetchone()
            vol_m3 = float(row["vol_m3"]) if row else 0.0

    # 2. Calibrated thermal & gas feeder utilization proxy (base hot-water/cooking 0.24 + space heating HDD)
    diurnal = diurnal_demand_curve(minute)
    hdd_factor = round(max(0.0, min(1.0, (18.0 - ambient_temp_c) / 33.0)), 4)
    cooling_factor = round(max(0.0, min(1.0, (ambient_temp_c - 22.0) / 15.0)), 4)
    # Thermal load reflects winter heating (gas-dominant) + summer cooling (electric/chiller)
    thermal_index = round(min(100.0, (0.24 + 0.76 * max(hdd_factor, 0.55 * cooling_factor)) * diurnal * 100.0), 1)
    # Gas feeder utilization peaks sharply during cold winter morning warm-ups
    gas_util_pct = round(min(99.0, (22.0 + 73.0 * hdd_factor) * diurnal), 1)

    # 3. Exact active TTC vehicles right now from cached GTFS trajectories
    gtfs = build_or_load_gtfs_pilot_schedule()
    active_subway = 0
    active_bus = 0
    corridor_bus_window = 0
    w_start = max(0, sec_now - 1800)
    w_end = min(86399, sec_now + 1800)

    for tr in gtfs["trajectories"]:
        if tr["t0"] <= sec_now <= tr["t1"]:
            if tr["mode"] == "subway":
                active_subway += 1
            else:
                active_bus += 1
        if tr["mode"] != "subway" and w_start <= tr["t0"] <= w_end:
            corridor_bus_window += 1

    active_total = active_subway + active_bus
    if corridor_bus_window >= 90 or gas_util_pct >= 78.0:
        advisory = (
            f"HIGH-IMPACT WINDOW ({clock_label}): {corridor_bus_window} surface bus trips/hr & "
            f"{gas_util_pct:.0f}% gas feeder proxy load. Defer non-emergency Integrity Digs to 23:00–05:00."
        )
    elif corridor_bus_window >= 40:
        advisory = (
            f"MODERATE TRAFFIC WINDOW ({clock_label}): {corridor_bus_window} surface bus trips/hr; "
            "lane-reduction staging and TTC detour notice required."
        )
    else:
        advisory = (
            f"OPTIMAL MAINTENANCE WINDOW ({clock_label}): Low surface transit density ({corridor_bus_window} bus trips/hr) "
            f"and reduced feeder load ({gas_util_pct:.0f}%)."
        )

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "minute_of_day": minute,
                "ambient_temp_c": round(ambient_temp_c, 1),
                "segment_id": segment_id,
                "tenant_id": tenant_id,
                "gtfs_sha256": gtfs["source"]["archive_sha256"],
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return MatrixTelemetryResponse(
        minute_of_day=minute,
        clock_label=clock_label,
        ambient_temp_c=round(ambient_temp_c, 1),
        segment_id=segment_id,
        tenant_id=tenant_id,
        corridor_building_volume_m3=round(vol_m3, 1),
        diurnal_demand_factor=diurnal,
        heating_degree_factor=hdd_factor,
        corridor_thermal_load_index=thermal_index,
        estimated_feeder_utilization_pct=gas_util_pct,
        active_ttc_vehicles_now=active_total,
        active_subway_trains_now=active_subway,
        active_surface_buses_now=active_bus,
        corridor_bus_departures_per_hour=corridor_bus_window,
        dig_window_advisory=advisory,
        reality_tiers=[
            {"tier": "TIER 1 · OBSERVED", "detail": "PostGIS 3D Massing volumes, Centreline graph, Active Building Permits"},
            {
                "tier": "TIER 2 · SCHEDULED / CALIBRATED",
                "detail": f"TTC GTFS weekday feed ({gtfs['source']['source_modified_at']}) & HDD/diurnal thermal proxy",
            },
            {"tier": "TIER 3 · COUNTERFACTUAL", "detail": "Interactive Integrity Dig valve isolations, road closures & hypothetical massing"},
        ],
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
    )


if __name__ == "__main__":
    data = build_or_load_gtfs_pilot_schedule(force_rebuild=True)
    print(json.dumps(data["summary"], indent=2))
