"""Automated Citywide Data Health, Geometry Validity & Site Benchmark Audit.

Verifies that all Toronto Open Data tables, cadastral property parcels,
9 planning overlay layers, CoA decisions, SHA-256 dataset receipts, and
5 benchmark site dossiers across Toronto pass integrity checks.

Usage:
    .venv-world/bin/python -m world_engine.ingest.audit_data_health

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
from typing import Any

from world_engine.core.civic_workbench import get_citywide_site_dossier
from world_engine.db import get_connection

REQUIRED_TABLES = (
    "address_points",
    "planning_applications",
    "citywide_building_permits",
    "zoning_areas",
    "zoning_height_overlays",
    "toronto_neighbourhoods",
    "energy_facilities",
    "traffic_cameras",
    "property_parcels",
    "planning_overlays",
    "coa_decisions",
    "gta_municipalities",
    "gta_planning_applications",
    "toronto_wards",
    "civic_ksi_collisions",
    "civic_ase_cameras",
    "civic_ttc_delays",
    "civic_waste_assets",
    "civic_waste_schedule_summary",
    "civic_311_monthly_summary",
    "civic_watermain_breaks",
    "civic_bridges",
    "civic_capital_budget",
    "civic_health_facilities",
    "civic_ems_performance",
    "civic_green_spaces",
    "civic_park_facilities",
    "civic_street_trees_ward_summary",
    "civic_er_wait_times",
    "civic_cycling_network",
    "civic_traffic_volumes",
    "civic_ttc_ridership",
    "civic_park_waste_assets",
)

GEOMETRY_TABLES = (
    "property_parcels",
    "planning_overlays",
    "zoning_areas",
    "toronto_neighbourhoods",
    "gta_municipalities",
    "toronto_wards",
    "civic_green_spaces",
)

REQUIRED_OVERLAY_TYPES = (
    "heritage",
    "mtsa",
    "secondary_plan",
    "sasp",
    "ravine",
    "hcd",
    "esa",
    "lot_coverage",
    "policy_area",
)

TORONTO_BENCHMARKS = (
    {"label": "Yonge & Eglinton", "lon": -79.3984, "lat": 43.7068, "require_569_zone": True},
    {"label": "King & Bay", "lon": -79.3812, "lat": 43.6487, "require_569_zone": True},
    {"label": "North York Centre", "lon": -79.4136, "lat": 43.7675, "require_569_zone": False},
    {"label": "Scarborough Civic Centre", "lon": -79.2578, "lat": 43.7731, "require_569_zone": False},
    {"label": "Etobicoke Civic Centre", "lon": -79.5559, "lat": 43.6435, "require_569_zone": True},
)


def run_data_health_audit(dsn: str | None = None) -> dict[str, Any]:
    """Run completeness, EPSG:2952 geometry validity, receipt, and landmark dossier checks."""
    checks: list[dict[str, Any]] = []
    table_counts: dict[str, int] = {}
    overlay_counts: dict[str, int] = {}
    invalid_geometries: dict[str, int] = {}
    benchmarks: list[dict[str, Any]] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for tbl in REQUIRED_TABLES:
                cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{tbl}",))
                exists = bool((cur.fetchone() or {}).get("reg"))
                if not exists:
                    table_counts[tbl] = 0
                    checks.append({"name": f"table:{tbl}", "ok": False, "detail": "missing table"})
                else:
                    cur.execute(f"SELECT COUNT(*)::int AS cnt FROM {tbl}")
                    cnt = int(cur.fetchone()["cnt"])
                    table_counts[tbl] = cnt
                    checks.append({"name": f"table:{tbl}", "ok": cnt > 0, "detail": f"{cnt:,} rows"})

            for tbl in GEOMETRY_TABLES:
                if table_counts.get(tbl, 0) == 0:
                    invalid_geometries[tbl] = 0
                    continue
                cur.execute(f"SELECT COUNT(*)::int AS bad FROM {tbl} WHERE NOT ST_IsValid(geom_2952)")
                bad = int(cur.fetchone()["bad"])
                invalid_geometries[tbl] = bad
                checks.append({"name": f"valid_geom:{tbl}", "ok": bad == 0, "detail": f"{bad} invalid polygons"})

            if table_counts.get("planning_overlays", 0) > 0:
                cur.execute("SELECT overlay_type, COUNT(*)::int AS cnt FROM planning_overlays GROUP BY 1")
                for row in cur.fetchall():
                    overlay_counts[str(row["overlay_type"])] = int(row["cnt"])
            for otype in REQUIRED_OVERLAY_TYPES:
                ocnt = overlay_counts.get(otype, 0)
                checks.append({"name": f"overlay:{otype}", "ok": ocnt > 0, "detail": f"{ocnt:,} rows"})

            cur.execute(
                """
                SELECT COUNT(*)::int AS total_ds,
                       COUNT(*) FILTER (WHERE content_sha256 IS NULL OR content_sha256 = '')::int AS missing_sha
                FROM datasets
                """
            )
            ds_row = cur.fetchone() or {"total_ds": 0, "missing_sha": 0}
            checks.append(
                {
                    "name": "dataset_sha256_receipts",
                    "ok": int(ds_row["total_ds"]) > 0 and int(ds_row["missing_sha"]) == 0,
                    "detail": f"{ds_row['total_ds']} datasets ({ds_row['missing_sha']} missing SHA-256)",
                }
            )

    for site in TORONTO_BENCHMARKS:
        dossier = get_citywide_site_dossier(lon=site["lon"], lat=site["lat"], dsn=dsn)
        z_zone = (dossier.get("zoning") or {}).get("zn_zone")
        nbhd = dossier.get("neighbourhood_name")
        lidar_m = (dossier.get("lidar_elevation") or {}).get("elevation_cgvd2013_m")
        parcel = dossier.get("parcel")
        coa_stats = dossier.get("coa_precedent_stats")
        has_zone_or_legacy = bool(z_zone) if site.get("require_569_zone") else True
        ok = bool(has_zone_or_legacy and nbhd and lidar_m is not None and parcel is not None and coa_stats is not None)
        benchmarks.append(
            {
                "label": site["label"],
                "lon": site["lon"],
                "lat": site["lat"],
                "ok": ok,
                "zoning": z_zone,
                "neighbourhood": nbhd,
                "lidar_cgvd2013_m": lidar_m,
                "parcel_area_m2": parcel["lot_area_m2"] if parcel else None,
                "coa_total_500m": coa_stats["total_500m"] if coa_stats else 0,
            }
        )
        checks.append(
            {
                "name": f"benchmark:{site['label']}",
                "ok": ok,
                "detail": f"zoning={z_zone}, nbhd={nbhd}, lidar={lidar_m}, coa_500m={coa_stats['total_500m'] if coa_stats else 0}",
            }
        )

    all_ok = all(c["ok"] for c in checks)
    return {
        "status": "ok" if all_ok else "degraded",
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_total": len(checks),
        "table_counts": table_counts,
        "overlay_counts": overlay_counts,
        "invalid_geometries": invalid_geometries,
        "benchmarks": benchmarks,
        "checks": checks,
    }


def main() -> int:
    report = run_data_health_audit()
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
