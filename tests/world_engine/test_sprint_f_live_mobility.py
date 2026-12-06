"""Sprint F Tests — Real-Time TTC GTFS-RT, RESCU Traffic Cameras, Sync & Feasibility.

Verifies:
  1. Pure-Python GTFS-RT binary protobuf decoding (`decode_gtfsrt_vehicles` & `decode_gtfsrt_alerts`).
  2. `GET /v1/civic/ttc/live` returns clean structured payload (offline fallback safe).
  3. `GET /v1/civic/traffic-cameras` returns verified Toronto RESCU cameras in WGS84.
  4. `GET /v1/civic/site-dossier` includes `nearby_traffic_cameras` with distance_m.
  5. `GET /v1/civic/projects` includes `recent_activity` counts.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.live_transit import (
    _CACHE,
    decode_gtfsrt_alerts,
    decode_gtfsrt_vehicles,
    encode_test_gtfsrt_alerts,
    encode_test_gtfsrt_vehicles,
)

client = TestClient(app)


def test_gtfsrt_binary_protobuf_decoder_vehicles_and_alerts() -> None:
    veh_pb = encode_test_gtfsrt_vehicles(
        [
            {
                "vehicle_id": "TTC-8401",
                "label": "8401",
                "route_id": "32",
                "trip_id": "TRIP-32-AM",
                "lon": -79.3984,
                "lat": 43.7068,
                "bearing": 88.0,
                "speed_mps": 10.0,
                "current_status": 2,
            }
        ]
    )
    vehicles = decode_gtfsrt_vehicles(veh_pb)
    assert len(vehicles) == 1
    assert vehicles[0]["vehicle_id"] == "TTC-8401"
    assert vehicles[0]["route_id"] == "32"
    assert vehicles[0]["speed_kmh"] == 36.0
    assert abs(vehicles[0]["lon"] - (-79.3984)) < 1e-4
    assert abs(vehicles[0]["lat"] - 43.7068) < 1e-4

    alert_pb = encode_test_gtfsrt_alerts(
        [
            {
                "alert_id": "AL-LINE1",
                "routes": ["1", "32"],
                "effect_code": 3,
                "header": "Line 1 Yonge-University delays at Eglinton",
                "description": "Minor signal repairs northbound.",
            }
        ]
    )
    alerts = decode_gtfsrt_alerts(alert_pb)
    assert len(alerts) == 1
    assert alerts[0]["effect"] == "Delays"
    assert "Eglinton" in alerts[0]["header"]
    assert alerts[0]["routes"] == ["1", "32"]


def test_civic_ttc_live_endpoint_mocked_and_offline_resilient() -> None:
    veh_pb = encode_test_gtfsrt_vehicles(
        [{"vehicle_id": "V504", "label": "504", "route_id": "504", "lon": -79.3839, "lat": 43.6485}]
    )
    alert_pb = encode_test_gtfsrt_alerts(
        [{"alert_id": "A1", "routes": ["504"], "effect_code": 4, "header": "504 King detour"}]
    )

    class _Resp:
        def __init__(self, status_code: int, content: bytes) -> None:
            self.status_code = status_code
            self.content = content

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise RuntimeError("HTTP error")

    def _fake_get(url: str, **_kwargs):
        if "vehicles" in url:
            return _Resp(200, veh_pb)
        return _Resp(200, alert_pb)

    _CACHE["fetched_ts"] = 0.0
    with patch("world_engine.core.live_transit.httpx.get", side_effect=_fake_get):
        res = client.get("/v1/civic/ttc/live?force_refresh=true")
    assert res.status_code == 200
    body = res.json()
    assert body["live_status"] == "live"
    assert body["total_vehicles"] == 1
    assert body["total_alerts"] == 1
    assert body["vehicles"][0]["route_id"] == "504"

    # Reset cache & simulate offline error -> graceful fallback_unavailable
    _CACHE["fetched_ts"] = 0.0
    with patch("world_engine.core.live_transit.httpx.get", side_effect=RuntimeError("Offline")):
        offline = client.get("/v1/civic/ttc/live?force_refresh=true")
    assert offline.status_code == 200
    obody = offline.json()
    assert obody["live_status"] == "fallback_unavailable"
    assert obody["vehicles"] == []


def test_traffic_cameras_and_dossier_nearby_cameras() -> None:
    cams_resp = client.get("/v1/civic/traffic-cameras")
    assert cams_resp.status_code == 200
    cams = cams_resp.json()
    assert cams["total"] >= 15
    assert len(cams["rows"]) >= 15
    for cam in cams["rows"][:10]:
        assert -79.70 <= cam["lon"] <= -79.05
        assert 43.55 <= cam["lat"] <= 43.90
        assert cam["image_url"].startswith("https://opendata.toronto.ca/transportation/tmc/rescucameraimages/")

    dossier_resp = client.get("/v1/civic/site-dossier", params={"lon": -79.3984, "lat": 43.7068})
    assert dossier_resp.status_code == 200
    dossier = dossier_resp.json()
    assert "nearby_traffic_cameras" in dossier
    assert len(dossier["nearby_traffic_cameras"]) >= 1
    assert dossier["nearby_traffic_cameras"][0]["distance_m"] < 500.0


def test_projects_include_recent_activity_counts() -> None:
    created = client.post(
        "/v1/civic/projects",
        json={"name": "Sprint F Activity Test", "ward_focus": "Toronto-St. Paul's"},
    ).json()
    pid = created["project_id"]
    try:
        client.post(
            f"/v1/civic/projects/{pid}/items",
            json={
                "item_type": "site",
                "label": "Yonge & Eglinton Corner",
                "lon": -79.3984,
                "lat": 43.7068,
            },
        )
        proj = client.get(f"/v1/civic/projects/{pid}").json()
        assert "recent_activity" in proj
        assert proj["recent_activity"]["active_permits_nearby"] >= 1
    finally:
        client.delete(f"/v1/civic/projects/{pid}")
