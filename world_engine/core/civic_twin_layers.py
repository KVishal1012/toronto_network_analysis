"""GeoJSON Point Layer Feeds for Toronto 3D Civic Twin & 2D MapLibre Workbench.

Exposes 6 verified official City of Toronto & Ontario Health datasets as lightweight
GeoJSON FeatureCollections with optional bounding-box clipping:
  - rentsafe (RentSafeTO apartment building evaluations, 3,612 buildings)
  - hospitals_er (Toronto Hospitals + latest Ontario Health ER wait times)
  - childcare (Licensed Childcare Centres + CWELCC $10/day status)
  - schools (Toronto Schools — Public, Catholic & Private)
  - libraries (Toronto Public Library Branches)
  - affordable_housing (Affordable Housing Pipeline projects)

Pure psycopg + PostGIS SQL (zero shapely/geopandas/duckdb) for serverless parity.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import math
from typing import Any

from world_engine.core.civic_report_card import _ward_domain_matrix
from world_engine.core.er_wait_times import TORONTO_ED_HOSPITALS, get_er_wait_times_summary
from world_engine.db import get_connection

VALID_TWIN_LAYERS: tuple[str, ...] = (
    "rentsafe",
    "hospitals_er",
    "childcare",
    "schools",
    "libraries",
    "affordable_housing",
)


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    return bool((cur.fetchone() or {}).get("reg"))


def _finite_float(val: Any, ndigits: int = 2) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return round(f, ndigits) if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _bbox_clause(
    bbox: tuple[float, float, float, float] | None,
) -> tuple[str, list[Any]]:
    if not bbox:
        return ("", [])
    west, south, east, north = bbox
    return (
        " AND lon BETWEEN %s AND %s AND lat BETWEEN %s AND %s",
        [float(west), float(east), float(south), float(north)],
    )


def _point_feature(lon: float, lat: float, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": props,
    }


def _empty_fc() -> dict[str, Any]:
    return {"type": "FeatureCollection", "total": 0, "returned": 0, "features": []}


def get_civic_twin_layers(
    layers: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    limit_per_layer: int = 1200,
    *,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return requested Toronto civic datasets as GeoJSON Point FeatureCollections."""
    if layers:
        requested = [k for k in (s.strip().lower() for s in layers) if k in VALID_TWIN_LAYERS]
        # Preserve order and deduplicate
        seen: set[str] = set()
        active_layers = [k for k in requested if not (k in seen or seen.add(k))]
    else:
        active_layers = list(VALID_TWIN_LAYERS)

    limit = max(1, min(int(limit_per_layer), 5000))
    bbox_sql, bbox_params = _bbox_clause(bbox)

    out_layers: dict[str, dict[str, Any]] = {}
    counts: dict[str, int] = {}

    er_by_org: dict[int, dict[str, Any]] = {}
    latest_er_period: str | None = None
    if "hospitals_er" in active_layers:
        try:
            er_data = get_er_wait_times_summary(dsn=dsn)
            er_by_org = {
                int(h["org_id"]): h
                for h in (er_data.get("hospitals_latest") or [])
                if h.get("org_id")
            }
            latest_er_period = er_data.get("latest_period")
        except Exception:  # noqa: BLE001
            er_by_org = {}

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for layer in active_layers:
                if layer == "rentsafe":
                    if not _table_exists(cur, "civic_rentsafe_buildings"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_rentsafe_buildings
                        WHERE jurisdiction_id = 'ca-on-toronto'
                          AND lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT rsn, site_address, current_score, confirmed_units,
                               year_built, evaluation_year, ward_number, lon, lat
                        FROM civic_rentsafe_buildings
                        WHERE jurisdiction_id = 'ca-on-toronto'
                          AND lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY COALESCE(current_score, 999.0) ASC, rsn ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features: list[dict[str, Any]] = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        score = _finite_float(r.get("current_score"), 1)
                        if score is None:
                            tier, color = "unknown", "#94a3b8"
                        elif score < 65.0:
                            tier, color = "low", "#ef4444"
                        elif score < 80.0:
                            tier, color = "mid", "#f59e0b"
                        else:
                            tier, color = "high", "#10b981"
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["rsn"]),
                                    "layer": "rentsafe",
                                    "title": str(r.get("site_address") or "Apartment Building"),
                                    "score": score,
                                    "units": int(r["confirmed_units"]) if r.get("confirmed_units") is not None else None,
                                    "year_built": int(r["year_built"]) if r.get("year_built") is not None else None,
                                    "evaluation_year": int(r["evaluation_year"]) if r.get("evaluation_year") is not None else None,
                                    "ward_number": int(r["ward_number"]) if r.get("ward_number") is not None else None,
                                    "tier": tier,
                                    "color": color,
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

                elif layer == "hospitals_er":
                    if not _table_exists(cur, "civic_health_facilities"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_health_facilities
                        WHERE facility_type = 'hospital'
                          AND lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT facility_id, name, address, hospital_group, ward_number, lon, lat
                        FROM civic_health_facilities
                        WHERE facility_type = 'hospital'
                          AND lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY name ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        hname = str(r.get("name") or "Hospital")
                        hname_low = hname.lower()
                        matched_ed: dict[str, Any] | None = None
                        for oid, meta in TORONTO_ED_HOSPITALS.items():
                            if any(kw in hname_low for kw in meta["keywords"]):
                                matched_ed = er_by_org.get(oid)
                                break
                        is_er = matched_ed is not None
                        pia = _finite_float(matched_ed.get("pia_mean_hrs"), 2) if matched_ed else None
                        admit = _finite_float(matched_ed.get("admit_mean_hrs"), 2) if matched_ed else None
                        if is_er and pia is not None:
                            badge = f"ER {pia:.1f}h"
                            color = "#ef4444" if pia >= 2.5 else ("#f59e0b" if pia >= 1.8 else "#10b981")
                        else:
                            badge = "Hospital"
                            color = "#f43f5e"
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["facility_id"]),
                                    "layer": "hospitals_er",
                                    "title": str(matched_ed.get("org_name") if matched_ed else hname),
                                    "address": r.get("address"),
                                    "is_er": is_er,
                                    "pia_mean_hrs": pia,
                                    "admit_mean_hrs": admit,
                                    "latest_period": latest_er_period if is_er else None,
                                    "badge": badge,
                                    "color": color,
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

                elif layer == "childcare":
                    if not _table_exists(cur, "civic_childcare_centres"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_childcare_centres
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT centre_id, name, address, totspace, cwelcc_flag, auspice, subsidy, lon, lat
                        FROM civic_childcare_centres
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY cwelcc_flag DESC, COALESCE(totspace, 0) DESC, centre_id ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        is_cw = bool(r.get("cwelcc_flag"))
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["centre_id"]),
                                    "layer": "childcare",
                                    "title": str(r.get("name") or "Childcare Centre"),
                                    "address": str(r.get("address") or ""),
                                    "spaces": int(r["totspace"] or 0),
                                    "cwelcc_flag": is_cw,
                                    "auspice": str(r.get("auspice") or ""),
                                    "subsidy": bool(r.get("subsidy")),
                                    "color": "#10b981" if is_cw else "#06b6d4",
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

                elif layer == "schools":
                    if not _table_exists(cur, "civic_schools"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_schools
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT school_id, name, school_type, board, address, lon, lat
                        FROM civic_schools
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY name ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["school_id"]),
                                    "layer": "schools",
                                    "title": str(r.get("name") or "School"),
                                    "school_type": str(r.get("school_type") or ""),
                                    "board": str(r.get("board") or ""),
                                    "address": str(r.get("address") or ""),
                                    "color": "#8b5cf6",
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

                elif layer == "libraries":
                    if not _table_exists(cur, "civic_library_branches"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_library_branches
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT branch_code, branch_name, tier, address, workstations, lon, lat
                        FROM civic_library_branches
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY branch_name ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["branch_code"]),
                                    "layer": "libraries",
                                    "title": str(r.get("branch_name") or "Library Branch"),
                                    "tier": str(r.get("tier") or "Branch"),
                                    "address": str(r.get("address") or ""),
                                    "workstations": int(r["workstations"]) if r.get("workstations") is not None else None,
                                    "color": "#0ea5e9",
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

                elif layer == "affordable_housing":
                    if not _table_exists(cur, "civic_affordable_housing_pipeline"):
                        out_layers[layer] = _empty_fc()
                        counts[layer] = 0
                        continue
                    cur.execute(
                        f"""
                        SELECT COUNT(*)::int AS cnt
                        FROM civic_affordable_housing_pipeline
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        """,
                        bbox_params,
                    )
                    total = int((cur.fetchone() or {}).get("cnt") or 0)
                    cur.execute(
                        f"""
                        SELECT project_id, address, status, affordable_homes, rgi_homes, supportive_homes, lon, lat
                        FROM civic_affordable_housing_pipeline
                        WHERE lon IS NOT NULL AND lat IS NOT NULL{bbox_sql}
                        ORDER BY COALESCE(affordable_homes, 0) DESC, project_id ASC
                        LIMIT %s
                        """,
                        [*bbox_params, limit],
                    )
                    features = []
                    for r in cur.fetchall():
                        lon = _finite_float(r.get("lon"), 6)
                        lat = _finite_float(r.get("lat"), 6)
                        if lon is None or lat is None:
                            continue
                        features.append(
                            _point_feature(
                                lon,
                                lat,
                                {
                                    "id": str(r["project_id"]),
                                    "layer": "affordable_housing",
                                    "title": str(r.get("address") or "Affordable Housing Project"),
                                    "status": str(r.get("status") or ""),
                                    "affordable_homes": int(r["affordable_homes"] or 0),
                                    "rgi_homes": int(r["rgi_homes"] or 0),
                                    "supportive_homes": int(r["supportive_homes"] or 0),
                                    "color": "#ec4899",
                                },
                            )
                        )
                    out_layers[layer] = {
                        "type": "FeatureCollection",
                        "total": total,
                        "returned": len(features),
                        "features": features,
                    }
                    counts[layer] = len(features)

    return {"layers": out_layers, "counts": counts}


WARD_OVERLAY_METRICS: tuple[str, ...] = (
    "crime_total",
    "rentsafe_avg_score",
    "parkland_pct",
    "requests_311",
    "childcare_spaces",
    "collisions",
)


def get_ward_civic_metric_overlay(*, dsn: str | None = None) -> dict[str, Any]:
    """Return all 25 Toronto Wards as simplified GeoJSON Polygons with 6 verified civic metrics."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            matrix_rows = _ward_domain_matrix(cur)
            by_ward = {int(r["ward_number"]): r for r in matrix_rows if r.get("ward_number") is not None}

            cur.execute(
                """
                SELECT ward_number, ward_name,
                       ROUND(area_km2::numeric, 2)::float AS area_km2,
                       ST_X(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS centroid_lon,
                       ST_Y(ST_Transform(ST_PointOnSurface(geom_2952), 4326))::float AS centroid_lat,
                       ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Transform(geom_2952, 4326), 0.0004))::text AS geom_json
                FROM toronto_wards
                ORDER BY ward_number
                """
            )
            geo_rows = cur.fetchall()

    features: list[dict[str, Any]] = []
    metric_vals: dict[str, list[float]] = {m: [] for m in WARD_OVERLAY_METRICS}

    for g in geo_rows:
        wnum = int(g["ward_number"])
        geom_raw = g.get("geom_json")
        if not geom_raw:
            continue
        geom = json.loads(geom_raw)
        m_row = by_ward.get(wnum, {})
        props: dict[str, Any] = {
            "ward_number": wnum,
            "ward_name": str(g.get("ward_name") or f"Ward {wnum}"),
            "area_km2": _finite_float(g.get("area_km2"), 2) or 0.0,
            "centroid_lon": _finite_float(g.get("centroid_lon"), 6) or -79.3832,
            "centroid_lat": _finite_float(g.get("centroid_lat"), 6) or 43.6532,
        }
        for mk in WARD_OVERLAY_METRICS:
            raw_v = m_row.get(mk, 0)
            if mk in ("rentsafe_avg_score", "parkland_pct"):
                f_v = _finite_float(raw_v, 1)
                val: float = f_v if f_v is not None else 0.0
            else:
                val = int(raw_v or 0)
            props[mk] = val
            metric_vals[mk].append(float(val))

        features.append(
            {
                "type": "Feature",
                "geometry": geom,
                "properties": props,
            }
        )

    ranges: dict[str, dict[str, float]] = {}
    for mk, vals in metric_vals.items():
        if vals:
            ranges[mk] = {"min": min(vals), "max": max(vals)}
        else:
            ranges[mk] = {"min": 0.0, "max": 0.0}

    return {
        "type": "FeatureCollection",
        "total": len(features),
        "metrics": list(WARD_OVERLAY_METRICS),
        "ranges": ranges,
        "features": features,
    }
