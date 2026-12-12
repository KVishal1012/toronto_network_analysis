"""Citywide Toronto Centreline v2 & TTC GTFS Spatial Graph Index.

Builds an atomic local SQLite spatial-grid cache (`data/world-source/toronto-centreline-graph.sqlite`)
from verified local Toronto Open Data Centreline v2 (64,394 features) and TTC GTFS `stops.txt`
(12,001 stops) projected to `EPSG:2952` (NAD83 / MTM Zone 10).

Provides sub-200ms windowed subgraph slicing around any City of Toronto coordinate for
citywide 15-Minute City (Walk/Cycle) and NFPA 1710 EMS/Fire accessibility analysis.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely import wkb as shapely_wkb
from shapely.geometry import LineString, shape
from shapely.ops import transform

from world_engine.config import DATA_DIR, DISPLAY_SRID, METRIC_SRID, WORLD_SOURCE_DIR
from world_engine.ingest.load_postgis import EXCLUDED_ROAD_SUBSTRINGS

CENTRELINE_GEOJSON_PATH = (
    DATA_DIR
    / "planning-source"
    / "786db8e402cfa1102474c01f2d1b3b3287f091d8e0574e9ce3405dc62bb1af47"
)
TTC_GTFS_ZIP_PATH = DATA_DIR / "transport-source" / "merged.zip"
CITYWIDE_NETWORK_DB_PATH = WORLD_SOURCE_DIR / "toronto-centreline-graph.sqlite"
NETWORK_SCHEMA_VERSION = "v2"

TO_METRIC = Transformer.from_crs(
    f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True
).transform


def ensure_citywide_network_cache(force_rebuild: bool = False) -> Path:
    """Build or validate the local citywide Toronto Centreline + TTC GTFS spatial SQLite cache."""
    if not force_rebuild and CITYWIDE_NETWORK_DB_PATH.exists():
        try:
            con = sqlite3.connect(str(CITYWIDE_NETWORK_DB_PATH))
            try:
                ver_row = con.execute(
                    "SELECT value FROM meta WHERE key = 'version'"
                ).fetchone()
                edge_cnt = con.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
                stop_cnt = con.execute("SELECT COUNT(*) FROM ttc_stops").fetchone()[0]
                if (
                    ver_row
                    and ver_row[0] == NETWORK_SCHEMA_VERSION
                    and int(edge_cnt) > 10000
                    and int(stop_cnt) > 1000
                ):
                    return CITYWIDE_NETWORK_DB_PATH
            finally:
                con.close()
        except sqlite3.Error:
            pass

    if not CENTRELINE_GEOJSON_PATH.exists():
        raise FileNotFoundError(
            f"Toronto Centreline v2 archive missing at {CENTRELINE_GEOJSON_PATH}."
        )

    WORLD_SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = CITYWIDE_NETWORK_DB_PATH.with_suffix(".sqlite.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    data = json.loads(CENTRELINE_GEOJSON_PATH.read_text(encoding="utf-8"))
    features = data.get("features", [])

    node_key_to_id: dict[str, int] = {}
    nodes_rows: list[tuple[int, float, float]] = []
    edges_rows: list[tuple[Any, ...]] = []
    grid_rows: list[tuple[int, int, int]] = []

    def get_node_id(x: float, y: float) -> int:
        key = f"{round(x, 1):.1f},{round(y, 1):.1f}"
        nid = node_key_to_id.get(key)
        if nid is None:
            nid = len(nodes_rows) + 1
            node_key_to_id[key] = nid
            nodes_rows.append((nid, x, y))
        return nid

    edge_id = 0
    for idx, feat in enumerate(features):
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        props = feat.get("properties") or {}
        fdesc = str(
            props.get("FEATURE_CODE_DESC") or props.get("FCODE_DESC") or ""
        ).upper()
        if any(sub in fdesc for sub in EXCLUDED_ROAD_SUBSTRINGS) or "PENDING" in fdesc or "GEOSTATISTICAL" in fdesc:
            continue

        g4326 = shape(geom_raw)
        if g4326.is_empty or not g4326.is_valid:
            continue
        g2952 = transform(TO_METRIC, g4326)
        lines = list(g2952.geoms) if g2952.geom_type == "MultiLineString" else [g2952]
        cl_id = str(
            props.get("CENTRELINE_ID")
            or props.get("GEO_ID")
            or props.get("_id")
            or idx
        )
        street_name = str(
            props.get("LINEAR_NAME_FULL") or props.get("LF_NAME") or "Unnamed"
        )
        ped_allowed = 0 if ("EXPRESSWAY" in fdesc or "RAMP" in fdesc or "BUSWAY" in fdesc) else 1
        veh_allowed = 0 if ("WALKWAY" in fdesc or "TRAIL" in fdesc or "LANEWAY" in fdesc) else 1

        for line in lines:
            if not isinstance(line, LineString) or line.length < 0.5 or not line.is_valid:
                continue
            coords = list(line.coords)
            u = get_node_id(coords[0][0], coords[0][1])
            v = get_node_id(coords[-1][0], coords[-1][1])
            if u == v:
                continue
            edge_id += 1
            min_x, min_y, max_x, max_y = line.bounds
            edges_rows.append(
                (
                    edge_id,
                    cl_id,
                    street_name,
                    fdesc or "ROAD",
                    u,
                    v,
                    float(line.length),
                    ped_allowed,
                    veh_allowed,
                    float(min_x),
                    float(min_y),
                    float(max_x),
                    float(max_y),
                    line.wkb,
                )
            )
            c_x0 = int(math.floor(min_x / 1000.0))
            c_x1 = int(math.floor(max_x / 1000.0))
            c_y0 = int(math.floor(min_y / 1000.0))
            c_y1 = int(math.floor(max_y / 1000.0))
            for cx in range(c_x0, c_x1 + 1):
                for cy in range(c_y0, c_y1 + 1):
                    grid_rows.append((cx, cy, edge_id))

    stops_rows: list[tuple[Any, ...]] = []
    if TTC_GTFS_ZIP_PATH.exists():
        seen_stop_ids: set[str] = set()
        with zipfile.ZipFile(TTC_GTFS_ZIP_PATH, "r") as zf:
            if "stops.txt" in zf.namelist():
                raw_txt = zf.read("stops.txt").decode("utf-8", errors="ignore")
                reader = csv.DictReader(io.StringIO(raw_txt))
                for r in reader:
                    sid = str(r.get("stop_id") or "").strip()
                    if not sid or sid in seen_stop_ids:
                        continue
                    try:
                        lon = float(r.get("stop_lon") or "")
                        lat = float(r.get("stop_lat") or "")
                    except ValueError:
                        continue
                    seen_stop_ids.add(sid)
                    sx, sy = TO_METRIC(lon, lat)
                    stops_rows.append(
                        (
                            sid,
                            str(r.get("stop_name") or sid).strip(),
                            float(sx),
                            float(sy),
                            int(math.floor(sx / 1000.0)),
                            int(math.floor(sy / 1000.0)),
                        )
                    )

    con = sqlite3.connect(str(tmp_path))
    try:
        con.execute("PRAGMA journal_mode = OFF")
        con.execute("PRAGMA synchronous = OFF")
        con.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE nodes (
                node_id INTEGER PRIMARY KEY,
                x REAL NOT NULL,
                y REAL NOT NULL
            );
            CREATE TABLE edges (
                edge_id INTEGER PRIMARY KEY,
                centreline_id TEXT,
                street_name TEXT,
                road_class TEXT,
                u INTEGER NOT NULL,
                v INTEGER NOT NULL,
                length_m REAL NOT NULL,
                pedestrian_allowed INTEGER NOT NULL,
                vehicle_allowed INTEGER NOT NULL,
                min_x REAL NOT NULL,
                min_y REAL NOT NULL,
                max_x REAL NOT NULL,
                max_y REAL NOT NULL,
                wkb_2952 BLOB NOT NULL
            );
            CREATE TABLE edge_grid (
                cell_x INTEGER NOT NULL,
                cell_y INTEGER NOT NULL,
                edge_id INTEGER NOT NULL
            );
            CREATE TABLE ttc_stops (
                stop_id TEXT PRIMARY KEY,
                stop_name TEXT,
                x REAL NOT NULL,
                y REAL NOT NULL,
                cell_x INTEGER NOT NULL,
                cell_y INTEGER NOT NULL
            );
            """
        )
        con.executemany("INSERT INTO nodes (node_id, x, y) VALUES (?, ?, ?)", nodes_rows)
        con.executemany(
            """
            INSERT INTO edges (
                edge_id, centreline_id, street_name, road_class, u, v, length_m,
                pedestrian_allowed, vehicle_allowed, min_x, min_y, max_x, max_y, wkb_2952
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            edges_rows,
        )
        con.executemany(
            "INSERT INTO edge_grid (cell_x, cell_y, edge_id) VALUES (?, ?, ?)",
            grid_rows,
        )
        con.executemany(
            "INSERT INTO ttc_stops (stop_id, stop_name, x, y, cell_x, cell_y) VALUES (?, ?, ?, ?, ?, ?)",
            stops_rows,
        )
        con.executescript(
            """
            CREATE INDEX idx_edge_grid ON edge_grid(cell_x, cell_y);
            CREATE INDEX idx_ttc_stops_grid ON ttc_stops(cell_x, cell_y);
            """
        )
        con.execute(
            "INSERT INTO meta (key, value) VALUES ('version', ?)",
            (NETWORK_SCHEMA_VERSION,),
        )
        con.commit()
    finally:
        con.close()

    os.replace(tmp_path, CITYWIDE_NETWORK_DB_PATH)
    return CITYWIDE_NETWORK_DB_PATH


def load_citywide_window(ox: float, oy: float, radius_m: float) -> dict[str, Any]:
    """Load routable Centreline edges, nodes & TTC stops within radius_m of (ox, oy) EPSG:2952."""
    db_path = ensure_citywide_network_cache()
    min_x, max_x = ox - radius_m, ox + radius_m
    min_y, max_y = oy - radius_m, oy + radius_m
    cx0, cx1 = int(math.floor(min_x / 1000.0)), int(math.floor(max_x / 1000.0))
    cy0, cy1 = int(math.floor(min_y / 1000.0)), int(math.floor(max_y / 1000.0))

    con = sqlite3.connect(str(db_path))
    try:
        edge_rows = con.execute(
            """
            SELECT DISTINCT
                e.edge_id, e.u, e.v, e.road_class, e.length_m,
                e.pedestrian_allowed, e.vehicle_allowed,
                e.min_x, e.min_y, e.max_x, e.max_y, e.wkb_2952
            FROM edge_grid g
            JOIN edges e ON e.edge_id = g.edge_id
            WHERE g.cell_x BETWEEN ? AND ?
              AND g.cell_y BETWEEN ? AND ?
              AND e.max_x >= ? AND e.min_x <= ?
              AND e.max_y >= ? AND e.min_y <= ?
            """,
            (cx0, cx1, cy0, cy1, min_x, max_x, min_y, max_y),
        ).fetchall()

        node_ids: set[int] = set()
        edges: list[dict[str, Any]] = []
        for row in edge_rows:
            eid, u, v, rclass, length_m, ped, veh, ex0, ey0, ex1, ey1, wkb_blob = row
            node_ids.add(int(u))
            node_ids.add(int(v))
            edges.append(
                {
                    "edge_id": int(eid),
                    "u": int(u),
                    "v": int(v),
                    "road_class": str(rclass or ""),
                    "length_m": float(length_m),
                    "pedestrian_allowed": bool(ped),
                    "vehicle_allowed": bool(veh),
                    "bounds": (float(ex0), float(ey0), float(ex1), float(ey1)),
                    "geom_2952": shapely_wkb.loads(bytes(wkb_blob)),
                }
            )

        nodes_xy: dict[int, tuple[float, float]] = {}
        node_list = sorted(node_ids)
        for i in range(0, len(node_list), 800):
            chunk = node_list[i : i + 800]
            placeholders = ",".join("?" for _ in chunk)
            for nid, nx_m, ny_m in con.execute(
                f"SELECT node_id, x, y FROM nodes WHERE node_id IN ({placeholders})",
                chunk,
            ):
                nodes_xy[int(nid)] = (float(nx_m), float(ny_m))

        stop_rows = con.execute(
            """
            SELECT DISTINCT ROUND(x, 0), ROUND(y, 0)
            FROM ttc_stops
            WHERE cell_x BETWEEN ? AND ?
              AND cell_y BETWEEN ? AND ?
              AND x BETWEEN ? AND ?
              AND y BETWEEN ? AND ?
            """,
            (cx0, cx1, cy0, cy1, min_x, max_x, min_y, max_y),
        ).fetchall()
        ttc_stops_2952 = [(float(r[0]), float(r[1])) for r in stop_rows]
    finally:
        con.close()

    return {
        "nodes_xy": nodes_xy,
        "edges": edges,
        "ttc_stops_2952": ttc_stops_2952,
    }
