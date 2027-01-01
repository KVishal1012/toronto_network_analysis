"""Phase 3 Official Civic Pillars: Climate & Environment (Canada-wide ECCC + Toronto Beaches)
and Renters, Buildings & Main Street (RentSafeTO, Short-Term Rentals & DineSafe).

Pure httpx + psycopg + PostGIS SQL (zero heavy C geo binaries) so all endpoints and
sync pipelines run locally and cleanly in serverless Python environments.
Zero synthetic data — 100% official ECCC MSC GeoMet & City of Toronto Open Data.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import httpx

from world_engine.core.civic_dashboard import (
    _MONTH_LABELS,
    _get_dataset_receipts,
    _merge_notes,
    _pct_delta,
    _prov,
    _resolve_dataset_years,
    _resolve_neighbourhood_ward,
    _safe_float_opt,
)
from world_engine.core.jurisdictions import (
    CANADIAN_JURISDICTIONS,
    DEFAULT_JURISDICTION_ID,
    build_planned_pillar_response,
    ensure_jurisdictions_seeded,
    resolve_jurisdiction,
)
from world_engine.db import get_connection

ECCC_CLIMATE_DAILY_URL = "https://api.weather.gc.ca/collections/climate-daily/items"
ECCC_AQHI_URL = "https://api.weather.gc.ca/collections/aqhi-observations-realtime/items"
ECCC_HYDRO_URL = "https://api.weather.gc.ca/collections/hydrometric-realtime/items"

TORONTO_CKAN_PKG_URL = "https://ckan0.cf.opendata.inter.prod-toronto.ca/api/3/action/package_show"
BEACHES_SOURCE_URL = "https://open.toronto.ca/dataset/toronto-beaches-water-quality/"
RENTSAFE_SOURCE_URL = "https://open.toronto.ca/dataset/apartment-building-evaluation/"
STR_SOURCE_URL = "https://open.toronto.ca/dataset/short-term-rentals-registration/"
DINESAFE_SOURCE_URL = "https://open.toronto.ca/dataset/dinesafe/"

_CLIMATE_LIVE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CLIMATE_LIVE_TTL_SEC = 600.0

_PHASE3_DDL = """
CREATE TABLE IF NOT EXISTS civic_climate_monthly (
    jurisdiction_id TEXT NOT NULL,
    station_id TEXT NOT NULL,
    station_name TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    mean_temp_c DOUBLE PRECISION,
    max_temp_c DOUBLE PRECISION,
    min_temp_c DOUBLE PRECISION,
    total_precip_mm DOUBLE PRECISION,
    extreme_heat_days INT NOT NULL DEFAULT 0,
    extreme_cold_days INT NOT NULL DEFAULT 0,
    heavy_rain_days INT NOT NULL DEFAULT 0,
    obs_days INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, year, month)
);
CREATE INDEX IF NOT EXISTS idx_civic_climate_jyr ON civic_climate_monthly (jurisdiction_id, year, month);

CREATE TABLE IF NOT EXISTS civic_aqhi_latest (
    jurisdiction_id TEXT NOT NULL,
    location_name TEXT NOT NULL,
    aqhi_value DOUBLE PRECISION NOT NULL,
    risk_level TEXT NOT NULL,
    observed_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (jurisdiction_id, location_name)
);

CREATE TABLE IF NOT EXISTS civic_hydrometric_latest (
    jurisdiction_id TEXT NOT NULL,
    station_number TEXT NOT NULL,
    station_name TEXT NOT NULL,
    water_level_m DOUBLE PRECISION,
    discharge_cms DOUBLE PRECISION,
    observed_at TIMESTAMPTZ,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (jurisdiction_id, station_number)
);

CREATE TABLE IF NOT EXISTS civic_beach_water_quality (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    beach_name TEXT NOT NULL,
    sample_count INT NOT NULL DEFAULT 0,
    mean_ecoli DOUBLE PRECISION,
    max_ecoli DOUBLE PRECISION,
    safe_samples INT NOT NULL DEFAULT 0,
    advisory_samples INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, year, month, beach_name)
);
CREATE INDEX IF NOT EXISTS idx_civic_beach_jyr ON civic_beach_water_quality (jurisdiction_id, year, month);

CREATE TABLE IF NOT EXISTS civic_rentsafe_buildings (
    jurisdiction_id TEXT NOT NULL,
    rsn TEXT NOT NULL,
    site_address TEXT NOT NULL,
    ward_number INT,
    ward_name TEXT,
    year_built INT,
    confirmed_storeys INT,
    confirmed_units INT,
    property_type TEXT,
    current_score DOUBLE PRECISION,
    evaluation_year INT,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION,
    PRIMARY KEY (jurisdiction_id, rsn)
);
CREATE INDEX IF NOT EXISTS idx_civic_rentsafe_jw ON civic_rentsafe_buildings (jurisdiction_id, ward_number);

CREATE TABLE IF NOT EXISTS civic_str_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    ward_name TEXT NOT NULL,
    property_type TEXT NOT NULL,
    active_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, ward_number, property_type)
);

CREATE TABLE IF NOT EXISTS civic_dinesafe_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    ward_number INT NOT NULL,
    ward_name TEXT NOT NULL,
    status TEXT NOT NULL,
    inspection_count INT NOT NULL DEFAULT 0,
    establishment_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, year, ward_number, status)
);
CREATE INDEX IF NOT EXISTS idx_civic_dinesafe_jyw ON civic_dinesafe_ward_summary (jurisdiction_id, year, ward_number);

CREATE TABLE IF NOT EXISTS civic_dinesafe_types (
    jurisdiction_id TEXT NOT NULL,
    establishment_type TEXT NOT NULL,
    total_inspections INT NOT NULL DEFAULT 0,
    pass_count INT NOT NULL DEFAULT 0,
    conditional_count INT NOT NULL DEFAULT 0,
    closed_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, establishment_type)
);
"""


def ensure_phase3_tables(conn: Any) -> None:
    """Create all Phase 3 civic tables idempotently."""
    with conn.cursor() as cur:
        cur.execute(_PHASE3_DDL)
    conn.commit()


def _clean_float(val: Any, decimals: int = 2) -> float | None:
    f = _safe_float_opt(val)
    if f is None:
        return None
    return round(f, decimals)


def _clean_int(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("na", "n/a", "null", "none", ""):
        return None
    try:
        f = float(s)
        return int(round(f)) if math.isfinite(f) else None
    except (ValueError, TypeError):
        return None


def _aqhi_risk_level(val: float) -> str:
    if val > 10.0:
        return "Very High Risk"
    if val >= 7.0:
        return "High Risk"
    if val >= 4.0:
        return "Moderate Risk"
    return "Low Risk"


def _upsert_dataset_receipt(
    cur: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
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
        (
            dataset_id,
            provider,
            title,
            source_url,
            license_name,
            content_sha256,
            source_crs,
            quality_notes,
        ),
    )


def _discover_ckan_resource_url(
    client: httpx.Client,
    package_id: str,
    *,
    prefer_formats: tuple[str, ...] = ("CSV", "JSON", "GEOJSON"),
    exclude_keywords: tuple[str, ...] = ("historical", "pre-2023"),
) -> tuple[str, str]:
    resp = client.get(TORONTO_CKAN_PKG_URL, params={"id": package_id})
    resp.raise_for_status()
    resources = (resp.json().get("result") or {}).get("resources") or []
    for fmt in prefer_formats:
        for res in resources:
            rfmt = str(res.get("format") or "").upper()
            rname = str(res.get("name") or "").lower()
            url = str(res.get("url") or "").strip()
            if not url or rfmt != fmt:
                continue
            if any(kw in rname for kw in exclude_keywords):
                continue
            # Prefer direct file downloads over datastore dumps when both exist for CSV
            if fmt == "CSV" and "/datastore/dump/" in url:
                continue
            return url, rfmt
    # Second pass allowing datastore dump
    for fmt in prefer_formats:
        for res in resources:
            rfmt = str(res.get("format") or "").upper()
            rname = str(res.get("name") or "").lower()
            url = str(res.get("url") or "").strip()
            if url and rfmt == fmt and not any(kw in rname for kw in exclude_keywords):
                return url, rfmt
    raise RuntimeError(f"No matching resource ({prefer_formats}) found for CKAN package {package_id}.")


def _fetch_eccc_station_daily(
    client: httpx.Client,
    station_id: str,
    min_year: int = 2016,
) -> tuple[str, list[dict[str, Any]]]:
    """Fetch 2016–present daily climate rows for one ECCC station ID."""
    all_props: list[dict[str, Any]] = []
    offset = 0
    page_limit = 5000
    station_name = station_id
    while True:
        resp = client.get(
            ECCC_CLIMATE_DAILY_URL,
            params={
                "CLIMATE_IDENTIFIER": station_id,
                "datetime": f"{min_year}-01-01/2030-12-31",
                "limit": page_limit,
                "offset": offset,
                "f": "json",
            },
        )
        resp.raise_for_status()
        payload = resp.json()
        feats = payload.get("features") or []
        for f in feats:
            props = f.get("properties") or {}
            if props.get("STATION_NAME"):
                station_name = str(props["STATION_NAME"]).strip()
            all_props.append(props)
        if len(feats) < page_limit:
            break
        offset += len(feats)
        if offset >= 20000:
            break
    return station_name, all_props


def _aggregate_climate_monthly(
    jurisdiction_id: str,
    station_id: str,
    station_name: str,
    daily_props: list[dict[str, Any]],
) -> list[tuple[Any, ...]]:
    buckets: dict[tuple[int, int], dict[str, Any]] = {}
    for p in daily_props:
        yr = _clean_int(p.get("LOCAL_YEAR"))
        mo = _clean_int(p.get("LOCAL_MONTH"))
        if not yr or not mo or yr < 2016 or not (1 <= mo <= 12):
            continue
        b = buckets.setdefault(
            (yr, mo),
            {
                "means": [],
                "maxs": [],
                "mins": [],
                "precips": [],
                "heat": 0,
                "cold": 0,
                "rain": 0,
                "obs": 0,
            },
        )
        b["obs"] += 1
        t_mean = _safe_float_opt(p.get("MEAN_TEMPERATURE"))
        t_max = _safe_float_opt(p.get("MAX_TEMPERATURE"))
        t_min = _safe_float_opt(p.get("MIN_TEMPERATURE"))
        precip = _safe_float_opt(p.get("TOTAL_PRECIPITATION"))
        if t_mean is not None:
            b["means"].append(t_mean)
        if t_max is not None:
            b["maxs"].append(t_max)
            if t_max >= 30.0:
                b["heat"] += 1
        if t_min is not None:
            b["mins"].append(t_min)
            if t_min <= -15.0:
                b["cold"] += 1
        if precip is not None and precip >= 0.0:
            b["precips"].append(precip)
            if precip >= 25.0:
                b["rain"] += 1

    rows: list[tuple[Any, ...]] = []
    for (yr, mo), b in sorted(buckets.items()):
        mean_t = round(sum(b["means"]) / len(b["means"]), 2) if b["means"] else None
        max_t = round(max(b["maxs"]), 2) if b["maxs"] else None
        min_t = round(min(b["mins"]), 2) if b["mins"] else None
        tot_p = round(sum(b["precips"]), 1) if b["precips"] else None
        rows.append(
            (
                jurisdiction_id,
                station_id,
                station_name,
                yr,
                mo,
                mean_t,
                max_t,
                min_t,
                tot_p,
                b["heat"],
                b["cold"],
                b["rain"],
                b["obs"],
            )
        )
    return rows


def _sync_aqhi_and_hydro_for_jurisdictions(
    client: httpx.Client,
    jurisdictions: tuple[dict[str, Any], ...],
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], str, str]:
    aqhi_resp = client.get(ECCC_AQHI_URL, params={"f": "json", "latest": "true", "limit": 1000})
    aqhi_resp.raise_for_status()
    aqhi_digest = hashlib.sha256(aqhi_resp.content).hexdigest()
    aqhi_feats = aqhi_resp.json().get("features") or []

    # Index AQHI features by normalized location_name_en and coordinates
    aqhi_parsed: list[dict[str, Any]] = []
    for feat in aqhi_feats:
        p = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") or []
        val = _safe_float_opt(p.get("aqhi"))
        if val is None:
            continue
        loc_en = str(p.get("location_name_en") or "").strip()
        if not loc_en:
            continue
        lon = _safe_float_opt(coords[0]) if len(coords) >= 2 else None
        lat = _safe_float_opt(coords[1]) if len(coords) >= 2 else None
        aqhi_parsed.append(
            {
                "loc_en": loc_en,
                "loc_low": loc_en.lower(),
                "val": round(val, 2),
                "risk": _aqhi_risk_level(val),
                "obs_at": p.get("observation_datetime"),
                "lon": lon,
                "lat": lat,
            }
        )

    aqhi_rows: list[tuple[Any, ...]] = []
    for j in jurisdictions:
        jid = j["jurisdiction_id"]
        names = [n.lower() for n in (j.get("eccc_config") or {}).get("aqhi_names", [])]
        matched = [
            a for a in aqhi_parsed
            if any(nm == a["loc_low"] or nm in a["loc_low"] for nm in names)
        ]
        if not matched:
            # Nearest station within ~0.65 deg
            clon, clat = float(j["centroid_lon"]), float(j["centroid_lat"])
            best: dict[str, Any] | None = None
            best_d2 = 0.65 * 0.65
            for a in aqhi_parsed:
                if a["lon"] is None or a["lat"] is None:
                    continue
                d2 = (a["lon"] - clon) ** 2 + (a["lat"] - clat) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    best = a
            if best:
                matched = [best]
        seen_locs: set[str] = set()
        for m in matched:
            if m["loc_en"] in seen_locs:
                continue
            seen_locs.add(m["loc_en"])
            aqhi_rows.append((jid, m["loc_en"], m["val"], m["risk"], m["obs_at"]))

    # Hydrometric gauges per jurisdiction bbox (deduplicate to latest reading per station)
    hydro_rows: list[tuple[Any, ...]] = []
    hydro_hasher = hashlib.sha256()
    for j in jurisdictions:
        jid = j["jurisdiction_id"]
        bbox = (j.get("eccc_config") or {}).get("hydro_bbox") or j["bbox"]
        bbox_str = ",".join(str(x) for x in bbox)
        try:
            h_resp = client.get(
                ECCC_HYDRO_URL,
                params={"f": "json", "bbox": bbox_str, "limit": 500},
            )
            h_resp.raise_for_status()
            hydro_hasher.update(h_resp.content[:4096])
            h_feats = h_resp.json().get("features") or []
        except Exception:
            continue

        latest_by_stn: dict[str, dict[str, Any]] = {}
        for feat in h_feats:
            p = feat.get("properties") or {}
            st_num = str(p.get("STATION_NUMBER") or "").strip()
            st_name = str(p.get("STATION_NAME") or st_num).strip()
            dt = str(p.get("DATETIME") or "").strip()
            lvl = _clean_float(p.get("LEVEL"), 3)
            dis = _clean_float(p.get("DISCHARGE"), 3)
            if not st_num or (lvl is None and dis is None):
                continue
            prev = latest_by_stn.get(st_num)
            if prev is None or dt > prev["dt"]:
                latest_by_stn[st_num] = {
                    "st_num": st_num,
                    "st_name": st_name,
                    "lvl": lvl,
                    "dis": dis,
                    "dt": dt or None,
                }
        for rec in list(latest_by_stn.values())[:5]:
            hydro_rows.append(
                (jid, rec["st_num"], rec["st_name"], rec["lvl"], rec["dis"], rec["dt"])
            )

    return aqhi_rows, hydro_rows, aqhi_digest, hydro_hasher.hexdigest()


def _sync_toronto_beaches(client: httpx.Client) -> tuple[list[tuple[Any, ...]], str]:
    """Fetch official City of Toronto Beaches Water Quality (2016–present)."""
    dump_url = "https://ckan0.cf.opendata.inter.prod-toronto.ca/datastore/dump/8102bd4c-83cd-4354-9788-eecc0c7a09b4"
    resp = client.get(dump_url, params={"format": "csv"})
    resp.raise_for_status()
    digest = hashlib.sha256(resp.content).hexdigest()

    buckets: dict[tuple[int, int, str], dict[str, Any]] = {}
    for row in csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig", errors="replace"))):
        bname = str(row.get("beachName") or "").strip()
        dt_raw = str(row.get("collectionDate") or "").strip()
        ecoli = _safe_float_opt(row.get("eColi"))
        if not bname or not dt_raw or ecoli is None or ecoli < 0:
            continue
        m = re.match(r"^(\d{4})-(\d{2})-\d{2}", dt_raw)
        if not m:
            continue
        yr, mo = int(m.group(1)), int(m.group(2))
        if yr < 2016 or not (1 <= mo <= 12):
            continue
        b = buckets.setdefault(
            (yr, mo, bname),
            {"vals": [], "safe": 0, "adv": 0},
        )
        b["vals"].append(ecoli)
        if ecoli <= 100.0:
            b["safe"] += 1
        else:
            b["adv"] += 1

    out: list[tuple[Any, ...]] = []
    for (yr, mo, bname), b in sorted(buckets.items()):
        vals = b["vals"]
        out.append(
            (
                DEFAULT_JURISDICTION_ID,
                yr,
                mo,
                bname,
                len(vals),
                round(sum(vals) / len(vals), 1),
                round(max(vals), 1),
                b["safe"],
                b["adv"],
            )
        )
    return out, digest


def sync_climate_and_environment(
    dsn: str | None = None,
    *,
    jurisdictions: tuple[dict[str, Any], ...] | None = None,
) -> dict[str, Any]:
    """Sync multi-city ECCC Climate Daily (2016+), AQHI, Hydrometric gauges & Toronto Beaches."""
    ensure_jurisdictions_seeded(dsn)
    target_jurs = jurisdictions or CANADIAN_JURISDICTIONS

    station_cache: dict[str, tuple[str, list[dict[str, Any]]]] = {}
    climate_rows: list[tuple[Any, ...]] = []
    climate_hasher = hashlib.sha256()
    synced_stations: dict[str, str] = {}

    with httpx.Client(timeout=35.0, follow_redirects=True) as client:
        for j in target_jurs:
            jid = j["jurisdiction_id"]
            candidates = list((j.get("eccc_config") or {}).get("climate_station_ids") or [])
            chosen_id: str | None = None
            chosen_name: str = j["name"]
            chosen_props: list[dict[str, Any]] = []

            for st_id in candidates:
                if st_id not in station_cache:
                    try:
                        st_name, props = _fetch_eccc_station_daily(client, st_id, min_year=2016)
                        station_cache[st_id] = (st_name, props)
                    except Exception:
                        station_cache[st_id] = (st_id, [])
                st_name, props = station_cache[st_id]
                if len(props) > len(chosen_props):
                    chosen_id = st_id
                    chosen_name = st_name
                    chosen_props = props
                if len(props) >= 2500:
                    break

            if chosen_id and chosen_props:
                rows = _aggregate_climate_monthly(jid, chosen_id, chosen_name, chosen_props)
                climate_rows.extend(rows)
                synced_stations[jid] = f"{chosen_name} ({chosen_id})"
                climate_hasher.update(f"{jid}:{chosen_id}:{len(rows)}".encode("utf-8"))

        aqhi_rows, hydro_rows, aqhi_digest, hydro_digest = _sync_aqhi_and_hydro_for_jurisdictions(
            client, target_jurs
        )
        beach_rows, beach_digest = _sync_toronto_beaches(client)

    if not climate_rows:
        raise RuntimeError("ECCC climate-daily returned 0 monthly aggregated rows.")

    climate_digest = climate_hasher.hexdigest()
    with get_connection(dsn) as conn:
        ensure_phase3_tables(conn)
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE civic_climate_monthly, civic_aqhi_latest, civic_hydrometric_latest, civic_beach_water_quality")
            cur.executemany(
                """
                INSERT INTO civic_climate_monthly (
                    jurisdiction_id, station_id, station_name, year, month,
                    mean_temp_c, max_temp_c, min_temp_c, total_precip_mm,
                    extreme_heat_days, extreme_cold_days, heavy_rain_days, obs_days
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                climate_rows,
            )
            if aqhi_rows:
                cur.executemany(
                    """
                    INSERT INTO civic_aqhi_latest (
                        jurisdiction_id, location_name, aqhi_value, risk_level, observed_at, fetched_at
                    )
                    VALUES (%s,%s,%s,%s,%s,NOW())
                    """,
                    aqhi_rows,
                )
            if hydro_rows:
                cur.executemany(
                    """
                    INSERT INTO civic_hydrometric_latest (
                        jurisdiction_id, station_number, station_name, water_level_m, discharge_cms, observed_at, fetched_at
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,NOW())
                    """,
                    hydro_rows,
                )
            if beach_rows:
                cur.executemany(
                    """
                    INSERT INTO civic_beach_water_quality (
                        jurisdiction_id, year, month, beach_name,
                        sample_count, mean_ecoli, max_ecoli, safe_samples, advisory_samples
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    beach_rows,
                )

            _upsert_dataset_receipt(
                cur,
                dataset_id="eccc-climate-daily",
                provider="Environment and Climate Change Canada (MSC GeoMet)",
                title="Daily Climate Observations: Multi-City Canadian Stations (2016–present)",
                source_url="https://api.weather.gc.ca/collections/climate-daily",
                license_name="Open Government Licence - Canada",
                content_sha256=climate_digest,
                source_crs="WGS84 station point",
                quality_notes=f"{len(climate_rows)} station-months across {len(synced_stations)} Canadian jurisdictions",
            )
            _upsert_dataset_receipt(
                cur,
                dataset_id="eccc-aqhi-realtime",
                provider="Environment and Climate Change Canada (MSC GeoMet)",
                title="Air Quality Health Index (AQHI) Real-Time Observations",
                source_url="https://api.weather.gc.ca/collections/aqhi-observations-realtime",
                license_name="Open Government Licence - Canada",
                content_sha256=aqhi_digest,
                source_crs="WGS84 station point",
                quality_notes=f"{len(aqhi_rows)} live AQHI station snapshots matched to Canadian jurisdictions",
            )
            _upsert_dataset_receipt(
                cur,
                dataset_id="eccc-hydrometric-realtime",
                provider="Environment and Climate Change Canada / Water Survey of Canada",
                title="Real-Time Hydrometric River Level & Discharge Gauges",
                source_url="https://api.weather.gc.ca/collections/hydrometric-realtime",
                license_name="Open Government Licence - Canada",
                content_sha256=hydro_digest,
                source_crs="WGS84 station point",
                quality_notes=f"{len(hydro_rows)} watershed river gauges across Canadian jurisdictions",
            )
            _upsert_dataset_receipt(
                cur,
                dataset_id="toronto-beaches-water-quality",
                provider="Toronto Public Health",
                title="Toronto Beaches Water Quality (E. coli Sampling, 2016–present)",
                source_url=BEACHES_SOURCE_URL,
                license_name="Open Government Licence - Toronto",
                content_sha256=beach_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(beach_rows)} beach-month aggregates (safe threshold <= 100 E. coli/100mL)",
            )
        conn.commit()

    return {
        "climate_monthly_rows": len(climate_rows),
        "jurisdictions_synced": len(synced_stations),
        "aqhi_rows": len(aqhi_rows),
        "hydrometric_rows": len(hydro_rows),
        "beach_monthly_rows": len(beach_rows),
        "climate_sha256_prefix": climate_digest[:16],
    }


def sync_renters_and_mainstreet(dsn: str | None = None) -> dict[str, Any]:
    """Sync RentSafeTO Apartment Evaluations, Short-Term Rentals & DineSafe Inspections."""
    ensure_jurisdictions_seeded(dsn)
    with httpx.Client(timeout=45.0, follow_redirects=True) as client:
        # 1. RentSafeTO Apartment Building Evaluations (2023-current + Pre-2023 if available)
        rentsafe_url, _ = _discover_ckan_resource_url(
            client,
            "apartment-building-evaluation",
            prefer_formats=("CSV",),
            exclude_keywords=("pre-2023",),
        )
        rs_resp = client.get(rentsafe_url)
        rs_resp.raise_for_status()
        rs_digest = hashlib.sha256(rs_resp.content).hexdigest()

        # 2. Short-Term Rentals Registration
        str_url, _ = _discover_ckan_resource_url(
            client,
            "short-term-rentals-registration",
            prefer_formats=("CSV",),
            exclude_keywords=(),
        )
        str_resp = client.get(str_url)
        str_resp.raise_for_status()
        str_digest = hashlib.sha256(str_resp.content).hexdigest()

        # 3. DineSafe CSV
        ds_url, _ = _discover_ckan_resource_url(
            client,
            "dinesafe",
            prefer_formats=("CSV",),
            exclude_keywords=("historical",),
        )
        ds_resp = client.get(ds_url)
        ds_resp.raise_for_status()
        ds_digest = hashlib.sha256(ds_resp.content).hexdigest()

    # Parse RentSafeTO
    rs_dedup: dict[str, dict[str, Any]] = {}
    for row in csv.DictReader(io.StringIO(rs_resp.content.decode("utf-8-sig", errors="replace"))):
        rsn = str(row.get("RSN") or row.get("_id") or "").strip()
        if not rsn:
            continue
        eval_yr = _clean_int(row.get("YEAR EVALUATED"))
        if eval_yr is None:
            dt_str = str(row.get("EVALUATION COMPLETED ON") or "")
            m = re.match(r"^(\d{4})", dt_str)
            eval_yr = int(m.group(1)) if m else None
        prev = rs_dedup.get(rsn)
        if prev is not None and (eval_yr or 0) < (prev["eval_yr"] or 0):
            continue

        ward_num = _clean_int(row.get("WARD"))
        if ward_num is not None and not (1 <= ward_num <= 25):
            ward_num = None
        score = _clean_float(row.get("CURRENT BUILDING EVAL SCORE"), 1)
        lon = _safe_float_opt(row.get("LONGITUDE"))
        lat = _safe_float_opt(row.get("LATITUDE"))
        if lon is not None and not (-80.5 <= lon <= -78.5):
            lon = None
        if lat is not None and not (43.2 <= lat <= 44.5):
            lat = None
        rs_dedup[rsn] = {
            "rsn": rsn,
            "addr": str(row.get("SITE ADDRESS") or rsn).strip(),
            "ward_num": ward_num,
            "ward_name": str(row.get("WARDNAME") or "").strip() or None,
            "year_built": _clean_int(row.get("YEAR BUILT")),
            "storeys": _clean_int(row.get("CONFIRMED STOREYS")),
            "units": _clean_int(row.get("CONFIRMED UNITS")),
            "prop_type": str(row.get("PROPERTY TYPE") or "PRIVATE").strip().upper(),
            "score": score,
            "eval_yr": eval_yr,
            "lon": lon,
            "lat": lat,
        }

    # Parse Short-Term Rentals
    str_counts: dict[tuple[int, str], int] = defaultdict(int)
    str_ward_names_raw: dict[int, str] = {}
    for row in csv.DictReader(io.StringIO(str_resp.content.decode("utf-8-sig", errors="replace"))):
        w_num = _clean_int(row.get("ward_number"))
        if not w_num or not (1 <= w_num <= 25):
            continue
        ptype = str(row.get("property_type") or "Other").strip() or "Other"
        wname = str(row.get("ward_name") or "").strip()
        if wname:
            str_ward_names_raw[w_num] = wname
        str_counts[(w_num, ptype)] += 1

    # Parse DineSafe establishments & inspections
    est_coords: dict[str, tuple[float, float]] = {}
    ds_raw_rows: list[tuple[str, int, str, str]] = []
    ds_types: dict[str, dict[str, int]] = {}
    for row in csv.DictReader(io.StringIO(ds_resp.content.decode("utf-8-sig", errors="replace"))):
        est_id = str(row.get("estId") or row.get("oldEstId") or "").strip()
        status = str(row.get("inspectionStatus") or "").strip()
        dt_str = str(row.get("inspectionDate") or "").strip()
        est_type = str(row.get("typeDesc") or "Other").strip() or "Other"
        m = re.match(r"^(\d{4})-\d{2}-\d{2}", dt_str)
        if not est_id or not status or not m:
            continue
        yr = int(m.group(1))
        if yr < 2016:
            continue
        lat = _safe_float_opt(row.get("latitude"))
        lon = _safe_float_opt(row.get("longitude"))
        if lon is not None and lat is not None and -80.5 <= lon <= -78.5 and 43.2 <= lat <= 44.5:
            est_coords.setdefault(est_id, (lon, lat))
        ds_raw_rows.append((est_id, yr, status, est_type))

        t_rec = ds_types.setdefault(
            est_type, {"total": 0, "pass": 0, "cond": 0, "closed": 0}
        )
        t_rec["total"] += 1
        s_low = status.lower()
        if s_low == "pass":
            t_rec["pass"] += 1
        elif "conditional" in s_low:
            t_rec["cond"] += 1
        elif "closed" in s_low:
            t_rec["closed"] += 1

    with get_connection(dsn) as conn:
        ensure_phase3_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT ward_number, ward_name FROM toronto_wards")
            ward_names = {int(r["ward_number"]): str(r["ward_name"]) for r in cur.fetchall()}

            # Spatial join unique DineSafe establishments to Toronto wards via pure PostGIS SQL
            est_to_ward: dict[str, int] = {}
            if est_coords:
                e_ids = list(est_coords.keys())
                e_lons = [est_coords[eid][0] for eid in e_ids]
                e_lats = [est_coords[eid][1] for eid in e_ids]
                cur.execute(
                    """
                    WITH pts AS (
                        SELECT id,
                               ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952) AS geom
                        FROM UNNEST(%s::text[], %s::double precision[], %s::double precision[]) AS t(id, lon, lat)
                    )
                    SELECT p.id, w.ward_number
                    FROM pts p
                    JOIN toronto_wards w ON ST_Intersects(p.geom, w.geom_2952)
                    """,
                    (e_ids, e_lons, e_lats),
                )
                for r in cur.fetchall():
                    est_to_ward[str(r["id"])] = int(r["ward_number"])

            # Fill missing RentSafe wards via PostGIS if coordinates exist
            rs_missing = [b for b in rs_dedup.values() if b["ward_num"] is None and b["lon"] is not None and b["lat"] is not None]
            if rs_missing:
                cur.execute(
                    """
                    WITH pts AS (
                        SELECT id,
                               ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952) AS geom
                        FROM UNNEST(%s::text[], %s::double precision[], %s::double precision[]) AS t(id, lon, lat)
                    )
                    SELECT p.id, w.ward_number
                    FROM pts p
                    JOIN toronto_wards w ON ST_Intersects(p.geom, w.geom_2952)
                    """,
                    (
                        [b["rsn"] for b in rs_missing],
                        [b["lon"] for b in rs_missing],
                        [b["lat"] for b in rs_missing],
                    ),
                )
                for r in cur.fetchall():
                    b = rs_dedup.get(str(r["id"]))
                    if b:
                        b["ward_num"] = int(r["ward_number"])

            ds_agg: dict[tuple[int, int, str], dict[str, Any]] = {}
            for est_id, yr, status, _etype in ds_raw_rows:
                w_num = est_to_ward.get(est_id)
                if not w_num:
                    continue
                key = (yr, w_num, status)
                rec = ds_agg.setdefault(key, {"cnt": 0, "ests": set()})
                rec["cnt"] += 1
                rec["ests"].add(est_id)

            cur.execute(
                "TRUNCATE TABLE civic_rentsafe_buildings, civic_str_ward_summary, civic_dinesafe_ward_summary, civic_dinesafe_types"
            )
            cur.executemany(
                """
                INSERT INTO civic_rentsafe_buildings (
                    jurisdiction_id, rsn, site_address, ward_number, ward_name,
                    year_built, confirmed_storeys, confirmed_units, property_type,
                    current_score, evaluation_year, lon, lat
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        DEFAULT_JURISDICTION_ID,
                        b["rsn"],
                        b["addr"],
                        b["ward_num"],
                        ward_names.get(b["ward_num"], b["ward_name"]) if b["ward_num"] else b["ward_name"],
                        b["year_built"],
                        b["storeys"],
                        b["units"],
                        b["prop_type"],
                        b["score"],
                        b["eval_yr"],
                        b["lon"],
                        b["lat"],
                    )
                    for b in rs_dedup.values()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_str_ward_summary (
                    jurisdiction_id, ward_number, ward_name, property_type, active_count
                )
                VALUES (%s,%s,%s,%s,%s)
                """,
                [
                    (
                        DEFAULT_JURISDICTION_ID,
                        w_num,
                        ward_names.get(w_num) or str_ward_names_raw.get(w_num) or f"Ward {w_num}",
                        ptype,
                        cnt,
                    )
                    for (w_num, ptype), cnt in str_counts.items()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_dinesafe_ward_summary (
                    jurisdiction_id, year, ward_number, ward_name, status, inspection_count, establishment_count
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        DEFAULT_JURISDICTION_ID,
                        yr,
                        w_num,
                        ward_names.get(w_num, f"Ward {w_num}"),
                        status,
                        rec["cnt"],
                        len(rec["ests"]),
                    )
                    for (yr, w_num, status), rec in ds_agg.items()
                ],
            )
            cur.executemany(
                """
                INSERT INTO civic_dinesafe_types (
                    jurisdiction_id, establishment_type, total_inspections,
                    pass_count, conditional_count, closed_count
                )
                VALUES (%s,%s,%s,%s,%s,%s)
                """,
                [
                    (
                        DEFAULT_JURISDICTION_ID,
                        etype,
                        rec["total"],
                        rec["pass"],
                        rec["cond"],
                        rec["closed"],
                    )
                    for etype, rec in ds_types.items()
                ],
            )

            _upsert_dataset_receipt(
                cur,
                dataset_id="toronto-rentsafe-evaluations",
                provider="City of Toronto Municipal Licensing & Standards",
                title="RentSafeTO Apartment Building Evaluations",
                source_url=RENTSAFE_SOURCE_URL,
                license_name="Open Government Licence - Toronto",
                content_sha256=rs_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(rs_dedup):,} evaluated multi-unit apartment buildings across Toronto wards",
            )
            _upsert_dataset_receipt(
                cur,
                dataset_id="toronto-short-term-rentals",
                provider="City of Toronto Municipal Licensing & Standards",
                title="Short-Term Rentals Active Registrations",
                source_url=STR_SOURCE_URL,
                license_name="Open Government Licence - Toronto",
                content_sha256=str_digest,
                source_crs="Ward 1–25",
                quality_notes=f"{sum(str_counts.values()):,} active short-term rental registrations across 25 wards",
            )
            _upsert_dataset_receipt(
                cur,
                dataset_id="toronto-dinesafe",
                provider="Toronto Public Health",
                title="DineSafe Food Safety Inspection Results (2016–present)",
                source_url=DINESAFE_SOURCE_URL,
                license_name="Open Government Licence - Toronto",
                content_sha256=ds_digest,
                source_crs="EPSG:4326",
                quality_notes=f"{len(ds_raw_rows):,} inspection records spatially joined to Toronto wards",
            )
        conn.commit()

    return {
        "rentsafe_buildings": len(rs_dedup),
        "str_registrations": sum(str_counts.values()),
        "dinesafe_ward_rows": len(ds_agg),
        "dinesafe_types": len(ds_types),
        "rentsafe_sha256_prefix": rs_digest[:16],
        "str_sha256_prefix": str_digest[:16],
        "dinesafe_sha256_prefix": ds_digest[:16],
    }


def _ensure_climate_bootstrapped(dsn: str | None) -> None:
    try:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
                if (cur.fetchone() or {}).get("reg"):
                    cur.execute("SELECT COUNT(*)::int AS c FROM civic_climate_monthly")
                    if int((cur.fetchone() or {}).get("c") or 0) > 0:
                        return
    except Exception:
        return
    try:
        sync_climate_and_environment(dsn=dsn)
    except Exception:
        pass


def _ensure_renters_bootstrapped(dsn: str | None) -> None:
    try:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.civic_rentsafe_buildings') AS reg")
                if (cur.fetchone() or {}).get("reg"):
                    cur.execute("SELECT COUNT(*)::int AS c FROM civic_rentsafe_buildings")
                    if int((cur.fetchone() or {}).get("c") or 0) > 0:
                        return
    except Exception:
        return
    try:
        sync_renters_and_mainstreet(dsn=dsn)
    except Exception:
        pass


def get_live_climate_snapshot(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    force_refresh: bool = False,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return latest live AQHI and hydrometric readings for a Canadian jurisdiction."""
    jur = resolve_jurisdiction(jurisdiction_id)
    jid = jur["jurisdiction_id"]
    now = time.time()
    cached = _CLIMATE_LIVE_CACHE.get(jid)
    if not force_refresh and cached and (now - cached[0]) < _CLIMATE_LIVE_TTL_SEC:
        return cached[1]

    if force_refresh:
        try:
            with httpx.Client(timeout=15.0, follow_redirects=True) as client:
                aqhi_rows, hydro_rows, _, _ = _sync_aqhi_and_hydro_for_jurisdictions(client, (jur,))
            with get_connection(dsn) as conn:
                ensure_phase3_tables(conn)
                with conn.cursor() as cur:
                    if aqhi_rows:
                        cur.execute("DELETE FROM civic_aqhi_latest WHERE jurisdiction_id = %s", (jid,))
                        cur.executemany(
                            """
                            INSERT INTO civic_aqhi_latest (
                                jurisdiction_id, location_name, aqhi_value, risk_level, observed_at, fetched_at
                            )
                            VALUES (%s,%s,%s,%s,%s,NOW())
                            """,
                            aqhi_rows,
                        )
                    if hydro_rows:
                        cur.execute("DELETE FROM civic_hydrometric_latest WHERE jurisdiction_id = %s", (jid,))
                        cur.executemany(
                            """
                            INSERT INTO civic_hydrometric_latest (
                                jurisdiction_id, station_number, station_name, water_level_m, discharge_cms, observed_at, fetched_at
                            )
                            VALUES (%s,%s,%s,%s,%s,%s,NOW())
                            """,
                            hydro_rows,
                        )
                conn.commit()
        except Exception:
            pass

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.civic_aqhi_latest') AS reg")
            has_tbl = bool((cur.fetchone() or {}).get("reg"))
            aqhi: list[dict[str, Any]] = []
            hydro: list[dict[str, Any]] = []
            if has_tbl:
                cur.execute(
                    """
                    SELECT location_name, aqhi_value, risk_level, observed_at, fetched_at
                    FROM civic_aqhi_latest
                    WHERE jurisdiction_id = %s
                    ORDER BY aqhi_value DESC, location_name
                    """,
                    (jid,),
                )
                for r in cur.fetchall():
                    aqhi.append(
                        {
                            "location_name": r["location_name"],
                            "aqhi_value": _clean_float(r["aqhi_value"], 2),
                            "risk_level": r["risk_level"],
                            "observed_at": r["observed_at"].isoformat() if r["observed_at"] else None,
                            "fetched_at": r["fetched_at"].isoformat() if r["fetched_at"] else None,
                        }
                    )
                cur.execute(
                    """
                    SELECT station_number, station_name, water_level_m, discharge_cms, observed_at, fetched_at
                    FROM civic_hydrometric_latest
                    WHERE jurisdiction_id = %s
                    ORDER BY station_name
                    """,
                    (jid,),
                )
                for r in cur.fetchall():
                    hydro.append(
                        {
                            "station_number": r["station_number"],
                            "station_name": r["station_name"],
                            "water_level_m": _clean_float(r["water_level_m"], 3),
                            "discharge_cms": _clean_float(r["discharge_cms"], 3),
                            "observed_at": r["observed_at"].isoformat() if r["observed_at"] else None,
                            "fetched_at": r["fetched_at"].isoformat() if r["fetched_at"] else None,
                        }
                    )

    payload = {
        "jurisdiction_id": jid,
        "jurisdiction_name": jur["name"],
        "source_status": "live" if (aqhi or hydro) else "unavailable",
        "aqhi_observations": aqhi,
        "hydrometric_gauges": hydro,
    }
    _CLIMATE_LIVE_CACHE[jid] = (now, payload)
    return payload


def get_pillar_climate(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Climate, Extreme Weather, Air Quality (AQHI), Hydrometric Gauges & Beach Water Quality."""
    jur = resolve_jurisdiction(jurisdiction_id)
    jid = jur["jurisdiction_id"]
    _ensure_climate_bootstrapped(dsn)
    is_toronto = jid == DEFAULT_JURISDICTION_ID

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                (
                    "eccc-climate-daily",
                    "eccc-aqhi-realtime",
                    "eccc-hydrometric-realtime",
                    "toronto-beaches-water-quality",
                ),
            )
            nbhd_name: str | None = None
            nbhd_ward: int | None = None
            if is_toronto:
                nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
                eff_ward = nbhd_ward if nbhd_ward is not None else ward_number
            else:
                eff_ward = None

            cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("climate", jur)

            # Resolve year bounds safely for this jurisdiction
            cur.execute(
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_climate_monthly WHERE jurisdiction_id = %s",
                (jid,),
            )
            b_row = cur.fetchone() or {}
            if b_row.get("mn") is None:
                return build_planned_pillar_response("climate", jur)

            ds_min = int(b_row["mn"])
            ds_max = int(b_row["mx"])
            eff_from = year_from
            eff_to = year_to
            yr_note: str | None = None
            if year_from is not None or year_to is not None:
                req_from = int(year_from) if year_from is not None else ds_min
                req_to = int(year_to) if year_to is not None else ds_max
                if req_to < ds_min:
                    eff_from, eff_to = ds_min, ds_min
                    yr_note = f"ECCC climate series starts in {ds_min}. Showing {ds_min}."
                elif req_from > ds_max:
                    eff_from, eff_to = ds_max, ds_max
                    yr_note = f"ECCC climate series runs through {ds_max}. Showing {ds_max}."
                else:
                    eff_from = max(req_from, ds_min)
                    eff_to = min(req_to, ds_max)

            # Station metadata for scope disclosure
            cur.execute(
                """
                SELECT station_id, station_name
                FROM civic_climate_monthly
                WHERE jurisdiction_id = %s
                ORDER BY year DESC, month DESC
                LIMIT 1
                """,
                (jid,),
            )
            st_row = cur.fetchone() or {}
            station_id = str(st_row.get("station_id") or "")
            station_name = str(st_row.get("station_name") or jur["name"])

            # Annual trend (always full multi-year series for trend chart, plus filtered KPIs)
            cur.execute(
                """
                SELECT year,
                       ROUND(AVG(mean_temp_c)::numeric, 2)::float AS mean_temp_c,
                       ROUND(MAX(max_temp_c)::numeric, 1)::float AS max_temp_c,
                       ROUND(MIN(min_temp_c)::numeric, 1)::float AS min_temp_c,
                       ROUND(COALESCE(SUM(total_precip_mm), 0)::numeric, 1)::float AS total_precip_mm,
                       COALESCE(SUM(extreme_heat_days), 0)::int AS extreme_heat_days,
                       COALESCE(SUM(extreme_cold_days), 0)::int AS extreme_cold_days,
                       COALESCE(SUM(heavy_rain_days), 0)::int AS heavy_rain_days,
                       COALESCE(SUM(obs_days), 0)::int AS obs_days
                FROM civic_climate_monthly
                WHERE jurisdiction_id = %s
                GROUP BY year
                ORDER BY year
                """,
                (jid,),
            )
            annual_trend = [
                {
                    "year": int(r["year"]),
                    "mean_temp_c": _clean_float(r["mean_temp_c"], 2),
                    "max_temp_c": _clean_float(r["max_temp_c"], 1),
                    "min_temp_c": _clean_float(r["min_temp_c"], 1),
                    "total_precip_mm": _clean_float(r["total_precip_mm"], 1),
                    "extreme_heat_days": int(r["extreme_heat_days"]),
                    "extreme_cold_days": int(r["extreme_cold_days"]),
                    "heavy_rain_days": int(r["heavy_rain_days"]),
                    "obs_days": int(r["obs_days"]),
                }
                for r in cur.fetchall()
            ]

            # Monthly series for active year range
            cur.execute(
                """
                SELECT year, month, mean_temp_c, max_temp_c, min_temp_c,
                       total_precip_mm, extreme_heat_days, extreme_cold_days, heavy_rain_days
                FROM civic_climate_monthly
                WHERE jurisdiction_id = %s
                  AND (%s::int IS NULL OR year >= %s::int)
                  AND (%s::int IS NULL OR year <= %s::int)
                ORDER BY year, month
                """,
                (jid, eff_from, eff_from, eff_to, eff_to),
            )
            monthly_climate = [
                {
                    "period": f"{int(r['year'])}-{int(r['month']):02d}",
                    "month_label": f"{_MONTH_LABELS[int(r['month']) - 1]} {int(r['year'])}",
                    "mean_temp_c": _clean_float(r["mean_temp_c"], 1),
                    "max_temp_c": _clean_float(r["max_temp_c"], 1),
                    "min_temp_c": _clean_float(r["min_temp_c"], 1),
                    "total_precip_mm": _clean_float(r["total_precip_mm"], 1),
                    "extreme_heat_days": int(r["extreme_heat_days"]),
                    "heavy_rain_days": int(r["heavy_rain_days"]),
                }
                for r in cur.fetchall()
            ]

            # Live AQHI & Hydrometric gauges
            cur.execute(
                """
                SELECT location_name, aqhi_value, risk_level, observed_at
                FROM civic_aqhi_latest
                WHERE jurisdiction_id = %s
                ORDER BY aqhi_value DESC, location_name
                """,
                (jid,),
            )
            aqhi_live = [
                {
                    "location_name": r["location_name"],
                    "aqhi_value": _clean_float(r["aqhi_value"], 2),
                    "risk_level": r["risk_level"],
                    "observed_at": r["observed_at"].isoformat() if r["observed_at"] else None,
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT station_number, station_name, water_level_m, discharge_cms, observed_at
                FROM civic_hydrometric_latest
                WHERE jurisdiction_id = %s
                ORDER BY station_name
                """,
                (jid,),
            )
            hydrometric_gauges = [
                {
                    "station_number": r["station_number"],
                    "station_name": r["station_name"],
                    "water_level_m": _clean_float(r["water_level_m"], 3),
                    "discharge_cms": _clean_float(r["discharge_cms"], 3),
                    "observed_at": r["observed_at"].isoformat() if r["observed_at"] else None,
                }
                for r in cur.fetchall()
            ]

            # Beach water quality (Toronto only)
            beach_annual: list[dict[str, Any]] = []
            beach_summary: list[dict[str, Any]] = []
            if is_toronto:
                cur.execute(
                    """
                    SELECT year,
                           COALESCE(SUM(sample_count), 0)::int AS samples,
                           COALESCE(SUM(safe_samples), 0)::int AS safe_samples,
                           COALESCE(SUM(advisory_samples), 0)::int AS advisory_samples,
                           ROUND(AVG(mean_ecoli)::numeric, 1)::float AS mean_ecoli
                    FROM civic_beach_water_quality
                    WHERE jurisdiction_id = %s
                    GROUP BY year
                    ORDER BY year
                    """,
                    (jid,),
                )
                for r in cur.fetchall():
                    s_cnt = int(r["samples"])
                    safe = int(r["safe_samples"])
                    beach_annual.append(
                        {
                            "year": int(r["year"]),
                            "samples": s_cnt,
                            "safe_samples": safe,
                            "advisory_samples": int(r["advisory_samples"]),
                            "safe_pct": round((safe / s_cnt) * 100.0, 1) if s_cnt > 0 else 0.0,
                            "mean_ecoli": _clean_float(r["mean_ecoli"], 1),
                        }
                    )

                cur.execute(
                    """
                    SELECT beach_name,
                           COALESCE(SUM(sample_count), 0)::int AS samples,
                           COALESCE(SUM(safe_samples), 0)::int AS safe_samples,
                           COALESCE(SUM(advisory_samples), 0)::int AS advisory_samples,
                           ROUND(AVG(mean_ecoli)::numeric, 1)::float AS mean_ecoli,
                           ROUND(MAX(max_ecoli)::numeric, 1)::float AS max_ecoli
                    FROM civic_beach_water_quality
                    WHERE jurisdiction_id = %s
                      AND (%s::int IS NULL OR year >= %s::int)
                      AND (%s::int IS NULL OR year <= %s::int)
                    GROUP BY beach_name
                    ORDER BY SUM(safe_samples)::float / GREATEST(SUM(sample_count), 1) DESC, beach_name
                    """,
                    (jid, eff_from, eff_from, eff_to, eff_to),
                )
                for r in cur.fetchall():
                    s_cnt = int(r["samples"])
                    safe = int(r["safe_samples"])
                    beach_summary.append(
                        {
                            "beach_name": r["beach_name"],
                            "samples": s_cnt,
                            "safe_samples": safe,
                            "advisory_samples": int(r["advisory_samples"]),
                            "safe_pct": round((safe / s_cnt) * 100.0, 1) if s_cnt > 0 else 0.0,
                            "mean_ecoli": _clean_float(r["mean_ecoli"], 1),
                            "max_ecoli": _clean_float(r["max_ecoli"], 1),
                        }
                    )

            # Toronto 311 Storm / Basement Flooding / Drainage / Forestry demand
            storm_311_trend: list[dict[str, Any]] = []
            if is_toronto:
                cur.execute(
                    """
                    SELECT year,
                           COALESCE(SUM(request_count), 0)::int AS storm_requests
                    FROM civic_311_monthly_summary
                    WHERE year >= 2016
                      AND (%s::int IS NULL OR ward_number = %s::int)
                      AND (
                          service_request_type ILIKE '%%flood%%'
                          OR service_request_type ILIKE '%%catch basin%%'
                          OR service_request_type ILIKE '%%storm%%'
                          OR service_request_type ILIKE '%%sewer%%'
                          OR service_request_type ILIKE '%%downed tree%%'
                      )
                    GROUP BY year
                    ORDER BY year
                    """,
                    (eff_ward, eff_ward),
                )
                storm_311_trend = [
                    {"year": int(r["year"]), "storm_requests": int(r["storm_requests"])}
                    for r in cur.fetchall()
                ]

            # Cross-Canada benchmark for latest complete year (prefer 2025 or max year with >=10 months)
            cur.execute(
                """
                WITH yr_cov AS (
                    SELECT year, COUNT(*)::int AS cnt
                    FROM civic_climate_monthly
                    GROUP BY year
                    HAVING COUNT(*) >= 10
                    ORDER BY year DESC
                    LIMIT 1
                ),
                ref_yr AS (
                    SELECT COALESCE((SELECT year FROM yr_cov), (SELECT MAX(year) FROM civic_climate_monthly)) AS yr
                ),
                aq AS (
                    SELECT jurisdiction_id, ROUND(AVG(aqhi_value)::numeric, 1)::float AS latest_aqhi
                    FROM civic_aqhi_latest
                    GROUP BY jurisdiction_id
                )
                SELECT j.jurisdiction_id, j.name, j.province_code, j.region_group,
                       MAX(c.station_name) AS station_name,
                       (SELECT yr FROM ref_yr)::int AS benchmark_year,
                       ROUND(AVG(c.mean_temp_c)::numeric, 2)::float AS mean_temp_c,
                       ROUND(COALESCE(SUM(c.total_precip_mm), 0)::numeric, 1)::float AS total_precip_mm,
                       COALESCE(SUM(c.extreme_heat_days), 0)::int AS extreme_heat_days,
                       COALESCE(SUM(c.extreme_cold_days), 0)::int AS extreme_cold_days,
                       COALESCE(SUM(c.heavy_rain_days), 0)::int AS heavy_rain_days,
                       aq.latest_aqhi
                FROM civic_jurisdictions j
                JOIN civic_climate_monthly c
                  ON c.jurisdiction_id = j.jurisdiction_id
                 AND c.year = (SELECT yr FROM ref_yr)
                LEFT JOIN aq ON aq.jurisdiction_id = j.jurisdiction_id
                GROUP BY j.jurisdiction_id, j.name, j.province_code, j.region_group, aq.latest_aqhi
                ORDER BY (j.jurisdiction_id = %s) DESC, j.region_group, j.name
                """,
                (jid,),
            )
            city_benchmark = [
                {
                    "jurisdiction_id": r["jurisdiction_id"],
                    "name": r["name"],
                    "province_code": r["province_code"],
                    "region_group": r["region_group"],
                    "station_name": r["station_name"],
                    "benchmark_year": int(r["benchmark_year"]),
                    "mean_temp_c": _clean_float(r["mean_temp_c"], 2),
                    "total_precip_mm": _clean_float(r["total_precip_mm"], 1),
                    "extreme_heat_days": int(r["extreme_heat_days"]),
                    "extreme_cold_days": int(r["extreme_cold_days"]),
                    "heavy_rain_days": int(r["heavy_rain_days"]),
                    "latest_aqhi": _clean_float(r["latest_aqhi"], 1),
                }
                for r in cur.fetchall()
            ]

    # Compute KPIs from selected window (or latest full year vs prior year)
    filtered_years = [
        r for r in annual_trend
        if (eff_from is None or r["year"] >= eff_from) and (eff_to is None or r["year"] <= eff_to)
    ]
    focus_row = filtered_years[-1] if filtered_years else (annual_trend[-1] if annual_trend else {})
    focus_yr = focus_row.get("year")
    prev_row = next((r for r in annual_trend if focus_yr and r["year"] == focus_yr - 1), None)

    mean_t = focus_row.get("mean_temp_c")
    temp_delta = round(mean_t - prev_row["mean_temp_c"], 2) if (mean_t is not None and prev_row and prev_row.get("mean_temp_c") is not None) else None
    heat_days = sum(r["extreme_heat_days"] for r in filtered_years)
    storm_days = sum(r["heavy_rain_days"] for r in filtered_years)
    precip_tot = round(sum(r["total_precip_mm"] or 0.0 for r in filtered_years), 1)
    span_label = f"{filtered_years[0]['year']}–{filtered_years[-1]['year']}" if len(filtered_years) > 1 else str(focus_yr or "Latest")

    primary_aqhi = aqhi_live[0] if aqhi_live else None
    if is_toronto and beach_summary:
        tot_b_samp = sum(b["samples"] for b in beach_summary)
        tot_b_safe = sum(b["safe_samples"] for b in beach_summary)
        safe_pct = round((tot_b_safe / tot_b_samp) * 100.0, 1) if tot_b_samp > 0 else None
        fourth_kpi = {
            "id": "climate_beaches",
            "label": "Beach Safe-Swim Rate",
            "display_value": f"{safe_pct:.1f}%" if safe_pct is not None else "—",
            "sublabel": f"{tot_b_safe:,} / {tot_b_samp:,} samples ≤100 E. coli · {len(beach_summary)} beaches ({span_label})",
            "provenance": _prov(receipts, "toronto-beaches-water-quality", "2016–present"),
        }
    else:
        fourth_kpi = {
            "id": "climate_gauges",
            "label": "Active River Gauges",
            "display_value": f"{len(hydrometric_gauges):,}",
            "sublabel": (
                f"{hydrometric_gauges[0]['station_name']}: {hydrometric_gauges[0]['water_level_m']} m"
                if hydrometric_gauges and hydrometric_gauges[0].get("water_level_m") is not None
                else "Water Survey of Canada real-time watershed telemetry"
            ),
            "provenance": _prov(receipts, "eccc-hydrometric-realtime", "Real-time"),
        }

    area_note_parts: list[str] = [
        f"Climate observations use official ECCC station {station_name} ({station_id})."
    ]
    if is_toronto and (nbhd_name or ward_number is not None):
        area_note_parts.append(
            f"311 storm & drainage counts reflect Ward {eff_ward}; ECCC weather, AQHI & beaches are citywide/station-based."
        )
    merged_note = _merge_notes(" ".join(area_note_parts), [yr_note] if yr_note else [])

    return {
        "pillar": "climate",
        "coverage_status": "live" if is_toronto else "federal_provincial",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number if is_toronto else None,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "year_from": eff_from,
            "year_to": eff_to,
            "station_id": station_id,
            "station_name": station_name,
            "note": merged_note,
        },
        "kpis": [
            {
                "id": "climate_mean_temp",
                "label": f"Mean Temp ({focus_yr or 'Latest'})",
                "display_value": f"{mean_t:.1f}°C" if mean_t is not None else "—",
                "sublabel": f"Min {focus_row.get('min_temp_c', '—')}°C · Max {focus_row.get('max_temp_c', '—')}°C · {station_name}",
                "delta_pct": temp_delta,
                "delta_hint": f"vs {focus_yr - 1} (°C)" if temp_delta is not None and focus_yr else None,
                "good_direction": "neutral",
                "provenance": _prov(receipts, "eccc-climate-daily", "2016–present"),
            },
            {
                "id": "climate_extremes",
                "label": f"Extreme Heat / Storm Days",
                "display_value": f"{heat_days:,} / {storm_days:,}",
                "sublabel": f"Days ≥30°C / Days ≥25mm rain · {precip_tot:,.0f} mm total ({span_label})",
                "provenance": _prov(receipts, "eccc-climate-daily", "2016–present"),
            },
            {
                "id": "climate_aqhi",
                "label": "Live Air Quality (AQHI)",
                "display_value": (
                    f"{primary_aqhi['aqhi_value']:.1f} · {primary_aqhi['risk_level'].replace(' Risk', '')}"
                    if primary_aqhi and primary_aqhi.get("aqhi_value") is not None
                    else "—"
                ),
                "sublabel": (
                    f"{primary_aqhi['location_name']} · {len(aqhi_live)} station(s) reporting"
                    if primary_aqhi
                    else "No active AQHI station matched"
                ),
                "provenance": _prov(receipts, "eccc-aqhi-realtime", "Real-time"),
            },
            fourth_kpi,
        ],
        "annual_trend": annual_trend,
        "monthly_climate": monthly_climate,
        "aqhi_live": aqhi_live,
        "hydrometric_gauges": hydrometric_gauges,
        "beach_water_quality": {
            "annual_summary": beach_annual,
            "by_beach": beach_summary,
        },
        "storm_311_trend": storm_311_trend,
        "city_benchmark": city_benchmark,
        "provenance": {
            "climate": _prov(receipts, "eccc-climate-daily", "2016–present"),
            "aqhi": _prov(receipts, "eccc-aqhi-realtime", "Real-time"),
            "hydrometric": _prov(receipts, "eccc-hydrometric-realtime", "Real-time"),
            **(
                {"beaches": _prov(receipts, "toronto-beaches-water-quality", "2016–present")}
                if is_toronto
                else {}
            ),
        },
    }


def get_pillar_renters(
    *,
    jurisdiction_id: str = DEFAULT_JURISDICTION_ID,
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """RentSafeTO Apartment Evaluations, Short-Term Rentals & Main Street DineSafe Inspections."""
    jur = resolve_jurisdiction(jurisdiction_id)
    jid = jur["jurisdiction_id"]
    if jid != DEFAULT_JURISDICTION_ID:
        return build_planned_pillar_response("renters", jur)

    _ensure_renters_bootstrapped(dsn)
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            receipts = _get_dataset_receipts(
                cur,
                ("toronto-rentsafe-evaluations", "toronto-short-term-rentals", "toronto-dinesafe"),
            )
            nbhd_name, nbhd_ward = _resolve_neighbourhood_ward(cur, neighbourhood)
            eff_ward = nbhd_ward if nbhd_ward is not None else ward_number

            cur.execute("SELECT to_regclass('public.civic_rentsafe_buildings') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("renters", jur)

            ds_y0, ds_y1, ds_note = _resolve_dataset_years(
                cur,
                "SELECT MIN(year)::int AS mn, MAX(year)::int AS mx FROM civic_dinesafe_ward_summary WHERE year >= %s",
                year_from,
                year_to,
                label="DineSafe Inspections",
            )

            # RentSafeTO KPIs & Score bands
            cur.execute(
                """
                SELECT COUNT(*)::int AS buildings,
                       COALESCE(SUM(confirmed_units), 0)::int AS total_units,
                       ROUND(AVG(current_score)::numeric, 1)::float AS avg_score,
                       COUNT(*) FILTER (WHERE current_score IS NOT NULL AND current_score < 65)::int AS below_65,
                       COUNT(*) FILTER (WHERE current_score >= 90)::int AS band_90,
                       COUNT(*) FILTER (WHERE current_score >= 80 AND current_score < 90)::int AS band_80,
                       COUNT(*) FILTER (WHERE current_score >= 65 AND current_score < 80)::int AS band_65
                FROM civic_rentsafe_buildings
                WHERE jurisdiction_id = %s
                  AND (%s::int IS NULL OR ward_number = %s::int)
                """,
                (jid, eff_ward, eff_ward),
            )
            rs_tot = cur.fetchone() or {}

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COUNT(b.rsn)::int AS buildings,
                       COALESCE(SUM(b.confirmed_units), 0)::int AS total_units,
                       ROUND(AVG(b.current_score)::numeric, 1)::float AS avg_score,
                       COUNT(*) FILTER (WHERE b.current_score IS NOT NULL AND b.current_score < 65)::int AS below_65_count
                FROM toronto_wards w
                LEFT JOIN civic_rentsafe_buildings b
                  ON b.ward_number = w.ward_number AND b.jurisdiction_id = %s
                GROUP BY w.ward_number, w.ward_name
                ORDER BY avg_score ASC NULLS LAST, w.ward_number
                """,
                (jid,),
            )
            rentsafe_by_ward = [
                {
                    "ward_number": int(r["ward_number"]),
                    "ward_name": r["ward_name"],
                    "buildings": int(r["buildings"]),
                    "total_units": int(r["total_units"]),
                    "avg_score": _clean_float(r["avg_score"], 1) or 0.0,
                    "below_65_count": int(r["below_65_count"]),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT rsn, site_address, ward_number, ward_name, year_built,
                       confirmed_storeys, confirmed_units, property_type,
                       current_score, evaluation_year, lon, lat
                FROM civic_rentsafe_buildings
                WHERE jurisdiction_id = %s
                  AND (%s::int IS NULL OR ward_number = %s::int)
                ORDER BY current_score ASC NULLS LAST, confirmed_units DESC NULLS LAST
                LIMIT 500
                """,
                (jid, eff_ward, eff_ward),
            )
            rentsafe_buildings_table = [
                {
                    "rsn": r["rsn"],
                    "site_address": r["site_address"],
                    "ward_number": r["ward_number"],
                    "ward_name": r["ward_name"],
                    "year_built": r["year_built"],
                    "confirmed_storeys": r["confirmed_storeys"],
                    "confirmed_units": r["confirmed_units"],
                    "property_type": r["property_type"],
                    "current_score": _clean_float(r["current_score"], 1),
                    "evaluation_year": r["evaluation_year"],
                    "lon": _clean_float(r["lon"], 5),
                    "lat": _clean_float(r["lat"], 5),
                }
                for r in cur.fetchall()
            ]

            # Short-Term Rentals
            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(s.active_count), 0)::int AS active_count
                FROM toronto_wards w
                LEFT JOIN civic_str_ward_summary s
                  ON s.ward_number = w.ward_number AND s.jurisdiction_id = %s
                GROUP BY w.ward_number, w.ward_name
                ORDER BY active_count DESC, w.ward_number
                """,
                (jid,),
            )
            str_by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT property_type, COALESCE(SUM(active_count), 0)::int AS active_count
                FROM civic_str_ward_summary
                WHERE jurisdiction_id = %s
                  AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY property_type
                ORDER BY active_count DESC
                """,
                (jid, eff_ward, eff_ward),
            )
            str_by_property_type = [dict(r) for r in cur.fetchall()]
            str_total = sum(int(r["active_count"]) for r in str_by_property_type)

            # DineSafe annual & ward
            cur.execute(
                """
                SELECT year,
                       COALESCE(SUM(CASE WHEN status = 'Pass' THEN inspection_count ELSE 0 END), 0)::int AS pass_count,
                       COALESCE(SUM(CASE WHEN status ILIKE '%%Conditional%%' THEN inspection_count ELSE 0 END), 0)::int AS conditional_count,
                       COALESCE(SUM(CASE WHEN status ILIKE '%%Closed%%' THEN inspection_count ELSE 0 END), 0)::int AS closed_count,
                       COALESCE(SUM(inspection_count), 0)::int AS total_inspections
                FROM civic_dinesafe_ward_summary
                WHERE jurisdiction_id = %s
                  AND (%s::int IS NULL OR ward_number = %s::int)
                GROUP BY year
                ORDER BY year
                """,
                (jid, eff_ward, eff_ward),
            )
            dinesafe_annual: list[dict[str, Any]] = []
            for r in cur.fetchall():
                tot = int(r["total_inspections"])
                pas = int(r["pass_count"])
                dinesafe_annual.append(
                    {
                        "year": int(r["year"]),
                        "pass_count": pas,
                        "conditional_count": int(r["conditional_count"]),
                        "closed_count": int(r["closed_count"]),
                        "total_inspections": tot,
                        "pass_rate_pct": round((pas / tot) * 100.0, 1) if tot > 0 else 0.0,
                    }
                )

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(SUM(CASE WHEN d.status = 'Pass' THEN d.inspection_count ELSE 0 END), 0)::int AS pass_count,
                       COALESCE(SUM(CASE WHEN d.status ILIKE '%%Conditional%%' THEN d.inspection_count ELSE 0 END), 0)::int AS conditional_count,
                       COALESCE(SUM(CASE WHEN d.status ILIKE '%%Closed%%' THEN d.inspection_count ELSE 0 END), 0)::int AS closed_count,
                       COALESCE(SUM(d.inspection_count), 0)::int AS total_inspections
                FROM toronto_wards w
                LEFT JOIN civic_dinesafe_ward_summary d
                  ON d.ward_number = w.ward_number
                 AND d.jurisdiction_id = %s
                 AND (%s::int IS NULL OR d.year >= %s::int)
                 AND (%s::int IS NULL OR d.year <= %s::int)
                GROUP BY w.ward_number, w.ward_name
                ORDER BY (COALESCE(SUM(CASE WHEN d.status ILIKE '%%Conditional%%' OR d.status ILIKE '%%Closed%%' THEN d.inspection_count ELSE 0 END), 0)) DESC, w.ward_number
                """,
                (jid, ds_y0, ds_y0, ds_y1, ds_y1),
            )
            dinesafe_by_ward: list[dict[str, Any]] = []
            for r in cur.fetchall():
                tot = int(r["total_inspections"])
                issues = int(r["conditional_count"]) + int(r["closed_count"])
                dinesafe_by_ward.append(
                    {
                        "ward_number": int(r["ward_number"]),
                        "ward_name": r["ward_name"],
                        "pass_count": int(r["pass_count"]),
                        "conditional_count": int(r["conditional_count"]),
                        "closed_count": int(r["closed_count"]),
                        "issue_count": issues,
                        "total_inspections": tot,
                        "pass_rate_pct": round((int(r["pass_count"]) / tot) * 100.0, 1) if tot > 0 else 0.0,
                    }
                )

            cur.execute(
                """
                SELECT establishment_type, total_inspections, pass_count, conditional_count, closed_count
                FROM civic_dinesafe_types
                WHERE jurisdiction_id = %s
                ORDER BY total_inspections DESC
                LIMIT 12
                """,
                (jid,),
            )
            dinesafe_by_type = [
                {
                    "establishment_type": r["establishment_type"],
                    "total_inspections": int(r["total_inspections"]),
                    "pass_count": int(r["pass_count"]),
                    "conditional_count": int(r["conditional_count"]),
                    "closed_count": int(r["closed_count"]),
                    "issue_rate_pct": round(
                        ((int(r["conditional_count"]) + int(r["closed_count"])) / max(int(r["total_inspections"]), 1)) * 100.0,
                        1,
                    ),
                }
                for r in cur.fetchall()
            ]

    filtered_ds = [
        r for r in dinesafe_annual
        if (ds_y0 is None or r["year"] >= ds_y0) and (ds_y1 is None or r["year"] <= ds_y1)
    ]
    ds_tot_ins = sum(r["total_inspections"] for r in filtered_ds)
    ds_pass_ins = sum(r["pass_count"] for r in filtered_ds)
    ds_issue_ins = sum(r["conditional_count"] + r["closed_count"] for r in filtered_ds)
    ds_pass_rate = round((ds_pass_ins / ds_tot_ins) * 100.0, 1) if ds_tot_ins > 0 else None

    score_bands = [
        {"band": "90–100 (Strong)", "count": int(rs_tot.get("band_90") or 0)},
        {"band": "80–89 (Good)", "count": int(rs_tot.get("band_80") or 0)},
        {"band": "65–79 (Fair)", "count": int(rs_tot.get("band_65") or 0)},
        {"band": "<65 (Needs Audit)", "count": int(rs_tot.get("below_65") or 0)},
    ]

    area_note = (
        f"Showing Ward {eff_ward} ({nbhd_name} resides in Ward {eff_ward}); RentSafeTO, Short-Term Rentals & DineSafe are ward-level."
        if nbhd_name and eff_ward is not None
        else None
    )
    merged_note = _merge_notes(area_note, [ds_note] if ds_note else [])

    return {
        "pillar": "renters",
        "coverage_status": "live",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": nbhd_name,
            "containing_ward": nbhd_ward,
            "year_from": year_from,
            "year_to": year_to,
            "note": merged_note,
        },
        "kpis": [
            {
                "id": "renters_avg_score",
                "label": "Avg RentSafeTO Score",
                "display_value": f"{rs_tot['avg_score']:.1f}%" if rs_tot.get("avg_score") is not None else "—",
                "sublabel": f"{int(rs_tot.get('buildings') or 0):,} evaluated buildings · {int(rs_tot.get('total_units') or 0):,} units",
                "provenance": _prov(receipts, "toronto-rentsafe-evaluations", "Current evaluations"),
            },
            {
                "id": "renters_below_65",
                "label": "Buildings Scoring <65%",
                "display_value": f"{int(rs_tot.get('below_65') or 0):,}",
                "sublabel": "Multi-unit apartment buildings flagged below 65% audit threshold",
                "good_direction": "down",
                "provenance": _prov(receipts, "toronto-rentsafe-evaluations", "Current evaluations"),
            },
            {
                "id": "renters_str_active",
                "label": "Active Short-Term Rentals",
                "display_value": f"{str_total:,}",
                "sublabel": "Registered operators across Toronto ML&S licensing registry",
                "provenance": _prov(receipts, "toronto-short-term-rentals", "Current registry"),
            },
            {
                "id": "renters_dinesafe_pass",
                "label": "DineSafe Pass Rate",
                "display_value": f"{ds_pass_rate:.1f}%" if ds_pass_rate is not None else "—",
                "sublabel": f"{ds_issue_ins:,} conditional/closed out of {ds_tot_ins:,} inspections",
                "provenance": _prov(receipts, "toronto-dinesafe", "2016–present"),
            },
        ],
        "rentsafe_by_ward": rentsafe_by_ward,
        "rentsafe_score_bands": score_bands,
        "rentsafe_buildings_table": rentsafe_buildings_table,
        "str_by_ward": str_by_ward,
        "str_by_property_type": str_by_property_type,
        "dinesafe_annual": dinesafe_annual,
        "dinesafe_by_ward": dinesafe_by_ward,
        "dinesafe_by_type": dinesafe_by_type,
        "provenance": {
            "rentsafe": _prov(receipts, "toronto-rentsafe-evaluations", "Current evaluations"),
            "str": _prov(receipts, "toronto-short-term-rentals", "Current registry"),
            "dinesafe": _prov(receipts, "toronto-dinesafe", "2016–present"),
        },
    }
