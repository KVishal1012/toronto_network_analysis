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

-- 15. Civic Operations Dashboard Tables (Roads, Transit, Waste, Infra/311, Hospitals, Parks)
CREATE TABLE IF NOT EXISTS toronto_wards (
    ward_number INT PRIMARY KEY,
    ward_name TEXT NOT NULL,
    ward_short_code TEXT,
    area_km2 DOUBLE PRECISION NOT NULL DEFAULT 0,
    centroid_lon DOUBLE PRECISION NOT NULL,
    centroid_lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL,
    geom_4326 GEOMETRY(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_toronto_wards_geom_2952 ON toronto_wards USING GIST (geom_2952);
CREATE INDEX IF NOT EXISTS idx_toronto_wards_geom_4326 ON toronto_wards USING GIST (geom_4326);

CREATE TABLE IF NOT EXISTS civic_ksi_collisions (
    collision_id TEXT PRIMARY KEY,
    year INT NOT NULL,
    month INT,
    occurred_at DATE,
    ward_number INT,
    neighbourhood_name TEXT,
    road_class TEXT,
    acclass TEXT,
    impact_type TEXT,
    involved_pedestrian BOOLEAN NOT NULL DEFAULT FALSE,
    involved_cyclist BOOLEAN NOT NULL DEFAULT FALSE,
    involved_automobile BOOLEAN NOT NULL DEFAULT FALSE,
    involved_motorcycle BOOLEAN NOT NULL DEFAULT FALSE,
    street1 TEXT,
    street2 TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_ksi_year_ward ON civic_ksi_collisions (year, ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_ksi_geom ON civic_ksi_collisions USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_ase_cameras (
    camera_id TEXT PRIMARY KEY,
    location_code TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    location_name TEXT,
    status TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_ase_ward ON civic_ase_cameras (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_ase_geom ON civic_ase_cameras USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_ttc_delays (
    id BIGSERIAL PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('subway', 'bus', 'streetcar', 'lrt')),
    report_date DATE NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    day_of_week TEXT,
    line_or_route TEXT,
    station_or_location TEXT,
    incident_code TEXT,
    incident_desc TEXT,
    min_delay INT NOT NULL DEFAULT 0,
    min_gap INT NOT NULL DEFAULT 0,
    bound TEXT
);
CREATE INDEX IF NOT EXISTS idx_civic_ttc_delays_mode_ym ON civic_ttc_delays (mode, year, month);
CREATE INDEX IF NOT EXISTS idx_civic_ttc_delays_mode_route ON civic_ttc_delays (mode, line_or_route);
CREATE INDEX IF NOT EXISTS idx_civic_ttc_delays_code ON civic_ttc_delays (mode, incident_code);

CREATE TABLE IF NOT EXISTS civic_waste_assets (
    asset_id TEXT PRIMARY KEY,
    asset_type TEXT NOT NULL,
    ward_number INT,
    neighbourhood_name TEXT,
    ward_name TEXT,
    collection_freq TEXT,
    bin_type TEXT,
    location_desc TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_waste_assets_ward_type ON civic_waste_assets (ward_number, asset_type);
CREATE INDEX IF NOT EXISTS idx_civic_waste_assets_geom ON civic_waste_assets USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_waste_schedule_summary (
    id BIGSERIAL PRIMARY KEY,
    calendar_area TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    garbage_pickups INT NOT NULL DEFAULT 0,
    recycling_pickups INT NOT NULL DEFAULT 0,
    green_bin_pickups INT NOT NULL DEFAULT 0,
    yard_waste_pickups INT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_civic_waste_sched_ym ON civic_waste_schedule_summary (year, month);

CREATE TABLE IF NOT EXISTS civic_311_monthly_summary (
    year INT NOT NULL,
    month INT NOT NULL,
    ward_number INT NOT NULL DEFAULT 0,
    ward_name TEXT,
    division TEXT NOT NULL,
    service_request_type TEXT NOT NULL,
    status TEXT NOT NULL,
    request_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, month, ward_number, division, service_request_type, status)
);
CREATE INDEX IF NOT EXISTS idx_civic_311_div_ym ON civic_311_monthly_summary (division, year, month);
CREATE INDEX IF NOT EXISTS idx_civic_311_ward_ym ON civic_311_monthly_summary (ward_number, year, month);

CREATE TABLE IF NOT EXISTS civic_watermain_breaks (
    break_id TEXT PRIMARY KEY,
    break_date DATE,
    break_year INT NOT NULL,
    break_month INT,
    ward_number INT,
    neighbourhood_name TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_watermain_year_ward ON civic_watermain_breaks (break_year, ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_watermain_geom ON civic_watermain_breaks USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_bridges (
    bridge_id TEXT PRIMARY KEY,
    structure_name TEXT,
    structure_type TEXT,
    road_name TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    year_built INT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_bridges_ward ON civic_bridges (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_bridges_geom ON civic_bridges USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_capital_budget (
    id BIGSERIAL PRIMARY KEY,
    program_name TEXT NOT NULL,
    project_name TEXT,
    ward_number INT,
    ward_label TEXT,
    category TEXT,
    budget_year INT NOT NULL,
    amount_thousands_cad DOUBLE PRECISION NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_civic_cap_prog_year ON civic_capital_budget (program_name, budget_year);
CREATE INDEX IF NOT EXISTS idx_civic_cap_ward_year ON civic_capital_budget (ward_number, budget_year);

CREATE TABLE IF NOT EXISTS civic_health_facilities (
    facility_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    facility_type TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT,
    hospital_group TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_health_type_ward ON civic_health_facilities (facility_type, ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_health_geom ON civic_health_facilities USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_ems_performance (
    id BIGSERIAL PRIMARY KEY,
    metric_source TEXT NOT NULL,
    year INT NOT NULL,
    category TEXT,
    metric_name TEXT NOT NULL,
    metric_value DOUBLE PRECISION,
    target_value DOUBLE PRECISION,
    unit TEXT
);
CREATE INDEX IF NOT EXISTS idx_civic_ems_source_year ON civic_ems_performance (metric_source, year);

CREATE TABLE IF NOT EXISTS civic_green_spaces (
    space_id TEXT PRIMARY KEY,
    area_name TEXT,
    area_class TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    area_m2 DOUBLE PRECISION NOT NULL DEFAULT 0,
    centroid_lon DOUBLE PRECISION NOT NULL,
    centroid_lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(MultiPolygon, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_green_spaces_ward ON civic_green_spaces (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_green_spaces_geom ON civic_green_spaces USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_park_facilities (
    facility_id TEXT PRIMARY KEY,
    asset_name TEXT,
    facility_type TEXT,
    amenities TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    address TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_park_fac_ward_type ON civic_park_facilities (ward_number, facility_type);
CREATE INDEX IF NOT EXISTS idx_civic_park_fac_geom ON civic_park_facilities USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_street_trees_ward_summary (
    ward_number INT NOT NULL,
    common_name TEXT NOT NULL,
    botanical_name TEXT,
    tree_count INT NOT NULL DEFAULT 0,
    avg_dbh_cm DOUBLE PRECISION,
    PRIMARY KEY (ward_number, common_name)
);
CREATE INDEX IF NOT EXISTS idx_civic_trees_ward ON civic_street_trees_ward_summary (ward_number);

-- Idempotent neighbourhood drill-down columns & indexes
ALTER TABLE civic_ase_cameras ADD COLUMN IF NOT EXISTS neighbourhood_name TEXT;
ALTER TABLE civic_bridges ADD COLUMN IF NOT EXISTS neighbourhood_name TEXT;
CREATE INDEX IF NOT EXISTS idx_civic_ksi_nbhd ON civic_ksi_collisions (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_waste_nbhd ON civic_waste_assets (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_wm_nbhd ON civic_watermain_breaks (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_health_nbhd ON civic_health_facilities (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_gs_nbhd ON civic_green_spaces (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_pf_nbhd ON civic_park_facilities (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_ase_nbhd ON civic_ase_cameras (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_bridges_nbhd ON civic_bridges (neighbourhood_name);

CREATE TABLE IF NOT EXISTS civic_er_wait_times (
    org_id INT NOT NULL,
    org_name TEXT NOT NULL,
    period_key TEXT NOT NULL,
    period_label TEXT NOT NULL,
    result_type TEXT NOT NULL CHECK (result_type IN ('PIA', 'L', 'NAH', 'A')),
    wait_mean_hrs DOUBLE PRECISION,
    wait_p90_hrs DOUBLE PRECISION,
    pct_within_target DOUBLE PRECISION,
    target_hrs DOUBLE PRECISION,
    cases_count INT,
    ward_number INT,
    neighbourhood_name TEXT,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (org_id, period_key, result_type)
);
CREATE INDEX IF NOT EXISTS idx_civic_er_type_period ON civic_er_wait_times (result_type, period_key);
CREATE INDEX IF NOT EXISTS idx_civic_er_org_type ON civic_er_wait_times (org_id, result_type);

ALTER TABLE civic_ttc_delays DROP CONSTRAINT IF EXISTS civic_ttc_delays_mode_check;
ALTER TABLE civic_ttc_delays ADD CONSTRAINT civic_ttc_delays_mode_check CHECK (mode IN ('subway', 'bus', 'streetcar', 'lrt'));

CREATE TABLE IF NOT EXISTS civic_cycling_network (
    segment_id TEXT PRIMARY KEY,
    street_name TEXT,
    infra_type TEXT,
    installed_year INT,
    length_km DOUBLE PRECISION NOT NULL DEFAULT 0,
    ward_number INT,
    neighbourhood_name TEXT,
    geom_2952 GEOMETRY(Geometry, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_cycling_ward ON civic_cycling_network (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_cycling_nbhd ON civic_cycling_network (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_cycling_geom ON civic_cycling_network USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_traffic_volumes (
    count_id TEXT PRIMARY KEY,
    location_name TEXT NOT NULL,
    count_date DATE,
    avg_daily_vol INT,
    avg_weekday_vol INT,
    avg_speed DOUBLE PRECISION,
    p85_speed DOUBLE PRECISION,
    ward_number INT,
    neighbourhood_name TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_tvol_ward ON civic_traffic_volumes (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_tvol_nbhd ON civic_traffic_volumes (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_tvol_geom ON civic_traffic_volumes USING GIST (geom_2952);

CREATE TABLE IF NOT EXISTS civic_ttc_ridership (
    measure_id TEXT NOT NULL,
    period_key TEXT NOT NULL,
    year INT NOT NULL,
    month INT,
    measure_name TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    target DOUBLE PRECISION,
    PRIMARY KEY (measure_id, period_key)
);
CREATE INDEX IF NOT EXISTS idx_civic_ttc_rider_yr ON civic_ttc_ridership (measure_name, year, month);

CREATE TABLE IF NOT EXISTS civic_park_waste_assets (
    asset_id TEXT PRIMARY KEY,
    park_name TEXT,
    ward_number INT,
    neighbourhood_name TEXT,
    litter_bin_type TEXT,
    litter_bin_count INT NOT NULL DEFAULT 0,
    recycling_bin_type TEXT,
    recycling_bin_count INT NOT NULL DEFAULT 0,
    condition_status TEXT,
    lon DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    geom_2952 GEOMETRY(Point, 2952) NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_civic_park_waste_ward ON civic_park_waste_assets (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_park_waste_nbhd ON civic_park_waste_assets (neighbourhood_name);
CREATE INDEX IF NOT EXISTS idx_civic_park_waste_geom ON civic_park_waste_assets USING GIST (geom_2952);

-- Phase 2 Civic Pillars: Public Safety (TPS Major Crime Indicators) & Housing/Shelter
CREATE TABLE IF NOT EXISTS civic_safety_monthly (
    year INT NOT NULL,
    month INT NOT NULL,
    category TEXT NOT NULL,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, month, category)
);
CREATE INDEX IF NOT EXISTS idx_civic_safety_ym ON civic_safety_monthly (year, month);

CREATE TABLE IF NOT EXISTS civic_safety_premises (
    year INT NOT NULL,
    premises_type TEXT NOT NULL,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, premises_type)
);

CREATE TABLE IF NOT EXISTS civic_safety_neighbourhood_annual (
    year INT NOT NULL,
    category TEXT NOT NULL,
    hood_158 TEXT NOT NULL,
    neighbourhood_name TEXT NOT NULL,
    ward_number INT,
    incident_count INT NOT NULL DEFAULT 0,
    PRIMARY KEY (year, category, hood_158)
);
CREATE INDEX IF NOT EXISTS idx_civic_safety_nbhd_yr ON civic_safety_neighbourhood_annual (neighbourhood_name, year);
CREATE INDEX IF NOT EXISTS idx_civic_safety_ward_yr ON civic_safety_neighbourhood_annual (ward_number, year);

CREATE TABLE IF NOT EXISTS civic_shelter_flow (
    period_key TEXT NOT NULL,
    year INT NOT NULL,
    month INT NOT NULL,
    population_group TEXT NOT NULL,
    actively_homeless INT NOT NULL DEFAULT 0,
    newly_identified INT NOT NULL DEFAULT 0,
    moved_to_housing INT NOT NULL DEFAULT 0,
    returned_from_housing INT NOT NULL DEFAULT 0,
    returned_to_shelter INT NOT NULL DEFAULT 0,
    became_inactive INT NOT NULL DEFAULT 0,
    age_under_16 INT NOT NULL DEFAULT 0,
    age_16_24 INT NOT NULL DEFAULT 0,
    age_25_34 INT NOT NULL DEFAULT 0,
    age_35_44 INT NOT NULL DEFAULT 0,
    age_45_54 INT NOT NULL DEFAULT 0,
    age_55_64 INT NOT NULL DEFAULT 0,
    age_65_over INT NOT NULL DEFAULT 0,
    PRIMARY KEY (period_key, population_group)
);
CREATE INDEX IF NOT EXISTS idx_civic_shelter_ym ON civic_shelter_flow (year, month);

CREATE TABLE IF NOT EXISTS civic_affordable_housing_pipeline (
    project_id TEXT PRIMARY KEY,
    address TEXT NOT NULL,
    status TEXT NOT NULL,
    ward_number INT,
    neighbourhood_name TEXT,
    affordable_homes INT NOT NULL DEFAULT 0,
    rent_controlled_homes INT NOT NULL DEFAULT 0,
    rgi_homes INT NOT NULL DEFAULT 0,
    supportive_homes INT NOT NULL DEFAULT 0,
    market_rental_homes INT NOT NULL DEFAULT 0,
    lon DOUBLE PRECISION,
    lat DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS idx_civic_ahp_ward ON civic_affordable_housing_pipeline (ward_number);
CREATE INDEX IF NOT EXISTS idx_civic_ahp_nbhd ON civic_affordable_housing_pipeline (neighbourhood_name);

CREATE TABLE IF NOT EXISTS civic_social_housing_quarterly (
    quarter_label TEXT PRIMARY KEY,
    year INT NOT NULL,
    quarter_num INT NOT NULL,
    subsidized_units INT,
    affordable_units INT
);
