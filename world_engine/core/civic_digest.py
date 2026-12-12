"""Weekly / Rolling Civic Change Digest Service (Citywide & Per-Project).

Surfaces the newest planning filings, high-value building permits, and
high-impact road restrictions relative to the latest recorded dates in PostGIS.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from pyproj import Transformer

from world_engine.config import DISPLAY_SRID, METRIC_SRID
from world_engine.core.civic_workbench import query_citywide_road_restrictions
from world_engine.core.project_watchlist import get_civic_project
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform


def get_civic_change_digest(
    *,
    days: int = 30,
    ward: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return newest planning applications, building permits, and high-impact road closures."""
    safe_days = max(1, min(365, int(days)))
    ward_clean = ward.strip() if ward and ward.strip() else None

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT MAX(date_submitted) AS max_app_date FROM planning_applications")
            max_app_date = cur.fetchone()["max_app_date"]
            cur.execute("SELECT MAX(issued_date) AS max_perm_date FROM citywide_building_permits")
            max_perm_date = cur.fetchone()["max_perm_date"]

            apps_rows: list[dict[str, Any]] = []
            apps_count = 0
            apps_since = None
            if max_app_date:
                apps_since = max_app_date - timedelta(days=safe_days)
                clauses = ["date_submitted >= %s"]
                params: list[Any] = [apps_since]
                if ward_clean:
                    clauses.append("ward_name = %s")
                    params.append(ward_clean)
                where_apps = " AND ".join(clauses)
                cur.execute(f"SELECT COUNT(*)::int AS cnt FROM planning_applications WHERE {where_apps}", params)
                apps_count = int(cur.fetchone()["cnt"])
                cur.execute(
                    f"""
                    SELECT application_id, application_num, application_type, status, address,
                           ward_name, date_submitted, description, lon::float, lat::float
                    FROM planning_applications
                    WHERE {where_apps}
                    ORDER BY date_submitted DESC NULLS LAST, application_num DESC
                    LIMIT 8
                    """,
                    params,
                )
                apps_rows = [
                    {
                        "application_id": str(r["application_id"]),
                        "application_num": str(r["application_num"]),
                        "application_type": r["application_type"],
                        "status": r["status"],
                        "address": r["address"],
                        "ward_name": r["ward_name"],
                        "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
                        "description": r["description"],
                        "lon": round(float(r["lon"]), 6),
                        "lat": round(float(r["lat"]), 6),
                    }
                    for r in cur.fetchall()
                ]

            perm_rows: list[dict[str, Any]] = []
            permits_count = 0
            permits_est_cost_m = 0.0
            permits_units = 0
            perm_since = None
            if max_perm_date:
                perm_since = max_perm_date - timedelta(days=safe_days)
                cur.execute(
                    """
                    SELECT COUNT(*)::int AS cnt,
                           ROUND((COALESCE(SUM(est_const_cost), 0) / 1000000.0)::numeric, 1)::float AS cost_m,
                           COALESCE(SUM(dwelling_units_created), 0)::int AS units_sum
                    FROM citywide_building_permits
                    WHERE issued_date >= %s
                    """,
                    (perm_since,),
                )
                pagg = cur.fetchone()
                permits_count = int(pagg["cnt"])
                permits_est_cost_m = float(pagg["cost_m"] or 0.0)
                permits_units = int(pagg["units_sum"] or 0)

                cur.execute(
                    """
                    SELECT permit_id, permit_num, permit_type, status, issued_date,
                           address, est_const_cost, dwelling_units_created,
                           ground_disturbance_flag, lon::float, lat::float
                    FROM citywide_building_permits
                    WHERE issued_date >= %s
                    ORDER BY COALESCE(est_const_cost, 0) DESC, issued_date DESC NULLS LAST
                    LIMIT 8
                    """,
                    (perm_since,),
                )
                perm_rows = [
                    {
                        "permit_id": str(r["permit_id"]),
                        "permit_num": str(r["permit_num"]),
                        "permit_type": str(r["permit_type"]),
                        "status": str(r["status"]),
                        "issued_date": r["issued_date"].isoformat() if r["issued_date"] else None,
                        "address": r["address"],
                        "est_const_cost": float(r["est_const_cost"]) if r["est_const_cost"] is not None else None,
                        "dwelling_units_created": int(r["dwelling_units_created"] or 0),
                        "ground_disturbance_flag": bool(r["ground_disturbance_flag"]),
                        "lon": round(float(r["lon"]), 6),
                        "lat": round(float(r["lat"]), 6),
                    }
                    for r in cur.fetchall()
                ]

            cur.execute(
                """
                SELECT run_id, finished_at::text AS finished_at, mode, datasets_updated
                FROM open_data_sync_runs
                ORDER BY started_at DESC
                LIMIT 1
                """
            )
            sync_row = cur.fetchone()

    roads = query_citywide_road_restrictions(impact="High", limit=6)
    return {
        "days": safe_days,
        "ward": ward_clean,
        "apps_window": {
            "from": apps_since.isoformat() if apps_since else None,
            "to": max_app_date.isoformat() if max_app_date else None,
        },
        "permits_window": {
            "from": perm_since.isoformat() if perm_since else None,
            "to": max_perm_date.isoformat() if max_perm_date else None,
        },
        "apps_count": apps_count,
        "top_applications": apps_rows,
        "permits_count": permits_count,
        "permits_est_cost_m": permits_est_cost_m,
        "permits_units_created": permits_units,
        "top_permits": perm_rows,
        "high_impact_roads_count": roads["total_matching"],
        "top_high_impact_roads": roads["rows"][:6],
        "last_sync_run": dict(sync_row) if sync_row else None,
    }


def get_project_change_digest(
    project_id: str,
    *,
    days: int = 90,
    dsn: str | None = None,
    current_user_email: str | None = None,
    current_org_id: str | None = None,
) -> dict[str, Any]:
    """Return newest planning filings & active building permits near any pinned project item."""
    project = get_civic_project(
        project_id,
        dsn=dsn,
        current_user_email=current_user_email,
        current_org_id=current_org_id,
    )
    items = project.get("items") or []

    if not items:
        return {
            "project_id": project_id,
            "project_name": project["name"],
            "days": days,
            "apps_count": 0,
            "permits_count": 0,
            "nearby_recent_applications": [],
            "nearby_recent_permits": [],
        }

    seen_apps: dict[str, dict[str, Any]] = {}
    seen_permits: dict[str, dict[str, Any]] = {}

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for item in items[:20]:
                x_m, y_m = TO_METRIC(float(item["lon"]), float(item["lat"]))
                cur.execute(
                    """
                    SELECT application_id, application_num, application_type, status,
                           address, ward_name, date_submitted, lon::float, lat::float,
                           ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                    FROM planning_applications
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 350.0)
                    ORDER BY date_submitted DESC NULLS LAST, distance_m ASC
                    LIMIT 6
                    """,
                    (x_m, y_m, x_m, y_m),
                )
                for r in cur.fetchall():
                    anum = str(r["application_num"])
                    if anum not in seen_apps:
                        seen_apps[anum] = {
                            "application_num": anum,
                            "application_type": r["application_type"],
                            "status": r["status"],
                            "address": r["address"],
                            "date_submitted": r["date_submitted"].isoformat() if r["date_submitted"] else None,
                            "distance_m": float(r["distance_m"]),
                            "near_item": item["label"],
                            "lon": round(float(r["lon"]), 6),
                            "lat": round(float(r["lat"]), 6),
                        }

                cur.execute(
                    """
                    SELECT permit_num, permit_type, status, issued_date, address,
                           est_const_cost, dwelling_units_created, lon::float, lat::float,
                           ROUND(ST_Distance(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952))::numeric, 0)::float AS distance_m
                    FROM citywide_building_permits
                    WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 150.0)
                    ORDER BY issued_date DESC NULLS LAST, COALESCE(est_const_cost, 0) DESC
                    LIMIT 6
                    """,
                    (x_m, y_m, x_m, y_m),
                )
                for r in cur.fetchall():
                    pnum = str(r["permit_num"])
                    if pnum not in seen_permits:
                        seen_permits[pnum] = {
                            "permit_num": pnum,
                            "permit_type": str(r["permit_type"]),
                            "status": str(r["status"]),
                            "issued_date": r["issued_date"].isoformat() if r["issued_date"] else None,
                            "address": r["address"],
                            "est_const_cost": float(r["est_const_cost"]) if r["est_const_cost"] is not None else None,
                            "dwelling_units_created": int(r["dwelling_units_created"] or 0),
                            "distance_m": float(r["distance_m"]),
                            "near_item": item["label"],
                            "lon": round(float(r["lon"]), 6),
                            "lat": round(float(r["lat"]), 6),
                        }

    apps_sorted = sorted(
        seen_apps.values(),
        key=lambda x: (x["date_submitted"] or "", -x["distance_m"]),
        reverse=True,
    )[:12]
    permits_sorted = sorted(
        seen_permits.values(),
        key=lambda x: (x["issued_date"] or "", x["est_const_cost"] or 0.0),
        reverse=True,
    )[:12]

    return {
        "project_id": project_id,
        "project_name": project["name"],
        "days": days,
        "apps_count": len(apps_sorted),
        "permits_count": len(permits_sorted),
        "nearby_recent_applications": apps_sorted,
        "nearby_recent_permits": permits_sorted,
    }
