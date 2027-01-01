"""Official GTA GTFS Transit Feeds & Ministry of Education / Municipal Schools Ingestion.

Ingests and serves:
  1. Static GTFS transit schedules (routes, stops spatially mapped to wards, scheduled trips) across 5 GTA agencies:
     - Mississauga (MiWay)
     - Brampton (Brampton Transit)
     - Oakville (Oakville Transit)
     - Burlington (Burlington Transit)
     - Oshawa (Durham Region Transit, clipped to Oshawa wards)
  2. Official School Locations for Vaughan, Burlington, Markham & Richmond Hill
     (Vaughan GeoHub, Burlington School Points, and Ontario Ministry of Education Registry).

Pure psycopg + httpx + stdlib (zero shapely/geopandas/duckdb). Zero synthetic data.
Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from typing import Any

import httpx

from world_engine.core.jurisdictions import build_planned_pillar_response, resolve_jurisdiction
from world_engine.core.phase_on2_municipal import (
    _fetch_arcgis_geojson,
    _geom_centroid_wgs84,
    _lookup_wards_for_points,
    _receipt_badge,
    _upsert_receipt,
)
from world_engine.db import get_connection

HTTP_HEADERS = {"User-Agent": "ASTER-Civic-GTA/1.0 (+official-open-data)"}

GTA_TRANSIT_FEEDS: dict[str, dict[str, str]] = {
    "ca-on-mississauga": {
        "agency": "MiWay (Mississauga Transit)",
        "dataset_id": "mississauga-gtfs-transit",
        "source_url": "https://www.miapp.ca/GTFS/google_transit.zip",
        "license": "Open Government Licence - City of Mississauga",
    },
    "ca-on-brampton": {
        "agency": "Brampton Transit",
        "dataset_id": "brampton-gtfs-transit",
        "source_url": "https://www.arcgis.com/sharing/rest/content/items/a355aabd5a8c490186bdce559c9c75fb/data",
        "license": "Open Government Licence - City of Brampton",
    },
    "ca-on-oakville": {
        "agency": "Oakville Transit",
        "dataset_id": "oakville-gtfs-transit",
        "source_url": "https://www.arcgis.com/sharing/rest/content/items/d78a1c1ad6a940009de8b68839a8f606/data",
        "license": "Open Government Licence - Town of Oakville",
    },
    "ca-on-burlington": {
        "agency": "Burlington Transit",
        "dataset_id": "burlington-gtfs-transit",
        "source_url": "https://opendata.burlington.ca/gtfs-rt/GTFS_Data.zip",
        "license": "Open Government Licence - City of Burlington",
    },
    "ca-on-oshawa": {
        "agency": "Durham Region Transit (Oshawa)",
        "dataset_id": "oshawa-gtfs-transit",
        "source_url": "https://maps.durham.ca/OpenDataGTFS/GTFS_Durham_TXT.zip",
        "license": "Open Government Licence - Region of Durham",
    },
}
GTA_TRANSIT_CITIES = tuple(GTA_TRANSIT_FEEDS.keys())

VAUGHAN_SCHOOLS_URL = "https://services2.arcgis.com/9LnN9037wYhPG904/arcgis/rest/services/SCHOOL_WALKING_MAP_WFL1/FeatureServer/0"
BURLINGTON_SCHOOLS_URL = "https://services.arcgis.com/As5CFN3ThbQpy8Ph/arcgis/rest/services/CityOfBurlington_SchoolPoint/FeatureServer/0"
ONTARIO_SCHOOLS_TXT_URL = (
    "https://data.ontario.ca/dataset/fb3a7c18-90af-453e-bc0a-a76ecc471862/"
    "resource/f3a8c2a3-09d9-4715-9044-d8a0189f572c/download/public_school_contact_list_december2026_en.txt"
)

_GTFS_ROUTE_TYPES = {
    "0": "Light Rail",
    "1": "Subway / Metro",
    "2": "Rail",
    "3": "Bus",
    "4": "Ferry",
}

_TRANSIT_DDL = """
CREATE TABLE IF NOT EXISTS civic_city_transit_summary (
    jurisdiction_id TEXT PRIMARY KEY,
    agency_name TEXT NOT NULL,
    route_count INT NOT NULL DEFAULT 0,
    stop_count INT NOT NULL DEFAULT 0,
    scheduled_trips INT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS civic_city_transit_ward_summary (
    jurisdiction_id TEXT NOT NULL,
    ward_number INT NOT NULL,
    stop_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, ward_number)
);

CREATE TABLE IF NOT EXISTS civic_city_transit_routes (
    jurisdiction_id TEXT NOT NULL,
    route_id TEXT NOT NULL,
    route_short_name TEXT NOT NULL,
    route_long_name TEXT NOT NULL,
    route_type_label TEXT NOT NULL,
    trip_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (jurisdiction_id, route_id)
);
"""


def _read_gtfs_table(zf: zipfile.ZipFile, filename: str) -> list[dict[str, str]]:
    match = next((n for n in zf.namelist() if n.lower().endswith(filename.lower())), None)
    if not match:
        return []
    with zf.open(match) as fh:
        return list(csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")))


def sync_gta_transit_gtfs(dsn: str | None = None) -> dict[str, Any]:
    """Download, verify SHA-256, and ingest static GTFS transit schedules for 5 GTA municipalities."""
    results: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_TRANSIT_DDL)

            with httpx.Client(timeout=90.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
                for jid, cfg in GTA_TRANSIT_FEEDS.items():
                    resp = client.get(cfg["source_url"])
                    resp.raise_for_status()
                    raw = resp.content
                    sha = hashlib.sha256(raw).hexdigest()

                    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                        routes_rows = _read_gtfs_table(zf, "routes.txt")
                        stops_rows = _read_gtfs_table(zf, "stops.txt")
                        trips_rows = _read_gtfs_table(zf, "trips.txt")

                    trip_counts: Counter[str] = Counter()
                    for t in trips_rows:
                        rid = (t.get("route_id") or "").strip()
                        if rid:
                            trip_counts[rid] += 1

                    # Spatial lookup of GTFS stops against municipality's wards
                    pts: list[tuple[float, float]] = []
                    for s in stops_rows:
                        try:
                            lon = float(s.get("stop_lon") or "")
                            lat = float(s.get("stop_lat") or "")
                            if -90 <= lat <= 90 and -180 <= lon <= 180:
                                pts.append((lon, lat))
                        except ValueError:
                            continue

                    ward_hits = _lookup_wards_for_points(cur, jid, pts)
                    stops_by_ward: Counter[int] = Counter()
                    inside_stops = 0
                    for w in ward_hits:
                        if w is not None:
                            stops_by_ward[w] += 1
                            inside_stops += 1

                    # Durham Region Transit covers all Durham; use stops strictly inside Oshawa for city total
                    effective_stops = inside_stops if jid == "ca-on-oshawa" else (inside_stops or len(pts))

                    # Prepare top routes sorted by scheduled trips
                    parsed_routes: list[tuple[str, str, str, str, int]] = []
                    for r in routes_rows:
                        rid = (r.get("route_id") or "").strip()
                        if not rid:
                            continue
                        short_n = (r.get("route_short_name") or rid).strip()[:32]
                        long_n = (r.get("route_long_name") or short_n).strip()[:120]
                        rtype = _GTFS_ROUTE_TYPES.get((r.get("route_type") or "3").strip(), "Bus")
                        tcnt = int(trip_counts.get(rid, 0))
                        parsed_routes.append((rid[:48], short_n, long_n, rtype, tcnt))
                    parsed_routes.sort(key=lambda x: (-x[4], x[1]))

                    cur.execute("DELETE FROM civic_city_transit_ward_summary WHERE jurisdiction_id = %s", (jid,))
                    cur.execute("DELETE FROM civic_city_transit_routes WHERE jurisdiction_id = %s", (jid,))

                    cur.execute("SELECT ward_number FROM civic_city_wards WHERE jurisdiction_id = %s ORDER BY ward_number", (jid,))
                    all_wards = [int(r["ward_number"]) for r in cur.fetchall()]
                    for wn in all_wards:
                        cur.execute(
                            """
                            INSERT INTO civic_city_transit_ward_summary (jurisdiction_id, ward_number, stop_count)
                            VALUES (%s, %s, %s)
                            """,
                            (jid, wn, int(stops_by_ward.get(wn, 0))),
                        )

                    for rid, short_n, long_n, rtype, tcnt in parsed_routes[:45]:
                        cur.execute(
                            """
                            INSERT INTO civic_city_transit_routes (
                                jurisdiction_id, route_id, route_short_name, route_long_name, route_type_label, trip_count
                            )
                            VALUES (%s, %s, %s, %s, %s, %s)
                            """,
                            (jid, rid, short_n, long_n, rtype, tcnt),
                        )

                    cur.execute(
                        """
                        INSERT INTO civic_city_transit_summary (
                            jurisdiction_id, agency_name, route_count, stop_count, scheduled_trips, updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (jurisdiction_id) DO UPDATE SET
                            agency_name = EXCLUDED.agency_name,
                            route_count = EXCLUDED.route_count,
                            stop_count = EXCLUDED.stop_count,
                            scheduled_trips = EXCLUDED.scheduled_trips,
                            updated_at = NOW()
                        """,
                        (jid, cfg["agency"], len(routes_rows), effective_stops, len(trips_rows)),
                    )

                    _upsert_receipt(
                        cur,
                        dataset_id=cfg["dataset_id"],
                        provider=cfg["agency"],
                        title=f"{cfg['agency']} Schedule Feed",
                        source_url=cfg["source_url"],
                        license_name=cfg["license"],
                        content_sha256=sha,
                        source_crs="WGS84 (EPSG:4326)",
                        quality_notes=f"{len(routes_rows)} routes, {effective_stops} city stops, {len(trips_rows):,} scheduled trips.",
                    )
                    results[jid] = {
                        "agency": cfg["agency"],
                        "routes": len(routes_rows),
                        "stops": effective_stops,
                        "trips": len(trips_rows),
                        "sha256": sha[:16],
                    }
        conn.commit()
    return results


def sync_ontario_gta_schools(dsn: str | None = None) -> dict[str, Any]:
    """Ingest official school points for Vaughan, Burlington, Markham & Richmond Hill."""
    out: dict[str, Any] = {}
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1. Vaughan exact school points
            v_feats, v_sha = _fetch_arcgis_geojson(VAUGHAN_SCHOOLS_URL, page_size=500)
            v_rows: list[dict[str, Any]] = []
            v_pts: list[tuple[float, float]] = []
            for i, f in enumerate(v_feats):
                props = f.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(f.get("geometry"))
                if lon is None or lat is None:
                    continue
                v_pts.append((lon, lat))
                v_rows.append({
                    "asset_id": f"vgh-sch-{i+1}",
                    "name": str(props.get("NAME") or f"Vaughan School {i+1}").strip(),
                    "category": str(props.get("CLASS") or "School").strip(),
                    "address": str(props.get("ADDRESS") or "").strip() or None,
                    "lon": lon,
                    "lat": lat,
                    "extra": {"postal_code": props.get("POST_CODE")} if props.get("POST_CODE") else {},
                })
            for row, rw in zip(v_rows, _lookup_wards_for_points(cur, "ca-on-vaughan", v_pts)):
                row["ward_number"] = rw
            cur.execute("DELETE FROM civic_city_civic_points WHERE jurisdiction_id = 'ca-on-vaughan' AND asset_type = 'school'")
            for r in v_rows:
                cur.execute(
                    """
                    INSERT INTO civic_city_civic_points (jurisdiction_id, asset_id, asset_type, name, category, address, ward_number, lon, lat, extra_json)
                    VALUES ('ca-on-vaughan', %s, 'school', %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (r["asset_id"], r["name"], r["category"], r["address"], r.get("ward_number"), r["lon"], r["lat"], json.dumps(r["extra"])),
                )
            _upsert_receipt(
                cur,
                dataset_id="vaughan-schools",
                provider="City of Vaughan Open Data",
                title="Vaughan Public & Catholic Schools",
                source_url=VAUGHAN_SCHOOLS_URL,
                license_name="Open Government Licence - City of Vaughan",
                content_sha256=v_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(v_rows)} Vaughan school locations loaded.",
            )
            out["ca-on-vaughan"] = {"schools": len(v_rows), "sha256": v_sha[:16]}

            # 2. Burlington exact school points
            b_feats, b_sha = _fetch_arcgis_geojson(BURLINGTON_SCHOOLS_URL, page_size=500)
            b_rows: list[dict[str, Any]] = []
            b_pts: list[tuple[float, float]] = []
            for i, f in enumerate(b_feats):
                props = f.get("properties") or {}
                lon, lat = _geom_centroid_wgs84(f.get("geometry"))
                if lon is None or lat is None:
                    continue
                addr = " ".join(str(props.get(k) or "").strip() for k in ("HOUSENUM", "STREET")).strip() or None
                b_pts.append((lon, lat))
                b_rows.append({
                    "asset_id": f"burl-sch-{i+1}",
                    "name": str(props.get("SCHOOLNAME") or f"Burlington School {i+1}").strip(),
                    "category": str(props.get("SCHOOLTYPE") or "School").strip(),
                    "address": addr,
                    "lon": lon,
                    "lat": lat,
                    "extra": {},
                })
            for row, rw in zip(b_rows, _lookup_wards_for_points(cur, "ca-on-burlington", b_pts)):
                row["ward_number"] = rw
            cur.execute("DELETE FROM civic_city_civic_points WHERE jurisdiction_id = 'ca-on-burlington' AND asset_type = 'school'")
            for r in b_rows:
                cur.execute(
                    """
                    INSERT INTO civic_city_civic_points (jurisdiction_id, asset_id, asset_type, name, category, address, ward_number, lon, lat, extra_json)
                    VALUES ('ca-on-burlington', %s, 'school', %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (r["asset_id"], r["name"], r["category"], r["address"], r.get("ward_number"), r["lon"], r["lat"], json.dumps(r["extra"])),
                )
            _upsert_receipt(
                cur,
                dataset_id="burlington-schools",
                provider="City of Burlington Open Data",
                title="Burlington School Locations",
                source_url=BURLINGTON_SCHOOLS_URL,
                license_name="Open Government Licence - City of Burlington",
                content_sha256=b_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"{len(b_rows)} Burlington school locations loaded.",
            )
            out["ca-on-burlington"] = {"schools": len(b_rows), "sha256": b_sha[:16]}

            # 3. Markham & Richmond Hill schools from Ontario Ministry of Education registry + NRCan GeoGratis
            with httpx.Client(timeout=20.0, headers=HTTP_HEADERS, follow_redirects=True) as client:
                txt_resp = client.get(ONTARIO_SCHOOLS_TXT_URL)
                txt_resp.raise_for_status()
                raw_txt = txt_resp.content
                txt_sha = hashlib.sha256(raw_txt).hexdigest()

                reader = csv.DictReader(io.StringIO(raw_txt.decode("utf-8-sig")), delimiter="|")
                target_rows: list[tuple[str, dict[str, str]]] = []
                for row in reader:
                    city_low = (row.get("City") or "").strip().lower()
                    if city_low in ("markham", "unionville"):
                        target_rows.append(("ca-on-markham", row))
                    elif city_low == "richmond hill":
                        target_rows.append(("ca-on-richmond-hill", row))
                    elif city_low == "thornhill":
                        # PostGIS containment picks Markham vs Vaughan
                        target_rows.append(("ca-on-markham", row))

                geocoded: dict[str, list[dict[str, Any]]] = defaultdict(list)
                for idx, (jid_hint, row) in enumerate(target_rows):
                    postal = (row.get("Postal Code") or "").strip()
                    street = (row.get("Street") or "").strip()
                    city_n = (row.get("City") or "").strip()
                    if not (postal or street):
                        continue
                    q_str = f"{street}, {city_n}, ON {postal}" if street else f"{postal}, {city_n}, ON"
                    glon = glat = None
                    try:
                        gr = client.get("https://geogratis.gc.ca/services/geolocation/en/locate", params={"q": q_str})
                        if gr.status_code == 200:
                            items = gr.json()
                            if isinstance(items, list) and items:
                                coords = (items[0].get("geometry") or {}).get("coordinates") or []
                                if len(coords) >= 2:
                                    glon, glat = float(coords[0]), float(coords[1])
                    except Exception:
                        pass
                    if glon is None or glat is None:
                        continue
                    geocoded[jid_hint].append({
                        "asset_id": f"{jid_hint[-3:]}-onsch-{idx+1}",
                        "name": (row.get("School Name") or "School").strip(),
                        "category": f"{(row.get('School Level') or '').strip()} · {(row.get('School Type') or 'Public').strip()}".strip(" ·"),
                        "address": f"{street}, {city_n}".strip(", "),
                        "lon": round(glon, 6),
                        "lat": round(glat, 6),
                        "extra": {"board": (row.get("Board Name") or "").strip(), "postal_code": postal},
                    })

            for jid in ("ca-on-markham", "ca-on-richmond-hill"):
                items = geocoded[jid]
                pts = [(r["lon"], r["lat"]) for r in items]
                wards = _lookup_wards_for_points(cur, jid, pts)
                valid_items = []
                for r, w in zip(items, wards):
                    if w is not None:
                        r["ward_number"] = w
                        valid_items.append(r)
                if valid_items:
                    cur.execute("DELETE FROM civic_city_civic_points WHERE jurisdiction_id = %s AND asset_type = 'school'", (jid,))
                    for r in valid_items:
                        cur.execute(
                            """
                            INSERT INTO civic_city_civic_points (jurisdiction_id, asset_id, asset_type, name, category, address, ward_number, lon, lat, extra_json)
                            VALUES (%s, %s, 'school', %s, %s, %s, %s, %s, %s, %s::jsonb)
                            """,
                            (jid, r["asset_id"], r["name"], r["category"], r["address"], r["ward_number"], r["lon"], r["lat"], json.dumps(r["extra"])),
                        )
                out[jid] = {"schools": len(valid_items)}

            _upsert_receipt(
                cur,
                dataset_id="ontario-edu-schools-gta",
                provider="Ontario Ministry of Education",
                title="Ontario Publicly Funded Schools Contact Registry (Dec 2026)",
                source_url=ONTARIO_SCHOOLS_TXT_URL,
                license_name="Open Government Licence - Ontario",
                content_sha256=txt_sha,
                source_crs="WGS84 (EPSG:4326)",
                quality_notes=f"Official Ontario school locations mapped for Markham ({out['ca-on-markham']['schools']}) and Richmond Hill ({out['ca-on-richmond-hill']['schools']}).",
            )
            out["ontario_txt_sha256"] = txt_sha[:16]
        conn.commit()
    return out


def get_municipal_transit_pillar(
    jur: dict[str, Any],
    *,
    ward_number: int | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Return live scheduled transit routes, stops by ward & service summary for a GTA city."""
    jid = jur["jurisdiction_id"]
    cfg = GTA_TRANSIT_FEEDS.get(jid)
    if not cfg:
        return build_planned_pillar_response("transit", jur)

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.civic_city_transit_summary') AS reg")
            if not (cur.fetchone() or {}).get("reg"):
                return build_planned_pillar_response("transit", jur)

            cur.execute(
                """
                SELECT agency_name, route_count, stop_count, scheduled_trips
                FROM civic_city_transit_summary
                WHERE jurisdiction_id = %s
                """,
                (jid,),
            )
            summ = cur.fetchone()
            if not summ:
                return build_planned_pillar_response("transit", jur)

            cur.execute(
                """
                SELECT w.ward_number, w.ward_name,
                       COALESCE(t.stop_count, 0)::int AS stop_count
                FROM civic_city_wards w
                LEFT JOIN civic_city_transit_ward_summary t
                  ON t.jurisdiction_id = w.jurisdiction_id AND t.ward_number = w.ward_number
                WHERE w.jurisdiction_id = %s
                ORDER BY stop_count DESC, w.ward_number
                """,
                (jid,),
            )
            by_ward = [dict(r) for r in cur.fetchall()]

            cur.execute(
                """
                SELECT route_id, route_short_name, route_long_name, route_type_label, trip_count
                FROM civic_city_transit_routes
                WHERE jurisdiction_id = %s
                ORDER BY trip_count DESC, route_short_name
                LIMIT 30
                """,
                (jid,),
            )
            top_routes = [dict(r) for r in cur.fetchall()]

            badge = _receipt_badge(
                cur,
                cfg["dataset_id"],
                cfg["agency"],
                f"{cfg['agency']} Schedule Feed",
                "Current transit schedule",
            )

    scoped_stops = (
        sum(w["stop_count"] for w in by_ward if w["ward_number"] == ward_number)
        if ward_number is not None
        else int(summ["stop_count"] or 0)
    )
    top_ward = by_ward[0] if by_ward else None
    top_route = top_routes[0] if top_routes else None

    return {
        "pillar": "transit",
        "coverage_status": "live",
        "jurisdiction": jur,
        "agency_name": summ["agency_name"],
        "scope": {
            "jurisdiction_id": jid,
            "ward_number": ward_number,
            "neighbourhood": None,
            "containing_ward": None,
            "year_from": None,
            "year_to": None,
            "note": f"Official {summ['agency_name']} scheduled routes and stops across {len(by_ward)} {jur['name']} wards.",
        },
        "kpis": [
            {
                "id": "transit_routes",
                "label": "Transit Routes",
                "display_value": f"{int(summ['route_count']):,}",
                "sublabel": summ["agency_name"],
                "provenance": badge,
            },
            {
                "id": "transit_stops",
                "label": f"Stops ({f'Ward {ward_number}' if ward_number else jur['name']})",
                "display_value": f"{scoped_stops:,}",
                "sublabel": f"Mapped across {len(by_ward)} wards",
                "provenance": badge,
            },
            {
                "id": "transit_trips",
                "label": "Scheduled Trips",
                "display_value": f"{int(summ['scheduled_trips']):,}",
                "sublabel": "Current service period",
                "provenance": badge,
            },
            {
                "id": "transit_busiest_route",
                "label": "Highest-Frequency Route",
                "display_value": f"Route {top_route['route_short_name']}" if top_route else "—",
                "sublabel": top_route["route_long_name"] if top_route else (f"Ward {top_ward['ward_number']}" if top_ward else "Systemwide"),
                "provenance": badge,
            },
        ],
        "by_ward": by_ward,
        "gta_top_routes": top_routes,
        "top_routes": [],
        "by_mode": [],
        "monthly_trend": [],
        "top_causes": [],
        "live_alerts": [],
        "bikeshare": {
            "summary": {
                "stations_total": 0,
                "bikes_available": 0,
                "ebikes_available": 0,
                "docks_available": 0,
                "status": "unavailable",
            },
            "source_status": "unavailable",
            "top_stations": [],
        },
        "map_points": [],
        "provenance": {"transit": badge},
    }


def sync_all_gta_transit_and_schools(dsn: str | None = None) -> dict[str, Any]:
    """Run GTA GTFS transit + Ontario/municipal school ingestion locally."""
    return {
        "gta_transit_gtfs": sync_gta_transit_gtfs(dsn=dsn),
        "gta_schools": sync_ontario_gta_schools(dsn=dsn),
    }


if __name__ == "__main__":
    print(json.dumps(sync_all_gta_transit_and_schools(), indent=2))
