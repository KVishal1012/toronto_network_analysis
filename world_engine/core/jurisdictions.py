"""Multi-City Canadian Jurisdiction & Coverage Registry for ASTER Civic.

Provides the canonical jurisdiction catalog (Toronto, GTA, Ontario, Canada),
StatCan CSD identifiers, bounding boxes, ECCC station hints, explicit per-pillar
coverage matrices, and honest planned-pillar fallback responses (zero synthetic data).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
from typing import Any

from world_engine.db import get_connection

DEFAULT_JURISDICTION_ID = "ca-on-toronto"

ALL_PILLARS: tuple[str, ...] = (
    "overview",
    "roads",
    "transit",
    "safety",
    "housing",
    "climate",
    "renters",
    "finances",
    "education",
    "governance",
    "waste",
    "infrastructure",
    "hospitals",
    "parks",
)


def _toronto_coverage() -> dict[str, str]:
    return {p: "live" for p in ALL_PILLARS}


def _federal_climate_coverage() -> dict[str, str]:
    cov = {p: "planned" for p in ALL_PILLARS}
    cov["overview"] = "federal_provincial"
    cov["climate"] = "federal_provincial"
    return cov


def _ontario_phase1_coverage() -> dict[str, str]:
    cov = _federal_climate_coverage()
    cov["hospitals"] = "federal_provincial"
    cov["housing"] = "federal_provincial"
    cov["safety"] = "federal_provincial"
    cov["finances"] = "federal_provincial"
    return cov


def _canada_phase1_coverage() -> dict[str, str]:
    cov = _federal_climate_coverage()
    cov["housing"] = "federal_provincial"
    cov["safety"] = "federal_provincial"
    return cov


CANADIAN_JURISDICTIONS: tuple[dict[str, Any], ...] = (
    {
        "jurisdiction_id": "ca-on-toronto",
        "name": "Toronto",
        "province_code": "ON",
        "region_group": "Toronto",
        "statcan_csd_uid": "3520005",
        "centroid_lon": -79.3832,
        "centroid_lat": 43.6532,
        "bbox": [-79.64, 43.58, -79.11, 43.86],
        "geo_unit_label": "Ward",
        "has_wards": True,
        "has_neighbourhoods": True,
        "official_portal_url": "https://open.toronto.ca",
        "pillar_coverage": _toronto_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6158355", "6158731", "6158359"],
            "aqhi_names": ["Toronto Downtown", "Toronto North", "Toronto East", "Toronto West", "Toronto"],
            "hydro_bbox": [-79.65, 43.58, -79.12, 43.86],
        },
    },
    # Greater Toronto Area (GTA)
    {
        "jurisdiction_id": "ca-on-mississauga",
        "name": "Mississauga",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3521005",
        "centroid_lon": -79.6441,
        "centroid_lat": 43.5890,
        "bbox": [-79.82, 43.48, -79.52, 43.74],
        "geo_unit_label": "Ward",
        "has_wards": True,
        "has_neighbourhoods": False,
        "official_portal_url": "https://data.mississauga.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6158731", "6158733"],
            "aqhi_names": ["Mississauga", "Toronto West"],
            "hydro_bbox": [-79.85, 43.48, -79.50, 43.76],
        },
    },
    {
        "jurisdiction_id": "ca-on-brampton",
        "name": "Brampton",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3521010",
        "centroid_lon": -79.7624,
        "centroid_lat": 43.7315,
        "bbox": [-79.90, 43.62, -79.62, 43.82],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://geohub.brampton.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6158731", "6158733"],
            "aqhi_names": ["Brampton", "Mississauga"],
            "hydro_bbox": [-79.92, 43.60, -79.58, 43.85],
        },
    },
    {
        "jurisdiction_id": "ca-on-vaughan",
        "name": "Vaughan",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3519028",
        "centroid_lon": -79.4983,
        "centroid_lat": 43.8361,
        "bbox": [-79.72, 43.75, -79.38, 43.92],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://data-vaughan.opendata.arcgis.com",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["615S001", "6158731", "6158355"],
            "aqhi_names": ["Vaughan", "Newmarket", "Toronto North"],
            "hydro_bbox": [-79.75, 43.74, -79.35, 43.94],
        },
    },
    {
        "jurisdiction_id": "ca-on-markham",
        "name": "Markham",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3519036",
        "centroid_lon": -79.3370,
        "centroid_lat": 43.8561,
        "bbox": [-79.46, 43.79, -79.18, 43.95],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://www.markham.ca/wps/portal/home/about/open-data",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["615S001", "6158355", "6155875"],
            "aqhi_names": ["Markham", "Toronto East", "Toronto North"],
            "hydro_bbox": [-79.48, 43.78, -79.15, 43.96],
        },
    },
    {
        "jurisdiction_id": "ca-on-richmond-hill",
        "name": "Richmond Hill",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3519038",
        "centroid_lon": -79.4403,
        "centroid_lat": 43.8828,
        "bbox": [-79.52, 43.82, -79.36, 43.96],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://www.richmondhill.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["615S001", "6158355"],
            "aqhi_names": ["Newmarket", "Toronto North"],
            "hydro_bbox": [-79.55, 43.80, -79.32, 43.98],
        },
    },
    {
        "jurisdiction_id": "ca-on-oakville",
        "name": "Oakville",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3524001",
        "centroid_lon": -79.6877,
        "centroid_lat": 43.4675,
        "bbox": [-79.80, 43.39, -79.60, 43.55],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://explore-oakville.opendata.arcgis.com",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6151061", "6153301", "6158731"],
            "aqhi_names": ["Oakville", "Burlington", "Mississauga"],
            "hydro_bbox": [-79.85, 43.38, -79.58, 43.58],
        },
    },
    {
        "jurisdiction_id": "ca-on-burlington",
        "name": "Burlington",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3524002",
        "centroid_lon": -79.7990,
        "centroid_lat": 43.3255,
        "bbox": [-79.94, 43.28, -79.72, 43.48],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://burlington-open-data-cityofburlington.hub.arcgis.com",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6151061", "6153301", "6153193"],
            "aqhi_names": ["Burlington", "Hamilton Downtown"],
            "hydro_bbox": [-79.96, 43.26, -79.70, 43.50],
        },
    },
    {
        "jurisdiction_id": "ca-on-oshawa",
        "name": "Oshawa",
        "province_code": "ON",
        "region_group": "GTA",
        "statcan_csd_uid": "3518013",
        "centroid_lon": -78.8658,
        "centroid_lat": 43.8971,
        "bbox": [-78.95, 43.85, -78.78, 44.02],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://opendata.durham.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6155875", "6155878"],
            "aqhi_names": ["Oshawa", "Toronto East"],
            "hydro_bbox": [-79.05, 43.82, -78.70, 44.05],
        },
    },
    # Ontario Major Cities
    {
        "jurisdiction_id": "ca-on-ottawa",
        "name": "Ottawa",
        "province_code": "ON",
        "region_group": "Ontario",
        "statcan_csd_uid": "3506008",
        "centroid_lon": -75.6972,
        "centroid_lat": 45.4215,
        "bbox": [-76.35, 44.96, -75.24, 45.54],
        "geo_unit_label": "Ward",
        "has_wards": True,
        "has_neighbourhoods": False,
        "official_portal_url": "https://open.ottawa.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6106001", "6105978", "6105976"],
            "aqhi_names": ["Ottawa Downtown", "Ottawa"],
            "hydro_bbox": [-76.25, 45.15, -75.30, 45.55],
        },
    },
    {
        "jurisdiction_id": "ca-on-hamilton",
        "name": "Hamilton",
        "province_code": "ON",
        "region_group": "Ontario",
        "statcan_csd_uid": "3525005",
        "centroid_lon": -79.8711,
        "centroid_lat": 43.2557,
        "bbox": [-80.24, 43.05, -79.62, 43.36],
        "geo_unit_label": "Ward",
        "has_wards": True,
        "has_neighbourhoods": False,
        "official_portal_url": "https://open.hamilton.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6153193", "6153301", "6153194"],
            "aqhi_names": ["Hamilton Downtown", "Hamilton Mountain", "Hamilton West", "Hamilton"],
            "hydro_bbox": [-80.20, 43.10, -79.65, 43.38],
        },
    },
    {
        "jurisdiction_id": "ca-on-kitchener-waterloo",
        "name": "Kitchener-Waterloo",
        "province_code": "ON",
        "region_group": "Ontario",
        "statcan_csd_uid": "3530013",
        "centroid_lon": -80.4925,
        "centroid_lat": 43.4516,
        "bbox": [-80.68, 43.35, -80.32, 43.58],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://open-kitchenergis.opendata.arcgis.com",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6144239", "6147188"],
            "aqhi_names": ["Kitchener", "Waterloo"],
            "hydro_bbox": [-80.70, 43.32, -80.28, 43.62],
        },
    },
    {
        "jurisdiction_id": "ca-on-london",
        "name": "London",
        "province_code": "ON",
        "region_group": "Ontario",
        "statcan_csd_uid": "3539036",
        "centroid_lon": -81.2453,
        "centroid_lat": 42.9849,
        "bbox": [-81.45, 42.86, -81.05, 43.10],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://opendata.london.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["6144473", "6144478"],
            "aqhi_names": ["London"],
            "hydro_bbox": [-81.48, 42.85, -81.02, 43.12],
        },
    },
    # Pan-Canadian Major Cities
    {
        "jurisdiction_id": "ca-bc-vancouver",
        "name": "Vancouver",
        "province_code": "BC",
        "region_group": "Canada",
        "statcan_csd_uid": "5915022",
        "centroid_lon": -123.1207,
        "centroid_lat": 49.2827,
        "bbox": [-123.28, 49.18, -122.95, 49.33],
        "geo_unit_label": "Neighbourhood",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://opendata.vancouver.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["1108446", "1108395", "1108447", "1105669"],
            "aqhi_names": ["Metro Vancouver NW", "Metro Vancouver NE", "Metro Vancouver SE", "Vancouver"],
            "hydro_bbox": [-123.35, 49.05, -122.70, 49.42],
        },
    },
    {
        "jurisdiction_id": "ca-ab-calgary",
        "name": "Calgary",
        "province_code": "AB",
        "region_group": "Canada",
        "statcan_csd_uid": "4806016",
        "centroid_lon": -114.0719,
        "centroid_lat": 51.0447,
        "bbox": [-114.32, 50.84, -113.86, 51.21],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://data.calgary.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["3031092", "3031094", "3031875"],
            "aqhi_names": ["Calgary Central 2", "Calgary", "Calgary Northwest", "Calgary Southeast"],
            "hydro_bbox": [-114.35, 50.82, -113.82, 51.24],
        },
    },
    {
        "jurisdiction_id": "ca-ab-edmonton",
        "name": "Edmonton",
        "province_code": "AB",
        "region_group": "Canada",
        "statcan_csd_uid": "4811061",
        "centroid_lon": -113.4938,
        "centroid_lat": 53.5461,
        "bbox": [-113.72, 53.39, -113.27, 53.72],
        "geo_unit_label": "Ward",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://data.edmonton.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["3012209", "3012206", "3012205"],
            "aqhi_names": ["Edmonton Central", "Edmonton", "Edmonton East", "Edmonton South"],
            "hydro_bbox": [-113.78, 53.35, -113.22, 53.75],
        },
    },
    {
        "jurisdiction_id": "ca-qc-montreal",
        "name": "Montréal",
        "province_code": "QC",
        "region_group": "Canada",
        "statcan_csd_uid": "2466023",
        "centroid_lon": -73.5673,
        "centroid_lat": 45.5017,
        "bbox": [-73.98, 45.40, -73.47, 45.71],
        "geo_unit_label": "Borough",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://donnees.montreal.ca",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["7025251", "7024745", "702S006"],
            "aqhi_names": ["Montréal", "Montreal"],
            "hydro_bbox": [-74.00, 45.38, -73.42, 45.74],
        },
    },
    {
        "jurisdiction_id": "ca-ns-halifax",
        "name": "Halifax",
        "province_code": "NS",
        "region_group": "Canada",
        "statcan_csd_uid": "1209034",
        "centroid_lon": -63.5752,
        "centroid_lat": 44.6488,
        "bbox": [-63.95, 44.45, -63.25, 44.95],
        "geo_unit_label": "District",
        "has_wards": False,
        "has_neighbourhoods": False,
        "official_portal_url": "https://catalogue-hrm.opendata.arcgis.com",
        "pillar_coverage": _federal_climate_coverage(),
        "eccc_config": {
            "climate_station_ids": ["8205093", "8202252", "8203478", "8202251"],
            "aqhi_names": ["Halifax", "Halifax Downtown"],
            "hydro_bbox": [-64.05, 44.42, -63.15, 45.00],
        },
    },
)

# Municipalities with deep local ward/park/cycling/asset datasets
_GTA_MUNICIPAL_IDS = {
    "ca-on-mississauga",
    "ca-on-brampton",
    "ca-on-vaughan",
    "ca-on-markham",
    "ca-on-richmond-hill",
    "ca-on-oakville",
    "ca-on-burlington",
    "ca-on-oshawa",
}
for _j in CANADIAN_JURISDICTIONS:
    _j["public_visible"] = _j["region_group"] in ("Toronto", "GTA")
    if _j["jurisdiction_id"] != DEFAULT_JURISDICTION_ID:
        if _j["jurisdiction_id"] in _GTA_MUNICIPAL_IDS:
            _j["has_wards"] = True
        _cov = (
            _ontario_phase1_coverage() if _j["province_code"] == "ON" else _canada_phase1_coverage()
        )
        # StatCan Table 35-10-0026 does not publish a separate Oshawa CMA series.
        if _j["jurisdiction_id"] == "ca-on-oshawa":
            _cov["safety"] = "planned"
        # Deep municipal open-data adapters (keep overview federal_provincial & renters planned)
        if _j["jurisdiction_id"] == "ca-on-ottawa":
            _cov["parks"] = "live"
            _cov["education"] = "live"
            _cov["roads"] = "live"
            _cov["infrastructure"] = "live"
        elif _j["jurisdiction_id"] in (_GTA_MUNICIPAL_IDS | {"ca-on-hamilton"}):
            _cov["parks"] = "live"
            _cov["education"] = "live"
            _cov["roads"] = "live"
            if _j["jurisdiction_id"] in (
                "ca-on-mississauga",
                "ca-on-brampton",
                "ca-on-oakville",
                "ca-on-burlington",
                "ca-on-oshawa",
            ):
                _cov["transit"] = "live"
        _j["pillar_coverage"] = _cov

_JURISDICTION_MAP: dict[str, dict[str, Any]] = {
    j["jurisdiction_id"]: j for j in CANADIAN_JURISDICTIONS
}

_JURISDICTIONS_DDL = """
CREATE TABLE IF NOT EXISTS civic_jurisdictions (
    jurisdiction_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    province_code TEXT NOT NULL,
    region_group TEXT NOT NULL,
    statcan_csd_uid TEXT NOT NULL,
    centroid_lon DOUBLE PRECISION NOT NULL,
    centroid_lat DOUBLE PRECISION NOT NULL,
    bbox_json JSONB NOT NULL,
    geo_unit_label TEXT NOT NULL,
    has_wards BOOLEAN NOT NULL DEFAULT FALSE,
    has_neighbourhoods BOOLEAN NOT NULL DEFAULT FALSE,
    official_portal_url TEXT NOT NULL,
    pillar_coverage JSONB NOT NULL,
    eccc_config JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def normalize_jurisdiction_id(jurisdiction_id: str | None) -> str:
    """Return canonical jurisdiction_id, defaulting blank/None to ca-on-toronto."""
    raw = str(jurisdiction_id or "").strip().lower()
    if not raw:
        return DEFAULT_JURISDICTION_ID
    if raw in _JURISDICTION_MAP:
        return raw
    raise ValueError(f"Unknown jurisdiction_id: {jurisdiction_id!r}")


def resolve_jurisdiction(jurisdiction_id: str | None = None) -> dict[str, Any]:
    """Return a copy of the canonical jurisdiction record."""
    jid = normalize_jurisdiction_id(jurisdiction_id)
    j = _JURISDICTION_MAP[jid]
    return {
        "jurisdiction_id": j["jurisdiction_id"],
        "name": j["name"],
        "province_code": j["province_code"],
        "region_group": j["region_group"],
        "statcan_csd_uid": j["statcan_csd_uid"],
        "centroid_lon": j["centroid_lon"],
        "centroid_lat": j["centroid_lat"],
        "bbox": list(j["bbox"]),
        "geo_unit_label": j["geo_unit_label"],
        "has_wards": j["has_wards"],
        "has_neighbourhoods": j["has_neighbourhoods"],
        "public_visible": bool(j.get("public_visible", j["region_group"] in ("Toronto", "GTA"))),
        "official_portal_url": j["official_portal_url"],
        "pillar_coverage": dict(j["pillar_coverage"]),
        "eccc_config": dict(j["eccc_config"]),
    }


def ensure_jurisdictions_seeded(dsn: str | None = None) -> int:
    """Create civic_jurisdictions table idempotently and upsert all Canadian jurisdictions."""
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_JURISDICTIONS_DDL)
            cur.executemany(
                """
                INSERT INTO civic_jurisdictions (
                    jurisdiction_id, name, province_code, region_group, statcan_csd_uid,
                    centroid_lon, centroid_lat, bbox_json, geo_unit_label,
                    has_wards, has_neighbourhoods, official_portal_url,
                    pillar_coverage, eccc_config, updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s::jsonb, %s,
                    %s, %s, %s,
                    %s::jsonb, %s::jsonb, NOW()
                )
                ON CONFLICT (jurisdiction_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    province_code = EXCLUDED.province_code,
                    region_group = EXCLUDED.region_group,
                    statcan_csd_uid = EXCLUDED.statcan_csd_uid,
                    centroid_lon = EXCLUDED.centroid_lon,
                    centroid_lat = EXCLUDED.centroid_lat,
                    bbox_json = EXCLUDED.bbox_json,
                    geo_unit_label = EXCLUDED.geo_unit_label,
                    has_wards = EXCLUDED.has_wards,
                    has_neighbourhoods = EXCLUDED.has_neighbourhoods,
                    official_portal_url = EXCLUDED.official_portal_url,
                    pillar_coverage = EXCLUDED.pillar_coverage,
                    eccc_config = EXCLUDED.eccc_config,
                    updated_at = NOW()
                """,
                [
                    (
                        j["jurisdiction_id"],
                        j["name"],
                        j["province_code"],
                        j["region_group"],
                        j["statcan_csd_uid"],
                        j["centroid_lon"],
                        j["centroid_lat"],
                        json.dumps(j["bbox"]),
                        j["geo_unit_label"],
                        j["has_wards"],
                        j["has_neighbourhoods"],
                        j["official_portal_url"],
                        json.dumps(j["pillar_coverage"]),
                        json.dumps(j["eccc_config"]),
                    )
                    for j in CANADIAN_JURISDICTIONS
                ],
            )
        conn.commit()
    return len(CANADIAN_JURISDICTIONS)


def get_jurisdictions_catalog(dsn: str | None = None) -> dict[str, Any]:
    """Return the full Canadian jurisdictions catalog with live climate coverage counts."""
    climate_counts: dict[str, int] = {}
    climate_years: dict[str, tuple[int, int]] = {}
    try:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.civic_climate_monthly') AS reg")
                if (cur.fetchone() or {}).get("reg"):
                    cur.execute(
                        """
                        SELECT jurisdiction_id,
                               COUNT(*)::int AS months_count,
                               MIN(year)::int AS min_year,
                               MAX(year)::int AS max_year
                        FROM civic_climate_monthly
                        GROUP BY jurisdiction_id
                        """
                    )
                    for r in cur.fetchall():
                        jid = str(r["jurisdiction_id"])
                        climate_counts[jid] = int(r["months_count"])
                        if r["min_year"] is not None and r["max_year"] is not None:
                            climate_years[jid] = (int(r["min_year"]), int(r["max_year"]))
    except Exception:
        pass

    items: list[dict[str, Any]] = []
    live_climate_cities = 0
    for j in CANADIAN_JURISDICTIONS:
        jid = j["jurisdiction_id"]
        months = climate_counts.get(jid, 0)
        if months > 0:
            live_climate_cities += 1
        yr_span = climate_years.get(jid)
        items.append(
            {
                "jurisdiction_id": jid,
                "name": j["name"],
                "province_code": j["province_code"],
                "region_group": j["region_group"],
                "statcan_csd_uid": j["statcan_csd_uid"],
                "centroid_lon": j["centroid_lon"],
                "centroid_lat": j["centroid_lat"],
                "bbox": list(j["bbox"]),
                "geo_unit_label": j["geo_unit_label"],
                "has_wards": j["has_wards"],
                "has_neighbourhoods": j["has_neighbourhoods"],
                "public_visible": bool(j.get("public_visible", j["region_group"] in ("Toronto", "GTA"))),
                "official_portal_url": j["official_portal_url"],
                "pillar_coverage": dict(j["pillar_coverage"]),
                "climate_months_synced": months,
                "climate_year_range": list(yr_span) if yr_span else None,
            }
        )

    return {
        "default_jurisdiction": DEFAULT_JURISDICTION_ID,
        "total_jurisdictions": len(items),
        "groups": ["Toronto", "GTA", "Ontario", "Canada"],
        "jurisdictions": items,
        "coverage_summary": {
            "live_full_cities": 1,
            "live_climate_cities": live_climate_cities,
            "total_catalog_cities": len(items),
        },
    }


def build_planned_pillar_response(pillar: str, jurisdiction: dict[str, Any]) -> dict[str, Any]:
    """Return an honest, non-fabricated planned coverage response for non-Toronto municipal pillars."""
    live_pillars = [k for k, v in jurisdiction["pillar_coverage"].items() if v in ("live", "federal_provincial")]
    return {
        "pillar": pillar,
        "coverage_status": "planned",
        "jurisdiction": jurisdiction,
        "scope": {
            "jurisdiction_id": jurisdiction["jurisdiction_id"],
            "ward_number": None,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": (
                f"{jurisdiction['name']}, {jurisdiction['province_code']} municipal {pillar} adapter "
                "is scheduled for Phase 4 / Phase 5 local integration. Zero synthetic metrics are shown."
            ),
        },
        "coverage_notice": {
            "status": "planned",
            "phase": "Phase 4 / Phase 5",
            "message": (
                f"{jurisdiction['name']} ({jurisdiction['province_code']}, CSD {jurisdiction['statcan_csd_uid']}) "
                f"does not yet have an ingested municipal {pillar} adapter. "
                "Live federal ECCC Climate, Air Quality (AQHI), and Hydrometric data is available right now."
            ),
            "official_portal_url": jurisdiction["official_portal_url"],
            "live_pillars": live_pillars,
        },
        "kpis": [],
        "provenance": {},
    }
