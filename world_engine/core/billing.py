"""Commercial Plan Catalog, Quota Metering & Stripe Billing Integration.

Supports both Founding Partner manual invoicing (`set_org_plan` via Admin API)
and self-serve Stripe Checkout Sessions + HMAC-SHA256 webhook verification.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any

import httpx

from world_engine.core.workspace_auth import ensure_auth_tables
from world_engine.db import get_connection

PLAN_CATALOG: dict[str, dict[str, Any]] = {
    "free": {
        "tier": "free",
        "name": "Free Explorer",
        "price_cad_monthly": 0,
        "seat_limit": 1,
        "dossiers_per_day": 10,
        "copilot_per_day": 5,
        "features": [
            "10 Site Dossiers / day",
            "5 Ask Civic Twin Copilot queries / day",
            "Shared Team Showcase Watchlist",
        ],
    },
    "pilot": {
        "tier": "pilot",
        "name": "Founding Partner Pilot",
        "price_cad_monthly": 199,
        "seat_limit": 5,
        "dossiers_per_day": None,
        "copilot_per_day": None,
        "features": [
            "Unlimited Site Dossiers, By-law Exceptions & CoA Precedents",
            "Unlimited Ask Civic Twin Copilot",
            "5 Organization Seats + Private Firm Watchlists",
            "White-Label Firm Pre-App Screening PDFs + Weekly Email Alerts",
        ],
    },
    "pro": {
        "tier": "pro",
        "name": "Solo Pro (Planner / Broker)",
        "price_cad_monthly": 149,
        "seat_limit": 1,
        "dossiers_per_day": None,
        "copilot_per_day": None,
        "features": [
            "Unlimited Site Dossiers & Compliance Screening",
            "Unlimited Ask Civic Twin Copilot",
            "White-Label Pre-App PDF Memos + Weekly Watchlist Alerts",
        ],
    },
    "firm": {
        "tier": "firm",
        "name": "Planning & Development Firm",
        "price_cad_monthly": 499,
        "seat_limit": 10,
        "dossiers_per_day": None,
        "copilot_per_day": None,
        "features": [
            "10 Team Seats with Strict Firm Org Isolation",
            "Unlimited Dossiers, Heritage/MTSA/CoA Screening & Copilot",
            "White-Label Firm Reports & Automated Weekly Client Alerts",
        ],
    },
}


class QuotaExceededError(Exception):
    """Raised when an org/anonymous caller exceeds their daily free tier quota."""


def check_and_record_usage(
    *,
    actor_key: str,
    org_id: str | None,
    plan_tier: str,
    event_type: str,
    enforce: bool | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Record usage event in PostGIS and enforce daily limits when active."""
    tier_cfg = PLAN_CATALOG.get(plan_tier, PLAN_CATALOG["free"])
    limit = (
        tier_cfg["dossiers_per_day"]
        if event_type == "site_dossier"
        else tier_cfg["copilot_per_day"] if event_type == "copilot_ask" else None
    )
    should_enforce = (os.environ.get("WORLD_ENFORCE_QUOTAS", "0") == "1") if enforce is None else bool(enforce)

    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)::int AS cnt
                FROM civic_usage_events
                WHERE actor_key = %s AND event_type = %s
                  AND created_at >= DATE_TRUNC('day', NOW())
                """,
                (actor_key, event_type),
            )
            used_today = int(cur.fetchone()["cnt"])
            if should_enforce and limit is not None and used_today >= limit:
                raise QuotaExceededError(
                    f"Daily {plan_tier} quota reached ({used_today}/{limit} {event_type}). Upgrade to Pilot or Pro for unlimited access."
                )
            cur.execute(
                """
                INSERT INTO civic_usage_events (actor_key, org_id, event_type)
                VALUES (%s, %s, %s)
                """,
                (actor_key, org_id, event_type),
            )
        conn.commit()
    return {"used_today": used_today + 1, "limit": limit, "plan_tier": plan_tier}


def set_org_plan(
    *,
    org_id: str,
    plan_tier: str,
    seat_limit: int | None = None,
    stripe_customer_id: str | None = None,
    stripe_subscription_id: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Upgrade or update a commercial organization's plan tier & seat quota."""
    clean_tier = plan_tier.strip().lower()
    if clean_tier not in PLAN_CATALOG and clean_tier != "enterprise":
        raise ValueError(f"Unsupported plan_tier '{plan_tier}'.")
    resolved_seats = seat_limit if seat_limit is not None else int(PLAN_CATALOG.get(clean_tier, {"seat_limit": 25})["seat_limit"])

    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE civic_orgs
                SET plan_tier = %s,
                    seat_limit = %s,
                    stripe_customer_id = COALESCE(%s, stripe_customer_id),
                    stripe_subscription_id = COALESCE(%s, stripe_subscription_id)
                WHERE org_id = %s
                RETURNING org_id, name, plan_tier, seat_limit, brand_display_name
                """,
                (clean_tier, resolved_seats, stripe_customer_id, stripe_subscription_id, org_id),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Organization '{org_id}' not found.")
        conn.commit()
    return dict(row)


def verify_stripe_signature(payload_bytes: bytes, sig_header: str, webhook_secret: str, tolerance_sec: int = 300) -> bool:
    """Verify Stripe `Stripe-Signature` HMAC-SHA256 header using stdlib crypto."""
    if not sig_header or not webhook_secret:
        return False
    parts = {}
    for seg in sig_header.split(","):
        if "=" in seg:
            k, v = seg.split("=", 1)
            parts.setdefault(k.strip(), []).append(v.strip())
    ts_list = parts.get("t") or []
    v1_list = parts.get("v1") or []
    if not ts_list or not v1_list:
        return False
    try:
        ts = int(ts_list[0])
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > tolerance_sec:
        return False
    signed_payload = f"{ts}.".encode("utf-8") + payload_bytes
    expected = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, cand) for cand in v1_list)


def handle_stripe_webhook_event(event: dict[str, Any], dsn: str | None = None) -> dict[str, Any]:
    """Handle Stripe checkout.session.completed & subscription lifecycle events."""
    etype = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    metadata = obj.get("metadata") or {}
    org_id = metadata.get("org_id") or obj.get("client_reference_id")
    plan_tier = str(metadata.get("plan_tier") or "pilot").lower()

    if etype == "checkout.session.completed" and org_id:
        updated = set_org_plan(
            org_id=str(org_id),
            plan_tier=plan_tier,
            stripe_customer_id=obj.get("customer"),
            stripe_subscription_id=obj.get("subscription"),
            dsn=dsn,
        )
        return {"handled": True, "event_type": etype, "org": updated}

    if etype == "customer.subscription.deleted" and org_id:
        updated = set_org_plan(org_id=str(org_id), plan_tier="free", seat_limit=1, dsn=dsn)
        return {"handled": True, "event_type": etype, "org": updated}

    return {"handled": False, "event_type": etype}


def create_stripe_checkout_session(
    *,
    org_id: str,
    user_email: str,
    plan_tier: str,
    success_url: str,
    cancel_url: str,
) -> dict[str, Any]:
    """Create a Stripe Checkout URL if `STRIPE_SECRET_KEY` is configured, else return founding pilot instructions."""
    clean_tier = plan_tier.strip().lower()
    if clean_tier not in PLAN_CATALOG or clean_tier == "free":
        raise ValueError("Select a paid plan ('pilot', 'pro', or 'firm').")

    secret = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    price_id = os.environ.get(f"STRIPE_PRICE_{clean_tier.upper()}", "").strip()
    if not secret or not price_id:
        return {
            "mode": "manual_pilot_contact",
            "checkout_url": None,
            "plan": PLAN_CATALOG[clean_tier],
            "message": (
                f"Stripe Checkout keys not yet configured on this host. Provisioning '{clean_tier}' for org '{org_id}' "
                "is available via Founding Partner invoice or POST /v1/admin/orgs/{org_id}/plan."
            ),
        }

    r = httpx.post(
        "https://api.stripe.com/v1/checkout/sessions",
        auth=(secret, ""),
        data={
            "mode": "subscription",
            "line_items[0][price]": price_id,
            "line_items[0][quantity]": "1",
            "customer_email": user_email,
            "client_reference_id": org_id,
            "metadata[org_id]": org_id,
            "metadata[plan_tier]": clean_tier,
            "success_url": success_url,
            "cancel_url": cancel_url,
        },
        timeout=12.0,
    )
    r.raise_for_status()
    data = r.json()
    return {"mode": "stripe_checkout", "checkout_url": data.get("url"), "session_id": data.get("id")}
