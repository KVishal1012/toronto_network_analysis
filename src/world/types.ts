/**
 * Proprietary Commercial Types — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { Feature, FeatureCollection, Geometry, LineString, Point, Polygon, MultiPolygon } from 'geojson';

export type BasemapMode = 'light' | 'toronto_topo' | 'aerial';

export interface StudyAreaSummary {
  snapshot_id: string;
  tenant_id?: string;
  study_area: {
    id: string;
    name: string;
    bbox_4326: [number, number, number, number];
  };
  counts: {
    buildings_3d: number;
    network_edges: number;
    building_permits: number;
    pipeline_segments: number;
  };
  attributions: string[];
}

export interface TenantSummaryItem {
  tenant_id: string;
  data_classification: string;
  segment_count: number;
  anomaly_count: number;
}

export interface ByonUploadResult {
  tenant_id: string;
  snapshot_id: string;
  dataset_id: string;
  data_classification: string;
  classification_badge: string;
  uploaded_filename: string;
  content_sha256: string;
  segments_ingested: number;
  anomalies_ingested: number;
  auto_coupled_road_segments: number;
  segment_ids: string[];
}

export interface BuildingProperties {
  feature_id: string;
  max_height_m: number | null;
  height_source: string | null;
  building_source: string | null;
  estimated_four_plus_storeys: boolean;
  height_confidence: string;
  in_pir: boolean;
  in_200m_corridor: boolean;
}

export type BuildingFeature = Feature<Polygon | MultiPolygon, BuildingProperties>;
export type BuildingsCollection = FeatureCollection<Polygon | MultiPolygon, BuildingProperties> & {
  snapshot_id: string;
  segment_filter: string | null;
  returned: number;
};

export interface RoadProperties {
  edge_id: number;
  source_centreline_id: string;
  street_name: string;
  road_class: string;
  source_node: number;
  target_node: number;
  length_m: number;
  pedestrian_allowed: boolean;
  vehicle_allowed: boolean;
}

export type RoadFeature = Feature<LineString, RoadProperties>;
export type RoadsCollection = FeatureCollection<LineString, RoadProperties> & {
  snapshot_id: string;
  returned: number;
};

export interface PermitProperties {
  permit_id: string;
  permit_num: string;
  permit_type: string;
  work_type: string | null;
  status: string;
  issued_date: string | null;
  address: string | null;
  ground_disturbance_flag: boolean;
  distance_to_segment_m: number | null;
  within_30m_critical: boolean;
}

export type PermitFeature = Feature<Point, PermitProperties>;
export type PermitsCollection = FeatureCollection<Point, PermitProperties> & {
  snapshot_id: string;
  returned: number;
};

export interface PipelineSegmentProperties {
  segment_id: string;
  corridor_name: string;
  data_classification: 'synthetic_demo' | 'public_macro_corridor' | 'customer_confidential';
  tenant_id: string;
  product_type: string;
  nominal_diameter_mm: number;
  maop_kpa: number;
  pir_m: number;
  mean_depth_of_cover_m: number | null;
  coupled_surface_edge_id: number | null;
  reported_class_location: number | null;
}

export interface PipelineSegmentFeature extends Feature<LineString, PipelineSegmentProperties> {
  zones: {
    pir_buffer_4326: Geometry;
    corridor_200m_4326: Geometry;
  };
}

export interface PipelineAnomaly {
  anomaly_id: string;
  segment_id: string;
  data_classification: string;
  anomaly_type: string;
  measure_m: number;
  depth_pct: number | null;
  length_mm: number | null;
  estimated_repair_factor: number | null;
  requires_integrity_dig: boolean;
  inspection_date: string;
  geometry_4326: Point;
}

export interface PipelineComponentItem {
  component_id: string;
  segment_id: string;
  component_type: string;
  label: string | null;
  measure_m: number;
  operational_status: string;
  geometry_4326: Point;
}

export interface PipelinesPayload {
  type: 'FeatureCollection';
  snapshot_id: string;
  tenant_id: string;
  features: PipelineSegmentFeature[];
  anomalies: PipelineAnomaly[];
  components: PipelineComponentItem[];
}

export interface PermitHit {
  permit_id: string;
  permit_num: string;
  permit_type: string;
  work_type: string | null;
  status: string;
  address: string | null;
  ground_disturbance_flag: boolean;
  distance_m: number;
}

export interface CorridorAuditResult {
  segment_id: string;
  snapshot_id: string;
  tenant_id: string;
  corridor_name: string;
  data_classification: string;
  classification_badge: string;
  nominal_diameter_mm: number;
  maop_kpa: number;
  pir_m: number;
  reported_class_location: number | null;
  recommended_class_location: number;
  class_upgrade_review_triggered: boolean;
  corridor_half_width_m: number;
  buildings_in_200m_corridor: number;
  four_plus_storey_proxy_in_200m: number;
  missing_height_buildings_in_200m: number;
  buildings_in_pir: number;
  four_plus_storey_proxy_in_pir: number;
  active_permits_within_30m: number;
  ground_disturbance_permits_within_30m: number;
  active_permits_within_200m: number;
  critical_permit_hits: PermitHit[];
  watercourse_crossings: string[];
  anomalies_count: number;
  integrity_dig_required_count: number;
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

export interface SnapshotCorridorMetrics {
  snapshot_id: string;
  total_study_buildings: number;
  total_study_four_plus: number;
  buildings_in_200m: number;
  four_plus_in_200m: number;
  buildings_in_pir: number;
  four_plus_in_pir: number;
  screened_class_location: number;
}

export interface ChangedBuildingProperties {
  feature_id: string;
  change_type: 'added_building' | 'vertical_redevelopment';
  from_height_m: number | null;
  to_height_m: number | null;
  delta_height_m: number | null;
  overlap_ratio: number;
  estimated_four_plus_storeys: boolean;
  in_pir: boolean;
}

export type ChangedBuildingFeature = Feature<Polygon | MultiPolygon, ChangedBuildingProperties>;

export interface RewindDiffResponse {
  from_snapshot_id: string;
  to_snapshot_id: string;
  segment_id: string;
  tenant_id: string;
  data_classification: string;
  pir_m: number;
  from_metrics: SnapshotCorridorMetrics;
  to_metrics: SnapshotCorridorMetrics;
  net_buildings_200m_delta: number;
  net_four_plus_200m_delta: number;
  net_buildings_pir_delta: number;
  class_location_changed: boolean;
  corridor_added_buildings: number;
  corridor_vertical_redevelopments: number;
  corridor_removed_footprints: number;
  corridor_ambiguous_edits_flagged: number;
  changed_features_4326: ChangedBuildingFeature[];
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

export interface ProposedMassingResult {
  scenario_id: string;
  badge: string;
  label: string;
  snapshot_id: string;
  segment_id: string;
  tenant_id: string;
  lon: number;
  lat: number;
  width_m: number;
  depth_m: number;
  height_m: number;
  rotation_deg: number;
  footprint_area_m2: number;
  estimated_four_plus_storeys: boolean;
  replaced_existing_buildings: number;
  replaced_four_plus_buildings: number;
  distance_to_pipeline_m: number;
  encroaches_30m_critical_zone: boolean;
  inside_pir: boolean;
  inside_200m_corridor: boolean;
  baseline_buildings_200m: number;
  scenario_buildings_200m: number;
  baseline_four_plus_200m: number;
  scenario_four_plus_200m: number;
  baseline_buildings_pir: number;
  scenario_buildings_pir: number;
  baseline_class_location: number;
  scenario_class_location: number;
  triggers_class_upgrade: boolean;
  zoning_code?: string | null;
  zoning_height_cap_m?: number | null;
  exceeds_zoning_height_cap?: boolean | null;
  height_over_cap_m?: number | null;
  ground_elevation_cgvd2013_m?: number | null;
  proposed_feature_4326: Feature<Polygon>;
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

export interface PairRippleDelta {
  origin_node: number;
  target_node: number;
  baseline_status: 'REACHABLE' | 'UNREACHABLE';
  scenario_status: 'REACHABLE' | 'UNREACHABLE';
  baseline_distance_m: number | null;
  scenario_distance_m: number | null;
  delta_distance_m: number | null;
}

export interface RoadClosureRippleResult {
  scenario_id: string;
  snapshot_id: string;
  disabled_edge_ids: number[];
  disabled_streets: string[];
  evaluated_pairs: number;
  affected_pairs: number;
  newly_unreachable_pairs: number;
  max_detour_m: number | null;
  mean_detour_m: number | null;
  pair_results: PairRippleDelta[];
  tool_version: string;
  input_hash_sha256: string;
  limitations_note: string;
}

export interface IntegrityDigRippleResult {
  scenario_id: string;
  anomaly_id: string;
  segment_id: string;
  data_classification: string;
  isolation_valve_ids: string[];
  coupled_surface_edge_id: number;
  surface_ripple: RoadClosureRippleResult;
  corridor_audit: CorridorAuditResult;
  tool_version: string;
  input_hash_sha256: string;
}

export interface EvidenceBriefResponse {
  brief_id: string;
  generated_at: string;
  snapshot_id: string;
  tenant_id: string;
  metric_srid: number;
  tool_version: string;
  corridor_audit: CorridorAuditResult | null;
  integrity_dig_ripple: IntegrityDigRippleResult | null;
  road_closure_ripple: RoadClosureRippleResult | null;
  brief_sha256: string;
  markdown: string;
}

export interface GtfsTrajectory {
  trip_id: string;
  route: string;
  mode: 'subway' | 'lrt_streetcar' | 'bus';
  headsign: string;
  t0: number;
  t1: number;
  pts: [number, number, number][];
}

export interface MatrixTransitSchedule {
  reality_tier: string;
  source: {
    dataset: string;
    licence: string;
    source_modified_at: string;
    archive_sha256: string;
    weekday_service_ids: string[];
  };
  summary: {
    pilot_stops: number;
    weekday_trips_in_pilot: number;
    distinct_routes: number;
    top_routes: [string, number][];
    hourly_trip_starts: number[];
  };
  trajectories: GtfsTrajectory[];
}

export interface MatrixTelemetryResponse {
  minute_of_day: number;
  clock_label: string;
  ambient_temp_c: number;
  segment_id: string;
  tenant_id: string;
  corridor_building_volume_m3: number;
  diurnal_demand_factor: number;
  heating_degree_factor: number;
  corridor_thermal_load_index: number;
  estimated_feeder_utilization_pct: number;
  active_ttc_vehicles_now: number;
  active_subway_trains_now: number;
  active_surface_buses_now: number;
  corridor_bus_departures_per_hour: number;
  dig_window_advisory: string;
  reality_tiers: { tier: string; detail: string }[];
  tool_version: string;
  input_hash_sha256: string;
}

export interface ActiveVehiclePoint {
  trip_id: string;
  route: string;
  mode: 'subway' | 'lrt_streetcar' | 'bus';
  lon: number;
  lat: number;
}

export interface FlowPulsePoint {
  segment_id: string;
  lon: number;
  lat: number;
  halted: boolean;
}

export interface RoadRestrictionProperties {
  id: string;
  road: string;
  name: string;
  source: string;
  source_category?: string;
  work_event_type: string;
  contractor: string;
  max_impact: string;
  curr_impact: string;
  directions_affected: string;
  schedule: string;
  description: string;
  capacity_penalty: number;
  matched_edge_ids: number[];
  date_window: string;
}

export type RoadRestrictionFeature = Feature<Point | LineString, RoadRestrictionProperties>;

export interface RoadRestrictionsCollection extends FeatureCollection<Point | LineString, RoadRestrictionProperties> {
  snapshot_id: string;
  reality_tier: string;
  receipt: {
    name: string;
    sha256: string;
    retrieved_at: string | null;
    source_url: string | null;
    limitation: string;
  };
  returned: number;
  impact_counts: { High: number; Medium: number; Low: number };
}

export interface CascadeEdgeState {
  edge_id: number;
  street_name: string;
  road_class: string;
  vc_ratio: number;
  delay_multiplier: number;
  severity: 'normal' | 'elevated' | 'congested' | 'gridlock';
  geometry_4326: LineString;
}

export interface CascadeStepFrame {
  t_min: number;
  congested_edge_count: number;
  gridlock_edge_count: number;
  max_vc_ratio: number;
  mean_delay_multiplier: number;
  isolated_pipe_pressure_kpa: number;
  bypass_feeder_pressure_drop_pct: number;
  spilled_edges: CascadeEdgeState[];
}

export interface CascadeSimulationResult {
  scenario_id: string;
  anomaly_id: string;
  segment_id: string;
  tenant_id: string;
  data_classification: string;
  coupled_surface_edge_id: number;
  isolation_valve_ids: string[];
  minute_of_day: number;
  clock_label: string;
  ambient_temp_c: number;
  include_road_restrictions: boolean;
  active_restrictions_applied: number;
  dependent_buildings_count: number;
  dependent_four_plus_towers: number;
  dependent_volume_m3: number;
  dependent_feature_ids: string[];
  winter_heating_risk_level: 'CRITICAL' | 'ELEVATED' | 'MODERATE';
  offpeak_max_vc_ratio: number;
  offpeak_congested_edges: number;
  congestion_reduction_pct_if_deferred_to_night: number;
  steps: CascadeStepFrame[];
  reality_tiers: { tier: string; detail: string }[];
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

export type CivicWorkspace = 'planning' | 'mobility' | 'climate' | 'utilities';
export type RenderMode3D = 'photoreal' | 'architectural' | 'matrix';
export type PhotorealStatus = 'idle' | 'loading' | 'ready' | 'missing_key' | 'error';

export interface UnifiedSearchItem {
  kind: 'address' | 'pipeline' | 'planning' | 'energy';
  id: string;
  label: string;
  subtitle: string;
  lon: number;
  lat: number;
  in_pilot_bounds: boolean;
}

export interface TerrainElevationResult {
  lon: number;
  lat: number;
  easting_2952: number;
  northing_2952: number;
  elevation_cgvd2013_m: number | null;
  approx_wgs84_ellipsoid_m: number | null;
  source_triangle_row: number | null;
  vertical_datum: string;
  horizontal_crs: string;
  source_sha256: string | null;
  coverage_status: string;
  limitation: string;
}

export interface NearbyPlanningApp {
  application_id: string;
  application_num: string;
  application_type: string | null;
  status: string | null;
  address: string | null;
  date_submitted: string | null;
  description: string | null;
  application_url: string | null;
  distance_m: number;
}

export interface EnergyBenchmarkSummary {
  matched_facility_name: string | null;
  matched_facility_distance_m: number | null;
  property_type: string;
  reporting_year: number;
  reporting_records: number;
  median_site_eui_gj_m2: number | null;
  median_gas_gj_m2: number | null;
  median_electricity_gj_m2: number | null;
  median_ghg_kgco2e_m2: number | null;
  limitation: string;
}

export interface BuildingProfile360 {
  feature_id: string;
  snapshot_id: string;
  lon: number;
  lat: number;
  max_height_m: number | null;
  height_source: string | null;
  estimated_four_plus_storeys: boolean;
  historical_2018_height_m: number | null;
  height_delta_since_2018_m: number | null;
  matched_address: string | null;
  zoning_code: string | null;
  zoning_holding: string | null;
  zoning_fsi_total: number | null;
  zoning_height_cap_m: number | null;
  zoning_height_cap_stories: number | null;
  lidar_elevation: TerrainElevationResult;
  nearest_pipeline_id: string | null;
  distance_to_pipeline_m: number | null;
  in_pir: boolean;
  in_200m_corridor: boolean;
  active_permits_within_35m: number;
  nearby_planning_applications: NearbyPlanningApp[];
  energy_benchmark: EnergyBenchmarkSummary | null;
  disclosures: string[];
}

export interface ZoningProperties {
  zone_id: string;
  zn_zone: string;
  gen_zone: number | null;
  zn_holding: string | null;
  fsi_total: number | null;
  ht_label_m: number | null;
}

export type ZoningCollection = FeatureCollection<Polygon | MultiPolygon, ZoningProperties> & {
  returned: number;
};

export interface PlanningAppProperties {
  application_id: string;
  application_num: string;
  application_type: string | null;
  status: string | null;
  address: string | null;
  ward_name: string | null;
  date_submitted: string | null;
  description: string | null;
  application_url: string | null;
}

export type PlanningAppsCollection = FeatureCollection<Point, PlanningAppProperties> & {
  returned: number;
};

export interface EnergyFacilityProperties {
  facility_id: string;
  publisher_id: string | null;
  name: string;
  address: string | null;
  property_type: string | null;
  region: string | null;
}

export interface EnergyCohortRow {
  cohort_id: string;
  property_type: string;
  reporting_year: number;
  reporting_records: number;
  median_site_eui: number | null;
  median_gas_intensity: number | null;
  median_electricity_intensity: number | null;
  median_water_intensity: number | null;
  median_ghg_intensity: number | null;
}

export type EnergyFacilitiesCollection = FeatureCollection<Point, EnergyFacilityProperties> & {
  returned: number;
  cohorts: EnergyCohortRow[];
};

export interface FlyToTarget {
  lon: number;
  lat: number;
  label: string;
  nonce: number;
}

export type SelectedEntity =
  | { kind: 'building'; data: BuildingProperties }
  | { kind: 'road'; data: RoadProperties }
  | { kind: 'pipeline'; data: PipelineSegmentProperties }
  | { kind: 'anomaly'; data: PipelineAnomaly }
  | { kind: 'permit'; data: PermitProperties }
  | { kind: 'restriction'; data: RoadRestrictionProperties }
  | { kind: 'planning_app'; data: PlanningAppProperties }
  | { kind: 'energy_facility'; data: EnergyFacilityProperties };

export type SolarDatePreset =
  | 'spring_equinox'
  | 'summer_solstice'
  | 'autumn_equinox'
  | 'winter_solstice';

export interface HourlyShadowFrame {
  hour_local: number;
  clock_label: string;
  solar_elevation_deg: number;
  solar_azimuth_deg: number;
  shadow_length_m: number;
  shadow_area_m2: number;
  shadow_feature_4326: Feature<Polygon | MultiPolygon> | null;
}

export interface HousingYieldEstimate {
  estimated_storeys: number;
  floor_to_floor_m: number;
  footprint_area_m2: number;
  gross_floor_area_m2: number;
  net_residential_area_m2: number;
  efficiency_ratio: number;
  avg_unit_area_m2: number;
  estimated_total_units: number;
  unit_mix: {
    studio_1br: number;
    two_br: number;
    three_br_family: number;
  };
  estimated_residents: number;
  effective_lot_area_m2: number;
  lot_area_source: string;
  implied_fsi: number;
  zoning_fsi_cap: number | null;
  exceeds_zoning_fsi: boolean | null;
  estimated_annual_ghg_tonnes: number | null;
  ewrb_ghg_intensity_used: number | null;
}

export interface ShadowHousingResult {
  scenario_id: string;
  badge: string;
  label: string;
  snapshot_id: string;
  tenant_id: string;
  lon: number;
  lat: number;
  width_m: number;
  depth_m: number;
  height_m: number;
  rotation_deg: number;
  date_preset: SolarDatePreset;
  date_iso: string;
  date_label: string;
  utc_offset_hours: number;
  selected_hour: number;
  zoning_code: string | null;
  zoning_height_cap_m: number | null;
  exceeds_zoning_height_cap: boolean | null;
  height_over_cap_m: number | null;
  ground_elevation_cgvd2013_m: number | null;
  replaced_existing_buildings: number;
  housing_yield: HousingYieldEstimate;
  hourly_frames: HourlyShadowFrame[];
  selected_frame: HourlyShadowFrame;
  cumulative_sweep_area_m2: number;
  shaded_buildings_at_selected_hour: number;
  shaded_buildings_in_sweep: number;
  shaded_building_ids_at_hour: string[];
  shaded_open_space_m2_at_hour: number;
  shaded_open_space_m2_sweep: number;
  shaded_civic_facilities: string[];
  proposed_feature_4326: Feature<Polygon>;
  cumulative_sweep_feature_4326: Feature<Polygon | MultiPolygon> | null;
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

export type AccessibilityMode = 'walk' | 'cycle' | 'ems_drive';
export type CivicCategory = 'emergency' | 'library_community' | 'park_recreation' | 'transit_hub';

export interface IsochroneBand {
  minutes: number;
  baseline_area_km2: number;
  scenario_area_km2: number;
  area_delta_pct: number;
  baseline_buildings_reached: number;
  scenario_buildings_reached: number;
  buildings_delta: number;
  baseline_geometry_4326: Feature<Polygon | MultiPolygon> | null;
  scenario_geometry_4326: Feature<Polygon | MultiPolygon> | null;
}

export interface CivicDestinationAccess {
  destination_id: string;
  name: string;
  category: CivicCategory;
  lon: number;
  lat: number;
  baseline_travel_min: number | null;
  scenario_travel_min: number | null;
  delay_sec: number | null;
  baseline_status: 'REACHABLE' | 'UNREACHABLE';
  scenario_status: 'REACHABLE' | 'UNREACHABLE';
  within_target_baseline: boolean;
  within_target_scenario: boolean;
}

export interface AccessibilityResult {
  scenario_id: string;
  snapshot_id: string;
  tenant_id: string;
  coverage_scope?: 'yonge_eglinton_pilot' | 'toronto_citywide';
  mode: AccessibilityMode;
  mode_label: string;
  target_benchmark_min: number;
  origin_lon: number;
  origin_lat: number;
  origin_label: string;
  snapped_node_id: number;
  snap_distance_m: number;
  minute_of_day: number;
  clock_label: string;
  include_road_restrictions: boolean;
  active_restrictions_applied: number;
  disabled_edge_ids: number[];
  total_pilot_buildings: number;
  target_coverage_pct_baseline: number;
  target_coverage_pct_scenario: number;
  target_coverage_delta_pct: number;
  civic_access_score_baseline: number;
  civic_access_score_scenario: number;
  transit_stops_within_5min_baseline: number;
  transit_stops_within_5min_scenario: number;
  bands: IsochroneBand[];
  civic_destinations: CivicDestinationAccess[];
  tool_version: string;
  input_hash_sha256: string;
  disclosures: string[];
}

// ---------------------------------------------------------------------------
// Citywide Toronto Civic GIS Workbench Types
// ---------------------------------------------------------------------------

export type WorkbenchTab = 'applications' | 'neighbourhoods' | 'roads' | 'energy' | 'tools';

export type ChoroplethMetric =
  | 'none'
  | 'under_review_apps'
  | 'active_permits'
  | 'est_const_cost_m'
  | 'high_impact_roads_count';

export interface MapBbox {
  west: number;
  south: number;
  east: number;
  north: number;
}

export interface CivicSummary {
  city: string;
  tool_version: string;
  bounds_4326: [number, number, number, number];
  counts: {
    buildings_3d_citywide: number;
    address_points: number;
    zoning_areas: number;
    zoning_height_overlays: number;
    planning_applications: number;
    planning_applications_under_review: number;
    citywide_building_permits: number;
    citywide_permits_est_const_cost_m: number;
    toronto_neighbourhoods: number;
    road_restrictions_citywide: number;
    road_restrictions_high_impact: number;
    traffic_cameras?: number;
    energy_facilities: number;
    energy_cohorts: number;
  };
  facets: {
    wards: string[];
    statuses: { value: string; count: number }[];
    application_types: { value: string; count: number }[];
    permit_types: { value: string; count: number }[];
    road_sources: string[];
    road_source_categories?: { value: string; count: number }[];
    energy_property_types: string[];
  };
  freshness?: DatasetFreshnessResponse;
}

export interface DatasetFreshnessItem {
  key: string;
  title: string;
  provider: string;
  provenance_tier: 'official_open_data' | 'synthetic_demo';
  record_count: number;
  as_of: string | null;
  notes: string;
}

export interface DatasetFreshnessResponse {
  generated_at: string;
  summary_as_of: string;
  official_datasets: DatasetFreshnessItem[];
  synthetic_layers: DatasetFreshnessItem[];
  datasets_table?: Array<Record<string, unknown>>;
}

export type CivicProjectItemType = 'site' | 'neighbourhood' | 'application' | 'permit';

export interface CivicProjectItem {
  item_id: string;
  project_id: string;
  item_type: CivicProjectItemType;
  label: string;
  subtitle: string | null;
  lon: number;
  lat: number;
  ref_id: string | null;
  notes: string;
  tags: string[];
  metrics_json: Record<string, unknown>;
  created_at: string | null;
}

export interface TrafficCameraRow {
  camera_id: string;
  number: string;
  name: string;
  main_road: string | null;
  cross_road: string | null;
  district: string | null;
  image_url: string;
  direction_views: Record<string, string>;
  lon: number;
  lat: number;
  updated_at: string | null;
  distance_m?: number;
}

export interface TrafficCamerasResponse {
  total: number;
  returned: number;
  rows: TrafficCameraRow[];
  features: FeatureCollection<Point, TrafficCameraRow> & { returned: number };
}

export interface LiveTtcVehicleRow {
  vehicle_id: string;
  label: string;
  route_id: string;
  trip_id: string | null;
  lon: number;
  lat: number;
  bearing: number;
  speed_kmh: number | null;
  status: string;
  timestamp: number | null;
}

export interface LiveTtcAlertRow {
  alert_id: string;
  effect: string;
  routes: string[];
  stop_count: number;
  header: string;
  description: string;
}

export interface LiveTtcFeedResponse {
  live_status: 'live' | 'fallback_unavailable';
  status_message: string;
  fetched_at: string | null;
  total_vehicles: number;
  returned_vehicles: number;
  total_alerts: number;
  top_routes: { route_id: string; count: number }[];
  alerts: LiveTtcAlertRow[];
  vehicles: LiveTtcVehicleRow[];
  features: FeatureCollection<Point, LiveTtcVehicleRow> & { returned: number };
}

export interface CivicProject {
  project_id: string;
  name: string;
  description: string;
  ward_focus: string | null;
  owner_email?: string | null;
  visibility?: 'team' | 'private';
  created_at: string | null;
  updated_at: string | null;
  item_count: number;
  recent_activity?: {
    recent_apps_nearby: number;
    active_permits_nearby: number;
  };
  items: CivicProjectItem[];
}

export interface CivicCopilotCitation {
  label: string;
  value: string;
  source: string;
}

export interface CivicCopilotRecord {
  kind: string;
  label: string;
  subtitle: string;
  lon: number;
  lat: number;
  ref_id: string | null;
}

export interface CivicCopilotResponse {
  question: string;
  intent: string;
  answer_summary: string;
  citations: CivicCopilotCitation[];
  records: CivicCopilotRecord[];
  map_action: Record<string, unknown> | null;
  suggested_followups: string[];
}

export interface CivicChangeDigestResponse {
  days: number;
  ward: string | null;
  apps_window: { from: string | null; to: string | null };
  permits_window: { from: string | null; to: string | null };
  apps_count: number;
  top_applications: CivicApplicationRow[];
  permits_count: number;
  permits_est_cost_m: number;
  permits_units_created: number;
  top_permits: CitywidePermitRow[];
  high_impact_roads_count: number;
  top_high_impact_roads: CivicRoadRestrictionRow[];
}

export interface ProjectChangeDigestResponse {
  project_id: string;
  project_name: string;
  days: number;
  apps_count: number;
  permits_count: number;
  nearby_recent_applications: Array<{
    application_num: string;
    application_type: string | null;
    status: string | null;
    address: string | null;
    date_submitted: string | null;
    distance_m: number;
    near_item: string;
    lon: number;
    lat: number;
  }>;
  nearby_recent_permits: Array<{
    permit_num: string;
    permit_type: string;
    status: string;
    issued_date: string | null;
    address: string | null;
    est_const_cost: number | null;
    dwelling_units_created: number;
    distance_m: number;
    near_item: string;
    lon: number;
    lat: number;
  }>;
}

export interface WorkspaceUser {
  user_id: string;
  email: string;
  display_name: string;
  role: string;
  org_id?: string | null;
  org_name?: string | null;
  org_role?: string;
  plan_tier?: string;
  seat_limit?: number;
  brand_display_name?: string | null;
  brand_logo_url?: string | null;
  brand_accent_hex?: string | null;
  created_at: string | null;
}

export interface BillingPlanInfo {
  tier: string;
  name: string;
  price_cad_monthly: number;
  seat_limit: number;
  dossiers_per_day: number | null;
  copilot_per_day: number | null;
  features: string[];
}

export interface AuthMeResponse {
  authenticated: boolean;
  user: WorkspaceUser | null;
}

export interface CivicApplicationRow extends PlanningAppProperties {
  lon: number;
  lat: number;
}

export interface CivicApplicationsResponse {
  total_matching: number;
  returned: number;
  offset: number;
  features: FeatureCollection<Point, CivicApplicationRow> & { returned: number };
  rows: CivicApplicationRow[];
}

export interface CivicRoadRestrictionRow {
  id: string;
  road: string;
  name: string;
  source: string;
  source_category?: string;
  work_event_type: string;
  contractor: string;
  max_impact: string;
  curr_impact: string;
  directions_affected: string;
  schedule: string;
  description: string;
  capacity_penalty: number;
  lon: number;
  lat: number;
}

export interface CivicRoadRestrictionsResponse {
  total_matching: number;
  returned: number;
  impact_counts: { High: number; Medium: number; Low: number };
  receipt: {
    name: string;
    sha256: string;
    retrieved_at: string | null;
    source_url: string | null;
  };
  features: FeatureCollection<Point | LineString, CivicRoadRestrictionRow> & { returned: number };
  rows: CivicRoadRestrictionRow[];
}

export interface CivicEnergyFacilityRow extends EnergyFacilityProperties {
  lon: number;
  lat: number;
}

export interface CivicEnergyResponse {
  total_facilities: number;
  returned: number;
  features: FeatureCollection<Point, CivicEnergyFacilityRow> & { returned: number };
  facilities: CivicEnergyFacilityRow[];
  cohorts: EnergyCohortRow[];
}

export interface OverlayRecord {
  overlay_id: string;
  name: string;
  designation: string | null;
  reference_code: string | null;
  distance_m: number;
}

export interface SiteParcelInfo {
  parcel_id: string;
  feature_type: string | null;
  lot_area_m2: number;
  perimeter_m: number | null;
  est_frontage_m: number | null;
  est_depth_m: number | null;
  stated_area_raw: string | null;
  geometry_4326: Geometry | null;
}

export interface CoaPrecedentStats {
  radius_m: number;
  total_500m: number;
  approved_500m: number;
  refused_500m: number;
  other_500m: number;
  approval_rate_pct: number | null;
  recent_24m_count: number;
}

export interface SiteDossier {
  lon: number;
  lat: number;
  matched_address: string | null;
  ward_name: string | null;
  neighbourhood_name?: string | null;
  neighbourhood_code?: string | null;
  parcel?: SiteParcelInfo | null;
  zoning: {
    zn_zone: string | null;
    zn_holding: string | null;
    fsi_total: number | null;
    density: number | null;
    units: number | null;
    height_cap_m: number | null;
    height_cap_stories: number | null;
    height_label: string | null;
    zn_string?: string | null;
    has_exception?: boolean;
    exception_number?: number | null;
    bylaw_chapter?: string | null;
    bylaw_section?: string | null;
    bylaw_exception_ref?: string | null;
    holding_id?: string | null;
    coverage_pct?: number | null;
    policy_area?: string | null;
    prcnt_res?: number | null;
    prcnt_comm?: number | null;
    bylaw_url?: string | null;
  };
  regulatory_overlays?: {
    is_heritage: boolean;
    heritage_records: OverlayRecord[];
    in_hcd?: boolean;
    hcd_names?: string[];
    hcd_records?: OverlayRecord[];
    in_mtsa: boolean;
    mtsa_names: string[];
    mtsa_records: OverlayRecord[];
    in_secondary_plan?: boolean;
    secondary_plan_names?: string[];
    secondary_plan_records?: OverlayRecord[];
    in_sasp?: boolean;
    sasp_codes?: string[];
    sasp_records?: OverlayRecord[];
    in_ravine?: boolean;
    ravine_records?: OverlayRecord[];
    in_esa?: boolean;
    esa_names?: string[];
    esa_records?: OverlayRecord[];
  };
  coa_precedent_stats?: CoaPrecedentStats | null;
  nearby_coa_decisions?: Array<{
    coa_id: string;
    reference_num: string;
    address: string | null;
    hearing_date: string | null;
    decision: string | null;
    application_type: string | null;
    description: string | null;
    lon: number;
    lat: number;
    distance_m: number;
  }>;
  building: {
    feature_id: string;
    source_building_id: string;
    max_height_m: number | null;
    estimated_storeys: number | null;
    footprint_area_m2: number;
    height_source: string | null;
    building_source: string | null;
  } | null;
  lidar_elevation: TerrainElevationResult;
  terrain_relief?: TerrainReliefProfile | null;
  gta_context?: GtaSiteContext | null;
  building_permits_within_50m: number;
  active_permits_150m_cost_m?: number;
  nearby_applications: (CivicApplicationRow & { distance_m: number })[];
  nearby_permits?: (CitywidePermitRow & { distance_m: number })[];
  nearby_road_restrictions: (CivicRoadRestrictionRow & { distance_m: number })[];
  nearby_traffic_cameras?: (TrafficCameraRow & { distance_m: number })[];
  nearby_civic_facilities: (CivicEnergyFacilityRow & { distance_m: number })[];
  energy_benchmark: {
    property_type: string;
    reporting_year: number;
    reporting_records: number;
    median_site_eui_gj_m2: number | null;
    median_gas_gj_m2: number | null;
    median_electricity_gj_m2: number | null;
    median_ghg_kgco2e_m2: number | null;
  } | null;
  dossier_sha256: string;
  markdown: string;
}

export interface SavedSiteItem {
  id: string;
  label: string;
  subtitle: string;
  lon: number;
  lat: number;
  zoningCode: string | null;
  heightCapM: number | null;
  savedAt: string;
}

export interface SiteComparisonItem extends SiteDossier {
  display_label: string;
  height_headroom_m: number | null;
  nearby_apps_count: number;
  under_review_apps_count: number;
  nearby_roads_count: number;
  high_impact_roads_count: number;
  nearest_facility_name: string | null;
  nearest_facility_m: number | null;
}

export interface SiteComparisonResponse {
  count: number;
  comparison_sha256: string;
  tool_version: string;
  sites: SiteComparisonItem[];
  markdown: string;
}

export interface CitywidePermitRow {
  permit_id: string;
  permit_num: string;
  permit_type: string;
  structure_type?: string | null;
  work_type: string | null;
  status: string;
  application_date?: string | null;
  issued_date: string | null;
  address: string | null;
  postal?: string | null;
  description?: string | null;
  builder_name: string | null;
  dwelling_units_created: number;
  dwelling_units_lost?: number;
  est_const_cost: number | null;
  ground_disturbance_flag: boolean;
  lon?: number;
  lat?: number;
}

export interface CivicPermitsResponse {
  total_matching: number;
  total_est_cost_m: number;
  total_dwelling_units_created: number;
  returned: number;
  offset: number;
  features: FeatureCollection<Point, CitywidePermitRow> & { returned: number };
  rows: CitywidePermitRow[];
}

export interface NeighbourhoodRow {
  area_code: string;
  area_name: string;
  classification: string | null;
  area_km2: number;
  centroid_lon: number;
  centroid_lat: number;
  total_apps: number;
  under_review_apps: number;
  active_permits: number;
  est_const_cost_m: number;
  dwelling_units_created: number;
  civic_facilities_count: number;
  high_impact_roads_count: number;
}

export interface CivicNeighbourhoodsResponse {
  total: number;
  rows: NeighbourhoodRow[];
}

export interface NeighbourhoodBrief extends NeighbourhoodRow {
  top_applications: CivicApplicationRow[];
  top_permits: CitywidePermitRow[];
  facilities: CivicEnergyFacilityRow[];
  brief_sha256: string;
  tool_version: string;
  markdown: string;
}

export interface SavedScenarioItem {
  scenario_id: string;
  baseline_snapshot_id: string;
  tenant_id: string;
  scenario_type: string;
  title: string;
  assumptions: Record<string, unknown>;
  created_at: string | null;
  metric_name: string | null;
  metric_value: number | null;
  metric_unit: string | null;
  baseline_value: number | null;
  delta_value: number | null;
  input_hash_sha256: string | null;
}

export interface TerrainReliefProfile {
  lon: number;
  lat: number;
  radius_m: number;
  center_m: number | null;
  min_m: number | null;
  max_m: number | null;
  relief_m: number | null;
  avg_slope_pct: number | null;
  coverage_status: string;
  samples?: Array<{ dx_m: number; dy_m: number; elevation_cgvd2013_m: number }>;
}

export interface GtaApplicationRow {
  gta_app_id: string;
  municipality_id?: string;
  municipality_name: string;
  file_num: string;
  app_type: string | null;
  status: string | null;
  address: string | null;
  description: string | null;
  date_received: string | null;
  lon: number;
  lat: number;
  distance_m?: number;
}

export interface GtaSiteContext {
  municipality_id: string;
  name: string;
  region: string;
  area_km2: number;
  app_count: number;
  address_count: number;
  coverage_tier: string;
  licence: string;
  nearby_gta_applications: GtaApplicationRow[];
}

export interface GtaMunicipalitySummary {
  municipality_id: string;
  name: string;
  region: string;
  area_km2: number;
  lon: number;
  lat: number;
  app_count: number;
  address_count: number;
  coverage_tier: string;
  licence: string;
}

export interface GtaSummaryResponse {
  total_municipalities: number;
  total_gta_apps: number;
  total_gta_addresses: number;
  municipalities: GtaMunicipalitySummary[];
}

export interface AssembledParcelItem {
  parcel_id: string;
  feature_type: string | null;
  area_m2: number;
  est_frontage_m: number | null;
  est_depth_m: number | null;
  lon: number;
  lat: number;
  address: string | null;
}

export interface ParcelAssemblyResult {
  parcel_count: number;
  parcels: AssembledParcelItem[];
  combined_area_m2: number;
  combined_area_sqft: number;
  combined_perimeter_m: number;
  est_frontage_m: number;
  est_depth_m: number;
  is_contiguous: boolean;
  centroid_lon: number;
  centroid_lat: number;
  zoning_codes: string[];
  min_fsi_cap: number | null;
  max_fsi_cap: number | null;
  min_height_cap_m: number | null;
  max_height_cap_m: number | null;
  overlay_flags: {
    is_heritage: boolean;
    in_hcd: boolean;
    in_mtsa: boolean;
    in_secondary_plan: boolean;
    in_sasp: boolean;
    in_ravine: boolean;
    in_esa: boolean;
  };
  merged_geometry_4326: Geometry | null;
  assembly_sha256: string;
}

export interface SharedDossierResponse {
  share_id: string;
  title: string;
  lon: number;
  lat: number;
  payload: {
    dossier: SiteDossier;
    assembly?: ParcelAssemblyResult | null;
  };
  brand: {
    firmName?: string | null;
    preparedBy?: string | null;
    logoUrl?: string | null;
    accentHex?: string | null;
  };
  payload_sha256: string;
  verified?: boolean;
  created_at: string | null;
}

export interface WatchRadiusResponse {
  project_id: string;
  item_id: string;
  already_watching: boolean;
  label: string;
  radius_m: number;
  frequency: string;
  counts: {
    under_review_apps: number;
    total_apps: number;
    active_permits: number;
    coa_24m: number;
  };
  digest_preview_url: string;
}

export type CivicTwinLayerKey =
  | 'rentsafe'
  | 'hospitals_er'
  | 'childcare'
  | 'schools'
  | 'libraries'
  | 'affordable_housing';

export interface CivicTwinLayerFeatureProps {
  id: string;
  layer: CivicTwinLayerKey;
  title: string;
  color: string;
  address?: string | null;
  // RentSafeTO
  score?: number | null;
  units?: number | null;
  year_built?: number | null;
  evaluation_year?: number | null;
  ward_number?: number | null;
  tier?: string | null;
  // Hospitals / ER
  is_er?: boolean;
  pia_mean_hrs?: number | null;
  admit_mean_hrs?: number | null;
  latest_period?: string | null;
  badge?: string | null;
  // Childcare
  spaces?: number | null;
  cwelcc_flag?: boolean;
  auspice?: string | null;
  subsidy?: boolean;
  // Schools
  school_type?: string | null;
  board?: string | null;
  // Libraries
  workstations?: number | null;
  // Affordable Housing
  status?: string | null;
  affordable_homes?: number | null;
  rgi_homes?: number | null;
  supportive_homes?: number | null;
}

export interface CivicTwinLayerCollection {
  type: 'FeatureCollection';
  total: number;
  returned: number;
  features: Array<{
    type: 'Feature';
    geometry: Point;
    properties: CivicTwinLayerFeatureProps;
  }>;
}

export interface CivicTwinLayersResponse {
  layers: Partial<Record<CivicTwinLayerKey, CivicTwinLayerCollection>>;
  counts: Partial<Record<CivicTwinLayerKey, number>>;
}

export type TwinTheme = 'light' | 'dark';

export type WardOverlayMetricKey =
  | 'none'
  | 'crime_total'
  | 'rentsafe_avg_score'
  | 'parkland_pct'
  | 'requests_311'
  | 'childcare_spaces'
  | 'collisions';

export interface WardCivicOverlayFeatureProps {
  ward_number: number;
  ward_name: string;
  area_km2: number;
  centroid_lon: number;
  centroid_lat: number;
  crime_total: number;
  rentsafe_avg_score: number;
  parkland_pct: number;
  requests_311: number;
  childcare_spaces: number;
  collisions: number;
}

export interface WardCivicOverlayResponse {
  type: 'FeatureCollection';
  total: number;
  metrics: Exclude<WardOverlayMetricKey, 'none'>[];
  ranges: Record<string, { min: number; max: number }>;
  features: Array<{
    type: 'Feature';
    geometry: Polygon | MultiPolygon;
    properties: WardCivicOverlayFeatureProps;
  }>;
}
