"""Sprint H Tests — Monetization, Org Multi-Tenancy, Overlays, Billing & Digest Emails.

Verifies:
  1. Strict org-level multi-tenancy ('org' vs 'team' vs 'private'), invite codes,
     white-label firm branding, and password reset tokens.
  2. Enriched By-law 569-2013 exception metadata (zn_string, bylaw_url) +
     Heritage Register, MTSA & Committee of Adjustment precedents inside /v1/civic/site-dossier.
  3. Free tier daily quota metering + Stripe HMAC-SHA256 webhook verification & upgrade.
  4. Weekly email digest HTML & plain-text preview (/v1/civic/projects/{id}/digest-preview).

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.billing import QuotaExceededError, check_and_record_usage, verify_stripe_signature
from world_engine.core.workspace_auth import confirm_password_reset, delete_user_by_email, request_password_reset


def test_org_multitenancy_invites_branding_and_password_reset() -> None:
    suffix = uuid.uuid4().hex[:8]
    email_a = f"firm_a_{suffix}@toronto-twin.test"
    email_b = f"firm_b_{suffix}@toronto-twin.test"
    email_a2 = f"firm_a2_{suffix}@toronto-twin.test"
    pw = "CivicTwinOrg!2026"

    client_a = TestClient(app)
    client_b = TestClient(app)
    client_a2 = TestClient(app)
    created_pids: list[str] = []

    try:
        reg_a = client_a.post(
            "/v1/auth/register",
            json={
                "email": email_a,
                "password": pw,
                "display_name": "Firm A Owner",
                "role": "planner",
                "org_name": "Alpha Planning Consultants",
            },
        )
        assert reg_a.status_code == 200, reg_a.text
        user_a = reg_a.json()["user"]
        assert user_a["org_name"] == "Alpha Planning Consultants"
        assert user_a["plan_tier"] == "free"

        reg_b = client_b.post(
            "/v1/auth/register",
            json={
                "email": email_b,
                "password": pw,
                "display_name": "Firm B Owner",
                "role": "developer",
                "org_name": "Beta Developments",
            },
        )
        assert reg_b.status_code == 200, reg_b.text
        assert reg_b.json()["user"]["org_id"] != user_a["org_id"]

        # Create org-scoped project under Firm A
        proj_org = client_a.post(
            "/v1/civic/projects",
            json={
                "name": "Confidential Yonge Acquisition",
                "visibility": "org",
                "alert_frequency": "weekly",
            },
        )
        assert proj_org.status_code == 200, proj_org.text
        org_pid = proj_org.json()["project_id"]
        created_pids.append(org_pid)
        assert proj_org.json()["visibility"] == "org"
        assert proj_org.json()["org_id"] == user_a["org_id"]

        # Firm B cannot see or fetch Firm A's org project
        b_list_ids = {p["project_id"] for p in client_b.get("/v1/civic/projects").json()}
        assert org_pid not in b_list_ids
        assert client_b.get(f"/v1/civic/projects/{org_pid}").status_code == 404

        # Invite colleague into Firm A -> colleague sees Firm A's org project
        inv = client_a.post("/v1/org/invites", json={"invited_email": email_a2})
        assert inv.status_code == 200, inv.text
        inv_code = inv.json()["invite_code"]

        reg_a2 = client_a2.post(
            "/v1/auth/register",
            json={
                "email": email_a2,
                "password": pw,
                "display_name": "Colleague A2",
                "role": "planner",
                "invite_code": inv_code,
            },
        )
        assert reg_a2.status_code == 200, reg_a2.text
        assert reg_a2.json()["user"]["org_id"] == user_a["org_id"]
        a2_list_ids = {p["project_id"] for p in client_a2.get("/v1/civic/projects").json()}
        assert org_pid in a2_list_ids

        # Update Firm A white-label branding & inspect digest email preview
        upd = client_a.patch("/v1/org/branding", json={"brand_display_name": "Alpha Land Advisors LLP"})
        assert upd.status_code == 200, upd.text
        assert upd.json()["brand_display_name"] == "Alpha Land Advisors LLP"

        prev = client_a.get(f"/v1/civic/projects/{org_pid}/digest-preview")
        assert prev.status_code == 200, prev.text
        assert "Confidential Yonge Acquisition" in prev.json()["subject"]
        assert "<html>" in prev.json()["html"].lower()

        # Password reset roundtrip
        tok = request_password_reset(email_a)
        assert tok is not None
        assert confirm_password_reset(tok, "NewStrongPass!2026") is True
        assert client_a.post("/v1/auth/login", json={"email": email_a, "password": pw}).status_code == 401
        assert client_a.post("/v1/auth/login", json={"email": email_a, "password": "NewStrongPass!2026"}).status_code == 200
    finally:
        for pid in created_pids:
            client_a.delete(f"/v1/civic/projects/{pid}")
        for em in (email_a2, email_a, email_b):
            delete_user_by_email(em)


def test_site_dossier_includes_bylaw_exceptions_heritage_mtsa_and_coa() -> None:
    c = TestClient(app)
    resp = c.get("/v1/civic/site-dossier?lon=-79.3984&lat=43.7068")
    assert resp.status_code == 200, resp.text
    d = resp.json()

    # By-law 569-2013 extended fields + official link
    zoning = d["zoning"]
    assert "bylaw_url" in zoning and zoning["bylaw_url"].startswith("https://www.toronto.ca/")
    assert "zn_string" in zoning and "has_exception" in zoning

    # Regulatory overlays (13k Heritage + 120 MTSA polygons synced) & CoA decisions
    assert "regulatory_overlays" in d
    ov = d["regulatory_overlays"]
    assert isinstance(ov["is_heritage"], bool)
    assert isinstance(ov["in_mtsa"], bool)
    assert ov["in_mtsa"] is True  # Yonge & Eglinton lies inside an approved Eglinton MTSA
    assert "nearby_coa_decisions" in d and isinstance(d["nearby_coa_decisions"], list)


def test_quota_enforcement_and_stripe_webhook_upgrade(monkeypatch: pytest.MonkeyPatch) -> None:
    suffix = uuid.uuid4().hex[:8]
    email = f"quota_{suffix}@toronto-twin.test"
    c = TestClient(app)
    try:
        reg = c.post(
            "/v1/auth/register",
            json={"email": email, "password": "QuotaPassword!2026", "display_name": "Quota User"},
        )
        assert reg.status_code == 200
        org_id = reg.json()["user"]["org_id"]

        # Exhaust 5 free copilot asks -> 6th raises QuotaExceededError when enforce=True
        for _ in range(5):
            check_and_record_usage(
                actor_key=email,
                org_id=org_id,
                plan_tier="free",
                event_type="copilot_ask",
                enforce=True,
            )
        with pytest.raises(QuotaExceededError):
            check_and_record_usage(
                actor_key=email,
                org_id=org_id,
                plan_tier="free",
                event_type="copilot_ask",
                enforce=True,
            )

        # Paid pilot plan bypasses quota cleanly
        check_and_record_usage(
            actor_key=email,
            org_id=org_id,
            plan_tier="pilot",
            event_type="copilot_ask",
            enforce=True,
        )

        # Verify Stripe HMAC signature & webhook upgrade flow
        wh_secret = "whsec_test_toronto_twin_secret"
        monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", wh_secret)
        event_payload = json.dumps(
            {
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "customer": "cus_test_123",
                        "subscription": "sub_test_123",
                        "metadata": {"org_id": org_id, "plan_tier": "firm"},
                    }
                },
            }
        ).encode("utf-8")
        ts = int(time.time())
        sig = hmac.new(wh_secret.encode("utf-8"), f"{ts}.".encode("utf-8") + event_payload, hashlib.sha256).hexdigest()
        header = f"t={ts},v1={sig}"
        assert verify_stripe_signature(event_payload, header, wh_secret) is True

        wh_resp = c.post("/v1/billing/webhook", content=event_payload, headers={"stripe-signature": header})
        assert wh_resp.status_code == 200, wh_resp.text
        assert wh_resp.json()["handled"] is True
        assert wh_resp.json()["org"]["plan_tier"] == "firm"
        assert wh_resp.json()["org"]["seat_limit"] == 10
    finally:
        delete_user_by_email(email)
