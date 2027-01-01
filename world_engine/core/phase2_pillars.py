"""Phase 2 Official Civic Pillars: Public Safety (TPS) & Housing/Shelter (City of Toronto).

Pure httpx + psycopg + PostGIS SQL (zero heavy C geo binaries) so all endpoints and
scheduled syncs run both locally and inside Vercel Serverless Functions.
Zero synthetic data — 100% official TPS ArcGIS & City of Toronto CKAN data.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from typing import Any

import httpx

from world_engine.core.civic_dashboard import (
    _MONTH_LABELS,
    _get_dataset_receipts,
    _merge_notes,
    _prov,
    _resolve_dataset_years,
    _resolve_neighbourhood_ward,
)
from world_engine.core.jurisdictions import (
    DEFAULT_JURISDICTION_ID,
    build_planned_pillar_response,
    resolve_jurisdiction,
)
from world_engine.db import get_connection

TPS_MCI_QUERY_URL = (
    "https://services.arcgis.com/S9th0jAJ7bqgIRjw/arcgis/rest/services/"
    "Major_Crime_Indicators_Open_Data/FeatureServer/0/query"
)
TPS_MCI_SOURCE_URL = "https://open.toronto.ca/dataset/major-crime-indicators/"

SHELTER_FLOW_RES_ID = "fb32967d-ee16-4d46-a880-0614c18f2137"
SHELTER_FLOW_SOURCE_URL = "https://open.toronto.ca/dataset/toronto-shelter-system-flow/"

AFFORDABLE_PIPELINE_RES_ID = "1cef72d8-4bc0-4705-a4ba-998bcb4605ef"
AFFORDABLE_PIPELINE_SOURCE_URL = (
    "https://open.toronto.ca/dataset/upcoming-and-recently-completed-affordable-housing-units/"
)

SOCIAL_HOUSING_RES_ID = "f8d91828-86dd-42bd-bb0b-0a8e963b6a02"
SOCIAL_HOUSING_SOURCE_URL = (
    "https://open.toronto.ca/dataset/active-affordable-and-social-housing-units/"
)

CKAN_DATASTORE_URL = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/datastore_search"

_MONTH_NAME_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_PHASE2_DDL = """
CREATE TABLE IF NOT EXISTS civic_safety_monthly (
    year INT NOT NULL,
    month INT NOT NULL,
    category TEXT NOT NULL,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, month, category)
);
CREATE INDEX IF NOT EXISTS idx_civic_safety_ym ON civic_safety_monthly (year, month);

CREATE TABLE IF NOT EXISTS civic_safety_premises (
    year INT NOT NULL,
    premises_type TEXT NOT NULL,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, premises_type)
);

CREATE TABLE IF NOT EXISTS civic_safety_neighbourhood_annual (
    year INT NOT NULL,
    category TEXT NOT NULL,
    hood_158 TEXT NOT NULL,
    neighbourhood_name TEXT NOT NULL,
    ward_number INT,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, category, hood_158)
);
CREATE INDEX IF NOT EXISTS idx_civic_safety_nbhd_yr ON civic_safety_neighbourhood_annual (neighbourhood_name, year);
CREATE INDEX IF NOT EXISTS idx_civic_safety_ward_yr ON civic_safety_neighbourhood_annual (ward_number, year);

CREATE TABLE IF NOT EXISTS civic_shelter_flow (
    period_key TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    population_group TEXT NOT NULL,
    actively_homeless INT NOT NULL DEFAULT 0,
    newly_identified INT NOT NULL DEFAULT 0,
    moved_to_housing INT NOT NULL DEFAULT 0,
    returned_from_housing INT NOT NULL DEFAULT 0,
    returned_to_shelter INT NOT NULL DEFAULT 0,
    became_inactive INT NOT NULL DEFAULT 0,
    age_under_16 INT NOT NULL DEFAULT 0,
    age_16_24 INT NOT NULL DEFAULT 0,
    age_25_34 INT NOT NULL DEFAULT 0,
    age_35_44 INT NOT NULL DEFAULT 0,
    age_45_54 INT NOT NULL DEFAULT 0,
    age_55_64 INT NOT NULL DEFAULT 0,
    age_65_over INT NOT NULL DEFAULT 0,
    PRIMARY KEY (period_key, population_group)
);
CREATE INDEX IF NOT EXISTS idx_civic_shelter_ym ON civic_shelter_flow (year, month);

CREATE TABLE IF NOT EXISTS civic_affordable_housing_pipeline (
    project_id TEXT PRIMARY KEY,
    address TEXT NOT NULL,
    status TEXT NOT NULL,
    ward_number INT,
    neighbourhood_name TEXT,
    affordable_homes INT NOT NULL DEFAULT 0,
    rent_controlled_homes INT NOT NULL DEFAULT 0,
    rgi_homes INT NOT NULL DEFAULT 0,
    supportive_homes INT NOT NULL DEFAULT 0,
    market_rental_homes INT NOT NULL DEFAULT 0,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_civic_ahp_ward ON civic_affordable_housing_pipeline (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_ahp_nbhd ON civic_affordable_housing_pipeline (neighbourhood_name);

CREATE TABLE IF NOT EXISTS civic_social_housing_quarterly (
    quarter_label TEXT PRIMARY KEY,
    year INT NOT NULL,
    quarter_num INT NOT NULL,
    subsidized_units INT,
    affordable_units INT
);
"""


def ensure_phase2_tables(conn: Any) -> None:
    """Create the 6 Phase 2 civic tables idempotently."""
    with conn.cursor() as cur:
        cur.execute(_PHASE2_DDL)
    conn.commit()


def _parse_int_opt(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("n/a", "na", "null", "none", "nsa", "ns", ""):
        return None
    try:
        f = float(s)
        return int(round(f)) if math.isfinite(f) else None
    except (ValueError, TypeError):
        return None


def _parse_int_zero(val: Any) -> int:
    parsed = _parse_int_opt(val)
    return parsed if parsed is not None else 0


def _month_num(raw: Any) -> int | None:
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s.isdigit():
        m = int(s)
        return m if 1 <= m <= 12 else None
    return _MONTH_NAME_MAP.get(s)


def _arcgis_groupby(
    client: httpx.Client,
    where: str,
    group_by: str,
) -> list[dict[str, Any]]:
    stats = json.dumps(
        [{"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "cnt"}]
    )
    resp = client.get(
        TPS_MCI_QUERY_URL,
        params={
            "where": where,
            "groupByFieldsForStatistics": group_by,
            "outStatistics": stats,
            "f": "json",
        },
    )
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"TPS ArcGIS error: {data['error']}")
    return [dict(f.get("attributes") or {}) for f in (data.get("features") or [])]


def sync_public_safety_tps(dsn: str | None = None) -> dict[str, Any]:
    """Sync Toronto Police Service Major Crime Indicators (2016–present) via server-side aggregations."""
    monthly_raw: list[dict[str, Any]] = []
    premises_raw: list[dict[str, Any]] = []
    nbhd_raw: list[dict[str, Any]] = []

    with httpx.Client(timeout=25.0, follow_redirects=True) as client:
        monthly_raw = _arcgis_groupby(client, "OCC_YEAR >= 2016", "OCC_YEAR,OCC_MONTH,CSI_CATEGORY")
        premises_raw = _arcgis_groupby(client, "OCC_YEAR >= 2016", "OCC_YEAR,PREMISES_TYPE")
        cur_year = max(datetime.utcnow().year, 2026)
        for yr in range(2016, cur_year + 1):
            yr_rows = _arcgis_groupby(
                client,
                f"OCC_YEAR = {yr}",
                "OCC_YEAR,CSI_CATEGORY,HOOD_158,NEIGHBOURHOOD_158",
            )
            nbhd_raw.extend(yr_rows)

    if not monthly_raw:
        raise RuntimeError("TPS Major Crime Indicators ArcGIS returned 0 monthly rows.")

    digest = hashlib.sha256(
        json.dumps({"m": len(monthly_raw), "p": len(premises_raw), "n": nbhd_raw[:50]}, sort_keys=True).encode("utf-8")
    ).hexdigest()

    with get_connection(dsn) as conn:
        ensure_phase2_tables(conn)
        with conn.cursor() as cur:
            # Build 158-neighbourhood lookup: area_code -> (area_name, ward_number)
            cur.execute(
                """
                SELECT tn.area_code, tn.area_name,
                       (SELECT w.ward_number FROM toronto_wards w
                        WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w.geom_2952)
                        LIMIT 1) AS ward_number
                FROM toronto_neighbourhoods tn
                """
            )
            nb_by_code: dict[str, tuple[str, int | None]] = {}
            for r in cur.fetchall():
                code = str(r["area_code"] or "").zfill(3)
                nb_by_code[code] = (str(r["area_name"]), r["ward_number"])

            m_dedup: dict[tuple[int, int, str], int] = {}
            for r in monthly_raw:
                yr = _parse_int_opt(r.get("OCC_YEAR"))
                mo = _month_num(r.get("OCC_MONTH"))
                cat = str(r.get("CSI_CATEGORY") or "").strip() or "Other"
                cnt = _parse_int_zero(r.get("cnt"))
                if yr and mo and 2016 <= yr <= 2030 and cnt > 0:
                    key = (yr, mo, cat)
                    m_dedup[key] = m_dedup.get(key, 0) + cnt

            p_dedup: dict[tuple[int, str], int] = {}
            for r in premises_raw:
                yr = _parse_int_opt(r.get("OCC_YEAR"))
                prem = str(r.get("PREMISES_TYPE") or "").strip() or "Other"
                cnt = _parse_int_zero(r.get("cnt"))
                if yr and 2016 <= yr <= 2030 and cnt > 0:
                    key = (yr, prem)
                    p_dedup[key] = p_dedup.get(key, 0) + cnt

            n_dedup: dict[tuple[int, str, str], tuple[str, int | None, int]] = {}
            for r in nbhd_raw:
                yr = _parse_int_opt(r.get("OCC_YEAR"))
                cat = str(r.get("CSI_CATEGORY") or "").strip() or "Other"
                hood_raw = str(r.get("HOOD_158") or "").strip()
                cnt = _parse_int_zero(r.get("cnt"))
                if not yr or not (2016 <= yr <= 2030) or cnt <= 0:
                    continue
                if not hood_raw or hood_raw.upper() == "NSA" or not hood_raw.isdigit():
                    continue
                hood_code = hood_raw.zfill(3)
                mapped = nb_by_code.get(hood_code)
                if not mapped:
                    raw_nb = re.sub(r"\s*\(\d+\)\s*$", "", str(r.get("NEIGHBOURHOOD_158") or "")).strip()
                    if not raw_nb or raw_nb.upper() == "NSA":
                        continue
                    nb_name, ward_num = raw_nb, None
                else:
                    nb_name, ward_num = mapped
                key = (yr, cat, hood_code)
                prev = n_dedup.get(key)
                n_dedup[key] = (nb_name, ward_num, (prev[2] if prev else 0) + cnt)

            cur.execute("TRUNCATE TABLE civic_safety_monthly, civic_safety_premises, civic_safety_neighbourhood_annual")
            cur.executemany(
                "INSERT INTO civic_safety_monthly (year, month, category, incident_count) VALUES (%s,%s,%s,%s)",
                [(k[0], k[1], k[2], v) for k, v in m_dedup.items()],
            )
            cur.executemany(
                "INSERT INTO civic_safety_premises (year, premises_type, incident_count) VALUES (%s,%s,%s)",
                [(k[0], k[1], v) for k, v in p_dedup.items()],
            )
            cur.executemany(
                """
                INSERT INTO civic_safety_neighbourhood_annual
                    (year, category, hood_158, neighbourhood_name, ward_number, incident_count)
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                [(k[0], k[1], k[2], v[0], v[1], v[2]) for k, v in n_dedup.items()],
            )
            cur.execute(
                """
                INSERT INTO datasets (
                    dataset_id, provider, title, source_url, license,
                    content_sha256, source_crs, retrieved_at, quality_notes
                )
                VALUES (
                    'toronto-tps-major-crime',
                    'Toronto Police Service Open Data',
                    'Major Crime Indicators (2016–present)',
                    %s,
                    'Open Government Licence - Toronto',
                    %s,
                    '158 Neighbourhoods + Ward-linked',
                    NOW(),
                    %s
                )
                ON CONFLICT (dataset_id) DO UPDATE SET
                    source_url = EXCLUDED.source_url,
                    content_sha256 = EXCLUDED.content_sha256,
                    retrieved_at = NOW(),
                    quality_notes = EXCLUDED.quality_notes
                """,
                (
                    TPS_MCI_SOURCE_URL,
                    digest,
                    f"{len(m_dedup)} monthly rows, {len(n_dedup)} neighbourhood-year-category rows (2016–present)",
                ),
            )
        conn.commit()

    return {
        "dataset": "toronto-tps-major-crime",
        "monthly_rows": len(m_dedup),
        "premises_rows": len(p_dedup),
        "neighbourhood_rows": len(n_dedup),
        "sha256_prefix": digest[:16],
    }


def _fetch_ckan_records(client: httpx.Client, resource_id: str, limit: int = 2000) -> list[dict[str, Any]]:
    resp = client.get(CKAN_DATASTORE_URL, params={"resource_id": resource_id, "limit": limit})
    resp.raise_for_status()
    return list((resp.json().get("result") or {}).get("records") or [])


def sync_housing_toronto(dsn: str | None = None) -> dict[str, Any]:
    """Sync official Toronto Shelter System Flow, Affordable Housing Pipeline & Active Social Housing Units."""
    with httpx.Client(timeout=25.0, follow_redirects=True) as client:
        shelter_recs = _fetch_ckan_records(client, SHELTER_FLOW_RES_ID, limit=5000)
        pipeline_recs = _fetch_ckan_records(client, AFFORDABLE_PIPELINE_RES_ID, limit=2000)
        social_recs = _fetch_ckan_records(client, SOCIAL_HOUSING_RES_ID, limit=500)

    if not shelter_recs or not pipeline_recs:
        raise RuntimeError("Toronto Housing & Shelter CKAN feeds returned empty records.")

    sh_digest = hashlib.sha256(json.dumps(shelter_recs[:200], sort_keys=True, default=str).encode("utf-8")).hexdigest()
    hp_digest = hashlib.sha256(json.dumps(pipeline_recs[:200], sort_keys=True, default=str).encode("utf-8")).hexdigest()
    sc_digest = hashlib.sha256(json.dumps(social_recs, sort_keys=True, default=str).encode("utf-8")).hexdigest()

    # Parse Shelter System Flow ("Jan-18" -> period_key "2018-01")
    shelter_rows: dict[tuple[str, str], tuple[Any, ...]] = {}
    for r in shelter_recs:
        raw_dt = str(r.get("date(mmm-yy)") or "").strip()
        m = re.match(r"^([A-Za-z]{3})-(\d{2})$", raw_dt)
        if not m:
            continue
        mo = _MONTH_NAME_MAP.get(m.group(1).lower())
        yr = 2000 + int(m.group(2))
        if not mo or yr < 2016:
            continue
        pkey = f"{yr}-{mo:02d}"
        grp = str(r.get("population_group") or "All Population").strip()
        shelter_rows[(pkey, grp)] = (
            pkey, yr, mo, grp,
            _parse_int_zero(r.get("actively_homeless")),
            _parse_int_zero(r.get("newly_identified")),
            _parse_int_zero(r.get("moved_to_housing")),
            _parse_int_zero(r.get("returned_from_housing")),
            _parse_int_zero(r.get("returned_to_shelter")),
            _parse_int_zero(r.get("became_inactive")),
            _parse_int_zero(r.get("ageunder16")),
            _parse_int_zero(r.get("age16-24")),
            _parse_int_zero(r.get("age25-34")),
            _parse_int_zero(r.get("age35-44")),
            _parse_int_zero(r.get("age45-54")),
            _parse_int_zero(r.get("age55-64")),
            _parse_int_zero(r.get("age65over")),
        )

    # Parse Affordable Housing Pipeline
    pipe_rows: dict[str, tuple[Any, ...]] = {}
    for r in pipeline_recs:
        pid = str(r.get("Project ID") or r.get("_id") or "").strip()
        if not pid:
            continue
        addr = str(r.get("Addresses (if multiple)") or r.get("Address") or pid).strip()
        status = str(r.get("Development Status") or "In Progress").strip()
        ward_num = _parse_int_opt(r.get("Ward Number"))
        if ward_num is not None and not (1 <= ward_num <= 25):
            ward_num = None
        aff = _parse_int_zero(r.get("Net New Affordable Homes Approved Since 2020")) + _parse_int_zero(
            r.get("Affordable Homes Approved Prior to 2020")
        )
        rc = _parse_int_zero(r.get("Rent-Controlled Market Homes Approved Since 2020"))
        rgi = _parse_int_zero(r.get("RGI Homes Approved Since 2020"))
        supp = _parse_int_zero(r.get("Supportive Homes Approved Since 2020"))
        mkt = _parse_int_zero(r.get("Market Rental Homes Under Purpose-Built Rental Program"))

        lon: float | None = None
        lat: float | None = None
        geom_raw = r.get("geometry")
        if isinstance(geom_raw, str):
            try:
                geom_raw = json.loads(geom_raw)
            except Exception:
                geom_raw = None
        if isinstance(geom_raw, dict):
            coords = geom_raw.get("coordinates")
            if geom_raw.get("type") == "MultiPoint" and isinstance(coords, list) and coords:
                coords = coords[0]
            if isinstance(coords, list) and len(coords) >= 2:
                try:
                    lx, ly = float(coords[0]), float(coords[1])
                    if -80.5 <= lx <= -78.5 and 43.2 <= ly <= 44.5:
                        lon, lat = lx, ly
                except (TypeError, ValueError):
                    pass

        pipe_rows[pid] = (pid, addr, status, ward_num, aff, rc, rgi, supp, mkt, lon, lat)

    # Parse Active Social & Affordable Housing Units ("Q1 2020")
    social_rows: dict[str, tuple[Any, ...]] = {}
    for r in social_recs:
        qlabel = str(r.get("Quarter") or "").strip()
        qm = re.match(r"^Q([1-4])\s+(\d{4})$", qlabel, flags=re.IGNORECASE)
        if not qm:
            continue
        qnum = int(qm.group(1))
        yr = int(qm.group(2))
        sub_u = _parse_int_opt(r.get("Subsidized Housing Units"))
        aff_u = _parse_int_opt(r.get("Affordable Housing Units"))
        social_rows[qlabel] = (qlabel, yr, qnum, sub_u, aff_u)

    with get_connection(dsn) as conn:
        ensure_phase2_tables(conn)
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_shelter_flow, civic_affordable_housing_pipeline, civic_social_housing_quarterly")
            cur.executemany(
                """
                INSERT INTO civic_shelter_flow (
                    period_key, year, month, population_group,
                    actively_homeless, newly_identified, moved_to_housing,
                    returned_from_housing, returned_to_shelter, became_inactive,
                    age_under_16, age_16_24, age_25_34, age_35_44,
                    age_45_54, age_55_64, age_65_over
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                list(shelter_rows.values()),
            )
            cur.executemany(
                """
                INSERT INTO civic_affordable_housing_pipeline (
                    project_id, address, status, ward_number, neighbourhood_name,
                    affordable_homes, rent_controlled_homes, rgi_homes,
                    supportive_homes, market_rental_homes, lon, lat
                )
                VALUES (
                    %s,%s,%s,%s,
                    NULL,
                    %s,%s,%s,%s,%s,%s,%s
                )
                """,
                list(pipe_rows.values()),
            )
            # Spatial-join exact neighbourhood & ward fallback where lon/lat is present
            cur.execute(
                """
                UPDATE civic_affordable_housing_pipeline p
                SET neighbourhood_name = n.area_name,
                    ward_number = COALESCE(
                        p.ward_number,
                        (SELECT w.ward_number FROM toronto_wards w
                         WHERE ST_Intersects(ST_Transform(ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326), 2952), w.geom_2952)
                         LIMIT 1)
                    )
                FROM toronto_neighbourhoods n
                WHERE p.lon IS NOT NULL AND p.lat IS NOT NULL
                  AND ST_Intersects(ST_Transform(ST_SetSRID(ST_MakePoint(p.lon, p.lat), 4326), 2952), n.geom_2952)
                """
            )
            cur.executemany(
                """
                INSERT INTO civic_social_housing_quarterly (
                    quarter_label, year, quarter_num, subsidized_units, affordable_units
                )
                VALUES (%s,%s,%s,%s,%s)
                """,
                list(social_rows.values()),
            )

            ds_specs = [
                ("toronto-shelter-flow", "City of Toronto Shelter, Support & Housing", "Toronto Shelter System Flow", SHELTER_FLOW_SOURCE_URL, sh_digest, "Non-spatial monthly flow", f"{len(shelter_rows)} monthly group rows"),
                ("toronto-affordable-housing-pipeline", "City of Toronto Housing Secretariat", "Affordable Housing Pipeline", AFFORDABLE_PIPELINE_SOURCE_URL, hp_digest, "EPSG:4326", f"{len(pipe_rows)} affordable housing projects"),
                ("toronto-social-housing-units", "City of Toronto Housing Secretariat", "Active Affordable & Social Housing Units", SOCIAL_HOUSING_SOURCE_URL, sc_digest, "Non-spatial quarterly", f"{len(social_rows)} quarterly snapshots"),
            ]
            for ds_id, prov_name, title, src_url, sha, crs, notes in ds_specs:
                cur.execute(
                    """
                    INSERT INTO datasets (
                        dataset_id, provider, title, source_url, license,
                        content_sha256, source_crs, retrieved_at, quality_notes
                    )
                    VALUES (%s,%s,%s,%s,'Open Government Licence - Toronto',%s,%s,NOW(),%s)
                    ON CONFLICT (dataset_id) DO UPDATE SET
                        source_url = EXCLUDED.source_url,
                        content_sha256 = EXCLUDED.content_sha256,
                        retrieved_at = NOW(),
                        quality_notes = EXCLUDED.quality_notes
                    """,
                    (ds_id, prov_name, title, src_url, sha, crs, notes),
                )
        conn.commit()

    return {
        "shelter_rows": len(shelter_rows),
        "pipeline_projects": len(pipe_rows),
        "social_quarters": len(social_rows),
    }


def _ensure_safety_bootstrapped(dsn: str | None = None) -> None:
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.civic_safety_monthly') AS reg")
            has_tbl = bool((cur.fetchone() or {}).get("reg"))
            cnt = 0
            if has_tbl:
                cur.execute("SELECT COUNT(*)::int AS cnt FROM civic_safety_monthly")
                cnt = int((cur.fetchone() or {}).get("cnt") or 0)
    if not has_tbl or cnt == 0:
        sync_public_safety_tps(dsn=dsn)


def _ensure_housing_bootstrapped(dsn: str | None = None) -> None:
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.civic_shelter_flow') AS reg")
            has_tbl = bool((cur.fetchone() or {}).get("reg"))
            cnt = 0
            if has_tbl:
                cur.execute("SELECT COUNT(*)::int AS cnt FROM civic_shelter_flow")
                cnt = int((cur.fetchone() or {}).get("cnt") or 0)
    if not has_tbl or cnt == 0:
        sync_housing_toronto(dsn=dsn)


def get_pillar_safety(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Toronto Police Service Major Crime Indicators pillar (citywide, 25-Ward, and 158-Neighbourhood)."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on1_multicity import get_statcan_safety_pillar
        return get_statcan_safety_pillar(jur, year_from=year_from, year_to=year_to, dsn=dsn)
    _ensure_safety_bootstrapped(dsn)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(cur, ("toronto-tps-major-crime",))
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)

            sf_y0, sf_y1, sf_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_safety_monthly WHERE year >= %s",
                year_from,
                year_to,
                label="Major Crime Indicators",
            )

            # Annual + monthly citywide (or neighbourhood/ward annual breakdown)
            area_filtered = bool(nbhd_name or ward_number is not None)
            if area_filtered:
                cur.execute(
                    """
                    SELECT year,
                           SUM(incident_count)::int AS total,
                           SUM(incident_count) FILTER (WHERE category = 'Assault')::int AS assault,
                           SUM(incident_count) FILTER (WHERE category = 'Auto Theft')::int AS auto_theft,
                           SUM(incident_count) FILTER (WHERE category = 'Break and Enter')::int AS break_enter,
                           SUM(incident_count) FILTER (WHERE category = 'Robbery')::int AS robbery,
                           SUM(incident_count) FILTER (WHERE category = 'Theft Over')::int AS theft_over
                    FROM civic_safety_neighbourhood_annual
                    WHERE (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                      AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                        OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                    GROUP BY year ORDER BY year
                    """,
                    (sf_y0, sf_y0, sf_y1, sf_y1, nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
                )
                annual_trend = [dict(r) for r in cur.fetchall()]
            else:
                cur.execute(
                    """
                    SELECT year,
                           SUM(incident_count)::int AS total,
                           SUM(incident_count) FILTER (WHERE category = 'Assault')::int AS assault,
                           SUM(incident_count) FILTER (WHERE category = 'Auto Theft')::int AS auto_theft,
                           SUM(incident_count) FILTER (WHERE category = 'Break and Enter')::int AS break_enter,
                           SUM(incident_count) FILTER (WHERE category = 'Robbery')::int AS robbery,
                           SUM(incident_count) FILTER (WHERE category = 'Theft Over')::int AS theft_over
                    FROM civic_safety_monthly
                    WHERE (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY year ORDER BY year
                    """,
                    (sf_y0, sf_y0, sf_y1, sf_y1),
                )
                annual_trend = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT month,
                       SUM(incident_count)::int AS total,
                       SUM(incident_count) FILTER (WHERE category = 'Assault')::int AS assault,
                       SUM(incident_count) FILTER (WHERE category = 'Auto Theft')::int AS auto_theft,
                       SUM(incident_count) FILTER (WHERE category = 'Break and Enter')::int AS break_enter,
                       SUM(incident_count) FILTER (WHERE category = 'Robbery')::int AS robbery
                FROM civic_safety_monthly
                WHERE (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                GROUP BY month ORDER BY month
                """,
                (sf_y0, sf_y0, sf_y1, sf_y1),
            )
            mo_rows = {int(r["month"]): dict(r) for r in cur.fetchall()}
            monthly_trend = [
                {
                    "month": _MONTH_LABELS[m - 1],
                    "total": int((mo_rows.get(m) or {}).get("total", 0)),
                    "assault": int((mo_rows.get(m) or {}).get("assault", 0)),
                    "auto_theft": int((mo_rows.get(m) or {}).get("auto_theft", 0)),
                    "break_enter": int((mo_rows.get(m) or {}).get("break_enter", 0)),
                    "robbery": int((mo_rows.get(m) or {}).get("robbery", 0)),
                }
                for m in range(1, 13)
            ]

            if area_filtered:
                cur.execute(
                    """
                    SELECT category AS name, SUM(incident_count)::int AS value
                    FROM civic_safety_neighbourhood_annual
                    WHERE (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                      AND ((%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                        OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int)))
                    GROUP BY category ORDER BY value DESC
                    """,
                    (sf_y0, sf_y0, sf_y1, sf_y1, nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
                )
            else:
                cur.execute(
                    """
                    SELECT category AS name, SUM(incident_count)::int AS value
                    FROM civic_safety_monthly
                    WHERE (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY category ORDER BY value DESC
                    """,
                    (sf_y0, sf_y0, sf_y1, sf_y1),
                )
            by_category = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT premises_type AS name, SUM(incident_count)::int AS value
                FROM civic_safety_premises
                WHERE (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                GROUP BY premises_type ORDER BY value DESC
                """,
                (sf_y0, sf_y0, sf_y1, sf_y1),
            )
            by_premises = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.incident_count), 0)::int AS incident_count,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Assault'), 0)::int AS assault,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Auto Theft'), 0)::int AS auto_theft,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Break and Enter'), 0)::int AS break_enter
                FROM toronto_wards w
                LEFT JOIN civic_safety_neighbourhood_annual s
                  ON s.ward_number = w.ward_number
                 AND (%s::int IS NULL OR s.year >= %s::int)
                 AND (%s::int IS NULL OR s.year <= %s::int)
                GROUP BY w.ward_number, w.ward_name
                ORDER BY incident_count DESC
                """,
                (sf_y0, sf_y0, sf_y1, sf_y1),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COALESCE(SUM(s.incident_count), 0)::int AS incident_count,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Assault'), 0)::int AS assault,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Auto Theft'), 0)::int AS auto_theft,
                       COALESCE(SUM(s.incident_count) FILTER (WHERE s.category = 'Break and Enter'), 0)::int AS break_enter
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_safety_neighbourhood_annual s
                  ON s.neighbourhood_name = n.area_name
                 AND (%s::int IS NULL OR s.year >= %s::int)
                 AND (%s::int IS NULL OR s.year <= %s::int)
                GROUP BY n.area_name
                ORDER BY incident_count DESC
                """,
                (sf_y0, sf_y0, sf_y1, sf_y1),
            )
            by_neighbourhood = [dict(r) for r in cur.fetchall()]

    tot_incidents = sum(int(r["value"]) for r in by_category)
    top_cat = by_category[0] if by_category else {"name": "—", "value": 0}
    auto_theft_tot = next((int(r["value"]) for r in by_category if r["name"] == "Auto Theft"), 0)

    # Latest full-year comparison for delta insight (2025 vs 2024 or latest vs prev)
    full_yrs = [r for r in annual_trend if int(r["year"]) <= 2025]
    yoy_str = "—"
    yoy_sub = "Multi-year total"
    if len(full_yrs) >= 2:
        prev_r, curr_r = full_yrs[-2], full_yrs[-1]
        if prev_r["total"] > 0:
            pct = round(((curr_r["total"] - prev_r["total"]) / prev_r["total"]) * 100.0, 1)
            sign = "+" if pct > 0 else ""
            yoy_str = f"{sign}{pct}%"
            yoy_sub = f"{curr_r['year']} ({curr_r['total']:,}) vs {prev_r['year']} ({prev_r['total']:,})"

    extra_note = "Monthly seasonality and premises types reflect Toronto citywide totals." if area_filtered else None
    merged_note = _merge_notes(extra_note, [sf_note] if sf_note else [])
    scope_out: dict[str, Any] = {
        "ward_number": ward_number,
        "neighbourhood": nbhd_name,
        "containing_ward": nbhd_ward,
        "year_from": year_from,
        "year_to": year_to,
    }
    if merged_note:
        scope_out["note"] = merged_note

    return {
        "pillar": "safety",
        "scope": scope_out,
        "kpis": [
            {
                "id": "safety_total",
                "label": "Major Crime Incidents",
                "display_value": f"{tot_incidents:,}",
                "sublabel": "TPS 5 core indicator categories",
                "provenance": _prov(receipts, "toronto-tps-major-crime", "2016–present"),
            },
            {
                "id": "safety_top_cat",
                "label": "Top Category",
                "display_value": str(top_cat["name"]),
                "sublabel": f"{int(top_cat['value']):,} reported incidents",
                "provenance": _prov(receipts, "toronto-tps-major-crime", "2016–present"),
            },
            {
                "id": "safety_auto_theft",
                "label": "Auto Theft Incidents",
                "display_value": f"{auto_theft_tot:,}",
                "sublabel": f"{round((auto_theft_tot / tot_incidents * 100.0), 1) if tot_incidents else 0}% of major crime",
                "provenance": _prov(receipts, "toronto-tps-major-crime", "2016–present"),
            },
            {
                "id": "safety_yoy",
                "label": "Latest Complete Year Change",
                "display_value": yoy_str,
                "sublabel": yoy_sub,
                "provenance": _prov(receipts, "toronto-tps-major-crime", "2016–present"),
            },
        ],
        "annual_trend": annual_trend,
        "monthly_trend": monthly_trend,
        "by_category": by_category,
        "by_premises": by_premises,
        "by_ward": by_ward,
        "by_neighbourhood": by_neighbourhood,
        "provenance": {
            "mci": _prov(receipts, "toronto-tps-major-crime", "2016–present"),
        },
    }


def get_pillar_housing(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Affordable Housing Pipeline, Active Social Housing Stock & Toronto Shelter System Flow."""
    jur = resolve_jurisdiction(jurisdiction_id)
    if jur["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        from world_engine.core.phase_on1_multicity import get_cmhc_housing_pillar
        return get_cmhc_housing_pillar(jur, year_from=year_from, year_to=year_to, dsn=dsn)
    _ensure_housing_bootstrapped(dsn)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                ("toronto-shelter-flow", "toronto-affordable-housing-pipeline", "toronto-social-housing-units"),
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)

            sh_y0, sh_y1, sh_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_shelter_flow WHERE year >= %s",
                year_from,
                year_to,
                label="Shelter System Flow",
            )

            cur.execute(
                """
                SELECT period_key AS period, actively_homeless, newly_identified,
                       moved_to_housing, returned_from_housing, returned_to_shelter,
                       age_under_16, age_16_24, age_25_34, age_35_44,
                       age_45_54, age_55_64, age_65_over
                FROM civic_shelter_flow
                WHERE population_group = 'All Population'
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                ORDER BY period_key
                """,
                (sh_y0, sh_y0, sh_y1, sh_y1),
            )
            shelter_monthly = [dict(r) for r in cur.fetchall()]

            cur.execute("SELECT MAX(period_key) AS max_p FROM civic_shelter_flow")
            max_p = (cur.fetchone() or {}).get("max_p")
            cur.execute(
                """
                SELECT population_group AS group_name, actively_homeless, newly_identified, moved_to_housing
                FROM civic_shelter_flow
                WHERE period_key = %s AND population_group <> 'All Population'
                ORDER BY actively_homeless DESC
                """,
                (max_p,),
            )
            shelter_by_group = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT quarter_label AS quarter, year, quarter_num,
                       subsidized_units, affordable_units
                FROM civic_social_housing_quarterly
                ORDER BY year, quarter_num
                """
            )
            social_quarterly = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT COALESCE(SUM(affordable_homes), 0)::int AS affordable_homes,
                       COALESCE(SUM(rent_controlled_homes), 0)::int AS rent_controlled_homes,
                       COALESCE(SUM(rgi_homes), 0)::int AS rgi_homes,
                       COALESCE(SUM(supportive_homes), 0)::int AS supportive_homes,
                       COALESCE(SUM(market_rental_homes), 0)::int AS market_rental_homes,
                       COUNT(*)::int AS projects
                FROM civic_affordable_housing_pipeline
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            pipe_tot = cur.fetchone() or {
                "affordable_homes": 0, "rent_controlled_homes": 0, "rgi_homes": 0,
                "supportive_homes": 0, "market_rental_homes": 0, "projects": 0,
            }

            cur.execute(
                """
                SELECT status AS name,
                       COUNT(*)::int AS projects,
                       COALESCE(SUM(affordable_homes), 0)::int AS affordable_homes
                FROM civic_affordable_housing_pipeline
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                GROUP BY status ORDER BY affordable_homes DESC
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            pipeline_by_status = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(p.project_id)::int AS projects,
                       COALESCE(SUM(p.affordable_homes), 0)::int AS affordable_homes,
                       COALESCE(SUM(p.rgi_homes), 0)::int AS rgi_homes,
                       COALESCE(SUM(p.supportive_homes), 0)::int AS supportive_homes
                FROM toronto_wards w
                LEFT JOIN civic_affordable_housing_pipeline p ON p.ward_number = w.ward_number
                GROUP BY w.ward_number, w.ward_name
                ORDER BY affordable_homes DESC
                """
            )
            pipeline_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT n.area_name AS neighbourhood_name,
                       COUNT(p.project_id)::int AS projects,
                       COALESCE(SUM(p.affordable_homes), 0)::int AS affordable_homes,
                       COALESCE(SUM(p.rgi_homes), 0)::int AS rgi_homes
                FROM toronto_neighbourhoods n
                LEFT JOIN civic_affordable_housing_pipeline p ON p.neighbourhood_name = n.area_name
                GROUP BY n.area_name
                ORDER BY affordable_homes DESC
                """
            )
            pipeline_by_neighbourhood = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT project_id, address, status, ward_number, neighbourhood_name,
                       affordable_homes, rent_controlled_homes, rgi_homes, supportive_homes, lon, lat
                FROM civic_affordable_housing_pipeline
                WHERE (%s::text IS NOT NULL AND neighbourhood_name = %s::text)
                   OR (%s::text IS NULL AND (%s::int IS NULL OR ward_number = %s::int))
                ORDER BY affordable_homes DESC, address
                LIMIT 150
                """,
                (nbhd_name, nbhd_name, nbhd_name, ward_number, ward_number),
            )
            projects_table = [dict(r) for r in cur.fetchall()]

    latest_sh = shelter_monthly[-1] if shelter_monthly else {}
    latest_soc = social_quarterly[-1] if social_quarterly else {}
    tot_social = int((latest_soc.get("subsidized_units") or 0) + (latest_soc.get("affordable_units") or 0))
    map_points = [
        {
            "id": p["project_id"],
            "label": f"{p['address']} ({p['affordable_homes']:,} affordable homes)",
            "category": p["status"],
            "lon": p["lon"],
            "lat": p["lat"],
        }
        for p in projects_table
        if p.get("lon") is not None and p.get("lat") is not None
    ]

    area_note = (
        f"Affordable housing pipeline sites reflect {nbhd_name or f'Ward {ward_number}'}; shelter flow & social housing totals are citywide."
        if (nbhd_name or ward_number is not None)
        else "Shelter system flow and social housing unit totals are citywide."
    )
    merged_note = _merge_notes(area_note, [sh_note] if sh_note else [])
    scope_out: dict[str, Any] = {
        "ward_number": ward_number,
        "neighbourhood": nbhd_name,
        "containing_ward": nbhd_ward,
        "year_from": year_from,
        "year_to": year_to,
        "note": merged_note,
    }

    return {
        "pillar": "housing",
        "scope": scope_out,
        "kpis": [
            {
                "id": "housing_homeless",
                "label": "Actively Homeless",
                "display_value": f"{int(latest_sh.get('actively_homeless') or 0):,}",
                "sublabel": f"Period {latest_sh.get('period') or 'Latest'} · Citywide shelter & support flow",
                "provenance": _prov(receipts, "toronto-shelter-flow", "2018–present"),
            },
            {
                "id": "housing_moved",
                "label": "Moved to Housing / Intake",
                "display_value": f"{int(latest_sh.get('moved_to_housing') or 0):,} / {int(latest_sh.get('newly_identified') or 0):,}",
                "sublabel": f"Latest month ({latest_sh.get('period') or 'Latest'}) citywide transitions",
                "provenance": _prov(receipts, "toronto-shelter-flow", "2018–present"),
            },
            {
                "id": "housing_pipeline",
                "label": "Affordable Pipeline Homes",
                "display_value": f"{int(pipe_tot['affordable_homes'] or 0):,}",
                "sublabel": f"{int(pipe_tot['projects'] or 0):,} projects · {int(pipe_tot['rgi_homes'] or 0):,} RGI · {int(pipe_tot['supportive_homes'] or 0):,} supportive",
                "provenance": _prov(receipts, "toronto-affordable-housing-pipeline", "Current pipeline"),
            },
            {
                "id": "housing_social_stock",
                "label": "Active Social & Affordable Units",
                "display_value": f"{tot_social:,}" if tot_social else "—",
                "sublabel": f"{latest_soc.get('quarter') or 'Latest'}: {int(latest_soc.get('subsidized_units') or 0):,} subsidized + {int(latest_soc.get('affordable_units') or 0):,} affordable",
                "provenance": _prov(receipts, "toronto-social-housing-units", "Quarterly"),
            },
        ],
        "shelter_monthly": shelter_monthly,
        "shelter_by_group": shelter_by_group,
        "social_quarterly": social_quarterly,
        "pipeline_by_status": pipeline_by_status,
        "pipeline_by_ward": pipeline_by_ward,
        "pipeline_by_neighbourhood": pipeline_by_neighbourhood,
        "projects_table": projects_table,
        "map_points": map_points,
        "provenance": {
            "shelter": _prov(receipts, "toronto-shelter-flow", "2018–present"),
            "pipeline": _prov(receipts, "toronto-affordable-housing-pipeline", "Current pipeline"),
            "social": _prov(receipts, "toronto-social-housing-units", "Quarterly"),
        },
    }
