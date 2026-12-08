"""Grounded Natural-Language Toronto Civic Copilot (Zero Hallucination).

Parses natural-language urban planning, transit, permitting, and parcel queries
into deterministic PostGIS & Open Data lookups across:
  - Side-by-side site comparisons
  - 158 Toronto Neighbourhood rankings
  - Live TTC GTFS-RT alerts/vehicles, Road Restrictions & 336 RESCU cameras
  - 192,048 Citywide Active Building Permits
  - 25,760 AIC Development Applications
  - Citywide Site Dossiers (Zoning By-law 569-2013, Massing, 2023 LiDAR)

Every metric and record returned is backed directly by verified SQL/API outputs.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import re
from typing import Any

from world_engine.core.civic_workbench import (
    compare_citywide_sites,
    get_citywide_site_dossier,
    list_toronto_neighbourhoods,
    query_citywide_permits,
    query_citywide_road_restrictions,
    query_planning_applications,
)
from world_engine.core.live_transit import get_live_ttc_feed
from world_engine.core.traffic_cameras import query_traffic_cameras
from world_engine.core.unified_ontology import unified_search

_APP_TYPE_LABELS = {
    "OZ": "Official Plan & Rezoning",
    "SA": "Site Plan Approval",
    "CD": "Plan of Condominium",
    "SB": "Plan of Subdivision",
    "PL": "Part Lot Control",
}

_WARD_ALIASES: list[str] = [
    "Beaches-East York",
    "Davenport",
    "Don Valley East",
    "Don Valley North",
    "Don Valley West",
    "Eglinton-Lawrence",
    "Etobicoke Centre",
    "Etobicoke North",
    "Etobicoke-Lakeshore",
    "Humber River-Black Creek",
    "Parkdale-High Park",
    "Scarborough Centre",
    "Scarborough North",
    "Scarborough Southwest",
    "Scarborough-Agincourt",
    "Scarborough-Guildwood",
    "Scarborough-Rouge Park",
    "Spadina-Fort York",
    "Toronto Centre",
    "Toronto-Danforth",
    "Toronto-St. Paul's",
    "University-Rosedale",
    "Willowdale",
    "York Centre",
    "York South-Weston",
]

_AREA_KEYWORDS = [
    "scarborough",
    "etobicoke",
    "north york",
    "willowdale",
    "york",
    "downtown",
    "midtown",
    "yonge",
    "eglinton",
    "bloor",
    "spadina",
    "king",
    "queen",
    "waterfront",
    "annex",
    "rosedale",
    "danforth",
    "beaches",
    "parkdale",
    "davenport",
    "junction",
    "liberty",
]


def _extract_location_phrase(text: str) -> str:
    cleaned = re.sub(
        r"\b(show|tell me about|what is|zoning|height|for|at|on|in|check|inspect|lookup|look up|search|find|site|parcel|address|dossier|nearby)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    cleaned = " ".join(cleaned.split()).strip(" ?.!,'\"")
    return cleaned or text.strip(" ?.!,'\"")


def _handle_compare(question: str, dsn: str | None) -> dict[str, Any]:
    body = re.sub(r"^.*?\bcompare\b", "", question, flags=re.IGNORECASE).strip()
    parts = [p.strip(" ?.!,'\"") for p in re.split(r"\b(?:and|vs\.?|versus|with)\b|,", body, flags=re.IGNORECASE) if p.strip()]

    resolved_inputs: list[dict[str, Any]] = []
    seen_coords: set[tuple[float, float]] = set()
    for part in parts[:4]:
        matches = unified_search(part, limit=3, dsn=dsn)
        picked = next((m for m in matches if m.kind == "address"), matches[0] if matches else None)
        if not picked:
            continue
        key = (round(picked.lon, 4), round(picked.lat, 4))
        if key in seen_coords:
            continue
        seen_coords.add(key)
        resolved_inputs.append({"lon": picked.lon, "lat": picked.lat, "label": picked.label})

    if len(resolved_inputs) < 2:
        return {
            "question": question,
            "intent": "compare_sites",
            "answer_summary": (
                "I need at least two Toronto addresses or landmarks to compare (for example: "
                "\"Compare 2200 Yonge St and 100 Queen St W\")."
            ),
            "citations": [],
            "records": [],
            "map_action": None,
            "suggested_followups": [
                "Compare 2200 Yonge St and 100 Queen St W",
                "Which neighbourhoods lead in active construction value?",
            ],
        }

    comp = compare_citywide_sites(resolved_inputs, dsn=dsn)
    sites = comp["sites"]
    best_headroom = max(sites, key=lambda s: s["height_headroom_m"] if s["height_headroom_m"] is not None else -999.0)
    summary_bits = []
    for s in sites:
        z = s["zoning"]["zn_zone"] or "No Zone"
        cap = f"{s['zoning']['height_cap_m']}m" if s["zoning"]["height_cap_m"] is not None else "No cap"
        summary_bits.append(f"{s['display_label']} ({z}, cap {cap}, {s['under_review_apps_count']} under review)")

    return {
        "question": question,
        "intent": "compare_sites",
        "answer_summary": (
            f"Compared {comp['count']} Toronto sites: " + " vs. ".join(summary_bits) + ". "
            f"{best_headroom['display_label']} shows the highest zoning height room among the compared parcels."
        ),
        "citations": [
            {
                "label": s["display_label"],
                "value": f"{s['zoning']['zn_zone'] or 'Outside Zone'} · Cap {s['zoning']['height_cap_m'] or '—'} m",
                "source": "By-law 569-2013 & PostGIS",
            }
            for s in sites
        ],
        "records": [
            {
                "kind": "site",
                "label": s["display_label"],
                "subtitle": f"{s['neighbourhood_name'] or s['ward_name'] or 'Toronto'} · {s['zoning']['zn_zone'] or 'No Zone'} · {s['nearby_apps_count']} nearby apps",
                "lon": s["lon"],
                "lat": s["lat"],
                "ref_id": None,
            }
            for s in sites
        ],
        "map_action": {
            "type": "compare",
            "sites": resolved_inputs,
        },
        "suggested_followups": [
            "Show under-review rezoning applications in Midtown",
            "Which neighbourhoods lead in new dwelling units created?",
        ],
    }


def _handle_top_neighbourhoods(question: str, dsn: str | None) -> dict[str, Any]:
    q_low = question.lower()
    metric = "under_review_apps"
    metric_label = "under-review development applications"
    if any(k in q_low for k in ("cost", "value", "construction", "dollar", "investment", "billion", "million")):
        metric = "est_const_cost_m"
        metric_label = "estimated construction permit value ($M)"
    elif any(k in q_low for k in ("unit", "housing", "dwelling", "home")):
        metric = "dwelling_units_created"
        metric_label = "new dwelling units created"
    elif any(k in q_low for k in ("permit", "building")):
        metric = "active_permits"
        metric_label = "active building permits"
    elif any(k in q_low for k in ("road", "closure", "traffic")):
        metric = "high_impact_roads_count"
        metric_label = "high-impact road closures"

    res = list_toronto_neighbourhoods(sort_by=metric, dsn=dsn)
    top5 = res["rows"][:5]
    leader = top5[0] if top5 else None
    leader_val = (
        f"${leader['est_const_cost_m']:,.1f}M"
        if leader and metric == "est_const_cost_m"
        else str(leader[metric]) if leader else "—"
    )

    return {
        "question": question,
        "intent": "top_neighbourhoods",
        "answer_summary": (
            f"Across all {res['total']} City of Toronto neighbourhoods ranked by {metric_label}, "
            f"{leader['area_name']} leads at {leader_val}, followed by "
            + ", ".join(nb["area_name"] for nb in top5[1:4])
            + "."
            if leader
            else "No neighbourhood records returned."
        ),
        "citations": [
            {
                "label": nb["area_name"],
                "value": (
                    f"${nb['est_const_cost_m']:,.1f}M · {nb['active_permits']:,} permits"
                    if metric == "est_const_cost_m"
                    else f"{nb[metric]:,} ({nb['under_review_apps']} under review)"
                ),
                "source": "158 Official Neighbourhoods",
            }
            for nb in top5
        ],
        "records": [
            {
                "kind": "neighbourhood",
                "label": f"{nb['area_name']} (#{nb['area_code']})",
                "subtitle": f"{nb['under_review_apps']} under review · {nb['active_permits']:,} active permits · ${nb['est_const_cost_m']:,.1f}M · +{nb['dwelling_units_created']:,} units",
                "lon": nb["centroid_lon"],
                "lat": nb["centroid_lat"],
                "ref_id": nb["area_code"],
            }
            for nb in top5
        ],
        "map_action": {
            "type": "choropleth",
            "tab": "neighbourhoods",
            "metric": metric if metric in ("under_review_apps", "active_permits", "est_const_cost_m", "high_impact_roads_count") else "active_permits",
        },
        "suggested_followups": [
            "Show active TTC service alerts and high-impact road closures",
            "Show high-value excavation building permits",
        ],
    }


def _handle_mobility(question: str, dsn: str | None) -> dict[str, Any]:
    q_low = question.lower()
    roads = query_citywide_road_restrictions(impact="High", limit=6)
    cams = query_traffic_cameras(limit=6, dsn=dsn)
    try:
        ttc = get_live_ttc_feed()
    except Exception:
        ttc = {"live_status": "fallback_unavailable", "total_vehicles": 0, "total_alerts": 0, "alerts": []}

    sub_tab = "ttc" if any(k in q_low for k in ("ttc", "bus", "streetcar", "subway", "transit", "delay", "alert")) else (
        "cameras" if "camera" in q_low or "cam" in q_low else "closures"
    )

    records: list[dict[str, Any]] = []
    if sub_tab == "cameras":
        for c in cams["rows"][:5]:
            records.append(
                {
                    "kind": "camera",
                    "label": c["name"],
                    "subtitle": f"RESCU Cam #{c['number']} · {c.get('district') or 'Toronto'}",
                    "lon": c["lon"],
                    "lat": c["lat"],
                    "ref_id": c["camera_id"],
                }
            )
    else:
        for rr in roads["rows"][:5]:
            records.append(
                {
                    "kind": "road",
                    "label": rr["road"],
                    "subtitle": f"{rr['max_impact']} Impact · {rr['name']} ({rr['schedule']})",
                    "lon": rr["lon"],
                    "lat": rr["lat"],
                    "ref_id": rr["id"],
                }
            )

    ttc_desc = (
        f"{ttc['total_vehicles']:,} live TTC surface vehicles & {ttc['total_alerts']} active service alerts streaming via GTFS-RT"
        if ttc.get("live_status") == "live"
        else "Live TTC GTFS-RT feed currently offline (check scheduled GTFS playback)"
    )

    return {
        "question": question,
        "intent": "mobility_status",
        "answer_summary": (
            f"Toronto mobility status: {roads['total_matching']} high-impact road closures active, "
            f"{cams['total']} RESCU traffic cameras connected, and {ttc_desc}."
        ),
        "citations": [
            {"label": "High-Impact Closures", "value": f"{roads['total_matching']:,}", "source": "Road Restrictions XML v3"},
            {"label": "RESCU Traffic Cameras", "value": f"{cams['total']:,}", "source": "Toronto Open Data"},
            {"label": "Live TTC GTFS-RT", "value": f"{ttc['total_vehicles']:,} vehicles / {ttc['total_alerts']} alerts", "source": "bustime.ttc.ca"},
        ],
        "records": records,
        "map_action": {
            "type": "open_tab",
            "tab": "roads",
            "roadsSubTab": sub_tab,
        },
        "suggested_followups": [
            "Show under-review rezoning applications in Toronto Centre",
            "Compare 2200 Yonge St and 100 Queen St W",
        ],
    }


def _handle_permits(question: str, dsn: str | None) -> dict[str, Any]:
    q_low = question.lower()
    gd_only = any(k in q_low for k in ("excavation", "demolition", "shoring", "dig", "foundation", "new build"))
    min_cost = 5_000_000.0 if any(k in q_low for k in ("major", "high-value", "large", "million")) else None
    area_match = next((kw for kw in _AREA_KEYWORDS if kw in q_low), None)

    res = query_citywide_permits(
        q=area_match,
        ground_disturbance_only=gd_only,
        min_cost=min_cost,
        limit=6,
        dsn=dsn,
    )
    rows = res["rows"]
    return {
        "question": question,
        "intent": "permits_search",
        "answer_summary": (
            f"Found {res['total_matching']:,} matching Active Building Permits representing "
            f"${res['total_est_cost_m']:,.1f}M in estimated construction value and "
            f"+{res['total_dwelling_units_created']:,} new dwelling units."
        ),
        "citations": [
            {"label": "Matching Permits", "value": f"{res['total_matching']:,}", "source": "Active Building Permits"},
            {"label": "Est. Construction Value", "value": f"${res['total_est_cost_m']:,.1f}M", "source": "PostGIS Permits"},
            {"label": "New Units Created", "value": f"+{res['total_dwelling_units_created']:,}", "source": "PostGIS Permits"},
        ],
        "records": [
            {
                "kind": "permit",
                "label": f"{r['address'] or r['permit_num']}",
                "subtitle": (
                    f"{r['permit_type']} · {r['status']} · "
                    + (f"${r['est_const_cost'] / 1_000_000:.1f}M" if r["est_const_cost"] else "Value N/R")
                ),
                "lon": float(r["lon"]),
                "lat": float(r["lat"]),
                "ref_id": r["permit_num"],
            }
            for r in rows
            if r.get("lon") is not None and r.get("lat") is not None
        ],
        "map_action": {
            "type": "open_permits",
            "tab": "applications",
            "pipelineView": "permits",
            "groundDisturbanceOnly": gd_only,
        },
        "suggested_followups": [
            "Which neighbourhoods lead in active construction value?",
            "Show under-review rezoning applications in Scarborough",
        ],
    }


def _handle_planning_apps(question: str, dsn: str | None) -> dict[str, Any]:
    q_low = question.lower()
    exact_ward = next((w for w in _WARD_ALIASES if w.lower() in q_low), None)
    area_kw = None if exact_ward else next((kw for kw in _AREA_KEYWORDS if kw in q_low), None)

    app_type: str | None = None
    if any(k in q_low for k in ("rezoning", "official plan", "oz ")):
        app_type = "OZ"
    elif "site plan" in q_low or " sa " in q_low:
        app_type = "SA"
    elif "condominium" in q_low or "condo" in q_low:
        app_type = "CD"
    elif "subdivision" in q_low:
        app_type = "SB"

    status: str | None = "Under Review" if ("under review" in q_low or "active" in q_low or "pending" in q_low) else None
    res = query_planning_applications(
        q=area_kw,
        ward=exact_ward,
        status=status,
        app_type=app_type,
        limit=6,
        dsn=dsn,
    )
    rows = res["rows"]
    scope_parts = [
        status or "All statuses",
        _APP_TYPE_LABELS[app_type] if app_type else "All filing types",
        exact_ward or (area_kw.title() if area_kw else "Citywide Toronto"),
    ]
    return {
        "question": question,
        "intent": "planning_search",
        "answer_summary": (
            f"Found {res['total_matching']:,} City of Toronto AIC planning applications "
            f"({' · '.join(scope_parts)})."
        ),
        "citations": [
            {"label": "Matching Applications", "value": f"{res['total_matching']:,}", "source": "Toronto AIC Open Data"},
            {"label": "Filter Scope", "value": " · ".join(scope_parts), "source": "PostGIS Filter"},
        ],
        "records": [
            {
                "kind": "application",
                "label": r["address"] or r["application_num"],
                "subtitle": f"{_APP_TYPE_LABELS.get(r['application_type'] or '', r['application_type'] or 'Filing')} · {r['status'] or 'Recorded'} · {r['ward_name'] or 'Toronto'}",
                "lon": float(r["lon"]),
                "lat": float(r["lat"]),
                "ref_id": r["application_num"],
            }
            for r in rows
        ],
        "map_action": {
            "type": "filter_apps",
            "tab": "applications",
            "pipelineView": "apps",
            "ward": exact_ward or "",
            "status": status or "",
            "appType": app_type or "",
        },
        "suggested_followups": [
            "Which neighbourhoods lead in under-review applications?",
            "Show active excavation building permits",
        ],
    }


def _handle_site_lookup(question: str, dsn: str | None) -> dict[str, Any]:
    phrase = _extract_location_phrase(question)
    hits = unified_search(phrase, limit=4, dsn=dsn)
    top = next((h for h in hits if h.kind == "address"), hits[0] if hits else None)
    if not top:
        return _handle_planning_apps(question, dsn)

    dossier = get_citywide_site_dossier(lon=top.lon, lat=top.lat, dsn=dsn)
    addr = dossier["matched_address"] or top.label
    z = dossier["zoning"]["zn_zone"] or "Outside zoning layer"
    cap = f"{dossier['zoning']['height_cap_m']} m" if dossier["zoning"]["height_cap_m"] is not None else "No fixed overlay"
    fsi = f"{dossier['zoning']['fsi_total']}×" if dossier["zoning"]["fsi_total"] is not None else "N/S"
    elev = (
        f"{dossier['lidar_elevation']['elevation_cgvd2013_m']:.1f} m"
        if dossier["lidar_elevation"]["elevation_cgvd2013_m"] is not None
        else "N/S"
    )
    apps_n = len(dossier["nearby_applications"])
    permits_n = len(dossier.get("nearby_permits") or [])
    cams_n = len(dossier.get("nearby_traffic_cameras") or [])

    return {
        "question": question,
        "intent": "site_lookup",
        "answer_summary": (
            f"{addr} ({dossier.get('neighbourhood_name') or dossier.get('ward_name') or 'Toronto'}): "
            f"Zoned {z} (max height {cap}, FSI {fsi}), LiDAR elevation {elev}, "
            f"{apps_n} planning filings within 350 m, {permits_n} active permits within 150 m, and {cams_n} nearby RESCU cameras."
        ),
        "citations": [
            {"label": "Zoning & Height Cap", "value": f"{z} · {cap}", "source": "By-law 569-2013"},
            {"label": "Ground Elevation", "value": f"{elev} (CGVD2013)", "source": "2023 Bare-Earth LiDAR"},
            {"label": "Nearby Activity", "value": f"{apps_n} apps · {permits_n} permits", "source": "PostGIS Spatial Join"},
        ],
        "records": [
            {
                "kind": "site",
                "label": addr,
                "subtitle": f"{z} · Cap {cap} · {dossier.get('neighbourhood_name') or 'City of Toronto'}",
                "lon": dossier["lon"],
                "lat": dossier["lat"],
                "ref_id": None,
            }
        ],
        "map_action": {
            "type": "inspect_site",
            "lon": dossier["lon"],
            "lat": dossier["lat"],
            "label": addr,
        },
        "suggested_followups": [
            f"Compare {addr} and 100 Queen St W",
            "Show high-impact road closures and live TTC status",
        ],
    }


def ask_civic_copilot(question: str, dsn: str | None = None) -> dict[str, Any]:
    """Answer a civic question strictly from live PostGIS & Toronto Open Data."""
    clean_q = " ".join((question or "").split()).strip()
    if len(clean_q) < 3:
        raise ValueError("Please ask a question with at least 3 characters.")
    q_low = clean_q.lower()

    if "compare" in q_low and any(sep in q_low for sep in (" and ", " vs ", " versus ", ",")):
        return _handle_compare(clean_q, dsn)

    if any(k in q_low for k in ("neighbourhood", "neighborhood", "which area", "top area")) and any(
        k in q_low for k in ("top", "most", "highest", "largest", "busiest", "lead", "which", "rank")
    ):
        return _handle_top_neighbourhoods(clean_q, dsn)

    if any(k in q_low for k in ("ttc", "bus", "streetcar", "subway", "traffic camera", "camera", "road closure", "closures", "delays")):
        return _handle_mobility(clean_q, dsn)

    if any(k in q_low for k in ("permit", "permits", "excavation", "construction value", "dwelling unit")):
        return _handle_permits(clean_q, dsn)

    if any(
        k in q_low
        for k in (
            "rezoning",
            "site plan",
            "application",
            "applications",
            "filing",
            "under review",
            "official plan",
            "subdivision",
            "condominium",
        )
    ) or any(w.lower() in q_low for w in _WARD_ALIASES):
        return _handle_planning_apps(clean_q, dsn)

    return _handle_site_lookup(clean_q, dsn)
