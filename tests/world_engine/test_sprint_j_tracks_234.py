"""Sprint J Integration Tests: Tracks 2, 3 & 4
(OGC 3D Tiles 1.1 + glTF 2.0, Terrain Profile, GTA Expansion, Multi-Parcel Land Assembly,
 Extended Org Branding, Immutable Shareable Client Dossiers & 500 m Radius Alerts).
"""
from __future__ import annotations

import json
import math
import struct
import uuid

from fastapi.testclient import TestClient

from world_engine.api.main import app
from world_engine.core.workspace_auth import delete_user_by_email
from world_engine.db import get_connection


def _tile_coords(lon: float, lat: float, z: int) -> tuple[int, int]:
    n = 1 << z
    tx = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    ty = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return tx, ty


def test_track4_ogc_3dtiles_and_terrain_profile() -> None:
    client = TestClient(app)

    r_ts = client.get("/v1/3dtiles/toronto/tileset.json")
    assert r_ts.status_code == 200
    ts = r_ts.json()
    assert ts["asset"]["version"] == "1.1"
    leaves: list[dict] = []
    for c1 in ts["root"]["children"]:
        for c2 in c1["children"]:
            leaves.extend(c2["children"])
    assert len(leaves) > 100

    sample_uri = leaves[len(leaves) // 2]["content"]["uri"]
    r_glb = client.get(sample_uri)
    assert r_glb.status_code == 200
    blob = r_glb.content
    magic, ver, total_len = struct.unpack("<3I", blob[:12])
    assert magic == 0x46546C67
    assert ver == 2
    assert total_len == len(blob)
    jlen, jtype = struct.unpack("<2I", blob[12:20])
    assert jtype == 0x4E4F534A
    gjson = json.loads(blob[20 : 20 + jlen])
    assert gjson["asset"]["version"] == "2.0"
    assert gjson["accessors"][0]["count"] > 0

    r_prof = client.get("/v1/terrain/profile", params={"lon": -79.3984, "lat": 43.7068, "radius_m": 60})
    assert r_prof.status_code == 200
    prof = r_prof.json()
    assert prof["coverage_status"] == "verified_tin_grid"
    assert prof["center_m"] is not None
    assert prof["relief_m"] >= 0.0


def test_track4_gta_expansion_summary_search_tiles_and_dossier() -> None:
    client = TestClient(app)

    r_sum = client.get("/v1/gta/summary")
    assert r_sum.status_code == 200
    s = r_sum.json()
    assert s["total_municipalities"] == 25
    assert s["total_gta_apps"] >= 1800
    assert s["total_gta_addresses"] >= 800_000

    r_apps = client.get("/v1/gta/applications", params={"municipality": "Brampton", "limit": 10})
    assert r_apps.status_code == 200
    assert r_apps.json()["total_matching"] > 1000
    assert len(r_apps.json()["rows"]) == 10

    r_search = client.get("/v1/search", params={"q": "Brampton", "limit": 10})
    assert r_search.status_code == 200
    kinds = {item["kind"] for item in r_search.json()}
    assert any(k.startswith("gta_") for k in kinds)

    tx_m, ty_m = _tile_coords(-79.7624, 43.6858, 9)
    r_mvt_m = client.get(f"/v1/tiles/gta_municipalities/9/{tx_m}/{ty_m}.pbf")
    assert r_mvt_m.status_code == 200
    assert len(r_mvt_m.content) > 20

    tx_a, ty_a = _tile_coords(-79.7624, 43.6858, 11)
    r_mvt_a = client.get(f"/v1/tiles/gta_applications/11/{tx_a}/{ty_a}.pbf")
    assert r_mvt_a.status_code == 200
    assert len(r_mvt_a.content) > 20

    r_dos = client.get("/v1/civic/site-dossier", params={"lon": -79.7624, "lat": 43.6858})
    assert r_dos.status_code == 200
    dos = r_dos.json()
    assert dos["gta_context"] is not None
    assert dos["gta_context"]["name"] == "Brampton"


def test_track3_parcel_assembly_branding_shared_dossier_and_watch_radius() -> None:
    client = TestClient(app)

    # 1. Multi-Parcel Land Assembly (pick 2 nearby parcel centroids around Yonge & Eglinton)
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT parcel_id,
                       ST_X(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lon,
                       ST_Y(ST_Transform(ST_Centroid(geom_2952), 4326))::float AS lat
                FROM property_parcels
                WHERE ST_DWithin(geom_2952, ST_Transform(ST_SetSRID(ST_MakePoint(-79.3984, 43.7068), 4326), 2952), 160.0)
                  AND area_m2 BETWEEN 180 AND 8000
                ORDER BY area_m2 DESC
                LIMIT 2
                """
            )
            two = cur.fetchall()
    assert len(two) == 2

    r_asm = client.post(
        "/v1/civic/parcel-assembly",
        json={"points": [[float(two[0]["lon"]), float(two[0]["lat"])], [float(two[1]["lon"]), float(two[1]["lat"])]]},
    )
    assert r_asm.status_code == 200
    asm = r_asm.json()
    assert asm["parcel_count"] == 2
    assert asm["combined_area_m2"] > 300.0
    assert asm["merged_geometry_4326"] is not None
    assert len(asm["assembly_sha256"]) == 64

    # 2. Extended Branding & Immutable Shareable Client Dossier
    test_email = f"sprintj_{uuid.uuid4().hex[:8]}@example.com"
    created_share_id: str | None = None
    try:
        r_reg = client.post(
            "/v1/auth/register",
            json={
                "email": test_email,
                "password": "Password123!",
                "display_name": "Jordan Planner",
                "org_name": "Northline Urban",
                "role": "planner",
            },
        )
        assert r_reg.status_code == 200

        r_brand = client.patch(
            "/v1/org/branding",
            json={
                "brand_display_name": "Northline Strategies",
                "brand_logo_url": "https://example.com/northline.png",
                "brand_accent_hex": "#0f766e",
            },
        )
        assert r_brand.status_code == 200
        b_data = r_brand.json()
        assert b_data["brand_accent_hex"] == "#0f766e"
        assert b_data["brand_logo_url"] == "https://example.com/northline.png"

        r_dos = client.get("/v1/civic/site-dossier", params={"lon": -79.3984, "lat": 43.7068})
        assert r_dos.status_code == 200
        dossier = r_dos.json()

        r_share = client.post(
            "/v1/civic/shared-dossiers",
            json={
                "title": "2180 Yonge Client Brief",
                "lon": -79.3984,
                "lat": 43.7068,
                "payload": {"dossier": dossier, "assembly": asm},
                "brand": {
                    "firmName": "Northline Strategies",
                    "logoUrl": "https://example.com/northline.png",
                    "accentHex": "#0f766e",
                },
            },
        )
        assert r_share.status_code == 200
        created_share_id = r_share.json()["share_id"]

        r_get_share = client.get(f"/v1/civic/shared-dossiers/{created_share_id}")
        assert r_get_share.status_code == 200
        snap = r_get_share.json()
        assert snap["verified"] is True
        assert snap["brand"]["accentHex"] == "#0f766e"
        assert snap["payload"]["assembly"]["parcel_count"] == 2

        # 3. One-click 500 m radius watch (idempotent deduplication)
        r_w1 = client.post(
            "/v1/civic/watch-radius",
            json={"lon": -79.3984, "lat": 43.7068, "label": "Yonge & Eglinton Watch Test", "radius_m": 500},
        )
        assert r_w1.status_code == 200
        w1 = r_w1.json()
        assert w1["radius_m"] == 500
        assert w1["counts"]["total_apps"] > 0

        r_w2 = client.post(
            "/v1/civic/watch-radius",
            json={"lon": -79.3984, "lat": 43.7068, "label": "Yonge & Eglinton Watch Test", "radius_m": 500},
        )
        assert r_w2.status_code == 200
        assert r_w2.json()["already_watching"] is True
    finally:
        if created_share_id:
            with get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM shared_dossier_snapshots WHERE share_id = %s", (created_share_id,))
                conn.commit()
        delete_user_by_email(test_email)
