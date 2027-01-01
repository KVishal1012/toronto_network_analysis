"""Official Ontario Health / HQO Emergency Department Wait Times Adapter & Sync.

Fetches verified Emergency Department performance & wait-time feeds from:
  https://drivepublic.hqontario.ca/Report/GetWaitTimesEDData

Covers all 16 reporting Toronto Emergency Departments plus the Ontario Provincial
Benchmark across all 4 official indicators:
  - PIA: Time to Initial Physician Assessment (hours, mean & p90, total ED visits)
  - L:   Low-Urgency Unadmitted Total Time in ED (4h provincial target)
  - NAH: High-Urgency Unadmitted Total Time in ED (8h provincial target)
  - A:   Admitted Patients Total Time in ED (8h provincial target)

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import defaultdict
from typing import Any

import httpx

from world_engine.config import DATA_DIR
from world_engine.db import get_connection

ONTARIO_HEALTH_ED_URL = "https://drivepublic.hqontario.ca/Report/GetWaitTimesEDData"
ONTARIO_HEALTH_SOURCE_PAGE = (
    "https://www.ontariohealth.ca/public-reporting/emergency-department-wait-times"
)
CACHE_DIR = DATA_DIR / "civic-dashboard-source" / "ontario-health-ed"
HTTP_HEADERS = {"User-Agent": "ASTER-Toronto-Civic-Dashboard/1.0 (+official-open-data)"}

# Verified 16 reporting Toronto Emergency Departments + fallback Ward assignments
TORONTO_ED_HOSPITALS: dict[int, dict[str, Any]] = {
    1359: {"label": "UHN - Toronto General Hospital", "ward": 11, "nbhd": "Bay-Cloverhill", "keywords": ["toronto general"]},
    1364: {"label": "UHN - Toronto Western Hospital", "ward": 11, "nbhd": "Kensington-Chinatown", "keywords": ["toronto western"]},
    4931: {"label": "Sunnybrook Health Sciences Centre", "ward": 15, "nbhd": "Bridle Path-Sunnybrook-York Mills", "keywords": ["sunnybrook"]},
    4831: {"label": "Unity Health - St. Michael's Hospital", "ward": 13, "nbhd": "Church-Wellesley", "keywords": ["st. michael", "st michael"]},
    4800: {"label": "Unity Health - St. Joseph's Health Centre", "ward": 4, "nbhd": "Roncesvalles", "keywords": ["st. joseph", "st joseph"]},
    3742: {"label": "Sinai Health - Mount Sinai Hospital", "ward": 11, "nbhd": "Bay-Cloverhill", "keywords": ["mount sinai"]},
    4824: {"label": "Hospital for Sick Children (SickKids)", "ward": 11, "nbhd": "Bay-Cloverhill", "keywords": ["sick children", "sickkids"]},
    4938: {"label": "North York General Hospital", "ward": 17, "nbhd": "Bayview Village", "keywords": ["north york general"]},
    4935: {"label": "Michael Garron Hospital (TEHN)", "ward": 14, "nbhd": "Danforth East York", "keywords": ["michael garron", "east general"]},
    4990: {"label": "Humber River Health - Wilson Site", "ward": 6, "nbhd": "Downsview", "keywords": ["humber river"]},
    1311: {"label": "Scarborough Health - Birchmount Site", "ward": 22, "nbhd": "L'Amoreaux West", "keywords": ["birchmount"]},
    4891: {"label": "Scarborough Health - Centenary Site", "ward": 25, "nbhd": "Morningside", "keywords": ["centenary"]},
    4827: {"label": "Scarborough Health - General Site", "ward": 24, "nbhd": "Woburn North", "keywords": ["scarborough general", "scar.gen"]},
    4948: {"label": "William Osler - Etobicoke General", "ward": 1, "nbhd": "West Humber-Clairville", "keywords": ["etobicoke general"]},
    4946: {"label": "CAMH Emergency Department", "ward": 10, "nbhd": "Trinity-Bellwoods", "keywords": ["addiction and mental health", "camh"]},
    4985: {"label": "Trillium Health - Queensway Centre", "ward": 3, "nbhd": "Islington", "keywords": ["queensway"]},
}

# Verified 25 reporting Emergency Departments across the 12 other Ontario cities in ASTER
ONTARIO_CITY_ED_HOSPITALS: dict[int, dict[str, Any]] = {
    4984: {"label": "Trillium Health - Mississauga Hospital", "jurisdiction_id": "ca-on-mississauga", "city": "Mississauga"},
    4983: {"label": "Trillium Health - Credit Valley Hospital", "jurisdiction_id": "ca-on-mississauga", "city": "Mississauga"},
    4976: {"label": "William Osler - Brampton Civic Hospital", "jurisdiction_id": "ca-on-brampton", "city": "Brampton"},
    5066: {"label": "William Osler - Peel Memorial Centre", "jurisdiction_id": "ca-on-brampton", "city": "Brampton"},
    6585: {"label": "Mackenzie Health - Cortellucci Vaughan Hospital", "jurisdiction_id": "ca-on-vaughan", "city": "Vaughan"},
    4802: {"label": "Mackenzie Health - Jane Street Site", "jurisdiction_id": "ca-on-vaughan", "city": "Vaughan"},
    4939: {"label": "Oak Valley Health - Markham Stouffville Hospital", "jurisdiction_id": "ca-on-markham", "city": "Markham"},
    4890: {"label": "Mackenzie Health - Richmond Hill Hospital", "jurisdiction_id": "ca-on-richmond-hill", "city": "Richmond Hill"},
    4920: {"label": "Halton Healthcare - Oakville Trafalgar Memorial", "jurisdiction_id": "ca-on-oakville", "city": "Oakville"},
    4894: {"label": "Joseph Brant Hospital", "jurisdiction_id": "ca-on-burlington", "city": "Burlington"},
    4904: {"label": "Lakeridge Health - Oshawa Hospital", "jurisdiction_id": "ca-on-oshawa", "city": "Oshawa"},
    4849: {"label": "The Ottawa Hospital - Civic Campus", "jurisdiction_id": "ca-on-ottawa", "city": "Ottawa"},
    4852: {"label": "The Ottawa Hospital - General Campus", "jurisdiction_id": "ca-on-ottawa", "city": "Ottawa"},
    4825: {"label": "Queensway-Carleton Hospital", "jurisdiction_id": "ca-on-ottawa", "city": "Ottawa"},
    4884: {"label": "Hôpital Montfort", "jurisdiction_id": "ca-on-ottawa", "city": "Ottawa"},
    4855: {"label": "CHEO - Children's Hospital of Eastern Ontario", "jurisdiction_id": "ca-on-ottawa", "city": "Ottawa"},
    4936: {"label": "Hamilton Health Sciences - General Hospital", "jurisdiction_id": "ca-on-hamilton", "city": "Hamilton"},
    4961: {"label": "Hamilton Health Sciences - Juravinski Hospital", "jurisdiction_id": "ca-on-hamilton", "city": "Hamilton"},
    4962: {"label": "Hamilton Health Sciences - McMaster Children's", "jurisdiction_id": "ca-on-hamilton", "city": "Hamilton"},
    1339: {"label": "St. Joseph's Healthcare Hamilton", "jurisdiction_id": "ca-on-hamilton", "city": "Hamilton"},
    4871: {"label": "Waterloo Regional Health - Midtown (Grand River)", "jurisdiction_id": "ca-on-kitchener-waterloo", "city": "Kitchener-Waterloo"},
    4909: {"label": "Waterloo Regional Health - Queen's Blvd (St. Mary's)", "jurisdiction_id": "ca-on-kitchener-waterloo", "city": "Kitchener-Waterloo"},
    4949: {"label": "LHSC - Victoria Hospital", "jurisdiction_id": "ca-on-london", "city": "London"},
    4963: {"label": "LHSC - University Hospital", "jurisdiction_id": "ca-on-london", "city": "London"},
    4954: {"label": "St. Joseph's Health Care London", "jurisdiction_id": "ca-on-london", "city": "London"},
}

ONTARIO_CITY_NAMES: dict[str, str] = {
    "ca-on-toronto": "Toronto",
    "ca-on-mississauga": "Mississauga",
    "ca-on-brampton": "Brampton",
    "ca-on-vaughan": "Vaughan",
    "ca-on-markham": "Markham",
    "ca-on-richmond-hill": "Richmond Hill",
    "ca-on-oakville": "Oakville",
    "ca-on-burlington": "Burlington",
    "ca-on-oshawa": "Oshawa",
    "ca-on-ottawa": "Ottawa",
    "ca-on-hamilton": "Hamilton",
    "ca-on-kitchener-waterloo": "Kitchener-Waterloo",
    "ca-on-london": "London",
}

ALL_ONTARIO_ED_HOSPITALS: dict[int, dict[str, Any]] = {
    **{k: {**v, "jurisdiction_id": "ca-on-toronto", "city": "Toronto"} for k, v in TORONTO_ED_HOSPITALS.items()},
    **ONTARIO_CITY_ED_HOSPITALS,
}

RESULT_TYPES = ("PIA", "L", "NAH", "A")
_LIVE_CHECK_TS = 0.0
_LIVE_TTL_SEC = 1800.0


def _safe_metric(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.upper() in ("NS", "NDA", "N/A", "NULL", "NONE"):
        return None
    try:
        num = float(s)
        return round(num, 2) if math.isfinite(num) else None
    except (ValueError, TypeError):
        return None


def _safe_int_metric(val: Any) -> int | None:
    f = _safe_metric(val)
    return int(round(f)) if f is not None else None


def _period_label(key: str) -> str:
    k = str(key or "").strip()
    if len(k) == 6 and k.isdigit():
        return f"{k[:4]}-{k[4:]}"
    return k


def _resolve_hospital_geo(cur: Any) -> dict[int, tuple[int | None, str | None]]:
    cur.execute(
        """
        SELECT name, ward_number, neighbourhood_name
        FROM civic_health_facilities
        WHERE facility_type = 'hospital'
        """
    )
    facs = cur.fetchall()
    resolved: dict[int, tuple[int | None, str | None]] = {}
    for oid, meta in TORONTO_ED_HOSPITALS.items():
        ward = meta["ward"]
        nbhd = meta["nbhd"]
        for r in facs:
            nm = str(r.get("name") or "").lower()
            if any(kw in nm for kw in meta["keywords"]):
                if r.get("ward_number") is not None:
                    ward = int(r["ward_number"])
                if r.get("neighbourhood_name"):
                    nbhd = str(r["neighbourhood_name"])
                break
        resolved[oid] = (ward, nbhd)
    return resolved


def sync_ontario_er_wait_times(dsn: str | None = None, *, history_months: int = 18) -> dict[str, Any]:
    """Fetch official Ontario Health ED wait times for 41 Ontario EDs (13 Cities) + Ontario Benchmark."""
    global _LIVE_CHECK_TS
    all_raw: list[dict[str, Any]] = []
    all_org_ids = sorted(ALL_ONTARIO_ED_HOSPITALS.keys())
    batches = [all_org_ids[i : i + 20] for i in range(0, len(all_org_ids), 20)]

    with httpx.Client(timeout=25.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
        for rt in RESULT_TYPES:
            for batch in batches:
                r_hosp = client.get(
                    ONTARIO_HEALTH_ED_URL,
                    params={
                        "ResultType": rt,
                        "org_ID": ",".join(str(k) for k in batch),
                        "showOnlyLatestPeriod": "false",
                        "lang": "EN",
                    },
                )
                r_hosp.raise_for_status()
                hosp_rows = r_hosp.json()
                if isinstance(hosp_rows, list):
                    all_raw.extend(hosp_rows)

            # Ontario Provincial Benchmark (org_ID="")
            r_prov = client.get(
                ONTARIO_HEALTH_ED_URL,
                params={
                    "ResultType": rt,
                    "org_ID": "",
                    "showOnlyLatestPeriod": "false",
                    "lang": "EN",
                },
            )
            r_prov.raise_for_status()
            prov_rows = r_prov.json()
            if isinstance(prov_rows, list):
                for pr in prov_rows:
                    pr_copy = dict(pr)
                    pr_copy["Org_ID"] = 0
                    pr_copy["OrgName"] = "Ontario Provincial Benchmark"
                    all_raw.append(pr_copy)

    if not all_raw:
        raise RuntimeError("Ontario Health GetWaitTimesEDData returned 0 rows.")

    # Retain latest N distinct reporting periods
    periods = sorted({str(r.get("Key") or "").strip() for r in all_raw if str(r.get("Key") or "").strip()})
    keep_periods = set(periods[-history_months:]) if history_months > 0 else set(periods)

    raw_bytes = json.dumps(all_raw, sort_keys=True).encode("utf-8")
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / "ontario-health-ed-wait-times.json").write_bytes(raw_bytes)
    except OSError:
        # Read-only serverless filesystems (e.g. Vercel) persist directly to PostGIS only.
        pass
    digest = hashlib.sha256(raw_bytes).hexdigest()

    dedup: dict[tuple[int, str, str], tuple[Any, ...]] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                ALTER TABLE civic_er_wait_times
                ADD COLUMN IF NOT EXISTS jurisdiction_id TEXT NOT NULL DEFAULT 'ca-on-toronto'
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_civic_er_jur_period
                ON civic_er_wait_times (jurisdiction_id, period_key)
                """
            )
            geo_map = _resolve_hospital_geo(cur)
            for item in all_raw:
                pkey = str(item.get("Key") or "").strip()
                rt = str(item.get("ResultType") or "").strip().upper()
                if pkey not in keep_periods or rt not in RESULT_TYPES:
                    continue
                try:
                    oid = int(item.get("Org_ID") or 0)
                except (ValueError, TypeError):
                    continue
                if oid == 0:
                    oname = "Ontario Provincial Benchmark"
                    jur_id = "ca-on-ontario"
                    ward_num, nbhd_name = None, None
                else:
                    if oid not in ALL_ONTARIO_ED_HOSPITALS:
                        continue
                    meta_h = ALL_ONTARIO_ED_HOSPITALS[oid]
                    oname = meta_h["label"]
                    jur_id = meta_h["jurisdiction_id"]
                    ward_num, nbhd_name = geo_map.get(oid, (None, None)) if jur_id == "ca-on-toronto" else (None, None)

                dedup[(oid, pkey, rt)] = (
                    oid,
                    oname,
                    jur_id,
                    pkey,
                    _period_label(pkey),
                    rt,
                    _safe_metric(item.get("WaitTime_mean")),
                    _safe_metric(item.get("WaitTime_90percentile")),
                    _safe_metric(item.get("WaitTime_percent_within_target")),
                    _safe_metric(item.get("Target")),
                    _safe_int_metric(item.get("number_of_cases")),
                    ward_num,
                    nbhd_name,
                )

            rows = list(dedup.values())
            cur.execute("TRUNCATE TABLE civic_er_wait_times")
            cur.executemany(
                """
                INSERT INTO civic_er_wait_times (
                    org_id, org_name, jurisdiction_id, period_key, period_label, result_type,
                    wait_mean_hrs, wait_p90_hrs, pct_within_target, target_hrs,
                    cases_count, ward_number, neighbourhood_name, fetched_at
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
                """,
                rows,
            )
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
                    "ontario-health-ed-wait-times",
                    "Ontario Health (HQO)",
                    "Emergency Department Wait Times & Patient Volumes (41 Ontario EDs across 13 Cities)",
                    ONTARIO_HEALTH_SOURCE_PAGE,
                    "Open Government Licence – Ontario",
                    digest,
                    "non-spatial (hospital OrgID + Ontario City / Ward-linked)",
                    f"{len(rows)} indicator rows across {len(keep_periods)} months ({min(keep_periods)}..{max(keep_periods)}) covering 13 Ontario cities",
                ),
            )
        conn.commit()

    _LIVE_CHECK_TS = time.monotonic()
    return {
        "dataset": "ontario-health-ed-wait-times",
        "rows_upserted": len(rows),
        "periods": len(keep_periods),
        "latest_period": _period_label(max(keep_periods)),
        "hospitals": len(ALL_ONTARIO_ED_HOSPITALS),
        "cities": len(ONTARIO_CITY_NAMES),
        "sha256_prefix": digest[:16],
    }


def get_er_wait_times_summary(
    *,
    jurisdiction_id: str = "ca-on-toronto",
    ward_number: int | None = None,
    neighbourhood: str | None = None,
    dsn: str | None = None,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Return Ontario Emergency Department wait times + provincial & 13-city benchmark from PostGIS."""
    global _LIVE_CHECK_TS
    source_status = "postgis_snapshot"

    if force_refresh or (_LIVE_CHECK_TS > 0 and time.monotonic() - _LIVE_CHECK_TS > _LIVE_TTL_SEC):
        try:
            sync_ontario_er_wait_times(dsn=dsn)
            source_status = "live"
        except Exception:
            source_status = "postgis_snapshot"

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.civic_er_wait_times') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return {
                    "latest_period": None,
                    "source_status": "unavailable",
                    "ontario_benchmark": {},
                    "toronto_summary": {"reporting_eds": 0, "avg_pia_hrs": None, "avg_admit_hrs": None, "total_monthly_visits": 0},
                    "hospitals_latest": [],
                    "monthly_trend": [],
                    "provenance": None,
                }

            cur.execute("SELECT MAX(period_key) AS max_p FROM civic_er_wait_times")
            max_p = (cur.fetchone() or {}).get("max_p")
            if not max_p:
                try:
                    sync_ontario_er_wait_times(dsn=dsn)
                    source_status = "live"
                    cur.execute("SELECT MAX(period_key) AS max_p FROM civic_er_wait_times")
                    max_p = (cur.fetchone() or {}).get("max_p")
                except Exception:
                    max_p = None

            if not max_p:
                return {
                    "latest_period": None,
                    "source_status": "unavailable",
                    "ontario_benchmark": {},
                    "toronto_summary": {"reporting_eds": 0, "avg_pia_hrs": None, "avg_admit_hrs": None, "total_monthly_visits": 0},
                    "hospitals_latest": [],
                    "monthly_trend": [],
                    "provenance": None,
                }

            # Ontario benchmark for latest period
            cur.execute(
                """
                SELECT result_type, wait_mean_hrs, wait_p90_hrs, pct_within_target, target_hrs
                FROM civic_er_wait_times
                WHERE org_id = 0 AND period_key = %s
                """,
                (max_p,),
            )
            benchmark = {
                r["result_type"]: {
                    "mean_hrs": r["wait_mean_hrs"],
                    "p90_hrs": r["wait_p90_hrs"],
                    "pct_within_target": r["pct_within_target"],
                    "target_hrs": r["target_hrs"],
                }
                for r in cur.fetchall()
            }

            # Per-hospital latest rows (filtered by jurisdiction, and optionally ward/neighbourhood)
            cur.execute(
                """
                SELECT org_id, org_name, result_type, wait_mean_hrs, wait_p90_hrs,
                       pct_within_target, target_hrs, cases_count, ward_number, neighbourhood_name, fetched_at
                FROM civic_er_wait_times
                WHERE org_id <> 0 AND period_key = %s
                  AND jurisdiction_id = %s
                  AND (%s::text IS NULL OR LOWER(neighbourhood_name) = LOWER(%s::text))
                  AND (%s::int IS NULL OR ward_number = %s::int)
                ORDER BY org_name, result_type
                """,
                (max_p, jurisdiction_id, neighbourhood, neighbourhood, ward_number, ward_number),
            )
            by_org: dict[int, dict[str, Any]] = {}
            last_fetched = None
            for r in cur.fetchall():
                oid = int(r["org_id"])
                last_fetched = r["fetched_at"] or last_fetched
                if oid not in by_org:
                    by_org[oid] = {
                        "org_id": oid,
                        "org_name": r["org_name"],
                        "ward_number": r["ward_number"],
                        "neighbourhood_name": r["neighbourhood_name"],
                        "pia_mean_hrs": None,
                        "pia_p90_hrs": None,
                        "pia_cases": None,
                        "low_mean_hrs": None,
                        "low_pct_target": None,
                        "nah_mean_hrs": None,
                        "nah_pct_target": None,
                        "admit_mean_hrs": None,
                        "admit_p90_hrs": None,
                        "admit_pct_target": None,
                    }
                rec = by_org[oid]
                rt = r["result_type"]
                if rt == "PIA":
                    rec["pia_mean_hrs"] = r["wait_mean_hrs"]
                    rec["pia_p90_hrs"] = r["wait_p90_hrs"]
                    rec["pia_cases"] = r["cases_count"]
                elif rt == "L":
                    rec["low_mean_hrs"] = r["wait_mean_hrs"]
                    rec["low_pct_target"] = r["pct_within_target"]
                elif rt == "NAH":
                    rec["nah_mean_hrs"] = r["wait_mean_hrs"]
                    rec["nah_pct_target"] = r["pct_within_target"]
                elif rt == "A":
                    rec["admit_mean_hrs"] = r["wait_mean_hrs"]
                    rec["admit_p90_hrs"] = r["wait_p90_hrs"]
                    rec["admit_pct_target"] = r["pct_within_target"]

            hospitals_latest = sorted(
                by_org.values(),
                key=lambda h: (h["pia_mean_hrs"] is None, -(h["pia_mean_hrs"] or 0.0)),
            )

            # Summary across scoped Toronto EDs (fallback to citywide if ward has 0 EDs)
            scope_note = None
            scoped_list = hospitals_latest
            if (ward_number is not None or neighbourhood) and not hospitals_latest:
                # Re-query citywide so user still sees Toronto ED context while keeping note clear
                cur.execute(
                    """
                    SELECT org_id, org_name, result_type, wait_mean_hrs, wait_p90_hrs,
                           pct_within_target, cases_count, ward_number, neighbourhood_name
                    FROM civic_er_wait_times
                    WHERE org_id <> 0 AND period_key = %s AND jurisdiction_id = %s
                    ORDER BY org_name, result_type
                    """,
                    (max_p, jurisdiction_id),
                )
                cw: dict[int, dict[str, Any]] = {}
                for r in cur.fetchall():
                    oid = int(r["org_id"])
                    if oid not in cw:
                        cw[oid] = {
                            "org_id": oid,
                            "org_name": r["org_name"],
                            "ward_number": r["ward_number"],
                            "neighbourhood_name": r["neighbourhood_name"],
                            "pia_mean_hrs": None, "pia_p90_hrs": None, "pia_cases": None,
                            "low_mean_hrs": None, "low_pct_target": None,
                            "nah_mean_hrs": None, "nah_pct_target": None,
                            "admit_mean_hrs": None, "admit_p90_hrs": None, "admit_pct_target": None,
                        }
                    rt = r["result_type"]
                    if rt == "PIA":
                        cw[oid]["pia_mean_hrs"], cw[oid]["pia_p90_hrs"], cw[oid]["pia_cases"] = r["wait_mean_hrs"], r["wait_p90_hrs"], r["cases_count"]
                    elif rt == "L":
                        cw[oid]["low_mean_hrs"], cw[oid]["low_pct_target"] = r["wait_mean_hrs"], r["pct_within_target"]
                    elif rt == "NAH":
                        cw[oid]["nah_mean_hrs"], cw[oid]["nah_pct_target"] = r["wait_mean_hrs"], r["pct_within_target"]
                    elif rt == "A":
                        cw[oid]["admit_mean_hrs"], cw[oid]["admit_p90_hrs"], cw[oid]["admit_pct_target"] = r["wait_mean_hrs"], r["wait_p90_hrs"], r["pct_within_target"]
                hospitals_latest = sorted(cw.values(), key=lambda h: (h["pia_mean_hrs"] is None, -(h["pia_mean_hrs"] or 0.0)))
                scoped_list = hospitals_latest
                scope_note = "No hospital Emergency Department is located inside this filtered boundary; showing all 16 reporting Toronto EDs."

            pia_vals = [h["pia_mean_hrs"] for h in scoped_list if h["pia_mean_hrs"] is not None]
            adm_vals = [h["admit_mean_hrs"] for h in scoped_list if h["admit_mean_hrs"] is not None]
            tot_cases = sum(int(h["pia_cases"] or 0) for h in scoped_list)

            # Monthly trend (all 18 months: city average vs Ontario benchmark)
            cur.execute(
                """
                SELECT period_key, period_label, result_type,
                       ROUND(AVG(wait_mean_hrs) FILTER (WHERE org_id <> 0 AND jurisdiction_id = %s)::numeric, 2)::float AS toronto_mean,
                       MAX(wait_mean_hrs) FILTER (WHERE org_id = 0)::float AS ontario_mean
                FROM civic_er_wait_times
                GROUP BY period_key, period_label, result_type
                ORDER BY period_key
                """,
                (jurisdiction_id,),
            )
            trend_map: dict[str, dict[str, Any]] = defaultdict(dict)
            for r in cur.fetchall():
                pl = r["period_label"]
                trend_map[pl]["period"] = pl
                rt = r["result_type"].lower()
                trend_map[pl][f"toronto_{rt}"] = r["toronto_mean"]
                trend_map[pl][f"ontario_{rt}"] = r["ontario_mean"]
            monthly_trend = [trend_map[k] for k in sorted(trend_map.keys())]

            # 13-city Ontario ED comparison benchmark (latest period)
            cur.execute(
                """
                SELECT jurisdiction_id,
                       COUNT(DISTINCT org_id)::int AS reporting_eds,
                       ROUND(AVG(wait_mean_hrs) FILTER (WHERE result_type = 'PIA')::numeric, 2)::float AS avg_pia_hrs,
                       ROUND(AVG(wait_mean_hrs) FILTER (WHERE result_type = 'A')::numeric, 2)::float AS avg_admit_hrs,
                       ROUND(AVG(pct_within_target) FILTER (WHERE result_type = 'L')::numeric, 1)::float AS low_pct_target,
                       COALESCE(SUM(cases_count) FILTER (WHERE result_type = 'PIA'), 0)::int AS total_monthly_visits
                FROM civic_er_wait_times
                WHERE org_id <> 0 AND period_key = %s
                GROUP BY jurisdiction_id
                ORDER BY avg_pia_hrs ASC NULLS LAST
                """,
                (max_p,),
            )
            city_benchmark = [
                {
                    "jurisdiction_id": str(r["jurisdiction_id"]),
                    "city_name": ONTARIO_CITY_NAMES.get(str(r["jurisdiction_id"]), str(r["jurisdiction_id"])),
                    "reporting_eds": int(r["reporting_eds"] or 0),
                    "avg_pia_hrs": r["avg_pia_hrs"],
                    "avg_admit_hrs": r["avg_admit_hrs"],
                    "low_pct_target": r["low_pct_target"],
                    "total_monthly_visits": int(r["total_monthly_visits"] or 0),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT dataset_id, provider, title, source_url,
                       LEFT(content_sha256, 16) AS sha256_prefix, retrieved_at
                FROM datasets
                WHERE dataset_id = 'ontario-health-ed-wait-times'
                """
            )
            ds = cur.fetchone() or {}

    return {
        "latest_period": _period_label(max_p),
        "source_status": source_status,
        "scope_note": scope_note,
        "fetched_at": last_fetched.isoformat() if last_fetched else (ds.get("retrieved_at").isoformat() if ds.get("retrieved_at") else None),
        "ontario_benchmark": benchmark,
        "toronto_summary": {
            "reporting_eds": len(scoped_list),
            "avg_pia_hrs": round(sum(pia_vals) / len(pia_vals), 2) if pia_vals else None,
            "avg_admit_hrs": round(sum(adm_vals) / len(adm_vals), 2) if adm_vals else None,
            "total_monthly_visits": tot_cases,
        },
        "hospitals_latest": hospitals_latest,
        "monthly_trend": monthly_trend,
        "city_benchmark": city_benchmark,
        "provenance": {
            "dataset_id": "ontario-health-ed-wait-times",
            "source": ds.get("provider") or "Ontario Health (HQO)",
            "title": ds.get("title") or "Emergency Department Wait Times (Ontario Health)",
            "coverage": f"Latest: {_period_label(max_p)}",
            "synced_at": ds.get("retrieved_at").isoformat() if ds.get("retrieved_at") else None,
            "sha256_prefix": ds.get("sha256_prefix"),
            "source_url": ds.get("source_url") or ONTARIO_HEALTH_SOURCE_PAGE,
        },
    }
