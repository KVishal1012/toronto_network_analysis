"""Enterprise BYON ("Bring Your Own Network") Upload & Tenant Isolation Engine.

Accepts confidential customer pipeline networks via GeoJSON (.geojson/.json) or
zipped Shapefile (.zip containing .shp/.dbf/.prj), validates CRS and pipe parameters,
enforces strict tenant_id logical isolation (blocking overwrites of 'public_demo'),
auto-couples segments to the nearest overlying Toronto Centreline street edge within
45m for Integrity Dig ripple simulations, and badges all records as
data_classification = 'customer_confidential' ('CUSTOMER ASSET LAYER').

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import date
from typing import Any

import shapefile  # pyshp
from pydantic import BaseModel
from pyproj import CRS, Transformer
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform

from world_engine.config import DEFAULT_SNAPSHOT_ID, DEFAULT_TENANT_ID, DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection

TENANT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024


class TenantSummaryItem(BaseModel):
    tenant_id: str
    data_classification: str
    segment_count: int
    anomaly_count: int


class ByonUploadResult(BaseModel):
    tenant_id: str
    snapshot_id: str
    dataset_id: str
    data_classification: str
    classification_badge: str
    uploaded_filename: str
    content_sha256: str
    segments_ingested: int
    anomalies_ingested: int
    auto_coupled_road_segments: int
    segment_ids: list[str]


def validate_enterprise_tenant_id(tenant_id: str) -> str:
    clean = tenant_id.strip().lower()
    if clean == DEFAULT_TENANT_ID:
        raise ValueError(f"Tenant '{DEFAULT_TENANT_ID}' is reserved for synthetic public demo data; choose an enterprise tenant_id.")
    if not TENANT_ID_RE.match(clean):
        raise ValueError("tenant_id must match ^[a-z0-9][a-z0-9_-]{1,39}$ (lowercase alphanumeric, hyphens, underscores).")
    return clean


def _pick_num(props: dict[str, Any], keys: tuple[str, ...], scale: float = 1.0) -> float | None:
    upper = {str(k).upper(): v for k, v in props.items()}
    for k in keys:
        val = upper.get(k.upper())
        if val is not None and val != "":
            try:
                f = float(val)
                if f > 0:
                    return f * scale
            except (TypeError, ValueError):
                continue
    return None


def _pick_str(props: dict[str, Any], keys: tuple[str, ...], default: str) -> str:
    upper = {str(k).upper(): v for k, v in props.items()}
    for k in keys:
        val = upper.get(k.upper())
        if val is not None and str(val).strip():
            return str(val).strip()
    return default


def _parse_features_from_upload(filename: str, raw_bytes: bytes) -> tuple[list[tuple[Any, dict[str, Any]]], CRS]:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Upload exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")

    fname_l = filename.lower()
    if fname_l.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > MAX_UNZIPPED_BYTES:
                raise ValueError("Archive uncompressed size exceeds 50 MB safety limit.")
            for info in zf.infolist():
                if ".." in info.filename or info.filename.startswith("/"):
                    raise ValueError("Unsafe path detected in ZIP archive.")

            names = [n for n in zf.namelist() if not n.startswith("__MACOSX")]
            shp_name = next((n for n in names if n.lower().endswith(".shp")), None)
            dbf_name = next((n for n in names if n.lower().endswith(".dbf")), None)
            shx_name = next((n for n in names if n.lower().endswith(".shx")), None)
            prj_name = next((n for n in names if n.lower().endswith(".prj")), None)
            if not shp_name or not dbf_name:
                raise ValueError("Shapefile .zip must contain at least .shp and .dbf files.")

            src_crs = (
                CRS.from_wkt(zf.read(prj_name).decode("utf-8", errors="replace").strip())
                if prj_name
                else CRS.from_epsg(DISPLAY_SRID)
            )
            reader = shapefile.Reader(
                shp=io.BytesIO(zf.read(shp_name)),
                dbf=io.BytesIO(zf.read(dbf_name)),
                shx=io.BytesIO(zf.read(shx_name)) if shx_name else None,
            )
            items: list[tuple[Any, dict[str, Any]]] = []
            for sr in reader.iterShapeRecords():
                geom = shape(sr.shape.__geo_interface__)
                items.append((geom, sr.record.as_dict()))
            return items, src_crs

    # Otherwise parse as GeoJSON FeatureCollection or Feature
    payload = json.loads(raw_bytes.decode("utf-8"))
    src_crs = CRS.from_epsg(DISPLAY_SRID)
    if isinstance(payload, dict) and isinstance(payload.get("crs"), dict):
        crs_name = payload["crs"].get("properties", {}).get("name")
        if crs_name:
            src_crs = CRS.from_user_input(crs_name)

    raw_feats = payload.get("features", [payload]) if payload.get("type") == "FeatureCollection" else [payload]
    items = []
    for f in raw_feats:
        if not isinstance(f, dict) or not f.get("geometry"):
            continue
        items.append((shape(f["geometry"]), dict(f.get("properties") or {})))
    return items, src_crs


def ingest_byon_upload(
    *,
    tenant_id: str,
    filename: str,
    raw_bytes: bytes,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    replace_existing_tenant_data: bool = True,
    dsn: str | None = None,
) -> ByonUploadResult:
    """Validate and load confidential customer pipeline segments & anomalies into PostGIS."""
    clean_tenant = validate_enterprise_tenant_id(tenant_id)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    items, src_crs = _parse_features_from_upload(filename, raw_bytes)
    if not items:
        raise ValueError("Uploaded file contains zero valid geospatial features.")

    to_metric = Transformer.from_crs(src_crs, f"EPSG:{METRIC_SRID}", always_xy=True).transform
    dataset_id = f"byon-{clean_tenant}-{digest[:10]}"

    staged_segments: list[dict[str, Any]] = []
    staged_anomalies: list[dict[str, Any]] = []

    for idx, (geom_src, props) in enumerate(items):
        if geom_src.is_empty or not geom_src.is_valid:
            continue
        g2952 = transform(to_metric, geom_src)
        # Sanity check that transformed coordinates fall within Greater Toronto MTM zone 10 envelope
        minx, miny, maxx, maxy = g2952.bounds
        if not (250_000 <= minx <= 380_000 and 4_800_000 <= miny <= 4_900_000):
            raise ValueError(
                f"Feature #{idx} projected outside Greater Toronto EPSG:2952 envelope ({minx:.0f}, {miny:.0f}). Check source CRS."
            )

        if g2952.geom_type in ("LineString", "MultiLineString"):
            lines = list(g2952.geoms) if g2952.geom_type == "MultiLineString" else [g2952]
            diam_mm = (
                _pick_num(props, ("NOMINAL_DIAMETER_MM", "DIAMETER_MM", "DIAM_MM"))
                or _pick_num(props, ("NPS_IN", "DIAMETER_IN", "DIAM_IN"), scale=25.4)
                or 323.9
            )
            maop_kpa = (
                _pick_num(props, ("MAOP_KPA", "PRESSURE_KPA", "MOP_KPA"))
                or _pick_num(props, ("MAOP_PSI", "PRESSURE_PSI", "MOP_PSI"), scale=6.894757)
                or 3450.0
            )
            depth_m = _pick_num(props, ("MEAN_DEPTH_OF_COVER_M", "DEPTH_M", "COVER_M")) or 2.2
            rep_class_raw = _pick_num(props, ("REPORTED_CLASS_LOCATION", "CLASS_LOC", "CLASS"))
            rep_class = int(rep_class_raw) if rep_class_raw in (1, 2, 3, 4) else None
            base_id = _pick_str(props, ("SEGMENT_ID", "PIPE_ID", "ASSET_ID", "ID"), f"BYON-{clean_tenant.upper()}-{idx + 1:02d}")
            cname = _pick_str(props, ("CORRIDOR_NAME", "LINE_NAME", "NAME"), f"Customer Corridor {base_id}")
            grade = _pick_str(props, ("MATERIAL_GRADE", "GRADE", "MATERIAL"), "CSA Z245.1 Steel")
            yr_raw = _pick_num(props, ("INSTALL_YEAR", "YEAR"))
            install_yr = int(yr_raw) if yr_raw and 1900 <= yr_raw <= 2100 else None

            for part_i, ln in enumerate(lines):
                if not isinstance(ln, LineString) or ln.length < 1.0:
                    continue
                seg_id = base_id if len(lines) == 1 else f"{base_id}-P{part_i + 1}"
                coords_3d = [(float(c[0]), float(c[1]), -abs(float(depth_m))) for c in ln.coords]
                staged_segments.append(
                    {
                        "segment_id": f"{clean_tenant}:{seg_id}" if not seg_id.startswith(f"{clean_tenant}:") else seg_id,
                        "corridor_name": cname,
                        "diam_mm": round(diam_mm, 2),
                        "maop_kpa": round(maop_kpa, 2),
                        "depth_m": round(depth_m, 2),
                        "grade": grade,
                        "install_year": install_yr,
                        "rep_class": rep_class,
                        "line_2d": ln,
                        "wkt_3d": LineString(coords_3d).wkt,
                    }
                )
        elif g2952.geom_type == "Point":
            aid = _pick_str(props, ("ANOMALY_ID", "FEATURE_ID", "ID"), f"ANOM-{clean_tenant.upper()}-{idx + 1:02d}")
            atype = _pick_str(props, ("ANOMALY_TYPE", "TYPE"), "metal_loss_external").lower()
            if atype not in (
                "metal_loss_external",
                "metal_loss_internal",
                "dent",
                "crack_like",
                "geohazard_scour",
                "coating_disbondment",
            ):
                atype = "metal_loss_external"
            depth_pct = _pick_num(props, ("DEPTH_PCT", "WALL_LOSS_PCT")) or 45.0
            erf = _pick_num(props, ("ESTIMATED_REPAIR_FACTOR", "ERF")) or 1.02
            req_dig = str(props.get("requires_integrity_dig") or props.get("REQUIRES_INTEGRITY_DIG") or "true").lower() in (
                "true",
                "1",
                "yes",
            )
            staged_anomalies.append(
                {
                    "anomaly_id": f"{clean_tenant}:{aid}" if not aid.startswith(f"{clean_tenant}:") else aid,
                    "target_seg_hint": _pick_str(props, ("SEGMENT_ID", "PIPE_ID"), ""),
                    "anomaly_type": atype,
                    "depth_pct": min(100.0, round(depth_pct, 2)),
                    "erf": round(erf, 3),
                    "requires_dig": req_dig,
                    "pt_2d": g2952,
                }
            )

    if not staged_segments:
        raise ValueError("Upload must include at least one LineString/MultiLineString pipeline segment.")

    coupled_count = 0
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    licence_evidence_sha256, content_sha256, source_crs, quality_notes
                )
                VALUES (%s, %s, %s, NULL, %s, NULL, %s, %s, %s)
                ON CONFLICT (dataset_id) DO UPDATE SET content_sha256 = EXCLUDED.content_sha256
                """,
                (
                    dataset_id,
                    f"Enterprise Tenant ({clean_tenant})",
                    f"BYON Upload: {filename}",
                    "Customer Confidential — Tenant Isolated",
                    digest,
                    str(src_crs.to_authority() or src_crs.name),
                    f"Enterprise BYON upload isolated to tenant_id={clean_tenant}.",
                ),
            )

            if replace_existing_tenant_data:
                cur.execute("DELETE FROM integrity_anomalies WHERE snapshot_id = %s AND tenant_id = %s", (snapshot_id, clean_tenant))
                cur.execute("DELETE FROM pipeline_components WHERE snapshot_id = %s AND tenant_id = %s", (snapshot_id, clean_tenant))
                cur.execute("DELETE FROM pipeline_segments WHERE snapshot_id = %s AND tenant_id = %s", (snapshot_id, clean_tenant))

            for seg in staged_segments:
                # Auto-couple to nearest surface street edge within 45m for Integrity Dig simulations
                cur.execute(
                    """
                    SELECT edge_id
                    FROM network_edges
                    WHERE snapshot_id = %s
                      AND ST_DWithin(geom_2952, ST_GeomFromText(%s, 2952), 45.0)
                    ORDER BY geom_2952 <-> ST_GeomFromText(%s, 2952)
                    LIMIT 1
                    """,
                    (snapshot_id, seg["line_2d"].wkt, seg["line_2d"].wkt),
                )
                nearest_edge = cur.fetchone()
                coupled_edge_id = int(nearest_edge["edge_id"]) if nearest_edge else None
                if coupled_edge_id is not None:
                    coupled_count += 1

                cur.execute(
                    """
                    INSERT INTO pipeline_segments (
                        segment_id, snapshot_id, tenant_id, dataset_id, corridor_name,
                        data_classification, product_type, nominal_diameter_mm, maop_kpa,
                        material_grade, install_year, mean_depth_of_cover_m,
                        coupled_surface_edge_id, reported_class_location, geom_3d_2952
                    )
                    VALUES (%s, %s, %s, %s, %s, 'customer_confidential', 'natural_gas', %s, %s, %s, %s, %s, %s, %s, ST_GeomFromText(%s, 2952))
                    """,
                    (
                        seg["segment_id"],
                        snapshot_id,
                        clean_tenant,
                        dataset_id,
                        seg["corridor_name"],
                        seg["diam_mm"],
                        seg["maop_kpa"],
                        seg["grade"],
                        seg["install_year"],
                        seg["depth_m"],
                        coupled_edge_id,
                        seg["rep_class"],
                        seg["wkt_3d"],
                    ),
                )

                # Seed bounding isolation valves at segment endpoints
                c0 = seg["line_2d"].coords[0]
                c1 = seg["line_2d"].coords[-1]
                for suf, pt_xy, meas in (("V1", c0, 0.0), ("V2", c1, float(seg["line_2d"].length))):
                    pt_z = Point(float(pt_xy[0]), float(pt_xy[1]), -seg["depth_m"])
                    cur.execute(
                        """
                        INSERT INTO pipeline_components (
                            component_id, segment_id, snapshot_id, tenant_id,
                            component_type, label, measure_m, geom_2952
                        )
                        VALUES (%s, %s, %s, %s, 'isolation_valve', %s, %s, ST_GeomFromText(%s, 2952))
                        ON CONFLICT (component_id) DO NOTHING
                        """,
                        (
                            f"VALVE-{seg['segment_id']}-{suf}",
                            seg["segment_id"],
                            snapshot_id,
                            clean_tenant,
                            f"Valve {seg['segment_id']} {suf}",
                            meas,
                            pt_z.wkt,
                        ),
                    )

            ingested_anoms = 0
            for anom in staged_anomalies:
                # Match anomaly to hinted segment or nearest uploaded segment of this tenant
                best_seg = min(staged_segments, key=lambda s: s["line_2d"].distance(anom["pt_2d"]))
                proj_m = float(best_seg["line_2d"].project(anom["pt_2d"]))
                snapped_2d = best_seg["line_2d"].interpolate(proj_m)
                pt_3d = Point(float(snapped_2d.x), float(snapped_2d.y), -best_seg["depth_m"])
                cur.execute(
                    """
                    INSERT INTO integrity_anomalies (
                        anomaly_id, segment_id, snapshot_id, tenant_id, data_classification,
                        anomaly_type, measure_m, depth_pct, length_mm, estimated_repair_factor,
                        requires_integrity_dig, inspection_date, geom_2952
                    )
                    VALUES (%s, %s, %s, %s, 'customer_confidential', %s, %s, %s, 120.0, %s, %s, %s, ST_GeomFromText(%s, 2952))
                    """,
                    (
                        anom["anomaly_id"],
                        best_seg["segment_id"],
                        snapshot_id,
                        clean_tenant,
                        anom["anomaly_type"],
                        round(proj_m, 2),
                        anom["depth_pct"],
                        anom["erf"],
                        anom["requires_dig"],
                        date.today(),
                        pt_3d.wkt,
                    ),
                )
                ingested_anoms += 1

        conn.commit()

    return ByonUploadResult(
        tenant_id=clean_tenant,
        snapshot_id=snapshot_id,
        dataset_id=dataset_id,
        data_classification="customer_confidential",
        classification_badge="CUSTOMER ASSET LAYER",
        uploaded_filename=filename,
        content_sha256=digest,
        segments_ingested=len(staged_segments),
        anomalies_ingested=ingested_anoms,
        auto_coupled_road_segments=coupled_count,
        segment_ids=[s["segment_id"] for s in staged_segments],
    )


def list_available_tenants(
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    dsn: str | None = None,
) -> list[TenantSummaryItem]:
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    p.tenant_id,
                    MAX(p.data_classification) AS data_classification,
                    COUNT(DISTINCT p.segment_id)::int AS segment_count,
                    COUNT(DISTINCT a.anomaly_id)::int AS anomaly_count
                FROM pipeline_segments p
                LEFT JOIN integrity_anomalies a
                  ON a.segment_id = p.segment_id AND a.snapshot_id = p.snapshot_id AND a.tenant_id = p.tenant_id
                WHERE p.snapshot_id = %s
                GROUP BY p.tenant_id
                ORDER BY CASE WHEN p.tenant_id = 'public_demo' THEN 0 ELSE 1 END, p.tenant_id
                """,
                (snapshot_id,),
            )
            return [TenantSummaryItem(**row) for row in cur.fetchall()]
