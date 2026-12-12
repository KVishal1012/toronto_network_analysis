"""Weekly Watchlist Email Digest Notifier (Resend HTTP API / SMTP / Dry-Run).

Queries `civic_projects` subscribed to `'weekly'` or `'daily'` alerts, computes each
project's 7-day spatial delta (`get_project_change_digest`), renders HTML + plain text,
and delivers via Resend or SMTP.

Usage:
    .venv-world/bin/python -m world_engine.core.digest_notifier --dry-run

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import smtplib
from email.message import EmailMessage
from typing import Any

import httpx

from world_engine.core.civic_digest import get_project_change_digest
from world_engine.core.project_watchlist import ensure_project_tables
from world_engine.db import get_connection


def render_project_digest_email(
    project_id: str,
    *,
    base_url: str = "https://toronto-civic-twin.app/world.html",
    days: int = 7,
    dsn: str | None = None,
    current_user_email: str | None = None,
    current_org_id: str | None = None,
) -> dict[str, Any]:
    """Build subject, HTML body, and text body for a pinned project's spatial digest."""
    digest = get_project_change_digest(
        project_id,
        days=days,
        dsn=dsn,
        current_user_email=current_user_email,
        current_org_id=current_org_id,
    )
    proj_name = str(digest["project_name"])
    apps = digest["nearby_recent_applications"][:6]
    permits = digest["nearby_recent_permits"][:6]
    sep = "&" if "?" in base_url else "?"
    deep_link = f"{base_url}{sep}project={project_id}"
    subject = f"[Toronto Civic Twin] {proj_name}: {digest['apps_count']} nearby filings, {digest['permits_count']} permits"

    app_li_html = "".join(
        f"<li><strong>{html.escape(a['application_num'])}</strong> ({html.escape(a.get('status') or 'Recorded')}) — {html.escape(a.get('address') or '')} ({int(a['distance_m'])}m)</li>"
        for a in apps
    ) or "<li>No new nearby planning applications in window.</li>"

    perm_li_html = "".join(
        f"<li><strong>{html.escape(p['permit_num'])}</strong> ({html.escape(p['permit_type'])}) — {html.escape(p.get('address') or '')} ({int(p['distance_m'])}m)</li>"
        for p in permits
    ) or "<li>No new nearby building permits in window.</li>"

    html_body = f"""<!doctype html>
<html><body style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;color:#0f172a;max-width:640px;margin:0 auto;padding:20px;">
  <h2 style="margin:0 0 6px;">Weekly Spatial Digest — {html.escape(proj_name)}</h2>
  <p style="color:#475569;font-size:13px;margin:0 0 16px;">Rolling {days}-day monitoring around your pinned Toronto sites.</p>
  <h3 style="font-size:14px;margin:14px 0 6px;">Nearby AIC Development Applications ({digest['apps_count']})</h3>
  <ul style="font-size:13px;padding-left:18px;">{app_li_html}</ul>
  <h3 style="font-size:14px;margin:14px 0 6px;">Nearby Active Building Permits ({digest['permits_count']})</h3>
  <ul style="font-size:13px;padding-left:18px;">{perm_li_html}</ul>
  <p style="margin-top:20px;">
    <a href="{html.escape(deep_link)}" style="background:#2563eb;color:#fff;padding:9px 14px;border-radius:6px;text-decoration:none;font-weight:600;font-size:13px;">
      Open Project in Toronto Civic Twin &rarr;
    </a>
  </p>
  <p style="color:#64748b;font-size:11px;margin-top:20px;border-top:1px solid #e2e8f0;padding-top:10px;">
    Preliminary monitoring based on City of Toronto Open Data (OGL-Toronto).
  </p>
</body></html>"""

    text_lines = [
        f"Weekly Spatial Digest - {proj_name}",
        f"Nearby AIC Filings ({digest['apps_count']}):",
        *[f"  - {a['application_num']} ({a.get('status') or 'Recorded'}): {a.get('address') or ''} ({int(a['distance_m'])}m)" for a in apps],
        f"Nearby Building Permits ({digest['permits_count']}):",
        *[f"  - {p['permit_num']} ({p['permit_type']}): {p.get('address') or ''} ({int(p['distance_m'])}m)" for p in permits],
        f"Open Project: {deep_link}",
    ]

    return {
        "project_id": project_id,
        "project_name": proj_name,
        "subject": subject,
        "deep_link": deep_link,
        "apps_count": digest["apps_count"],
        "permits_count": digest["permits_count"],
        "html": html_body,
        "text": "\n".join(text_lines),
    }


def _send_email_message(to_email: str, subject: str, html_body: str, text_body: str) -> str:
    from_addr = os.environ.get("ALERT_FROM_EMAIL", "alerts@torontocivictwin.ca")
    resend_key = os.environ.get("RESEND_API_KEY", "").strip()
    if resend_key:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}"},
            json={"from": from_addr, "to": [to_email], "subject": subject, "html": html_body, "text": text_body},
            timeout=12.0,
        )
        r.raise_for_status()
        return "resend"

    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    if smtp_host:
        msg = EmailMessage()
        msg["From"] = from_addr
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
        port = int(os.environ.get("SMTP_PORT", "587"))
        with smtplib.SMTP(smtp_host, port, timeout=12) as s:
            if os.environ.get("SMTP_STARTTLS", "1") == "1":
                s.starttls()
            user = os.environ.get("SMTP_USER", "")
            pw = os.environ.get("SMTP_PASS", "")
            if user and pw:
                s.login(user, pw)
            s.send_message(msg)
        return "smtp"

    return "logged_dry_run"


def dispatch_weekly_digests(
    *,
    base_url: str = "http://127.0.0.1:5180/world.html",
    dry_run: bool = True,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Send or preview weekly spatial digests for all subscribed projects with owner_email."""
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT project_id, owner_email, org_id, alert_frequency
                FROM civic_projects
                WHERE owner_email IS NOT NULL AND owner_email <> ''
                  AND alert_frequency IN ('weekly', 'daily')
                ORDER BY updated_at DESC
                """
            )
            subs = cur.fetchall()

    deliveries: list[dict[str, Any]] = []
    for row in subs:
        pid = str(row["project_id"])
        recipient = str(row["owner_email"])
        rendered = render_project_digest_email(
            pid,
            base_url=base_url,
            days=1 if row["alert_frequency"] == "daily" else 7,
            dsn=dsn,
            current_user_email=recipient,
            current_org_id=row.get("org_id"),
        )
        transport = (
            "dry_run"
            if dry_run
            else _send_email_message(recipient, rendered["subject"], rendered["html"], rendered["text"])
        )
        deliveries.append(
            {
                "project_id": pid,
                "recipient": recipient,
                "subject": rendered["subject"],
                "transport": transport,
                "apps_count": rendered["apps_count"],
                "permits_count": rendered["permits_count"],
            }
        )
    return {"subscriptions_checked": len(subs), "dry_run": dry_run, "deliveries": deliveries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dispatch Toronto Civic Twin watchlist digest emails.")
    parser.add_argument("--dry-run", action="store_true", help="Render digests without sending emails")
    parser.add_argument("--base-url", default="http://127.0.0.1:5180/world.html")
    args = parser.parse_args()
    print(json.dumps(dispatch_weekly_digests(base_url=args.base_url, dry_run=args.dry_run), indent=2))
