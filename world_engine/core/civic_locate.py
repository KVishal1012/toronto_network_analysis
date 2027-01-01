"""Find My Neighbourhood / Ward Geocoder (Local PostGIS + Official NRCan GeoGratis + OSM Nominatim).

Resolves any Toronto ward name/number, 158 neighbourhood name, Canadian postal code / FSA
(e.g. "M5V", "M5V 2T6", "M4W"), street address ("100 Queen St W"), intersection, or GPS coordinate
to its exact Toronto Ward (1-25) and Official Neighbourhood (158).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from world_engine.db import get_connection

NRCAN_GEOLOCATE_URL = "https://geogratis.gc.ca/services/geolocation/en/locate"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
# Bounding box strictly enclosing City of Toronto borders
TORONTO_VIEWBOX = "-79.64,43.58,-79.11,43.86"
HTTP_HEADERS = {"User-Agent": "ASTER-Civic-Toronto-Dashboard/2.0 (+https://aster-civic.vercel.app)"}


def _table_exists(cur: Any, table_name: str) -> bool:
    cur.execute("SELECT to_regclass(%s) AS reg", (f"public.{table_name}",))
    return bool((cur.fetchone() or {}).get("reg"))


def _clean_label(raw: str) -> str:
    return re.sub(r"\s*—\s*", ": ", str(raw or "")).strip()


def _spatial_lookup_point(cur: Any, lon: float, lat: float) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    cur.execute(
        """
        SELECT ward_number, ward_name
        FROM toronto_wards
        WHERE ST_Intersects(ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952), geom_2952)
        LIMIT 1
        """,
        (lon, lat),
    )
    ward_row = cur.fetchone()
    cur.execute(
        """
        SELECT area_code, area_name
        FROM toronto_neighbourhoods
        WHERE ST_Intersects(ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 2952), geom_2952)
        LIMIT 1
        """,
        (lon, lat),
    )
    nb_row = cur.fetchone()
    return (dict(ward_row) if ward_row else None, dict(nb_row) if nb_row else None)


def locate_toronto_point(
    lon: float,
    lat: float,
    *,
    label: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Reverse-locate a WGS84 (lon, lat) point into its Toronto Ward and Neighbourhood."""
    try:
        f_lon = round(float(lon), 6)
        f_lat = round(float(lat), 6)
    except (TypeError, ValueError):
        return {
            "matched": False,
            "match_type": "invalid_coordinates",
            "query": f"{lon},{lat}",
            "resolved_label": None,
            "lon": None,
            "lat": None,
            "ward_number": None,
            "ward_name": None,
            "neighbourhood_name": None,
            "area_code": None,
            "message": "Invalid coordinates supplied.",
        }

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            ward_row, nb_row = _spatial_lookup_point(cur, f_lon, f_lat)

    if ward_row or nb_row:
        w_num = int(ward_row["ward_number"]) if ward_row else None
        w_name = str(ward_row["ward_name"]) if ward_row else None
        nb_name = str(nb_row["area_name"]) if nb_row else None
        area_code = str(nb_row["area_code"]) if nb_row else None
        resolved = (
            _clean_label(label)
            if label and label.strip()
            else (f"{nb_name} (Ward {w_num})" if nb_name and w_num else (nb_name or f"Ward {w_num}: {w_name}"))
        )
        return {
            "matched": True,
            "match_type": "coordinates",
            "query": f"{f_lat},{f_lon}",
            "resolved_label": resolved,
            "lon": f_lon,
            "lat": f_lat,
            "ward_number": w_num,
            "ward_name": w_name,
            "neighbourhood_name": nb_name,
            "area_code": area_code,
            "message": f"Located in {nb_name or 'Toronto'} (Ward {w_num or '—'}).",
        }

    return {
        "matched": False,
        "match_type": "outside_toronto",
        "query": f"{f_lat},{f_lon}",
        "resolved_label": None,
        "lon": f_lon,
        "lat": f_lat,
        "ward_number": None,
        "ward_name": None,
        "neighbourhood_name": None,
        "area_code": None,
        "message": "Your current location is outside City of Toronto boundaries. Type a Toronto address, postal code (e.g. M5V 2T6), or neighbourhood name.",
    }


def locate_toronto_area(query: str, *, dsn: str | None = None) -> dict[str, Any]:
    """Resolve an address, intersection, postal code, ward, or neighbourhood to Toronto geography."""
    q = str(query or "").strip()
    if not q:
        return {
            "matched": False,
            "match_type": "empty",
            "query": "",
            "resolved_label": None,
            "lon": None,
            "lat": None,
            "ward_number": None,
            "ward_name": None,
            "neighbourhood_name": None,
            "area_code": None,
            "message": "Enter a Toronto street address, intersection, postal code (e.g. M5V 2T6), ward, or neighbourhood.",
        }

    q_low = q.lower()
    m_postal = re.match(r"^([mM]\d[a-zA-Z])(?:[\s-]*(\d[a-zA-Z]\d))?$", q)
    m_addr = re.match(r"^(\d+[A-Za-z]?)\s+(.+)$", q)

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1. Exact or explicit Ward number match ("ward 10", "10")
            m_ward = re.match(r"^(?:ward\s*#?\s*|w)?(\d{1,2})$", q_low)
            if m_ward:
                wnum = int(m_ward.group(1))
                if 1 <= wnum <= 25:
                    cur.execute(
                        "SELECT ward_number, ward_name, centroid_lon, centroid_lat FROM toronto_wards WHERE ward_number = %s",
                        (wnum,),
                    )
                    w = cur.fetchone()
                    if w:
                        return {
                            "matched": True,
                            "match_type": "ward",
                            "query": q,
                            "resolved_label": f"Ward {w['ward_number']}: {w['ward_name']}",
                            "lon": round(float(w["centroid_lon"]), 6) if w.get("centroid_lon") is not None else None,
                            "lat": round(float(w["centroid_lat"]), 6) if w.get("centroid_lat") is not None else None,
                            "ward_number": int(w["ward_number"]),
                            "ward_name": str(w["ward_name"]),
                            "neighbourhood_name": None,
                            "area_code": None,
                            "message": f"Matched Ward {w['ward_number']} ({w['ward_name']}).",
                        }

            # 2. Direct Neighbourhood name match (exact or normalized substring)
            cur.execute(
                """
                SELECT tn.area_code, tn.area_name, tn.centroid_lon, tn.centroid_lat,
                       (SELECT w.ward_number FROM toronto_wards w
                        WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w.geom_2952) LIMIT 1) AS ward_number,
                       (SELECT w.ward_name FROM toronto_wards w
                        WHERE ST_Intersects(ST_PointOnSurface(tn.geom_2952), w.geom_2952) LIMIT 1) AS ward_name
                FROM toronto_neighbourhoods tn
                ORDER BY (LOWER(tn.area_name) = LOWER(%s)) DESC, LENGTH(tn.area_name) ASC
                """,
                (q,),
            )
            nbhds = cur.fetchall()
            q_norm = re.sub(r"[^a-z0-9]+", " ", q_low).strip()
            for nb in nbhds:
                nm_norm = re.sub(r"[^a-z0-9]+", " ", str(nb["area_name"]).lower()).strip()
                if q_norm == nm_norm or (len(q_norm) >= 5 and q_norm in nm_norm):
                    return {
                        "matched": True,
                        "match_type": "neighbourhood",
                        "query": q,
                        "resolved_label": f"{nb['area_name']} (Ward {nb['ward_number'] or '—'})",
                        "lon": round(float(nb["centroid_lon"]), 6) if nb.get("centroid_lon") is not None else None,
                        "lat": round(float(nb["centroid_lat"]), 6) if nb.get("centroid_lat") is not None else None,
                        "ward_number": int(nb["ward_number"]) if nb.get("ward_number") is not None else None,
                        "ward_name": str(nb["ward_name"]) if nb.get("ward_name") else None,
                        "neighbourhood_name": str(nb["area_name"]),
                        "area_code": str(nb["area_code"]),
                        "message": f"Matched neighbourhood {nb['area_name']}.",
                    }

            # 3. Direct Ward name substring match
            cur.execute("SELECT ward_number, ward_name, centroid_lon, centroid_lat FROM toronto_wards ORDER BY ward_number")
            for w in cur.fetchall():
                w_norm = re.sub(r"[^a-z0-9]+", " ", str(w["ward_name"]).lower()).strip()
                if len(q_norm) >= 4 and (q_norm == w_norm or q_norm in w_norm):
                    return {
                        "matched": True,
                        "match_type": "ward",
                        "query": q,
                        "resolved_label": f"Ward {w['ward_number']}: {w['ward_name']}",
                        "lon": round(float(w["centroid_lon"]), 6) if w.get("centroid_lon") is not None else None,
                        "lat": round(float(w["centroid_lat"]), 6) if w.get("centroid_lat") is not None else None,
                        "ward_number": int(w["ward_number"]),
                        "ward_name": str(w["ward_name"]),
                        "neighbourhood_name": None,
                        "area_code": None,
                        "message": f"Matched Ward {w['ward_number']} ({w['ward_name']}).",
                    }

            # 4. Local PostGIS Postal Code / Toronto FSA Lookup (instant, works offline across 98 M-FSAs)
            if m_postal and _table_exists(cur, "citywide_building_permits"):
                fsa = m_postal.group(1).upper()
                ldu = m_postal.group(2).upper() if m_postal.group(2) else None
                formatted_postal = f"{fsa} {ldu}" if ldu else fsa
                p_row = None
                if ldu:
                    cur.execute(
                        """
                        SELECT AVG(lon) AS lon, AVG(lat) AS lat
                        FROM (
                            SELECT lon, lat
                            FROM citywide_building_permits
                            WHERE REPLACE(UPPER(TRIM(postal)), ' ', '') = %s
                              AND lon IS NOT NULL AND lat IS NOT NULL
                            LIMIT 50
                        ) sub
                        """,
                        (f"{fsa}{ldu}",),
                    )
                    cand_row = cur.fetchone()
                    if cand_row and cand_row.get("lon") is not None:
                        p_row = cand_row
                if p_row is None:
                    cur.execute(
                        """
                        SELECT AVG(lon) AS lon, AVG(lat) AS lat
                        FROM (
                            SELECT lon, lat
                            FROM citywide_building_permits
                            WHERE UPPER(LEFT(TRIM(postal), 3)) = %s
                              AND lon IS NOT NULL AND lat IS NOT NULL
                            LIMIT 250
                        ) sub
                        """,
                        (fsa,),
                    )
                    cand_row = cur.fetchone()
                    if cand_row and cand_row.get("lon") is not None:
                        p_row = cand_row
                if p_row and p_row.get("lon") is not None and p_row.get("lat") is not None:
                    p_lon = float(p_row["lon"])
                    p_lat = float(p_row["lat"])
                    ward_row, nb_row = _spatial_lookup_point(cur, p_lon, p_lat)
                    if ward_row or nb_row:
                        return {
                            "matched": True,
                            "match_type": "postal",
                            "query": q,
                            "resolved_label": formatted_postal,
                            "lon": round(p_lon, 6),
                            "lat": round(p_lat, 6),
                            "ward_number": int(ward_row["ward_number"]) if ward_row else None,
                            "ward_name": str(ward_row["ward_name"]) if ward_row else None,
                            "neighbourhood_name": str(nb_row["area_name"]) if nb_row else None,
                            "area_code": str(nb_row["area_code"]) if nb_row else None,
                            "message": f"Located {formatted_postal} in {nb_row['area_name'] if nb_row else 'Toronto'} (Ward {ward_row['ward_number'] if ward_row else '—'}).",
                        }

            # 5. Local PostGIS Street Address Lookup (525k official Toronto address points)
            if m_addr and _table_exists(cur, "address_points"):
                num_tok = m_addr.group(1)
                rest_raw = re.sub(r",?\s*(?:toronto|ontario|on|canada).*$", "", m_addr.group(2), flags=re.I).strip()
                first_street = re.sub(r"[^a-z0-9']+", "", (rest_raw.split() or [""])[0].lower())
                addr_candidates = []
                if rest_raw:
                    cur.execute(
                        """
                        SELECT full_address, lon, lat
                        FROM address_points
                        WHERE LOWER(full_address) LIKE LOWER(%s)
                          AND lon IS NOT NULL AND lat IS NOT NULL
                        ORDER BY LENGTH(full_address) ASC
                        LIMIT 5
                        """,
                        (f"{num_tok} {rest_raw}%",),
                    )
                    addr_candidates = cur.fetchall()
                if not addr_candidates and first_street:
                    cur.execute(
                        """
                        SELECT full_address, lon, lat
                        FROM address_points
                        WHERE LOWER(full_address) LIKE LOWER(%s)
                          AND lon IS NOT NULL AND lat IS NOT NULL
                        ORDER BY LENGTH(full_address) ASC
                        LIMIT 15
                        """,
                        (f"{num_tok} {first_street}%",),
                    )
                    all_cands = cur.fetchall()
                    tokens = [t.lower() for t in rest_raw.split()[1:] if len(t) >= 1]
                    # Prefer candidates matching directional/secondary tokens (e.g. 'w' -> 'st w')
                    scored = sorted(
                        all_cands,
                        key=lambda r: sum(
                            1 for t in tokens if f" {t}" in f" {str(r['full_address']).lower()} "
                        ),
                        reverse=True,
                    )
                    addr_candidates = scored[:3]
                for cand in addr_candidates:
                    a_lon = float(cand["lon"])
                    a_lat = float(cand["lat"])
                    ward_row, nb_row = _spatial_lookup_point(cur, a_lon, a_lat)
                    if ward_row or nb_row:
                        return {
                            "matched": True,
                            "match_type": "address",
                            "query": q,
                            "resolved_label": _clean_label(str(cand["full_address"])),
                            "lon": round(a_lon, 6),
                            "lat": round(a_lat, 6),
                            "ward_number": int(ward_row["ward_number"]) if ward_row else None,
                            "ward_name": str(ward_row["ward_name"]) if ward_row else None,
                            "neighbourhood_name": str(nb_row["area_name"]) if nb_row else None,
                            "area_code": str(nb_row["area_code"]) if nb_row else None,
                            "message": f"Located {cand['full_address']} in {nb_row['area_name'] if nb_row else 'Toronto'} (Ward {ward_row['ward_number'] if ward_row else '—'}).",
                        }

    # 6. Official Government of Canada NRCan GeoGratis Geolocation API
    nrcan_candidates: list[dict[str, Any]] = []
    try:
        nrcan_q = q if m_postal else (q if "toronto" in q_low else f"{q}, Toronto, Ontario")
        r_geo = httpx.get(
            NRCAN_GEOLOCATE_URL,
            params={"q": nrcan_q},
            follow_redirects=True,
            timeout=5.0,
        )
        if r_geo.status_code == 200:
            raw = r_geo.json()
            if isinstance(raw, list):
                nrcan_candidates = raw
    except Exception:  # noqa: BLE001
        nrcan_candidates = []

    if nrcan_candidates:
        stop_toks = {"toronto", "ontario", "canada", "city", "street", "st", "road", "rd", "avenue", "ave", "drive", "dr", "blvd", "west", "east", "north", "south"}
        q_toks = [t for t in re.findall(r"[a-z0-9]+", q_low) if len(t) >= 3 and t not in stop_toks]
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                for cand in nrcan_candidates[:5]:
                    title_raw = str(cand.get("title") or "")
                    title_low = title_raw.lower()
                    # Reject NRCan generic fallback "Toronto, York, Ontario (City)" for unmatched queries
                    if m_postal:
                        fsa_low = m_postal.group(1).lower()
                        if fsa_low not in title_low:
                            continue
                    elif q_toks and not any(t in title_low for t in q_toks):
                        continue
                    elif not q_toks and title_low.startswith("toronto,"):
                        continue
                    coords = (cand.get("geometry") or {}).get("coordinates") or []
                    if len(coords) < 2:
                        continue
                    try:
                        lon = float(coords[0])
                        lat = float(coords[1])
                    except (TypeError, ValueError):
                        continue
                    ward_row, nb_row = _spatial_lookup_point(cur, lon, lat)
                    if ward_row or nb_row:
                        label = _clean_label(str(cand.get("title") or q).split(", City Of Toronto")[0])
                        return {
                            "matched": True,
                            "match_type": "postal" if m_postal else "address",
                            "query": q,
                            "resolved_label": label,
                            "lon": round(lon, 6),
                            "lat": round(lat, 6),
                            "ward_number": int(ward_row["ward_number"]) if ward_row else None,
                            "ward_name": str(ward_row["ward_name"]) if ward_row else None,
                            "neighbourhood_name": str(nb_row["area_name"]) if nb_row else None,
                            "area_code": str(nb_row["area_code"]) if nb_row else None,
                            "message": f"Located in {nb_row['area_name'] if nb_row else 'Toronto'} (Ward {ward_row['ward_number'] if ward_row else '—'}).",
                        }

    # 7. OpenStreetMap Nominatim fallback (intersections, landmarks, POIs)
    search_q = q if "toronto" in q_low else f"{q}, Toronto, Ontario, Canada"
    try:
        resp = httpx.get(
            NOMINATIM_SEARCH_URL,
            params={
                "q": search_q,
                "format": "jsonv2",
                "limit": 3,
                "countrycodes": "ca",
                "viewbox": TORONTO_VIEWBOX,
                "bounded": 1,
            },
            headers=HTTP_HEADERS,
            timeout=6.0,
        )
        resp.raise_for_status()
        candidates = resp.json() or []
    except Exception as exc:  # noqa: BLE001
        return {
            "matched": False,
            "match_type": "geocode_error",
            "query": q,
            "resolved_label": None,
            "lon": None,
            "lat": None,
            "ward_number": None,
            "ward_name": None,
            "neighbourhood_name": None,
            "area_code": None,
            "message": f"Geocoder unavailable right now ({exc}); try typing a Toronto ward or neighbourhood name.",
        }

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for cand in candidates:
                try:
                    lon = float(cand["lon"])
                    lat = float(cand["lat"])
                except (KeyError, TypeError, ValueError):
                    continue
                ward_row, nb_row = _spatial_lookup_point(cur, lon, lat)
                if ward_row or nb_row:
                    label = _clean_label(str(cand.get("display_name") or q).split(", Toronto")[0])
                    return {
                        "matched": True,
                        "match_type": "address",
                        "query": q,
                        "resolved_label": label,
                        "lon": round(lon, 6),
                        "lat": round(lat, 6),
                        "ward_number": int(ward_row["ward_number"]) if ward_row else None,
                        "ward_name": str(ward_row["ward_name"]) if ward_row else None,
                        "neighbourhood_name": str(nb_row["area_name"]) if nb_row else None,
                        "area_code": str(nb_row["area_code"]) if nb_row else None,
                        "message": f"Located in {nb_row['area_name'] if nb_row else 'Toronto'} (Ward {ward_row['ward_number'] if ward_row else '—'}).",
                    }

    return {
        "matched": False,
        "match_type": "not_found",
        "query": q,
        "resolved_label": None,
        "lon": None,
        "lat": None,
        "ward_number": None,
        "ward_name": None,
        "neighbourhood_name": None,
        "area_code": None,
        "message": f"Could not find \"{q}\" inside City of Toronto boundaries. Try a Toronto street address, intersection, postal code (e.g. M5V 2T6), or neighbourhood name.",
    }
