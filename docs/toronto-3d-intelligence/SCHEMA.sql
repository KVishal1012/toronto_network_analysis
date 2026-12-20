-- Proprietary Commercial Schema — Toronto Urban & Subsurface Intelligence
-- Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
--
-- Projected Metric CRS for Toronto calculations: EPSG:2952 (NAD83(CSRS) / MTM zone 10, metres)
-- Geographic CRS for 3D Web / CesiumJS export: EPSG:4326 (WGS 84)

CREATE EXTENSION IF NOT EXISTS postgis;

-- 1. Provenance & Temporal Snapshots
CREATE TABLE IF NOT EXISTS datasets (
    dataset_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    title TEXT NOT NULL,
    source_url TEXT,
    license TEXT NOT NULL,
    licence_evidence_sha256 TEXT,
    content_sha256 TEXT NOT NULL,
    source_crs TEXT NOT NULL,
    vertical_datum TEXT,
    published_at TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    quality_notes TEXT
);

CREATE TABLE IF NOT EXISTS snapshots (
    snapshot_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    effective_date DATE NOT NULL,
    study_area_name TEXT NOT NULL,
    study_bounds_2952 GEOMETRY(Polygon, 2952) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT
);

-- 2. Surface Features & 3D Buildings
CREATE TABLE IF NOT EXISTS features (
    feature_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    source_feature_id TEXT,
    feature_type TEXT NOT NULL CHECK (
        feature_type IN ('building', 'road_segment', 'public_facility', 'neighbourhood', 'waterbody', 'park')
    ),
    name TEXT,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL,
    PRIMARY KEY (feature_id, snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_features_geom_2952 ON features USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_features_type_snap ON features (snapshot_id, feature_type);

CREATE TABLE IF NOT EXISTS buildings_3d (
    feature_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    footprint_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL,
    max_height_m DOUBLE PRECISION,
    min_height_m DOUBLE PRECISION,
    ground_elev_m DOUBLE PRECISION,
    height_source TEXT,
    building_source TEXT,
    -- Disclosed geometric proxy for CSA Z662 Class 4 (>= 4 storeys approximated by >= 12.0m height)
    estimated_four_plus_storeys BOOLEAN GENERATED ALWAYS AS (
        CASE WHEN max_height_m IS NOT NULL AND max_height_m >= 12.0 THEN TRUE ELSE FALSE END
    ) STORED,
    height_confidence TEXT NOT NULL DEFAULT 'measured_massing' CHECK (
        height_confidence IN ('measured_massing', 'derived_proxy', 'missing', 'hypothetical')
    ),
    tile_asset_ref TEXT,
    PRIMARY KEY (feature_id, snapshot_id),
    FOREIGN KEY (feature_id, snapshot_id) REFERENCES features(feature_id, snapshot_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_buildings_3d_footprint ON buildings_3d USING GIST (footprint_2952);

-- 3. Active Building & Excavation Permits (Encroachment & Third-Party Strike Screening)
CREATE TABLE IF NOT EXISTS building_permits (
    permit_id TEXT PRIMARY KEY,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    permit_num TEXT NOT NULL,
    permit_type TEXT NOT NULL,
    work_type TEXT,
    status TEXT NOT NULL,
    issued_date DATE,
    address TEXT,
    est_const_cost NUMERIC,
    ground_disturbance_flag BOOLEAN NOT NULL DEFAULT FALSE,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_building_permits_geom ON building_permits USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_building_permits_snap ON building_permits (snapshot_id);

-- 4. Surface Routable Network (Toronto Centreline -> NetworkX immutable scenario graphs)
CREATE TABLE IF NOT EXISTS network_nodes (
    node_id BIGSERIAL PRIMARY KEY,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    node_key TEXT NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL,
    UNIQUE (snapshot_id, node_key)
);

CREATE INDEX IF NOT EXISTS idx_network_nodes_geom ON network_nodes USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_network_nodes_snap ON network_nodes (snapshot_id);

CREATE TABLE IF NOT EXISTS network_edges (
    edge_id BIGSERIAL PRIMARY KEY,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    source_centreline_id TEXT,
    street_name TEXT,
    road_class TEXT,
    source_node BIGINT NOT NULL REFERENCES network_nodes(node_id) ON DELETE CASCADE,
    target_node BIGINT NOT NULL REFERENCES network_nodes(node_id) ON DELETE CASCADE,
    length_m DOUBLE PRECISION NOT NULL CHECK (length_m > 0),
    pedestrian_allowed BOOLEAN NOT NULL DEFAULT TRUE,
    vehicle_allowed BOOLEAN NOT NULL DEFAULT TRUE,
    cost_m DOUBLE PRECISION NOT NULL CHECK (cost_m > 0),
    reverse_cost_m DOUBLE PRECISION NOT NULL CHECK (reverse_cost_m > 0),
    geom_2952 GEOMETRY(LineString, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_network_edges_geom ON network_edges USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_network_edges_snap ON network_edges (snapshot_id);

-- 5. Subsurface & Energy Pipeline Integrity Layer (Multi-Tenant BYON Ready)
CREATE TABLE IF NOT EXISTS pipeline_segments (
    segment_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    tenant_id TEXT NOT NULL DEFAULT 'public_demo',
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    corridor_name TEXT NOT NULL,
    data_classification TEXT NOT NULL CHECK (
        data_classification IN ('synthetic_demo', 'public_macro_corridor', 'customer_confidential')
    ),
    product_type TEXT NOT NULL DEFAULT 'natural_gas',
    nominal_diameter_mm DOUBLE PRECISION NOT NULL CHECK (nominal_diameter_mm > 0),
    maop_kpa DOUBLE PRECISION NOT NULL CHECK (maop_kpa > 0),
    wall_thickness_mm DOUBLE PRECISION,
    material_grade TEXT,
    install_year INTEGER,
    mean_depth_of_cover_m DOUBLE PRECISION,
    -- Coupled surface road edge directly overlying this buried segment (for Integrity Dig simulations)
    coupled_surface_edge_id BIGINT REFERENCES network_edges(edge_id),
    -- Metric ASME B31.8S / CSA Z662 Potential Impact Radius for natural gas:
    -- Imperial PIR (ft) = 0.69 * d(in) * sqrt(p(psi)) -> SI metres = 0.00315334 * d(mm) * sqrt(p(kPa))
    pir_m DOUBLE PRECISION GENERATED ALWAYS AS (
        0.00315334 * nominal_diameter_mm * SQRT(maop_kpa)
    ) STORED,
    reported_class_location INTEGER CHECK (reported_class_location BETWEEN 1 AND 4),
    geom_3d_2952 GEOMETRY(LineStringZ, 2952) NOT NULL,
    PRIMARY KEY (segment_id, snapshot_id)
);

CREATE INDEX IF NOT EXISTS idx_pipeline_segments_geom ON pipeline_segments USING GIST (geom_3d_2952);
CREATE INDEX IF NOT EXISTS idx_pipeline_segments_tenant ON pipeline_segments (tenant_id, snapshot_id);

CREATE TABLE IF NOT EXISTS pipeline_components (
    component_id TEXT PRIMARY KEY,
    segment_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'public_demo',
    component_type TEXT NOT NULL CHECK (
        component_type IN ('isolation_valve', 'regulator_station', 'cp_test_post', 'watercourse_crossing')
    ),
    label TEXT,
    measure_m DOUBLE PRECISION NOT NULL,
    operational_status TEXT NOT NULL DEFAULT 'active',
    geom_2952 GEOMETRY(PointZ, 2952) NOT NULL,
    FOREIGN KEY (segment_id, snapshot_id) REFERENCES pipeline_segments(segment_id, snapshot_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS integrity_anomalies (
    anomaly_id TEXT PRIMARY KEY,
    segment_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    tenant_id TEXT NOT NULL DEFAULT 'public_demo',
    data_classification TEXT NOT NULL CHECK (
        data_classification IN ('synthetic_demo', 'customer_confidential')
    ),
    anomaly_type TEXT NOT NULL CHECK (
        anomaly_type IN ('metal_loss_external', 'metal_loss_internal', 'dent', 'crack_like', 'geohazard_scour', 'coating_disbondment')
    ),
    measure_m DOUBLE PRECISION NOT NULL,
    depth_pct DOUBLE PRECISION CHECK (depth_pct >= 0 AND depth_pct <= 100),
    length_mm DOUBLE PRECISION,
    estimated_repair_factor DOUBLE PRECISION,
    requires_integrity_dig BOOLEAN NOT NULL DEFAULT FALSE,
    inspection_date DATE NOT NULL,
    geom_2952 GEOMETRY(PointZ, 2952) NOT NULL,
    FOREIGN KEY (segment_id, snapshot_id) REFERENCES pipeline_segments(segment_id, snapshot_id) ON DELETE CASCADE
);

-- 6. Deterministic Scenarios & Traceable Evidence Records
CREATE TABLE IF NOT EXISTS scenarios (
    scenario_id TEXT PRIMARY KEY,
    baseline_snapshot_id TEXT NOT NULL REFERENCES snapshots(snapshot_id),
    tenant_id TEXT NOT NULL DEFAULT 'public_demo',
    scenario_type TEXT NOT NULL CHECK (
        scenario_type IN ('road_closure', 'integrity_dig_closure', 'valve_isolation_pir', 'proposed_massing', 'encroachment_diff', 'shadow_housing', 'accessibility_isochrone')
    ),
    title TEXT NOT NULL,
    assumptions JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by TEXT NOT NULL DEFAULT 'system',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE scenarios DROP CONSTRAINT IF EXISTS scenarios_scenario_type_check;
ALTER TABLE scenarios ADD CONSTRAINT scenarios_scenario_type_check CHECK (
    scenario_type IN (
        'road_closure', 'integrity_dig_closure', 'valve_isolation_pir',
        'proposed_massing', 'encroachment_diff', 'shadow_housing', 'accessibility_isochrone'
    )
);

CREATE TABLE IF NOT EXISTS scenario_changes (
    change_id BIGSERIAL PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(scenario_id) ON DELETE CASCADE,
    target_table TEXT NOT NULL,
    target_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('disable_edge', 'isolate_segment', 'excavate_anomaly', 'add_hypothetical_building', 'evaluate_shadow_housing', 'evaluate_accessibility')),
    change_payload JSONB NOT NULL DEFAULT '{}'::jsonb
);

ALTER TABLE scenario_changes DROP CONSTRAINT IF EXISTS scenario_changes_action_check;
ALTER TABLE scenario_changes ADD CONSTRAINT scenario_changes_action_check CHECK (
    action IN (
        'disable_edge', 'isolate_segment', 'excavate_anomaly',
        'add_hypothetical_building', 'evaluate_shadow_housing', 'evaluate_accessibility'
    )
);

CREATE TABLE IF NOT EXISTS scenario_results (
    result_id BIGSERIAL PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(scenario_id) ON DELETE CASCADE,
    metric_name TEXT NOT NULL,
    metric_value DOUBLE PRECISION,
    metric_unit TEXT NOT NULL,
    baseline_value DOUBLE PRECISION,
    delta_value DOUBLE PRECISION,
    affected_feature_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    tool_version TEXT NOT NULL,
    input_hash_sha256 TEXT NOT NULL,
    confidence_flag TEXT NOT NULL,
    limitations_note TEXT NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Unified ASTER Ontology Layers (Citywide Toronto Addresses, Zoning, Planning & EWRB Energy)
CREATE TABLE IF NOT EXISTS address_points (
    address_point_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    full_address TEXT NOT NULL,
    address_number TEXT,
    street_name TEXT,
    municipality TEXT NOT NULL DEFAULT 'Toronto',
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_address_points_geom ON address_points USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_address_points_prefix ON address_points (lower(full_address) text_pattern_ops);
CREATE INDEX IF NOT EXISTS idx_address_points_fts ON address_points USING GIN (to_tsvector('simple', full_address));

CREATE TABLE IF NOT EXISTS zoning_areas (
    zone_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    zn_zone TEXT NOT NULL,
    gen_zone INTEGER,
    zn_holding TEXT,
    fsi_total DOUBLE PRECISION,
    density DOUBLE PRECISION,
    units INTEGER,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_zoning_areas_geom ON zoning_areas USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS zoning_height_overlays (
    overlay_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    ht_label_m DOUBLE PRECISION,
    ht_stories INTEGER,
    ht_string TEXT,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_zoning_heights_geom ON zoning_height_overlays USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS planning_applications (
    application_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    application_num TEXT NOT NULL,
    application_type TEXT,
    status TEXT,
    address TEXT,
    ward_name TEXT,
    date_submitted DATE,
    description TEXT,
    application_url TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_planning_apps_geom ON planning_applications USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_planning_apps_fts ON planning_applications USING GIN (
    to_tsvector('simple', COALESCE(address, '') || ' ' || COALESCE(application_num, '') || ' ' || COALESCE(description, ''))
);

CREATE TABLE IF NOT EXISTS energy_cohorts (
    cohort_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    property_type TEXT NOT NULL,
    reporting_year INTEGER NOT NULL DEFAULT 2024,
    reporting_records INTEGER NOT NULL DEFAULT 0,
    median_site_eui DOUBLE PRECISION,
    median_gas_intensity DOUBLE PRECISION,
    median_electricity_intensity DOUBLE PRECISION,
    median_water_intensity DOUBLE PRECISION,
    median_ghg_intensity DOUBLE PRECISION,
    metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS energy_facilities (
    facility_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    publisher_id TEXT,
    name TEXT NOT NULL,
    address TEXT,
    property_type TEXT,
    region TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_energy_facilities_geom ON energy_facilities USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_energy_facilities_fts ON energy_facilities USING GIN (
    to_tsvector('simple', COALESCE(name, '') || ' ' || COALESCE(address, ''))
);

-- 8. Citywide Active Building Permits & 158 Official Toronto Neighbourhoods (Sprint D)
CREATE TABLE IF NOT EXISTS citywide_building_permits (
    permit_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    permit_num TEXT NOT NULL,
    permit_type TEXT NOT NULL,
    structure_type TEXT,
    work_type TEXT,
    status TEXT NOT NULL,
    application_date DATE,
    issued_date DATE,
    address TEXT,
    postal TEXT,
    geo_id TEXT,
    description TEXT,
    builder_name TEXT,
    dwelling_units_created INTEGER NOT NULL DEFAULT 0,
    dwelling_units_lost INTEGER NOT NULL DEFAULT 0,
    est_const_cost DOUBLE PRECISION,
    ground_disturbance_flag BOOLEAN NOT NULL DEFAULT FALSE,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cw_permits_geom ON citywide_building_permits USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_cw_permits_type ON citywide_building_permits (permit_type);
CREATE INDEX IF NOT EXISTS idx_cw_permits_status ON citywide_building_permits (status);
CREATE INDEX IF NOT EXISTS idx_cw_permits_issued ON citywide_building_permits (issued_date DESC NULLS LAST);
CREATE INDEX IF NOT EXISTS idx_cw_permits_fts ON citywide_building_permits USING GIN (
    to_tsvector(
        'simple',
        COALESCE(address, '') || ' ' || COALESCE(permit_num, '') || ' ' ||
        COALESCE(description, '') || ' ' || COALESCE(builder_name, '')
    )
);

CREATE TABLE IF NOT EXISTS toronto_neighbourhoods (
    area_code TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    area_name TEXT NOT NULL,
    classification TEXT,
    area_km2 DOUBLE PRECISION NOT NULL DEFAULT 0,
    centroid_lon DOUBLE PRECISION NOT NULL,
    centroid_lat DOUBLE PRECISION NOT NULL,
    total_apps INTEGER NOT NULL DEFAULT 0,
    under_review_apps INTEGER NOT NULL DEFAULT 0,
    active_permits INTEGER NOT NULL DEFAULT 0,
    est_const_cost_total DOUBLE PRECISION NOT NULL DEFAULT 0,
    dwelling_units_created INTEGER NOT NULL DEFAULT 0,
    civic_facilities_count INTEGER NOT NULL DEFAULT 0,
    high_impact_roads_count INTEGER NOT NULL DEFAULT 0,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_to_nbhd_geom ON toronto_neighbourhoods USING GIST (geom_2952);

-- 9. Civic Projects & Planner Watchlists (Product Polish)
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

-- 10. Live Toronto RESCU Traffic Cameras & Open Data Sync Log (Sprint F)
CREATE TABLE IF NOT EXISTS traffic_cameras (
    camera_id TEXT PRIMARY KEY,
    number TEXT NOT NULL,
    name TEXT NOT NULL,
    main_road TEXT,
    cross_road TEXT,
    district TEXT,
    image_url TEXT NOT NULL,
    direction_views JSONB NOT NULL DEFAULT '{}'::jsonb,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_traffic_cameras_geom ON traffic_cameras USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS open_data_sync_runs (
    run_id TEXT PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    mode TEXT NOT NULL,
    datasets_updated JSONB NOT NULL DEFAULT '[]'::jsonb,
    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- 11. Workspace User Accounts, Sessions & Team/Private Project Scoping (Sprint G)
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

ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS owner_email TEXT;
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS visibility TEXT NOT NULL DEFAULT 'team';

-- 12. Commercial Organizations, Entitlements, Usage Metering & Planning Overlays (Sprint H)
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

ALTER TABLE civic_users ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES civic_orgs(org_id);
ALTER TABLE civic_users ADD COLUMN IF NOT EXISTS org_role TEXT NOT NULL DEFAULT 'owner';
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES civic_orgs(org_id);
ALTER TABLE civic_projects ADD COLUMN IF NOT EXISTS is_showcase BOOLEAN NOT NULL DEFAULT FALSE;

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

CREATE TABLE IF NOT EXISTS planning_overlays (
    overlay_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    overlay_type TEXT NOT NULL CHECK (overlay_type IN (
        'heritage', 'mtsa', 'secondary_plan', 'sasp', 'ravine', 'hcd', 'esa', 'lot_coverage', 'policy_area'
    )),
    name TEXT NOT NULL,
    designation TEXT,
    reference_code TEXT,
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_planning_overlays_geom ON planning_overlays USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_planning_overlays_type ON planning_overlays (overlay_type);

CREATE TABLE IF NOT EXISTS coa_decisions (
    coa_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    reference_num TEXT NOT NULL,
    address TEXT,
    hearing_date DATE,
    decision TEXT,
    application_type TEXT,
    description TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_coa_decisions_geom ON coa_decisions USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_coa_decisions_date ON coa_decisions (hearing_date DESC NULLS LAST);

-- 13. Sprint I: Property Boundaries, Expanded Overlays & CoA Precedent Indexes
ALTER TABLE planning_overlays DROP CONSTRAINT IF EXISTS planning_overlays_overlay_type_check;
ALTER TABLE planning_overlays ADD CONSTRAINT planning_overlays_overlay_type_check CHECK (
    overlay_type IN (
        'heritage', 'mtsa', 'secondary_plan', 'sasp', 'ravine', 'hcd', 'esa', 'lot_coverage', 'policy_area'
    )
);

CREATE TABLE IF NOT EXISTS property_parcels (
    parcel_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    feature_type TEXT,
    stated_area_raw TEXT,
    area_m2 NUMERIC(14,2),
    perimeter_m NUMERIC(12,2),
    est_frontage_m NUMERIC(10,2),
    est_depth_m NUMERIC(10,2),
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_property_parcels_geom ON property_parcels USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_coa_decisions_decision ON coa_decisions (decision);

-- 14. Tracks 3 & 4: White-Label Branding, Shareable Client Dossiers & GTA Expansion
ALTER TABLE civic_orgs ADD COLUMN IF NOT EXISTS brand_logo_url TEXT;
ALTER TABLE civic_orgs ADD COLUMN IF NOT EXISTS brand_accent_hex TEXT;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS shared_dossier_snapshots (
    share_id TEXT PRIMARY KEY,
    created_by_user_id TEXT,
    org_id TEXT,
    title TEXT NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    payload_json JSONB NOT NULL,
    brand_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    payload_sha256 TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_shared_dossiers_created ON shared_dossier_snapshots (created_at DESC);

CREATE TABLE IF NOT EXISTS gta_municipalities (
    municipality_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    area_km2 DOUBLE PRECISION,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    app_count INTEGER NOT NULL DEFAULT 0,
    address_count INTEGER NOT NULL DEFAULT 0,
    coverage_tier TEXT NOT NULL,
    licence TEXT NOT NULL,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gta_municipalities_geom ON gta_municipalities USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS gta_planning_applications (
    gta_app_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    municipality_id TEXT NOT NULL REFERENCES gta_municipalities(municipality_id),
    municipality_name TEXT NOT NULL,
    file_num TEXT NOT NULL,
    app_type TEXT,
    status TEXT,
    address TEXT,
    description TEXT,
    date_received TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    licence TEXT NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gta_apps_geom ON gta_planning_applications USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_gta_apps_muni ON gta_planning_applications (municipality_name);

CREATE TABLE IF NOT EXISTS gta_addresses (
    gta_addr_id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
    municipality_name TEXT NOT NULL,
    full_address TEXT NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gta_addresses_geom ON gta_addresses USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_gta_addresses_trgm ON gta_addresses USING GIN (full_address gin_trgm_ops);
