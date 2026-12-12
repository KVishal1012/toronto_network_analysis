"""Toronto Property Boundaries (~498,000 Cadastral Parcels) Ingestor.

Downloads the official City of Toronto Open Data Property Boundaries WGS84
shapefile archive, computes exact EPSG:2952 parcel area, perimeter, and
oriented frontage/depth dimensions in PostGIS, and records SHA-256 dataset
provenance.

Usage:
    .venv-world/bin/python -m world_engine.ingest.load_property_boundaries
    .venv-world/bin/python -m world_engine.ingest.load_property_boundaries --force-download

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import httpx
import shapefile
from pyproj import CRS
from shapely.geometry import shape

from world_engine.db import get_connection

CKAN_BASE = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"
DEFAULT_PARCEL_ZIP = Path("data/world-source/property_bnds_gcc_wgs84.zip")

_PARCEL_DDL = """
CREATE TABLE IF NOT EXISTS property_parcels (
    parcel_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    feature_type TEXT,
    stated_area_raw TEXT,
    area_m2 NUMERIC(14,2),
    perimeter_m NUMERIC(12,2),
    est_frontage_m NUMERIC(10,2),
    est_depth_m NUMERIC(10,2),
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_property_parcels_geom ON property_parcels USING GIST (geom_2952);
"""


def ensure_property_parcels_table(conn: Any) -> None:
    """Create property_parcels table & spatial index idempotently."""
    with conn.cursor() as cur:
        cur.execute(_PARCEL_DDL)
    conn.commit()


def _resolve_property_boundaries_url(timeout_s: float = 30.0) -> str:
    resp = httpx.get(f"{CKAN_BASE}/package_show?id=property-boundaries", timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    res = next(
        (
            r
            for r in resources
            if "shapefile" in str(r.get("name") or "").lower()
            and "wgs84" in str(r.get("name") or "").lower()
            and str(r.get("url") or "").lower().endswith(".zip")
        ),
        None,
    )
    if not res:
        res = next(
            (r for r in resources if "4326.zip" in str(r.get("name") or "").lower()),
            None,
        )
    if not res or not res.get("url"):
        raise RuntimeError("No Property Boundaries WGS84 shapefile ZIP resource found on Toronto CKAN.")
    return str(res["url"])


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def sync_property_boundaries_from_ckan(
    dsn: str | None = None,
    *,
    cache_path: Path = DEFAULT_PARCEL_ZIP,
    force_download: bool = False,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    """Download/load all City of Toronto property parcels into PostGIS."""
    source_url = _resolve_property_boundaries_url(timeout_s=30.0)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if force_download or not cache_path.exists() or cache_path.stat().st_size < 1_000_000:
        tmp_path = cache_path.with_suffix(".zip.part")
        with httpx.stream("GET", source_url, timeout=timeout_s, follow_redirects=True) as stream:
            stream.raise_for_status()
            with tmp_path.open("wb") as out_f:
                for chunk in stream.iter_bytes(chunk_size=1024 * 256):
                    out_f.write(chunk)
        tmp_path.replace(cache_path)

    digest = _sha256_file(cache_path)

    with get_connection(dsn) as conn:
        ensure_property_parcels_table(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    content_sha256, source_crs, retrieved_at, quality_notes
                )
                VALUES (
                    'toronto-property-boundaries',
                    'City of Toronto Open Data',
                    'Property Boundaries (Cadastral Parcels)',
                    %s,
                    'Open Government Licence - Toronto',
                    %s,
                    'EPSG:4326',
                    NOW(),
                    'Official City of Toronto cadastral parcel polygons ingested with metric area/perimeter/frontage.'
                )
                ON CONFLICT (dataset_id) DO UPDATE SET
                    source_url = EXCLUDED.source_url,
                    content_sha256 = EXCLUDED.content_sha256,
                    retrieved_at = NOW(),
                    quality_notes = EXCLUDED.quality_notes
                """,
                (source_url, digest),
            )
        conn.commit()

        loaded_stage = 0
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_dir = Path(tmpdir)
            with zipfile.ZipFile(cache_path, "r") as zf:
                zf.extractall(tmp_dir)
            shp_file = next(tmp_dir.rglob("*.shp"))
            prj_file = next(tmp_dir.rglob("*.prj"), None)
            src_srid = 4326
            if prj_file:
                try:
                    crs_obj = CRS.from_wkt(prj_file.read_text(encoding="utf-8", errors="ignore"))
                    detected_epsg = crs_obj.to_epsg()
                    if detected_epsg:
                        src_srid = int(detected_epsg)
                    elif "Mercator" in (crs_obj.name or ""):
                        src_srid = 3857
                except Exception:
                    pass
            sf = shapefile.Reader(str(shp_file))

            seen_ids: set[str] = set()
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE datasets SET source_crs = %s WHERE dataset_id = 'toronto-property-boundaries'",
                    (f"EPSG:{src_srid}",),
                )
                cur.execute(
                    """
                    CREATE TEMP TABLE _parcels_stage (
                        parcel_id TEXT,
                        feature_type TEXT,
                        stated_area_raw TEXT,
                        wkb_hex TEXT
                    ) ON COMMIT DROP
                    """
                )
                with cur.copy(
                    "COPY _parcels_stage (parcel_id, feature_type, stated_area_raw, wkb_hex) FROM STDIN"
                ) as copy:
                    for idx, sr in enumerate(sf.iterShapeRecords()):
                        if sr.shape.shapeTypeName not in ("POLYGON", "POLYGONZ", "POLYGONM"):
                            continue
                        if idx == 0 and src_srid == 4326 and sr.shape.points:
                            x0 = abs(float(sr.shape.points[0][0]))
                            if x0 > 1_000_000:
                                src_srid = 3857
                            elif x0 > 100_000:
                                src_srid = 2952
                        props = sr.record.as_dict()
                        raw_pid = props.get("PARCELID") or props.get("OBJECTID") or idx
                        if isinstance(raw_pid, float) and raw_pid.is_integer():
                            raw_pid = int(raw_pid)
                        pid = f"pb-{raw_pid}"
                        if pid in seen_ids:
                            pid = f"pb-{raw_pid}-{idx}"
                        seen_ids.add(pid)
                        try:
                            g = shape(sr.shape.__geo_interface__)
                            if g.is_empty:
                                continue
                            wkb_hex = g.wkb.hex()
                        except Exception:
                            continue
                        ftype = str(props.get("F_TYPE") or props.get("FEATURE_TYPE") or props.get("FEATURE_TY") or "").strip() or None
                        stated = str(props.get("STATEDAREA") or props.get("STATED_ARE") or "").strip() or None
                        copy.write_row((pid, ftype, stated, wkb_hex))
                        loaded_stage += 1

                cur.execute("TRUNCATE property_parcels")
                cur.execute(
                    """
                    INSERT INTO property_parcels (
                        parcel_id, dataset_id, feature_type, stated_area_raw,
                        area_m2, perimeter_m, est_frontage_m, est_depth_m, geom_2952
                    )
                    SELECT
                        s.parcel_id,
                        'toronto-property-boundaries',
                        s.feature_type,
                        s.stated_area_raw,
                        ROUND(ST_Area(g.geom)::numeric, 2),
                        ROUND(ST_Perimeter(g.geom)::numeric, 2),
                        CASE
                            WHEN ST_GeometryType(env.e) = 'ST_Polygon' AND ST_NPoints(ST_ExteriorRing(env.e)) >= 4 THEN
                                ROUND(LEAST(
                                    ST_Distance(ST_PointN(ST_ExteriorRing(env.e), 1), ST_PointN(ST_ExteriorRing(env.e), 2)),
                                    ST_Distance(ST_PointN(ST_ExteriorRing(env.e), 2), ST_PointN(ST_ExteriorRing(env.e), 3))
                                )::numeric, 2)
                            ELSE NULL
                        END,
                        CASE
                            WHEN ST_GeometryType(env.e) = 'ST_Polygon' AND ST_NPoints(ST_ExteriorRing(env.e)) >= 4 THEN
                                ROUND(GREATEST(
                                    ST_Distance(ST_PointN(ST_ExteriorRing(env.e), 1), ST_PointN(ST_ExteriorRing(env.e), 2)),
                                    ST_Distance(ST_PointN(ST_ExteriorRing(env.e), 2), ST_PointN(ST_ExteriorRing(env.e), 3))
                                )::numeric, 2)
                            ELSE NULL
                        END,
                        g.geom
                    FROM _parcels_stage s
                    CROSS JOIN LATERAL (
                        SELECT ST_Multi(
                            ST_CollectionExtract(
                                ST_MakeValid(
                                    ST_Transform(ST_SetSRID(ST_GeomFromWKB(decode(s.wkb_hex, 'hex')), %s), 2952)
                                ),
                                3
                            )
                        ) AS geom
                    ) g
                    CROSS JOIN LATERAL (
                        SELECT ST_OrientedEnvelope(g.geom) AS e
                    ) env
                    WHERE NOT ST_IsEmpty(g.geom) AND ST_Area(g.geom) > 1.0
                    ON CONFLICT (parcel_id) DO NOTHING
                    """,
                    (src_srid,),
                )
                cur.execute("SELECT COUNT(*)::int AS cnt FROM property_parcels")
                final_cnt = int(cur.fetchone()["cnt"])
            conn.commit()

        with conn.cursor() as cur:
            cur.execute("ANALYZE property_parcels")
        conn.commit()

    return {
        "dataset": "property_parcels",
        "status": "synced",
        "staged": loaded_stage,
        "rows": final_cnt,
        "sha256_prefix": digest[:16],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest City of Toronto Property Boundaries (~498k parcels) into PostGIS.")
    parser.add_argument("--force-download", action="store_true", help="Re-download shapefile archive even if cached locally.")
    args = parser.parse_args()
    result = sync_property_boundaries_from_ckan(force_download=args.force_download)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
