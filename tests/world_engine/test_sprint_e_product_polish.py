"""Product Polish Tests — Clean Road Facets, Data Freshness & PostGIS Project Watchlists.

Verifies:
  1. Cleaned road_sources (no `"false"`), canonical `road_source_categories`, and `freshness` metadata in summary.
  2. `GET /v1/civic/road-restrictions?source=...` filtering by normalized `source_category`.
  3. `GET /v1/civic/freshness` separation of official municipal datasets vs synthetic demo layers.
  4. Full PostGIS `/v1/civic/projects` CRUD lifecycle + Markdown brief export + cascading delete.
  5. `world_engine.ingest.refresh_open_data --check-only --json` offline audit script.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import json
import subprocess
import sys

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.civic_workbench import load_citywide_road_restrictions_cached

client = TestClient(app)


def test_road_facets_cleaned_and_categorized() -> None:
    load_citywide_road_restrictions_cached.cache_clear()
    res = client.get("/v1/civic/summary")
    assert res.status_code == 200
    body = res.json()

    facets = body["facets"]
    assert "false" not in [s.lower() for s in facets["road_sources"]]
    cats = facets["road_source_categories"]
    assert len(cats) >= 3
    assert all(c["value"] and c["count"] > 0 for c in cats)

    top_cat = cats[0]["value"]
    filtered = client.get("/v1/civic/road-restrictions", params={"source": top_cat, "limit": 10})
    assert filtered.status_code == 200
    fbody = filtered.json()
    assert fbody["total_matching"] == cats[0]["count"]
    assert all(row["source_category"] == top_cat for row in fbody["rows"])


def test_civic_freshness_separates_official_and_synthetic() -> None:
    res = client.get("/v1/civic/freshness")
    assert res.status_code == 200
    body = res.json()
    assert body["summary_as_of"]
    official_keys = {d["key"] for d in body["official_datasets"]}
    assert "planning_applications" in official_keys
    assert "citywide_building_permits" in official_keys
    assert all(d["provenance_tier"] == "official_open_data" for d in body["official_datasets"])

    synthetic_keys = {d["key"] for d in body["synthetic_layers"]}
    assert "subsurface_pipeline_demo" in synthetic_keys
    assert all(d["provenance_tier"] == "synthetic_demo" for d in body["synthetic_layers"])


def test_civic_project_watchlist_postgis_lifecycle() -> None:
    created_resp = client.post(
        "/v1/civic/projects",
        json={
            "name": "Sprint E Midtown Watchlist",
            "description": "QA verification watchlist",
            "ward_focus": "Toronto-St. Paul's",
        },
    )
    assert created_resp.status_code == 200
    proj = created_resp.json()
    pid = proj["project_id"]
    assert proj["item_count"] == 0

    try:
        add_site = client.post(
            f"/v1/civic/projects/{pid}/items",
            json={
                "item_type": "site",
                "label": "2200 Yonge St",
                "subtitle": "Yonge-Eglinton · CR 4.5",
                "lon": -79.3984,
                "lat": 43.7068,
                "notes": "Verify height headroom and nearby transit closures",
            },
        )
        assert add_site.status_code == 200
        site_item = add_site.json()

        add_nb = client.post(
            f"/v1/civic/projects/{pid}/items",
            json={
                "item_type": "neighbourhood",
                "label": "Yonge-Eglinton (#100)",
                "lon": -79.399,
                "lat": 43.707,
                "ref_id": "100",
                "notes": "Priority growth node",
            },
        )
        assert add_nb.status_code == 200

        detail = client.get(f"/v1/civic/projects/{pid}")
        assert detail.status_code == 200
        assert detail.json()["item_count"] == 2

        brief_md = client.get(f"/v1/civic/projects/{pid}/brief.md")
        assert brief_md.status_code == 200
        assert "Sprint E Midtown Watchlist" in brief_md.text
        assert "2200 Yonge St" in brief_md.text
        assert "Yonge-Eglinton (#100)" in brief_md.text

        del_item = client.delete(f"/v1/civic/projects/{pid}/items/{site_item['item_id']}")
        assert del_item.status_code == 200
        assert client.get(f"/v1/civic/projects/{pid}").json()["item_count"] == 1
    finally:
        del_proj = client.delete(f"/v1/civic/projects/{pid}")
        assert del_proj.status_code == 200
        assert client.get(f"/v1/civic/projects/{pid}").status_code == 404


def test_refresh_open_data_cli_check_only() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "world_engine.ingest.refresh_open_data", "--check-only", "--json"],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(proc.stdout)
    assert payload["status"] == "ok"
    assert len(payload["official_datasets"]) >= 5
    assert payload["local_files"]["roads_latest_json"]["exists"] is True
