"""Phase ON-1 Multi-City Ontario & Pan-Canadian Open Data Engine.

Ingests and serves 4 verified official federal/provincial datasets across all 13 Ontario
cities and all 18 seeded Canadian cities in ASTER Civic (zero synthetic data):
  1. CMHC / StatCan Housing Market (Tables 34-10-0133 Rents, 34-10-0127 Vacancy, 34-10-0156 Starts)
  2. StatCan Crime Severity Index (Table 35-10-0026: Overall, Violent & Non-Violent CSI)
  3. Ontario Municipal Financial Information Return (FIR CSVs 2020-2025: Revenues, Expenses, Debt)
  4. Ontario Health ED Wait Times (41 EDs across 13 Ontario cities via er_wait_times.py)

Pure psycopg + httpx + stdlib for Vercel serverless parity.
Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import zipfile
from collections import defaultdict
from typing import Any

import httpx

from world_engine.core.er_wait_times import get_er_wait_times_summary, sync_ontario_er_wait_times
from world_engine.core.jurisdictions import CANADIAN_JURISDICTIONS, build_planned_pillar_response
from world_engine.db import get_connection

STATCAN_RENTS_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/34100133-eng.zip"
STATCAN_VACANCY_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/34100127-eng.zip"
STATCAN_STARTS_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/34100156-eng.zip"
STATCAN_CSI_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/35100026-eng.zip"
ONTARIO_FIR_ZIP_URL = "https://efis.fma.csc.gov.on.ca/fir/MultiYearReport/fir_data_{year}.zip"

HTTP_HEADERS = {"User-Agent": "ASTER-Civic-MultiCity/1.0 (+official-open-data)"}
MIN_YEAR = 2016
FIR_YEARS = (2020, 2021, 2022, 2023, 2024, 2025)

# Mapping: jurisdiction_id -> (geo_prefix, cma_label, is_cma_proxy)
CMA_MAPPING: dict[str, tuple[str, str, bool]] = {
    "ca-on-toronto": ("Toronto, Ontario", "Toronto CMA", False),
    "ca-on-mississauga": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-brampton": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-vaughan": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-markham": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-richmond-hill": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-oakville": ("Toronto, Ontario", "Toronto CMA (Regional)", True),
    "ca-on-burlington": ("Hamilton, Ontario", "Hamilton CMA (Regional)", True),
    "ca-on-oshawa": ("Oshawa, Ontario", "Oshawa CMA", False),
    "ca-on-ottawa": ("Ottawa-Gatineau, Ontario part", "Ottawa-Gatineau (ON)", False),
    "ca-on-hamilton": ("Hamilton, Ontario", "Hamilton CMA", False),
    "ca-on-kitchener-waterloo": ("Kitchener-Cambridge-Waterloo, Ontario", "Kitchener-Cambridge-Waterloo CMA", False),
    "ca-on-london": ("London, Ontario", "London CMA", False),
    "ca-bc-vancouver": ("Vancouver, British Columbia", "Vancouver CMA", False),
    "ca-ab-calgary": ("Calgary, Alberta", "Calgary CMA", False),
    "ca-ab-edmonton": ("Edmonton, Alberta", "Edmonton CMA", False),
    "ca-qc-montreal": ("Montréal, Quebec", "Montréal CMA", False),
    "ca-ns-halifax": ("Halifax, Nova Scotia", "Halifax CMA", False),
}

# Ontario FIR SGC codes (normalized without leading zero) -> jurisdiction_id
FIR_SGC_MAP: dict[str, str] = {
    "20005": "ca-on-toronto",
    "6008": "ca-on-ottawa",
    "21005": "ca-on-mississauga",
    "21010": "ca-on-brampton",
    "25005": "ca-on-hamilton",
    "19028": "ca-on-vaughan",
    "19036": "ca-on-markham",
    "19038": "ca-on-richmond-hill",
    "24001": "ca-on-oakville",
    "24002": "ca-on-burlington",
    "18013": "ca-on-oshawa",
    "30013": "ca-on-kitchener-waterloo",
    "30016": "ca-on-kitchener-waterloo",
    "39036": "ca-on-london",
}

FIR_EXPENSE_SLCS: dict[str, str] = {
    "slc.40X.L0299.C01.11": "General government",
    "slc.40X.L0499.C01.11": "Protection services",
    "slc.40X.L0699.C01.11": "Transportation services",
    "slc.40X.L0899.C01.11": "Environmental services",
    "slc.40X.L1099.C01.11": "Health services",
    "slc.40X.L1299.C01.11": "Social & family services",
    "slc.40X.L1499.C01.11": "Social housing",
    "slc.40X.L1699.C01.11": "Recreation & culture",
    "slc.40X.L1899.C01.11": "Planning & development",
}

_JUR_NAMES: dict[str, str] = {j["jurisdiction_id"]: j["name"] for j in CANADIAN_JURISDICTIONS}
_JUR_PROV: dict[str, str] = {j["jurisdiction_id"]: j["province_code"] for j in CANADIAN_JURISDICTIONS}

_DDL = """
CREATE TABLE IF NOT EXISTS civic_cmhc_housing_annual (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    cma_name TEXT NOT NULL,
    is_cma_proxy BOOLEAN NOT NULL DEFAULT FALSE,
    avg_rent_bachelor DOUBLE PRECISION,
    avg_rent_1br DOUBLE PRECISION,
    avg_rent_2br DOUBLE PRECISION,
    avg_rent_3br DOUBLE PRECISION,
    vacancy_rate_pct DOUBLE PRECISION,
    housing_starts_total INT,
    housing_starts_single INT,
    housing_starts_multi INT,
    PRIMARY KEY (jurisdiction_id, year)
);

CREATE TABLE IF NOT EXISTS civic_statcan_csi_annual (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    cma_name TEXT NOT NULL,
    is_cma_proxy BOOLEAN NOT NULL DEFAULT FALSE,
    csi_overall DOUBLE PRECISION,
    csi_violent DOUBLE PRECISION,
    csi_non_violent DOUBLE PRECISION,
    csi_yoy_pct DOUBLE PRECISION,
    PRIMARY KEY (jurisdiction_id, year)
);

CREATE TABLE IF NOT EXISTS civic_ontario_fir_annual (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    municipality_label TEXT NOT NULL,
    population INT,
    households INT,
    total_revenues_cad DOUBLE PRECISION,
    total_expenses_cad DOUBLE PRECISION,
    property_tax_cad DOUBLE PRECISION,
    user_fees_cad DOUBLE PRECISION,
    financial_assets_cad DOUBLE PRECISION,
    total_liabilities_cad DOUBLE PRECISION,
    net_financial_assets_cad DOUBLE PRECISION,
    PRIMARY KEY (jurisdiction_id, year)
);

CREATE TABLE IF NOT EXISTS civic_ontario_fir_expenses (
    jurisdiction_id TEXT NOT NULL,
    year INT NOT NULL,
    category TEXT NOT NULL,
    amount_cad DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (jurisdiction_id, year, category)
);
"""


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s in ("..", "...", "x", "F", "X", "N/A"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _safe_int(val: Any) -> int | None:
    f = _safe_float(val)
    return int(round(f)) if f is not None else None


def _upsert_receipt(
    cur: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    content_sha256: str,
    quality_notes: str,
) -> None:
    cur.execute(
        """
        INSERT INTO datasets (
            dataset_id, provider, title, source_url, license, content_sha256,
            source_crs, retrieved_at, quality_notes
        )
        VALUES (%s,%s,%s,%s,%s,%s,%s,NOW(),%s)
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
            "non-spatial (StatCan CMA / Ontario Municipal SGC)",
            quality_notes,
        ),
    )


def _match_prefix_to_jurs(geo: str) -> list[tuple[str, str, bool]]:
    g = geo.strip()
    if g == "Montréal excluding Saint-Jérôme, Quebec":
        return []
    out: list[tuple[str, str, bool]] = []
    for jid, (prefix, label, is_proxy) in CMA_MAPPING.items():
        if prefix == "Montréal, Quebec":
            if g == "Montréal, Quebec" or g.startswith("Montréal, Quebec ["):
                out.append((jid, label, is_proxy))
        elif g == prefix or g.startswith(f"{prefix},") or g.startswith(f"{prefix} ["):
            out.append((jid, label, is_proxy))
    return out


def _download_statcan_rows(url: str) -> tuple[list[dict[str, str]], str]:
    with httpx.Client(timeout=45.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        content = r.content
    digest = hashlib.sha256(content).hexdigest()
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        csv_name = next(n for n in zf.namelist() if n.endswith(".csv") and "MetaData" not in n)
        with zf.open(csv_name) as fh:
            reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))
            return list(reader), digest


def sync_cmhc_housing_market(dsn: str | None = None) -> dict[str, Any]:
    """Download & ingest official CMHC/StatCan Rents, Vacancy & Housing Starts across all 18 cities."""
    rents_rows, rents_sha = _download_statcan_rows(STATCAN_RENTS_URL)
    vac_rows, vac_sha = _download_statcan_rows(STATCAN_VACANCY_URL)
    starts_rows, starts_sha = _download_statcan_rows(STATCAN_STARTS_URL)

    # Accumulate by (jurisdiction_id, year)
    grid: dict[tuple[str, int], dict[str, Any]] = {}

    def _slot(jid: str, yr: int, cma_name: str, is_proxy: bool) -> dict[str, Any]:
        key = (jid, yr)
        if key not in grid:
            grid[key] = {
                "jurisdiction_id": jid,
                "year": yr,
                "cma_name": cma_name,
                "is_cma_proxy": is_proxy,
                "avg_rent_bachelor": None,
                "avg_rent_1br": None,
                "avg_rent_2br": None,
                "avg_rent_3br": None,
                "vacancy_rate_pct": None,
                "housing_starts_total": None,
                "housing_starts_single": None,
                "housing_starts_multi": None,
            }
        return grid[key]

    unit_col = {
        "Bachelor units": "avg_rent_bachelor",
        "One bedroom units": "avg_rent_1br",
        "Two bedroom units": "avg_rent_2br",
        "Three bedroom units": "avg_rent_3br",
    }
    for row in rents_rows:
        if (row.get("Type of structure") or "").strip() != "Apartment structures of three units and over":
            continue
        col = unit_col.get((row.get("Type of unit") or "").strip())
        if not col:
            continue
        try:
            yr = int((row.get("REF_DATE") or "")[:4])
        except ValueError:
            continue
        if yr < MIN_YEAR:
            continue
        val = _safe_float(row.get("VALUE"))
        if val is None:
            continue
        for jid, label, is_proxy in _match_prefix_to_jurs(row.get("GEO") or ""):
            _slot(jid, yr, label, is_proxy)[col] = round(val, 2)

    for row in vac_rows:
        try:
            yr = int((row.get("REF_DATE") or "")[:4])
        except ValueError:
            continue
        if yr < MIN_YEAR:
            continue
        val = _safe_float(row.get("VALUE"))
        if val is None:
            continue
        for jid, label, is_proxy in _match_prefix_to_jurs(row.get("GEO") or ""):
            _slot(jid, yr, label, is_proxy)["vacancy_rate_pct"] = round(val, 2)

    starts_acc: dict[tuple[str, int], dict[str, int]] = defaultdict(lambda: {"total": 0, "single": 0, "multi": 0, "cnt": 0})
    starts_meta: dict[tuple[str, int], tuple[str, bool]] = {}
    for row in starts_rows:
        rd = (row.get("REF_DATE") or "").strip()
        if len(rd) < 4:
            continue
        try:
            yr = int(rd[:4])
        except ValueError:
            continue
        if yr < MIN_YEAR:
            continue
        ut = (row.get("Type of unit") or "").strip()
        if ut not in ("Total units", "Single-detached units", "Apartment and other unit types"):
            continue
        val = _safe_int(row.get("VALUE"))
        if val is None:
            continue
        for jid, label, is_proxy in _match_prefix_to_jurs(row.get("GEO") or ""):
            k = (jid, yr)
            starts_meta[k] = (label, is_proxy)
            if ut == "Total units":
                starts_acc[k]["total"] += val
                starts_acc[k]["cnt"] += 1
            elif ut == "Single-detached units":
                starts_acc[k]["single"] += val
            else:
                starts_acc[k]["multi"] += val

    for (jid, yr), acc in starts_acc.items():
        if acc["cnt"] == 0:
            continue
        label, is_proxy = starts_meta[(jid, yr)]
        s = _slot(jid, yr, label, is_proxy)
        s["housing_starts_total"] = acc["total"]
        s["housing_starts_single"] = acc["single"]
        s["housing_starts_multi"] = acc["multi"]

    rows = [
        (
            v["jurisdiction_id"],
            v["year"],
            v["cma_name"],
            v["is_cma_proxy"],
            v["avg_rent_bachelor"],
            v["avg_rent_1br"],
            v["avg_rent_2br"],
            v["avg_rent_3br"],
            v["vacancy_rate_pct"],
            v["housing_starts_total"],
            v["housing_starts_single"],
            v["housing_starts_multi"],
        )
        for v in sorted(grid.values(), key=lambda x: (x["jurisdiction_id"], x["year"]))
    ]

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_DDL)
            cur.execute("TRUNCATE TABLE civic_cmhc_housing_annual")
            cur.executemany(
                """
                INSERT INTO civic_cmhc_housing_annual (
                    jurisdiction_id, year, cma_name, is_cma_proxy,
                    avg_rent_bachelor, avg_rent_1br, avg_rent_2br, avg_rent_3br,
                    vacancy_rate_pct, housing_starts_total, housing_starts_single, housing_starts_multi
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                rows,
            )
            _upsert_receipt(
                cur,
                dataset_id="statcan-cmhc-rents",
                provider="CMHC / Statistics Canada",
                title="Average Rents for Private Apartments (Table 34-10-0133)",
                source_url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410013301",
                license_name="Statistics Canada Open Licence",
                content_sha256=rents_sha,
                quality_notes=f"{len(rows)} city-year rows across 18 Canadian CMAs (2016+)",
            )
            _upsert_receipt(
                cur,
                dataset_id="statcan-cmhc-vacancy",
                provider="CMHC / Statistics Canada",
                title="Rental Apartment Vacancy Rates (Table 34-10-0127)",
                source_url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410012701",
                license_name="Statistics Canada Open Licence",
                content_sha256=vac_sha,
                quality_notes=f"{len(rows)} city-year rows across 18 Canadian CMAs (2016+)",
            )
            _upsert_receipt(
                cur,
                dataset_id="statcan-cmhc-starts",
                provider="CMHC / Statistics Canada",
                title="Housing Starts by CMA & Dwelling Type (Table 34-10-0156)",
                source_url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3410015601",
                license_name="Statistics Canada Open Licence",
                content_sha256=starts_sha,
                quality_notes=f"{len(rows)} city-year rows aggregated from monthly CMHC starts (2016+)",
            )
        conn.commit()
    return {"dataset": "cmhc_housing", "rows": len(rows), "cities": len({r[0] for r in rows})}


def sync_statcan_csi(dsn: str | None = None) -> dict[str, Any]:
    """Download & ingest official StatCan Crime Severity Index (Table 35-10-0026) across 18 cities + Canada/Ontario."""
    csi_rows, csi_sha = _download_statcan_rows(STATCAN_CSI_URL)
    stat_col = {
        "Crime severity index": "csi_overall",
        "Violent crime severity index": "csi_violent",
        "Non-violent crime severity index": "csi_non_violent",
        "Percent change in crime severity index": "csi_yoy_pct",
    }
    grid: dict[tuple[str, int], dict[str, Any]] = {}

    for row in csi_rows:
        col = stat_col.get((row.get("Statistics") or "").strip())
        if not col:
            continue
        try:
            yr = int((row.get("REF_DATE") or "")[:4])
        except ValueError:
            continue
        if yr < MIN_YEAR:
            continue
        val = _safe_float(row.get("VALUE"))
        if val is None:
            continue
        geo = (row.get("GEO") or "").strip()
        targets: list[tuple[str, str, bool]] = []
        if geo == "Canada":
            targets.append(("ca-canada", "Canada", False))
        elif geo.startswith("Ontario ["):
            targets.append(("ca-on-ontario", "Ontario", False))
        else:
            targets.extend(_match_prefix_to_jurs(geo))
        for jid, label, is_proxy in targets:
            k = (jid, yr)
            if k not in grid:
                grid[k] = {
                    "jurisdiction_id": jid,
                    "year": yr,
                    "cma_name": label,
                    "is_cma_proxy": is_proxy,
                    "csi_overall": None,
                    "csi_violent": None,
                    "csi_non_violent": None,
                    "csi_yoy_pct": None,
                }
            grid[k][col] = round(val, 2)

    rows = [
        (
            v["jurisdiction_id"],
            v["year"],
            v["cma_name"],
            v["is_cma_proxy"],
            v["csi_overall"],
            v["csi_violent"],
            v["csi_non_violent"],
            v["csi_yoy_pct"],
        )
        for v in sorted(grid.values(), key=lambda x: (x["jurisdiction_id"], x["year"]))
    ]

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_DDL)
            cur.execute("TRUNCATE TABLE civic_statcan_csi_annual")
            cur.executemany(
                """
                INSERT INTO civic_statcan_csi_annual (
                    jurisdiction_id, year, cma_name, is_cma_proxy,
                    csi_overall, csi_violent, csi_non_violent, csi_yoy_pct
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                rows,
            )
            _upsert_receipt(
                cur,
                dataset_id="statcan-crime-severity-index",
                provider="Statistics Canada",
                title="Crime Severity Index & Weighted Clearance Rates (Table 35-10-0026)",
                source_url="https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3510002601",
                license_name="Statistics Canada Open Licence",
                content_sha256=csi_sha,
                quality_notes=f"{len(rows)} CMA/benchmark year rows (2016+)",
            )
        conn.commit()
    return {"dataset": "statcan_csi", "rows": len(rows), "cities": len({r[0] for r in rows})}


def sync_ontario_fir(dsn: str | None = None, years: tuple[int, ...] = FIR_YEARS) -> dict[str, Any]:
    """Download & ingest official Ontario Municipal Financial Information Return (FIR) 2020-2025."""
    annual_acc: dict[tuple[str, int], dict[str, float]] = defaultdict(lambda: defaultdict(float))
    exp_acc: dict[tuple[str, int, str], float] = defaultdict(float)
    labels: dict[tuple[str, int], str] = {}
    sha_hasher = hashlib.sha256()
    years_synced: list[int] = []

    target_slcs = {
        "slc.02X.L0040.C01.01": "households",
        "slc.02X.L0041.C01.01": "population",
        "slc.10X.L9910.C01.01": "total_revenues_cad",
        "slc.10X.L2020.C01.01": "total_expenses_cad",
        "slc.10X.L0299.C01.01": "property_tax_cad",
        "slc.10X.L1299.C01.01": "user_fees_cad",
        "slc.40X.L9910.C01.11": "sched40_total_expenses",
        "slc.70X.L9930.C01.01": "financial_assets_cad",
        "slc.70X.L9940.C01.01": "total_liabilities_cad",
        "slc.70X.L9945.C01.01": "net_financial_assets_cad",
    }

    with httpx.Client(timeout=45.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
        for yr in years:
            r = client.get(ONTARIO_FIR_ZIP_URL.format(year=yr))
            if r.status_code != 200:
                continue
            sha_hasher.update(f"{yr}:".encode("utf-8"))
            sha_hasher.update(r.content[:65536])
            sha_hasher.update(str(len(r.content)).encode("utf-8"))
            yr_hits = 0
            with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                fname = next((n for n in zf.namelist() if n.endswith(".csv")), None)
                if not fname:
                    continue
                with zf.open(fname) as fh:
                    reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))
                    for row in reader:
                        sgc = (row.get("SGC_CODE") or "").strip().lstrip("0")
                        jid = FIR_SGC_MAP.get(sgc)
                        if not jid:
                            continue
                        slc = (row.get("SLC") or "").strip()
                        amt = _safe_float(row.get("AMOUNT"))
                        if amt is None:
                            continue
                        if slc in target_slcs:
                            annual_acc[(jid, yr)][target_slcs[slc]] += amt
                            labels[(jid, yr)] = (
                                "Kitchener + Waterloo"
                                if jid == "ca-on-kitchener-waterloo"
                                else _JUR_NAMES.get(jid, (row.get("MUNICIPALITY_DESC") or "").strip())
                            )
                            yr_hits += 1
                        if slc in FIR_EXPENSE_SLCS:
                            exp_acc[(jid, yr, FIR_EXPENSE_SLCS[slc])] += amt
            if yr_hits > 0:
                years_synced.append(yr)

    annual_rows = []
    for (jid, yr), m in sorted(annual_acc.items()):
        # Skip incomplete filings that lack both population and expenses
        tot_exp = m.get("total_expenses_cad") or m.get("sched40_total_expenses")
        if not tot_exp or tot_exp <= 0:
            continue
        pop = int(round(m["population"])) if m.get("population") else None
        hh = int(round(m["households"])) if m.get("households") else None
        annual_rows.append(
            (
                jid,
                yr,
                labels[(jid, yr)],
                pop,
                hh,
                round(m.get("total_revenues_cad", 0.0), 2),
                round(tot_exp, 2),
                round(m.get("property_tax_cad", 0.0), 2),
                round(m.get("user_fees_cad", 0.0), 2),
                round(m.get("financial_assets_cad", 0.0), 2),
                round(m.get("total_liabilities_cad", 0.0), 2),
                round(m.get("net_financial_assets_cad", 0.0), 2),
            )
        )

    valid_keys = {(r[0], r[1]) for r in annual_rows}
    exp_rows = [
        (jid, yr, cat, round(amt, 2))
        for (jid, yr, cat), amt in sorted(exp_acc.items())
        if (jid, yr) in valid_keys
    ]
    digest = sha_hasher.hexdigest()

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_DDL)
            cur.execute("TRUNCATE TABLE civic_ontario_fir_annual")
            cur.execute("TRUNCATE TABLE civic_ontario_fir_expenses")
            cur.executemany(
                """
                INSERT INTO civic_ontario_fir_annual (
                    jurisdiction_id, year, municipality_label, population, households,
                    total_revenues_cad, total_expenses_cad, property_tax_cad, user_fees_cad,
                    financial_assets_cad, total_liabilities_cad, net_financial_assets_cad
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                annual_rows,
            )
            cur.executemany(
                """
                INSERT INTO civic_ontario_fir_expenses (jurisdiction_id, year, category, amount_cad)
                VALUES (%s,%s,%s,%s)
                """,
                exp_rows,
            )
            _upsert_receipt(
                cur,
                dataset_id="ontario-municipal-fir",
                provider="Ontario Ministry of Municipal Affairs and Housing",
                title="Financial Information Return (FIR) for Ontario Municipalities",
                source_url="https://data.ontario.ca/dataset/financial-information-return-fir-for-municipalities",
                license_name="Open Government Licence – Ontario",
                content_sha256=digest,
                quality_notes=f"{len(annual_rows)} municipal-year filings across 13 Ontario cities ({min(years_synced)}-{max(years_synced)})" if years_synced else "0 filings",
            )
        conn.commit()
    return {
        "dataset": "ontario_fir",
        "annual_rows": len(annual_rows),
        "expense_rows": len(exp_rows),
        "years": years_synced,
        "cities": len({r[0] for r in annual_rows}),
    }


def _receipt_badge(cur: Any, dataset_id: str, fallback_source: str, fallback_title: str, coverage: str) -> dict[str, Any]:
    cur.execute(
        """
        SELECT dataset_id, provider, title, source_url,
               LEFT(content_sha256, 16) AS sha256_prefix, retrieved_at
        FROM datasets
        WHERE dataset_id = %s
        """,
        (dataset_id,),
    )
    r = cur.fetchone() or {}
    return {
        "dataset_id": dataset_id,
        "source": r.get("provider") or fallback_source,
        "title": r.get("title") or fallback_title,
        "coverage": coverage,
        "synced_at": r.get("retrieved_at").isoformat() if r.get("retrieved_at") else None,
        "sha256_prefix": r.get("sha256_prefix"),
        "source_url": r.get("source_url"),
    }


def get_ontario_hospitals_pillar(
    jur: dict[str, Any],
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Ontario Health ER Wait Times pillar for any non-Toronto Ontario municipality."""
    jid = jur["jurisdiction_id"]
    er = get_er_wait_times_summary(jurisdiction_id=jid, dsn=dsn)
    summary = er.get("toronto_summary") or {}
    bench = er.get("ontario_benchmark") or {}
    pia_on = (bench.get("PIA") or {}).get("mean_hrs")
    adm_on = (bench.get("A") or {}).get("mean_hrs")
    prov = er.get("provenance") or {}
    latest_p = er.get("latest_period") or "Latest"

    kpis = [
        {
            "id": "on_er_doctor_wait",
            "pillar": "hospitals",
            "label": "Avg ER Doctor Wait",
            "value": summary.get("avg_pia_hrs") or 0,
            "display_value": f"{summary['avg_pia_hrs']:.2f} hrs" if summary.get("avg_pia_hrs") is not None else "—",
            "sublabel": f"Ontario avg: {pia_on:.2f} hrs" if pia_on is not None else f"Period {latest_p}",
            "provenance": prov,
        },
        {
            "id": "on_er_admit_stay",
            "pillar": "hospitals",
            "label": "Admitted Total ER Stay",
            "value": summary.get("avg_admit_hrs") or 0,
            "display_value": f"{summary['avg_admit_hrs']:.2f} hrs" if summary.get("avg_admit_hrs") is not None else "—",
            "sublabel": f"Ontario avg: {adm_on:.2f} hrs (8h target)" if adm_on is not None else "8h provincial target",
            "provenance": prov,
        },
        {
            "id": "on_er_eds",
            "pillar": "hospitals",
            "label": "Reporting Hospitals",
            "value": summary.get("reporting_eds") or 0,
            "display_value": str(summary.get("reporting_eds") or 0),
            "sublabel": f"Ontario Health EDs in {jur['name']}",
            "provenance": prov,
        },
        {
            "id": "on_er_visits",
            "pillar": "hospitals",
            "label": "Monthly ER Visits",
            "value": summary.get("total_monthly_visits") or 0,
            "display_value": f"{int(summary.get('total_monthly_visits') or 0):,}",
            "sublabel": f"Latest reporting month ({latest_p})",
            "provenance": prov,
        },
    ]

    return {
        "pillar": "hospitals",
        "coverage_status": "federal_provincial",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": None,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": year_from,
            "year_to": year_to,
            "note": (
                f"Official Ontario Health Emergency Department wait times for {jur['name']}, ON "
                f"({latest_p}), benchmarked against Ontario and 12 peer Ontario cities."
            ),
        },
        "kpis": kpis,
        "er_wait_times": er,
        "city_benchmark": er.get("city_benchmark") or [],
        "provenance": {"er_wait_times": prov},
    }


def get_cmhc_housing_pillar(
    jur: dict[str, Any],
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """CMHC / StatCan Housing Market pillar (rents, vacancy, starts) for all 17 non-Toronto cities."""
    jid = jur["jurisdiction_id"]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT jurisdiction_id, year, cma_name, is_cma_proxy,
                       avg_rent_bachelor, avg_rent_1br, avg_rent_2br, avg_rent_3br,
                       vacancy_rate_pct, housing_starts_total, housing_starts_single, housing_starts_multi
                FROM civic_cmhc_housing_annual
                WHERE jurisdiction_id = %s
                ORDER BY year
                """,
                (jid,),
            )
            series = [dict(r) for r in cur.fetchall()]
            if not series:
                return build_planned_pillar_response("housing", jur)

            latest_yr = max(int(r["year"]) for r in series)
            rent_latest = next((r for r in reversed(series) if r.get("avg_rent_2br") is not None), series[-1])
            vac_latest = next((r for r in reversed(series) if r.get("vacancy_rate_pct") is not None), series[-1])
            starts_latest = next((r for r in reversed(series) if r.get("housing_starts_total") is not None), series[-1])
            cma_label = str(series[-1]["cma_name"])
            is_proxy = bool(series[-1]["is_cma_proxy"])

            # Cross-city benchmark for latest rent/vacancy/starts year per city
            cur.execute(
                """
                WITH r_max AS (
                    SELECT jurisdiction_id, MAX(year) AS yr FROM civic_cmhc_housing_annual WHERE avg_rent_2br IS NOT NULL GROUP BY 1
                ),
                v_max AS (
                    SELECT jurisdiction_id, MAX(year) AS yr FROM civic_cmhc_housing_annual WHERE vacancy_rate_pct IS NOT NULL GROUP BY 1
                ),
                s_max AS (
                    SELECT jurisdiction_id, MAX(year) AS yr FROM civic_cmhc_housing_annual WHERE housing_starts_total IS NOT NULL GROUP BY 1
                )
                SELECT DISTINCT h.jurisdiction_id,
                       MAX(CASE WHEN h.year = rm.yr THEN h.avg_rent_2br END) AS avg_rent_2br,
                       MAX(CASE WHEN h.year = rm.yr THEN h.avg_rent_1br END) AS avg_rent_1br,
                       MAX(CASE WHEN h.year = vm.yr THEN h.vacancy_rate_pct END) AS vacancy_rate_pct,
                       MAX(CASE WHEN h.year = sm.yr THEN h.housing_starts_total END) AS housing_starts_total,
                       MAX(rm.yr)::int AS rent_year
                FROM civic_cmhc_housing_annual h
                LEFT JOIN r_max rm ON rm.jurisdiction_id = h.jurisdiction_id
                LEFT JOIN v_max vm ON vm.jurisdiction_id = h.jurisdiction_id
                LEFT JOIN s_max sm ON sm.jurisdiction_id = h.jurisdiction_id
                GROUP BY h.jurisdiction_id
                ORDER BY avg_rent_2br DESC NULLS LAST
                """
            )
            benchmark = [
                {
                    "jurisdiction_id": str(r["jurisdiction_id"]),
                    "city_name": _JUR_NAMES.get(str(r["jurisdiction_id"]), str(r["jurisdiction_id"])),
                    "province_code": _JUR_PROV.get(str(r["jurisdiction_id"]), ""),
                    "avg_rent_2br": round(float(r["avg_rent_2br"]), 0) if r["avg_rent_2br"] is not None else None,
                    "avg_rent_1br": round(float(r["avg_rent_1br"]), 0) if r["avg_rent_1br"] is not None else None,
                    "vacancy_rate_pct": round(float(r["vacancy_rate_pct"]), 1) if r["vacancy_rate_pct"] is not None else None,
                    "housing_starts_total": int(r["housing_starts_total"]) if r["housing_starts_total"] is not None else None,
                    "rent_year": int(r["rent_year"]) if r["rent_year"] is not None else None,
                }
                for r in cur.fetchall()
            ]
            # Deduplicate identical CMA proxies in chart display while keeping all cities in table
            rent_badge = _receipt_badge(cur, "statcan-cmhc-rents", "CMHC / Statistics Canada", "Average Rents (34-10-0133)", f"2016–{rent_latest['year']}")
            vac_badge = _receipt_badge(cur, "statcan-cmhc-vacancy", "CMHC / Statistics Canada", "Vacancy Rates (34-10-0127)", f"2016–{vac_latest['year']}")
            starts_badge = _receipt_badge(cur, "statcan-cmhc-starts", "CMHC / Statistics Canada", "Housing Starts (34-10-0156)", f"2016–{starts_latest['year']}")

    kpis = [
        {
            "id": "cmhc_rent_2br",
            "pillar": "housing",
            "label": "Avg 2BR Rent",
            "value": rent_latest.get("avg_rent_2br") or 0,
            "display_value": f"${rent_latest['avg_rent_2br']:,.0f}" if rent_latest.get("avg_rent_2br") is not None else "—",
            "sublabel": f"{cma_label} · {rent_latest['year']}",
            "provenance": rent_badge,
        },
        {
            "id": "cmhc_rent_1br",
            "pillar": "housing",
            "label": "Avg 1BR Rent",
            "value": rent_latest.get("avg_rent_1br") or 0,
            "display_value": f"${rent_latest['avg_rent_1br']:,.0f}" if rent_latest.get("avg_rent_1br") is not None else "—",
            "sublabel": f"{cma_label} · {rent_latest['year']}",
            "provenance": rent_badge,
        },
        {
            "id": "cmhc_vacancy",
            "pillar": "housing",
            "label": "Rental Vacancy Rate",
            "value": vac_latest.get("vacancy_rate_pct") or 0,
            "display_value": f"{vac_latest['vacancy_rate_pct']:.1f}%" if vac_latest.get("vacancy_rate_pct") is not None else "—",
            "sublabel": f"Healthy benchmark: ~3.0% · {vac_latest['year']}",
            "provenance": vac_badge,
        },
        {
            "id": "cmhc_starts",
            "pillar": "housing",
            "label": "Annual Housing Starts",
            "value": starts_latest.get("housing_starts_total") or 0,
            "display_value": f"{int(starts_latest['housing_starts_total']):,}" if starts_latest.get("housing_starts_total") is not None else "—",
            "sublabel": f"Total units started · {starts_latest['year']}",
            "provenance": starts_badge,
        },
    ]

    note = (
        f"Official CMHC / Statistics Canada rental & housing starts series for {cma_label} (2016–{latest_yr})."
        + (" Note: StatCan reports CMHC data at the Census Metropolitan Area (CMA) level rather than individual suburban municipality." if is_proxy else "")
    )
    return {
        "pillar": "housing",
        "coverage_status": "federal_provincial",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": None,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": year_from or 2016,
            "year_to": year_to or latest_yr,
            "note": note,
        },
        "kpis": kpis,
        "cmhc_annual": series,
        "city_benchmark": benchmark,
        "provenance": {"rents": rent_badge, "vacancy": vac_badge, "starts": starts_badge},
    }


def get_statcan_safety_pillar(
    jur: dict[str, Any],
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """StatCan Crime Severity Index (Overall, Violent, Non-Violent) across 17 non-Toronto cities."""
    jid = jur["jurisdiction_id"]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT year, cma_name, is_cma_proxy, csi_overall, csi_violent, csi_non_violent, csi_yoy_pct
                FROM civic_statcan_csi_annual
                WHERE jurisdiction_id = %s
                ORDER BY year
                """,
                (jid,),
            )
            city_rows = [dict(r) for r in cur.fetchall()]
            if not city_rows:
                return build_planned_pillar_response("safety", jur)

            cur.execute(
                """
                SELECT year, csi_overall
                FROM civic_statcan_csi_annual
                WHERE jurisdiction_id = 'ca-canada'
                ORDER BY year
                """
            )
            ca_map = {int(r["year"]): r["csi_overall"] for r in cur.fetchall()}
            cur.execute(
                """
                SELECT year, csi_overall
                FROM civic_statcan_csi_annual
                WHERE jurisdiction_id = 'ca-on-ontario'
                ORDER BY year
                """
            )
            on_map = {int(r["year"]): r["csi_overall"] for r in cur.fetchall()}

            series = [
                {
                    **r,
                    "canada_csi": ca_map.get(int(r["year"])),
                    "ontario_csi": on_map.get(int(r["year"])),
                }
                for r in city_rows
            ]
            latest = series[-1]
            cma_label = str(latest["cma_name"])
            is_proxy = bool(latest["is_cma_proxy"])
            latest_yr = int(latest["year"])

            cur.execute(
                """
                SELECT jurisdiction_id, csi_overall, csi_violent, csi_non_violent, csi_yoy_pct
                FROM civic_statcan_csi_annual
                WHERE year = %s AND jurisdiction_id NOT IN ('ca-canada', 'ca-on-ontario')
                ORDER BY csi_overall DESC NULLS LAST
                """,
                (latest_yr,),
            )
            benchmark = [
                {
                    "jurisdiction_id": str(r["jurisdiction_id"]),
                    "city_name": _JUR_NAMES.get(str(r["jurisdiction_id"]), str(r["jurisdiction_id"])),
                    "province_code": _JUR_PROV.get(str(r["jurisdiction_id"]), ""),
                    "csi_overall": round(float(r["csi_overall"]), 1) if r["csi_overall"] is not None else None,
                    "csi_violent": round(float(r["csi_violent"]), 1) if r["csi_violent"] is not None else None,
                    "csi_non_violent": round(float(r["csi_non_violent"]), 1) if r["csi_non_violent"] is not None else None,
                    "csi_yoy_pct": round(float(r["csi_yoy_pct"]), 1) if r["csi_yoy_pct"] is not None else None,
                }
                for r in cur.fetchall()
            ]
            badge = _receipt_badge(cur, "statcan-crime-severity-index", "Statistics Canada", "Crime Severity Index (35-10-0026)", f"2016–{latest_yr}")

    kpis = [
        {
            "id": "csi_overall",
            "pillar": "safety",
            "label": "Crime Severity Index",
            "value": latest.get("csi_overall") or 0,
            "display_value": f"{latest['csi_overall']:.1f}" if latest.get("csi_overall") is not None else "—",
            "sublabel": f"Canada: {latest.get('canada_csi') or '—'} · {latest_yr}",
            "delta_pct": latest.get("csi_yoy_pct"),
            "good_direction": "down",
            "provenance": badge,
        },
        {
            "id": "csi_violent",
            "pillar": "safety",
            "label": "Violent CSI",
            "value": latest.get("csi_violent") or 0,
            "display_value": f"{latest['csi_violent']:.1f}" if latest.get("csi_violent") is not None else "—",
            "sublabel": f"{cma_label} · {latest_yr}",
            "provenance": badge,
        },
        {
            "id": "csi_non_violent",
            "pillar": "safety",
            "label": "Non-Violent CSI",
            "value": latest.get("csi_non_violent") or 0,
            "display_value": f"{latest['csi_non_violent']:.1f}" if latest.get("csi_non_violent") is not None else "—",
            "sublabel": f"{cma_label} · {latest_yr}",
            "provenance": badge,
        },
        {
            "id": "csi_ontario_bench",
            "pillar": "safety",
            "label": "Ontario / Canada CSI",
            "value": latest.get("ontario_csi") or 0,
            "display_value": f"{latest.get('ontario_csi') or '—'} / {latest.get('canada_csi') or '—'}",
            "sublabel": f"Provincial & national baseline ({latest_yr})",
            "provenance": badge,
        },
    ]

    note = (
        f"Official Statistics Canada Crime Severity Index (base 2006 = 100) for {cma_label} (2016–{latest_yr})."
        + (" Note: StatCan reports CSI at the Census Metropolitan Area (CMA) level rather than individual suburban municipality." if is_proxy else "")
    )
    return {
        "pillar": "safety",
        "coverage_status": "federal_provincial",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": None,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": year_from or 2016,
            "year_to": year_to or latest_yr,
            "note": note,
        },
        "kpis": kpis,
        "csi_annual": series,
        "city_benchmark": benchmark,
        "provenance": {"safety": badge},
    }


def get_ontario_finances_pillar(
    jur: dict[str, Any],
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Ontario Municipal Financial Information Return (FIR) pillar across 12 non-Toronto Ontario cities."""
    jid = jur["jurisdiction_id"]
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT year, municipality_label, population, households,
                       total_revenues_cad, total_expenses_cad, property_tax_cad, user_fees_cad,
                       financial_assets_cad, total_liabilities_cad, net_financial_assets_cad
                FROM civic_ontario_fir_annual
                WHERE jurisdiction_id = %s
                ORDER BY year
                """,
                (jid,),
            )
            annual_raw = [dict(r) for r in cur.fetchall()]
            if not annual_raw:
                return build_planned_pillar_response("finances", jur)

            fir_annual = []
            for r in annual_raw:
                pop = r["population"] or 0
                exp_m = round(float(r["total_expenses_cad"]) / 1_000_000.0, 1)
                rev_m = round(float(r["total_revenues_cad"]) / 1_000_000.0, 1)
                tax_m = round(float(r["property_tax_cad"]) / 1_000_000.0, 1)
                per_cap = round(float(r["total_expenses_cad"]) / pop, 0) if pop > 0 else None
                net_debt_m = round(float(r["net_financial_assets_cad"]) / 1_000_000.0, 1)
                fir_annual.append(
                    {
                        **r,
                        "revenues_m": rev_m,
                        "expenses_m": exp_m,
                        "property_tax_m": tax_m,
                        "spend_per_capita": per_cap,
                        "net_financial_assets_m": net_debt_m,
                    }
                )
            latest = fir_annual[-1]
            latest_yr = int(latest["year"])

            cur.execute(
                """
                SELECT category, ROUND((amount_cad / 1000000.0)::numeric, 2)::float AS amount_m
                FROM civic_ontario_fir_expenses
                WHERE jurisdiction_id = %s AND year = %s
                ORDER BY amount_cad DESC
                """,
                (jid, latest_yr),
            )
            by_cat = [dict(r) for r in cur.fetchall()]

            # Latest year per Ontario city benchmark
            cur.execute(
                """
                WITH mx AS (
                    SELECT jurisdiction_id, MAX(year) AS yr FROM civic_ontario_fir_annual GROUP BY 1
                )
                SELECT f.jurisdiction_id, f.year, f.municipality_label, f.population,
                       f.total_revenues_cad, f.total_expenses_cad, f.property_tax_cad, f.net_financial_assets_cad
                FROM civic_ontario_fir_annual f
                JOIN mx ON mx.jurisdiction_id = f.jurisdiction_id AND mx.yr = f.year
                ORDER BY (CASE WHEN f.population > 0 THEN f.total_expenses_cad / f.population ELSE 0 END) DESC
                """
            )
            benchmark = []
            for r in cur.fetchall():
                pop = r["population"] or 0
                benchmark.append(
                    {
                        "jurisdiction_id": str(r["jurisdiction_id"]),
                        "city_name": _JUR_NAMES.get(str(r["jurisdiction_id"]), str(r["municipality_label"])),
                        "year": int(r["year"]),
                        "population": int(pop) if pop else None,
                        "expenses_m": round(float(r["total_expenses_cad"]) / 1_000_000.0, 1),
                        "revenues_m": round(float(r["total_revenues_cad"]) / 1_000_000.0, 1),
                        "spend_per_capita": round(float(r["total_expenses_cad"]) / pop, 0) if pop > 0 else None,
                        "tax_per_capita": round(float(r["property_tax_cad"]) / pop, 0) if pop > 0 else None,
                    }
                )
            badge = _receipt_badge(
                cur,
                "ontario-municipal-fir",
                "Ontario MMAH",
                "Financial Information Return (FIR)",
                f"2020–{latest_yr}",
            )

    pop_l = latest.get("population") or 0
    tax_pc = round(float(latest["property_tax_cad"]) / pop_l, 0) if pop_l > 0 else None
    kpis = [
        {
            "id": "fir_total_expenses",
            "pillar": "finances",
            "label": "Annual Operating Spend",
            "value": latest["expenses_m"],
            "display_value": f"${latest['expenses_m']:,.0f}M" if latest["expenses_m"] < 1000 else f"${latest['expenses_m']/1000:.2f}B",
            "sublabel": f"Total expenses · {latest_yr}",
            "provenance": badge,
        },
        {
            "id": "fir_spend_per_cap",
            "pillar": "finances",
            "label": "Spending per Resident",
            "value": latest["spend_per_capita"] or 0,
            "display_value": f"${latest['spend_per_capita']:,.0f}" if latest.get("spend_per_capita") is not None else "—",
            "sublabel": f"Pop. {pop_l:,} ({latest_yr})" if pop_l else f"FIR filing {latest_yr}",
            "provenance": badge,
        },
        {
            "id": "fir_tax_per_cap",
            "pillar": "finances",
            "label": "Property Tax / Resident",
            "value": tax_pc or 0,
            "display_value": f"${tax_pc:,.0f}" if tax_pc is not None else "—",
            "sublabel": f"Own-purpose taxation · {latest_yr}",
            "provenance": badge,
        },
        {
            "id": "fir_net_assets",
            "pillar": "finances",
            "label": "Net Financial Position",
            "value": latest["net_financial_assets_m"],
            "display_value": f"${latest['net_financial_assets_m']:,.0f}M" if abs(latest["net_financial_assets_m"]) < 1000 else f"${latest['net_financial_assets_m']/1000:.2f}B",
            "sublabel": f"Financial assets minus liabilities ({latest_yr})",
            "provenance": badge,
        },
    ]

    return {
        "pillar": "finances",
        "coverage_status": "federal_provincial",
        "jurisdiction": jur,
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": None,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": year_from or int(fir_annual[0]["year"]),
            "year_to": year_to or latest_yr,
            "note": (
                f"Audited Ontario Financial Information Return (FIR) filings for {latest['municipality_label']} "
                f"({fir_annual[0]['year']}–{latest_yr}), compared against 12 peer Ontario municipalities."
            ),
        },
        "kpis": kpis,
        "fir_annual": fir_annual,
        "fir_by_category": by_cat,
        "city_benchmark": benchmark,
        "provenance": {"operating": badge},
    }


def get_non_toronto_overview_kpis(
    jur: dict[str, Any],
    clim_kpis: list[dict[str, Any]],
    dsn: str | None = None,
) -> list[dict[str, Any]]:
    """Build 4 cross-domain live KPIs for non-Toronto cities (Climate + Housing + Safety + ER/Starts)."""
    jid = jur["jurisdiction_id"]
    is_on = jur.get("province_code") == "ON"
    out: list[dict[str, Any]] = []
    if clim_kpis:
        out.append({**clim_kpis[0], "pillar": "climate"})

    try:
        h = get_cmhc_housing_pillar(jur, dsn=dsn)
        hk = h.get("kpis") or []
        if hk:
            out.append({**hk[0], "pillar": "housing"})
    except Exception:
        pass

    try:
        s = get_statcan_safety_pillar(jur, dsn=dsn)
        sk = s.get("kpis") or []
        if sk:
            out.append({**sk[0], "pillar": "safety"})
    except Exception:
        pass

    if is_on:
        try:
            e = get_ontario_hospitals_pillar(jur, dsn=dsn)
            ek = e.get("kpis") or []
            if ek:
                out.append({**ek[0], "pillar": "hospitals"})
        except Exception:
            pass
    else:
        try:
            h = get_cmhc_housing_pillar(jur, dsn=dsn)
            hk = h.get("kpis") or []
            if len(hk) >= 4:
                out.append({**hk[3], "pillar": "housing"})
        except Exception:
            pass

    if len(out) < 4:
        for k in clim_kpis[1:]:
            if len(out) >= 4:
                break
            out.append({**k, "pillar": "climate"})
    return out[:4]


def sync_all_phase_on1(dsn: str | None = None) -> dict[str, Any]:
    """Run all 4 Phase ON-1 provincial & federal syncs locally."""
    return {
        "er_wait_times": sync_ontario_er_wait_times(dsn=dsn),
        "cmhc_housing": sync_cmhc_housing_market(dsn=dsn),
        "statcan_csi": sync_statcan_csi(dsn=dsn),
        "ontario_fir": sync_ontario_fir(dsn=dsn),
    }


if __name__ == "__main__":
    print(json.dumps(sync_all_phase_on1(), indent=2))
