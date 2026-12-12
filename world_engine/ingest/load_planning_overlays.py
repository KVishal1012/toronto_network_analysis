"""Toronto Planning Overlays & Committee of Adjustment Open Data Ingestor.

Pulls official City of Toronto Open Data CKAN packages for:
  1. Heritage Register SHP (13,000+ properties) -> `planning_overlays (overlay_type = 'heritage')`
  2. Minister-Approved MTSA SHP (120 boundaries) -> `planning_overlays (overlay_type = 'mtsa')`
  3. Secondary Plans GeoJSON (45 polygons) -> `planning_overlays (overlay_type = 'secondary_plan')`
  4. Site & Area Specific Policies GeoJSON (885 polygons) -> `planning_overlays (overlay_type = 'sasp')`
  5. Ravine & Natural Feature Protection SHP (854 polygons) -> `planning_overlays (overlay_type = 'ravine')`
  6. Heritage Conservation Districts SHP (32 districts) -> `planning_overlays (overlay_type = 'hcd')`
  7. Environmentally Significant Areas GeoJSON (92 areas) -> `planning_overlays (overlay_type = 'esa')`
  8. By-law 569-2013 Lot Coverage Overlay (1,242 polygons) -> `planning_overlays (overlay_type = 'lot_coverage')`
  9. By-law 569-2013 Policy Area Overlay (352 polygons) -> `planning_overlays (overlay_type = 'policy_area')`
 10. Committee of Adjustment (CoA) Active + Closed Since 2017 CSVs (~37,000 rows) -> `coa_decisions`

Usage:
    .venv-world/bin/python -m world_engine.ingest.load_planning_overlays

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime
from typing import Any, Callable

import httpx
import shapefile
from pyproj import CRS, Transformer
from shapely.geometry import shape
from shapely.ops import transform as shp_transform

from world_engine.config import DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
CKAN_BASE = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action"

_OVERLAY_TYPES_SQL = (
    "('heritage', 'mtsa', 'secondary_plan', 'sasp', 'ravine', 'hcd', 'esa', 'lot_coverage', 'policy_area')"
)

_OVERLAY_DDL = f"""
CREATE TABLE IF NOT EXISTS planning_overlays (
    overlay_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    overlay_type TEXT NOT NULL CHECK (overlay_type IN {_OVERLAY_TYPES_SQL}),
    name TEXT NOT NULL,
    designation TEXT,
    reference_code TEXT,
    attributes JSONB NOT NULL DEFAULT '{{}}'::jsonb,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL
);
ALTER TABLE planning_overlays DROP CONSTRAINT IF EXISTS planning_overlays_overlay_type_check;
ALTER TABLE planning_overlays ADD CONSTRAINT planning_overlays_overlay_type_check
    CHECK (overlay_type IN {_OVERLAY_TYPES_SQL});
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
CREATE INDEX IF NOT EXISTS idx_coa_decisions_decision ON coa_decisions (decision);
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


_SUFFIX_MAP = {
    "ST": "STREET",
    "AVE": "AVENUE",
    "RD": "ROAD",
    "DR": "DRIVE",
    "BLVD": "BOULEVARD",
    "CRES": "CRESCENT",
    "CRT": "COURT",
    "CT": "COURT",
    "PL": "PLACE",
    "LN": "LANE",
    "PKWY": "PARKWAY",
    "TER": "TERRACE",
    "CIR": "CIRCLE",
    "SQ": "SQUARE",
    "TRL": "TRAIL",
    "E": "EAST",
    "W": "WEST",
    "N": "NORTH",
    "S": "SOUTH",
}
_SUFFIX_REVERSE = {v: k for k, v in _SUFFIX_MAP.items()}


def _addr_variants(raw: str | None) -> list[str]:
    base = _norm_addr(raw)
    if not base:
        return []
    variants = [base]
    toks = base.split()
    if toks and "-" in str(raw or ""):
        # Handle street ranges such as '311-313 WOODSWORTH RD'
        first_num = re.split(r"[-/]", str(raw or "").strip())[0].strip()
        if first_num and len(toks) > 1:
            variants.append(_norm_addr(f"{first_num} {' '.join(toks[1:])}"))
    expanded = [_SUFFIX_MAP.get(t, t) for t in toks]
    shortened = [_SUFFIX_REVERSE.get(t, t) for t in expanded]
    for cand in (" ".join(expanded), " ".join(shortened)):
        if cand and cand not in variants:
            variants.append(cand)
    return variants


def _detect_geojson_srid(geojson_obj: dict[str, Any], default_srid: int = 4326) -> int:
    def _first_xy(coords: Any) -> tuple[float, float] | None:
        if isinstance(coords, (list, tuple)) and coords:
            if isinstance(coords[0], (int, float)) and len(coords) >= 2:
                return float(coords[0]), float(coords[1])
            for item in coords:
                hit = _first_xy(item)
                if hit is not None:
                    return hit
        return None

    hit = _first_xy(geojson_obj.get("coordinates"))
    if hit is not None and (abs(hit[0]) > 180.0 or abs(hit[1]) > 90.0):
        return METRIC_SRID
    return default_srid


def _write_overlay_rows(
    conn: Any,
    overlay_type: str,
    rows: list[tuple[str, str, str, str, str, str | None, str, str]],
    *,
    is_wkt: bool = False,
    src_srid: int | None = None,
) -> int:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM planning_overlays WHERE overlay_type = %s", (overlay_type,))
        if rows:
            if is_wkt:
                geom_expr = "ST_MakeValid(ST_GeomFromText(%s, 2952))"
            elif src_srid == METRIC_SRID:
                geom_expr = "ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 2952))"
            else:
                geom_expr = "ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 2952))"
            cur.executemany(
                f"""
                INSERT INTO planning_overlays (
                    overlay_id, dataset_id, overlay_type, name, designation, reference_code, attributes, geom_2952
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, {geom_expr})
                ON CONFLICT (overlay_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    designation = EXCLUDED.designation,
                    reference_code = EXCLUDED.reference_code,
                    attributes = EXCLUDED.attributes,
                    geom_2952 = EXCLUDED.geom_2952
                """,
                rows,
            )
            cur.execute("DELETE FROM planning_overlays WHERE overlay_type = %s AND ST_IsEmpty(geom_2952)", (overlay_type,))
        cur.execute("SELECT COUNT(*)::int AS cnt FROM planning_overlays WHERE overlay_type = %s", (overlay_type,))
        final_cnt = int(cur.fetchone()["cnt"])
    conn.commit()
    return final_cnt


def _sync_geojson_overlay_package(
    conn: Any,
    *,
    package_id: str,
    resource_match: str,
    dataset_id: str,
    title: str,
    overlay_type: str,
    row_builder: Callable[[int, dict[str, Any]], tuple[str, str, str, str | None] | None],
    timeout_s: float = 45.0,
) -> dict[str, Any]:
    pkg_url = f"{CKAN_BASE}/package_show?id={package_id}"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    res = next(
        (
            r for r in resources
            if resource_match.lower() in str(r.get("name") or "").lower()
            and str(r.get("url") or "").lower().endswith(".geojson")
        ),
        None,
    )
    if not res:
        res = next(
            (r for r in resources if "4326.geojson" in str(r.get("name") or "").lower()),
            None,
        )
    if not res or not res.get("url"):
        return {"dataset": overlay_type, "status": "skipped_no_geojson", "rows": 0}

    data_url = str(res["url"])
    dl = httpx.get(data_url, timeout=max(timeout_s, 60.0), follow_redirects=True)
    dl.raise_for_status()
    digest = hashlib.sha256(dl.content).hexdigest()
    fc = dl.json()
    features = fc.get("features") or []

    _upsert_dataset_receipt(
        conn,
        dataset_id,
        title,
        data_url,
        digest,
        f"Live CKAN {title} GeoJSON sync ({len(features):,} features)",
    )

    rows_4326: list[tuple[str, str, str, str, str, str | None, str, str]] = []
    rows_2952: list[tuple[str, str, str, str, str, str | None, str, str]] = []
    seen_ids: set[str] = set()
    for idx, feat in enumerate(features):
        geom_obj = feat.get("geometry")
        if not geom_obj or not geom_obj.get("coordinates"):
            continue
        props = dict(feat.get("properties") or {})
        built = row_builder(idx, props)
        if not built:
            continue
        oid, name, desig, ref_code = built
        if oid in seen_ids:
            oid = f"{oid}-{idx}"
        seen_ids.add(oid)
        tup = (oid, dataset_id, overlay_type, name[:200], desig[:140], ref_code, json.dumps(_json_safe(props)), json.dumps(geom_obj))
        if _detect_geojson_srid(geom_obj) == METRIC_SRID:
            rows_2952.append(tup)
        else:
            rows_4326.append(tup)

    final_cnt = 0
    if rows_4326 and not rows_2952:
        final_cnt = _write_overlay_rows(conn, overlay_type, rows_4326, src_srid=4326)
    elif rows_2952 and not rows_4326:
        final_cnt = _write_overlay_rows(conn, overlay_type, rows_2952, src_srid=METRIC_SRID)
    else:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM planning_overlays WHERE overlay_type = %s", (overlay_type,))
        conn.commit()
        if rows_4326:
            _write_overlay_rows(conn, overlay_type, rows_4326, src_srid=4326)
        if rows_2952:
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO planning_overlays (
                        overlay_id, dataset_id, overlay_type, name, designation, reference_code, attributes, geom_2952
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(%s), 2952)))
                    ON CONFLICT (overlay_id) DO NOTHING
                    """,
                    rows_2952,
                )
            conn.commit()
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*)::int AS cnt FROM planning_overlays WHERE overlay_type = %s", (overlay_type,))
            final_cnt = int(cur.fetchone()["cnt"])
    return {"dataset": overlay_type, "status": "synced", "rows": final_cnt, "sha256_prefix": digest[:16]}


def sync_secondary_plans_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    return _sync_geojson_overlay_package(
        conn,
        package_id="secondary-plans",
        resource_match="secondary plans data 2017 - 4326.geojson",
        dataset_id="toronto-secondary-plans",
        title="City of Toronto Official Plan Secondary Plans",
        overlay_type="secondary_plan",
        row_builder=lambda idx, p: (
            f"sp-{p.get('SECONDARY_PLAN_NUMBER') or idx}-{idx}",
            str(p.get("SECONDARY_PLAN_NAME") or f"Secondary Plan #{idx + 1}").strip(),
            "Official Plan Secondary Plan",
            f"SP {p['SECONDARY_PLAN_NUMBER']}" if p.get("SECONDARY_PLAN_NUMBER") else None,
        ),
        timeout_s=timeout_s,
    )


def sync_sasp_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    return _sync_geojson_overlay_package(
        conn,
        package_id="site-and-area-specific-policies",
        resource_match="4326.geojson",
        dataset_id="toronto-sasp-overlays",
        title="Official Plan Site & Area Specific Policies (SASP)",
        overlay_type="sasp",
        row_builder=lambda idx, p: (
            f"sasp-{p.get('SASP_NO') or idx}-{idx}",
            f"Site & Area Specific Policy {str(p.get('SASP_NO') or idx + 1).strip()}",
            "Official Plan SASP",
            f"SASP {str(p.get('SASP_NO')).strip()}" if p.get("SASP_NO") else None,
        ),
        timeout_s=timeout_s,
    )


def sync_esa_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    return _sync_geojson_overlay_package(
        conn,
        package_id="environmentally-significant-areas",
        resource_match="4326.geojson",
        dataset_id="toronto-esa-overlays",
        title="City of Toronto Environmentally Significant Areas (ESA)",
        overlay_type="esa",
        row_builder=lambda idx, p: (
            f"esa-{p.get('ESA_NUM') or idx}-{idx}",
            str(p.get("ESA_NAME") or f"Environmentally Significant Area #{idx + 1}").strip(),
            "Environmentally Significant Area",
            f"ESA {str(p.get('ESA_NUM')).strip()}" if p.get("ESA_NUM") else None,
        ),
        timeout_s=timeout_s,
    )


def sync_zoning_lot_coverage_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    return _sync_geojson_overlay_package(
        conn,
        package_id="zoning-by-law",
        resource_match="zoning lot coverage overlay - 2952.geojson",
        dataset_id="toronto-zoning-lot-coverage",
        title="Zoning By-law 569-2013 Lot Coverage Overlay",
        overlay_type="lot_coverage",
        row_builder=lambda idx, p: (
            f"lcov-{idx}",
            f"{p.get('PRCNT_CVER')}% Max Lot Coverage" if p.get("PRCNT_CVER") is not None else "Lot Coverage Overlay",
            "By-law 569-2013 Lot Coverage Overlay",
            str(p.get("PRCNT_CVER")).strip() if p.get("PRCNT_CVER") is not None else None,
        ),
        timeout_s=timeout_s,
    )


def sync_zoning_policy_area_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    return _sync_geojson_overlay_package(
        conn,
        package_id="zoning-by-law",
        resource_match="zoning policy area overlay - 4326.geojson",
        dataset_id="toronto-zoning-policy-areas",
        title="Zoning By-law 569-2013 Policy Area Overlay",
        overlay_type="policy_area",
        row_builder=lambda idx, p: (
            f"pa-{p.get('POLICY_ID') or idx}-{idx}",
            f"Policy Area {str(p.get('POLICY_ID') or idx + 1).strip()}",
            "By-law 569-2013 Policy Area",
            f"PA{str(p.get('POLICY_ID')).strip()}" if p.get("POLICY_ID") else None,
        ),
        timeout_s=timeout_s,
    )


def sync_ravine_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    """Fetch Ravine & Natural Feature Protection Area SHP (Municipal Code Ch. 658)."""
    pkg_url = f"{CKAN_BASE}/package_show?id=ravine-natural-feature-protection-area"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    shp_res = next((r for r in resources if str(r.get("url") or "").lower().endswith(".zip")), None)
    if not shp_res or not shp_res.get("url"):
        return {"dataset": "ravine", "status": "skipped_no_shp_zip", "rows": 0}

    data_url = str(shp_res["url"])
    dl = httpx.get(data_url, timeout=max(timeout_s, 60.0), follow_redirects=True)
    dl.raise_for_status()
    digest = hashlib.sha256(dl.content).hexdigest()
    sf, prj_text = _read_shapefile_zip(dl.content)
    src_crs = CRS.from_wkt(prj_text) if prj_text else CRS.from_epsg(4326)
    to_2952 = Transformer.from_crs(src_crs, f"EPSG:{METRIC_SRID}", always_xy=True).transform

    _upsert_dataset_receipt(
        conn,
        "toronto-ravine-protection",
        "Ravine & Natural Feature Protection Area (Ch. 658)",
        data_url,
        digest,
        f"Live CKAN Ravine & Natural Feature Protection SHP sync ({len(sf):,} polygons)",
    )

    rows: list[tuple[str, str, str, str, str, str | None, str, str]] = []
    for idx, sr in enumerate(sf.iterShapeRecords()):
        props = sr.record.as_dict()
        try:
            g_src = shape(sr.shape.__geo_interface__)
            if g_src.is_empty:
                continue
            g_2952 = shp_transform(to_2952, g_src)
        except Exception:
            continue
        oid_val = props.get("OBJECTID") or idx
        rows.append((
            f"rav-{oid_val}-{idx}",
            "toronto-ravine-protection",
            "ravine",
            "Ravine & Natural Feature Protection Area",
            "Municipal Code Ch. 658 (RNFP)",
            f"RNFP-{oid_val}",
            json.dumps(_json_safe(props)),
            g_2952.wkt,
        ))
    final_cnt = _write_overlay_rows(conn, "ravine", rows, is_wkt=True)
    return {"dataset": "ravine", "status": "synced", "rows": final_cnt, "sha256_prefix": digest[:16]}


def sync_hcd_from_ckan(conn: Any, *, timeout_s: float = 45.0) -> dict[str, Any]:
    """Fetch Heritage Conservation Districts SHP (Part V Ontario Heritage Act)."""
    pkg_url = f"{CKAN_BASE}/package_show?id=heritage-conservation-districts"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    shp_res = next((r for r in resources if str(r.get("url") or "").lower().endswith(".zip")), None)
    if not shp_res or not shp_res.get("url"):
        return {"dataset": "hcd", "status": "skipped_no_shp_zip", "rows": 0}

    data_url = str(shp_res["url"])
    dl = httpx.get(data_url, timeout=max(timeout_s, 60.0), follow_redirects=True)
    dl.raise_for_status()
    digest = hashlib.sha256(dl.content).hexdigest()
    sf, prj_text = _read_shapefile_zip(dl.content)
    src_crs = CRS.from_wkt(prj_text) if prj_text else CRS.from_epsg(4326)
    to_2952 = Transformer.from_crs(src_crs, f"EPSG:{METRIC_SRID}", always_xy=True).transform

    _upsert_dataset_receipt(
        conn,
        "toronto-heritage-conservation-districts",
        "Heritage Conservation Districts (Part V OHA)",
        data_url,
        digest,
        f"Live CKAN Heritage Conservation Districts SHP sync ({len(sf):,} districts)",
    )

    rows: list[tuple[str, str, str, str, str, str | None, str, str]] = []
    for idx, sr in enumerate(sf.iterShapeRecords()):
        props = sr.record.as_dict()
        try:
            g_src = shape(sr.shape.__geo_interface__)
            if g_src.is_empty:
                continue
            g_2952 = shp_transform(to_2952, g_src)
        except Exception:
            continue
        name = str(props.get("HCD_NAME") or f"HCD #{idx + 1}").strip()
        desig = str(props.get("HCD_TYPE") or "Designated District").strip()
        bylaw = str(props.get("HCD_BYLAWN") or "").strip()
        ref = f"By-law {bylaw}" if bylaw else f"HCD-{props.get('HCD_NO') or idx}"
        rows.append((
            f"hcd-{props.get('HCD_NO') or idx}-{idx}",
            "toronto-heritage-conservation-districts",
            "hcd",
            name[:200],
            desig[:140],
            ref,
            json.dumps(_json_safe(props)),
            g_2952.wkt,
        ))
    final_cnt = _write_overlay_rows(conn, "hcd", rows, is_wkt=True)
    return {"dataset": "hcd", "status": "synced", "rows": final_cnt, "sha256_prefix": digest[:16]}


def sync_coa_decisions_from_ckan(conn: Any, *, timeout_s: float = 60.0) -> dict[str, Any]:
    """Fetch ALL Committee of Adjustment Active + Closed (since 2017) CSV decisions into coa_decisions."""
    pkg_url = f"{CKAN_BASE}/package_show?id=committee-of-adjustment-applications"
    resp = httpx.get(pkg_url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []

    csv_targets = [
        r for r in resources
        if str(r.get("format") or "").upper() == "CSV"
        and any(k in str(r.get("name") or "").lower() for k in ("closed applications since 2017.csv", "active applications.csv"))
    ][:2]

    all_records: list[dict[str, Any]] = []
    source_urls: list[str] = []
    if csv_targets:
        for r in csv_targets:
            url = str(r.get("url") or "")
            if not url:
                continue
            source_urls.append(url)
            dl = httpx.get(url, timeout=max(timeout_s, 90.0), follow_redirects=True)
            dl.raise_for_status()
            reader = csv.DictReader(io.StringIO(dl.content.decode("utf-8-sig", errors="replace")))
            all_records.extend(reader)
    else:
        ds_targets = [
            r for r in resources
            if r.get("datastore_active")
            and any(k in str(r.get("name") or "").lower() for k in ("closed applications since 2017", "active applications"))
        ][:2]
        if not ds_targets:
            return {"dataset": "coa_decisions", "status": "skipped_no_sources", "rows": 0}
        for r in ds_targets:
            rid = str(r["id"])
            source_urls.append(str(r.get("url") or rid))
            offset = 0
            while offset < 50000:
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
                offset += 5000

    if not all_records:
        return {"dataset": "coa_decisions", "status": "empty_records", "rows": 0}

    # Build normalized lookup against 525k Toronto address_points
    addr_lookup: dict[str, tuple[float, float]] = {}
    with conn.cursor() as cur:
        cur.execute("SELECT full_address, lon::float AS lon, lat::float AS lat FROM address_points")
        for r in cur.fetchall():
            pt = (float(r["lon"]), float(r["lat"]))
            for key in _addr_variants(r["full_address"]):
                if key and key not in addr_lookup:
                    addr_lookup[key] = pt

    insert_rows: list[tuple[Any, ...]] = []
    seen_ids: set[str] = set()
    for idx, rec in enumerate(all_records):
        ref_num = str(rec.get("REFERENCE_FILE#") or rec.get("SYS_ID") or f"COA-{idx}").strip()
        cid = f"coa-{hashlib.sha256(ref_num.encode('utf-8')).hexdigest()[:14]}"
        if cid in seen_ids:
            continue

        s_num = str(rec.get("STREET_NUM") or "").strip()
        s_name = str(rec.get("STREET_NAME") or "").strip()
        s_type = str(rec.get("STREET_TYPE") or "").strip()
        s_dir = str(rec.get("STREET_DIRECTION") or "").strip()
        parts = [s_num, s_name, s_type, s_dir]
        addr = " ".join(p for p in parts if p)
        if not addr:
            continue

        hit = None
        for cand in (
            addr,
            " ".join(p for p in (s_num, s_name, s_type) if p),
            " ".join(p for p in (s_num, s_name) if p),
        ):
            for key in _addr_variants(cand):
                hit = addr_lookup.get(key)
                if hit:
                    break
            if hit:
                break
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

    digest = hashlib.sha256(
        json.dumps({"scanned": len(all_records), "geocoded": len(insert_rows), "urls": source_urls}, sort_keys=True).encode()
    ).hexdigest()
    _upsert_dataset_receipt(
        conn,
        "toronto-coa-applications",
        "Committee of Adjustment Applications & Decisions",
        source_urls[0],
        digest,
        f"Live CKAN Committee of Adjustment sync ({len(all_records):,} CSV rows scanned, {len(insert_rows):,} geocoded)",
    )

    with conn.cursor() as cur:
        for start in range(0, len(insert_rows), 5000):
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
                    address = EXCLUDED.address,
                    decision = EXCLUDED.decision,
                    hearing_date = EXCLUDED.hearing_date,
                    application_type = EXCLUDED.application_type,
                    description = EXCLUDED.description
                """,
                insert_rows[start : start + 5000],
            )
        cur.execute("SELECT COUNT(*)::int AS cnt FROM coa_decisions")
        total_cnt = int(cur.fetchone()["cnt"])
    conn.commit()
    return {
        "dataset": "coa_decisions",
        "status": "synced",
        "rows": total_cnt,
        "scanned": len(all_records),
        "upserted": len(insert_rows),
        "sha256_prefix": digest[:16],
    }


def sync_planning_overlays_from_ckan(dsn: str | None = None) -> dict[str, Any]:
    """Run all 9 Toronto planning overlays + Committee of Adjustment CKAN sync into PostGIS."""
    summary: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        ensure_planning_overlay_tables(conn)
        for key, fn in (
            ("heritage", sync_heritage_register_from_ckan),
            ("mtsa", sync_mtsa_from_ckan),
            ("secondary_plan", sync_secondary_plans_from_ckan),
            ("sasp", sync_sasp_from_ckan),
            ("ravine", sync_ravine_from_ckan),
            ("hcd", sync_hcd_from_ckan),
            ("esa", sync_esa_from_ckan),
            ("lot_coverage", sync_zoning_lot_coverage_from_ckan),
            ("policy_area", sync_zoning_policy_area_from_ckan),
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
