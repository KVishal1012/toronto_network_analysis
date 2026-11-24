"""Acquire and ingest historical City of Toronto 3D Massing archives (e.g. 2018)
into PostGIS (EPSG:2952) for Phase 3 Rewind & Replay and CSA Z662 Encroachment Diffs.

Reads the embedded .prj WKT directly from the ZIP archive (never trusting the
_WGS84 filename, as Toronto 3D Massing archives frequently use EPSG:3857 or MTM).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import io
import json
import logging
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import shapefile  # pyshp
from pyproj import CRS, Transformer
from shapely.geometry import MultiPolygon, Polygon, box, shape
from shapely.ops import transform

from world_engine.config import (
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    DISPLAY_SRID,
    METRIC_SRID,
    WORLD_SOURCE_DIR,
    YONGE_EGLINTON_PILOT,
)
from world_engine.db import get_connection
from world_engine.ingest.acquire import download_verified

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def _find_shapefile_vintage_in_manifest(acq: dict[str, Any], year: int) -> dict[str, Any]:
    target_sub = f"3dmassingshapefile_{year}"
    for item in acq.get("massing_catalogue_vintages", []):
        name_l = str(item.get("name", "")).lower()
        if target_sub in name_l and name_l.endswith(".zip"):
            return item
    raise ValueError(f"Could not find 3D Massing Shapefile for year {year} in acquisition.json")


def _detect_height_field(field_names: list[str]) -> str | None:
    upper_map = {f.upper(): f for f in field_names}
    for candidate in ("AVG_HEIGHT", "MAX_HEIGHT", "HEIGHT", "BLDG_HT", "ROOF_HT", "Z_MAX"):
        if candidate in upper_map:
            return upper_map[candidate]
    for up, orig in upper_map.items():
        if "HEIGHT" in up and "MSL" not in up and "SRC" not in up and "SOU" not in up:
            return orig
    return None


def _detect_source_field(field_names: list[str], candidates: tuple[str, ...]) -> str | None:
    upper_map = {f.upper(): f for f in field_names}
    for c in candidates:
        if c in upper_map:
            return upper_map[c]
    return None


def ingest_historical_massing_year(
    year: int = 2018,
    baseline_snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Download (if not cached) and load a historical Toronto 3D Massing shapefile into PostGIS."""
    acq_path = WORLD_SOURCE_DIR / "acquisition.json"
    if not acq_path.exists():
        raise FileNotFoundError(f"Missing {acq_path}; run world_engine.ingest.acquire first.")
    acq = json.loads(acq_path.read_text(encoding="utf-8"))
    vintage_entry = _find_shapefile_vintage_in_manifest(acq, year)

    url = vintage_entry["url"]
    cache_marker = WORLD_SOURCE_DIR / f"massing-{year}-receipt.json"
    if cache_marker.exists():
        receipt = json.loads(cache_marker.read_text(encoding="utf-8"))
        zip_path = Path(receipt["local_path"])
        zip_sha256 = receipt["content_sha256"]
        if not zip_path.exists():
            zip_path, zip_sha256 = download_verified(url, WORLD_SOURCE_DIR)
    else:
        logging.info("Downloading historical 3D Massing (%d) from %s ...", year, url)
        zip_path, zip_sha256 = download_verified(url, WORLD_SOURCE_DIR)
        receipt = {
            "year": year,
            "resource_id": vintage_entry.get("id"),
            "name": vintage_entry.get("name"),
            "url": url,
            "last_modified": vintage_entry.get("last_modified"),
            "content_sha256": zip_sha256,
            "licence_evidence_sha256": acq.get("massing_catalogue_licence_sha256"),
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "local_path": str(zip_path),
        }
        cache_marker.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    # Inspect ZIP members and read .prj WKT directly
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        shp_name = next((n for n in names if n.lower().endswith(".shp") and not n.startswith("__MACOSX")), None)
        dbf_name = next((n for n in names if n.lower().endswith(".dbf") and not n.startswith("__MACOSX")), None)
        shx_name = next((n for n in names if n.lower().endswith(".shx") and not n.startswith("__MACOSX")), None)
        prj_name = next((n for n in names if n.lower().endswith(".prj") and not n.startswith("__MACOSX")), None)
        if not shp_name or not dbf_name or not prj_name:
            raise RuntimeError(f"Incomplete shapefile archive {zip_path}: members={names}")

        prj_wkt = zf.read(prj_name).decode("utf-8", errors="replace").strip()
        src_crs = CRS.from_wkt(prj_wkt)
        logging.info("Historical %d .prj resolved to CRS: %s", year, src_crs.to_authority() or src_crs.name)

        # Transform pilot bounding box from EPSG:4326 into src_crs for fast bbox pre-filtering,
        # and from src_crs into EPSG:2952 for authoritative storage.
        wgs84_to_src = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", src_crs, always_xy=True).transform
        src_to_metric = Transformer.from_crs(src_crs, f"EPSG:{METRIC_SRID}", always_xy=True).transform
        wgs84_to_metric = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform

        study_box_4326 = box(
            YONGE_EGLINTON_PILOT.west,
            YONGE_EGLINTON_PILOT.south,
            YONGE_EGLINTON_PILOT.east,
            YONGE_EGLINTON_PILOT.north,
        )
        study_box_src = transform(wgs84_to_src, study_box_4326)
        src_minx, src_miny, src_maxx, src_maxy = study_box_src.bounds
        study_box_2952 = transform(wgs84_to_metric, study_box_4326)

        shp_bytes = io.BytesIO(zf.read(shp_name))
        dbf_bytes = io.BytesIO(zf.read(dbf_name))
        shx_bytes = io.BytesIO(zf.read(shx_name)) if shx_name else None

        reader = shapefile.Reader(shp=shp_bytes, dbf=dbf_bytes, shx=shx_bytes)
        field_names = [f[0] for f in reader.fields[1:]]
        height_col = _detect_height_field(field_names)
        h_src_col = _detect_source_field(field_names, ("HEIGHT_SRC", "HEIGHT_SOU", "HT_SOURCE", "SOURCE"))
        b_src_col = _detect_source_field(field_names, ("BLDG_SRC", "BLDG_SOURC", "POLY_SRC"))
        id_col = _detect_source_field(field_names, ("BLDG_ID", "STRUCT_ID", "OBJECTID", "FID", "ID"))

        logging.info(
            "Historical %d fields=%s -> height_col=%s, h_src_col=%s, id_col=%s",
            year,
            field_names,
            height_col,
            h_src_col,
            id_col,
        )

        snapshot_id = f"yonge-eglinton-{year}-historical-v1"
        dataset_id = f"toronto-3d-massing-{year}"
        eff_date_str = str(vintage_entry.get("last_modified") or f"{year}-11-15")[:10]
        eff_date = date.fromisoformat(eff_date_str)

        scanned = accepted = rejected_geom = missing_height = four_plus = 0
        staged_rows: list[tuple[str, str, float | None, str | None, str | None, str, str]] = []

        for idx, shape_rec in enumerate(reader.iterShapeRecords()):
            scanned += 1
            s = shape_rec.shape
            if not s.bbox or len(s.bbox) < 4:
                continue
            bx0, by0, bx1, by1 = s.bbox[0], s.bbox[1], s.bbox[2], s.bbox[3]
            if bx1 < src_minx or bx0 > src_maxx or by1 < src_miny or by0 > src_maxy:
                continue

            try:
                geom_src = shape(s.__geo_interface__)
            except Exception:
                rejected_geom += 1
                continue
            if geom_src.is_empty or not geom_src.is_valid:
                rejected_geom += 1
                continue
            if not geom_src.intersects(study_box_src):
                continue

            geom_2952 = transform(src_to_metric, geom_src)
            if geom_2952.is_empty or not geom_2952.is_valid:
                rejected_geom += 1
                continue
            if isinstance(geom_2952, Polygon):
                mp = MultiPolygon([geom_2952])
            elif isinstance(geom_2952, MultiPolygon):
                mp = geom_2952
            else:
                rejected_geom += 1
                continue

            rec_dict = shape_rec.record.as_dict()
            raw_h = rec_dict.get(height_col) if height_col else None
            valid_h: float | None = None
            if raw_h is not None:
                try:
                    fh = float(raw_h)
                    if fh > 0 and fh < 1000:
                        valid_h = round(fh, 3)
                except (TypeError, ValueError):
                    valid_h = None

            if valid_h is None:
                missing_height += 1
                h_conf = "missing"
            else:
                h_conf = "measured_massing"
                if valid_h >= 12.0:
                    four_plus += 1

            src_id = str(rec_dict.get(id_col) if id_col and rec_dict.get(id_col) is not None else f"{year}-{idx}")
            feat_id = f"bldg-{year}:{idx}:{src_id}"
            h_src_val = str(rec_dict.get(h_src_col)).strip() if h_src_col and rec_dict.get(h_src_col) else None
            b_src_val = str(rec_dict.get(b_src_col)).strip() if b_src_col and rec_dict.get(b_src_col) else None

            staged_rows.append((feat_id, src_id, valid_h, h_src_val, b_src_val, h_conf, mp.wkt))
            accepted += 1

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    licence_evidence_sha256, content_sha256, source_crs,
                    vertical_datum, published_at, quality_notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NULL, %s, %s)
                ON CONFLICT (dataset_id) DO UPDATE SET
                    content_sha256 = EXCLUDED.content_sha256,
                    source_crs = EXCLUDED.source_crs,
                    quality_notes = EXCLUDED.quality_notes
                """,
                (
                    dataset_id,
                    "City of Toronto / City Planning",
                    f"Toronto 3D Massing · {year} Historical Snapshot",
                    url,
                    "Open Government Licence – Toronto; City Planning illustrative-use notice applies.",
                    acq.get("massing_catalogue_licence_sha256"),
                    zip_sha256,
                    str(src_crs.to_authority() or src_crs.name),
                    vintage_entry.get("last_modified"),
                    f"Historical {year} 3D Massing shapefile; height column={height_col}; fields={field_names}.",
                ),
            )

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
                    f"Yonge-Eglinton {year} Historical Snapshot",
                    eff_date,
                    YONGE_EGLINTON_PILOT.name,
                    study_box_2952.wkt,
                    f"Observed {year} 3D Massing snapshot (height field: {height_col}). Legacy pre-1995 synthetic pipeline alignments included for temporal Class Location comparison.",
                ),
            )

            # Clear prior buildings/pipelines in this historical snapshot for idempotency
            cur.execute("DELETE FROM integrity_anomalies WHERE snapshot_id = %s", (snapshot_id,))
            cur.execute("DELETE FROM pipeline_components WHERE snapshot_id = %s", (snapshot_id,))
            cur.execute("DELETE FROM pipeline_segments WHERE snapshot_id = %s", (snapshot_id,))
            cur.execute("DELETE FROM buildings_3d WHERE snapshot_id = %s", (snapshot_id,))
            cur.execute("DELETE FROM features WHERE snapshot_id = %s", (snapshot_id,))

            for feat_id, src_id, valid_h, h_src_val, b_src_val, h_conf, wkt_2952 in staged_rows:
                cur.execute(
                    """
                    INSERT INTO features (feature_id, snapshot_id, dataset_id, source_feature_id, feature_type, name, attributes, geom_2952)
                    VALUES (%s, %s, %s, %s, 'building', NULL, %s::jsonb, ST_GeomFromText(%s, 2952))
                    """,
                    (
                        feat_id,
                        snapshot_id,
                        dataset_id,
                        src_id,
                        json.dumps({"height_source": h_src_val, "building_source": b_src_val, "vintage": str(year)}),
                        wkt_2952,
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
                    (feat_id, snapshot_id, wkt_2952, valid_h, h_src_val, b_src_val, h_conf),
                )

            # Copy pre-existing (install_year <= year) synthetic demo pipeline segments into the historical snapshot
            # so historical CSA Z662 Class Location audits execute identically against historical buildings!
            cur.execute(
                """
                INSERT INTO pipeline_segments (
                    segment_id, snapshot_id, tenant_id, dataset_id, corridor_name,
                    data_classification, product_type, nominal_diameter_mm, maop_kpa,
                    wall_thickness_mm, material_grade, install_year, mean_depth_of_cover_m,
                    coupled_surface_edge_id, reported_class_location, geom_3d_2952
                )
                SELECT
                    segment_id, %s, tenant_id, dataset_id, corridor_name,
                    data_classification, product_type, nominal_diameter_mm, maop_kpa,
                    wall_thickness_mm, material_grade, install_year, mean_depth_of_cover_m,
                    NULL, reported_class_location, geom_3d_2952
                FROM pipeline_segments
                WHERE snapshot_id = %s AND tenant_id = %s AND COALESCE(install_year, 1980) <= %s
                """,
                (snapshot_id, baseline_snapshot_id, DEFAULT_TENANT_ID, year),
            )

        conn.commit()

    summary = {
        "snapshot_id": snapshot_id,
        "dataset_id": dataset_id,
        "year": year,
        "source_crs": str(src_crs.to_authority() or src_crs.name),
        "height_field": height_col,
        "dbf_fields": field_names,
        "citywide_shapes_scanned": scanned,
        "accepted_in_pilot": accepted,
        "rejected_invalid_geometry": rejected_geom,
        "missing_height_count": missing_height,
        "estimated_four_plus_storeys_count": four_plus,
        "content_sha256": zip_sha256,
    }
    out_qa = WORLD_SOURCE_DIR / f"qa-historical-{year}.json"
    out_qa.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logging.info("Loaded %d historical %d buildings (%d >= 12m)", accepted, year, four_plus)
    return summary


if __name__ == "__main__":
    ingest_historical_massing_year(2018)
