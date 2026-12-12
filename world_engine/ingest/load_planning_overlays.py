"""Toronto Heritage Register, MTSA & Committee of Adjustment Overlay Ingestor.

Pulls official City of Toronto Open Data CKAN packages for:
  1. Heritage Register SHP (13,000+ properties) -> `planning_overlays (overlay_type = 'heritage')`
  2. Minister-Approved Major Transit Station Areas SHP (120 boundaries) -> `planning_overlays (overlay_type = 'mtsa')`
  3. Committee of Adjustment (CoA) Active & Closed Decisions -> `coa_decisions`

Usage:
    .venv-world/bin/python -m world_engine.ingest.load_planning_overlays

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime
from typing import Any

import httpx
import shapefile
from pyproj import CRS, Transformer
from shapely.geometry import shape
from shapely.ops import transform as shp_transform

from world_engine.config import DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
CKAN_BASE = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"

_OVERLAY_DDL = """
CREATE TABLE IF NOT EXISTS planning_overlays (
    overlay_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    overlay_type TEXT NOT NULL CHECK (overlay_type IN ('heritage', 'mtsa', 'secondary_plan')),
    name TEXT NOT NULL,
    designation TEXT,
    reference_code TEXT,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_planning_overlays_geom ON planning_overlays USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_planning_overlays_type ON planning_overlays (overlay_type);

CREATE TABLE IF NOT EXISTS coa_decisions (
    coa_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    reference_num TEXT NOT NULL,
    address TEXT,
    hearing_date DATE,
    decision TEXT,
    application_type TEXT,
    description TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_coa_decisions_geom ON coa_decisions USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_coa_decisions_date ON coa_decisions (hearing_date DESC NULLS LAST);
"""


def ensure_planning_overlay_tables(conn: Any) -> None:
    """Create planning_overlays & coa_decisions idempotently."""
    with conn.cursor() as cur:
        cur.execute(_OVERLAY_DDL)
    conn.commit()


def _upsert_dataset_receipt(conn: Any, dataset_id: str, title: str, url: str, sha256: str, notes: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO datasets (
                dataset_id, provider, title, source_url, license,
                content_sha256, source_crs, retrieved_at, quality_notes
            )
            VALUES (
                %s, 'City of Toronto Open Data', %s, %s, 'Open Government Licence - Toronto',
                %s, 'EPSG:4326', NOW(), %s
            )
            ON CONFLICT (dataset_id) DO UPDATE SET
                source_url = EXCLUDED.source_url,
                content_sha256 = EXCLUDED.content_sha256,
                retrieved_at = NOW(),
                quality_notes = EXCLUDED.quality_notes
            """,
            (dataset_id, title, url, sha256, notes),
        )
    conn.commit()


def _parse_date(val: Any) -> date | None:
    s = str(val or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    return None


def _norm_addr(raw: str | None) -> str:
    txt = re.sub(r"[^A-Z0-9 ]+", " ", str(raw or "").upper())
    return " ".join(txt.split())


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, bytes):
        return obj.decode("utf-8", errors="ignore")
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


def _read_shapefile_zip(raw_zip: bytes) -> tuple[shapefile.Reader, str | None]:
    zf = zipfile.ZipFile(io.BytesIO(raw_zip))
    shp_name = next(n for n in zf.namelist() if n.lower().endswith(".shp"))
    dbf_name = next(n for n in zf.namelist() if n.lower().endswith(".dbf"))
    prj_name = next((n for n in zf.namelist() if n.lower().endswith(".prj")), None)
    prj_text = zf.read(prj_name).decode("utf-8", errors="ignore") if prj_name else None
    reader = shapefile.Reader(shp=io.BytesIO(zf.read(shp_name)), dbf=io.BytesIO(zf.read(dbf_name)))
    return reader, prj_text


def sync_heritage_register_from_ckan(conn: Any, *, timeout_s: float = 35.0) -> dict[str, Any]:
    """Fetch official Heritage Register zipped SHP (13k+ records) into planning_overlays."""
    pkg_url = f"{CKAN_BASE}/package_show?id=heritage-register"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    shp_res = next((r for r in resources if str(r.get("url") or "").lower().endswith(".zip")), None)
    if not shp_res or not shp_res.get("url"):
        return {"dataset": "heritage", "status": "skipped_no_shp_zip", "rows": 0}

    data_url = str(shp_res["url"])
    dl = httpx.get(data_url, timeout=max(timeout_s, 45.0), follow_redirects=True)
    dl.raise_for_status()
    digest = hashlib.sha256(dl.content).hexdigest()
    sf, _ = _read_shapefile_zip(dl.content)

    _upsert_dataset_receipt(
        conn,
        "toronto-heritage-register",
        "City of Toronto Heritage Register",
        data_url,
        digest,
        f"Live CKAN Heritage Register SHP sync ({len(sf):,} features)",
    )

    rows: list[tuple[Any, ...]] = []
    for idx, sr in enumerate(sf.iterShapeRecords()):
        props = sr.record.as_dict()
        geom_raw = sr.shape.__geo_interface__
        try:
            g = shape(geom_raw)
            if g.is_empty:
                continue
        except Exception:
            continue
        oid = f"her-{props.get('OBJECTID') or idx}"
        addr = str(props.get("ADDRESS") or "").strip()
        desc = str(props.get("DESCRIPTIO") or "").strip()
        name = (desc.split(";")[0].strip() if desc else "") or addr or oid
        if addr and addr.lower() not in name.lower():
            name = f"{addr} — {name[:70]}"
        status = str(props.get("STATUS") or "").strip()
        hcd = str(props.get("HTG_CONSER") or "").strip()
        desig = f"{status} ({hcd})" if (status and hcd) else (status or hcd or "Heritage Register")
        bylaw_no = str(props.get("BYLAW_NO") or "").strip() or None
        rows.append(
            (oid, "toronto-heritage-register", "heritage", name[:200], desig[:140], bylaw_no, json.dumps(_json_safe(props)), json.dumps(geom_raw))
        )

    with conn.cursor() as cur:
        cur.execute("DELETE FROM planning_overlays WHERE overlay_type = 'heritage'")
        cur.executemany(
            """
            INSERT INTO planning_overlays (
                overlay_id, dataset_id, overlay_type, name, designation, reference_code, attributes, geom_2952
            )
            SELECT %s, %s, %s, %s, %s, %s, %s::jsonb,
                   ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 2952))
            ON CONFLICT (overlay_id) DO UPDATE SET
                name = EXCLUDED.name,
                designation = EXCLUDED.designation,
                reference_code = EXCLUDED.reference_code,
                attributes = EXCLUDED.attributes,
                geom_2952 = EXCLUDED.geom_2952
            """,
            rows,
        )
        cur.execute("DELETE FROM planning_overlays WHERE ST_IsEmpty(geom_2952)")
        cur.execute("SELECT COUNT(*)::int AS cnt FROM planning_overlays WHERE overlay_type = 'heritage'")
        final_cnt = int(cur.fetchone()["cnt"])
    conn.commit()
    return {"dataset": "heritage", "status": "synced", "rows": final_cnt, "sha256_prefix": digest[:16]}


def sync_mtsa_from_ckan(conn: Any, *, timeout_s: float = 35.0) -> dict[str, Any]:
    """Fetch Minister-Approved Major Transit Station Areas SHP (120 polygons) into planning_overlays."""
    pkg_url = f"{CKAN_BASE}/package_show?id=minister-approved-major-transit-station-areas"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    shp_res = next((r for r in resources if str(r.get("url") or "").lower().endswith(".zip")), None)
    if not shp_res or not shp_res.get("url"):
        return {"dataset": "mtsa", "status": "skipped_no_shp_zip", "rows": 0}

    data_url = str(shp_res["url"])
    dl = httpx.get(data_url, timeout=max(timeout_s, 45.0), follow_redirects=True)
    dl.raise_for_status()
    digest = hashlib.sha256(dl.content).hexdigest()
    sf, prj_text = _read_shapefile_zip(dl.content)

    src_crs = CRS.from_wkt(prj_text) if prj_text else CRS.from_epsg(2019)
    to_2952 = Transformer.from_crs(src_crs, f"EPSG:{METRIC_SRID}", always_xy=True).transform

    _upsert_dataset_receipt(
        conn,
        "toronto-mtsa-overlays",
        "Minister-Approved Major Transit Station Areas (MTSA)",
        data_url,
        digest,
        f"Live CKAN MTSA SHP sync ({len(sf):,} station areas)",
    )

    rows: list[tuple[Any, ...]] = []
    for idx, sr in enumerate(sf.iterShapeRecords()):
        props = sr.record.as_dict()
        try:
            g_src = shape(sr.shape.__geo_interface__)
            if g_src.is_empty:
                continue
            g_2952 = shp_transform(to_2952, g_src)
        except Exception:
            continue
        oid = f"mtsa-{props.get('SASP_No') or idx}-{idx}"
        name = str(props.get("StationNam") or f"MTSA #{idx+1}").strip()
        desig = str(props.get("MTSA_Type") or "Protected Major Transit Station Area").strip()
        sasp = f"SASP {props['SASP_No']}" if props.get("SASP_No") else None
        rows.append((oid, "toronto-mtsa-overlays", "mtsa", name, desig, sasp, json.dumps(_json_safe(props)), g_2952.wkt))

    with conn.cursor() as cur:
        cur.execute("DELETE FROM planning_overlays WHERE overlay_type = 'mtsa'")
        cur.executemany(
            """
            INSERT INTO planning_overlays (
                overlay_id, dataset_id, overlay_type, name, designation, reference_code, attributes, geom_2952
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, ST_MakeValid(ST_GeomFromText(%s, 2952)))
            """,
            rows,
        )
        cur.execute("DELETE FROM planning_overlays WHERE ST_IsEmpty(geom_2952)")
        cur.execute("SELECT COUNT(*)::int AS cnt FROM planning_overlays WHERE overlay_type = 'mtsa'")
        final_cnt = int(cur.fetchone()["cnt"])
    conn.commit()
    return {"dataset": "mtsa", "status": "synced", "rows": final_cnt, "sha256_prefix": digest[:16]}


def sync_coa_decisions_from_ckan(conn: Any, *, timeout_s: float = 30.0) -> dict[str, Any]:
    """Fetch Committee of Adjustment Active + Closed (since 2017) datastore decisions into coa_decisions."""
    pkg_url = f"{CKAN_BASE}/package_show?id=committee-of-adjustment-applications"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []

    # Target the two active datastore tables: Closed since 2017 + Active Applications
    target_res = [
        r for r in resources
        if r.get("datastore_active")
        and any(k in str(r.get("name") or "").lower() for k in ("closed applications since 2017", "active applications"))
    ][:2]
    if not target_res:
        return {"dataset": "coa_decisions", "status": "skipped_no_datastore", "rows": 0}

    # Build fast lookup against 525k Toronto address_points (full_address + normalized prefix without suffix variations)
    addr_lookup: dict[str, tuple[float, float]] = {}
    with conn.cursor() as cur:
        cur.execute("SELECT full_address, lon::float AS lon, lat::float AS lat FROM address_points")
        for r in cur.fetchall():
            k = _norm_addr(r["full_address"])
            if k and k not in addr_lookup:
                addr_lookup[k] = (float(r["lon"]), float(r["lat"]))

    all_records: list[dict[str, Any]] = []
    source_urls: list[str] = []
    for r in target_res:
        rid = str(r["id"])
        source_urls.append(str(r.get("url") or rid))
        for offset in (0, 5000):
            ds = httpx.get(
                f"{CKAN_BASE}/datastore_search?resource_id={rid}&limit=5000&offset={offset}&sort=_id%20asc",
                timeout=timeout_s,
                follow_redirects=True,
            )
            if ds.status_code != 200:
                break
            batch = (ds.json().get("result") or {}).get("records") or []
            all_records.extend(batch)
            if len(batch) < 5000:
                break

    if not all_records:
        return {"dataset": "coa_decisions", "status": "empty_records", "rows": 0}

    digest = hashlib.sha256(json.dumps({"count": len(all_records), "urls": source_urls}, sort_keys=True).encode()).hexdigest()
    _upsert_dataset_receipt(
        conn,
        "toronto-coa-applications",
        "Committee of Adjustment Applications & Decisions",
        source_urls[0],
        digest,
        f"Live CKAN Committee of Adjustment sync ({len(all_records):,} datastore rows scanned)",
    )

    insert_rows: list[tuple[Any, ...]] = []
    seen_ids: set[str] = set()
    for idx, rec in enumerate(all_records):
        ref_num = str(rec.get("REFERENCE_FILE#") or rec.get("SYS_ID") or f"COA-{idx}").strip()
        cid = f"coa-{hashlib.sha256(ref_num.encode('utf-8')).hexdigest()[:14]}"
        if cid in seen_ids:
            continue

        parts = [
            str(rec.get("STREET_NUM") or "").strip(),
            str(rec.get("STREET_NAME") or "").strip(),
            str(rec.get("STREET_TYPE") or "").strip(),
            str(rec.get("STREET_DIRECTION") or "").strip(),
        ]
        addr = " ".join(p for p in parts if p)
        if not addr:
            continue
        hit = addr_lookup.get(_norm_addr(addr))
        if not hit:
            # Retry without direction or type suffix
            short_addr = " ".join(p for p in parts[:3] if p)
            hit = addr_lookup.get(_norm_addr(short_addr))
        if not hit:
            continue

        lon_f, lat_f = hit
        seen_ids.add(cid)
        h_date = _parse_date(rec.get("HEARING_DATE") or rec.get("FINALDATE") or rec.get("IN_DATE"))
        decision = str(rec.get("C_OF_A_DESCISION") or rec.get("STATUSDESC") or "Recorded").strip()
        app_type = str(rec.get("APPLICATION_TYPE") or rec.get("SUB_TYPE") or "MV").strip()
        desc = str(rec.get("DESCRIPTION") or rec.get("WORK_TYPE") or "").strip()[:480]
        insert_rows.append(
            (cid, "toronto-coa-applications", ref_num, addr, h_date, decision, app_type, desc or None, lon_f, lat_f, lon_f, lat_f)
        )

    if not insert_rows:
        return {"dataset": "coa_decisions", "status": "no_geocodable_rows", "rows": 0}

    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO coa_decisions (
                coa_id, dataset_id, reference_num, address, hearing_date,
                decision, application_type, description, lon, lat, geom_2952
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
            )
            ON CONFLICT (coa_id) DO UPDATE SET
                decision = EXCLUDED.decision,
                hearing_date = EXCLUDED.hearing_date,
                description = EXCLUDED.description
            """,
            insert_rows,
        )
        cur.execute("SELECT COUNT(*)::int AS cnt FROM coa_decisions")
        total_cnt = int(cur.fetchone()["cnt"])
    conn.commit()
    return {
        "dataset": "coa_decisions",
        "status": "synced",
        "rows": total_cnt,
        "upserted": len(insert_rows),
        "sha256_prefix": digest[:16],
    }


def sync_planning_overlays_from_ckan(dsn: str | None = None) -> dict[str, Any]:
    """Run Heritage Register, MTSA, and Committee of Adjustment CKAN sync into PostGIS."""
    summary: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        ensure_planning_overlay_tables(conn)
        for key, fn in (
            ("heritage", sync_heritage_register_from_ckan),
            ("mtsa", sync_mtsa_from_ckan),
            ("coa_decisions", sync_coa_decisions_from_ckan),
        ):
            try:
                summary[key] = fn(conn)
            except Exception as exc:  # noqa: BLE001
                conn.rollback()
                summary[key] = {"dataset": key, "status": f"error: {exc}", "rows": 0}
    return summary


if __name__ == "__main__":
    out = sync_planning_overlays_from_ckan()
    print(json.dumps(out, indent=2))
