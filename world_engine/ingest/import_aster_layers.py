"""Idempotent ingestion of verified ASTER datasets into PostGIS Spatial Ontology.

Reads exclusively from verified on-disk ASTER archives (`data/planning-source`,
`data/energy-source`, `public/energy`) with zero network calls and registers
SHA-256 receipts and OGL-Toronto / OGL-Ontario licence metadata in `datasets`.

Run:
    .venv-world/bin/python -m world_engine.ingest.import_aster_layers

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import gzip
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

from pyproj import Transformer

from world_engine.config import DATA_DIR, DISPLAY_SRID, METRIC_SRID, ROOT_DIR
from world_engine.db import apply_schema, get_connection

PLANNING_ACQ = DATA_DIR / "planning-source" / "acquisition.json"
ENERGY_ACQ = DATA_DIR / "energy-source" / "2026-11-15" / "acquisition.json"
PUBLIC_ENERGY_DIR = ROOT_DIR / "public" / "energy" / "693ebe90439ea1049eac"

TO_WGS84 = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True)


def _pos_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        return num if math.isfinite(num) and num > 0 else None
    except (TypeError, ValueError):
        return None


def _pos_int(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = int(float(val))
        return num if num > 0 else None
    except (TypeError, ValueError):
        return None


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    s = " ".join(str(val).split())
    return "" if s in {"None", "null", "NULL"} else s


def _upsert_datasets(conn, plan_sources: dict[str, Any], energy_sources: dict[str, Any]) -> None:
    records = [
        (
            "toronto-addresses-2026",
            "City of Toronto",
            "Address Points (Toronto One Address Repository)",
            plan_sources["addresses"]["page"],
            plan_sources["addresses"]["licence"],
            plan_sources["addresses"].get("licence_evidence_sha256"),
            plan_sources["addresses"]["sha256"],
            "EPSG:4326",
            None,
            plan_sources["addresses"].get("source_modified_at"),
            plan_sources["addresses"].get("notes"),
        ),
        (
            "toronto-zoning-bylaw-569-2013",
            "City of Toronto",
            "Zoning By-law 569-2013 Area Polygons",
            plan_sources["zoning"]["page"],
            plan_sources["zoning"]["licence"],
            plan_sources["zoning"].get("licence_evidence_sha256"),
            plan_sources["zoning"]["sha256"],
            "EPSG:4326",
            None,
            plan_sources["zoning"].get("source_modified_at"),
            plan_sources["zoning"].get("notes"),
        ),
        (
            "toronto-zoning-heights-569-2013",
            "City of Toronto",
            "Zoning By-law 569-2013 Height Overlay",
            plan_sources["heights"]["page"],
            plan_sources["heights"]["licence"],
            plan_sources["heights"].get("licence_evidence_sha256"),
            plan_sources["heights"]["sha256"],
            "EPSG:4326",
            None,
            plan_sources["heights"].get("source_modified_at"),
            plan_sources["heights"].get("notes"),
        ),
        (
            "toronto-dev-applications-2026",
            "City of Toronto",
            "Development Applications",
            plan_sources["applications"]["page"],
            plan_sources["applications"]["licence"],
            plan_sources["applications"].get("licence_evidence_sha256"),
            plan_sources["applications"]["sha256"],
            "EPSG:2952",
            None,
            plan_sources["applications"].get("source_modified_at"),
            plan_sources["applications"].get("notes"),
        ),
        (
            "ontario-ewrb-2024",
            "Government of Ontario",
            "Energy and Water Reporting and Benchmarking (Large Buildings 2024)",
            energy_sources["ontario"]["page"],
            "Open Government Licence – Ontario",
            energy_sources["ontario"]["evidence"]["licence"]["sha256"],
            energy_sources["ontario"]["sha256"],
            "Tabular",
            None,
            energy_sources["ontario"].get("source_modified_at"),
            energy_sources["ontario"].get("notes"),
        ),
        (
            "toronto-municipal-energy-2024",
            "City of Toronto",
            "Annual Energy Consumption (Municipal Facilities 2024)",
            energy_sources["toronto"]["page"],
            "Open Government Licence – Toronto",
            energy_sources["toronto"]["evidence"]["licence"]["sha256"],
            energy_sources["toronto"]["sha256"],
            "EPSG:4326",
            None,
            energy_sources["toronto"].get("source_modified_at"),
            energy_sources["toronto"].get("notes"),
        ),
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO datasets (
                dataset_id, provider, title, source_url, license,
                licence_evidence_sha256, content_sha256, source_crs,
                vertical_datum, published_at, quality_notes
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (dataset_id) DO UPDATE SET
                content_sha256 = EXCLUDED.content_sha256,
                retrieved_at = NOW()
            """,
            records,
        )
    conn.commit()


def _ingest_addresses(conn, addr_path: Path) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM address_points")
        existing = int(cur.fetchone()["n"])
        if existing >= 500000:
            return existing

        cur.execute(
            """
            CREATE TEMP TABLE tmp_addr_stage (
                address_point_id TEXT,
                dataset_id TEXT,
                full_address TEXT,
                address_number TEXT,
                street_name TEXT,
                lon DOUBLE PRECISION,
                lat DOUBLE PRECISION
            ) ON COMMIT DROP
            """
        )

        prefix = '{ "type": "Feature",'
        alt_prefix = '{"type":"Feature",'
        copied = 0
        with cur.copy(
            "COPY tmp_addr_stage (address_point_id, dataset_id, full_address, address_number, street_name, lon, lat) FROM STDIN"
        ) as copy:
            with addr_path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    s = line.strip()
                    if not (s.startswith(prefix) or s.startswith(alt_prefix)):
                        continue
                    if s.endswith(","):
                        s = s[:-1]
                    try:
                        feat = json.loads(s)
                    except json.JSONDecodeError:
                        continue
                    props = feat.get("properties") or {}
                    geom = feat.get("geometry") or {}
                    coords = geom.get("coordinates")
                    if geom.get("type") == "MultiPoint" and isinstance(coords, list) and coords:
                        coords = coords[0]
                    if not isinstance(coords, list) or len(coords) < 2:
                        continue
                    try:
                        lon = float(coords[0])
                        lat = float(coords[1])
                    except (TypeError, ValueError):
                        continue
                    if not (math.isfinite(lon) and math.isfinite(lat) and -80.5 < lon < -78.5 and 43.4 < lat < 44.1):
                        continue

                    apid = _clean_text(props.get("ADDRESS_POINT_ID") or props.get("_id"))
                    if not apid:
                        continue
                    num = _clean_text(props.get("ADDRESS_NUMBER"))
                    street = _clean_text(props.get("LINEAR_NAME_FULL"))
                    full = f"{num} {street}".strip() or street or f"Address #{apid}"
                    copy.write_row((apid, "toronto-addresses-2026", full, num or None, street or None, lon, lat))
                    copied += 1

        cur.execute(
            """
            INSERT INTO address_points (
                address_point_id, dataset_id, full_address, address_number, street_name, lon, lat, geom_2952
            )
            SELECT DISTINCT ON (address_point_id)
                address_point_id,
                dataset_id,
                full_address,
                address_number,
                street_name,
                lon,
                lat,
                ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952)
            FROM tmp_addr_stage
            ON CONFLICT (address_point_id) DO NOTHING
            """
        )
    conn.commit()
    return copied


def _ingest_zoning(conn, zoning_path: Path, heights_path: Path) -> tuple[int, int]:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM zoning_areas")
        existing_z = int(cur.fetchone()["n"])
        cur.execute("SELECT COUNT(*) AS n FROM zoning_height_overlays")
        existing_h = int(cur.fetchone()["n"])
        if existing_z >= 11000 and existing_h >= 2400:
            return existing_z, existing_h

    zoning_fc = json.loads(zoning_path.read_text(encoding="utf-8"))
    zoning_rows: list[tuple[Any, ...]] = []
    for idx, feat in enumerate(zoning_fc.get("features") or []):
        geom = feat.get("geometry")
        if not geom:
            continue
        props = feat.get("properties") or {}
        zid = str(props.get("_id") or f"zn-{idx}")
        zn_zone = _clean_text(props.get("ZN_ZONE")) or "UNSPECIFIED"
        zoning_rows.append(
            (
                zid,
                "toronto-zoning-bylaw-569-2013",
                zn_zone,
                _pos_int(props.get("GEN_ZONE")),
                _clean_text(props.get("ZN_HOLDING")) or None,
                _pos_float(props.get("FSI_TOTAL")),
                _pos_float(props.get("DENSITY")),
                _pos_int(props.get("UNITS")),
                json.dumps(props),
                json.dumps(geom),
            )
        )

    heights_fc = json.loads(heights_path.read_text(encoding="utf-8"))
    height_rows: list[tuple[Any, ...]] = []
    for idx, feat in enumerate(heights_fc.get("features") or []):
        geom = feat.get("geometry")
        if not geom:
            continue
        props = feat.get("properties") or {}
        oid = str(props.get("_id") or f"ht-{idx}")
        height_rows.append(
            (
                oid,
                "toronto-zoning-heights-569-2013",
                _pos_float(props.get("HT_LABEL")),
                _pos_int(props.get("HT_STORIES")),
                _clean_text(props.get("HT_STRING")) or None,
                json.dumps(geom),
            )
        )

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO zoning_areas (
                zone_id, dataset_id, zn_zone, gen_zone, zn_holding,
                fsi_total, density, units, attributes, geom_2952
            )
            SELECT
                %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb,
                ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 2952)), 3))
            ON CONFLICT (zone_id) DO NOTHING
            """,
            zoning_rows,
        )
        cur.execute("DELETE FROM zoning_areas WHERE ST_IsEmpty(geom_2952)")

        cur.executemany(
            """
            INSERT INTO zoning_height_overlays (
                overlay_id, dataset_id, ht_label_m, ht_stories, ht_string, geom_2952
            )
            SELECT
                %s, %s, %s, %s, %s,
                ST_Multi(ST_CollectionExtract(ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 2952)), 3))
            ON CONFLICT (overlay_id) DO NOTHING
            """,
            height_rows,
        )
        cur.execute("DELETE FROM zoning_height_overlays WHERE ST_IsEmpty(geom_2952)")
    conn.commit()
    return len(zoning_rows), len(height_rows)


def _ingest_planning_applications(conn, apps_path: Path) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM planning_applications")
        existing = int(cur.fetchone()["n"])
        if existing >= 25000:
            return existing

    rows: list[tuple[Any, ...]] = []
    with apps_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                x = float(row.get("X") or "")
                y = float(row.get("Y") or "")
            except ValueError:
                continue
            if not (280000.0 <= x <= 350000.0 and 4800000.0 <= y <= 4870000.0):
                continue
            lon, lat = TO_WGS84.transform(x, y)
            app_num = _clean_text(row.get("APPLICATION#"))
            app_id = _clean_text(row.get("_id")) or app_num
            if not app_id or not app_num:
                continue

            parts = [
                _clean_text(row.get("STREET_NUM")),
                _clean_text(row.get("STREET_NAME")),
                _clean_text(row.get("STREET_TYPE")),
                _clean_text(row.get("STREET_DIRECTION")),
            ]
            addr = " ".join(p for p in parts if p)
            submitted_raw = _clean_text(row.get("DATE_SUBMITTED"))[:10]
            try:
                submitted = date.fromisoformat(submitted_raw) if submitted_raw else None
            except ValueError:
                submitted = None

            rows.append(
                (
                    app_id,
                    "toronto-dev-applications-2026",
                    app_num,
                    _clean_text(row.get("APPLICATION_TYPE")) or None,
                    _clean_text(row.get("STATUS")) or None,
                    addr or None,
                    _clean_text(row.get("WARD_NAME")) or None,
                    submitted,
                    _clean_text(row.get("DESCRIPTION")) or None,
                    _clean_text(row.get("APPLICATION_URL")) or None,
                    round(lon, 7),
                    round(lat, 7),
                    x,
                    y,
                )
            )

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO planning_applications (
                application_id, dataset_id, application_num, application_type,
                status, address, ward_name, date_submitted, description,
                application_url, lon, lat, geom_2952
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                ST_SetSRID(ST_MakePoint(%s, %s), 2952)
            )
            ON CONFLICT (application_id) DO NOTHING
            """,
            rows,
        )
    conn.commit()
    return len(rows)


def _metric_median(metrics: dict[str, Any], key: str) -> float | None:
    dist = (metrics.get(key) or {}).get("distribution") or {}
    val = dist.get("median")
    return float(val) if isinstance(val, (int, float)) and math.isfinite(val) else None


def _ingest_energy(conn) -> tuple[int, int]:
    cohorts = json.loads(gzip.decompress((PUBLIC_ENERGY_DIR / "cohorts.json.gz").read_bytes()))
    cohort_rows: list[tuple[Any, ...]] = []
    for c in cohorts:
        metrics = c.get("metrics") or {}
        records = max(
            [int((m or {}).get("reporting_records") or 0) for m in metrics.values()] or [0]
        )
        cohort_rows.append(
            (
                str(c["id"]),
                "ontario-ewrb-2024",
                _clean_text(c.get("property_type")) or "Other",
                int(c.get("year") or 2024),
                records,
                _metric_median(metrics, "site_eui"),
                _metric_median(metrics, "gas"),
                _metric_median(metrics, "electricity"),
                _metric_median(metrics, "water"),
                _metric_median(metrics, "ghg"),
                json.dumps(metrics),
            )
        )

    seen_fac: dict[str, tuple[Any, ...]] = {}
    for region_file in sorted((PUBLIC_ENERGY_DIR / "regions").glob("*.json.gz")):
        items = json.loads(gzip.decompress(region_file.read_bytes()))
        region_name = region_file.name.removesuffix(".json.gz")
        for f in items:
            loc = f.get("location")
            if not isinstance(loc, list) or len(loc) < 2:
                continue
            lon, lat = float(loc[0]), float(loc[1])
            fid = str(f["id"])
            seen_fac[fid] = (
                fid,
                "toronto-municipal-energy-2024",
                _clean_text(f.get("publisher_id")) or None,
                _clean_text(f.get("name")) or fid,
                _clean_text(f.get("address")) or None,
                _clean_text(f.get("property_type")) or None,
                region_name,
                lon,
                lat,
                lon,
                lat,
                json.dumps(f),
            )

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO energy_cohorts (
                cohort_id, dataset_id, property_type, reporting_year,
                reporting_records, median_site_eui, median_gas_intensity,
                median_electricity_intensity, median_water_intensity,
                median_ghg_intensity, metrics_json
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (cohort_id) DO UPDATE SET
                median_site_eui = EXCLUDED.median_site_eui,
                median_gas_intensity = EXCLUDED.median_gas_intensity,
                median_ghg_intensity = EXCLUDED.median_ghg_intensity
            """,
            cohort_rows,
        )
        cur.executemany(
            """
            INSERT INTO energy_facilities (
                facility_id, dataset_id, publisher_id, name, address,
                property_type, region, lon, lat, geom_2952, attributes
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s,
                ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952),
                %s::jsonb
            )
            ON CONFLICT (facility_id) DO NOTHING
            """,
            list(seen_fac.values()),
        )
    conn.commit()
    return len(cohort_rows), len(seen_fac)


def run_import(dsn: str | None = None) -> dict[str, int]:
    """Import all verified ASTER City of Toronto layers into PostGIS."""
    apply_schema(dsn)
    plan_src = json.loads(PLANNING_ACQ.read_text(encoding="utf-8"))["sources"]
    energy_src = json.loads(ENERGY_ACQ.read_text(encoding="utf-8"))["sources"]
    plan_dir = DATA_DIR / "planning-source"

    with get_connection(dsn) as conn:
        _upsert_datasets(conn, plan_src, energy_src)
        addr_n = _ingest_addresses(conn, plan_dir / plan_src["addresses"]["path"])
        zone_n, height_n = _ingest_zoning(
            conn,
            plan_dir / plan_src["zoning"]["path"],
            plan_dir / plan_src["heights"]["path"],
        )
        apps_n = _ingest_planning_applications(conn, plan_dir / plan_src["applications"]["path"])
        cohorts_n, fac_n = _ingest_energy(conn)

    return {
        "address_points": addr_n,
        "zoning_areas": zone_n,
        "zoning_height_overlays": height_n,
        "planning_applications": apps_n,
        "energy_cohorts": cohorts_n,
        "energy_facilities": fac_n,
    }


if __name__ == "__main__":
    summary = run_import()
    print(json.dumps({"status": "ok", "imported": summary}, indent=2))
