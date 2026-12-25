"""Official Portal Data Ingestion Pipeline for the Toronto Civic Operations Dashboard.

Ingests verified official datasets from:
- City of Toronto Open Data CKAN (`ckan0.cf.opendata.inter.prod-toronto.ca`)
- Ontario Data Catalogue (`data.ontario.ca`)
- Ontario GeoHub MOHSERLO (`ws.lioservices.lrc.gov.on.ca`)

Every source download is cached under `data/civic-dashboard-source/<dataset_id>/`,
verified with a SHA-256 content receipt in PostGIS `datasets`, and recorded in
`open_data_sync_runs`. Zero synthetic or extrapolated data.

Usage:
    .venv-world/bin/python -m world_engine.ingest.load_civic_dashboard --pillars all
    .venv-world/bin/python -m world_engine.ingest.load_civic_dashboard --pillars wards,roads

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import re
import time
import uuid
import zipfile
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import openpyxl
import shapefile
from psycopg.types.json import Jsonb
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Point, Polygon, shape
from shapely.ops import transform

from world_engine.config import DATA_DIR, DISPLAY_SRID, METRIC_SRID
from world_engine.core.er_wait_times import sync_ontario_er_wait_times
from world_engine.db import apply_schema, get_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("civic_dashboard_ingest")

CACHE_DIR = DATA_DIR / "civic-dashboard-source"
_REFRESH_CACHE = False
CKAN_TO = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"
ONTARIO_HOSPITALS_CSV = (
    "https://data.ontario.ca/dataset/10c5ed66-95d1-48c0-b0e0-25920e54b8e8/"
    "resource/f47061f1-905b-484d-a2f0-26fae7ab9cba/download/general_hospital_locations_english.csv"
)
MOHSERLO_QUERY_URL = (
    "https://ws.lioservices.lrc.gov.on.ca/arcgis2/rest/services/LIO_OPEN_DATA/LIO_Open09/MapServer/26/query"
)

TO_2952 = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
TO_4326 = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True).transform

HTTP_HEADERS = {"User-Agent": "ASTER-Toronto-Civic-Dashboard/1.0 (+official-open-data)"}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _download_cached(dataset_id: str, filename: str, url: str, *, timeout_s: float = 120.0) -> tuple[Path, str]:
    ds_dir = CACHE_DIR / dataset_id
    ds_dir.mkdir(parents=True, exist_ok=True)
    dest = ds_dir / filename
    if _REFRESH_CACHE or not dest.exists() or dest.stat().st_size == 0:
        log.info("Downloading %s -> %s", url, dest.name)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with httpx.stream("GET", url, timeout=timeout_s, follow_redirects=True, headers=HTTP_HEADERS) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as out:
                for chunk in resp.iter_bytes(65536):
                    out.write(chunk)
        tmp.replace(dest)
    return dest, _sha256_file(dest)


def _ckan_package_resources(slug: str) -> list[dict[str, Any]]:
    resp = httpx.get(f"{CKAN_TO}/package_show", params={"id": slug}, timeout=20.0, headers=HTTP_HEADERS)
    resp.raise_for_status()
    data = resp.json()
    if not data.get("success"):
        raise RuntimeError(f"CKAN package_show failed for {slug}")
    return data["result"].get("resources", [])


def _pick_resource(resources: list[dict[str, Any]], *, fmt: str, name_contains: str | None = None, url_contains: str | None = None) -> dict[str, Any] | None:
    fmt_u = fmt.upper()
    for r in resources:
        rfmt = (r.get("format") or "").upper()
        rname = (r.get("name") or "").lower()
        rurl = (r.get("url") or "").lower()
        if rfmt != fmt_u:
            continue
        if name_contains and name_contains.lower() not in rname:
            continue
        if url_contains and url_contains.lower() not in rurl:
            continue
        if r.get("url"):
            return r
    return None


def _upsert_dataset(
    conn: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    content_sha256: str,
    source_crs: str,
    quality_notes: str = "",
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO datasets (
                dataset_id, provider, title, source_url, license, content_sha256,
                source_crs, retrieved_at, quality_notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
            ON CONFLICT (dataset_id) DO UPDATE SET
                provider = EXCLUDED.provider,
                title = EXCLUDED.title,
                source_url = EXCLUDED.source_url,
                license = EXCLUDED.license,
                content_sha256 = EXCLUDED.content_sha256,
                source_crs = EXCLUDED.source_crs,
                retrieved_at = NOW(),
                quality_notes = EXCLUDED.quality_notes
            """,
            (dataset_id, provider, title, source_url, license_name, content_sha256, source_crs, quality_notes),
        )


def _parse_ward_number(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("none", "null", "unknown", "citywide", ""):
        return None
    m = re.search(r"\((\d{1,2})\)", s)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 25 else None
    m = re.match(r"^0*(\d{1,2})(?:\b|\s*-)", s)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 25 else None
    m = re.search(r"\b(\d{1,2})\b", s)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 25 else None
    return None


def _parse_date(val: Any) -> date | None:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val or "").strip()
    if not s or s.lower() in ("none", "null"):
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:19] if "T" in fmt else s[:10], fmt).date()
        except ValueError:
            pass
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            pass
    return None


def _parse_point_from_geojson_str(raw: str | None) -> tuple[float, float] | None:
    if not raw:
        return None
    try:
        g = json.loads(raw)
        gtype = g.get("type")
        coords = g.get("coordinates")
        if gtype == "Point" and isinstance(coords, list) and len(coords) >= 2:
            return float(coords[0]), float(coords[1])
        if gtype == "MultiPoint" and isinstance(coords, list) and coords and len(coords[0]) >= 2:
            return float(coords[0][0]), float(coords[0][1])
    except Exception:
        return None
    return None


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or str(val).strip() == "":
            return default
        return int(float(str(val).replace(",", "").strip()))
    except (ValueError, TypeError):
        return default


def _safe_float(val: Any) -> float | None:
    try:
        if val is None or str(val).strip() in ("", "None", "null", "N/A"):
            return None
        return float(str(val).replace(",", "").replace("$", "").strip())
    except (ValueError, TypeError):
        return None


def _backfill_wards_and_nbhds(conn: Any, table: str, *, include_nbhd: bool = True) -> None:
    """Spatially join NULL ward_number / neighbourhood_name rows in EPSG:2952 with 250m fallback."""
    with conn.cursor() as cur:
        cur.execute(
            f"""
            UPDATE {table} t
            SET ward_number = w.ward_number
            FROM toronto_wards w
            WHERE t.ward_number IS NULL
              AND ST_Intersects(t.geom_2952, w.geom_2952)
            """
        )
        cur.execute(
            f"""
            UPDATE {table} t
            SET ward_number = nearest.ward_number
            FROM (
                SELECT t2.ctid AS target_ctid, w.ward_number
                FROM {table} t2
                CROSS JOIN LATERAL (
                    SELECT w2.ward_number, ST_Distance(t2.geom_2952, w2.geom_2952) AS dist
                    FROM toronto_wards w2
                    ORDER BY t2.geom_2952 <-> w2.geom_2952
                    LIMIT 1
                ) w
                WHERE t2.ward_number IS NULL AND w.dist <= 250
            ) nearest
            WHERE t.ctid = nearest.target_ctid
            """
        )
        if include_nbhd:
            cur.execute(
                f"""
                UPDATE {table} t
                SET neighbourhood_name = n.area_name
                FROM toronto_neighbourhoods n
                WHERE (t.neighbourhood_name IS NULL OR t.neighbourhood_name = '')
                  AND ST_Intersects(t.geom_2952, n.geom_2952)
                """
            )


def _normalize_ward_multipolygon(geom_json: dict[str, Any]) -> tuple[str, str, float, float, float]:
    g = shape(geom_json)
    if not g.is_valid:
        g = g.buffer(0)
    if isinstance(g, Polygon):
        g = MultiPolygon([g])
    elif not isinstance(g, MultiPolygon):
        polys = [p for p in getattr(g, "geoms", []) if isinstance(p, (Polygon, MultiPolygon))]
        flat = []
        for p in polys:
            if isinstance(p, Polygon):
                flat.append(p)
            else:
                flat.extend(p.geoms)
        g = MultiPolygon(flat)
    g_2952 = transform(TO_2952, g)
    if not g_2952.is_valid:
        g_2952 = g_2952.buffer(0)
    if isinstance(g_2952, Polygon):
        g_2952 = MultiPolygon([g_2952])
    area_km2 = float(g_2952.area) / 1_000_000.0
    c4326 = g.centroid
    return g_2952.wkt, g.wkt, area_km2, float(c4326.x), float(c4326.y)


# ---------------------------------------------------------------------------
# 1. WARDS (25 City of Toronto Wards)
# ---------------------------------------------------------------------------
def ingest_wards(conn: Any) -> dict[str, Any]:
    resources = _ckan_package_resources("city-wards")
    res = _pick_resource(resources, fmt="GEOJSON", name_contains="4326") or _pick_resource(resources, fmt="GEOJSON")
    if not res:
        raise RuntimeError("city-wards GeoJSON resource not found")
    path, digest = _download_cached("city-wards", "city-wards-4326.geojson", res["url"])
    data = json.loads(path.read_text(encoding="utf-8"))
    features = data.get("features", [])
    rows = []
    for feat in features:
        props = feat.get("properties") or {}
        code = props.get("AREA_SHORT_CODE") or props.get("AREA_S_CD") or props.get("FIELD_3")
        ward_num = _parse_ward_number(code) or _parse_ward_number(props.get("AREA_NAME"))
        if not ward_num:
            continue
        ward_name = str(props.get("AREA_NAME") or f"Ward {ward_num}").strip()
        wkt_2952, wkt_4326, area_km2, clon, clat = _normalize_ward_multipolygon(feat["geometry"])
        rows.append((ward_num, ward_name, str(code or ward_num).strip(), area_km2, clon, clat, wkt_2952, wkt_4326))

    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE toronto_wards")
        cur.executemany(
            """
            INSERT INTO toronto_wards (
                ward_number, ward_name, ward_short_code, area_km2,
                centroid_lon, centroid_lat, geom_2952, geom_4326
            )
            VALUES (%s, %s, %s, %s, %s, %s, ST_Multi(ST_MakeValid(ST_GeomFromText(%s, 2952))), ST_Multi(ST_MakeValid(ST_GeomFromText(%s, 4326))))
            ON CONFLICT (ward_number) DO UPDATE SET
                ward_name = EXCLUDED.ward_name,
                ward_short_code = EXCLUDED.ward_short_code,
                area_km2 = EXCLUDED.area_km2,
                centroid_lon = EXCLUDED.centroid_lon,
                centroid_lat = EXCLUDED.centroid_lat,
                geom_2952 = EXCLUDED.geom_2952,
                geom_4326 = EXCLUDED.geom_4326
            """,
            rows,
        )
    _upsert_dataset(
        conn,
        dataset_id="toronto-city-wards",
        provider="City of Toronto Open Data",
        title="City Wards (25-Ward Model)",
        source_url=res["url"],
        license_name="Open Government Licence – Toronto",
        content_sha256=digest,
        source_crs="EPSG:4326",
        quality_notes=f"{len(rows)} ward polygons",
    )
    conn.commit()
    log.info("Wards loaded: %d", len(rows))
    return {"dataset": "toronto-city-wards", "rows": len(rows), "sha256": digest[:16]}


# ---------------------------------------------------------------------------
# 2. ROADS (KSI Collisions + Automated Speed Enforcement Cameras)
# ---------------------------------------------------------------------------
def ingest_roads(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}

    # 2a. Vision Zero KSI Collisions (deduplicated per collision_id)
    ksi_res = _pick_resource(
        _ckan_package_resources("motor-vehicle-collisions-involving-killed-or-seriously-injured-persons"),
        fmt="CSV",
        name_contains="4326",
    )
    if not ksi_res:
        raise RuntimeError("KSI CSV resource not found")
    ksi_path, ksi_sha = _download_cached("toronto-ksi", "ksi-4326.csv", ksi_res["url"])
    by_coll: dict[str, dict[str, Any]] = {}
    with ksi_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
        for row in csv.DictReader(fh):
            cid = str(row.get("collision_id") or "").strip()
            if not cid:
                continue
            lon = _safe_float(row.get("longitude"))
            lat = _safe_float(row.get("latitude"))
            if lon is None or lat is None or not (-80.5 < lon < -78.5 and 43.3 < lat < 44.2):
                pt = _parse_point_from_geojson_str(row.get("geometry"))
                if not pt:
                    continue
                lon, lat = pt
            dt = _parse_date(row.get("accdate"))
            if not dt:
                continue
            acclass = str(row.get("acclass") or "").strip()
            ped = str(row.get("pedestrian") or "").strip().lower() in ("true", "yes", "1")
            cyc = str(row.get("cyclist") or "").strip().lower() in ("true", "yes", "1")
            moto = str(row.get("motorcyclist") or "").strip().lower() in ("true", "yes", "1")
            veh = str(row.get("vehtype") or "").lower()
            auto = "automobile" in veh or "station wagon" in veh or "passenger van" in veh or "suv" in veh or "truck" in veh or "taxi" in veh
            if cid not in by_coll:
                by_coll[cid] = {
                    "year": dt.year,
                    "month": dt.month,
                    "occurred_at": dt,
                    "ward_number": _parse_ward_number(row.get("wardname")),
                    "neighbourhood_name": str(row.get("neighbourhood") or "").strip() or None,
                    "road_class": str(row.get("road_class") or "").strip() or None,
                    "acclass": acclass or "Non-Fatal Injury",
                    "impact_type": str(row.get("impactype") or "").strip() or None,
                    "ped": ped,
                    "cyc": cyc,
                    "auto": auto,
                    "moto": moto,
                    "street1": str(row.get("stname1") or "").strip() or None,
                    "street2": str(row.get("stname2") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                }
            else:
                rec = by_coll[cid]
                if "fatal" in acclass.lower() and "non-fatal" not in acclass.lower():
                    rec["acclass"] = "Fatal"
                rec["ped"] = rec["ped"] or ped
                rec["cyc"] = rec["cyc"] or cyc
                rec["auto"] = rec["auto"] or auto
                rec["moto"] = rec["moto"] or moto

    ksi_rows = [
        (
            cid, r["year"], r["month"], r["occurred_at"], r["ward_number"], r["neighbourhood_name"],
            r["road_class"], r["acclass"], r["impact_type"], r["ped"], r["cyc"], r["auto"], r["moto"],
            r["street1"], r["street2"], r["lon"], r["lat"], r["lon"], r["lat"],
        )
        for cid, r in by_coll.items()
    ]
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_ksi_collisions")
        cur.executemany(
            """
            INSERT INTO civic_ksi_collisions (
                collision_id, year, month, occurred_at, ward_number, neighbourhood_name,
                road_class, acclass, impact_type,
                involved_pedestrian, involved_cyclist, involved_automobile, involved_motorcycle,
                street1, street2, lon, lat, geom_2952
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
            )
            """,
            ksi_rows,
        )
    _backfill_wards_and_nbhds(conn, "civic_ksi_collisions")
    _upsert_dataset(
        conn,
        dataset_id="toronto-ksi-collisions",
        provider="City of Toronto / TPS Open Data",
        title="Vision Zero KSI Motor Vehicle Collisions",
        source_url=ksi_res["url"],
        license_name="Open Government Licence – Toronto",
        content_sha256=ksi_sha,
        source_crs="EPSG:4326",
        quality_notes=f"{len(ksi_rows)} unique collisions deduplicated from person-level rows",
    )
    out["ksi"] = len(ksi_rows)

    # 2b. Automated Speed Enforcement (ASE) Locations
    ase_res = _pick_resource(_ckan_package_resources("automated-speed-enforcement-locations"), fmt="CSV", name_contains="4326")
    if not ase_res:
        raise RuntimeError("ASE CSV resource not found")
    ase_path, ase_sha = _download_cached("toronto-ase", "ase-4326.csv", ase_res["url"])
    ase_rows = []
    with ase_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
        for idx, row in enumerate(csv.DictReader(fh), start=1):
            pt = _parse_point_from_geojson_str(row.get("geometry"))
            if not pt:
                continue
            lon, lat = pt
            cid = str(row.get("FID") or row.get("_id") or idx).strip()
            ase_rows.append((
                f"ase:{cid}",
                str(row.get("Location_Code") or "").strip() or None,
                _parse_ward_number(row.get("ward")),
                str(row.get("location") or "").strip() or None,
                str(row.get("Status") or "Active").strip(),
                lon, lat, lon, lat,
            ))
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_ase_cameras")
        cur.executemany(
            """
            INSERT INTO civic_ase_cameras (
                camera_id, location_code, ward_number, location_name, status, lon, lat, geom_2952
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
            ON CONFLICT (camera_id) DO NOTHING
            """,
            ase_rows,
        )
    _backfill_wards_and_nbhds(conn, "civic_ase_cameras", include_nbhd=True)
    _upsert_dataset(
        conn,
        dataset_id="toronto-ase-cameras",
        provider="City of Toronto Open Data",
        title="Automated Speed Enforcement Locations",
        source_url=ase_res["url"],
        license_name="Open Government Licence – Toronto",
        content_sha256=ase_sha,
        source_crs="EPSG:4326",
        quality_notes=f"{len(ase_rows)} camera locations",
    )
    conn.commit()
    out["ase_cameras"] = len(ase_rows)

    # 2c. Cycling Network (official GeoJSON 4326 -> EPSG:2952 length_km)
    cyc_res = _pick_resource(_ckan_package_resources("cycling-network"), fmt="GEOJSON", name_contains="4326")
    cyc_rows = []
    if cyc_res:
        cyc_path, cyc_sha = _download_cached("toronto-cycling-network", "cycling-network-4326.geojson", cyc_res["url"])
        cyc_gj = json.loads(cyc_path.read_text(encoding="utf-8"))
        for idx, feat in enumerate(cyc_gj.get("features", []), start=1):
            geom_raw = feat.get("geometry")
            props = feat.get("properties") or {}
            if not geom_raw:
                continue
            try:
                g_2952 = transform(TO_2952, shape(geom_raw))
                if not g_2952.is_valid:
                    g_2952 = g_2952.buffer(0)
            except Exception:
                continue
            length_km = round(float(g_2952.length) / 1000.0, 4)
            if length_km <= 0:
                continue
            seg_id = str(props.get("SEGMENT_ID") or props.get("_id") or idx).strip()
            inst_yr = _safe_int(props.get("INSTALLED"), 0)
            cyc_rows.append((
                f"cyc:{seg_id}:{idx}",
                str(props.get("STREET_NAME") or "").strip()[:160] or None,
                str(props.get("INFRA_HIGHORDER") or props.get("INFRA_LOWORDER") or "Cycling Route").strip()[:120],
                inst_yr if 1970 <= inst_yr <= 2030 else None,
                length_km,
                g_2952.wkt,
            ))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_cycling_network")
            cur.executemany(
                """
                INSERT INTO civic_cycling_network (
                    segment_id, street_name, infra_type, installed_year, length_km, geom_2952
                )
                VALUES (%s, %s, %s, %s, %s, ST_MakeValid(ST_GeomFromText(%s, 2952)))
                ON CONFLICT (segment_id) DO NOTHING
                """,
                cyc_rows,
            )
            cur.execute(
                """
                UPDATE civic_cycling_network c
                SET ward_number = w.ward_number
                FROM toronto_wards w
                WHERE ST_Intersects(ST_PointOnSurface(c.geom_2952), w.geom_2952)
                """
            )
            cur.execute(
                """
                UPDATE civic_cycling_network c
                SET neighbourhood_name = n.area_name
                FROM toronto_neighbourhoods n
                WHERE ST_Intersects(ST_PointOnSurface(c.geom_2952), n.geom_2952)
                """
            )
        _upsert_dataset(
            conn,
            dataset_id="toronto-cycling-network",
            provider="City of Toronto Open Data",
            title="Toronto Cycling Network",
            source_url=cyc_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=cyc_sha,
            source_crs="EPSG:4326 (projected to EPSG:2952)",
            quality_notes=f"{len(cyc_rows)} cycling segments ({round(sum(r[4] for r in cyc_rows), 1)} km)",
        )
        conn.commit()
    out["cycling_segments"] = len(cyc_rows)

    # 2d. Midblock Traffic Volumes & Speed Counts
    tv_res = _pick_resource(
        _ckan_package_resources("traffic-volumes-midblock-vehicle-speed-volume-and-classification-counts"),
        fmt="CSV",
        name_contains="most_recent",
    )
    tv_rows = []
    if tv_res:
        tv_path, tv_sha = _download_cached("toronto-traffic-volumes", "svc-most-recent.csv", tv_res["url"])
        with tv_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for idx, row in enumerate(csv.DictReader(fh), start=1):
                lon = _safe_float(row.get("longitude"))
                lat = _safe_float(row.get("latitude"))
                if lon is None or lat is None or not (-80.5 < lon < -78.5 and 43.3 < lat < 44.2):
                    continue
                loc_name = str(row.get("location_name") or "").strip()[:200]
                if not loc_name:
                    continue
                cid = str(row.get("latest_count_id") or row.get("_id") or idx).strip()
                dt = _parse_date(row.get("latest_count_date_start") or row.get("latest_count_date_end"))
                adv = _safe_int(row.get("avg_daily_vol"), 0)
                awv = _safe_int(row.get("avg_weekday_daily_vol") or row.get("avg_weekday_vol"), 0)
                tv_rows.append((
                    f"tvol:{cid}:{idx}",
                    loc_name,
                    dt,
                    adv if adv > 0 else None,
                    awv if awv > 0 else None,
                    _safe_float(row.get("avg_speed")),
                    _safe_float(row.get("avg_85th_percentile_speed")),
                    lon, lat, lon, lat,
                ))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_traffic_volumes")
            cur.executemany(
                """
                INSERT INTO civic_traffic_volumes (
                    count_id, location_name, count_date, avg_daily_vol, avg_weekday_vol,
                    avg_speed, p85_speed, lon, lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
                ON CONFLICT (count_id) DO NOTHING
                """,
                tv_rows,
            )
        _backfill_wards_and_nbhds(conn, "civic_traffic_volumes", include_nbhd=True)
        _upsert_dataset(
            conn,
            dataset_id="toronto-traffic-volumes",
            provider="City of Toronto Open Data",
            title="Traffic Volumes — Midblock Speed & Volume Counts",
            source_url=tv_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=tv_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(tv_rows)} latest midblock count stations",
        )
        conn.commit()
    out["traffic_volume_sites"] = len(tv_rows)

    log.info("Roads loaded: %s", out)
    return out


# ---------------------------------------------------------------------------
# 3. TRANSIT (TTC Subway, Bus, Streetcar Delays 2023–present + Code Descriptions)
# ---------------------------------------------------------------------------
def _load_ttc_codes(resources: list[dict[str, Any]], dataset_id: str) -> dict[str, str]:
    code_res = _pick_resource(resources, fmt="CSV", name_contains="code")
    if not code_res:
        return {}
    path, _ = _download_cached(dataset_id, "code-descriptions.csv", code_res["url"])
    mapping: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
        for row in csv.DictReader(fh):
            # Subway/Bus/Streetcar use varied column names
            code = ""
            desc = ""
            for k, v in row.items():
                kl = (k or "").strip().lower()
                if "code" in kl and not code and v:
                    code = str(v).strip().upper()
                elif ("desc" in kl or "description" in kl) and v:
                    desc = str(v).strip()
            if code and desc:
                mapping[code] = desc
    return mapping


def _parse_ttc_rows_from_dict(mode: str, row_iter: Any, code_map: dict[str, str]) -> list[tuple[Any, ...]]:
    batch: list[tuple[Any, ...]] = []
    for row in row_iter:
        norm = {str(k or "").strip().lower(): v for k, v in row.items()}
        dt = _parse_date(norm.get("date") or norm.get("report date"))
        if not dt or dt.year < 2016:
            continue
        code = str(norm.get("code") or norm.get("incident") or "").strip().upper()
        desc = code_map.get(code) or str(norm.get("incident") or code or "Unspecified").strip()
        min_delay = max(0, _safe_int(norm.get("min delay") if norm.get("min delay") is not None else norm.get("delay"), 0))
        min_gap = max(0, _safe_int(norm.get("min gap") if norm.get("min gap") is not None else norm.get("gap"), 0))
        line = str(norm.get("line") or norm.get("route") or "").strip()[:120] or None
        station = str(norm.get("station") or norm.get("location") or "").strip()[:160] or None
        day = str(norm.get("day") or dt.strftime("%A")).strip()[:16]
        bound = str(norm.get("bound") or norm.get("direction") or "").strip()[:16] or None
        batch.append((mode, dt, dt.year, dt.month, day, line, station, code[:32] or None, desc[:180], min_delay, min_gap, bound))
    return batch


def ingest_transit(conn: Any) -> dict[str, Any]:
    pkgs = [
        ("subway", "ttc-subway-delay-data", "toronto-ttc-subway-delays"),
        ("bus", "ttc-bus-delay-data", "toronto-ttc-bus-delays"),
        ("streetcar", "ttc-streetcar-delay-data", "toronto-ttc-streetcar-delays"),
    ]
    out: dict[str, Any] = {}
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_ttc_delays")
    conn.commit()

    for mode, slug, ds_id in pkgs:
        resources = _ckan_package_resources(slug)
        code_map = _load_ttc_codes(resources, ds_id)
        mode_rows = 0
        last_sha = ""
        last_url = ""

        # Historical 2016–2024 XLSX files (varying archive naming per TTC mode)
        if mode == "subway":
            xlsx_targets: list[tuple[str, str, str | None]] = [
                ("2014-apr-2017", "jan-2014-april-2017", None),
                ("may-dec-2017", "may-december-2017", None),
                *[(str(y), str(y), None) for y in range(2018, 2025)],
            ]
        elif mode == "streetcar":
            xlsx_targets = [
                *[(str(y), str(y), "2020.xlsx" if y == 2020 else None) for y in range(2016, 2025)],
            ]
        else:
            xlsx_targets = [(str(y), str(y), None) for y in range(2016, 2025)]

        for tag, name_q, url_q in xlsx_targets:
            xr = _pick_resource(resources, fmt="XLSX", name_contains=name_q, url_contains=url_q)
            if not xr:
                log.warning("TTC %s missing XLSX resource for %s", mode, tag)
                continue
            try:
                path, sha = _download_cached(ds_id, f"{mode}-{tag}.xlsx", xr["url"])
                last_sha, last_url = sha, xr["url"]
                wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
                batch: list[tuple[Any, ...]] = []
                for sn in wb.sheetnames:
                    ws = wb[sn]
                    it = ws.iter_rows(values_only=True)
                    header = next(it, None)
                    if not header:
                        continue
                    keys = [str(h or "").strip() for h in header]
                    dict_iter = (dict(zip(keys, vals)) for vals in it)
                    batch.extend(_parse_ttc_rows_from_dict(mode, dict_iter, code_map))
                wb.close()
                if batch:
                    with conn.cursor() as cur:
                        cur.executemany(
                            """
                            INSERT INTO civic_ttc_delays (
                                mode, report_date, year, month, day_of_week,
                                line_or_route, station_or_location, incident_code, incident_desc,
                                min_delay, min_gap, bound
                            )
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            """,
                            batch,
                        )
                    conn.commit()
                    mode_rows += len(batch)
            except Exception as exc:  # noqa: BLE001
                log.warning("TTC %s XLSX ingest failed for %s: %s", mode, tag, exc)

        # Since 2025 CSV
        cr = _pick_resource(resources, fmt="CSV", name_contains="since 2025")
        if cr:
            path, sha = _download_cached(ds_id, f"{mode}-since-2025.csv", cr["url"])
            last_sha, last_url = sha, cr["url"]
            with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
                batch = _parse_ttc_rows_from_dict(mode, csv.DictReader(fh), code_map)
            if batch:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO civic_ttc_delays (
                            mode, report_date, year, month, day_of_week,
                            line_or_route, station_or_location, incident_code, incident_desc,
                            min_delay, min_gap, bound
                        )
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        batch,
                    )
                conn.commit()
                mode_rows += len(batch)

        _upsert_dataset(
            conn,
            dataset_id=ds_id,
            provider="City of Toronto / TTC Open Data",
            title=f"TTC {mode.title()} Delay Data (2016–present)",
            source_url=last_url or f"https://open.toronto.ca/dataset/{slug}/",
            license_name="Open Government Licence – Toronto",
            content_sha256=last_sha or "missing",
            source_crs="non-spatial",
            quality_notes=f"{mode_rows} delay incidents loaded (2016–present)",
        )
        conn.commit()
        out[mode] = mode_rows
        log.info("TTC %s loaded: %d rows", mode, mode_rows)

    # 3b. TTC LRT Delay Data
    lrt_res = _ckan_package_resources("ttc-lrt-delay-data")
    lrt_codes = _load_ttc_codes(lrt_res, "toronto-ttc-lrt-delays")
    lrt_csv = _pick_resource(lrt_res, fmt="CSV", name_contains="lrt")
    if lrt_csv:
        lrt_path, lrt_sha = _download_cached("toronto-ttc-lrt-delays", "ttc-lrt-delays.csv", lrt_csv["url"])
        with lrt_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            lrt_batch = _parse_ttc_rows_from_dict("lrt", csv.DictReader(fh), lrt_codes)
        if lrt_batch:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO civic_ttc_delays (
                        mode, report_date, year, month, day_of_week,
                        line_or_route, station_or_location, incident_code, incident_desc,
                        min_delay, min_gap, bound
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    lrt_batch,
                )
        _upsert_dataset(
            conn,
            dataset_id="toronto-ttc-lrt-delays",
            provider="City of Toronto / TTC Open Data",
            title="TTC LRT Delay Data",
            source_url=lrt_csv["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=lrt_sha,
            source_crs="non-spatial",
            quality_notes=f"{len(lrt_batch)} LRT delay incidents loaded",
        )
        conn.commit()
        out["lrt"] = len(lrt_batch)

    # 3c. TTC Monthly & Weekday Ridership (from Toronto Dashboard Key Indicators)
    km_res = _pick_resource(_ckan_package_resources("toronto-s-dashboard-key-indicators"), fmt="CSV", name_contains="torontos-dashboard-key-metrics")
    if not km_res:
        km_res = _pick_resource(_ckan_package_resources("toronto-s-dashboard-key-indicators"), fmt="CSV")
    rider_rows: dict[tuple[str, str], tuple[Any, ...]] = {}
    if km_res:
        km_path, km_sha = _download_cached("toronto-ttc-ridership", "key-metrics.csv", km_res["url"])
        target_measures = {
            "TTC Monthly Ridership",
            "TTC Average Weekday Ridership",
            "TTC Annual Passenger Rides Peak (000s)",
            "TTC Annual Passenger Rides Non-Peak (000s)",
        }
        with km_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                mname = str(row.get("measure_name") or "").strip()
                if mname not in target_measures:
                    continue
                yr = _safe_int(row.get("year"), 0)
                if yr < 2015:
                    continue
                val = _safe_float(row.get("measure_value"))
                if val is None:
                    continue
                mid = str(row.get("measure_id") or mname).strip()
                itype = str(row.get("interval_type") or "").strip().lower()
                pnum = _safe_int(row.get("period_number_in_year"), 0)
                if itype == "m" and 1 <= pnum <= 12:
                    mo: int | None = pnum
                    pkey = f"{yr}-{pnum:02d}"
                else:
                    mo = None
                    pkey = f"{yr}"
                tgt = _safe_float(row.get("target"))
                rider_rows[(mid, pkey)] = (mid, pkey, yr, mo, mname, float(val), tgt)
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_ttc_ridership")
            cur.executemany(
                """
                INSERT INTO civic_ttc_ridership (
                    measure_id, period_key, year, month, measure_name, value, target
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (measure_id, period_key) DO UPDATE SET
                    value = EXCLUDED.value,
                    target = EXCLUDED.target
                """,
                list(rider_rows.values()),
            )
        _upsert_dataset(
            conn,
            dataset_id="toronto-ttc-ridership",
            provider="City of Toronto / TTC Open Data",
            title="TTC Monthly & Weekday Ridership (Key Indicators)",
            source_url=km_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=km_sha,
            source_crs="non-spatial",
            quality_notes=f"{len(rider_rows)} monthly/annual ridership observations (2015–present)",
        )
        conn.commit()
    out["ttc_ridership_rows"] = len(rider_rows)

    return out


# ---------------------------------------------------------------------------
# 4. WASTE (Litter Bin Frequency + Street Furniture Receptacles + Schedule)
# ---------------------------------------------------------------------------
def ingest_waste(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    seen_bins: set[str] = set()
    asset_rows: list[tuple[Any, ...]] = []

    # 4a. Litter Bin Collection Frequency (primary — includes DAYS SERVICED)
    lb_res = _pick_resource(_ckan_package_resources("litter-bin-collection-frequency"), fmt="CSV", name_contains="4326")
    if lb_res:
        lb_path, lb_sha = _download_cached("toronto-litter-bins", "litter-bins-4326.csv", lb_res["url"])
        with lb_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                pt = _parse_point_from_geojson_str(row.get("geometry"))
                if not pt:
                    continue
                bin_id = str(row.get("BIN ID") or row.get("LOC ID") or row.get("_id") or "").strip()
                if not bin_id:
                    continue
                seen_bins.add(bin_id)
                days = str(row.get("DAYS SERVICED") or "").strip()
                freq = f"{days} days/wk" if days.isdigit() else (days or "Unspecified")
                addr = " ".join(x for x in [str(row.get("ADDRESS NUM") or "").strip(), str(row.get("ADDRESS ST") or "").strip()] if x)
                asset_rows.append((
                    f"litter:{bin_id}",
                    "litter_bin",
                    _parse_ward_number(row.get("WARD")),
                    None,
                    None,
                    freq,
                    str(row.get("ASSET TYPE") or "Litter Bin").strip(),
                    addr or str(row.get("FRONTING ST") or "").strip() or None,
                    pt[0], pt[1], pt[0], pt[1],
                ))
        _upsert_dataset(
            conn,
            dataset_id="toronto-litter-bins",
            provider="City of Toronto Open Data",
            title="Litter Bin Collection Frequency",
            source_url=lb_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=lb_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(seen_bins)} bins with collection frequency",
        )

    # 4b. Street Furniture Litter Receptacles (only add bins not already in litter-bin-collection-frequency)
    sf_res = _pick_resource(_ckan_package_resources("street-furniture-litter-receptacle"), fmt="CSV", name_contains="4326")
    added_sf = 0
    if sf_res:
        sf_path, sf_sha = _download_cached("toronto-street-receptacles", "receptacles-4326.csv", sf_res["url"])
        with sf_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                rid = str(row.get("ID") or row.get("OBJECTID") or "").strip()
                if not rid or rid in seen_bins:
                    continue
                pt = _parse_point_from_geojson_str(row.get("geometry"))
                if not pt:
                    continue
                seen_bins.add(rid)
                added_sf += 1
                addr = " ".join(x for x in [str(row.get("ADDRESSNUMBERTEXT") or "").strip(), str(row.get("ADDRESSSTREET") or "").strip()] if x)
                asset_rows.append((
                    f"receptacle:{rid}",
                    "street_receptacle",
                    _parse_ward_number(row.get("WARD")),
                    None,
                    None,
                    "Scheduled",
                    str(row.get("ASSETTYPE") or "Receptacle").strip(),
                    addr or str(row.get("FRONTINGSTREET") or "").strip() or None,
                    pt[0], pt[1], pt[0], pt[1],
                ))
        _upsert_dataset(
            conn,
            dataset_id="toronto-street-receptacles",
            provider="City of Toronto Open Data",
            title="Street Furniture — Litter Receptacles",
            source_url=sf_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=sf_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{added_sf} unique receptacles added beyond litter-bin layer",
        )

    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_waste_assets")
        cur.executemany(
            """
            INSERT INTO civic_waste_assets (
                asset_id, asset_type, ward_number, neighbourhood_name, ward_name,
                collection_freq, bin_type, location_desc, lon, lat, geom_2952
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
            ON CONFLICT (asset_id) DO NOTHING
            """,
            asset_rows,
        )
    _backfill_wards_and_nbhds(conn, "civic_waste_assets")
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE civic_waste_assets a
            SET ward_name = w.ward_name
            FROM toronto_wards w
            WHERE a.ward_number = w.ward_number AND a.ward_name IS NULL
            """
        )
    out["waste_assets"] = len(asset_rows)

    # 4c. Solid Waste Pickup Schedule (2016–2026 CSV)
    sched_resources = _ckan_package_resources("solid-waste-pickup-schedule")
    sched_agg: dict[tuple[str, int, int], list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    last_sha = ""
    last_url = ""
    for yr in tuple(str(y) for y in range(2016, 2027)):
        sr = _pick_resource(sched_resources, fmt="CSV", name_contains=f"pickup-schedule-{yr}.csv")
        if not sr:
            sr = _pick_resource(sched_resources, fmt="CSV", name_contains=f"pickup-schedule-{yr}")
        if not sr:
            log.warning("Waste schedule missing CSV resource for %s", yr)
            continue
        try:
            sp, ssha = _download_cached("toronto-waste-schedule", f"pickup-{yr}.csv", sr["url"])
            last_sha, last_url = ssha, sr["url"]
            with sp.open("r", encoding="utf-8-sig", errors="replace") as fh:
                for row in csv.DictReader(fh):
                    norm = {re.sub(r"[^a-z0-9]", "", str(k or "").lower()): v for k, v in row.items()}
                    cal = str(norm.get("calendar") or norm.get("schedule") or "").strip()
                    dt = _parse_date(norm.get("weekstarting") or norm.get("collectiondate") or norm.get("date"))
                    if not cal or not dt or dt.year < 2016:
                        continue
                    bucket = sched_agg[(cal, dt.year, dt.month)]
                    if str(norm.get("garbage") or "0").strip() not in ("0", "", "None", "False", "false"):
                        bucket[0] += 1
                    if str(norm.get("recycling") or "0").strip() not in ("0", "", "None", "False", "false"):
                        bucket[1] += 1
                    green_val = norm.get("greenbin") if norm.get("greenbin") is not None else norm.get("organics")
                    if str(green_val or "0").strip() not in ("0", "", "None", "False", "false"):
                        bucket[2] += 1
                    if str(norm.get("yardwaste") or "0").strip() not in ("0", "", "None", "False", "false"):
                        bucket[3] += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("Waste schedule CSV ingest failed for %s: %s", yr, exc)

    sched_rows = [(cal, yr, mo, v[0], v[1], v[2], v[3]) for (cal, yr, mo), v in sorted(sched_agg.items())]
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_waste_schedule_summary")
        cur.executemany(
            """
            INSERT INTO civic_waste_schedule_summary (
                calendar_area, year, month, garbage_pickups, recycling_pickups, green_bin_pickups, yard_waste_pickups
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            """,
            sched_rows,
        )
    _upsert_dataset(
        conn,
        dataset_id="toronto-waste-schedule",
        provider="City of Toronto Open Data",
        title="Solid Waste Collection Schedule (2016–2026)",
        source_url=last_url or "https://open.toronto.ca/dataset/solid-waste-pickup-schedule/",
        license_name="Open Government Licence – Toronto",
        content_sha256=last_sha or "missing",
        source_crs="non-spatial",
        quality_notes=f"{len(sched_rows)} calendar-month summaries (2016–2026)",
    )
    conn.commit()
    out["waste_schedule_rows"] = len(sched_rows)

    # 4d. Solid Waste In-Park Assets (Park Litter & Recycling Bins SHP)
    pw_res = _pick_resource(_ckan_package_resources("solid-waste-in-park-assets"), fmt="SHP")
    pw_rows = []
    if pw_res:
        pw_path, pw_sha = _download_cached("toronto-park-waste-assets", "solid-waste-in-park-assets.zip", pw_res["url"])
        with zipfile.ZipFile(pw_path) as zf:
            shp_name = next((n for n in zf.namelist() if n.lower().endswith(".shp")), None)
            dbf_name = next((n for n in zf.namelist() if n.lower().endswith(".dbf")), None)
            if shp_name and dbf_name:
                sf = shapefile.Reader(
                    shp=io.BytesIO(zf.read(shp_name)),
                    dbf=io.BytesIO(zf.read(dbf_name)),
                    encoding="latin1",
                )
                for idx, sr in enumerate(sf.iterShapeRecords(), start=1):
                    rec = sr.record.as_dict()
                    lon = _safe_float(rec.get("LONGITUDE")) or (float(sr.shape.points[0][0]) if sr.shape.points else None)
                    lat = _safe_float(rec.get("LATITUDE")) or (float(sr.shape.points[0][1]) if sr.shape.points else None)
                    if lon is None or lat is None or not (-80.5 < lon < -78.5 and 43.3 < lat < 44.2):
                        continue
                    aid = str(rec.get("RID") or rec.get("OBJECTID") or rec.get("FID") or idx).strip()
                    pw_rows.append((
                        f"pkw:{aid}:{idx}",
                        str(rec.get("PARK_NAME") or "Park").strip()[:160],
                        _parse_ward_number(rec.get("WARD_SCODE")),
                        str(rec.get("LIT_BTYPE") or "").strip()[:80] or None,
                        max(0, _safe_int(rec.get("LIT_BCOUNT"), 0)),
                        str(rec.get("REC_BTYPE") or "").strip()[:80] or None,
                        max(0, _safe_int(rec.get("REC_BCOUNT"), 0)),
                        str(rec.get("CON_STATUS") or "").strip()[:40] or None,
                        float(lon), float(lat), float(lon), float(lat),
                    ))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_park_waste_assets")
            cur.executemany(
                """
                INSERT INTO civic_park_waste_assets (
                    asset_id, park_name, ward_number, litter_bin_type, litter_bin_count,
                    recycling_bin_type, recycling_bin_count, condition_status, lon, lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
                ON CONFLICT (asset_id) DO NOTHING
                """,
                pw_rows,
            )
        _backfill_wards_and_nbhds(conn, "civic_park_waste_assets", include_nbhd=True)
        _upsert_dataset(
            conn,
            dataset_id="toronto-park-waste-assets",
            provider="City of Toronto Open Data",
            title="Solid Waste In-Park Litter & Recycling Assets",
            source_url=pw_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=pw_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(pw_rows)} park waste/recycling bin locations",
        )
        conn.commit()
    out["park_waste_assets"] = len(pw_rows)

    log.info("Waste loaded: %s", out)
    return out


# ---------------------------------------------------------------------------
# 5. INFRASTRUCTURE & 311 (311 Customer Initiated, Watermain Breaks, Bridges, Capital Budget)
# ---------------------------------------------------------------------------
def ingest_infra(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}

    # 5a. 311 Customer Initiated (2016–2026 ZIPs streamed & aggregated in Python)
    sr_resources = _ckan_package_resources("311-service-requests-customer-initiated")
    agg_311: dict[tuple[int, int, int, str, str, str], list[Any]] = {}
    last_sha = ""
    last_url = ""
    _closed_statuses = {"completed", "closed", "cancelled", "canceled", "closed/resolved"}
    for yr in tuple(str(y) for y in range(2016, 2027)):
        zr = _pick_resource(sr_resources, fmt="ZIP", name_contains=yr)
        if not zr:
            log.warning("311 requests missing ZIP resource for %s", yr)
            continue
        try:
            zp, zsha = _download_cached("toronto-311", f"sr{yr}.zip", zr["url"])
            last_sha, last_url = zsha, zr["url"]
            with zipfile.ZipFile(zp) as zf:
                csv_names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
                if not csv_names:
                    log.warning("311 ZIP sr%s.zip contained no CSV files", yr)
                    continue
                with zf.open(csv_names[0]) as raw:
                    reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace"))
                    for row in reader:
                        norm = {str(k or "").strip().lower(): v for k, v in row.items()}
                        cdate = str(norm.get("creation date") or "").strip()
                        y: int | None = None
                        m: int | None = None
                        if len(cdate) >= 7 and cdate[:4].isdigit() and cdate[5:7].isdigit():
                            y = int(cdate[:4])
                            m = int(cdate[5:7])
                        else:
                            dt = _parse_date(cdate)
                            if dt:
                                y, m = dt.year, dt.month
                        if y is None or m is None or not (2016 <= y <= 2026) or not (1 <= m <= 12):
                            continue
                        ward_raw = str(norm.get("ward") or "").strip()
                        wnum = _parse_ward_number(ward_raw) or 0
                        wlabel = f"Ward {wnum}" if wnum else "Citywide"
                        division = str(norm.get("division") or "Unspecified").strip()[:100] or "Unspecified"
                        sr_type = str(norm.get("service request type") or "Other").strip()[:140] or "Other"
                        raw_status = str(norm.get("status") or "Unknown").strip().lower()
                        status = "Closed" if raw_status in _closed_statuses else "Open"
                        key = (y, m, wnum, division, sr_type, status)
                        if key in agg_311:
                            agg_311[key][1] += 1
                        else:
                            agg_311[key] = [wlabel, 1]
        except Exception as exc:  # noqa: BLE001
            log.warning("311 ingest failed for %s: %s", yr, exc)

    rows_311 = [(k[0], k[1], k[2], v[0], k[3], k[4], k[5], v[1]) for k, v in agg_311.items()]
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_311_monthly_summary")
        cur.executemany(
            """
            INSERT INTO civic_311_monthly_summary (
                year, month, ward_number, ward_name, division, service_request_type, status, request_count
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (year, month, ward_number, division, service_request_type, status)
            DO UPDATE SET request_count = EXCLUDED.request_count
            """,
            rows_311,
        )
    _upsert_dataset(
        conn,
        dataset_id="toronto-311-requests",
        provider="City of Toronto Open Data",
        title="311 Service Requests — Customer Initiated (2016–2026)",
        source_url=last_url or "https://open.toronto.ca/dataset/311-service-requests-customer-initiated/",
        license_name="Open Government Licence – Toronto",
        content_sha256=last_sha or "missing",
        source_crs="non-spatial (Ward-keyed)",
        quality_notes=f"{len(rows_311)} monthly aggregated cells (2016–2026); total={sum(r[7] for r in rows_311):,} requests",
    )
    out["311_summary_rows"] = len(rows_311)
    out["311_total_requests"] = sum(r[7] for r in rows_311)

    # 5b. Watermain Breaks (1990–2016 XLSX, MTM Zone 10 EPSG:2952 -> WGS84)
    wm_res = _pick_resource(_ckan_package_resources("watermain-breaks"), fmt="XLSX")
    wm_rows = []
    if wm_res:
        wm_path, wm_sha = _download_cached("toronto-watermain-breaks", "watermain-breaks.xlsx", wm_res["url"])
        wb = openpyxl.load_workbook(wm_path, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip().upper() for h in (next(it, None) or [])]
        for idx, vals in enumerate(it, start=1):
            d = dict(zip(header, vals))
            dt = _parse_date(d.get("BREAK DATE"))
            yr = _safe_int(d.get("BREAK YEAR"), dt.year if dt else 0)
            x = _safe_float(d.get("X COORD"))
            y = _safe_float(d.get("Y COORD"))
            if not yr or x is None or y is None:
                continue
            if abs(x) > 180 or abs(y) > 90:
                lon, lat = TO_4326(x, y)
            else:
                lon, lat = x, y
            if not (-80.5 < lon < -78.5 and 43.3 < lat < 44.2):
                continue
            wm_rows.append((f"wm:{idx}", dt, yr, dt.month if dt else None, None, None, float(lon), float(lat), float(lon), float(lat)))
        wb.close()
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_watermain_breaks")
            cur.executemany(
                """
                INSERT INTO civic_watermain_breaks (
                    break_id, break_date, break_year, break_month, ward_number, neighbourhood_name, lon, lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
                """,
                wm_rows,
            )
        _backfill_wards_and_nbhds(conn, "civic_watermain_breaks")
        _upsert_dataset(
            conn,
            dataset_id="toronto-watermain-breaks",
            provider="City of Toronto Open Data",
            title="Watermain Breaks (1990–2016)",
            source_url=wm_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=wm_sha,
            source_crs="EPSG:2952 (reprojected to EPSG:4326)",
            quality_notes=f"{len(wm_rows)} verified watermain breaks",
        )
    out["watermain_breaks"] = len(wm_rows)

    # 5c. Bridges, Elevated Roadways & Culverts
    br_res = _pick_resource(_ckan_package_resources("bridges-elevated-roadways-and-culverts-in-toronto"), fmt="CSV", name_contains="4326")
    br_rows = []
    if br_res:
        br_path, br_sha = _download_cached("toronto-bridges", "bridges-4326.csv", br_res["url"])
        with br_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                pt = _parse_point_from_geojson_str(row.get("geometry"))
                if not pt:
                    continue
                sid = str(row.get("STR_ID") or row.get("OBJECTID") or row.get("_id") or "").strip()
                if not sid:
                    continue
                yb = _safe_int(row.get("YEAR_BUILT"), 0)
                stype = str(row.get("STR_TYPE") or "Structure").strip()
                cond = str(row.get("CONDITION") or "").strip()
                combined_type = f"{stype} | {cond}" if cond else stype
                br_rows.append((
                    f"br:{sid}",
                    str(row.get("LOC_DESC") or stype).strip()[:200],
                    combined_type[:100],
                    str(row.get("STR_USE") or "").strip()[:100] or None,
                    _parse_ward_number(row.get("WARD_NO")),
                    yb if 1800 <= yb <= 2030 else None,
                    pt[0], pt[1], pt[0], pt[1],
                ))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_bridges")
            cur.executemany(
                """
                INSERT INTO civic_bridges (
                    bridge_id, structure_name, structure_type, road_name, ward_number, year_built, lon, lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
                ON CONFLICT (bridge_id) DO NOTHING
                """,
                br_rows,
            )
        _backfill_wards_and_nbhds(conn, "civic_bridges", include_nbhd=True)
        _upsert_dataset(
            conn,
            dataset_id="toronto-bridges",
            provider="City of Toronto Open Data",
            title="Bridges, Elevated Roadways & Culverts",
            source_url=br_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=br_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(br_rows)} structures (includes official inspection condition)",
        )
    out["bridges"] = len(br_rows)

    # 5d. Capital Budget 10-Year Approved Plan (2026–2035)
    cap_res = _pick_resource(_ckan_package_resources("budget-capital-budget-plan-by-ward-10-yr-approved"), fmt="XLSX", name_contains="2026-2035")
    cap_rows = []
    if cap_res:
        cap_path, cap_sha = _download_cached("toronto-capital-budget", "capital-2026-2035.xlsx", cap_res["url"])
        wb = openpyxl.load_workbook(cap_path, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip() for h in (next(it, None) or [])]
        year_cols = [(i, int(h)) for i, h in enumerate(header) if h.isdigit() and 2020 <= int(h) <= 2040]
        prog_agg: dict[tuple[str, str, int], float] = defaultdict(float)
        for vals in it:
            if not vals or not vals[0]:
                continue
            prog = str(vals[0]).strip()
            proj = str(vals[1] or "Capital Program").strip()[:160]
            for col_idx, yr in year_cols:
                amt = _safe_float(vals[col_idx]) if col_idx < len(vals) else None
                if amt and amt != 0:
                    prog_agg[(prog, proj, yr)] += amt
        wb.close()
        cap_rows = [
            (prog, proj, None, "Citywide", "Approved 10-Yr Plan", yr, round(amt, 2))
            for (prog, proj, yr), amt in prog_agg.items()
        ]
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_capital_budget")
            cur.executemany(
                """
                INSERT INTO civic_capital_budget (
                    program_name, project_name, ward_number, ward_label, category, budget_year, amount_thousands_cad
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                cap_rows,
            )
        _upsert_dataset(
            conn,
            dataset_id="toronto-capital-budget",
            provider="City of Toronto Open Data",
            title="Approved 10-Year Capital Budget & Plan (2026–2035)",
            source_url=cap_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=cap_sha,
            source_crs="non-spatial (citywide program lines)",
            quality_notes=f"{len(cap_rows)} program-project-year lines (CAD $ thousands; no ward splits published in 2026-2035 sheet)",
        )
    conn.commit()
    out["capital_budget_rows"] = len(cap_rows)
    log.info("Infrastructure loaded: %s", out)
    return out


# ---------------------------------------------------------------------------
# 6. HOSPITALS & HEALTH (Ontario MOHSERLO + General Hospitals + Ambulance + EMS Metrics)
# ---------------------------------------------------------------------------
def _classify_health_type(service_type: str) -> str:
    st = (service_type or "").lower()
    if "hospital" in st:
        return "hospital"
    if "long-term care" in st or "long term care" in st:
        return "ltc"
    if "community health" in st or "mental health" in st or "public health" in st:
        return "community_health"
    if "ambulance" in st:
        return "ambulance_station"
    if "clinic" in st or "centre" in st or "center" in st:
        return "clinic"
    return "other"


def ingest_hospitals(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    fac_rows: list[tuple[Any, ...]] = []

    # 6a. Ontario General Hospitals CSV (for hospital group enrichment)
    hosp_path, hosp_sha = _download_cached("ontario-general-hospitals", "general-hospitals-en.csv", ONTARIO_HOSPITALS_CSV)
    hosp_groups: dict[str, str] = {}
    with hosp_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
        for row in csv.DictReader(fh):
            city = str(row.get("City") or "").strip().lower()
            if "toronto" not in city and "north york" not in city and "scarborough" not in city and "etobicoke" not in city:
                continue
            site = str(row.get("Hospital Site") or "").strip()
            corp = str(row.get("Corporation") or "").strip()
            grp = str(row.get("Group") or "").strip()
            if site:
                hosp_groups[site.lower()] = grp
            if corp:
                hosp_groups[corp.lower()] = grp
    _upsert_dataset(
        conn,
        dataset_id="ontario-general-hospitals",
        provider="Ontario Data Catalogue / Ministry of Health",
        title="Ontario General Hospital Locations & Classifications",
        source_url=ONTARIO_HOSPITALS_CSV,
        license_name="Open Government Licence – Ontario",
        content_sha256=hosp_sha,
        source_crs="non-spatial (joined to MOHSERLO)",
        quality_notes=f"{len(hosp_groups)} Toronto hospital group lookups indexed",
    )

    # 6b. MOHSERLO Toronto ArcGIS GeoJSON (paginated)
    moh_features: list[dict[str, Any]] = []
    offset = 0
    while True:
        resp = httpx.get(
            MOHSERLO_QUERY_URL,
            params={
                "where": "UPPER(COMMUNITY)='TORONTO'",
                "outFields": "*",
                "resultOffset": offset,
                "resultRecordCount": 1000,
                "f": "geojson",
            },
            timeout=30.0,
            headers=HTTP_HEADERS,
        )
        resp.raise_for_status()
        payload = resp.json()
        batch = payload.get("features") or []
        moh_features.extend(batch)
        if not batch or len(batch) < 1000:
            break
        offset += len(batch)

    moh_dir = CACHE_DIR / "ontario-mohserlo"
    moh_dir.mkdir(parents=True, exist_ok=True)
    moh_file = moh_dir / "mohserlo-toronto.geojson"
    moh_bytes = json.dumps({"type": "FeatureCollection", "features": moh_features}).encode("utf-8")
    moh_file.write_bytes(moh_bytes)
    moh_sha = hashlib.sha256(moh_bytes).hexdigest()

    for feat in moh_features:
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates")
        if geom.get("type") != "Point" or not coords or len(coords) < 2:
            continue
        lon, lat = float(coords[0]), float(coords[1])
        if not (-80.0 < lon < -78.8 and 43.5 < lat < 43.9):
            continue
        p = feat.get("properties") or {}
        name = str(p.get("ENGLISH_NAME") or p.get("ENGLISH_NAME_ALT") or "Health Facility").strip()
        stype = str(p.get("SERVICE_TYPE") or "").strip()
        ftype = _classify_health_type(stype)
        mid = str(p.get("MOH_SERVICE_PROVIDER_IDENT") or p.get("OGF_ID") or feat.get("id"))
        addr = str(p.get("ADDRESS_LINE_1") or "").strip() or None
        grp = hosp_groups.get(name.lower())
        if not grp and ftype == "hospital":
            for k, v in hosp_groups.items():
                if k in name.lower() or name.lower() in k:
                    grp = v
                    break
        fac_rows.append((f"moh:{mid}", "mohserlo", ftype, name[:180], addr, grp or stype[:80] or None, None, None, lon, lat, lon, lat))

    _upsert_dataset(
        conn,
        dataset_id="ontario-mohserlo",
        provider="Ontario GeoHub / Ministry of Health",
        title="Ministry of Health Service Provider Locations (MOHSERLO) — Toronto",
        source_url=MOHSERLO_QUERY_URL,
        license_name="Open Government Licence – Ontario",
        content_sha256=moh_sha,
        source_crs="EPSG:4326",
        quality_notes=f"{len(moh_features)} official Toronto health service providers",
    )

    # 6c. Toronto Ambulance Station Locations
    amb_res = _pick_resource(_ckan_package_resources("ambulance-station-locations"), fmt="GEOJSON", name_contains="4326")
    amb_count = 0
    if amb_res:
        amb_path, amb_sha = _download_cached("toronto-ambulance-stations", "ambulance-4326.geojson", amb_res["url"])
        amb_data = json.loads(amb_path.read_text(encoding="utf-8"))
        for idx, feat in enumerate(amb_data.get("features") or [], start=1):
            geom = feat.get("geometry") or {}
            coords = geom.get("coordinates")
            if geom.get("type") == "MultiPoint" and coords:
                coords = coords[0]
            if not coords or len(coords) < 2:
                continue
            lon, lat = float(coords[0]), float(coords[1])
            p = feat.get("properties") or {}
            aid = str(p.get("OBJECTID") or p.get("_id") or idx)
            name = str(p.get("EMS_STATION_NAME") or p.get("NAME") or f"EMS Station {p.get('EMS_NUMBER', aid)}").strip()
            addr = str(p.get("ADDRESS_FULL") or p.get("ADDRESS") or "").strip() or None
            fac_rows.append((f"ems:{aid}", "toronto_ambulance", "ambulance_station", name[:180], addr, "Paramedic Services", None, None, lon, lat, lon, lat))
            amb_count += 1
        _upsert_dataset(
            conn,
            dataset_id="toronto-ambulance-stations",
            provider="City of Toronto Open Data",
            title="Toronto Paramedic Services Ambulance Station Locations",
            source_url=amb_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=amb_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{amb_count} ambulance stations",
        )

    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_health_facilities")
        cur.executemany(
            """
            INSERT INTO civic_health_facilities (
                facility_id, source, facility_type, name, address, hospital_group,
                ward_number, neighbourhood_name, lon, lat, geom_2952
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
            ON CONFLICT (facility_id) DO NOTHING
            """,
            fac_rows,
        )
    _backfill_wards_and_nbhds(conn, "civic_health_facilities")
    out["health_facilities"] = len(fac_rows)
    out["ambulance_stations"] = amb_count

    # 6d. EMS Response Time Standard + Pre-Hospital Care Performance Metrics
    ems_rows: list[tuple[Any, ...]] = []
    rt_res = _pick_resource(_ckan_package_resources("land-ambulance-response-time-standard"), fmt="XLSX", name_contains="Response Time")
    if rt_res:
        rt_path, rt_sha = _download_cached("toronto-ems-response-time", "response-time-2014-2025.xlsx", rt_res["url"])
        wb = openpyxl.load_workbook(rt_path, read_only=True, data_only=True)
        for sn in wb.sheetnames:
            ws = wb[sn]
            it = ws.iter_rows(values_only=True)
            hdr = [str(h or "").strip() for h in (next(it, None) or [])]
            for vals in it:
                d = dict(zip(hdr, vals))
                yr = _safe_int(d.get("Response Time Standard Year"), 0)
                cat = str(d.get("Patient Category") or "").strip()
                perf = _safe_float(d.get("Performance in Percentage"))
                target = _safe_float(d.get("Plan in Percentage"))
                mins = _safe_float(d.get("Plan in Minutes"))
                if not yr or not cat or perf is None:
                    continue
                perf_pct = round(perf * 100.0, 2) if perf <= 1.01 else round(perf, 2)
                target_pct = round(target * 100.0, 2) if (target is not None and target <= 1.01) else target
                label = f"{cat} ({int(mins)} min)" if mins else cat
                ems_rows.append(("response_time_standard", yr, sn, label, perf_pct, target_pct, "%"))
        wb.close()
        _upsert_dataset(
            conn,
            dataset_id="toronto-ems-response-time",
            provider="City of Toronto Open Data",
            title="Land Ambulance Response Time Standard (2013–2025)",
            source_url=rt_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=rt_sha,
            source_crs="non-spatial",
            quality_notes="Official Ontario Ministry of Health response-time compliance percentages",
        )

    ph_res = _pick_resource(_ckan_package_resources("pre-hospital-emergency-care-performance-metrics"), fmt="XLSX", name_contains="performance metrics")
    if ph_res:
        ph_path, ph_sha = _download_cached("toronto-prehospital-metrics", "prehospital-2014-2025.xlsx", ph_res["url"])
        wb = openpyxl.load_workbook(ph_path, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        it = ws.iter_rows(values_only=True)
        hdr = [str(h or "").strip() for h in (next(it, None) or [])]
        for vals in it:
            d = dict(zip(hdr, vals))
            mname = str(d.get("Pre-Hospital Emergency Care Type") or "").strip()
            yr = _safe_int(d.get("Year"), 0)
            val = _safe_float(d.get("Actual"))
            unit = str(d.get("Unit of Measure") or "").strip()
            if not mname or not yr or val is None:
                continue
            ems_rows.append(("prehospital_care", yr, "Pre-Hospital Care", mname[:160], val, None, unit[:40]))
        wb.close()
        _upsert_dataset(
            conn,
            dataset_id="toronto-prehospital-metrics",
            provider="City of Toronto Open Data",
            title="Pre-Hospital Emergency Care Performance Metrics (2014–2025)",
            source_url=ph_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=ph_sha,
            source_crs="non-spatial",
            quality_notes="Annual emergency call volume, transports, and cardiac/life-threatening metrics",
        )

    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE civic_ems_performance")
        cur.executemany(
            """
            INSERT INTO civic_ems_performance (
                metric_source, year, category, metric_name, metric_value, target_value, unit
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            """,
            ems_rows,
        )
    conn.commit()
    out["ems_performance_rows"] = len(ems_rows)
    try:
        out["er_wait_times"] = sync_ontario_er_wait_times()
    except Exception as exc:  # noqa: BLE001
        log.warning("Ontario Health ER wait-times sync warning: %s", exc)
    log.info("Hospitals & EMS loaded: %s", out)
    return out


# ---------------------------------------------------------------------------
# 7. PARKS & GREEN SPACE (Green Spaces Polygons, Parks & Rec Facilities, Street Trees)
# ---------------------------------------------------------------------------
def ingest_parks(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}

    # 7a. Green Spaces Polygons
    gs_res = _pick_resource(_ckan_package_resources("green-spaces"), fmt="GEOJSON", name_contains="4326")
    gs_rows = []
    if gs_res:
        gs_path, gs_sha = _download_cached("toronto-green-spaces", "green-spaces-4326.geojson", gs_res["url"])
        gs_data = json.loads(gs_path.read_text(encoding="utf-8"))
        for idx, feat in enumerate(gs_data.get("features") or [], start=1):
            geom = feat.get("geometry")
            if not geom:
                continue
            try:
                wkt_2952, _wkt_4326, area_km2, clon, clat = _normalize_ward_multipolygon(geom)
            except Exception:
                continue
            p = feat.get("properties") or {}
            sid = str(p.get("AREA_ID") or p.get("_id") or idx).strip()
            name = str(p.get("AREA_NAME") or p.get("AREA_SHORT_CODE") or "Green Space").strip()[:160]
            aclass = str(p.get("AREA_CLASS") or p.get("AREA_DESC") or "Park").strip()[:80]
            gs_rows.append((f"gs:{sid}:{idx}", name, aclass, None, None, area_km2 * 1_000_000.0, clon, clat, wkt_2952))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_green_spaces")
            cur.executemany(
                """
                INSERT INTO civic_green_spaces (
                    space_id, area_name, area_class, ward_number, neighbourhood_name,
                    area_m2, centroid_lon, centroid_lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,ST_Multi(ST_MakeValid(ST_GeomFromText(%s, 2952))))
                ON CONFLICT (space_id) DO NOTHING
                """,
                gs_rows,
            )
        # Assign ward by largest overlap centroid for speed and determinism
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE civic_green_spaces g
                SET ward_number = w.ward_number
                FROM toronto_wards w
                WHERE g.ward_number IS NULL
                  AND ST_Intersects(ST_PointOnSurface(g.geom_2952), w.geom_2952)
                """
            )
            cur.execute(
                """
                UPDATE civic_green_spaces g
                SET neighbourhood_name = n.area_name
                FROM toronto_neighbourhoods n
                WHERE g.neighbourhood_name IS NULL
                  AND ST_Intersects(ST_PointOnSurface(g.geom_2952), n.geom_2952)
                """
            )
        _upsert_dataset(
            conn,
            dataset_id="toronto-green-spaces",
            provider="City of Toronto Open Data",
            title="Green Spaces Polygons",
            source_url=gs_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=gs_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(gs_rows)} green space polygons",
        )
    out["green_spaces"] = len(gs_rows)

    # 7b. Parks & Recreation Facilities
    pf_res = _pick_resource(_ckan_package_resources("parks-and-recreation-facilities"), fmt="CSV", name_contains="4326")
    pf_rows = []
    if pf_res:
        pf_path, pf_sha = _download_cached("toronto-park-facilities", "park-facilities-4326.csv", pf_res["url"])
        with pf_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for idx, row in enumerate(csv.DictReader(fh), start=1):
                pt = _parse_point_from_geojson_str(row.get("geometry"))
                if not pt:
                    continue
                fid = str(row.get("ASSET_ID") or row.get("LOCATIONID") or idx).strip()
                pf_rows.append((
                    f"pf:{fid}:{idx}",
                    str(row.get("ASSET_NAME") or "Park Facility").strip()[:160],
                    str(row.get("TYPE") or "Park").strip()[:80],
                    str(row.get("AMENITIES") or "").strip()[:500] or None,
                    None,
                    None,
                    str(row.get("ADDRESS") or "").strip()[:160] or None,
                    pt[0], pt[1], pt[0], pt[1],
                ))
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_park_facilities")
            cur.executemany(
                """
                INSERT INTO civic_park_facilities (
                    facility_id, asset_name, facility_type, amenities, ward_number, neighbourhood_name,
                    address, lon, lat, geom_2952
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952))
                ON CONFLICT (facility_id) DO NOTHING
                """,
                pf_rows,
            )
        _backfill_wards_and_nbhds(conn, "civic_park_facilities")
        _upsert_dataset(
            conn,
            dataset_id="toronto-park-facilities",
            provider="City of Toronto Open Data",
            title="Parks and Recreation Facilities",
            source_url=pf_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=pf_sha,
            source_crs="EPSG:4326",
            quality_notes=f"{len(pf_rows)} facilities & amenities",
        )
    out["park_facilities"] = len(pf_rows)

    # 7c. Street Tree Data (streamed compact CSV without geometry blob -> exact ward/species summary)
    tr_res = _pick_resource(_ckan_package_resources("street-tree-data"), fmt="CSV", name_contains="Current Street Tree Data.csv")
    tree_summary_rows = []
    if tr_res:
        tr_path, tr_sha = _download_cached("toronto-street-trees", "current-street-trees.csv", tr_res["url"], timeout_s=180.0)
        tree_agg: dict[tuple[int, str], list[Any]] = {}
        total_trees = 0
        with tr_path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            for row in csv.DictReader(fh):
                wnum = _parse_ward_number(row.get("WARD")) or 0
                common = str(row.get("SPECIES_COMMON_NAME") or "Unknown").strip()[:120] or "Unknown"
                code = str(row.get("SPECIES_CODE") or "").strip()[:32]
                dbh = _safe_float(row.get("TREE_SIZE_DBH"))
                total_trees += 1
                key = (wnum, common)
                if key not in tree_agg:
                    tree_agg[key] = [code, 1, dbh if (dbh and dbh > 0) else 0.0, 1 if (dbh and dbh > 0) else 0]
                else:
                    rec = tree_agg[key]
                    rec[1] += 1
                    if dbh and dbh > 0:
                        rec[2] += dbh
                        rec[3] += 1
        tree_summary_rows = [
            (wnum, common, v[0], v[1], round(v[2] / v[3], 2) if v[3] > 0 else None)
            for (wnum, common), v in tree_agg.items()
        ]
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_street_trees_ward_summary")
            cur.executemany(
                """
                INSERT INTO civic_street_trees_ward_summary (
                    ward_number, common_name, botanical_name, tree_count, avg_dbh_cm
                )
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (ward_number, common_name) DO UPDATE SET
                    tree_count = EXCLUDED.tree_count,
                    avg_dbh_cm = EXCLUDED.avg_dbh_cm
                """,
                tree_summary_rows,
            )
        _upsert_dataset(
            conn,
            dataset_id="toronto-street-trees",
            provider="City of Toronto Open Data",
            title="Current Street Tree Inventory (Ward-Species Summary)",
            source_url=tr_res["url"],
            license_name="Open Government Licence – Toronto",
            content_sha256=tr_sha,
            source_crs="non-spatial (Ward-keyed)",
            quality_notes=f"{total_trees:,} street trees aggregated across {len(tree_summary_rows):,} ward-species cells",
        )
        out["street_trees_total"] = total_trees
    conn.commit()
    out["street_tree_summary_rows"] = len(tree_summary_rows)
    log.info("Parks loaded: %s", out)
    return out


def run_civic_dashboard_ingest(
    pillars: list[str] | None = None,
    dsn: str | None = None,
    *,
    refresh_cache: bool = False,
) -> dict[str, Any]:
    global _REFRESH_CACHE
    _REFRESH_CACHE = refresh_cache
    t0 = time.perf_counter()
    apply_schema(dsn)
    selected = set(p.strip().lower() for p in (pillars or ["all"]))
    run_all = "all" in selected

    run_id = f"civic-dash-{uuid.uuid4().hex[:10]}"
    results: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO open_data_sync_runs (run_id, mode) VALUES (%s, %s)",
                (run_id, "civic_dashboard"),
            )
        conn.commit()

        if run_all or "wards" in selected:
            results["wards"] = ingest_wards(conn)
        if run_all or "roads" in selected:
            results["roads"] = ingest_roads(conn)
        if run_all or "transit" in selected:
            results["transit"] = ingest_transit(conn)
        if run_all or "waste" in selected:
            results["waste"] = ingest_waste(conn)
        if run_all or "infra" in selected:
            results["infra"] = ingest_infra(conn)
        if run_all or "hospitals" in selected:
            results["hospitals"] = ingest_hospitals(conn)
        if run_all or "parks" in selected:
            results["parks"] = ingest_parks(conn)

        elapsed = round(time.perf_counter() - t0, 2)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE open_data_sync_runs
                SET finished_at = NOW(),
                    datasets_updated = %s,
                    summary_json = %s
                WHERE run_id = %s
                """,
                (Jsonb(list(results.keys())), Jsonb({"elapsed_s": elapsed, "results": results}), run_id),
            )
        conn.commit()

    return {"run_id": run_id, "elapsed_s": elapsed, "results": results}


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest official datasets for Toronto Civic Operations Dashboard")
    parser.add_argument(
        "--pillars",
        default="all",
        help="Comma-separated list: all,wards,roads,transit,waste,infra,hospitals,parks",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Force re-download of portal files instead of reusing cached files",
    )
    args = parser.parse_args()
    pillars = [x.strip() for x in args.pillars.split(",") if x.strip()]
    summary = run_civic_dashboard_ingest(pillars, refresh_cache=args.refresh)
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
