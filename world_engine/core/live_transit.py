"""Real-Time TTC GTFS-Realtime (GTFS-RT) Surface Vehicles & Service Alerts Adapter.

Fetches official TTC Bustime Protocol Buffer feeds:
  - Vehicle Positions: https://bustime.ttc.ca/gtfsrt/vehicles
  - Service Alerts:    https://bustime.ttc.ca/gtfsrt/alerts

Zero external protobuf dependency: includes a deterministic wire-format binary
decoder (and test encoder helpers) for standard GTFS-RT v2.0 FeedMessage payloads.
Includes a 20-second in-memory cache and explicit fallback reporting when offline.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import struct
import time
from datetime import datetime, timezone
from typing import Any

import httpx

TTC_VEHICLES_URL = "https://bustime.ttc.ca/gtfsrt/vehicles"
TTC_ALERTS_URL = "https://bustime.ttc.ca/gtfsrt/alerts"

TORONTO_WEST = -79.70
TORONTO_EAST = -79.05
TORONTO_SOUTH = 43.55
TORONTO_NORTH = 43.90

VEHICLE_STOP_STATUS = {
    0: "Incoming",
    1: "Stopped at Stop",
    2: "In Transit",
}

ALERT_EFFECT_LABELS = {
    1: "No Service",
    2: "Reduced Service",
    3: "Delays",
    4: "Detour",
    5: "Additional Service",
    6: "Modified Service",
    7: "Other Effect",
    8: "Unknown Effect",
    9: "Stop Moved",
    10: "No Effect",
    11: "Accessibility Issue",
}

_CACHE: dict[str, Any] = {
    "fetched_ts": 0.0,
    "fetched_at": None,
    "live_status": "fallback_unavailable",
    "status_message": "",
    "vehicles": [],
    "alerts": [],
}
_CACHE_TTL_SEC = 20.0


# ---------------------------------------------------------------------------
# Zero-Dependency Protobuf Wire Decoder / Encoder Helpers
# ---------------------------------------------------------------------------


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    shift = 0
    val = 0
    n = len(buf)
    while pos < n:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated protobuf varint")


def _iter_fields(buf: bytes) -> list[tuple[int, int, Any]]:
    pos = 0
    n = len(buf)
    fields: list[tuple[int, int, Any]] = []
    while pos < n:
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if wire_type == 0:
            val, pos = _read_varint(buf, pos)
            fields.append((field_num, wire_type, val))
        elif wire_type == 1:
            if pos + 8 > n:
                break
            raw = buf[pos : pos + 8]
            pos += 8
            fields.append((field_num, wire_type, raw))
        elif wire_type == 2:
            length, pos = _read_varint(buf, pos)
            if pos + length > n:
                break
            raw = buf[pos : pos + length]
            pos += length
            fields.append((field_num, wire_type, raw))
        elif wire_type == 5:
            if pos + 4 > n:
                break
            raw = buf[pos : pos + 4]
            pos += 4
            fields.append((field_num, wire_type, raw))
        else:
            break
    return fields


def _decode_str(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").strip()


def _decode_f32(raw: bytes) -> float:
    return float(struct.unpack("<f", raw)[0])


def _extract_translated_text(buf: bytes) -> str:
    texts: list[str] = []
    for fnum, wtype, val in _iter_fields(buf):
        if fnum == 1 and wtype == 2:
            for tfnum, twtype, tval in _iter_fields(val):
                if tfnum == 1 and twtype == 2:
                    s = _decode_str(tval)
                    if s:
                        texts.append(s)
                        break
    return " ".join(texts).strip()


def decode_gtfsrt_vehicles(payload: bytes) -> list[dict[str, Any]]:
    """Decode binary GTFS-RT VehiclePositions FeedMessage into structured Toronto rows."""
    vehicles: list[dict[str, Any]] = []
    for fnum, wtype, val in _iter_fields(payload):
        if fnum != 2 or wtype != 2:
            continue
        entity_id = ""
        vp_bytes: bytes | None = None
        for efnum, ewtype, eval_raw in _iter_fields(val):
            if efnum == 1 and ewtype == 2:
                entity_id = _decode_str(eval_raw)
            elif efnum == 4 and ewtype == 2:
                vp_bytes = eval_raw
        if not vp_bytes:
            continue

        trip_id = ""
        route_id = ""
        vehicle_id = entity_id
        vehicle_label = ""
        lat: float | None = None
        lon: float | None = None
        bearing: float | None = None
        speed_mps: float | None = None
        current_status = 2
        ts_val: int | None = None

        for vfnum, vwtype, vval in _iter_fields(vp_bytes):
            if vfnum == 1 and vwtype == 2:
                for tfnum, twtype, tval in _iter_fields(vval):
                    if tfnum == 1 and twtype == 2:
                        trip_id = _decode_str(tval)
                    elif tfnum == 5 and twtype == 2:
                        route_id = _decode_str(tval)
            elif vfnum == 2 and vwtype == 2:
                for pfnum, pwtype, pval in _iter_fields(vval):
                    if pfnum == 1 and pwtype == 5:
                        lat = _decode_f32(pval)
                    elif pfnum == 2 and pwtype == 5:
                        lon = _decode_f32(pval)
                    elif pfnum == 3 and pwtype == 5:
                        bearing = _decode_f32(pval)
                    elif pfnum == 5 and pwtype == 5:
                        speed_mps = _decode_f32(pval)
            elif vfnum == 4 and vwtype == 0:
                current_status = int(vval)
            elif vfnum == 5 and vwtype == 0:
                ts_val = int(vval)
            elif vfnum == 8 and vwtype == 2:
                for dvfnum, dvwtype, dvval in _iter_fields(vval):
                    if dvfnum == 1 and dvwtype == 2:
                        vehicle_id = _decode_str(dvval) or vehicle_id
                    elif dvfnum == 2 and dvwtype == 2:
                        vehicle_label = _decode_str(dvval)

        if lat is None or lon is None:
            continue
        if not (TORONTO_WEST <= lon <= TORONTO_EAST and TORONTO_SOUTH <= lat <= TORONTO_NORTH):
            continue

        speed_kmh = round(speed_mps * 3.6, 1) if speed_mps is not None and speed_mps >= 0 else None
        vehicles.append(
            {
                "vehicle_id": vehicle_id or entity_id or "ttc",
                "label": vehicle_label or vehicle_id or "TTC Vehicle",
                "route_id": route_id or "TTC",
                "trip_id": trip_id or None,
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "bearing": round(bearing, 1) if bearing is not None else 0.0,
                "speed_kmh": speed_kmh,
                "status": VEHICLE_STOP_STATUS.get(current_status, "In Transit"),
                "timestamp": ts_val,
            }
        )
    return vehicles


def decode_gtfsrt_alerts(payload: bytes) -> list[dict[str, Any]]:
    """Decode binary GTFS-RT ServiceAlerts FeedMessage into plain-English alert rows."""
    alerts: list[dict[str, Any]] = []
    for fnum, wtype, val in _iter_fields(payload):
        if fnum != 2 or wtype != 2:
            continue
        entity_id = ""
        alert_bytes: bytes | None = None
        for efnum, ewtype, eval_raw in _iter_fields(val):
            if efnum == 1 and ewtype == 2:
                entity_id = _decode_str(eval_raw)
            elif efnum == 5 and ewtype == 2:
                alert_bytes = eval_raw
        if not alert_bytes:
            continue

        routes: set[str] = set()
        stops: set[str] = set()
        effect = 8
        header = ""
        description = ""

        for afnum, awtype, aval in _iter_fields(alert_bytes):
            if afnum == 5 and awtype == 2:
                for ifnum, iwtype, ival in _iter_fields(aval):
                    if ifnum == 5 and iwtype == 2:
                        r = _decode_str(ival)
                        if r:
                            routes.add(r)
                    elif ifnum == 7 and iwtype == 2:
                        s = _decode_str(ival)
                        if s:
                            stops.add(s)
            elif afnum == 7 and awtype == 0:
                effect = int(aval)
            elif afnum == 10 and awtype == 2:
                header = _extract_translated_text(aval)
            elif afnum == 11 and awtype == 2:
                description = _extract_translated_text(aval)

        if not header and not description:
            continue

        alerts.append(
            {
                "alert_id": entity_id or f"alert-{len(alerts) + 1}",
                "effect": ALERT_EFFECT_LABELS.get(effect, "Service Advisory"),
                "routes": sorted(routes),
                "stop_count": len(stops),
                "header": header or "TTC Service Alert",
                "description": description or header,
            }
        )
    return alerts


# ---------------------------------------------------------------------------
# Deterministic Test Encoding Helpers (used by unit tests)
# ---------------------------------------------------------------------------


def _pb_varint(value: int) -> bytes:
    out = bytearray()
    v = value
    while v > 0x7F:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v & 0x7F)
    return bytes(out)


def _pb_bytes(field_num: int, data: bytes) -> bytes:
    return _pb_varint((field_num << 3) | 2) + _pb_varint(len(data)) + data


def _pb_str(field_num: int, text: str) -> bytes:
    return _pb_bytes(field_num, text.encode("utf-8"))


def _pb_f32(field_num: int, value: float) -> bytes:
    return _pb_varint((field_num << 3) | 5) + struct.pack("<f", value)


def _pb_uvarint(field_num: int, value: int) -> bytes:
    return _pb_varint((field_num << 3) | 0) + _pb_varint(value)


def encode_test_gtfsrt_vehicles(rows: list[dict[str, Any]]) -> bytes:
    """Build a valid binary GTFS-RT VehiclePositions payload for deterministic tests."""
    entities: list[bytes] = [_pb_bytes(1, _pb_str(1, "2.0"))]
    for idx, r in enumerate(rows):
        trip = _pb_str(1, str(r.get("trip_id") or f"T{idx}")) + _pb_str(5, str(r.get("route_id") or "32"))
        pos = (
            _pb_f32(1, float(r["lat"]))
            + _pb_f32(2, float(r["lon"]))
            + _pb_f32(3, float(r.get("bearing", 90.0)))
            + _pb_f32(5, float(r.get("speed_mps", 8.5)))
        )
        veh = _pb_str(1, str(r.get("vehicle_id") or f"V{idx}")) + _pb_str(2, str(r.get("label") or f"Bus {idx}"))
        vp = (
            _pb_bytes(1, trip)
            + _pb_bytes(2, pos)
            + _pb_uvarint(4, int(r.get("current_status", 2)))
            + _pb_bytes(8, veh)
        )
        entities.append(_pb_bytes(2, _pb_str(1, str(r.get("vehicle_id") or f"E{idx}")) + _pb_bytes(4, vp)))
    return b"".join(entities)


def encode_test_gtfsrt_alerts(rows: list[dict[str, Any]]) -> bytes:
    """Build a valid binary GTFS-RT ServiceAlerts payload for deterministic tests."""
    entities: list[bytes] = [_pb_bytes(1, _pb_str(1, "2.0"))]
    for idx, r in enumerate(rows):
        parts: list[bytes] = []
        for route in r.get("routes", []):
            parts.append(_pb_bytes(5, _pb_str(5, str(route))))
        parts.append(_pb_uvarint(7, int(r.get("effect_code", 3))))
        parts.append(_pb_bytes(10, _pb_bytes(1, _pb_str(1, str(r.get("header") or "")))))
        parts.append(_pb_bytes(11, _pb_bytes(1, _pb_str(1, str(r.get("description") or "")))))
        entities.append(_pb_bytes(2, _pb_str(1, str(r.get("alert_id") or f"A{idx}")) + _pb_bytes(5, b"".join(parts))))
    return b"".join(entities)


# ---------------------------------------------------------------------------
# Live Feed Fetcher with 20s TTL Cache & Honest Offline Fallback
# ---------------------------------------------------------------------------


def get_live_ttc_feed(
    *,
    route_id: str | None = None,
    west: float | None = None,
    south: float | None = None,
    east: float | None = None,
    north: float | None = None,
    force_refresh: bool = False,
    timeout_s: float = 6.0,
) -> dict[str, Any]:
    """Return live TTC surface vehicles & alerts from official Bustime GTFS-RT feeds."""
    now = time.monotonic()
    if force_refresh or (now - float(_CACHE["fetched_ts"])) > _CACHE_TTL_SEC:
        try:
            v_resp = httpx.get(TTC_VEHICLES_URL, timeout=timeout_s, follow_redirects=True)
            v_resp.raise_for_status()
            vehicles = decode_gtfsrt_vehicles(v_resp.content)

            alerts: list[dict[str, Any]] = []
            try:
                a_resp = httpx.get(TTC_ALERTS_URL, timeout=timeout_s, follow_redirects=True)
                if a_resp.status_code == 200:
                    alerts = decode_gtfsrt_alerts(a_resp.content)
            except Exception:
                pass

            _CACHE["fetched_ts"] = now
            _CACHE["fetched_at"] = datetime.now(timezone.utc).isoformat()
            _CACHE["live_status"] = "live"
            _CACHE["status_message"] = (
                f"Streaming {len(vehicles)} live TTC surface vehicles & {len(alerts)} active alerts."
            )
            _CACHE["vehicles"] = vehicles
            _CACHE["alerts"] = alerts
        except Exception as exc:  # noqa: BLE001
            _CACHE["fetched_ts"] = now
            _CACHE["fetched_at"] = datetime.now(timezone.utc).isoformat()
            _CACHE["live_status"] = "fallback_unavailable"
            _CACHE["status_message"] = f"Live TTC GTFS-RT feed currently unreachable ({exc})."
            _CACHE["vehicles"] = []
            _CACHE["alerts"] = []

    all_vehicles: list[dict[str, Any]] = list(_CACHE["vehicles"])
    all_alerts: list[dict[str, Any]] = list(_CACHE["alerts"])
    route_norm = route_id.strip().lower() if route_id and route_id.strip() else None
    has_bbox = None not in (west, south, east, north)

    filtered: list[dict[str, Any]] = []
    for v in all_vehicles:
        if route_norm and str(v["route_id"]).lower() != route_norm:
            continue
        if has_bbox and not (
            float(west) <= v["lon"] <= float(east) and float(south) <= v["lat"] <= float(north)  # type: ignore[arg-type]
        ):
            continue
        filtered.append(v)

    features = [
        {
            "type": "Feature",
            "id": v["vehicle_id"],
            "geometry": {"type": "Point", "coordinates": [v["lon"], v["lat"]]},
            "properties": v,
        }
        for v in filtered[:600]
    ]

    route_counts: dict[str, int] = {}
    for v in all_vehicles:
        rid = str(v["route_id"])
        route_counts[rid] = route_counts.get(rid, 0) + 1
    top_routes = [
        {"route_id": rid, "count": cnt}
        for rid, cnt in sorted(route_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:30]
    ]

    return {
        "live_status": _CACHE["live_status"],
        "status_message": _CACHE["status_message"],
        "fetched_at": _CACHE["fetched_at"],
        "total_vehicles": len(all_vehicles),
        "returned_vehicles": len(filtered[:600]),
        "total_alerts": len(all_alerts),
        "top_routes": top_routes,
        "alerts": all_alerts[:30],
        "vehicles": filtered[:250],
        "features": {
            "type": "FeatureCollection",
            "returned": len(features),
            "features": features,
        },
        "source_urls": {
            "vehicles": TTC_VEHICLES_URL,
            "alerts": TTC_ALERTS_URL,
        },
    }
