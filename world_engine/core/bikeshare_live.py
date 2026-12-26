"""Live Bike Share Toronto GBFS v1 Adapter.

Fetches official real-time station metadata (1h TTL) and dock/bike availability
(60s TTL) from Bike Share Toronto's public GBFS feed:
  - https://tor.publicbikesystem.net/ube/gbfs/v1/en/station_information.json
  - https://tor.publicbikesystem.net/ube/gbfs/v1/en/station_status.json

Includes graceful stale-cache fallback if upstream times out or offline.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import httpx

GBFS_INFO_URL = "https://tor.publicbikesystem.net/ube/gbfs/v1/en/station_information.json"
GBFS_STATUS_URL = "https://tor.publicbikesystem.net/ube/gbfs/v1/en/station_status.json"

_INFO_TTL_SEC = 3600.0
_STATUS_TTL_SEC = 60.0

_STATE: dict[str, Any] = {
    "info_ts": 0.0,
    "info_by_id": {},
    "status_ts": 0.0,
    "fetched_at": None,
    "source_status": "unavailable",
    "status_message": "",
    "payload": None,
}


def _fetch_json(url: str, timeout_s: float = 8.0) -> dict[str, Any]:
    resp = httpx.get(url, timeout=timeout_s, follow_redirects=True)
    resp.raise_for_status()
    return resp.json()


def get_live_bikeshare_feed(*, force_refresh: bool = False, limit: int = 1200) -> dict[str, Any]:
    """Return live Bike Share Toronto summary & station points with stale-cache fallback."""
    now = time.monotonic()
    has_cached = _STATE["payload"] is not None
    status_fresh = has_cached and (now - _STATE["status_ts"] < _STATUS_TTL_SEC)

    if status_fresh and not force_refresh:
        cached = dict(_STATE["payload"])
        cached["source_status"] = "cached"
        cached["stations"] = cached["stations"][:limit]
        return cached

    try:
        info_stale = not _STATE["info_by_id"] or (now - _STATE["info_ts"] >= _INFO_TTL_SEC)
        if info_stale or force_refresh:
            info_json = _fetch_json(GBFS_INFO_URL)
            info_list = (info_json.get("data") or {}).get("stations") or []
            _STATE["info_by_id"] = {
                str(s["station_id"]): {
                    "station_id": str(s["station_id"]),
                    "name": str(s.get("name") or f"Station {s['station_id']}"),
                    "lat": float(s["lat"]),
                    "lon": float(s["lon"]),
                    "capacity": int(s.get("capacity") or 0),
                }
                for s in info_list
                if s.get("station_id") is not None and s.get("lat") is not None and s.get("lon") is not None
            }
            _STATE["info_ts"] = now

        status_json = _fetch_json(GBFS_STATUS_URL)
        status_list = (status_json.get("data") or {}).get("stations") or []

        stations: list[dict[str, Any]] = []
        total_bikes = 0
        total_ebikes = 0
        total_mechanical = 0
        total_docks = 0
        empty_stations = 0
        full_stations = 0

        for st in status_list:
            sid = str(st.get("station_id") or "")
            meta = _STATE["info_by_id"].get(sid)
            if not meta:
                continue
            bikes = int(st.get("num_bikes_available") or 0)
            bike_types = st.get("num_bikes_available_types") or {}
            ebikes_raw = bike_types.get("ebike") if isinstance(bike_types, dict) else None
            if ebikes_raw is None:
                ebikes_raw = st.get("num_ebikes_available")
            ebikes = int(ebikes_raw or 0)
            mech_raw = bike_types.get("mechanical") if isinstance(bike_types, dict) else None
            mech = int(mech_raw) if mech_raw is not None else max(0, bikes - ebikes)
            docks = int(st.get("num_docks_available") or 0)
            renting = bool(st.get("is_renting", 1))
            if renting and bikes == 0:
                empty_stations += 1
            if renting and docks == 0:
                full_stations += 1
            total_bikes += bikes
            total_ebikes += ebikes
            total_mechanical += mech
            total_docks += docks
            stations.append(
                {
                    "station_id": sid,
                    "name": meta["name"],
                    "lat": meta["lat"],
                    "lon": meta["lon"],
                    "capacity": meta["capacity"],
                    "bikes_available": bikes,
                    "ebikes_available": ebikes,
                    "mechanical_available": mech,
                    "docks_available": docks,
                    "is_renting": renting,
                }
            )

        stations.sort(key=lambda s: s["bikes_available"], reverse=True)
        fetched_at = datetime.now(timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "source_url": GBFS_STATUS_URL,
            "source_status": "live",
            "status_message": f"{len(stations)} stations reporting live",
            "fetched_at": fetched_at,
            "summary": {
                "stations_total": len(stations),
                "bikes_available": total_bikes,
                "ebikes_available": total_ebikes,
                "mechanical_available": total_mechanical,
                "docks_available": total_docks,
                "empty_stations": empty_stations,
                "full_stations": full_stations,
                "utilization_pct": round((total_bikes / (total_bikes + total_docks)) * 100.0, 1)
                if (total_bikes + total_docks) > 0
                else 0.0,
            },
            "stations": stations,
        }
        _STATE["payload"] = payload
        _STATE["status_ts"] = now
        _STATE["fetched_at"] = fetched_at
        _STATE["source_status"] = "live"
        _STATE["status_message"] = payload["status_message"]

        out = dict(payload)
        out["stations"] = payload["stations"][:limit]
        return out
    except Exception as exc:  # noqa: BLE001
        if _STATE["payload"] is not None:
            stale = dict(_STATE["payload"])
            stale["source_status"] = "cached"
            stale["status_message"] = f"Upstream unavailable; serving cached snapshot ({exc})"
            stale["stations"] = stale["stations"][:limit]
            return stale
        return {
            "source_url": GBFS_STATUS_URL,
            "source_status": "unavailable",
            "status_message": f"Bike Share GBFS unavailable: {exc}",
            "fetched_at": None,
            "summary": {
                "stations_total": 0,
                "bikes_available": 0,
                "ebikes_available": 0,
                "mechanical_available": 0,
                "docks_available": 0,
                "empty_stations": 0,
                "full_stations": 0,
                "utilization_pct": 0.0,
            },
            "stations": [],
        }
