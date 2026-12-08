"""Lightweight Multi-User Workspace Auth & Session Management for Toronto Civic Twin.

Uses standard-library PBKDF2-HMAC-SHA256 password hashing (200,000 iterations)
and SHA-256 hashed opaque session tokens stored in PostgreSQL (`civic_users`,
`civic_sessions`). Supports team-shared and private per-planner watchlists.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from world_engine.db import get_connection

SESSION_TTL_DAYS = 14
_PBKDF2_ITERS = 200_000

_DDL_SQL = """
CREATE TABLE IF NOT EXISTS civic_users (
    user_id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'planner',
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS civic_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES civic_users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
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


def _serialize_user(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": str(r["user_id"]),
        "email": str(r["email"]),
        "display_name": str(r["display_name"]),
        "role": str(r["role"]),
        "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
    }


def register_user(
    *,
    email: str,
    password: str,
    display_name: str,
    role: str = "planner",
    dsn: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Create a new workspace user and issue an authenticated session token."""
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

    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM civic_users WHERE email = %s", (clean_email,))
            if cur.fetchone():
                raise ValueError(f"An account for '{clean_email}' already exists.")
            cur.execute(
                """
                INSERT INTO civic_users (user_id, email, display_name, role, password_hash)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING user_id, email, display_name, role, created_at
                """,
                (uid, clean_email, clean_name, clean_role, pw_hash),
            )
            u_row = cur.fetchone()
            cur.execute(
                """
                INSERT INTO civic_sessions (token_hash, user_id, expires_at)
                VALUES (%s, %s, %s)
                """,
                (tok_hash, uid, expires_at),
            )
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
                SELECT user_id, email, display_name, role, password_hash, created_at
                FROM civic_users
                WHERE email = %s
                """,
                (clean_email,),
            )
            u_row = cur.fetchone()
            if not u_row or not _verify_password(password or "", str(u_row["password_hash"])):
                raise PermissionError("Invalid email or password.")

            raw_token = secrets.token_urlsafe(32)
            tok_hash = _hash_token(raw_token)
            expires_at = datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)
            cur.execute(
                """
                INSERT INTO civic_sessions (token_hash, user_id, expires_at)
                VALUES (%s, %s, %s)
                """,
                (tok_hash, str(u_row["user_id"]), expires_at),
            )
        conn.commit()
    return _serialize_user(u_row), raw_token


def get_user_by_token(token: str | None, dsn: str | None = None) -> dict[str, Any] | None:
    """Resolve active authenticated user from bearer/cookie session token, or None."""
    if not token or not token.strip():
        return None
    tok_hash = _hash_token(token.strip())
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.user_id, u.email, u.display_name, u.role, u.created_at
                FROM civic_sessions s
                JOIN civic_users u ON u.user_id = s.user_id
                WHERE s.token_hash = %s AND s.expires_at > NOW()
                """,
                (tok_hash,),
            )
            row = cur.fetchone()
    return _serialize_user(row) if row else None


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
    """Delete a workspace user by email (cascade deletes sessions)."""
    clean_email = (email or "").strip().lower()
    with get_connection(dsn) as conn:
        ensure_auth_tables(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM civic_users WHERE email = %s RETURNING user_id", (clean_email,))
            deleted = cur.fetchone() is not None
        conn.commit()
    return deleted
