"""PostGIS-backed Civic Projects & Planner Watchlists.

Enables municipal planners, developers, and community groups to organize saved
sites, neighbourhoods, planning applications, and building permits into named
projects with notes and exportable Markdown project briefs.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from pyproj import Transformer

from world_engine.config import DISPLAY_SRID, METRIC_SRID
from world_engine.db import get_connection

VALID_ITEM_TYPES = {"site", "neighbourhood", "application", "permit"}
TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform

_DDL_SQL = """
CREATE TABLE IF NOT EXISTS civic_projects (
    project_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    ward_focus TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS civic_project_items (
    item_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES civic_projects(project_id) ON DELETE CASCADE,
    item_type TEXT NOT NULL CHECK (item_type IN ('site', 'neighbourhood', 'application', 'permit')),
    label TEXT NOT NULL,
    subtitle TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    ref_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_civic_project_items_proj ON civic_project_items (project_id, created_at DESC);

ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS owner_email TEXT;
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS visibility TEXT NOT NULL DEFAULT 'team';
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS org_id TEXT;
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS is_showcase BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS alert_frequency TEXT NOT NULL DEFAULT 'none';
"""


def ensure_project_tables(conn: Any) -> None:
    """Create civic_projects and civic_project_items idempotently."""
    with conn.cursor() as cur:
        cur.execute(_DDL_SQL)
    conn.commit()


def _serialize_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "item_id": str(row["item_id"]),
        "project_id": str(row["project_id"]),
        "item_type": str(row["item_type"]),
        "label": str(row["label"]),
        "subtitle": row.get("subtitle"),
        "lon": round(float(row["lon"]), 6),
        "lat": round(float(row["lat"]), 6),
        "ref_id": row.get("ref_id"),
        "notes": str(row.get("notes") or ""),
        "tags": list(row.get("tags") or []),
        "metrics_json": dict(row.get("metrics_json") or {}),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }


def _compute_recent_activity(cur: Any, items: list[dict[str, Any]], proj_created: Any) -> dict[str, int]:
    """Count nearby planning applications & active permits around pinned project items."""
    if not items:
        return {"recent_apps_nearby": 0, "active_permits_nearby": 0}
    seen_apps: set[str] = set()
    seen_permits: set[str] = set()
    cutoff_date = proj_created.date() if hasattr(proj_created, "date") else None
    for item in items[:15]:
        x_m, y_m = TO_METRIC(float(item["lon"]), float(item["lat"]))
        cur.execute(
            """
            SELECT application_num, date_submitted
            FROM planning_applications
            WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 350.0)
              AND (status = 'Under Review' OR (%s::date IS NOT NULL AND date_submitted >= %s::date))
            LIMIT 40
            """,
            (x_m, y_m, cutoff_date, cutoff_date),
        )
        for r in cur.fetchall():
            seen_apps.add(str(r["application_num"]))
        cur.execute(
            """
            SELECT permit_num
            FROM citywide_building_permits
            WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), 150.0)
            LIMIT 40
            """,
            (x_m, y_m),
        )
        for r in cur.fetchall():
            seen_permits.add(str(r["permit_num"]))
    return {
        "recent_apps_nearby": len(seen_apps),
        "active_permits_nearby": len(seen_permits),
    }


def _serialize_project(
    row: dict[str, Any],
    items: list[dict[str, Any]],
    recent_activity: dict[str, int] | None = None,
) -> dict[str, Any]:
    return {
        "project_id": str(row["project_id"]),
        "name": str(row["name"]),
        "description": str(row.get("description") or ""),
        "ward_focus": row.get("ward_focus"),
        "owner_email": row.get("owner_email"),
        "org_id": row.get("org_id"),
        "visibility": str(row.get("visibility") or "team"),
        "alert_frequency": str(row.get("alert_frequency") or "none"),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
        "item_count": len(items),
        "recent_activity": recent_activity or {"recent_apps_nearby": 0, "active_permits_nearby": 0},
        "items": items,
    }


def list_civic_projects(
    dsn: str | None = None,
    *,
    current_user_email: str | None = None,
    current_org_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return shared/showcase projects plus org-scoped & personal private projects."""
    email_norm = current_user_email.strip().lower() if current_user_email and current_user_email.strip() else None
    org_norm = current_org_id.strip() if current_org_id and current_org_id.strip() else None
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT project_id, name, description, ward_focus, owner_email, org_id,
                       visibility, alert_frequency, created_at, updated_at
                FROM civic_projects
                WHERE (
                    COALESCE(visibility, 'team') = 'team'
                    OR (COALESCE(visibility, 'team') = 'org' AND %s::text IS NOT NULL AND org_id = %s::text)
                    OR (COALESCE(visibility, 'team') = 'private' AND %s::text IS NOT NULL AND LOWER(owner_email) = %s::text)
                )
                ORDER BY updated_at DESC, created_at DESC, project_id DESC
                """,
                (org_norm, org_norm, email_norm, email_norm),
            )
            proj_rows = cur.fetchall()
            cur.execute(
                """
                SELECT item_id, project_id, item_type, label, subtitle, lon, lat,
                       ref_id, notes, tags, metrics_json, created_at
                FROM civic_project_items
                ORDER BY created_at DESC, item_id DESC
                """
            )
            item_rows = cur.fetchall()

            items_by_proj: dict[str, list[dict[str, Any]]] = {}
            for ir in item_rows:
                pid = str(ir["project_id"])
                items_by_proj.setdefault(pid, []).append(_serialize_item(ir))

            out: list[dict[str, Any]] = []
            for pr in proj_rows:
                pid = str(pr["project_id"])
                p_items = items_by_proj.get(pid, [])
                act = _compute_recent_activity(cur, p_items, pr.get("created_at"))
                out.append(_serialize_project(pr, p_items, act))
            return out


def get_civic_project(
    project_id: str,
    dsn: str | None = None,
    *,
    current_user_email: str | None = None,
    current_org_id: str | None = None,
) -> dict[str, Any]:
    """Return a single civic project with its items, enforcing org & private ownership."""
    email_norm = current_user_email.strip().lower() if current_user_email and current_user_email.strip() else None
    org_norm = current_org_id.strip() if current_org_id and current_org_id.strip() else None
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT project_id, name, description, ward_focus, owner_email, org_id,
                       visibility, alert_frequency, created_at, updated_at
                FROM civic_projects
                WHERE project_id = %s
                """,
                (project_id,),
            )
            pr = cur.fetchone()
            if not pr:
                raise KeyError(f"Civic project '{project_id}' not found.")
            vis = str(pr.get("visibility") or "team")
            if vis == "private":
                if not email_norm or str(pr.get("owner_email") or "").lower() != email_norm:
                    raise KeyError(f"Civic project '{project_id}' not found.")
            elif vis == "org":
                if not org_norm or str(pr.get("org_id") or "") != org_norm:
                    raise KeyError(f"Civic project '{project_id}' not found.")
            cur.execute(
                """
                SELECT item_id, project_id, item_type, label, subtitle, lon, lat,
                       ref_id, notes, tags, metrics_json, created_at
                FROM civic_project_items
                WHERE project_id = %s
                ORDER BY created_at DESC, item_id DESC
                """,
                (project_id,),
            )
            items = [_serialize_item(ir) for ir in cur.fetchall()]
            act = _compute_recent_activity(cur, items, pr.get("created_at"))
    return _serialize_project(pr, items, act)


def create_civic_project(
    name: str,
    description: str = "",
    ward_focus: str | None = None,
    owner_email: str | None = None,
    org_id: str | None = None,
    visibility: str = "team",
    alert_frequency: str = "none",
    dsn: str | None = None,
) -> dict[str, Any]:
    """Create a new team, org-scoped, or private civic watchlist project."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Project name cannot be empty.")
    project_id = f"proj_{uuid.uuid4().hex[:10]}"
    clean_ward = ward_focus.strip() if ward_focus and ward_focus.strip() else None
    clean_owner = owner_email.strip().lower() if owner_email and owner_email.strip() else None
    clean_org = org_id.strip() if org_id and org_id.strip() else None
    if visibility == "private" and clean_owner:
        clean_vis = "private"
    elif visibility == "org" and clean_org:
        clean_vis = "org"
    else:
        clean_vis = "team"
    clean_freq = alert_frequency if alert_frequency in ("none", "weekly", "daily") else "none"

    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO civic_projects (project_id, name, description, ward_focus, owner_email, org_id, visibility, alert_frequency)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING project_id, name, description, ward_focus, owner_email, org_id,
                          visibility, alert_frequency, created_at, updated_at
                """,
                (project_id, clean_name, description.strip(), clean_ward, clean_owner, clean_org, clean_vis, clean_freq),
            )
            pr = cur.fetchone()
        conn.commit()
    return _serialize_project(pr, [])


def delete_civic_project(project_id: str, dsn: str | None = None) -> bool:
    """Delete a civic project and cascade delete all saved items."""
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM civic_projects WHERE project_id = %s RETURNING project_id", (project_id,))
            deleted = cur.fetchone() is not None
        conn.commit()
    return deleted


def add_civic_project_item(
    project_id: str,
    *,
    item_type: str,
    label: str,
    lon: float,
    lat: float,
    subtitle: str | None = None,
    ref_id: str | None = None,
    notes: str = "",
    tags: list[str] | None = None,
    metrics: dict[str, Any] | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """Pin a site, neighbourhood, planning application, or permit into a project."""
    clean_type = item_type.strip().lower()
    if clean_type not in VALID_ITEM_TYPES:
        raise ValueError(f"Unsupported item_type '{item_type}'. Allowed: {sorted(VALID_ITEM_TYPES)}")
    clean_label = label.strip()
    if not clean_label:
        raise ValueError("Item label cannot be empty.")

    item_id = f"item_{uuid.uuid4().hex[:10]}"
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM civic_projects WHERE project_id = %s", (project_id,))
            if not cur.fetchone():
                raise KeyError(f"Civic project '{project_id}' not found.")
            cur.execute(
                """
                INSERT INTO civic_project_items (
                    item_id, project_id, item_type, label, subtitle, lon, lat,
                    ref_id, notes, tags, metrics_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                RETURNING item_id, project_id, item_type, label, subtitle, lon, lat,
                          ref_id, notes, tags, metrics_json, created_at
                """,
                (
                    item_id,
                    project_id,
                    clean_type,
                    clean_label,
                    subtitle.strip() if subtitle and subtitle.strip() else None,
                    float(lon),
                    float(lat),
                    ref_id.strip() if ref_id and ref_id.strip() else None,
                    notes.strip(),
                    json.dumps(tags or []),
                    json.dumps(metrics or {}),
                ),
            )
            ir = cur.fetchone()
            cur.execute("UPDATE civic_projects SET updated_at = NOW() WHERE project_id = %s", (project_id,))
        conn.commit()
    return _serialize_item(ir)


def delete_civic_project_item(project_id: str, item_id: str, dsn: str | None = None) -> bool:
    """Remove a single saved item from a civic project."""
    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM civic_project_items
                WHERE project_id = %s AND item_id = %s
                RETURNING item_id
                """,
                (project_id, item_id),
            )
            deleted = cur.fetchone() is not None
            if deleted:
                cur.execute("UPDATE civic_projects SET updated_at = NOW() WHERE project_id = %s", (project_id,))
        conn.commit()
    return deleted


def render_civic_project_markdown(
    project_id: str,
    dsn: str | None = None,
    *,
    current_user_email: str | None = None,
    current_org_id: str | None = None,
) -> str:
    """Render a shareable Markdown Civic Project Brief for stakeholder distribution."""
    project = get_civic_project(
        project_id,
        dsn=dsn,
        current_user_email=current_user_email,
        current_org_id=current_org_id,
    )
    counts = {"site": 0, "neighbourhood": 0, "application": 0, "permit": 0}
    for item in project["items"]:
        it = item["item_type"]
        counts[it] = counts.get(it, 0) + 1

    lines: list[str] = [
        f"# Civic Project Brief — {project['name']}",
        "",
        f"- **Project ID:** `{project['project_id']}`",
        f"- **Ward Focus:** {project['ward_focus'] or 'Citywide Toronto'}",
        f"- **Saved Items:** {project['item_count']} (Sites: {counts['site']}, Neighbourhoods: {counts['neighbourhood']}, Planning Filings: {counts['application']}, Permits: {counts['permit']})",
        f"- **Exported:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
    ]
    if project["description"]:
        lines.extend(["", f"> {project['description']}"])

    lines.extend(
        [
            "",
            "## Saved Locations & Watchlist Records",
            "",
            "| Type | Label | Details | Coordinates | Planner Notes |",
            "|---|---|---|---|---|",
        ]
    )
    if not project["items"]:
        lines.append("| — | No items saved yet | — | — | Add sites or neighbourhoods from Toronto Civic Twin |")
    else:
        for item in project["items"]:
            label = str(item["label"]).replace("|", "\\|")
            subtitle = str(item.get("subtitle") or item.get("ref_id") or "—").replace("|", "\\|")
            notes = str(item.get("notes") or "—").replace("|", "\\|").replace("\n", " ")
            coords = f"{item['lat']:.5f}, {item['lon']:.5f}"
            lines.append(f"| {item['item_type'].title()} | {label} | {subtitle} | `{coords}` | {notes} |")

    lines.extend(
        [
            "",
            "---",
            "_Generated by **ASTER Civic Twin** (City of Toronto Open Data & PostGIS 3.5 Workbench)._",
            "",
        ]
    )
    return "\n".join(lines)


def watch_site_radius(
    *,
    lon: float,
    lat: float,
    label: str,
    radius_m: float = 500.0,
    frequency: str = "weekly",
    owner_email: str | None = None,
    org_id: str | None = None,
    dsn: str | None = None,
) -> dict[str, Any]:
    """One-click 500 m radius alert: pin site to 'Site Alerts (500 m)' & summarize nearby activity."""
    clean_label = (label or "").strip() or f"Toronto Site ({lat:.4f}, {lon:.4f})"
    clean_radius = max(100.0, min(2500.0, float(radius_m)))
    clean_freq = frequency.strip().lower() if frequency and frequency.strip().lower() in {"daily", "weekly"} else "weekly"
    x_m, y_m = TO_METRIC(float(lon), float(lat))

    with get_connection(dsn) as conn:
        ensure_project_tables(conn)
        with conn.cursor() as cur:
            # Resolve or create the user/team alert watchlist project idempotently
            if org_id:
                cur.execute(
                    """
                    SELECT project_id FROM civic_projects
                    WHERE name = 'Site Alerts (500 m)' AND org_id = %s
                    ORDER BY created_at ASC LIMIT 1
                    """,
                    (org_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT project_id FROM civic_projects
                    WHERE name = 'Site Alerts (500 m)' AND org_id IS NULL
                    ORDER BY created_at ASC LIMIT 1
                    """
                )
            row = cur.fetchone()
            if row:
                project_id = str(row["project_id"])
                cur.execute(
                    "UPDATE civic_projects SET alert_frequency = %s, updated_at = NOW() WHERE project_id = %s",
                    (clean_freq, project_id),
                )
            else:
                project_id = f"proj_{uuid.uuid4().hex[:10]}"
                vis = "org" if org_id else "team"
                cur.execute(
                    """
                    INSERT INTO civic_projects (
                        project_id, name, description, ward_focus,
                        owner_email, visibility, org_id, alert_frequency
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        project_id,
                        "Site Alerts (500 m)",
                        "Automated weekly digest watchlist for 500 m development, permit & CoA alerts.",
                        "Citywide Toronto",
                        owner_email,
                        vis,
                        org_id,
                        clean_freq,
                    ),
                )

            # Deduplicate if an alert pin within ~20 m already exists in this project
            cur.execute(
                """
                SELECT item_id, lon, lat
                FROM civic_project_items
                WHERE project_id = %s
                  AND ABS(lon - %s) < 0.00022
                  AND ABS(lat - %s) < 0.00018
                LIMIT 1
                """,
                (project_id, float(lon), float(lat)),
            )
            existing = cur.fetchone()
            already_watching = existing is not None
            if existing:
                item_id = str(existing["item_id"])
            else:
                item_id = f"item_{uuid.uuid4().hex[:10]}"
                cur.execute(
                    """
                    INSERT INTO civic_project_items (
                        item_id, project_id, item_type, label, subtitle, lon, lat,
                        notes, metrics_json
                    )
                    VALUES (%s, %s, 'site', %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        item_id,
                        project_id,
                        clean_label,
                        f"{int(round(clean_radius))} m {clean_freq} alert",
                        round(float(lon), 6),
                        round(float(lat), 6),
                        f"Auto-alert configured for new AIC filings, CoA hearings & permits within {int(round(clean_radius))} m.",
                        json.dumps({"alert_radius_m": clean_radius, "alert_frequency": clean_freq}),
                    ),
                )

            # Live spatial counts inside radius_m
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE status = 'Under Review')::int AS under_review_apps,
                    COUNT(*)::int AS total_apps
                FROM planning_applications
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), %s)
                """,
                (x_m, y_m, clean_radius),
            )
            app_cnt = cur.fetchone() or {"under_review_apps": 0, "total_apps": 0}

            cur.execute(
                """
                SELECT COUNT(*)::int AS active_permits
                FROM citywide_building_permits
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), %s)
                """,
                (x_m, y_m, clean_radius),
            )
            perm_cnt = cur.fetchone() or {"active_permits": 0}

            cur.execute(
                """
                SELECT COUNT(*)::int AS coa_24m
                FROM coa_decisions
                WHERE ST_DWithin(geom_2952, ST_SetSRID(ST_MakePoint(%s, %s), 2952), %s)
                  AND hearing_date >= (CURRENT_DATE - INTERVAL '24 months')
                """,
                (x_m, y_m, clean_radius),
            )
            coa_cnt = cur.fetchone() or {"coa_24m": 0}
        conn.commit()

    return {
        "project_id": project_id,
        "item_id": item_id,
        "already_watching": already_watching,
        "label": clean_label,
        "radius_m": int(round(clean_radius)),
        "frequency": clean_freq,
        "counts": {
            "under_review_apps": int(app_cnt["under_review_apps"] or 0),
            "total_apps": int(app_cnt["total_apps"] or 0),
            "active_permits": int(perm_cnt["active_permits"] or 0),
            "coa_24m": int(coa_cnt["coa_24m"] or 0),
        },
        "digest_preview_url": f"/v1/civic/projects/{project_id}/digest-preview",
    }
