"""Load Yonge-Eglinton pilot surface datasets into PostGIS (EPSG:2952) with QA report.

Zero silent geometry repairs: invalid or empty geometries are quarantined and
reported in data/world-source/qa-report.json.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import networkx as nx
from pyproj import Transformer
from shapely.geometry import LineString, MultiPolygon, Polygon, box, shape
from shapely.ops import transform

from world_engine.config import (
    DATA_DIR,
    DEFAULT_SNAPSHOT_ID,
    DISPLAY_SRID,
    METRIC_SRID,
    WORLD_SOURCE_DIR,
    YONGE_EGLINTON_PILOT,
)
from world_engine.db import apply_schema, get_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform

# Non-routable Toronto Centreline feature codes/descriptions to exclude from street graph
EXCLUDED_ROAD_SUBSTRINGS = (
    "RIVER",
    "CREEK",
    "HYDRO",
    "RAILWAY",
    "SHORELINE",
    "BOUNDARY",
    "FERRY",
    "MAJOR SHORELINE",
    "GEOPOLITICAL",
    "OTHER",
)

GROUND_DISTURBANCE_KEYWORDS = (
    "NEW BUILDING",
    "DEMOLITION",
    "SHORING",
    "EXCAVAT",
    "FOUNDATION",
    "DRAIN",
    "PLUMBING",
    "UNDERPIN",
    "ADDITION",
    "SITE SERVICING",
)


def normalize_addr_key(street_num: Any, street_name: Any) -> str | None:
    num = re.sub(r"\s+", "", str(street_num or "").strip().upper())
    name = re.sub(r"[^A-Z0-9 ]", "", str(street_name or "").strip().upper())
    name = re.sub(r"\s+", " ", name).strip()
    if not num or not name:
        return None
    # Strip trailing common directional/type abbreviations for deterministic key match
    first_token = name.split(" ")[0]
    return f"{num}|{first_token}"


def parse_date_safe(val: Any) -> date | None:
    if not val:
        return None
    text = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def upsert_dataset(cur: Any, src: dict[str, Any]) -> None:
    cur.execute(
        """
        INSERT INTO datasets (
            dataset_id, provider, title, source_url, license,
            licence_evidence_sha256, content_sha256, source_crs,
            vertical_datum, published_at, retrieved_at, quality_notes
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s::timestamptz, NOW()), %s)
        ON CONFLICT (dataset_id) DO UPDATE SET
            content_sha256 = EXCLUDED.content_sha256,
            licence_evidence_sha256 = EXCLUDED.licence_evidence_sha256,
            retrieved_at = EXCLUDED.retrieved_at,
            quality_notes = EXCLUDED.quality_notes
        """,
        (
            src["dataset_id"],
            src["provider"],
            src["title"],
            src.get("source_url"),
            src["license"],
            src.get("licence_evidence_sha256"),
            src["content_sha256"],
            src.get("source_crs", "EPSG:4326"),
            src.get("vertical_datum"),
            src.get("source_modified_at"),
            src.get("retrieved_at"),
            src.get("quality_notes"),
        ),
    )


def load_pilot_into_postgis(
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Load Yonge-Eglinton pilot datasets into PostGIS and generate QA report."""
    acq_path = WORLD_SOURCE_DIR / "acquisition.json"
    if not acq_path.exists():
        raise FileNotFoundError(f"Run world_engine.ingest.acquire first; missing {acq_path}")
    acq = json.loads(acq_path.read_text(encoding="utf-8"))
    sources = acq["sources"]

    apply_schema(dsn)

    study_box_4326 = box(
        YONGE_EGLINTON_PILOT.west,
        YONGE_EGLINTON_PILOT.south,
        YONGE_EGLINTON_PILOT.east,
        YONGE_EGLINTON_PILOT.north,
    )
    study_box_2952 = transform(TO_METRIC, study_box_4326)

    qa: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": snapshot_id,
        "study_area": {
            "id": YONGE_EGLINTON_PILOT.study_area_id,
            "name": YONGE_EGLINTON_PILOT.name,
            "bbox_4326": [
                YONGE_EGLINTON_PILOT.west,
                YONGE_EGLINTON_PILOT.south,
                YONGE_EGLINTON_PILOT.east,
                YONGE_EGLINTON_PILOT.north,
            ],
            "area_km2_2952": round(study_box_2952.area / 1_000_000.0, 4),
            "metric_srid": METRIC_SRID,
        },
        "datasets": {},
    }

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # Register datasets
            for src in sources.values():
                upsert_dataset(cur, src)

            # Upsert snapshot and clear prior snapshot-scoped rows for clean idempotency
            cur.execute(
                """
                INSERT INTO snapshots (snapshot_id, label, effective_date, study_area_name, study_bounds_2952, notes)
                VALUES (%s, %s, %s, %s, ST_GeomFromText(%s, 2952), %s)
                ON CONFLICT (snapshot_id) DO UPDATE SET
                    effective_date = EXCLUDED.effective_date,
                    study_bounds_2952 = EXCLUDED.study_bounds_2952,
                    notes = EXCLUDED.notes
                """,
                (
                    snapshot_id,
                    "Yonge-Eglinton 2026 Pilot Baseline",
                    date.today(),
                    YONGE_EGLINTON_PILOT.name,
                    study_box_2952.wkt,
                    "Deterministic EPSG:2952 metric baseline from OGL-Toronto sources.",
                ),
            )

            # Clear prior rows for this snapshot (cascade cleans dependent child rows)
            for tbl in (
                "scenario_results",
                "scenario_changes",
                "scenarios",
                "integrity_anomalies",
                "pipeline_components",
                "pipeline_segments",
                "network_edges",
                "network_nodes",
                "building_permits",
                "buildings_3d",
                "features",
            ):
                if tbl in ("scenario_results", "scenario_changes"):
                    cur.execute(
                        f"DELETE FROM {tbl} WHERE scenario_id IN (SELECT scenario_id FROM scenarios WHERE baseline_snapshot_id = %s)",
                        (snapshot_id,),
                    )
                elif tbl == "scenarios":
                    cur.execute("DELETE FROM scenarios WHERE baseline_snapshot_id = %s", (snapshot_id,))
                else:
                    cur.execute(f"DELETE FROM {tbl} WHERE snapshot_id = %s", (snapshot_id,))

            # 1. Load 3D Buildings from verified local buildings.duckdb
            b_src = sources["buildings_3d_2025"]
            b_in = b_accepted = b_rejected_geom = b_missing_height = b_four_plus = 0
            with duckdb.connect(b_src["local_path"], read_only=True) as dcon:
                rows = dcon.execute(
                    """
                    SELECT id, height_m, height_source, building_source, geometry_json
                    FROM buildings
                    WHERE east >= ? AND west <= ? AND north >= ? AND south <= ?
                    ORDER BY id
                    """,
                    [
                        YONGE_EGLINTON_PILOT.west,
                        YONGE_EGLINTON_PILOT.east,
                        YONGE_EGLINTON_PILOT.south,
                        YONGE_EGLINTON_PILOT.north,
                    ],
                ).fetchall()

            for bid, height_m, height_source, building_source, geom_json in rows:
                b_in += 1
                geom_4326 = shape(json.loads(geom_json))
                if geom_4326.is_empty or not geom_4326.is_valid:
                    b_rejected_geom += 1
                    continue
                if not geom_4326.intersects(study_box_4326):
                    continue
                geom_2952 = transform(TO_METRIC, geom_4326)
                if geom_2952.is_empty or not geom_2952.is_valid:
                    b_rejected_geom += 1
                    continue
                if isinstance(geom_2952, Polygon):
                    mp = MultiPolygon([geom_2952])
                elif isinstance(geom_2952, MultiPolygon):
                    mp = geom_2952
                else:
                    b_rejected_geom += 1
                    continue

                valid_h = float(height_m) if height_m is not None and float(height_m) > 0 else None
                if valid_h is None:
                    b_missing_height += 1
                    h_conf = "missing"
                else:
                    h_conf = "measured_massing"
                    if valid_h >= 12.0:
                        b_four_plus += 1

                feat_id = f"bldg:{bid}"
                cur.execute(
                    """
                    INSERT INTO features (feature_id, snapshot_id, dataset_id, source_feature_id, feature_type, name, attributes, geom_2952)
                    VALUES (%s, %s, %s, %s, 'building', NULL, %s::jsonb, ST_GeomFromText(%s, 2952))
                    """,
                    (
                        feat_id,
                        snapshot_id,
                        b_src["dataset_id"],
                        str(bid),
                        json.dumps({"height_source": height_source, "building_source": building_source}),
                        mp.wkt,
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO buildings_3d (
                        feature_id, snapshot_id, footprint_2952, max_height_m,
                        height_source, building_source, height_confidence
                    )
                    VALUES (%s, %s, ST_GeomFromText(%s, 2952), %s, %s, %s, %s)
                    """,
                    (feat_id, snapshot_id, mp.wkt, valid_h, height_source, building_source, h_conf),
                )
                b_accepted += 1

            qa["datasets"]["buildings_3d"] = {
                "dataset_id": b_src["dataset_id"],
                "candidates_in_bbox": b_in,
                "accepted": b_accepted,
                "rejected_invalid_geometry": b_rejected_geom,
                "missing_height_count": b_missing_height,
                "estimated_four_plus_storeys_count": b_four_plus,
                "height_proxy_disclosure": ">= 12.0m AVG_HEIGHT geometric proxy; not verified floor counts.",
            }
            logging.info("Loaded %d 3D buildings (%d >= 12m, %d rejected)", b_accepted, b_four_plus, b_rejected_geom)

            # 2. Load Neighbourhoods intersecting study bounds
            n_src = sources["neighbourhoods"]
            n_data = json.loads(Path(n_src["local_path"]).read_text(encoding="utf-8"))
            n_accepted = n_rejected = 0
            for feat in n_data.get("features", []):
                g4326 = shape(feat["geometry"])
                if g4326.is_empty or not g4326.is_valid:
                    n_rejected += 1
                    continue
                if not g4326.intersects(study_box_4326):
                    continue
                g2952 = transform(TO_METRIC, g4326)
                if g2952.is_empty or not g2952.is_valid:
                    n_rejected += 1
                    continue
                props = feat.get("properties", {})
                area_id = str(props.get("AREA_SHORT_CODE") or props.get("AREA_ID") or props.get("_id"))
                area_name = props.get("AREA_NAME") or area_id
                cur.execute(
                    """
                    INSERT INTO features (feature_id, snapshot_id, dataset_id, source_feature_id, feature_type, name, attributes, geom_2952)
                    VALUES (%s, %s, %s, %s, 'neighbourhood', %s, %s::jsonb, ST_GeomFromText(%s, 2952))
                    ON CONFLICT (feature_id, snapshot_id) DO NOTHING
                    """,
                    (
                        f"nbhd:{area_id}",
                        snapshot_id,
                        n_src["dataset_id"],
                        area_id,
                        area_name,
                        json.dumps({"area_desc": props.get("AREA_DESC"), "classification": props.get("CLASSIFICATION")}),
                        g2952.wkt,
                    ),
                )
                n_accepted += 1
            qa["datasets"]["neighbourhoods"] = {
                "dataset_id": n_src["dataset_id"],
                "accepted": n_accepted,
                "rejected_invalid_geometry": n_rejected,
            }

            # 3. Load Routable Road Network from Toronto Centreline v2
            r_src = sources["streets"]
            r_data = json.loads(Path(r_src["local_path"]).read_text(encoding="utf-8"))
            r_in = r_accepted = r_excluded_class = r_rejected_geom = 0
            node_key_to_id: dict[str, int] = {}
            G = nx.Graph()

            def get_or_insert_node(x: float, y: float) -> int:
                key = f"{round(x, 1):.1f},{round(y, 1):.1f}"
                if key in node_key_to_id:
                    return node_key_to_id[key]
                cur.execute(
                    """
                    INSERT INTO network_nodes (snapshot_id, node_key, geom_2952)
                    VALUES (%s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 2952))
                    ON CONFLICT (snapshot_id, node_key) DO UPDATE SET node_key = EXCLUDED.node_key
                    RETURNING node_id
                    """,
                    (snapshot_id, key, x, y),
                )
                nid = int(cur.fetchone()["node_id"])
                node_key_to_id[key] = nid
                return nid

            for feat in r_data.get("features", []):
                geom_raw = feat.get("geometry")
                if not geom_raw:
                    continue
                g4326 = shape(geom_raw)
                if not g4326.intersects(study_box_4326):
                    continue
                r_in += 1
                if g4326.is_empty or not g4326.is_valid:
                    r_rejected_geom += 1
                    continue
                props = feat.get("properties", {})
                fdesc = str(props.get("FEATURE_CODE_DESC") or props.get("FCODE_DESC") or "").upper()
                if any(sub in fdesc for sub in EXCLUDED_ROAD_SUBSTRINGS):
                    r_excluded_class += 1
                    continue

                g2952 = transform(TO_METRIC, g4326)
                lines = list(g2952.geoms) if g2952.geom_type == "MultiLineString" else [g2952]
                cl_id = str(props.get("CENTRELINE_ID") or props.get("GEO_ID") or props.get("_id") or r_in)
                street_name = props.get("LINEAR_NAME_FULL") or props.get("LF_NAME") or "Unnamed"
                veh_allowed = "WALKWAY" not in fdesc and "TRAIL" not in fdesc

                for line in lines:
                    if not isinstance(line, LineString) or line.length < 0.5 or not line.is_valid:
                        r_rejected_geom += 1
                        continue
                    coords = list(line.coords)
                    u = get_or_insert_node(coords[0][0], coords[0][1])
                    v = get_or_insert_node(coords[-1][0], coords[-1][1])
                    if u == v:
                        continue
                    length_m = float(line.length)
                    cur.execute(
                        """
                        INSERT INTO network_edges (
                            snapshot_id, dataset_id, source_centreline_id, street_name,
                            road_class, source_node, target_node, length_m,
                            pedestrian_allowed, vehicle_allowed, cost_m, reverse_cost_m, geom_2952
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s, %s, %s, ST_GeomFromText(%s, 2952))
                        """,
                        (
                            snapshot_id,
                            r_src["dataset_id"],
                            cl_id,
                            street_name,
                            fdesc or "ROAD",
                            u,
                            v,
                            length_m,
                            veh_allowed,
                            length_m,
                            length_m,
                            line.wkt,
                        ),
                    )
                    G.add_edge(u, v, length_m=length_m)
                    r_accepted += 1

            comps = sorted([len(c) for c in nx.connected_components(G)], reverse=True) if G.number_of_nodes() else []
            dangling = sum(1 for _, deg in G.degree() if deg == 1)
            qa["datasets"]["road_network"] = {
                "dataset_id": r_src["dataset_id"],
                "candidates_in_bbox": r_in,
                "accepted_edges": r_accepted,
                "nodes": G.number_of_nodes(),
                "excluded_non_routable_class": r_excluded_class,
                "rejected_invalid_geometry": r_rejected_geom,
                "connected_components": len(comps),
                "largest_component_nodes": comps[0] if comps else 0,
                "largest_component_share": round(comps[0] / G.number_of_nodes(), 4) if comps else 0.0,
                "dangling_degree_1_nodes": dangling,
                "total_length_km": round(sum(d["length_m"] for _, _, d in G.edges(data=True)) / 1000.0, 3),
            }
            logging.info(
                "Loaded %d road edges, %d nodes (%d components, %.1f%% main component)",
                r_accepted,
                G.number_of_nodes(),
                len(comps),
                (qa["datasets"]["road_network"]["largest_component_share"] * 100),
            )

            # 4. Load Active Building Permits (joined via verified Address Points inside pilot bbox when tabular)
            if "active_permits" in sources:
                p_src = sources["active_permits"]
                p_path = Path(p_src["local_path"])
                p_in = p_matched = p_unmatched_outside = p_ground_disturb = 0

                # Build address lookup inside pilot bounding box from verified One Address Repository
                addr_by_geo_id: dict[str, tuple[float, float, str]] = {}
                addr_by_key: dict[str, tuple[float, float, str]] = {}
                if "addresses" in sources:
                    addr_data = json.loads(Path(sources["addresses"]["local_path"]).read_text(encoding="utf-8"))
                    for af in addr_data.get("features", []):
                        ag = af.get("geometry")
                        if not ag:
                            continue
                        coords = ag.get("coordinates")
                        if not coords:
                            continue
                        # Address points can be Point or MultiPoint
                        if ag.get("type") == "MultiPoint":
                            lon, lat = coords[0][0], coords[0][1]
                        else:
                            lon, lat = coords[0], coords[1]
                        if not (
                            YONGE_EGLINTON_PILOT.west <= lon <= YONGE_EGLINTON_PILOT.east
                            and YONGE_EGLINTON_PILOT.south <= lat <= YONGE_EGLINTON_PILOT.north
                        ):
                            continue
                        ap = af.get("properties", {})
                        x, y = TO_METRIC(lon, lat)
                        full_addr = str(ap.get("ADDRESS_FULL") or f"{ap.get('ADDRESS_NUMBER', '')} {ap.get('LINEAR_NAME_FULL', '')}").strip()
                        gid = ap.get("ADDRESS_POINT_ID") or ap.get("GEO_ID")
                        if gid is not None:
                            addr_by_geo_id[str(gid)] = (x, y, full_addr)
                        akey = normalize_addr_key(ap.get("ADDRESS_NUMBER"), ap.get("LINEAR_NAME_FULL"))
                        if akey and akey not in addr_by_key:
                            addr_by_key[akey] = (x, y, full_addr)

                records: list[dict[str, Any]] = []
                if p_src.get("storage_kind") == "geojson":
                    pdata = json.loads(p_path.read_text(encoding="utf-8"))
                    for f in pdata.get("features", []):
                        rec = dict(f.get("properties", {}))
                        rec["_geom"] = f.get("geometry")
                        records.append(rec)
                elif p_src.get("storage_kind") == "json":
                    raw = json.loads(p_path.read_text(encoding="utf-8"))
                    records = raw if isinstance(raw, list) else raw.get("records", [])
                else:
                    with p_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                        records = list(csv.DictReader(fh))

                seen_permit_ids: set[str] = set()
                for idx, rec in enumerate(records):
                    p_in += 1
                    pt_2952: tuple[float, float] | None = None
                    resolved_addr = None

                    if rec.get("_geom"):
                        g4326 = shape(rec["_geom"])
                        if g4326.is_valid and not g4326.is_empty and g4326.intersects(study_box_4326):
                            g2952 = transform(TO_METRIC, g4326)
                            pt_2952 = (g2952.centroid.x, g2952.centroid.y)
                    else:
                        gid = str(rec.get("GEO_ID") or "").strip()
                        if gid and gid in addr_by_geo_id:
                            x, y, resolved_addr = addr_by_geo_id[gid]
                            pt_2952 = (x, y)
                        else:
                            akey = normalize_addr_key(rec.get("STREET_NUM"), rec.get("STREET_NAME"))
                            if akey and akey in addr_by_key:
                                x, y, resolved_addr = addr_by_key[akey]
                                pt_2952 = (x, y)

                    if pt_2952 is None:
                        p_unmatched_outside += 1
                        continue

                    permit_num = str(rec.get("PERMIT_NUM") or f"ROW-{idx}").strip()
                    rev = str(rec.get("REVISION_NUM") or "0").strip()
                    pid = f"{permit_num}-{rev}-{idx}"
                    if pid in seen_permit_ids:
                        continue
                    seen_permit_ids.add(pid)

                    ptype = str(rec.get("PERMIT_TYPE") or "Unknown").strip()
                    wtype = str(rec.get("WORK") or rec.get("STRUCTURE_TYPE") or "").strip()
                    status = str(rec.get("STATUS") or "Active").strip()
                    issued = parse_date_safe(rec.get("ISSUED_DATE") or rec.get("APPLICATION_DATE"))
                    addr_text = resolved_addr or f"{rec.get('STREET_NUM', '')} {rec.get('STREET_NAME', '')} {rec.get('STREET_TYPE', '')}".strip()

                    cost_raw = str(rec.get("EST_CONST_COST") or "").replace("$", "").replace(",", "").strip()
                    try:
                        est_cost = float(cost_raw) if cost_raw else None
                    except ValueError:
                        est_cost = None

                    combined = f"{ptype} {wtype}".upper()
                    gd_flag = any(k in combined for k in GROUND_DISTURBANCE_KEYWORDS)
                    if gd_flag:
                        p_ground_disturb += 1

                    cur.execute(
                        """
                        INSERT INTO building_permits (
                            permit_id, snapshot_id, dataset_id, permit_num, permit_type,
                            work_type, status, issued_date, address, est_const_cost,
                            ground_disturbance_flag, geom_2952
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 2952))
                        ON CONFLICT (permit_id) DO NOTHING
                        """,
                        (
                            pid,
                            snapshot_id,
                            p_src["dataset_id"],
                            permit_num,
                            ptype,
                            wtype,
                            status,
                            issued,
                            addr_text,
                            est_cost,
                            gd_flag,
                            pt_2952[0],
                            pt_2952[1],
                        ),
                    )
                    p_matched += 1

                qa["datasets"]["building_permits"] = {
                    "dataset_id": p_src["dataset_id"],
                    "citywide_rows_scanned": p_in,
                    "matched_in_pilot_area": p_matched,
                    "outside_or_unmatched": p_unmatched_outside,
                    "ground_disturbance_proxy_count": p_ground_disturb,
                    "address_join_method": "Exact GEO_ID or normalized STREET_NUM + STREET_NAME against One Address Repository inside pilot bounds.",
                }
                logging.info("Loaded %d active permits in pilot (%d ground-disturbance proxy)", p_matched, p_ground_disturb)

            # 5. Load Waterbodies (if acquired as GeoJSON)
            if "waterbodies" in sources and sources["waterbodies"].get("storage_kind") == "geojson":
                w_src = sources["waterbodies"]
                w_data = json.loads(Path(w_src["local_path"]).read_text(encoding="utf-8"))
                w_accepted = w_rejected = 0
                for idx, feat in enumerate(w_data.get("features", [])):
                    graw = feat.get("geometry")
                    if not graw:
                        continue
                    g4326 = shape(graw)
                    if g4326.is_empty or not g4326.is_valid:
                        w_rejected += 1
                        continue
                    if not g4326.intersects(study_box_4326):
                        continue
                    g2952 = transform(TO_METRIC, g4326)
                    props = feat.get("properties", {})
                    wid = str(props.get("_id") or props.get("OBJECTID") or idx)
                    wname = props.get("NAME") or props.get("FEATURE_NAME") or f"Waterbody {wid}"
                    cur.execute(
                        """
                        INSERT INTO features (feature_id, snapshot_id, dataset_id, source_feature_id, feature_type, name, attributes, geom_2952)
                        VALUES (%s, %s, %s, %s, 'waterbody', %s, %s::jsonb, ST_GeomFromText(%s, 2952))
                        ON CONFLICT (feature_id, snapshot_id) DO NOTHING
                        """,
                        (
                            f"water:{wid}",
                            snapshot_id,
                            w_src["dataset_id"],
                            wid,
                            wname,
                            json.dumps({k: v for k, v in props.items() if isinstance(v, (str, int, float, bool))}),
                            g2952.wkt,
                        ),
                    )
                    w_accepted += 1
                qa["datasets"]["waterbodies"] = {
                    "dataset_id": w_src["dataset_id"],
                    "accepted": w_accepted,
                    "rejected_invalid_geometry": w_rejected,
                }

        conn.commit()

    qa_path = WORLD_SOURCE_DIR / "qa-report.json"
    qa_path.write_text(json.dumps(qa, indent=2), encoding="utf-8")
    logging.info("Wrote Phase 0 QA report to %s", qa_path)
    return qa


if __name__ == "__main__":
    load_pilot_into_postgis()
