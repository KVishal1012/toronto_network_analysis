"""Lightweight Multi-User Workspace Auth & Session Management for Toronto Civic Twin.

Uses standard-library PBKDF2-HMAC-SHA256 password hashing (200,000 iterations)
and SHA-256 hashed opaque session tokens stored in PostgreSQL (`civic_users`,
`civic_sessions`). Supports team-shared and private per-planner watchlists.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from world_engine.db import get_connection

SESSION_TTL_DAYS = 14
RESET_TTL_HOURS = 2
_PBKDF2_ITERS = 200_000

_DDL_SQL = """
CREATE TABLE IF NOT EXISTS civic_orgs (
    org_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    plan_tier TEXT NOT NULL DEFAULT 'free'
        CHECK (plan_tier IN ('free', 'pilot', 'pro', 'firm', 'enterprise')),
    seat_limit INTEGER NOT NULL DEFAULT 3,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    brand_display_name TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE civic_orgs ADD COLUMN IF NOT EXISTS brand_logo_url TEXT;
ALTER TABLE civic_orgs ADD COLUMN IF NOT EXISTS brand_accent_hex TEXT;

CREATE TABLE IF NOT EXISTS civic_users (
    user_id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'planner',
    password_hash TEXT NOT NULL,
    org_id TEXT REFERENCES civic_orgs(org_id),
    org_role TEXT NOT NULL DEFAULT 'owner',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE civic_users ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES civic_orgs(org_id);
ALTER TABLE civic_users ADD COLUMN IF NOT EXISTS org_role TEXT NOT NULL DEFAULT 'owner';

CREATE TABLE IF NOT EXISTS civic_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES civic_users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS civic_org_invites (
    invite_code TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES civic_orgs(org_id) ON DELETE CASCADE,
    invited_email TEXT,
    created_by TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS civic_password_resets (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES civic_users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS civic_usage_events (
    event_id BIGSERIAL PRIMARY KEY,
    actor_key TEXT NOT NULL,
    org_id TEXT,
    event_type TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_usage_actor_day ON civic_usage_events (actor_key, event_type, created_at DESC);
"""


def ensure_auth_tables(conn: Any) -> None:
    """Create civic_users and civic_sessions idempotently."""
    with conn.cursor() as cur:
        cur.execute(_DDL_SQL)
    conn.commit()


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERS)
    return f"pbkdf2_sha256${_PBKDF2_ITERS}${salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        alg, iters_s, salt, hex_digest = stored.split("$", 3)
        if alg != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s)
        )
        return hmac.compare_digest(dk.hex(), hex_digest)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _slugify_org(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "workspace").lower()).strip("-") or "workspace"
    return f"{base[:36]}-{secrets.token_hex(3)}"


def _serialize_user(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": str(r["user_id"]),
        "email": str(r["email"]),
        "display_name": str(r["display_name"]),
        "role": str(r["role"]),
        "org_id": str(r["org_id"]) if r.get("org_id") else None,
        "org_name": str(r["org_name"]) if r.get("org_name") else None,
        "org_role": str(r.get("org_role") or "owner"),
        "plan_tier": str(r.get("plan_tier") or "free"),
        "seat_limit": int(r.get("seat_limit") or 3),
        "brand_display_name": str(r["brand_display_name"]) if r.get("brand_display_name") else None,
        "brand_logo_url": str(r["brand_logo_url"]) if r.get("brand_logo_url") else None,
        "brand_accent_hex": str(r["brand_accent_hex"]) if r.get("brand_accent_hex") else None,
        "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
    }


def _fetch_user_with_org(cur: Any, user_id: str) -> dict[str, Any] | None:
    cur.execute(
        """
        SELECT u.user_id, u.email, u.display_name, u.role, u.org_id, u.org_role, u.created_at,
               o.name AS org_name, o.plan_tier, o.seat_limit, o.brand_display_name,
               o.brand_logo_url, o.brand_accent_hex
        FROM civic_users u
        LEFT JOIN civic_orgs o ON o.org_id = u.org_id
        WHERE u.user_id = %s
        """,
        (user_id,),
    )
    return cur.fetchone()


def register_user(
    *,
    email: str,
    password: str,
    display_name: str,
    role: str = "planner",
    org_name: str | None = None,
    invite_code: str | None = None,
    dsn: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Create a new workspace user (provisioning or joining a civic_orgs workspace) & session."""
    clean_email = (email or "").strip().lower()
    clean_name = " ".join((display_name or "").split()).strip()
    if "@" not in clean_email or "." not in clean_email.split("@", 1)[-1]:
        raise ValueError("Please enter a valid email address.")
    if len(password or "") < 8:
        raise ValueError("Password must be at least 8 characters.")
    if len(clean_name) < 2:
        raise ValueError("Display name must be at least 2 characters.")

    clean_role = role.strip().lower() if role and role.strip().lower() in {"planner", "developer", "resident", "admin"} else "planner"
    uid = f"usr_{uuid.uuid4().hex[:10]}"
    pw_hash = _hash_password(password)
    raw_token = secrets.token_urlsafe(32)
    tok_hash = _hash_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)
    clean_invite = invite_code.strip() if invite_code and invite_code.strip() else None

    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM civic_users WHERE email = %s", (clean_email,))
            if cur.fetchone():
                raise ValueError(f"An account for '{clean_email}' already exists.")

            resolved_org_id: str
            resolved_org_role = "owner"
            if clean_invite:
                cur.execute(
                    """
                    SELECT i.invite_code, i.org_id, i.invited_email, o.seat_limit
                    FROM civic_org_invites i
                    JOIN civic_orgs o ON o.org_id = i.org_id
                    WHERE i.invite_code = %s AND i.used_at IS NULL AND i.expires_at > NOW()
                    """,
                    (clean_invite,),
                )
                inv = cur.fetchone()
                if not inv:
                    raise ValueError("Invite code is invalid or expired.")
                if inv.get("invited_email") and str(inv["invited_email"]).lower() != clean_email:
                    raise ValueError("This invite code is issued for a different email address.")
                cur.execute("SELECT COUNT(*)::int AS cnt FROM civic_users WHERE org_id = %s", (inv["org_id"],))
                cur_members = int(cur.fetchone()["cnt"])
                if cur_members >= int(inv["seat_limit"]):
                    raise ValueError("Organization seat limit reached; upgrade plan to add more members.")
                resolved_org_id = str(inv["org_id"])
                resolved_org_role = "member"
                cur.execute("UPDATE civic_org_invites SET used_at = NOW() WHERE invite_code = %s", (clean_invite,))
            else:
                resolved_org_id = f"org_{uuid.uuid4().hex[:10]}"
                final_org_name = " ".join((org_name or f"{clean_name} Workspace").split()).strip() or f"{clean_name} Workspace"
                cur.execute(
                    """
                    INSERT INTO civic_orgs (org_id, name, slug, plan_tier, seat_limit, brand_display_name)
                    VALUES (%s, %s, %s, 'free', 3, %s)
                    """,
                    (resolved_org_id, final_org_name, _slugify_org(final_org_name), final_org_name),
                )

            cur.execute(
                """
                INSERT INTO civic_users (user_id, email, display_name, role, password_hash, org_id, org_role)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (uid, clean_email, clean_name, clean_role, pw_hash, resolved_org_id, resolved_org_role),
            )
            cur.execute(
                """
                INSERT INTO civic_sessions (token_hash, user_id, expires_at)
                VALUES (%s, %s, %s)
                """,
                (tok_hash, uid, expires_at),
            )
            u_row = _fetch_user_with_org(cur, uid)
        conn.commit()
    return _serialize_user(u_row), raw_token


def login_user(*, email: str, password: str, dsn: str | None = None) -> tuple[dict[str, Any], str]:
    """Authenticate email + password and issue a session token."""
    clean_email = (email or "").strip().lower()
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, email, password_hash, org_id
                FROM civic_users
                WHERE email = %s
                """,
                (clean_email,),
            )
            u_row = cur.fetchone()
            if not u_row or not _verify_password(password or "", str(u_row["password_hash"])):
                raise PermissionError("Invalid email or password.")

            uid = str(u_row["user_id"])
            if not u_row.get("org_id"):
                new_oid = f"org_{uuid.uuid4().hex[:10]}"
                cur.execute(
                    """
                    INSERT INTO civic_orgs (org_id, name, slug, plan_tier, seat_limit)
                    VALUES (%s, %s, %s, 'free', 3)
                    """,
                    (new_oid, f"{clean_email.split('@', 1)[0]} Workspace", _slugify_org(clean_email)),
                )
                cur.execute("UPDATE civic_users SET org_id = %s, org_role = 'owner' WHERE user_id = %s", (new_oid, uid))

            raw_token = secrets.token_urlsafe(32)
            tok_hash = _hash_token(raw_token)
            expires_at = datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)
            cur.execute(
                """
                INSERT INTO civic_sessions (token_hash, user_id, expires_at)
                VALUES (%s, %s, %s)
                """,
                (tok_hash, uid, expires_at),
            )
            full_row = _fetch_user_with_org(cur, uid)
        conn.commit()
    return _serialize_user(full_row), raw_token


def get_user_by_token(token: str | None, dsn: str | None = None) -> dict[str, Any] | None:
    """Resolve active authenticated user + organization from bearer/cookie session token."""
    if not token or not token.strip():
        return None
    tok_hash = _hash_token(token.strip())
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.user_id, u.email, u.display_name, u.role, u.org_id, u.org_role, u.created_at,
                       o.name AS org_name, o.plan_tier, o.seat_limit, o.brand_display_name,
                       o.brand_logo_url, o.brand_accent_hex
                FROM civic_sessions s
                JOIN civic_users u ON u.user_id = s.user_id
                LEFT JOIN civic_orgs o ON o.org_id = u.org_id
                WHERE s.token_hash = %s AND s.expires_at > NOW()
                """,
                (tok_hash,),
            )
            row = cur.fetchone()
    return _serialize_user(row) if row else None


def get_org_summary(org_id: str, dsn: str | None = None) -> dict[str, Any]:
    """Return organization metadata and member list."""
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT org_id, name, slug, plan_tier, seat_limit, brand_display_name,
                       brand_logo_url, brand_accent_hex, created_at
                FROM civic_orgs
                WHERE org_id = %s
                """,
                (org_id,),
            )
            org = cur.fetchone()
            if not org:
                raise KeyError(f"Organization '{org_id}' not found.")
            cur.execute(
                """
                SELECT user_id, email, display_name, org_role, created_at
                FROM civic_users
                WHERE org_id = %s
                ORDER BY created_at ASC
                """,
                (org_id,),
            )
            members = [
                {
                    "user_id": str(m["user_id"]),
                    "email": str(m["email"]),
                    "display_name": str(m["display_name"]),
                    "org_role": str(m["org_role"]),
                }
                for m in cur.fetchall()
            ]
    return {
        "org_id": str(org["org_id"]),
        "name": str(org["name"]),
        "slug": str(org["slug"]),
        "plan_tier": str(org["plan_tier"]),
        "seat_limit": int(org["seat_limit"]),
        "brand_display_name": org.get("brand_display_name"),
        "brand_logo_url": org.get("brand_logo_url"),
        "brand_accent_hex": org.get("brand_accent_hex"),
        "member_count": len(members),
        "members": members,
    }


def create_org_invite(
    org_id: str,
    created_by_email: str,
    invited_email: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Create a 7-day single-use team invite code for `org_id`."""
    code = f"INV-{secrets.token_urlsafe(6).upper()}"
    clean_invited = invited_email.strip().lower() if invited_email and invited_email.strip() else None
    expires_at = datetime.now(timezone.utc) + timedelta(days=7)
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM civic_orgs WHERE org_id = %s", (org_id,))
            if not cur.fetchone():
                raise KeyError(f"Organization '{org_id}' not found.")
            cur.execute(
                """
                INSERT INTO civic_org_invites (invite_code, org_id, invited_email, created_by, expires_at)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (code, org_id, clean_invited, created_by_email.strip().lower(), expires_at),
            )
        conn.commit()
    return {"invite_code": code, "org_id": org_id, "invited_email": clean_invited, "expires_at": expires_at.isoformat()}


def update_org_branding(
    org_id: str,
    brand_display_name: str,
    *,
    brand_logo_url: str | None = None,
    brand_accent_hex: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Update the white-label firm name, logo & accent printed on Pre-App Memos & Site Dossiers."""
    clean_brand = " ".join((brand_display_name or "").split()).strip()
    if len(clean_brand) < 2:
        raise ValueError("Brand display name must be at least 2 characters.")

    clean_logo: str | None = None
    if brand_logo_url is not None and brand_logo_url.strip():
        candidate = brand_logo_url.strip()
        if len(candidate) > 160_000:
            raise ValueError("Brand logo payload must be under 160 KB.")
        if not (
            candidate.startswith("https://")
            or re.match(r"^data:image/(png|jpeg|jpg|webp|svg\+xml);base64,", candidate)
        ):
            raise ValueError("Brand logo must be an https:// URL or base64 image data URI.")
        clean_logo = candidate

    clean_accent: str | None = None
    if brand_accent_hex is not None and brand_accent_hex.strip():
        hex_cand = brand_accent_hex.strip()
        if not re.match(r"^#[0-9a-fA-F]{6}$", hex_cand):
            raise ValueError("Brand accent color must be a 6-digit hex color (e.g. #1d4ed8).")
        clean_accent = hex_cand.lower()

    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE civic_orgs
                SET
                    brand_display_name = %s,
                    brand_logo_url = COALESCE(%s, brand_logo_url),
                    brand_accent_hex = COALESCE(%s, brand_accent_hex)
                WHERE org_id = %s
                RETURNING org_id, name, brand_display_name, brand_logo_url, brand_accent_hex, plan_tier
                """,
                (clean_brand, clean_logo, clean_accent, org_id),
            )
            row = cur.fetchone()
            if not row:
                raise KeyError(f"Organization '{org_id}' not found.")
        conn.commit()
    return dict(row)


def request_password_reset(email: str, dsn: str | None = None) -> str | None:
    """Create a time-limited single-use password reset token if `email` exists."""
    clean_email = (email or "").strip().lower()
    raw_token = secrets.token_urlsafe(24)
    tok_hash = _hash_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=RESET_TTL_HOURS)
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM civic_users WHERE email = %s", (clean_email,))
            u = cur.fetchone()
            if not u:
                return None
            cur.execute(
                """
                INSERT INTO civic_password_resets (token_hash, user_id, expires_at)
                VALUES (%s, %s, %s)
                """,
                (tok_hash, str(u["user_id"]), expires_at),
            )
        conn.commit()
    return raw_token


def confirm_password_reset(reset_token: str, new_password: str, dsn: str | None = None) -> bool:
    """Verify a password reset token and update password hash atomically."""
    if len(new_password or "") < 8:
        raise ValueError("New password must be at least 8 characters.")
    tok_hash = _hash_token((reset_token or "").strip())
    pw_hash = _hash_password(new_password)
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id
                FROM civic_password_resets
                WHERE token_hash = %s AND used_at IS NULL AND expires_at > NOW()
                """,
                (tok_hash,),
            )
            row = cur.fetchone()
            if not row:
                return False
            cur.execute("UPDATE civic_users SET password_hash = %s WHERE user_id = %s", (pw_hash, str(row["user_id"])))
            cur.execute("UPDATE civic_password_resets SET used_at = NOW() WHERE token_hash = %s", (tok_hash,))
            cur.execute("DELETE FROM civic_sessions WHERE user_id = %s", (str(row["user_id"]),))
        conn.commit()
    return True


def logout_session(token: str | None, dsn: str | None = None) -> bool:
    """Invalidate a session token."""
    if not token or not token.strip():
        return False
    tok_hash = _hash_token(token.strip())
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM civic_sessions WHERE token_hash = %s RETURNING token_hash", (tok_hash,))
            removed = cur.fetchone() is not None
        conn.commit()
    return removed


def delete_user_by_email(email: str, dsn: str | None = None) -> bool:
    """Delete a workspace user by email (and orphan personal org if empty)."""
    clean_email = (email or "").strip().lower()
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM civic_users WHERE email = %s RETURNING user_id, org_id", (clean_email,))
            row = cur.fetchone()
            deleted = row is not None
            if row and row.get("org_id"):
                oid = str(row["org_id"])
                cur.execute("SELECT COUNT(*)::int AS cnt FROM civic_users WHERE org_id = %s", (oid,))
                if int(cur.fetchone()["cnt"]) == 0:
                    cur.execute("DELETE FROM civic_projects WHERE org_id = %s", (oid,))
                    cur.execute("DELETE FROM civic_orgs WHERE org_id = %s", (oid,))
        conn.commit()
    return deleted
