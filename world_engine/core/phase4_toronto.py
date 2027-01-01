"""Phase 4 Official Toronto Pillars: City Finances (Operating + Capital),
Childcare/Schools/Libraries (CWELCC + TPL), and Governance (Council Votes + Lobbyist Registry + 311 Equity).

Pure httpx + psycopg + PostGIS SQL for all runtime queries (openpyxl/xml.etree used only
inside local sync functions) so all endpoints remain serverless-ready.
Zero synthetic data — 100% official City of Toronto Open Data CKAN feeds.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from typing import Any

import httpx

from world_engine.core.civic_dashboard import (
    _get_dataset_receipts,
    _merge_notes,
    _pct_delta,
    _prov,
    _resolve_dataset_years,
    _resolve_neighbourhood_ward,
    _safe_float_opt,
)
from world_engine.core.jurisdictions import (
    DEFAULT_JURISDICTION_ID,
    build_planned_pillar_response,
    resolve_jurisdiction,
)
from world_engine.db import get_connection

TORONTO_CKAN_PKG_URL = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show"
TORONTO_DUMP_URL = "https://ckan0.cf.opendata.inter.prod-toronto.ca/datastore/dump/"

OPERATING_BUDGET_SOURCE_URL = (
    "https://open.toronto.ca/dataset/budget-operating-budget-program-summary-by-expenditure-category/"
)
CHILDCARE_SOURCE_URL = "https://open.toronto.ca/dataset/licensed-child-care-centres/"
SCHOOLS_SOURCE_URL = "https://open.toronto.ca/dataset/school-locations-all-types/"
LIBRARY_BRANCH_SOURCE_URL = "https://open.toronto.ca/dataset/library-branch-general-information/"
LIBRARY_USAGE_SOURCE_URL = "https://open.toronto.ca/dataset/library-visits/"
COUNCIL_VOTES_SOURCE_URL = "https://open.toronto.ca/dataset/members-of-toronto-city-council-voting-record/"
LOBBYIST_SOURCE_URL = "https://open.toronto.ca/dataset/lobbyist-registry/"

_PHASE4_DDL = """
CREATE TABLE IF NOT EXISTS civic_operating_budget (
    year INT NOT NULL,
    program TEXT NOT NULL,
    service TEXT NOT NULL,
    category_type TEXT NOT NULL,
    category_name TEXT NOT NULL,
    amount_cad DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (year, program, service, category_type, category_name)
);
CREATE INDEX IF NOT EXISTS idx_civic_op_budget_yr ON civic_operating_budget (year, category_type);

CREATE TABLE IF NOT EXISTS civic_childcare_centres (
    centre_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    auspice TEXT NOT NULL,
    cwelcc_flag BOOLEAN NOT NULL DEFAULT FALSE,
    ward_number INT,
    ward_name TEXT,
    neighbourhood_name TEXT,
    igspace INT NOT NULL DEFAULT 0,
    tgspace INT NOT NULL DEFAULT 0,
    pgspace INT NOT NULL DEFAULT 0,
    kgspace INT NOT NULL DEFAULT 0,
    sgspace INT NOT NULL DEFAULT 0,
    totspace INT NOT NULL DEFAULT 0,
    subsidy BOOLEAN NOT NULL DEFAULT FALSE,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_civic_cc_ward ON civic_childcare_centres (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_cc_nbhd ON civic_childcare_centres (neighbourhood_name);

CREATE TABLE IF NOT EXISTS civic_schools (
    school_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    school_type TEXT NOT NULL,
    school_level TEXT NOT NULL,
    board TEXT NOT NULL,
    address TEXT NOT NULL,
    ward_number INT,
    ward_name TEXT,
    neighbourhood_name TEXT,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_civic_sch_ward ON civic_schools (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_sch_nbhd ON civic_schools (neighbourhood_name);

CREATE TABLE IF NOT EXISTS civic_library_branches (
    branch_code TEXT PRIMARY KEY,
    branch_name TEXT NOT NULL,
    tier TEXT NOT NULL,
    address TEXT NOT NULL,
    ward_number INT,
    ward_name TEXT,
    neighbourhood_name TEXT,
    square_footage INT,
    workstations INT,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_civic_lib_ward ON civic_library_branches (ward_number);

CREATE TABLE IF NOT EXISTS civic_library_annual (
    year INT NOT NULL,
    branch_code TEXT NOT NULL,
    branch_name TEXT NOT NULL,
    circulation INT NOT NULL DEFAULT 0,
    visits INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, branch_code)
);
CREATE INDEX IF NOT EXISTS idx_civic_lib_ann_yr ON civic_library_annual (year);

CREATE TABLE IF NOT EXISTS civic_council_member_votes (
    term TEXT NOT NULL,
    councillor_name TEXT NOT NULL,
    total_votes INT NOT NULL DEFAULT 0,
    yes_votes INT NOT NULL DEFAULT 0,
    no_votes INT NOT NULL DEFAULT 0,
    absent_votes INT NOT NULL DEFAULT 0,
    attendance_pct DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (term, councillor_name)
);

CREATE TABLE IF NOT EXISTS civic_council_votes_annual (
    year INT PRIMARY KEY,
    total_motions INT NOT NULL DEFAULT 0,
    total_ballots INT NOT NULL DEFAULT 0,
    yes_ballots INT NOT NULL DEFAULT 0,
    no_ballots INT NOT NULL DEFAULT 0,
    absent_ballots INT NOT NULL DEFAULT 0,
    attendance_pct DOUBLE PRECISION NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS civic_lobbyist_subjects (
    subject_category TEXT PRIMARY KEY,
    registration_count INT NOT NULL DEFAULT 0,
    active_count INT NOT NULL DEFAULT 0,
    communication_count INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS civic_lobbyist_annual (
    year INT PRIMARY KEY,
    registrations INT NOT NULL DEFAULT 0,
    communications INT NOT NULL DEFAULT 0
);
"""


def ensure_phase4_tables(conn: Any) -> None:
    """Create all Phase 4 Toronto civic tables idempotently."""
    with conn.cursor() as cur:
        cur.execute(_PHASE4_DDL)
    conn.commit()


def _clean_int(val: Any, default: int | None = None) -> int | None:
    if val is None:
        return default
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("na", "n/a", "null", "none", ""):
        return default
    try:
        f = float(s)
        return int(round(f)) if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _clean_float(val: Any, decimals: int = 2) -> float | None:
    f = _safe_float_opt(val)
    return round(f, decimals) if f is not None else None


def _upsert_receipt(
    cur: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    content_sha256: str,
    source_crs: str,
    quality_notes: str,
) -> None:
    cur.execute(
        """
        INSERT INTO datasets (
            dataset_id, provider, title, source_url, license,
            content_sha256, source_crs, retrieved_at, quality_notes
        )
        VALUES (%s, %s, %s, %s, 'Open Government Licence - Toronto', %s, %s, NOW(), %s)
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
        (dataset_id, provider, title, source_url, content_sha256, source_crs, quality_notes),
    )


def _spatial_join_points(
    cur: Any,
    points: dict[str, tuple[float, float]],
) -> dict[str, tuple[int | None, str | None, str | None]]:
    """Map point IDs (lon, lat) -> (ward_number, ward_name, neighbourhood_name) via PostGIS."""
    if not points:
        return {}
    ids = list(points.keys())
    lons = [points[k][0] for k in ids]
    lats = [points[k][1] for k in ids]
    cur.execute(
        """
        WITH pts AS (
            SELECT id,
                   ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952) AS geom
            FROM UNNEST(%s::text[], %s::double precision[], %s::double precision[]) AS t(id, lon, lat)
        )
        SELECT p.id,
               w.ward_number,
               w.ward_name,
               n.area_name AS neighbourhood_name
        FROM pts p
        LEFT JOIN toronto_wards w ON ST_Intersects(p.geom, w.geom_2952)
        LEFT JOIN toronto_neighbourhoods n ON ST_Intersects(p.geom, n.geom_2952)
        """,
        (ids, lons, lats),
    )
    out: dict[str, tuple[int | None, str | None, str | None]] = {}
    for r in cur.fetchall():
        pid = str(r["id"])
        if pid not in out:
            out[pid] = (
                int(r["ward_number"]) if r.get("ward_number") is not None else None,
                str(r["ward_name"]) if r.get("ward_name") else None,
                str(r["neighbourhood_name"]) if r.get("neighbourhood_name") else None,
            )
    return out


def _extract_lon_lat(row: dict[str, Any]) -> tuple[float | None, float | None]:
    geom_raw = row.get("geometry")
    if isinstance(geom_raw, str) and geom_raw.strip():
        try:
            geom_raw = json.loads(geom_raw)
        except Exception:
            geom_raw = None
    if isinstance(geom_raw, dict):
        coords = geom_raw.get("coordinates")
        if geom_raw.get("type") == "MultiPoint" and isinstance(coords, list) and coords:
            coords = coords[0]
        if isinstance(coords, list) and len(coords) >= 2:
            lx = _safe_float_opt(coords[0])
            ly = _safe_float_opt(coords[1])
            if lx is not None and ly is not None and -80.5 <= lx <= -78.5 and 43.2 <= ly <= 44.5:
                return lx, ly
    lx = _safe_float_opt(row.get("Long") or row.get("LONGITUDE") or row.get("longitude") or row.get("lon"))
    ly = _safe_float_opt(row.get("Lat") or row.get("LATITUDE") or row.get("latitude") or row.get("lat"))
    if lx is not None and ly is not None and -80.5 <= lx <= -78.5 and 43.2 <= ly <= 44.5:
        return lx, ly
    return None, None


def sync_toronto_finances(dsn: str | None = None) -> dict[str, Any]:
    """Sync Official City of Toronto Operating Budget Program Summary (2019–2026)."""
    import openpyxl

    hasher = hashlib.sha256()
    agg: dict[tuple[int, str, str, str, str], float] = defaultdict(float)
    synced_years: list[int] = []

    with httpx.Client(timeout=45.0, follow_redirects=True) as client:
        pkg = client.get(
            TORONTO_CKAN_PKG_URL,
            params={"id": "budget-operating-budget-program-summary-by-expenditure-category"},
        )
        pkg.raise_for_status()
        resources = (pkg.json().get("result") or {}).get("resources") or []

        for res in resources:
            rname = str(res.get("name") or "").strip()
            fmt = str(res.get("format") or "").upper()
            url = str(res.get("url") or "").strip()
            m_yr = re.search(r"(201[9]|202\d|203\d)", rname)
            if not m_yr or fmt not in ("XLSX", "XLS") or not url:
                continue
            yr = int(m_yr.group(1))
            if yr in synced_years:
                continue
            resp = client.get(url)
            resp.raise_for_status()
            hasher.update(resp.content)
            synced_years.append(yr)

            wb = openpyxl.load_workbook(io.BytesIO(resp.content), read_only=True, data_only=True)
            chosen_sheet = next(
                (s for s in wb.sheetnames if s.strip().lower() in ("open data", str(yr))),
                next((s for s in wb.sheetnames if not s.startswith("_")), wb.sheetnames[0]),
            )
            ws = wb[chosen_sheet]
            headers: list[str] = []
            for idx, row in enumerate(ws.iter_rows(values_only=True)):
                if idx == 0:
                    headers = [str(c or "").strip().lower() for c in row]
                    continue
                if not row or len(row) < 5:
                    continue
                # Locate columns dynamically
                def _col(names: tuple[str, ...], fallback_idx: int) -> Any:
                    for nm in names:
                        if nm in headers:
                            pos = headers.index(nm)
                            if pos < len(row):
                                return row[pos]
                    return row[fallback_idx] if fallback_idx < len(row) else None

                prog = str(_col(("program",), 0) or "").strip()
                svc = str(_col(("service",), 1) or "General").strip()
                er_raw = str(_col(("expense/revenue",), 3) or "").strip()
                cat_name = str(_col(("category name",), 4) or "Other").strip()
                amt_raw = _col((str(yr), "amount", "budget"), 7)
                if not prog or prog.lower() in ("total", "grand total"):
                    continue
                amt = _safe_float_opt(amt_raw)
                if amt is None:
                    continue
                cat_type = "Revenue" if "rev" in er_raw.lower() else "Expense"
                agg[(yr, prog, svc, cat_type, cat_name)] += amt
            wb.close()

    if not agg:
        raise RuntimeError("Toronto Operating Budget XLSX sync produced 0 rows.")

    digest = hasher.hexdigest()
    with get_connection(dsn) as conn:
        ensure_phase4_tables(conn)
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_operating_budget")
            cur.executemany(
                """
                INSERT INTO civic_operating_budget (
                    year, program, service, category_type, category_name, amount_cad
                )
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                [(k[0], k[1], k[2], k[3], k[4], round(v, 2)) for k, v in agg.items()],
            )
            _upsert_receipt(
                cur,
                dataset_id="toronto-operating-budget",
                provider="City of Toronto Financial Planning",
                title="Approved Operating Budget Program Summary (2019–2026)",
                source_url=OPERATING_BUDGET_SOURCE_URL,
                content_sha256=digest,
                source_crs="Citywide Program",
                quality_notes=f"{len(agg):,} aggregated operating budget lines across years {sorted(synced_years)}",
            )
        conn.commit()

    return {
        "years": sorted(synced_years),
        "operating_rows": len(agg),
        "sha256_prefix": digest[:16],
    }


def sync_toronto_education(dsn: str | None = None) -> dict[str, Any]:
    """Sync Licensed Child Care Centres, Schools & Toronto Public Library branches/usage."""
    with httpx.Client(timeout=45.0, follow_redirects=True) as client:
        # 1. Childcare Centres CSV dump
        cc_resp = client.get(f"{TORONTO_DUMP_URL}69403dde-a0b3-491d-9451-2338806a3bf0", params={"format": "csv"})
        cc_resp.raise_for_status()
        cc_digest = hashlib.sha256(cc_resp.content).hexdigest()

        # 2. Schools CSV dump
        sch_resp = client.get(f"{TORONTO_DUMP_URL}02ef7447-54d9-4aa7-b76d-8ef8138ac546", params={"format": "csv"})
        sch_resp.raise_for_status()
        sch_digest = hashlib.sha256(sch_resp.content).hexdigest()

        # 3. Library Branches CSV dump
        lb_resp = client.get(f"{TORONTO_DUMP_URL}7420a950-e62b-41da-826c-32d31c46e8f8", params={"format": "csv"})
        lb_resp.raise_for_status()
        lb_digest = hashlib.sha256(lb_resp.content).hexdigest()

        # 4. Library Circulation & Visits CSV dumps
        lc_resp = client.get(f"{TORONTO_DUMP_URL}18e9b8ba-b4b1-4a2d-8e56-0fffab64c525", params={"format": "csv"})
        lc_resp.raise_for_status()
        lv_resp = client.get(f"{TORONTO_DUMP_URL}e1a183c8-266f-4643-af92-c618c0764f13", params={"format": "csv"})
        lv_resp.raise_for_status()
        lu_digest = hashlib.sha256(lc_resp.content + lv_resp.content).hexdigest()

    # Parse Childcare
    cc_rows: dict[str, dict[str, Any]] = {}
    cc_pts: dict[str, tuple[float, float]] = {}
    for r in csv.DictReader(io.StringIO(cc_resp.content.decode("utf-8-sig", errors="replace"))):
        cid = str(r.get("LOC_ID") or r.get("_id") or "").strip()
        name = str(r.get("LOC_NAME") or "").strip()
        if not cid or not name:
            continue
        lon, lat = _extract_lon_lat(r)
        if lon is not None and lat is not None:
            cc_pts[cid] = (lon, lat)
        raw_ward = _clean_int(r.get("ward"))
        if raw_ward is not None and not (1 <= raw_ward <= 25):
            raw_ward = None
        cc_rows[cid] = {
            "cid": cid,
            "name": name,
            "addr": str(r.get("ADDRESS") or "").strip(),
            "auspice": str(r.get("AUSPICE") or "Other").strip(),
            "cwelcc": str(r.get("cwelcc_flag") or "").strip().upper() == "Y",
            "ward": raw_ward,
            "ig": _clean_int(r.get("IGSPACE"), 0) or 0,
            "tg": _clean_int(r.get("TGSPACE"), 0) or 0,
            "pg": _clean_int(r.get("PGSPACE"), 0) or 0,
            "kg": _clean_int(r.get("KGSPACE"), 0) or 0,
            "sg": _clean_int(r.get("SGSPACE"), 0) or 0,
            "tot": _clean_int(r.get("TOTSPACE"), 0) or 0,
            "subsidy": str(r.get("subsidy") or "").strip().upper() == "Y",
            "lon": lon,
            "lat": lat,
        }

    # Parse Schools
    sch_rows: dict[str, dict[str, Any]] = {}
    sch_pts: dict[str, tuple[float, float]] = {}
    for r in csv.DictReader(io.StringIO(sch_resp.content.decode("utf-8-sig", errors="replace"))):
        sid = str(r.get("GEO_ID") or r.get("OBJECTID") or r.get("_id") or "").strip()
        name = str(r.get("NAME") or "").strip()
        if not sid or not name:
            continue
        lon, lat = _extract_lon_lat(r)
        if lon is not None and lat is not None:
            sch_pts[sid] = (lon, lat)
        lvl = str(r.get("SCHOOL_LEVEL") or "").strip()
        brd = str(r.get("BOARD_NAME") or "").strip()
        sch_rows[sid] = {
            "sid": sid,
            "name": name.title() if name.isupper() else name,
            "stype": str(r.get("SCHOOL_TYPE_DESC") or r.get("SCHOOL_TYPE") or "Other").strip(),
            "slevel": "Unspecified" if not lvl or lvl.lower() == "none" else lvl,
            "board": "Private / Independent" if not brd or brd.lower() == "none" else brd,
            "addr": str(r.get("ADDRESS_FULL") or r.get("SOURCE_ADDRESS") or "").strip(),
            "lon": lon,
            "lat": lat,
        }

    # Parse Library Branches
    lb_rows: dict[str, dict[str, Any]] = {}
    lb_pts: dict[str, tuple[float, float]] = {}
    for r in csv.DictReader(io.StringIO(lb_resp.content.decode("utf-8-sig", errors="replace"))):
        bcode = str(r.get("BranchCode") or "").strip()
        bname = str(r.get("BranchName") or "").strip()
        phys = _clean_int(r.get("PhysicalBranch"), 1)
        if not bcode or not bname or phys == 0:
            continue
        lon, lat = _extract_lon_lat(r)
        if lon is not None and lat is not None:
            lb_pts[bcode] = (lon, lat)
        ward_raw = _clean_int(r.get("WardNo"))
        if ward_raw is not None and not (1 <= ward_raw <= 25):
            ward_raw = None
        lb_rows[bcode] = {
            "code": bcode,
            "name": bname,
            "tier": str(r.get("Service Tier") or "NL").strip(),
            "addr": str(r.get("Address") or "").strip(),
            "ward": ward_raw,
            "ward_name": str(r.get("WardName") or "").strip() or None,
            "nbhd": str(r.get("NBHDName") or "").strip() or None,
            "sqft": _clean_int(r.get("SquareFootage")),
            "wk": _clean_int(r.get("Workstations")),
            "lon": lon,
            "lat": lat,
        }

    # Parse Library Annual Circulation & Visits
    lib_ann: dict[tuple[int, str], dict[str, int]] = defaultdict(lambda: {"circ": 0, "visits": 0})
    for r in csv.DictReader(io.StringIO(lc_resp.content.decode("utf-8-sig", errors="replace"))):
        yr = _clean_int(r.get("Year"))
        bcode = str(r.get("BranchCode") or "").strip()
        val = _clean_int(r.get("Circulation"), 0) or 0
        if yr and yr >= 2016 and bcode:
            lib_ann[(yr, bcode)]["circ"] += val
    for r in csv.DictReader(io.StringIO(lv_resp.content.decode("utf-8-sig", errors="replace"))):
        yr = _clean_int(r.get("Year"))
        bcode = str(r.get("BranchCode") or "").strip()
        val = _clean_int(r.get("Visits"), 0) or 0
        if yr and yr >= 2016 and bcode:
            lib_ann[(yr, bcode)]["visits"] += val

    with get_connection(dsn) as conn:
        ensure_phase4_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT ward_number, ward_name FROM toronto_wards")
            ward_names = {int(r["ward_number"]): str(r["ward_name"]) for r in cur.fetchall()}

            cc_geo = _spatial_join_points(cur, cc_pts)
            sch_geo = _spatial_join_points(cur, sch_pts)
            lb_geo = _spatial_join_points(cur, lb_pts)

            cur.execute(
                "TRUNCATE TABLE civic_childcare_centres, civic_schools, civic_library_branches, civic_library_annual"
            )
            cur.executemany(
                """
                INSERT INTO civic_childcare_centres (
                    centre_id, name, address, auspice, cwelcc_flag,
                    ward_number, ward_name, neighbourhood_name,
                    igspace, tgspace, pgspace, kgspace, sgspace, totspace,
                    subsidy, lon, lat
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        c["cid"],
                        c["name"],
                        c["addr"],
                        c["auspice"],
                        c["cwelcc"],
                        (cc_geo.get(c["cid"]) or (None, None, None))[0] or c["ward"],
                        (cc_geo.get(c["cid"]) or (None, None, None))[1] or ward_names.get(c["ward"]),
                        (cc_geo.get(c["cid"]) or (None, None, None))[2],
                        c["ig"],
                        c["tg"],
                        c["pg"],
                        c["kg"],
                        c["sg"],
                        c["tot"],
                        c["subsidy"],
                        c["lon"],
                        c["lat"],
                    )
                    for c in cc_rows.values()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_schools (
                    school_id, name, school_type, school_level, board, address,
                    ward_number, ward_name, neighbourhood_name, lon, lat
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        s["sid"],
                        s["name"],
                        s["stype"],
                        s["slevel"],
                        s["board"],
                        s["addr"],
                        (sch_geo.get(s["sid"]) or (None, None, None))[0],
                        (sch_geo.get(s["sid"]) or (None, None, None))[1],
                        (sch_geo.get(s["sid"]) or (None, None, None))[2],
                        s["lon"],
                        s["lat"],
                    )
                    for s in sch_rows.values()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_library_branches (
                    branch_code, branch_name, tier, address,
                    ward_number, ward_name, neighbourhood_name,
                    square_footage, workstations, lon, lat
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        b["code"],
                        b["name"],
                        b["tier"],
                        b["addr"],
                        (lb_geo.get(b["code"]) or (None, None, None))[0] or b["ward"],
                        (lb_geo.get(b["code"]) or (None, None, None))[1] or b["ward_name"] or ward_names.get(b["ward"]),
                        (lb_geo.get(b["code"]) or (None, None, None))[2] or b["nbhd"],
                        b["sqft"],
                        b["wk"],
                        b["lon"],
                        b["lat"],
                    )
                    for b in lb_rows.values()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_library_annual (year, branch_code, branch_name, circulation, visits)
                VALUES (%s,%s,%s,%s,%s)
                """,
                [
                    (
                        yr,
                        bcode,
                        (lb_rows.get(bcode) or {}).get("name") or bcode,
                        vals["circ"],
                        vals["visits"],
                    )
                    for (yr, bcode), vals in lib_ann.items()
                ],
            )

            _upsert_receipt(
                cur,
                dataset_id="toronto-childcare-centres",
                provider="City of Toronto Children's Services",
                title="Licensed Child Care Centres & CWELCC Participation",
                source_url=CHILDCARE_SOURCE_URL,
                content_sha256=cc_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(cc_rows):,} licensed centres mapped to Toronto wards & neighbourhoods",
            )
            _upsert_receipt(
                cur,
                dataset_id="toronto-school-locations",
                provider="City of Toronto Open Data",
                title="School Locations: All Types (Public, Catholic, French, Private)",
                source_url=SCHOOLS_SOURCE_URL,
                content_sha256=sch_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(sch_rows):,} school locations mapped to wards & neighbourhoods",
            )
            _upsert_receipt(
                cur,
                dataset_id="toronto-library-branches",
                provider="Toronto Public Library",
                title="Library Branch General Information",
                source_url=LIBRARY_BRANCH_SOURCE_URL,
                content_sha256=lb_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(lb_rows):,} physical Toronto Public Library branches",
            )
            _upsert_receipt(
                cur,
                dataset_id="toronto-library-usage",
                provider="Toronto Public Library",
                title="Annual Library Circulation & Visits by Branch (2016–present)",
                source_url=LIBRARY_USAGE_SOURCE_URL,
                content_sha256=lu_digest,
                source_crs="Branch Code",
                quality_notes=f"{len(lib_ann):,} branch-year circulation & visit records",
            )
        conn.commit()

    return {
        "childcare_centres": len(cc_rows),
        "schools": len(sch_rows),
        "library_branches": len(lb_rows),
        "library_annual_rows": len(lib_ann),
        "sha256_prefix": cc_digest[:16],
    }


def _strip_utf8_bom_stream(stream: Any) -> Any:
    """Wrap a binary stream to strip an optional UTF-8 BOM so ElementTree iterparse succeeds."""
    first = stream.read(3)
    if first == b"\xef\xbb\xbf":
        return stream
    return io.BufferedReader(_PrefixRawStream(first, stream))


class _PrefixRawStream(io.RawIOBase):
    def __init__(self, prefix: bytes, inner: Any) -> None:
        self._buf = prefix
        self._inner = inner

    def readable(self) -> bool:
        return True

    def readinto(self, b: bytearray | memoryview) -> int:
        if self._buf:
            n = min(len(self._buf), len(b))
            b[:n] = self._buf[:n]
            self._buf = self._buf[n:]
            return n
        chunk = self._inner.read(len(b))
        if not chunk:
            return 0
        b[: len(chunk)] = chunk
        return len(chunk)


def sync_toronto_governance(dsn: str | None = None) -> dict[str, Any]:
    """Sync Toronto City Council Voting Records (2018–2030) & Lobbyist Registry."""
    council_hasher = hashlib.sha256()
    member_stats: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"total": 0, "yes": 0, "no": 0, "absent": 0}
    )
    annual_stats: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"motions": set(), "total": 0, "yes": 0, "no": 0, "absent": 0}
    )

    lobby_subj: dict[str, dict[str, int]] = defaultdict(
        lambda: {"regs": 0, "active": 0, "comms": 0}
    )
    lobby_ann: dict[int, dict[str, int]] = defaultdict(lambda: {"regs": 0, "comms": 0})

    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        # 1. Council voting records (discover 2018-2022, 2022-2026, 2026-2030 datastore dumps)
        pkg = client.get(
            TORONTO_CKAN_PKG_URL,
            params={"id": "members-of-toronto-city-council-voting-record"},
        )
        pkg.raise_for_status()
        resources = (pkg.json().get("result") or {}).get("resources") or []
        target_terms = ("2026-2030", "2022-2026", "2018-2022")
        for res in resources:
            rname = str(res.get("name") or "")
            if not res.get("datastore_active"):
                continue
            if not any(t in rname for t in target_terms):
                continue
            rid = str(res.get("id") or "")
            csv_resp = client.get(f"{TORONTO_DUMP_URL}{rid}", params={"format": "csv"})
            csv_resp.raise_for_status()
            council_hasher.update(csv_resp.content[:16384])

            for r in csv.DictReader(io.StringIO(csv_resp.content.decode("utf-8-sig", errors="replace"))):
                term = str(r.get("Term") or "").strip() or "2022-2026"
                fname = str(r.get("First Name") or "").strip()
                lname = str(r.get("Last Name") or "").strip()
                cname = f"{fname} {lname}".strip()
                vote = str(r.get("Vote") or "").strip().lower()
                dt_str = str(r.get("Date/Time") or "").strip()
                item_key = f"{r.get('Agenda Item #') or ''}:{dt_str[:16]}:{r.get('Vote Description') or ''}"
                if not cname:
                    continue
                ms = member_stats[(term, cname)]
                ms["total"] += 1
                if vote.startswith("yes"):
                    ms["yes"] += 1
                elif vote.startswith("no"):
                    ms["no"] += 1
                else:
                    ms["absent"] += 1

                m_yr = re.match(r"^(\d{4})", dt_str)
                if m_yr:
                    yr = int(m_yr.group(1))
                    if 2016 <= yr <= 2030:
                        ast = annual_stats[yr]
                        ast["motions"].add(item_key)
                        ast["total"] += 1
                        if vote.startswith("yes"):
                            ast["yes"] += 1
                        elif vote.startswith("no"):
                            ast["no"] += 1
                        else:
                            ast["absent"] += 1

        # 2. Lobbyist Registry Activity ZIP
        lpkg = client.get(TORONTO_CKAN_PKG_URL, params={"id": "lobbyist-registry"})
        lpkg.raise_for_status()
        lres = (lpkg.json().get("result") or {}).get("resources") or []
        lurl = next(
            (str(r.get("url") or "") for r in lres if str(r.get("format") or "").upper() == "ZIP" and r.get("url")),
            "",
        )
        if not lurl:
            raise RuntimeError("No ZIP resource found in Toronto lobbyist-registry package.")
        lresp = client.get(lurl)
        lresp.raise_for_status()
        lobby_digest = hashlib.sha256(lresp.content).hexdigest()

    # Stream-parse XML files inside Lobbyist ZIP
    with zipfile.ZipFile(io.BytesIO(lresp.content)) as zf:
        for zname in zf.namelist():
            if not zname.lower().endswith(".xml"):
                continue
            with zf.open(zname) as raw_stream:
                clean_stream = _strip_utf8_bom_stream(raw_stream)
                for _ev, elem in ET.iterparse(clean_stream, events=("end",)):
                    if elem.tag == "SM":
                        status = (elem.findtext("Status") or "").strip()
                        is_active = status.lower() == "active"
                        sm_raw = (elem.findtext("SubjectMatter") or "Other").strip()
                        subjects = [s.strip() for s in sm_raw.split(";") if s.strip()] or ["Other"]
                        init_dt = (elem.findtext("InitialApprovalDate") or elem.findtext("EffectiveDate") or "").strip()
                        m_yr = re.match(r"^(\d{4})", init_dt)
                        if m_yr:
                            yr = int(m_yr.group(1))
                            if 2016 <= yr <= 2030:
                                lobby_ann[yr]["regs"] += 1

                        comms = elem.findall(".//Communication")
                        valid_comms = 0
                        for cm in comms:
                            cdate = (cm.findtext("CommunicationDate") or "").strip()
                            if not cdate:
                                continue
                            valid_comms += 1
                            cm_yr = re.match(r"^(\d{4})", cdate)
                            if cm_yr:
                                cyr = int(cm_yr.group(1))
                                if 2016 <= cyr <= 2030:
                                    lobby_ann[cyr]["comms"] += 1

                        for subj in subjects:
                            rec = lobby_subj[subj]
                            rec["regs"] += 1
                            if is_active:
                                rec["active"] += 1
                            rec["comms"] += valid_comms
                        elem.clear()

    council_digest = council_hasher.hexdigest()
    with get_connection(dsn) as conn:
        ensure_phase4_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                "TRUNCATE TABLE civic_council_member_votes, civic_council_votes_annual, civic_lobbyist_subjects, civic_lobbyist_annual"
            )
            cur.executemany(
                """
                INSERT INTO civic_council_member_votes (
                    term, councillor_name, total_votes, yes_votes, no_votes, absent_votes, attendance_pct
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        term,
                        cname,
                        st["total"],
                        st["yes"],
                        st["no"],
                        st["absent"],
                        round(((st["yes"] + st["no"]) / max(st["total"], 1)) * 100.0, 1),
                    )
                    for (term, cname), st in member_stats.items()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_council_votes_annual (
                    year, total_motions, total_ballots, yes_ballots, no_ballots, absent_ballots, attendance_pct
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        yr,
                        len(st["motions"]),
                        st["total"],
                        st["yes"],
                        st["no"],
                        st["absent"],
                        round(((st["yes"] + st["no"]) / max(st["total"], 1)) * 100.0, 1),
                    )
                    for yr, st in sorted(annual_stats.items())
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_lobbyist_subjects (
                    subject_category, registration_count, active_count, communication_count
                )
                VALUES (%s,%s,%s,%s)
                """,
                [
                    (subj, st["regs"], st["active"], st["comms"])
                    for subj, st in lobby_subj.items()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_lobbyist_annual (year, registrations, communications)
                VALUES (%s,%s,%s)
                """,
                [
                    (yr, st["regs"], st["comms"])
                    for yr, st in sorted(lobby_ann.items())
                ],
            )

            _upsert_receipt(
                cur,
                dataset_id="toronto-council-voting-record",
                provider="City of Toronto City Clerk's Office",
                title="Members of Toronto City Council Voting Record (2018–present)",
                source_url=COUNCIL_VOTES_SOURCE_URL,
                content_sha256=council_digest,
                source_crs="City Council Roll-Call",
                quality_notes=f"{len(member_stats)} councillor-term summaries across {len(annual_stats)} years",
            )
            _upsert_receipt(
                cur,
                dataset_id="toronto-lobbyist-registry",
                provider="Toronto Lobbyist Registrar",
                title="Toronto Lobbyist Registry Activity (Active & Closed)",
                source_url=LOBBYIST_SOURCE_URL,
                content_sha256=lobby_digest,
                source_crs="Citywide Registry",
                quality_notes=f"{len(lobby_subj)} subject categories, {sum(v['comms'] for v in lobby_subj.values()):,} logged communications",
            )
        conn.commit()

    return {
        "council_member_terms": len(member_stats),
        "council_years": len(annual_stats),
        "lobbyist_subjects": len(lobby_subj),
        "lobbyist_communications": sum(v["comms"] for v in lobby_subj.values()),
        "council_sha256_prefix": council_digest[:16],
        "lobbyist_sha256_prefix": lobby_digest[:16],
    }


def _ensure_phase4_bootstrapped(dsn: str | None, table_name: str, sync_fn: Any) -> None:
    try:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
                if (cur.fetchone() or {}).get("reg"):
                    cur.execute(f"SELECT COUNT(*)::int AS c FROM {table_name}")
                    if int((cur.fetchone() or {}).get("c") or 0) > 0:
                        return
    except Exception:
        return
    try:
        sync_fn(dsn=dsn)
    except Exception:
        pass


def get_pillar_finances(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Toronto Operating Budget (Expenses & Revenues) + 10-Year Capital Plan."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        if jur.get("province_code") == "ON":
            from world_engine.core.phase_on1_multicity import get_ontario_finances_pillar
            return get_ontario_finances_pillar(jur, year_from=year_from, year_to=year_to, dsn=dsn)
        return build_planned_pillar_response("finances", jur)

    _ensure_phase4_bootstrapped(dsn, "civic_operating_budget", sync_toronto_finances)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(cur, ("toronto-operating-budget", "toronto-capital-budget"))
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            cur.execute("SELECT to_regclass('public.civic_operating_budget') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("finances", jur)

            y0, y1, yr_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_operating_budget WHERE year >= %s",
                year_from,
                year_to,
                label="Operating Budget",
            )

            cur.execute(
                """
                SELECT year,
                       COALESCE(SUM(CASE WHEN category_type = 'Expense' THEN amount_cad ELSE 0 END), 0)::float AS gross_expenses_cad,
                       COALESCE(SUM(CASE WHEN category_type = 'Revenue' THEN ABS(amount_cad) ELSE 0 END), 0)::float AS total_revenues_cad,
                       COALESCE(SUM(CASE WHEN category_type = 'Revenue' AND (
                           category_name ILIKE '%%User Fee%%'
                           OR category_name ILIKE '%%Subsid%%'
                       ) THEN ABS(amount_cad) ELSE 0 END), 0)::float AS subsidies_fees_cad
                FROM civic_operating_budget
                GROUP BY year
                ORDER BY year
                """
            )
            operating_annual: list[dict[str, Any]] = []
            for r in cur.fetchall():
                exp = float(r["gross_expenses_cad"] or 0.0)
                rev = float(r["total_revenues_cad"] or 0.0)
                sf = float(r["subsidies_fees_cad"] or 0.0)
                operating_annual.append(
                    {
                        "year": int(r["year"]),
                        "gross_expenses_b": round(exp / 1e9, 3),
                        "revenue_offsets_b": round(rev / 1e9, 3),
                        "net_tax_supported_b": round(sf / 1e9, 3),
                    }
                )

            focus_yr = y1 if y1 is not None else (operating_annual[-1]["year"] if operating_annual else 2026)
            cur.execute(
                """
                SELECT program,
                       COALESCE(SUM(CASE WHEN category_type = 'Expense' THEN amount_cad ELSE 0 END), 0)::float AS expenses_cad,
                       COALESCE(SUM(CASE WHEN category_type = 'Revenue' THEN ABS(amount_cad) ELSE 0 END), 0)::float AS revenue_cad
                FROM civic_operating_budget
                WHERE year = %s
                GROUP BY program
                ORDER BY expenses_cad DESC
                """,
                (focus_yr,),
            )
            operating_by_program = [
                {
                    "program": r["program"],
                    "expenses_m": round(float(r["expenses_cad"] or 0.0) / 1e6, 2),
                    "revenue_m": round(float(r["revenue_cad"] or 0.0) / 1e6, 2),
                    "net_m": round((float(r["expenses_cad"] or 0.0) - float(r["revenue_cad"] or 0.0)) / 1e6, 2),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT category_name,
                       COALESCE(SUM(amount_cad), 0)::float AS amount_cad
                FROM civic_operating_budget
                WHERE year = %s AND category_type = 'Expense'
                GROUP BY category_name
                ORDER BY amount_cad DESC
                LIMIT 10
                """,
                (focus_yr,),
            )
            operating_by_category = [
                {
                    "category_name": r["category_name"],
                    "amount_m": round(float(r["amount_cad"] or 0.0) / 1e6, 1),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT program_name,
                       ROUND((SUM(amount_thousands_cad) / 1000.0)::numeric, 1)::float AS total_m
                FROM civic_capital_budget
                GROUP BY program_name
                ORDER BY total_m DESC
                LIMIT 15
                """
            )
            capital_by_program = [dict(r) for r in cur.fetchall()]
            cap_total_b = round(sum(float(r["total_m"] or 0.0) for r in capital_by_program) / 1000.0, 2)
            # Recompute exact citywide capital total
            cur.execute("SELECT ROUND((COALESCE(SUM(amount_thousands_cad), 0) / 1000000.0)::numeric, 2)::float AS tot_b FROM civic_capital_budget")
            cap_total_b = float((cur.fetchone() or {}).get("tot_b") or cap_total_b)

    curr_ann = next((r for r in operating_annual if r["year"] == focus_yr), operating_annual[-1] if operating_annual else {})
    prev_ann = next((r for r in operating_annual if r["year"] == focus_yr - 1), None)
    gross_b = curr_ann.get("gross_expenses_b") or 0.0
    net_b = curr_ann.get("net_tax_supported_b") or 0.0
    gross_delta = _pct_delta(gross_b, prev_ann["gross_expenses_b"]) if prev_ann and prev_ann.get("gross_expenses_b") else None
    top_prog = operating_by_program[0] if operating_by_program else None

    area_note = (
        f"City of Toronto Operating & 10-Year Capital Budgets are citywide allocations (shown alongside {nbhd_name or f'Ward {ward_number}'})."
        if (nbhd_name or ward_number is not None)
        else "Citywide tax- and rate-supported Operating Budget alongside the 2026–2035 Capital Plan."
    )
    merged_note = _merge_notes(area_note, [yr_note] if yr_note else [])

    return {
        "pillar": "finances",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jur["jurisdiction_id"],
            "ward_number": ward_number,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "year_from": year_from,
            "year_to": year_to,
            "focus_year": focus_yr,
            "note": merged_note,
        },
        "kpis": [
            {
                "id": "fin_gross_operating",
                "label": f"Gross Operating ({focus_yr})",
                "display_value": f"${gross_b:.2f}B",
                "sublabel": f"Citywide approved operating expenditures across {len(operating_by_program)} programs",
                "delta_pct": gross_delta,
                "delta_hint": f"vs {focus_yr - 1}" if gross_delta is not None else None,
                "good_direction": "neutral",
                "provenance": _prov(receipts, "toronto-operating-budget", f"{focus_yr} Approved"),
            },
            {
                "id": "fin_net_tax",
                "label": "Subsidies & User Fees",
                "display_value": f"${net_b:.2f}B",
                "sublabel": f"Federal/Provincial subsidies + user fees (of ${curr_ann.get('revenue_offsets_b', 0.0):.2f}B total revenues)",
                "provenance": _prov(receipts, "toronto-operating-budget", f"{focus_yr} Approved"),
            },
            {
                "id": "fin_top_program",
                "label": "Largest Operating Program",
                "display_value": f"${(top_prog['expenses_m'] / 1000.0):.2f}B" if top_prog else "—",
                "sublabel": top_prog["program"] if top_prog else "Citywide programs",
                "provenance": _prov(receipts, "toronto-operating-budget", f"{focus_yr} Approved"),
            },
            {
                "id": "fin_capital_10yr",
                "label": "10-Year Capital Plan",
                "display_value": f"${cap_total_b:.2f}B",
                "sublabel": "2026–2035 Citywide Capital Budget & Plan",
                "provenance": _prov(receipts, "toronto-capital-budget", "2026–2035"),
            },
        ],
        "operating_annual": operating_annual,
        "operating_by_program": operating_by_program,
        "operating_by_category": operating_by_category,
        "capital_by_program": capital_by_program,
        "provenance": {
            "operating": _prov(receipts, "toronto-operating-budget", "2019–2026"),
            "capital": _prov(receipts, "toronto-capital-budget", "2026–2035"),
        },
    }


def get_pillar_education(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Licensed Childcare (CWELCC), Schools & Toronto Public Library Branches/Usage."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on2_municipal import MUNICIPAL_CITIES, get_municipal_education_pillar
        if jur["jurisdiction_id"] in MUNICIPAL_CITIES:
            return get_municipal_education_pillar(jur, ward_number=ward_number, dsn=dsn)
        return build_planned_pillar_response("education", jur)

    _ensure_phase4_bootstrapped(dsn, "civic_childcare_centres", sync_toronto_education)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                (
                    "toronto-childcare-centres",
                    "toronto-school-locations",
                    "toronto-library-branches",
                    "toronto-library-usage",
                ),
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)

            cur.execute("SELECT to_regclass('public.civic_childcare_centres') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("education", jur)

            lib_y0, lib_y1, lib_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_library_annual WHERE year >= %s",
                year_from,
                year_to,
                label="Library Usage",
            )

            # Childcare KPIs & age breakdown
            cur.execute(
                """
                SELECT COUNT(*)::int AS centres,
                       COALESCE(SUM(totspace), 0)::int AS total_spaces,
                       COUNT(*) FILTER (WHERE cwelcc_flag)::int AS cwelcc_centres,
                       COALESCE(SUM(totspace) FILTER (WHERE cwelcc_flag), 0)::int AS cwelcc_spaces,
                       COALESCE(SUM(igspace), 0)::int AS infant,
                       COALESCE(SUM(tgspace), 0)::int AS toddler,
                       COALESCE(SUM(pgspace), 0)::int AS preschool,
                       COALESCE(SUM(kgspace), 0)::int AS kindergarten,
                       COALESCE(SUM(sgspace), 0)::int AS school_age
                FROM civic_childcare_centres
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            cc_tot = cur.fetchone() or {}

            cur.execute(
                """
                SELECT auspice, COUNT(*)::int AS centres, COALESCE(SUM(totspace), 0)::int AS spaces
                FROM civic_childcare_centres
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY auspice
                ORDER BY spaces DESC
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            childcare_by_auspice = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(c.centre_id)::int AS centres,
                       COALESCE(SUM(c.totspace), 0)::int AS total_spaces,
                       COUNT(*) FILTER (WHERE c.cwelcc_flag)::int AS cwelcc_centres
                FROM toronto_wards w
                LEFT JOIN civic_childcare_centres c ON c.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY total_spaces DESC, w.ward_number
                """
            )
            childcare_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COUNT(c.centre_id)::int AS centres,
                       COALESCE(SUM(c.totspace), 0)::int AS total_spaces
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_childcare_centres c ON c.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY total_spaces DESC, n.area_name
                """
            )
            childcare_by_neighbourhood = [dict(r) for r in cur.fetchall()]

            # Schools
            cur.execute(
                """
                SELECT school_type, COUNT(*)::int AS schools
                FROM civic_schools
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY school_type
                ORDER BY schools DESC
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            schools_by_type = [dict(r) for r in cur.fetchall()]
            tot_schools = sum(int(r["schools"]) for r in schools_by_type)

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name, COUNT(s.school_id)::int AS schools
                FROM toronto_wards w
                LEFT JOIN civic_schools s ON s.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY schools DESC, w.ward_number
                """
            )
            schools_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name, COUNT(s.school_id)::int AS schools
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_schools s ON s.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY schools DESC
                """
            )
            schools_by_neighbourhood = [dict(r) for r in cur.fetchall()]

            # Libraries & usage
            cur.execute(
                """
                SELECT b.branch_code, b.branch_name, b.tier, b.address,
                       b.ward_number, b.ward_name, b.neighbourhood_name,
                       b.square_footage, b.workstations, b.lon, b.lat
                FROM civic_library_branches b
                WHERE (%s::text IS NOT NULL AND b.neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR b.ward_number = %s::int))
                ORDER BY b.branch_name
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            branches_table = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name, COUNT(b.branch_code)::int AS branches
                FROM toronto_wards w
                LEFT JOIN civic_library_branches b ON b.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY branches DESC, w.ward_number
                """
            )
            libraries_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name, COUNT(b.branch_code)::int AS branches
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_library_branches b ON b.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY branches DESC
                """
            )
            libraries_by_neighbourhood = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT a.year,
                       COALESCE(SUM(a.circulation), 0)::bigint AS circulation,
                       COALESCE(SUM(a.visits), 0)::bigint AS visits
                FROM civic_library_annual a
                JOIN civic_library_branches b ON b.branch_code = a.branch_code
                WHERE (%s::text IS NOT NULL AND b.neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR b.ward_number = %s::int))
                GROUP BY a.year
                ORDER BY a.year
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            library_annual = [
                {
                    "year": int(r["year"]),
                    "circulation": int(r["circulation"]),
                    "visits": int(r["visits"]),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT centre_id, name, address, auspice, cwelcc_flag,
                       ward_number, ward_name, neighbourhood_name,
                       igspace, tgspace, pgspace, totspace, subsidy, lon, lat
                FROM civic_childcare_centres
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                ORDER BY totspace DESC, name
                LIMIT 350
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            centres_table = [dict(r) for r in cur.fetchall()]

    tot_centres = int(cc_tot.get("centres") or 0)
    cwelcc_centres = int(cc_tot.get("cwelcc_centres") or 0)
    cwelcc_pct = round((cwelcc_centres / tot_centres) * 100.0, 1) if tot_centres > 0 else 0.0
    filtered_lib = [
        r for r in library_annual
        if (lib_y0 is None or r["year"] >= lib_y0) and (lib_y1 is None or r["year"] <= lib_y1)
    ]
    latest_lib = filtered_lib[-1] if filtered_lib else (library_annual[-1] if library_annual else {})

    childcare_age_breakdown = [
        {"group": "Infant (<18m)", "spaces": int(cc_tot.get("infant") or 0)},
        {"group": "Toddler (18–30m)", "spaces": int(cc_tot.get("toddler") or 0)},
        {"group": "Preschool", "spaces": int(cc_tot.get("preschool") or 0)},
        {"group": "Kindergarten", "spaces": int(cc_tot.get("kindergarten") or 0)},
        {"group": "School Age", "spaces": int(cc_tot.get("school_age") or 0)},
    ]

    map_points = [
        {
            "id": f"lib-{b['branch_code']}",
            "label": f"TPL: {b['branch_name']} ({b['tier']})",
            "category": "Library Branch",
            "lon": b["lon"],
            "lat": b["lat"],
        }
        for b in branches_table
        if b.get("lon") is not None and b.get("lat") is not None
    ]

    return {
        "pillar": "education",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jur["jurisdiction_id"],
            "ward_number": ward_number,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "year_from": year_from,
            "year_to": year_to,
            "note": lib_note,
        },
        "kpis": [
            {
                "id": "edu_childcare_spaces",
                "label": "Licensed Childcare Spaces",
                "display_value": f"{int(cc_tot.get('total_spaces') or 0):,}",
                "sublabel": f"{tot_centres:,} centres · {int(cc_tot.get('infant') or 0):,} infant + {int(cc_tot.get('toddler') or 0):,} toddler",
                "provenance": _prov(receipts, "toronto-childcare-centres", "Current registry"),
            },
            {
                "id": "edu_cwelcc",
                "label": "CWELCC ($10/day) Share",
                "display_value": f"{cwelcc_pct:.1f}%",
                "sublabel": f"{cwelcc_centres:,} of {tot_centres:,} centres enrolled ({int(cc_tot.get('cwelcc_spaces') or 0):,} spaces)",
                "provenance": _prov(receipts, "toronto-childcare-centres", "Current registry"),
            },
            {
                "id": "edu_schools",
                "label": "Schools Across Area",
                "display_value": f"{tot_schools:,}",
                "sublabel": "Public, Catholic, French & Private schools",
                "provenance": _prov(receipts, "toronto-school-locations", "Current inventory"),
            },
            {
                "id": "edu_libraries",
                "label": "TPL Branches & Visits",
                "display_value": f"{len(branches_table):,}",
                "sublabel": (
                    f"{int(latest_lib.get('visits') or 0):,} visits · {int(latest_lib.get('circulation') or 0):,} circ ({latest_lib.get('year')})"
                    if latest_lib
                    else "Toronto Public Library network"
                ),
                "provenance": _prov(receipts, "toronto-library-branches", "Current network"),
            },
        ],
        "childcare_by_ward": childcare_by_ward,
        "childcare_by_neighbourhood": childcare_by_neighbourhood,
        "childcare_age_breakdown": childcare_age_breakdown,
        "childcare_by_auspice": childcare_by_auspice,
        "schools_by_ward": schools_by_ward,
        "schools_by_neighbourhood": schools_by_neighbourhood,
        "schools_by_type": schools_by_type,
        "libraries_by_ward": libraries_by_ward,
        "libraries_by_neighbourhood": libraries_by_neighbourhood,
        "library_annual": library_annual,
        "centres_table": centres_table,
        "branches_table": branches_table,
        "map_points": map_points,
        "provenance": {
            "childcare": _prov(receipts, "toronto-childcare-centres", "Current registry"),
            "schools": _prov(receipts, "toronto-school-locations", "Current inventory"),
            "libraries": _prov(receipts, "toronto-library-branches", "Current network"),
            "library_usage": _prov(receipts, "toronto-library-usage", "2016–present"),
        },
    }


def get_pillar_governance(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """City Council Voting Records, Lobbyist Registry Activity & 25-Ward 311 Service Equity."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        return build_planned_pillar_response("governance", jur)

    _ensure_phase4_bootstrapped(dsn, "civic_council_member_votes", sync_toronto_governance)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                ("toronto-council-voting-record", "toronto-lobbyist-registry", "toronto-311-requests"),
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_ward is not None else ward_number

            cur.execute("SELECT to_regclass('public.civic_council_member_votes') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("governance", jur)

            cy0, cy1, cy_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_council_votes_annual WHERE year >= %s",
                year_from,
                year_to,
                label="Council Votes",
            )

            cur.execute(
                """
                SELECT year, total_motions, total_ballots, yes_ballots, no_ballots, absent_ballots, attendance_pct
                FROM civic_council_votes_annual
                ORDER BY year
                """
            )
            council_annual = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT term, councillor_name, total_votes, yes_votes, no_votes, absent_votes, attendance_pct
                FROM civic_council_member_votes
                ORDER BY (term = '2026-2030') DESC, (term = '2022-2026') DESC, attendance_pct DESC, councillor_name
                """
            )
            council_members = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT subject_category, registration_count, active_count, communication_count
                FROM civic_lobbyist_subjects
                ORDER BY communication_count DESC, registration_count DESC
                LIMIT 20
                """
            )
            lobbyist_subjects = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT year, registrations, communications
                FROM civic_lobbyist_annual
                ORDER BY year
                """
            )
            lobbyist_annual = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(SUM(registration_count), 0)::int AS tot_regs,
                       COALESCE(SUM(active_count), 0)::int AS active_regs,
                       COALESCE(SUM(communication_count), 0)::int AS tot_comms
                FROM civic_lobbyist_subjects
                """
            )
            lob_tot = cur.fetchone() or {"tot_regs": 0, "active_regs": 0, "tot_comms": 0}

            # 25-Ward 311 service closure equity
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.request_count), 0)::int AS total_311,
                       COALESCE(SUM(s.request_count) FILTER (WHERE s.status NOT IN ('Completed', 'Closed', 'Cancelled')), 0)::int AS open_311
                FROM toronto_wards w
                LEFT JOIN civic_311_monthly_summary s
                  ON s.ward_number = w.ward_number AND s.year >= 2016
                 AND (%s::int IS NULL OR s.year >= %s::int)
                 AND (%s::int IS NULL OR s.year <= %s::int)
                GROUP BY w.ward_number, w.ward_name
                ORDER BY w.ward_number
                """,
                (cy0, cy0, cy1, cy1),
            )
            ward_311_equity: list[dict[str, Any]] = []
            for r in cur.fetchall():
                tot = int(r["total_311"])
                opn = int(r["open_311"])
                closed = max(0, tot - opn)
                ward_311_equity.append(
                    {
                        "ward_number": int(r["ward_number"]),
                        "ward_name": r["ward_name"],
                        "total_311": tot,
                        "open_311": opn,
                        "closure_rate_pct": round((closed / tot) * 100.0, 1) if tot > 0 else 0.0,
                    }
                )

    filtered_cv = [
        r for r in council_annual
        if (cy0 is None or r["year"] >= cy0) and (cy1 is None or r["year"] <= cy1)
    ]
    tot_motions = sum(int(r["total_motions"]) for r in filtered_cv)
    tot_ballots = sum(int(r["total_ballots"]) for r in filtered_cv)
    present_ballots = sum(int(r["yes_ballots"]) + int(r["no_ballots"]) for r in filtered_cv)
    avg_att = round((present_ballots / tot_ballots) * 100.0, 1) if tot_ballots > 0 else 0.0

    tot_311_scope = sum(w["total_311"] for w in ward_311_equity if eff_ward is None or w["ward_number"] == eff_ward)
    open_311_scope = sum(w["open_311"] for w in ward_311_equity if eff_ward is None or w["ward_number"] == eff_ward)
    closure_pct = round(((tot_311_scope - open_311_scope) / tot_311_scope) * 100.0, 1) if tot_311_scope > 0 else 0.0
    top_subj = lobbyist_subjects[0] if lobbyist_subjects else None

    area_note = (
        f"311 closure equity highlights Ward {eff_ward}; Council voting & Lobbyist Registry metrics are citywide."
        if eff_ward is not None
        else "City Council roll-call voting (2018–present), Lobbyist Registry activity & 25-ward 311 closure equity."
    )
    merged_note = _merge_notes(area_note, [cy_note] if cy_note else [])

    return {
        "pillar": "governance",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jur["jurisdiction_id"],
            "ward_number": ward_number,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "year_from": year_from,
            "year_to": year_to,
            "note": merged_note,
        },
        "kpis": [
            {
                "id": "gov_council_votes",
                "label": "Council Roll-Call Motions",
                "display_value": f"{tot_motions:,}",
                "sublabel": f"{tot_ballots:,} member ballots · {avg_att:.1f}% vote attendance",
                "provenance": _prov(receipts, "toronto-council-voting-record", "2018–present"),
            },
            {
                "id": "gov_lobby_comms",
                "label": "Lobbyist Communications",
                "display_value": f"{int(lob_tot['tot_comms']):,}",
                "sublabel": f"{int(lob_tot['active_regs']):,} active / {int(lob_tot['tot_regs']):,} total subject filings",
                "provenance": _prov(receipts, "toronto-lobbyist-registry", "All recorded activity"),
            },
            {
                "id": "gov_top_subject",
                "label": "Top Lobbied Subject",
                "display_value": top_subj["subject_category"] if top_subj else "—",
                "sublabel": f"{int(top_subj['communication_count']):,} communications logged" if top_subj else "Registry subjects",
                "provenance": _prov(receipts, "toronto-lobbyist-registry", "All recorded activity"),
            },
            {
                "id": "gov_311_closure",
                "label": "311 Service Closure Rate",
                "display_value": f"{closure_pct:.1f}%",
                "sublabel": f"{open_311_scope:,} open of {tot_311_scope:,} requests",
                "provenance": _prov(receipts, "toronto-311-requests", "2016–2026"),
            },
        ],
        "council_annual": council_annual,
        "council_members": council_members,
        "lobbyist_subjects": lobbyist_subjects,
        "lobbyist_annual": lobbyist_annual,
        "ward_311_equity": ward_311_equity,
        "provenance": {
            "council": _prov(receipts, "toronto-council-voting-record", "2018–present"),
            "lobbyist": _prov(receipts, "toronto-lobbyist-registry", "All recorded activity"),
            "requests_311": _prov(receipts, "toronto-311-requests", "2016–2026"),
        },
    }
