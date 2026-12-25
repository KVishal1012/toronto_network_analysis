"""Serverless-Safe City of Toronto Live Road Restrictions v3 Adapter.

Zero duckdb/shapely/pyproj dependencies so it runs inside both Vercel Python
Serverless Functions and the full local FastAPI workbench.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx

from world_engine.config import DATA_DIR

LIVE_RESTRICTIONS_URL = "https://secure.toronto.ca/opendata/cart/road_restrictions/v3?format=json"
_CACHE_TTL_S = 300.0
_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_TABLEDATA_OPTION_RE = re.compile(r'"Option"\s*:\s*"([^"]+)"')
_INVALID_SOURCE_VALUES = {"", "false", "true", "null", "none", "n/a", "unknown"}


def _clean_source_field(raw: str | None) -> str:
    if not raw:
        return "City of Toronto"
    text = str(raw).strip()
    if text.startswith("{"):
        m = _TABLEDATA_OPTION_RE.search(text)
        if m:
            text = m.group(1).strip()
        else:
            text = re.sub(r'[{}\[\]"]+', "", text).replace("tabledata:", "").replace("Option:", "").strip()
    if text.lower() in _INVALID_SOURCE_VALUES:
        return "City of Toronto"
    return text


def _classify_road_source(source: str | None, work_event_type: str | None = None) -> str:
    combined = f"{source or ''} {work_event_type or ''}".lower()
    if any(k in combined for k in ("ttc", "toronto transit", "metrolinx", "subway", "lrt", "streetcar")):
        return "TTC & Transit"
    if any(k in combined for k in ("water", "watermain", "sewer", "drain")):
        return "Toronto Water & Sewer"
    if any(k in combined for k in ("hydro", "street lighting", "electrical")):
        return "Toronto Hydro & Power"
    if any(k in combined for k in ("gas", "enbridge", "telecom", "utility")):
        return "Gas & Telecom Utilities"
    if any(
        k in combined
        for k in (
            "crane", "hoisting", "concrete", "cherry picker", "scaffold",
            "trailer", "storage of materials", "construction staging", "developer",
        )
    ):
        return "Private Construction & Cranes"
    if any(
        k in combined
        for k in (
            "transportation services", "road resurfacing", "road reconstruction",
            "sidewalk", "bridge", "streetscape", "city planning", "city of toronto",
        )
    ):
        return "City Road & Streetscape"
    if any(k in combined for k in ("police", "fire", "emergency")):
        return "Police & Emergency"
    return "Other / General"


def _format_closures_from_features(features: list[dict[str, Any]], receipt: dict[str, Any]) -> dict[str, Any]:
    impact_counts = {"High": 0, "Medium": 0, "Low": 0}
    category_counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []

    for feat in features:
        props = feat.get("properties") or {}
        rid = str(feat.get("id") or props.get("ID") or props.get("id") or "").strip()
        geom = feat.get("geometry") or {}
        if not rid:
            continue

        lon: float | None = None
        lat: float | None = None
        coords = geom.get("coordinates")
        if geom.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
            lon, lat = float(coords[0]), float(coords[1])
        elif geom.get("type") == "LineString" and isinstance(coords, list) and coords:
            mid = coords[len(coords) // 2]
            if len(mid) >= 2:
                lon, lat = float(mid[0]), float(mid[1])
        if lon is None or lat is None:
            try:
                lon = float(props.get("Longitude") or props.get("longitude"))
                lat = float(props.get("Latitude") or props.get("latitude"))
            except (TypeError, ValueError):
                continue

        max_imp = str(props.get("MaxImpact") or props.get("maxImpact") or "Low").strip()
        imp_norm = max_imp.capitalize() if max_imp.capitalize() in impact_counts else "Low"
        impact_counts[imp_norm] += 1

        raw_evt = str(props.get("WorkEventType") or props.get("workEventType") or "")
        clean_src = _clean_source_field(props.get("Source") or props.get("source") or raw_evt)
        clean_evt = _clean_source_field(raw_evt or props.get("Source"))
        cat = _classify_road_source(clean_src, clean_evt)
        category_counts[cat] = category_counts.get(cat, 0) + 1

        items.append(
            {
                "row": {
                    "id": rid,
                    "road": str(props.get("Road") or props.get("road") or "Unknown road").strip(),
                    "name": str(props.get("Name") or props.get("name") or rid).strip(),
                    "source": clean_src,
                    "source_category": cat,
                    "work_event_type": clean_evt,
                    "max_impact": imp_norm,
                    "lon": round(lon, 6),
                    "lat": round(lat, 6),
                }
            }
        )

    return {
        "total": len(items),
        "impact_counts": impact_counts,
        "category_counts": category_counts,
        "items": items,
        "receipt": receipt,
    }


def _fetch_live_closures() -> dict[str, Any] | None:
    try:
        resp = httpx.get(
            LIVE_RESTRICTIONS_URL,
            timeout=6.0,
            follow_redirects=True,
            headers={"User-Agent": "ASTER-Civic/1.0 (+official-open-data)"},
        )
        resp.raise_for_status()
        raw_bytes = resp.content
        digest = hashlib.sha256(raw_bytes).hexdigest()
        data = resp.json()
        now_iso = datetime.now(timezone.utc).isoformat()

        raw_list = data.get("Closure") if isinstance(data, dict) else (data if isinstance(data, list) else [])
        features: list[dict[str, Any]] = []
        if isinstance(data, dict) and data.get("type") == "FeatureCollection":
            features = data.get("features") or []
        elif isinstance(raw_list, list):
            for c in raw_list:
                if not isinstance(c, dict):
                    continue
                rid = str(c.get("id") or c.get("Id") or c.get("ID") or "").strip()
                try:
                    lon = float(c.get("longitude") or c.get("Longitude"))
                    lat = float(c.get("latitude") or c.get("Latitude"))
                except (TypeError, ValueError):
                    continue
                features.append(
                    {
                        "type": "Feature",
                        "id": rid,
                        "geometry": {"type": "Point", "coordinates": [lon, lat]},
                        "properties": c,
                    }
                )
        if not features:
            return None
        return _format_closures_from_features(
            features,
            {
                "name": "Road Restrictions",
                "status": "live",
                "sha256": digest,
                "retrieved_at": now_iso,
                "source_url": LIVE_RESTRICTIONS_URL,
            },
        )
    except Exception:
        return None


def _load_local_snapshot() -> dict[str, Any]:
    latest_path = DATA_DIR / "roads" / "latest.json"
    if latest_path.exists():
        bundle = json.loads(latest_path.read_text(encoding="utf-8"))
        return _format_closures_from_features(bundle.get("features", []), bundle.get("receipt", {}))

    xml_path = DATA_DIR / "roads-source.xml"
    if xml_path.exists():
        payload = xml_path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        root = ET.fromstring(payload)
        features = []
        for item in root:
            row = {e.tag: (e.text or "") for e in item}
            rid = row.pop("Id", "")
            if not rid:
                continue
            try:
                lon = float(row.get("Longitude", ""))
                lat = float(row.get("Latitude", ""))
            except ValueError:
                continue
            features.append(
                {
                    "type": "Feature",
                    "id": rid,
                    "geometry": {"type": "Point", "coordinates": [lon, lat]},
                    "properties": {**row, "ID": rid},
                }
            )
        return _format_closures_from_features(
            features,
            {
                "name": "Road Restrictions",
                "status": "snapshot",
                "sha256": digest,
                "retrieved_at": None,
                "source_url": "https://secure.toronto.ca/opendata/cart/road_restrictions/v3?format=xml&stream=n",
            },
        )

    return {
        "total": 0,
        "impact_counts": {"High": 0, "Medium": 0, "Low": 0},
        "category_counts": {},
        "items": [],
        "receipt": {"name": "Road Restrictions", "status": "unavailable", "sha256": "", "retrieved_at": None},
    }


def load_citywide_road_restrictions_cached(*, force_refresh: bool = False) -> dict[str, Any]:
    """Return citywide Road Restrictions with 5-minute live cache and local snapshot fallback."""
    now = time.monotonic()
    if not force_refresh and _CACHE["data"] is not None and (now - _CACHE["ts"]) < _CACHE_TTL_S:
        return _CACHE["data"]

    local_snap = _load_local_snapshot()
    if local_snap.get("items") and not force_refresh:
        _CACHE["ts"] = now
        _CACHE["data"] = local_snap
        return local_snap

    live = _fetch_live_closures()
    result = live if live and live.get("items") else local_snap
    _CACHE["ts"] = now
    _CACHE["data"] = result
    return result
