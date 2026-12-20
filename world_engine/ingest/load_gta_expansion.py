"""Verified Greater Toronto Area (GTA) Municipal & Planning Expansion Loader.

Ingests locally receipted & SHA-256-verified GeoJSON archives from `data/gta-source/`
into PostGIS (`gta_municipalities`, `gta_planning_applications`, `gta_addresses`):
  1. 25 GTA Lower/Single-Tier Municipal Boundaries (Land Information Ontario)
  2. City of Brampton Official Plan / Zoning / Subdivision Applications (1,457)
  3. Town of Milton Development Applications (374)
  4. Verified GTA Address Points across Brampton, Milton, Oshawa, Pickering & York Region (~839k)

Usage:
    .venv-world/bin/python -m world_engine.ingest.load_gta_expansion

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.ops import transform as shp_transform, unary_union
from shapely.validation import make_valid

from world_engine.config import DISPLAY_SRID, METRIC_SRID, ROOT_DIR
from world_engine.db import apply_schema, get_connection

GTA_SOURCE_DIR = Path(ROOT_DIR) / "data" / "gta-source"
GTA_SCOPE_PATH = Path(ROOT_DIR) / "scripts" / "gta_scope.json"
GTA_ADAPTERS_PATH = Path(ROOT_DIR) / "scripts" / "gta_adapters.json"

_TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
_TO_DISPLAY = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True).transform


def _load_verified_geojson(key: str) -> tuple[dict[str, Any], dict[str, Any]]:
    receipt_path = GTA_SOURCE_DIR / f"{key}.json"
    if not receipt_path.exists():
        raise FileNotFoundError(f"Missing GTA receipt: {receipt_path}")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    digest = str(receipt["sha256"])
    blob_path = GTA_SOURCE_DIR / digest
    if not blob_path.exists():
        raise FileNotFoundError(f"Missing GTA payload blob: {blob_path}")
    raw = blob_path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != digest:
        raise ValueError(f"SHA-256 mismatch for {key}: expected {digest}, got {actual}")
    return receipt, json.loads(raw)


def _upsert_dataset(
    conn: Any,
    *,
    dataset_id: str,
    provider: str,
    title: str,
    source_url: str,
    license_name: str,
    sha256: str,
    notes: str,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO datasets (
                dataset_id, provider, title, source_url, license,
                content_sha256, source_crs, retrieved_at, quality_notes
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'EPSG:4326', NOW(), %s)
            ON CONFLICT (dataset_id) DO UPDATE SET
                provider = EXCLUDED.provider,
                title = EXCLUDED.title,
                source_url = EXCLUDED.source_url,
                license = EXCLUDED.license,
                content_sha256 = EXCLUDED.content_sha256,
                retrieved_at = NOW(),
                quality_notes = EXCLUDED.quality_notes
            """,
            (dataset_id, provider, title, source_url, license_name, sha256, notes),
        )
    conn.commit()


def _to_multipolygon(geom: Any) -> MultiPolygon:
    g = make_valid(geom) if not geom.is_valid else geom
    if isinstance(g, Polygon):
        return MultiPolygon([g])
    if isinstance(g, MultiPolygon):
        return g
    polys = [item for item in getattr(g, "geoms", []) if isinstance(item, (Polygon, MultiPolygon)) and not item.is_empty]
    flat: list[Polygon] = []
    for p in polys:
        if isinstance(p, Polygon):
            flat.append(p)
        else:
            flat.extend(list(p.geoms))
    if not flat:
        raise ValueError("Boundary geometry dissolved to empty polygon set")
    return MultiPolygon(flat)


def _clean_date_val(val: Any) -> str | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(val) / 1000.0, tz=timezone.utc)
            return dt.date().isoformat()
        except Exception:
            return None
    s = str(val).strip()
    return s[:32] if s else None


def _build_address_label(props: dict[str, Any], adapter: dict[str, Any]) -> tuple[str | None, str]:
    street_parts = [str(props.get(f) or "").strip() for f in adapter.get("street_fields", [])]
    street = " ".join(p for p in street_parts if p)
    if adapter.get("label_field"):
        label = str(props.get(adapter["label_field"]) or "").strip()
    else:
        num = props.get(adapter.get("number_field", ""))
        suffix = str(props.get(adapter.get("number_suffix_field", "")) or "").strip()
        label = f"{num}{suffix} {street}".strip() if num is not None else ""
    if not label:
        return None, street
    muni_field = adapter.get("municipality_field")
    muni = str(props.get(muni_field) or "").strip() if muni_field else ""
    if not muni:
        pub = str(adapter.get("publisher") or "")
        for candidate in ("Brampton", "Milton", "Oshawa", "Pickering"):
            if candidate.lower() in pub.lower():
                muni = candidate
                break
    return label, muni or "GTA"


def load_gta_expansion(dsn: str | None = None, *, include_addresses: bool = True) -> dict[str, Any]:
    """Ingest verified GTA municipalities, applications, and address points idempotently."""
    apply_schema(dsn)

    scope = json.loads(GTA_SCOPE_PATH.read_text(encoding="utf-8"))
    adapters = json.loads(GTA_ADAPTERS_PATH.read_text(encoding="utf-8"))
    scope_by_id = {m["id"]: m for m in scope["municipalities"]}

    b_receipt, b_data = _load_verified_geojson("boundaries")
    grouped: dict[str, list[Any]] = defaultdict(list)
    for feat in b_data["features"]:
        props = feat.get("properties") or {}
        muni_id = f"ontario:{props.get('MUNID')}"
        if muni_id not in scope_by_id:
            continue
        geom_wgs = shape(feat["geometry"])
        geom_2952 = shp_transform(_TO_METRIC, geom_wgs)
        if not geom_2952.is_valid:
            geom_2952 = make_valid(geom_2952)
        grouped[muni_id].append(geom_2952)

    if len(grouped) != len(scope_by_id):
        raise ValueError(f"Expected {len(scope_by_id)} GTA municipalities, got {len(grouped)}")

    tier_by_name = {
        "Toronto": "full_civic_twin",
        "Brampton": "applications_and_addresses",
        "Milton": "applications_and_addresses",
        "Oshawa": "addresses_and_boundary",
        "Pickering": "addresses_and_boundary",
        "Aurora": "addresses_and_boundary",
        "East Gwillimbury": "addresses_and_boundary",
        "Georgina": "addresses_and_boundary",
        "King": "addresses_and_boundary",
        "Markham": "addresses_and_boundary",
        "Newmarket": "addresses_and_boundary",
        "Richmond Hill": "addresses_and_boundary",
        "Vaughan": "addresses_and_boundary",
        "Whitchurch-Stouffville": "addresses_and_boundary",
    }

    with get_connection(dsn) as conn:
        _upsert_dataset(
            conn,
            dataset_id="gta_lio_boundaries",
            provider="Land Information Ontario",
            title="GTA 25 Lower & Single-Tier Municipal Boundaries",
            source_url=str((b_receipt.get("url") or "https://geohub.lio.gov.on.ca/")),
            license_name="Open Government Licence - Ontario",
            sha256=str(b_receipt["sha256"]),
            notes="Verified local boundary snapshot normalized to EPSG:2952",
        )

        muni_rows = []
        for m_id, meta in scope_by_id.items():
            dissolved = _to_multipolygon(unary_union(grouped[m_id]))
            rep_pt = dissolved.representative_point()
            lon, lat = _TO_DISPLAY(rep_pt.x, rep_pt.y)
            area_km2 = round(float(dissolved.area) / 1_000_000.0, 2)
            tier = tier_by_name.get(meta["name"], "boundary_only")
            muni_rows.append(
                (
                    m_id,
                    "gta_lio_boundaries",
                    meta["name"],
                    meta["region"],
                    area_km2,
                    round(float(lon), 6),
                    round(float(lat), 6),
                    tier,
                    "Open Government Licence - Ontario",
                    dissolved.wkt,
                )
            )

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO gta_municipalities (
                    municipality_id, dataset_id, name, region, area_km2,
                    lon, lat, coverage_tier, licence, geom_2952
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, ST_Multi(ST_MakeValid(ST_GeomFromText(%s, 2952)))
                )
                ON CONFLICT (municipality_id) DO UPDATE SET
                    name = EXCLUDED.name,
                    region = EXCLUDED.region,
                    area_km2 = EXCLUDED.area_km2,
                    lon = EXCLUDED.lon,
                    lat = EXCLUDED.lat,
                    coverage_tier = EXCLUDED.coverage_tier,
                    geom_2952 = EXCLUDED.geom_2952
                """,
                muni_rows,
            )
        conn.commit()

        # Ingest Brampton OPA/ZBA/Subdivision and Milton Development Applications
        app_sources = [
            ("brampton-opa", "gta_brampton_opa", "ontario:21010", "Brampton", "FILE_NUMBER"),
            ("milton-applications", "gta_milton_applications", "ontario:24009", "Milton", "PLANNINGNU"),
        ]
        total_apps = 0
        for src_key, ds_id, muni_id, muni_name, default_num_field in app_sources:
            receipt, data = _load_verified_geojson(src_key)
            adapter = adapters[src_key]
            _upsert_dataset(
                conn,
                dataset_id=ds_id,
                provider=str(adapter["publisher"]),
                title=str(adapter["name"]),
                source_url=str(receipt.get("url") or "https://open.ontario.ca/"),
                license_name=str(adapter["licence"]),
                sha256=str(receipt["sha256"]),
                notes=str(adapter.get("notes") or ""),
            )
            batch: list[tuple[Any, ...]] = []
            for idx, feat in enumerate(data["features"]):
                props = feat.get("properties") or {}
                geom_raw = feat.get("geometry")
                if not geom_raw:
                    continue
                g = shape(geom_raw)
                if g.is_empty:
                    continue
                pt = g.representative_point() if g.geom_type != "Point" else g
                lon, lat = float(pt.x), float(pt.y)
                if not (-81.0 < lon < -78.0 and 43.0 < lat < 45.5):
                    continue
                oid = str(props.get("OBJECTID") or props.get("POLY_ID") or idx)
                num_field = adapter.get("number_field") or default_num_field
                file_num = str(props.get(num_field) or oid).strip()
                status_fields = adapter.get("status_fields") or []
                status_val = str(props.get(status_fields[0]) or "").strip() if status_fields else None
                app_type = str(props.get("APPLICATION_TYPE") or props.get("TYPE_DEV") or "Development Filing").strip()
                addr = next((str(props.get(f)).strip() for f in adapter.get("label_fields", []) if props.get(f)), file_num)
                desc = str(props.get("DESCRIPTION") or props.get("PROPOSAL_DESCRIPTION") or props.get("PH_NAME") or "").strip() or None
                date_fields = adapter.get("date_fields") or []
                date_rec = next((_clean_date_val(props.get(df)) for df in date_fields if props.get(df) is not None), None)
                batch.append(
                    (
                        f"{src_key}:{oid}:{idx}",
                        ds_id,
                        muni_id,
                        muni_name,
                        file_num,
                        app_type,
                        status_val or "Recorded",
                        addr,
                        desc,
                        date_rec,
                        round(lon, 6),
                        round(lat, 6),
                        str(adapter["licence"]),
                        lon,
                        lat,
                    )
                )
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO gta_planning_applications (
                        gta_app_id, dataset_id, municipality_id, municipality_name,
                        file_num, app_type, status, address, description, date_received,
                        lon, lat, licence, geom_2952
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952)
                    )
                    ON CONFLICT (gta_app_id) DO UPDATE SET
                        status = EXCLUDED.status,
                        address = EXCLUDED.address,
                        description = EXCLUDED.description
                    """,
                    batch,
                )
            conn.commit()
            total_apps += len(batch)

        # Bulk-load verified GTA addresses via fast COPY
        total_addresses = 0
        if include_addresses:
            addr_sources = [
                ("brampton-address", "gta_brampton_addresses"),
                ("milton-address", "gta_milton_addresses"),
                ("oshawa-address", "gta_oshawa_addresses"),
                ("pickering-address", "gta_pickering_addresses"),
                ("york-address", "gta_york_addresses"),
            ]
            for src_key, ds_id in addr_sources:
                receipt, data = _load_verified_geojson(src_key)
                adapter = adapters[src_key]
                _upsert_dataset(
                    conn,
                    dataset_id=ds_id,
                    provider=str(adapter["publisher"]),
                    title=str(adapter["name"]),
                    source_url=str(receipt.get("url") or "https://open.ontario.ca/"),
                    license_name=str(adapter["licence"]),
                    sha256=str(receipt["sha256"]),
                    notes=str(adapter.get("notes") or ""),
                )
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM gta_addresses WHERE dataset_id = %s", (ds_id,))
                    cur.execute(
                        """
                        CREATE TEMP TABLE _stage_gta_addr (
                            gta_addr_id TEXT,
                            municipality_name TEXT,
                            full_address TEXT,
                            lon DOUBLE PRECISION,
                            lat DOUBLE PRECISION
                        ) ON COMMIT DROP
                        """
                    )
                    with cur.copy("COPY _stage_gta_addr (gta_addr_id, municipality_name, full_address, lon, lat) FROM STDIN") as copy:
                        seen_count = 0
                        for idx, feat in enumerate(data["features"]):
                            geom = feat.get("geometry") or {}
                            coords = geom.get("coordinates") if geom.get("type") == "Point" else None
                            if not coords or len(coords) < 2:
                                continue
                            lon, lat = float(coords[0]), float(coords[1])
                            if not (-81.0 < lon < -78.0 and 43.0 < lat < 45.5):
                                continue
                            props = feat.get("properties") or {}
                            label, muni_name = _build_address_label(props, adapter)
                            if not label:
                                continue
                            addr_id = f"{src_key}:{idx}"
                            copy.write_row((addr_id, muni_name, label, round(lon, 6), round(lat, 6)))
                            seen_count += 1
                    cur.execute(
                        """
                        INSERT INTO gta_addresses (
                            gta_addr_id, dataset_id, municipality_name, full_address, lon, lat, geom_2952
                        )
                        SELECT
                            gta_addr_id, %s, municipality_name, full_address, lon, lat,
                            ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 2952)
                        FROM _stage_gta_addr
                        ON CONFLICT (gta_addr_id) DO NOTHING
                        """,
                        (ds_id,),
                    )
                conn.commit()
                total_addresses += seen_count

        # Refresh denormalized municipality counts from live tables
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE gta_municipalities m
                SET
                    app_count = COALESCE((
                        SELECT COUNT(*)::int FROM gta_planning_applications a WHERE a.municipality_id = m.municipality_id
                    ), 0),
                    address_count = COALESCE((
                        SELECT COUNT(*)::int FROM gta_addresses addr
                        WHERE LOWER(addr.municipality_name) = LOWER(m.name)
                           OR (m.name = 'Whitchurch-Stouffville' AND LOWER(addr.municipality_name) IN ('whitchurch-stouffville', 'stouffville'))
                           OR (m.name = 'East Gwillimbury' AND LOWER(addr.municipality_name) LIKE 'east gwill%')
                    ), 0)
                """
            )
            cur.execute(
                """
                UPDATE gta_municipalities
                SET
                    app_count = (SELECT COUNT(*)::int FROM planning_applications),
                    address_count = (SELECT COUNT(*)::int FROM address_points)
                WHERE name = 'Toronto'
                """
            )
        conn.commit()

    return {
        "municipalities": len(muni_rows),
        "applications": total_apps,
        "addresses": total_addresses,
    }


if __name__ == "__main__":
    summary = load_gta_expansion()
    print(json.dumps(summary, indent=2))
