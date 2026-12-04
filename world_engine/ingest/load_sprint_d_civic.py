"""Ingest Citywide Toronto Active Building Permits (~196,700 CSV rows) & 158 Neighbourhoods.

Geocode-joins the Citywide Active Building Permits CSV (`data/world-source/`) against the
verified PostGIS `address_points` table (525,371 rows) using exact `GEO_ID` with normalized
`STREET_NUM + STREET_NAME` fallback, loads all 158 City of Toronto Neighbourhood polygons,
and pre-computes per-neighbourhood live aggregates (AIC apps, permits, construction value,
dwelling units created, civic facilities, and high-impact road closures).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import json
import logging
import time
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.ops import transform
from shapely.prepared import prep

from world_engine.config import DATA_DIR, DISPLAY_SRID, METRIC_SRID
from world_engine.core.civic_workbench import load_citywide_road_restrictions_cached
from world_engine.db import apply_schema, get_connection
from world_engine.ingest.load_postgis import (
    GROUND_DISTURBANCE_KEYWORDS,
    normalize_addr_key,
    parse_date_safe,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

TO_METRIC = Transformer.from_crs(
    f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True
).transform

NEIGHBOURHOODS_PATH = (
    DATA_DIR
    / "planning-source"
    / "b0cb58077f5b3a47e0e56a68913c6980cfaf39d37d7d020fd91b60650c480233"
)
PERMITS_CSV_PATH = (
    DATA_DIR
    / "world-source"
    / "a95867e26b861af025b3cfd0a66ab2a84df4057deca4f7843015354a99add11a"
)


def _safe_int(val: Any) -> int:
    try:
        return max(0, int(float(str(val or "0").strip())))
    except (ValueError, TypeError):
        return 0


def _safe_cost(val: Any) -> float | None:
    raw = str(val or "").replace("$", "").replace(",", "").strip()
    if not raw:
        return None
    try:
        num = float(raw)
        return num if num >= 0 else None
    except ValueError:
        return None


def ingest_sprint_d_civic(dsn: str | None = None) -> dict[str, Any]:
    """Load 158 Toronto Neighbourhoods and citywide Active Building Permits into PostGIS."""
    t0 = time.perf_counter()
    apply_schema(dsn)

    if not NEIGHBOURHOODS_PATH.exists():
        raise FileNotFoundError(f"Neighbourhoods file missing: {NEIGHBOURHOODS_PATH}")
    if not PERMITS_CSV_PATH.exists():
        raise FileNotFoundError(f"Permits CSV missing: {PERMITS_CSV_PATH}")

    nbhd_data = json.loads(NEIGHBOURHOODS_PATH.read_text(encoding="utf-8"))
    nbhd_geoms_2952: list[tuple[str, Any]] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # Ensure provenance dataset rows exist
            cur.execute(
                """
                INSERT INTO datasets (dataset_id, provider, title, license, content_sha256, source_crs)
                VALUES
                  ('toronto-neighbourhoods', 'City of Toronto', 'Neighbourhoods - 4326.geojson',
                   'Open Government Licence - Toronto', 'b0cb58077f5b3a47e0e56a68913c6980cfaf39d37d7d020fd91b60650c480233', 'EPSG:4326'),
                  ('toronto-building-permits-active', 'City of Toronto', 'building-permits-active-permits',
                   'Open Government Licence - Toronto', 'a95867e26b861af025b3cfd0a66ab2a84df4057deca4f7843015354a99add11a', 'tabular')
                ON CONFLICT (dataset_id) DO NOTHING
                """
            )

            # 1. Load 158 Neighbourhoods
            cur.execute("TRUNCATE TABLE toronto_neighbourhoods")
            nbhd_count = 0
            for idx, feat in enumerate(nbhd_data.get("features", [])):
                g4326 = shape(feat["geometry"])
                if g4326.is_empty:
                    continue
                if not g4326.is_valid:
                    g4326 = g4326.buffer(0)
                g2952 = transform(TO_METRIC, g4326)
                if isinstance(g2952, Polygon):
                    mp = MultiPolygon([g2952])
                elif isinstance(g2952, MultiPolygon):
                    mp = g2952
                else:
                    continue
                props = feat.get("properties") or {}
                code = str(props.get("AREA_SHORT_CODE") or props.get("AREA_ID") or idx).strip()
                name = str(props.get("AREA_NAME") or f"Neighbourhood {code}").strip()
                classification = str(props.get("CLASSIFICATION") or "").strip() or None
                rep = g4326.representative_point()
                area_km2 = round(float(mp.area) / 1_000_000.0, 3)

                cur.execute(
                    """
                    INSERT INTO toronto_neighbourhoods (
                        area_code, dataset_id, area_name, classification, area_km2,
                        centroid_lon, centroid_lat, geom_2952
                    )
                    VALUES (%s, 'toronto-neighbourhoods', %s, %s, %s, %s, %s, ST_GeomFromText(%s, 2952))
                    ON CONFLICT (area_code) DO UPDATE SET
                        area_name = EXCLUDED.area_name,
                        classification = EXCLUDED.classification,
                        area_km2 = EXCLUDED.area_km2,
                        centroid_lon = EXCLUDED.centroid_lon,
                        centroid_lat = EXCLUDED.centroid_lat,
                        geom_2952 = EXCLUDED.geom_2952
                    """,
                    (code, name, classification, area_km2, float(rep.x), float(rep.y), mp.wkt),
                )
                nbhd_geoms_2952.append((code, prep(mp)))
                nbhd_count += 1

            logging.info("Loaded %d Toronto neighbourhoods into toronto_neighbourhoods.", nbhd_count)

            # 2. Load PostGIS address_points lookup (525k rows)
            cur.execute(
                """
                SELECT
                    address_point_id,
                    full_address,
                    address_number,
                    street_name,
                    lon::float AS lon,
                    lat::float AS lat,
                    ST_X(geom_2952)::float AS x,
                    ST_Y(geom_2952)::float AS y
                FROM address_points
                """
            )
            by_geo_id: dict[str, tuple[float, float, float, float, str]] = {}
            by_addr_key: dict[str, tuple[float, float, float, float, str]] = {}
            for r in cur:
                tup = (
                    float(r["lon"]),
                    float(r["lat"]),
                    float(r["x"]),
                    float(r["y"]),
                    str(r["full_address"]),
                )
                by_geo_id[str(r["address_point_id"])] = tup
                akey = normalize_addr_key(r["address_number"], r["street_name"])
                if akey and akey not in by_addr_key:
                    by_addr_key[akey] = tup

            logging.info("Indexed %d GEO_IDs and %d street keys from address_points.", len(by_geo_id), len(by_addr_key))

            # 3. Stream & COPY citywide building permits CSV
            cur.execute("TRUNCATE TABLE citywide_building_permits")
            scanned = 0
            matched = 0
            unmatched = 0
            seen_ids: set[str] = set()

            copy_cols = (
                "permit_id, dataset_id, permit_num, permit_type, structure_type, work_type, "
                "status, application_date, issued_date, address, postal, geo_id, description, "
                "builder_name, dwelling_units_created, dwelling_units_lost, est_const_cost, "
                "ground_disturbance_flag, lon, lat, geom_2952"
            )
            with cur.copy(f"COPY citywide_building_permits ({copy_cols}) FROM STDIN") as copy:
                with PERMITS_CSV_PATH.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                    reader = csv.DictReader(fh)
                    for idx, rec in enumerate(reader):
                        scanned += 1
                        geo_id = str(rec.get("GEO_ID") or "").strip()
                        hit = by_geo_id.get(geo_id) if geo_id else None
                        if hit is None:
                            akey = normalize_addr_key(rec.get("STREET_NUM"), rec.get("STREET_NAME"))
                            hit = by_addr_key.get(akey) if akey else None
                        if hit is None:
                            unmatched += 1
                            continue

                        lon, lat, x_m, y_m, resolved_addr = hit
                        permit_num = str(rec.get("PERMIT_NUM") or f"CW-{idx}").strip()
                        rev = str(rec.get("REVISION_NUM") or "00").strip()
                        pid = f"{permit_num}|{rev}|{idx}"
                        if pid in seen_ids:
                            continue
                        seen_ids.add(pid)

                        ptype = str(rec.get("PERMIT_TYPE") or "Unknown").strip()
                        stype = str(rec.get("STRUCTURE_TYPE") or "").strip() or None
                        wtype = str(rec.get("WORK") or "").strip() or None
                        status = str(rec.get("STATUS") or "Active").strip()
                        app_date = parse_date_safe(rec.get("APPLICATION_DATE"))
                        issued_date = parse_date_safe(rec.get("ISSUED_DATE") or rec.get("APPLICATION_DATE"))
                        addr_parts = [
                            str(rec.get("STREET_NUM") or "").strip(),
                            str(rec.get("STREET_NAME") or "").strip(),
                            str(rec.get("STREET_TYPE") or "").strip(),
                            str(rec.get("STREET_DIRECTION") or "").strip(),
                        ]
                        csv_addr = " ".join(p for p in addr_parts if p)
                        addr_text = resolved_addr or csv_addr or None
                        postal = str(rec.get("POSTAL") or "").strip() or None
                        desc = str(rec.get("DESCRIPTION") or "").strip() or None
                        builder = str(rec.get("BUILDER_NAME") or "").strip() or None
                        units_created = _safe_int(rec.get("DWELLING_UNITS_CREATED"))
                        units_lost = _safe_int(rec.get("DWELLING_UNITS_LOST"))
                        est_cost = _safe_cost(rec.get("EST_CONST_COST"))
                        combined = f"{ptype} {wtype or ''}".upper()
                        gd_flag = any(k in combined for k in GROUND_DISTURBANCE_KEYWORDS)

                        copy.write_row(
                            (
                                pid,
                                "toronto-building-permits-active",
                                permit_num,
                                ptype,
                                stype,
                                wtype,
                                status,
                                app_date,
                                issued_date,
                                addr_text,
                                postal,
                                geo_id or None,
                                desc,
                                builder,
                                units_created,
                                units_lost,
                                est_cost,
                                gd_flag,
                                lon,
                                lat,
                                f"SRID=2952;POINT({x_m:.3f} {y_m:.3f})",
                            )
                        )
                        matched += 1

            logging.info(
                "Loaded %d / %d citywide building permits (%d unmatched).",
                matched,
                scanned,
                unmatched,
            )

            # 4. Pre-compute live Neighbourhood Aggregates in PostGIS
            cur.execute(
                """
                UPDATE toronto_neighbourhoods n
                SET
                    total_apps = COALESCE(a.total_apps, 0),
                    under_review_apps = COALESCE(a.under_review_apps, 0)
                FROM (
                    SELECT
                        n2.area_code,
                        COUNT(p.application_id)::int AS total_apps,
                        COUNT(p.application_id) FILTER (WHERE p.status = 'Under Review')::int AS under_review_apps
                    FROM toronto_neighbourhoods n2
                    LEFT JOIN planning_applications p
                      ON ST_Intersects(n2.geom_2952, p.geom_2952)
                    GROUP BY n2.area_code
                ) a
                WHERE n.area_code = a.area_code
                """
            )
            cur.execute(
                """
                UPDATE toronto_neighbourhoods n
                SET
                    active_permits = COALESCE(bp.cnt, 0),
                    est_const_cost_total = COALESCE(bp.cost_sum, 0),
                    dwelling_units_created = COALESCE(bp.units_sum, 0)
                FROM (
                    SELECT
                        n2.area_code,
                        COUNT(p.permit_id)::int AS cnt,
                        COALESCE(SUM(p.est_const_cost), 0)::float AS cost_sum,
                        COALESCE(SUM(p.dwelling_units_created), 0)::int AS units_sum
                    FROM toronto_neighbourhoods n2
                    LEFT JOIN citywide_building_permits p
                      ON ST_Intersects(n2.geom_2952, p.geom_2952)
                    GROUP BY n2.area_code
                ) bp
                WHERE n.area_code = bp.area_code
                """
            )
            cur.execute(
                """
                UPDATE toronto_neighbourhoods n
                SET civic_facilities_count = COALESCE(ef.cnt, 0)
                FROM (
                    SELECT n2.area_code, COUNT(f.facility_id)::int AS cnt
                    FROM toronto_neighbourhoods n2
                    LEFT JOIN energy_facilities f
                      ON ST_Intersects(n2.geom_2952, f.geom_2952)
                    GROUP BY n2.area_code
                ) ef
                WHERE n.area_code = ef.area_code
                """
            )

            # High-impact road restrictions per neighbourhood
            rr_bundle = load_citywide_road_restrictions_cached()
            high_pts: list[Point] = []
            for item in rr_bundle["items"]:
                rp = item["row"]
                if rp.get("max_impact") == "High":
                    rx, ry = TO_METRIC(rp["lon"], rp["lat"])
                    high_pts.append(Point(rx, ry))

            road_counts: dict[str, int] = {}
            for code, prepped in nbhd_geoms_2952:
                road_counts[code] = sum(1 for pt in high_pts if prepped.contains(pt))
            for code, cnt in road_counts.items():
                cur.execute(
                    "UPDATE toronto_neighbourhoods SET high_impact_roads_count = %s WHERE area_code = %s",
                    (cnt, code),
                )

        conn.commit()

    elapsed = round(time.perf_counter() - t0, 2)
    logging.info("Sprint D civic ingestion complete in %.2fs.", elapsed)
    return {
        "neighbourhoods_loaded": nbhd_count,
        "permits_scanned": scanned,
        "permits_loaded": matched,
        "permits_unmatched": unmatched,
        "elapsed_sec": elapsed,
    }


if __name__ == "__main__":
    summary = ingest_sprint_d_civic()
    print(json.dumps(summary, indent=2))
