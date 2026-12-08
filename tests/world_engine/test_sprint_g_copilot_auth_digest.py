"""Sprint G Tests — Grounded Civic Copilot, Change Digest, and Workspace Auth.

Verifies:
  1. `POST /v1/civic/ask` deterministic routing & PostGIS grounding across all 6 intents.
  2. `GET /v1/civic/digest` citywide change digest fields and counts.
  3. `GET /v1/civic/projects/{project_id}/digest` per-project spatial digest.
  4. Multi-user Workspace Auth (`/v1/auth/register`, `/login`, `/me`, `/logout`) +
     strict `private` vs `team` project isolation and PostGIS cleanup.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.workspace_auth import _hash_password, _verify_password, delete_user_by_email

client = TestClient(app)


def test_password_hashing_roundtrip() -> None:
    hashed = _hash_password("TorontoTwin!2026")
    assert hashed.startswith("pbkdf2_sha256$")
    assert _verify_password("TorontoTwin!2026", hashed)
    assert not _verify_password("wrong-password", hashed)


def test_civic_copilot_all_six_intents() -> None:
    # 1. Top neighbourhoods
    r1 = client.post("/v1/civic/ask", json={"question": "Which neighbourhoods lead in construction value?"})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["intent"] == "top_neighbourhoods"
    assert len(d1["citations"]) >= 3
    assert len(d1["records"]) >= 3
    assert d1["map_action"]["type"] == "choropleth"

    # 2. Compare sites
    r2 = client.post("/v1/civic/ask", json={"question": "Compare 2200 Yonge St and 100 Queen St W"})
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["intent"] == "compare_sites"
    assert len(d2["records"]) >= 2
    assert d2["map_action"]["type"] == "compare"

    # 3. Planning applications search
    r3 = client.post("/v1/civic/ask", json={"question": "Show under-review rezoning applications in Scarborough"})
    assert r3.status_code == 200, r3.text
    d3 = r3.json()
    assert d3["intent"] == "planning_search"
    assert d3["map_action"]["type"] == "filter_apps"

    # 4. Building permits search
    r4 = client.post("/v1/civic/ask", json={"question": "Show major excavation building permits"})
    assert r4.status_code == 200, r4.text
    d4 = r4.json()
    assert d4["intent"] == "permits_search"
    assert d4["map_action"]["type"] == "open_permits"

    # 5. Live TTC & road closures
    r5 = client.post("/v1/civic/ask", json={"question": "Show active TTC service alerts and high-impact road closures"})
    assert r5.status_code == 200, r5.text
    d5 = r5.json()
    assert d5["intent"] == "mobility_status"
    assert d5["map_action"]["type"] == "open_tab"
    assert d5["map_action"]["tab"] == "roads"

    # 6. Site lookup
    r6 = client.post("/v1/civic/ask", json={"question": "2200 Yonge St"})
    assert r6.status_code == 200, r6.text
    d6 = r6.json()
    assert d6["intent"] == "site_lookup"
    assert d6["map_action"]["type"] == "inspect_site"


def test_civic_change_digest_citywide_and_per_project() -> None:
    dig = client.get("/v1/civic/digest?days=30")
    assert dig.status_code == 200, dig.text
    body = dig.json()
    assert body["days"] == 30
    assert "apps_count" in body and body["apps_count"] >= 0
    assert "permits_count" in body and body["permits_count"] >= 0
    assert "top_applications" in body and "top_permits" in body
    assert "top_high_impact_roads" in body

    created = client.post(
        "/v1/civic/projects",
        json={"name": "Sprint G Digest Probe", "description": "Temp test", "ward_focus": "Toronto-St. Paul's"},
    )
    assert created.status_code == 200, created.text
    pid = created.json()["project_id"]
    try:
        pin = client.post(
            f"/v1/civic/projects/{pid}/items",
            json={
                "item_type": "site",
                "label": "2200 Yonge St",
                "subtitle": "Midtown",
                "lon": -79.3984,
                "lat": 43.7068,
                "zoning_code": "CR",
                "height_cap_m": 65.0,
            },
        )
        assert pin.status_code == 200, pin.text

        pdig = client.get(f"/v1/civic/projects/{pid}/digest?days=90")
        assert pdig.status_code == 200, pdig.text
        pbody = pdig.json()
        assert pbody["project_id"] == pid
        assert "apps_count" in pbody and "permits_count" in pbody
        assert "nearby_recent_applications" in pbody
        assert "nearby_recent_permits" in pbody
    finally:
        client.delete(f"/v1/civic/projects/{pid}")


def test_workspace_auth_and_private_project_isolation() -> None:
    email = f"sprintg_{uuid.uuid4().hex[:8]}@toronto-twin.test"
    password = "CivicTwinPassword!2026"
    authed_client = TestClient(app)
    anon_client = TestClient(app)
    created_ids: list[str] = []

    try:
        me_anon = anon_client.get("/v1/auth/me")
        assert me_anon.status_code == 200
        assert me_anon.json()["authenticated"] is False

        reg = authed_client.post(
            "/v1/auth/register",
            json={"email": email, "password": password, "display_name": "Planner Alex", "role": "planner"},
        )
        assert reg.status_code == 200, reg.text
        assert reg.json()["token"]
        assert reg.json()["user"]["email"] == email
        assert "aster_session" in reg.cookies

        me = authed_client.get("/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["authenticated"] is True
        assert me.json()["user"]["display_name"] == "Planner Alex"

        priv = authed_client.post(
            "/v1/civic/projects",
            json={"name": "Private Confidential Site", "visibility": "private"},
        )
        assert priv.status_code == 200, priv.text
        priv_id = priv.json()["project_id"]
        created_ids.append(priv_id)
        assert priv.json()["visibility"] == "private"
        assert priv.json()["owner_email"] == email

        team = authed_client.post(
            "/v1/civic/projects",
            json={"name": "Shared Team Folder", "visibility": "team"},
        )
        assert team.status_code == 200, team.text
        team_id = team.json()["project_id"]
        created_ids.append(team_id)

        # Anonymous user sees team project, never sees private project
        anon_list = anon_client.get("/v1/civic/projects").json()
        anon_ids = {p["project_id"] for p in anon_list}
        assert team_id in anon_ids
        assert priv_id not in anon_ids

        assert anon_client.get(f"/v1/civic/projects/{priv_id}").status_code == 404
        assert anon_client.get(f"/v1/civic/projects/{priv_id}/digest").status_code == 404

        # Authenticated owner sees both
        own_list = authed_client.get("/v1/civic/projects").json()
        own_ids = {p["project_id"] for p in own_list}
        assert priv_id in own_ids
        assert team_id in own_ids

        # Logout & Re-login
        assert authed_client.post("/v1/auth/logout").status_code == 200
        assert authed_client.get("/v1/auth/me").json()["authenticated"] is False

        login = authed_client.post("/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        assert login.json()["token"]
        assert authed_client.get("/v1/auth/me").json()["authenticated"] is True
    finally:
        for pid in created_ids:
            authed_client.delete(f"/v1/civic/projects/{pid}")
        delete_user_by_email(email)
