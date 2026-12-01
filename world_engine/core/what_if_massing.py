"""3D What-If Proposed Tower Massing Engine.

Places a hypothetical proposed building massing volume (width_m x depth_m x height_m)
in EPSG:2952 without mutating official baseline observations, checks parcel footprint
overlap (replaced low-rise structures), evaluates pipeline right-of-way / 30m / PIR /
200m proximity, and computes exact before-vs-after CSA Z662 Class Location and corridor
density metrics. Always badged 'HYPOTHETICAL'.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from pydantic import BaseModel
from pyproj import Transformer
from shapely.affinity import rotate
from shapely.geometry import box
from shapely.ops import transform

from world_engine.config import (
    CLASS4_HEIGHT_PROXY_M,
    CSA_Z662_CORRIDOR_M,
    DEFAULT_SNAPSHOT_ID,
    DEFAULT_TENANT_ID,
    DISPLAY_SRID,
    METRIC_SRID,
    PERMIT_CRITICAL_RADIUS_M,
    TOOL_VERSION,
    YONGE_EGLINTON_PILOT,
)
from world_engine.core.pipeline_audit import compute_recommended_class
from world_engine.core.terrain_elevation import sample_lidar_elevation
from world_engine.db import get_connection

TO_METRIC = Transformer.from_crs(f"EPSG:{DISPLAY_SRID}", f"EPSG:{METRIC_SRID}", always_xy=True).transform
TO_DISPLAY = Transformer.from_crs(f"EPSG:{METRIC_SRID}", f"EPSG:{DISPLAY_SRID}", always_xy=True).transform


class ProposedMassingResult(BaseModel):
    scenario_id: str
    badge: str
    label: str
    snapshot_id: str
    segment_id: str
    tenant_id: str
    lon: float
    lat: float
    width_m: float
    depth_m: float
    height_m: float
    rotation_deg: float
    footprint_area_m2: float
    estimated_four_plus_storeys: bool
    replaced_existing_buildings: int
    replaced_four_plus_buildings: int
    distance_to_pipeline_m: float
    encroaches_30m_critical_zone: bool
    inside_pir: bool
    inside_200m_corridor: bool
    baseline_buildings_200m: int
    scenario_buildings_200m: int
    baseline_four_plus_200m: int
    scenario_four_plus_200m: int
    baseline_buildings_pir: int
    scenario_buildings_pir: int
    baseline_class_location: int
    scenario_class_location: int
    triggers_class_upgrade: bool
    zoning_code: str | None = None
    zoning_height_cap_m: float | None = None
    exceeds_zoning_height_cap: bool | None = None
    height_over_cap_m: float | None = None
    ground_elevation_cgvd2013_m: float | None = None
    proposed_feature_4326: dict[str, Any]
    tool_version: str
    input_hash_sha256: str
    disclosures: list[str]


def simulate_proposed_massing(
    *,
    lon: float,
    lat: float,
    width_m: float = 38.0,
    depth_m: float = 28.0,
    height_m: float = 115.0,
    rotation_deg: float = 16.0,
    label: str = "Hypothetical 35-Storey Transit Tower",
    segment_id: str,
    snapshot_id: str = DEFAULT_SNAPSHOT_ID,
    tenant_id: str = DEFAULT_TENANT_ID,
    persist: bool = True,
    dsn: str | None = None,
) -> ProposedMassingResult:
    """Evaluate a hypothetical proposed 3D building massing against baseline city + pipeline corridor."""
    if not (
        YONGE_EGLINTON_PILOT.west - 0.02 <= lon <= YONGE_EGLINTON_PILOT.east + 0.02
        and YONGE_EGLINTON_PILOT.south - 0.02 <= lat <= YONGE_EGLINTON_PILOT.north + 0.02
    ):
        raise ValueError("Proposed massing anchor must lie within or adjacent to the Yonge-Eglinton pilot bounds.")
    if not (5.0 <= width_m <= 250.0 and 5.0 <= depth_m <= 250.0 and 3.0 <= height_m <= 400.0):
        raise ValueError("Dimensions out of bounds (width/depth: 5–250 m, height: 3–400 m).")

    cx, cy = TO_METRIC(lon, lat)
    rect_2952 = box(cx - width_m / 2.0, cy - depth_m / 2.0, cx + width_m / 2.0, cy + depth_m / 2.0)
    if abs(rotation_deg) > 0.01:
        rect_2952 = rotate(rect_2952, rotation_deg, origin="centroid")
    rect_4326 = transform(TO_DISPLAY, rect_2952)
    is_four_plus = height_m >= CLASS4_HEIGHT_PROXY_M

    with get_connection(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT segment_id, pir_m, ST_AsText(ST_Force2D(geom_3d_2952)) AS pipe_wkt
                FROM pipeline_segments
                WHERE segment_id = %s AND snapshot_id = %s AND tenant_id = %s
                """,
                (segment_id, snapshot_id, tenant_id),
            )
            seg = cur.fetchone()
            if not seg:
                raise KeyError(f"Pipeline segment {segment_id} not found for tenant {tenant_id}")

            pir_m = float(seg["pir_m"])
            pipe_wkt = str(seg["pipe_wkt"])
            prop_wkt = rect_2952.wkt

            # Distance & zone inclusion for the proposed footprint
            cur.execute(
                """
                SELECT
                    ROUND(ST_Distance(ST_GeomFromText(%s, 2952), ST_GeomFromText(%s, 2952))::numeric, 2)::float AS dist_m,
                    ST_DWithin(ST_GeomFromText(%s, 2952), ST_GeomFromText(%s, 2952), %s) AS in_30m,
                    ST_DWithin(ST_GeomFromText(%s, 2952), ST_GeomFromText(%s, 2952), %s) AS in_pir,
                    ST_DWithin(ST_GeomFromText(%s, 2952), ST_GeomFromText(%s, 2952), %s) AS in_200m
                """,
                (
                    prop_wkt,
                    pipe_wkt,
                    prop_wkt,
                    pipe_wkt,
                    PERMIT_CRITICAL_RADIUS_M,
                    prop_wkt,
                    pipe_wkt,
                    pir_m,
                    prop_wkt,
                    pipe_wkt,
                    CSA_Z662_CORRIDOR_M,
                ),
            )
            z = cur.fetchone()

            # Baseline corridor counts AND overlapping existing buildings that would be replaced by the new footprint
            cur.execute(
                """
                WITH pipe AS (SELECT ST_GeomFromText(%s, 2952) AS g),
                     prop AS (SELECT ST_GeomFromText(%s, 2952) AS g)
                SELECT
                    COUNT(*) FILTER (WHERE ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s))::int AS base_b200,
                    COUNT(*) FILTER (
                        WHERE ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s) AND b.estimated_four_plus_storeys
                    )::int AS base_fp200,
                    COUNT(*) FILTER (WHERE ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s))::int AS base_bpir,
                    COUNT(*) FILTER (WHERE ST_Intersects(b.footprint_2952, (SELECT g FROM prop)))::int AS replaced_all,
                    COUNT(*) FILTER (
                        WHERE ST_Intersects(b.footprint_2952, (SELECT g FROM prop)) AND b.estimated_four_plus_storeys
                    )::int AS replaced_fp,
                    COUNT(*) FILTER (
                        WHERE ST_Intersects(b.footprint_2952, (SELECT g FROM prop))
                          AND ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s)
                    )::int AS replaced_in_200m,
                    COUNT(*) FILTER (
                        WHERE ST_Intersects(b.footprint_2952, (SELECT g FROM prop))
                          AND ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s)
                          AND b.estimated_four_plus_storeys
                    )::int AS replaced_fp_in_200m,
                    COUNT(*) FILTER (
                        WHERE ST_Intersects(b.footprint_2952, (SELECT g FROM prop))
                          AND ST_DWithin(b.footprint_2952, (SELECT g FROM pipe), %s)
                    )::int AS replaced_in_pir
                FROM buildings_3d b
                WHERE b.snapshot_id = %s
                """,
                (
                    pipe_wkt,
                    prop_wkt,
                    CSA_Z662_CORRIDOR_M,
                    CSA_Z662_CORRIDOR_M,
                    pir_m,
                    CSA_Z662_CORRIDOR_M,
                    CSA_Z662_CORRIDOR_M,
                    pir_m,
                    snapshot_id,
                ),
            )
            cnts = cur.fetchone()

            zoning_code: str | None = None
            zoning_cap_m: float | None = None
            try:
                cur.execute(
                    """
                    SELECT zn_zone
                    FROM zoning_areas
                    WHERE ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                    ORDER BY ST_Area(ST_Intersection(geom_2952, ST_GeomFromText(%s, 2952))) DESC
                    LIMIT 1
                    """,
                    (prop_wkt, prop_wkt),
                )
                zr = cur.fetchone()
                if zr:
                    zoning_code = str(zr["zn_zone"])
                cur.execute(
                    """
                    SELECT ht_label_m
                    FROM zoning_height_overlays
                    WHERE ST_Intersects(geom_2952, ST_GeomFromText(%s, 2952))
                    ORDER BY ht_label_m DESC NULLS LAST
                    LIMIT 1
                    """,
                    (prop_wkt,),
                )
                hr = cur.fetchone()
                if hr and hr["ht_label_m"] is not None:
                    zoning_cap_m = float(hr["ht_label_m"])
            except Exception:
                conn.rollback()

    exceeds_cap: bool | None = None
    over_cap_m: float | None = None
    if zoning_cap_m is not None:
        exceeds_cap = height_m > zoning_cap_m
        over_cap_m = round(height_m - zoning_cap_m, 2)

    lidar = sample_lidar_elevation(lon, lat)

    in_200m = bool(z["in_200m"])
    in_pir = bool(z["in_pir"])
    in_30m = bool(z["in_30m"])
    dist_m = float(z["dist_m"])

    base_b200 = int(cnts["base_b200"])
    base_fp200 = int(cnts["base_fp200"])
    base_bpir = int(cnts["base_bpir"])

    scen_b200 = base_b200 - int(cnts["replaced_in_200m"]) + (1 if in_200m else 0)
    scen_fp200 = base_fp200 - int(cnts["replaced_fp_in_200m"]) + (1 if (in_200m and is_four_plus) else 0)
    scen_bpir = base_bpir - int(cnts["replaced_in_pir"]) + (1 if in_pir else 0)

    base_class = compute_recommended_class(base_b200, base_fp200)
    scen_class = compute_recommended_class(scen_b200, scen_fp200)

    input_hash = hashlib.sha256(
        json.dumps(
            {
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "width_m": round(width_m, 2),
                "depth_m": round(depth_m, 2),
                "height_m": round(height_m, 2),
                "rotation_deg": round(rotation_deg, 2),
                "segment_id": segment_id,
                "snapshot_id": snapshot_id,
                "tenant_id": tenant_id,
                "tool_version": TOOL_VERSION,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    scenario_id = f"massing-{uuid.uuid4().hex[:10]}"
    proposed_feature_4326 = {
        "type": "Feature",
        "id": f"hypothetical:{scenario_id}",
        "properties": {
            "scenario_id": scenario_id,
            "badge": "HYPOTHETICAL",
            "label": label,
            "height_m": height_m,
            "width_m": width_m,
            "depth_m": depth_m,
            "distance_to_pipeline_m": dist_m,
            "inside_pir": in_pir,
            "encroaches_30m_critical_zone": in_30m,
        },
        "geometry": rect_4326.__geo_interface__,
    }

    if persist:
        with get_connection(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO scenarios (scenario_id, baseline_snapshot_id, tenant_id, scenario_type, title, assumptions)
                    VALUES (%s, %s, %s, 'proposed_massing', %s, %s::jsonb)
                    """,
                    (
                        scenario_id,
                        snapshot_id,
                        tenant_id,
                        f"HYPOTHETICAL: {label} ({height_m}m)",
                        json.dumps(
                            {
                                "badge": "HYPOTHETICAL",
                                "lon": lon,
                                "lat": lat,
                                "width_m": width_m,
                                "depth_m": depth_m,
                                "height_m": height_m,
                                "segment_id": segment_id,
                            }
                        ),
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_changes (scenario_id, target_table, target_id, action, change_payload)
                    VALUES (%s, 'buildings_3d', %s, 'add_hypothetical_building', %s::jsonb)
                    """,
                    (scenario_id, f"hypothetical:{scenario_id}", json.dumps(proposed_feature_4326)),
                )
                cur.execute(
                    """
                    INSERT INTO scenario_results (
                        scenario_id, metric_name, metric_value, metric_unit,
                        baseline_value, delta_value, affected_feature_ids,
                        tool_version, input_hash_sha256, confidence_flag, limitations_note
                    )
                    VALUES (%s, 'distance_to_pipeline_m', %s, 'metres', NULL, NULL, %s::jsonb, %s, %s, 'hypothetical_geometry', %s)
                    """,
                    (
                        scenario_id,
                        dist_m,
                        json.dumps([segment_id]),
                        TOOL_VERSION,
                        input_hash,
                        "HYPOTHETICAL geometry only; does not represent municipal zoning approval, shadow clearance, occupancy, or structural engineering validation.",
                    ),
                )
            conn.commit()

    return ProposedMassingResult(
        scenario_id=scenario_id,
        badge="HYPOTHETICAL",
        label=label,
        snapshot_id=snapshot_id,
        segment_id=segment_id,
        tenant_id=tenant_id,
        lon=round(lon, 6),
        lat=round(lat, 6),
        width_m=width_m,
        depth_m=depth_m,
        height_m=height_m,
        rotation_deg=rotation_deg,
        footprint_area_m2=round(rect_2952.area, 2),
        estimated_four_plus_storeys=is_four_plus,
        replaced_existing_buildings=int(cnts["replaced_all"]),
        replaced_four_plus_buildings=int(cnts["replaced_fp"]),
        distance_to_pipeline_m=dist_m,
        encroaches_30m_critical_zone=in_30m,
        inside_pir=in_pir,
        inside_200m_corridor=in_200m,
        baseline_buildings_200m=base_b200,
        scenario_buildings_200m=scen_b200,
        baseline_four_plus_200m=base_fp200,
        scenario_four_plus_200m=scen_fp200,
        baseline_buildings_pir=base_bpir,
        scenario_buildings_pir=scen_bpir,
        baseline_class_location=base_class,
        scenario_class_location=scen_class,
        triggers_class_upgrade=scen_class > base_class,
        zoning_code=zoning_code,
        zoning_height_cap_m=zoning_cap_m,
        exceeds_zoning_height_cap=exceeds_cap,
        height_over_cap_m=over_cap_m,
        ground_elevation_cgvd2013_m=lidar.elevation_cgvd2013_m,
        proposed_feature_4326=proposed_feature_4326,
        tool_version=TOOL_VERSION,
        input_hash_sha256=input_hash,
        disclosures=[
            "HYPOTHETICAL MASSING ONLY — official PostGIS baseline records remain unmodified.",
            "Does NOT assert Zoning By-law 569-2013 compliance, angular plane/shadow clearance, occupancy, or traffic impact.",
            "Intersecting existing footprints are netted out of scenario corridor counts to prevent double-counting redevelopments.",
        ],
    )
