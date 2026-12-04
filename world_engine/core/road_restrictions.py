"""Live / Archived Toronto Road Restrictions v3 Adapter for Yonge-Eglinton Pilot.

Reads verified local City of Toronto Road Restrictions snapshots (`data/roads/latest.json`
or fallback `data/roads-source.xml`), filters to Yonge-Eglinton pilot bounds, cleans
City XML JSON-fragment strings, maps impact severity to deterministic road capacity
penalties, and matches closures to PostGIS `network_edges` in `EPSG:2952`.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from typing import Any

from shapely.geometry import shape

from world_engine.config import DATA_DIR, DEFAULT_SNAPSHOT_ID, YONGE_EGLINTON_PILOT
from world_engine.db import get_connection

IMPACT_PENALTIES: dict[str, float] = {
    "HIGH": 0.65,
    "MEDIUM": 0.40,
    "LOW": 0.15,
}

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


def classify_road_source(source: str | None, work_event_type: str | None = None) -> str:
    """Group noisy City XML source/work-event strings into 8 clean civic categories."""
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
            "crane",
            "hoisting",
            "concrete",
            "cherry picker",
            "scaffold",
            "trailer",
            "storage of materials",
            "construction staging",
            "developer",
        )
    ):
        return "Private Construction & Cranes"
    if any(
        k in combined
        for k in (
            "transportation services",
            "road resurfacing",
            "road reconstruction",
            "road recontruction",
            "sidewalk",
            "bridge",
            "streetscape",
            "city planning",
            "city of toronto",
            "waterfront toronto",
            "community housing",
        )
    ):
        return "City Road & Streetscape"
    if any(k in combined for k in ("police", "fire", "emergency")):
        return "Police & Emergency"
    return "Other / General"


def _capacity_penalty(max_impact: str | None) -> float:
    key = str(max_impact or "").strip().upper()
    return IMPACT_PENALTIES.get(key, 0.10)


def _format_schedule(props: dict[str, Any]) -> str:
    ev = str(props.get("ScheduleEveryday") or "").strip()
    if ev:
        return f"Daily {ev}"
    mon = str(props.get("ScheduleMonday") or "").strip()
    sat = str(props.get("ScheduleSaturday") or "").strip()
    parts: list[str] = []
    if mon:
        parts.append(f"Weekdays {mon}")
    if sat:
        parts.append(f"Sat {sat}")
    if parts:
        return "; ".join(parts)
    wp = str(props.get("WorkPeriod") or "").strip()
    return wp or "Check City schedule"


def _parse_xml_fallback() -> dict[str, Any]:
    xml_path = DATA_DIR / "roads-source.xml"
    if not xml_path.exists():
        return {
            "type": "FeatureCollection",
            "features": [],
            "receipt": {
                "name": "Road Restrictions",
                "status": "unavailable",
                "sha256": "",
                "retrieved_at": None,
                "url": "https://secure.toronto.ca/opendata/cart/road_restrictions/v3?format=xml&stream=n",
                "limitation": "No local road restriction snapshot found under data/roads/.",
            },
        }
    payload = xml_path.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    root = ET.fromstring(payload)
    features: list[dict[str, Any]] = []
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
        geom: dict[str, Any] = {"type": "Point", "coordinates": [lon, lat]}
        try:
            coords = json.loads("[" + row.get("GeoPolyline", "") + "]")
            if len(coords) >= 2 and shape({"type": "LineString", "coordinates": coords}).is_valid:
                geom = {"type": "LineString", "coordinates": coords}
        except Exception:
            pass
        features.append({"type": "Feature", "id": rid, "geometry": geom, "properties": {**row, "ID": rid}})
    return {
        "type": "FeatureCollection",
        "features": features,
        "receipt": {
            "name": "Road Restrictions",
            "status": "available",
            "sha256": digest,
            "retrieved_at": None,
            "url": "https://secure.toronto.ca/opendata/cart/road_restrictions/v3?format=xml&stream=n",
            "limitation": "City-reported restrictions (XML fallback). Date window is not proof a closure is active now.",
        },
    }


def _intersects_pilot(feature: dict[str, Any]) -> bool:
    props = feature.get("properties", {})
    try:
        lon = float(props.get("Longitude"))
        lat = float(props.get("Latitude"))
        if (
            YONGE_EGLINTON_PILOT.west <= lon <= YONGE_EGLINTON_PILOT.east
            and YONGE_EGLINTON_PILOT.south <= lat <= YONGE_EGLINTON_PILOT.north
        ):
            return True
    except (TypeError, ValueError):
        pass

    geom = feature.get("geometry") or {}
    coords = geom.get("coordinates")
    if geom.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return (
            YONGE_EGLINTON_PILOT.west <= float(coords[0]) <= YONGE_EGLINTON_PILOT.east
            and YONGE_EGLINTON_PILOT.south <= float(coords[1]) <= YONGE_EGLINTON_PILOT.north
        )
    if geom.get("type") == "LineString" and isinstance(coords, list):
        for pt in coords:
            if (
                len(pt) >= 2
                and YONGE_EGLINTON_PILOT.west <= float(pt[0]) <= YONGE_EGLINTON_PILOT.east
                and YONGE_EGLINTON_PILOT.south <= float(pt[1]) <= YONGE_EGLINTON_PILOT.north
            ):
                return True
    return False


def load_pilot_road_restrictions(
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Load and clean Yonge-Eglinton road restrictions matched to PostGIS network_edges."""
    latest_path = DATA_DIR / "roads" / "latest.json"
    if latest_path.exists():
        bundle = json.loads(latest_path.read_text(encoding="utf-8"))
    else:
        bundle = _parse_xml_fallback()

    raw_receipt = bundle.get("receipt", {})
    pilot_raw = [f for f in bundle.get("features", []) if _intersects_pilot(f)]

    impact_counts = {"High": 0, "Medium": 0, "Low": 0}
    edge_penalties: dict[int, float] = {}
    cleaned_features: list[dict[str, Any]] = []

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            for feat in pilot_raw:
                props = feat.get("properties", {})
                rid = str(feat.get("id") or props.get("ID") or "").strip()
                geom = feat.get("geometry")
                if not rid or not geom:
                    continue

                max_imp = str(props.get("MaxImpact") or "Low").strip()
                curr_imp = str(props.get("CurrImpact") or max_imp).strip()
                imp_norm = max_imp.capitalize() if max_imp.capitalize() in impact_counts else "Low"
                impact_counts[imp_norm] += 1

                penalty = _capacity_penalty(max_imp)
                raw_work_evt = str(props.get("WorkEventType") or "")
                clean_source = _clean_source_field(props.get("Source") or raw_work_evt)
                clean_work_evt = _clean_source_field(raw_work_evt or props.get("Source"))

                # Match restriction geometry to PostGIS network_edges within 25.0m in EPSG:2952
                cur.execute(
                    """
                    SELECT edge_id
                    FROM network_edges
                    WHERE snapshot_id = %s
                      AND ST_DWithin(
                          geom_2952,
                          ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326), 2952),
                          25.0
                      )
                    ORDER BY edge_id
                    """,
                    (snapshot_id, json.dumps(geom)),
                )
                matched_edges = [int(r["edge_id"]) for r in cur.fetchall()]
                for eid in matched_edges:
                    edge_penalties[eid] = max(edge_penalties.get(eid, 0.0), penalty)

                cleaned_features.append(
                    {
                        "type": "Feature",
                        "id": rid,
                        "geometry": geom,
                        "properties": {
                            "id": rid,
                            "road": str(props.get("Road") or "Unknown road").strip(),
                            "name": str(props.get("Name") or rid).strip(),
                            "source": clean_source,
                            "work_event_type": clean_work_evt,
                            "raw_work_event_type": raw_work_evt,
                            "contractor": str(props.get("Contractor") or "Unspecified").strip(),
                            "max_impact": max_imp,
                            "curr_impact": curr_imp,
                            "directions_affected": str(props.get("DirectionsAffected") or "UNSPECIFIED").strip(),
                            "schedule": _format_schedule(props),
                            "description": str(props.get("Description") or "").strip(),
                            "capacity_penalty": penalty,
                            "matched_edge_ids": matched_edges,
                            "date_window": str(props.get("date_window") or "archived snapshot; check schedule"),
                        },
                    }
                )

    return {
        "type": "FeatureCollection",
        "snapshot_id": snapshot_id,
        "reality_tier": "TIER 1 · OBSERVED (ARCHIVED FEED)",
        "receipt": {
            "name": raw_receipt.get("name", "Road Restrictions"),
            "sha256": raw_receipt.get("sha256", ""),
            "retrieved_at": raw_receipt.get("retrieved_at"),
            "source_url": raw_receipt.get("url"),
            "limitation": (
                "City-reported Road Restrictions v3 XML snapshot. Archived date windows do not guarantee "
                "live passability without verifying daily work schedules."
            ),
        },
        "returned": len(cleaned_features),
        "impact_counts": impact_counts,
        "edge_capacity_penalties": edge_penalties,
        "features": cleaned_features,
    }
