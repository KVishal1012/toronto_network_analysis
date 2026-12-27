"""Find My Neighbourhood / Ward Geocoder (100% Free OpenStreetMap Nominatim + PostGIS).

Resolves any Toronto ward name/number, 158 neighbourhood name, street address,
intersection, or postal code (e.g. "M5V", "100 Queen St W", "Yonge & Eglinton")
to its exact Toronto Ward (1–25) and Official Neighbourhood (158).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from world_engine.db import get_connection

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
# Bounding box strictly enclosing City of Toronto borders
TORONTO_VIEWBOX = "-79.64,43.58,-79.11,43.86"
HTTP_HEADERS = {"User-Agent": "ASTER-Civic-Toronto-Dashboard/2.0 (+https://aster-civic.vercel.app)"}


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
            "message": "Enter a Toronto street address, intersection, postal code (e.g. M5V), ward, or neighbourhood.",
        }

    q_low = q.lower()
    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            # 1. Exact or explicit Ward number match ("ward 10", "10", "Spadina-Fort York")
            m_ward = re.match(r"^(?:ward\s*#?\s*|w)?(\d{1,2})$", q_low)
            if m_ward:
                wnum = int(m_ward.group(1))
                if 1 <= wnum <= 25:
                    cur.execute(
                        "SELECT ward_number, ward_name FROM toronto_wards WHERE ward_number = %s",
                        (wnum,),
                    )
                    w = cur.fetchone()
                    if w:
                        return {
                            "matched": True,
                            "match_type": "ward",
                            "query": q,
                            "resolved_label": f"Ward {w['ward_number']} — {w['ward_name']}",
                            "lon": None,
                            "lat": None,
                            "ward_number": int(w["ward_number"]),
                            "ward_name": str(w["ward_name"]),
                            "neighbourhood_name": None,
                            "area_code": None,
                            "message": f"Matched Ward {w['ward_number']} ({w['ward_name']}).",
                        }

            # 2. Direct Neighbourhood name match (exact or normalized substring)
            cur.execute(
                """
                SELECT tn.area_code, tn.area_name,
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
                        "lon": None,
                        "lat": None,
                        "ward_number": int(nb["ward_number"]) if nb.get("ward_number") is not None else None,
                        "ward_name": str(nb["ward_name"]) if nb.get("ward_name") else None,
                        "neighbourhood_name": str(nb["area_name"]),
                        "area_code": str(nb["area_code"]),
                        "message": f"Matched neighbourhood {nb['area_name']}.",
                    }

            # 3. Direct Ward name substring match
            cur.execute("SELECT ward_number, ward_name FROM toronto_wards ORDER BY ward_number")
            for w in cur.fetchall():
                w_norm = re.sub(r"[^a-z0-9]+", " ", str(w["ward_name"]).lower()).strip()
                if len(q_norm) >= 4 and (q_norm == w_norm or q_norm in w_norm):
                    return {
                        "matched": True,
                        "match_type": "ward",
                        "query": q,
                        "resolved_label": f"Ward {w['ward_number']} — {w['ward_name']}",
                        "lon": None,
                        "lat": None,
                        "ward_number": int(w["ward_number"]),
                        "ward_name": str(w["ward_name"]),
                        "neighbourhood_name": None,
                        "area_code": None,
                        "message": f"Matched Ward {w['ward_number']} ({w['ward_name']}).",
                    }

    # 4. Street address / Intersection / Canadian Postal Code lookup via Nominatim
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
                    label = str(cand.get("display_name") or q).split(", Toronto")[0].strip()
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
        "message": f"Could not find \"{q}\" inside City of Toronto boundaries. Try a Toronto street address, intersection, postal prefix (e.g. M5V), or neighbourhood name.",
    }
