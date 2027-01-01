/**
 * Strict TypeScript contracts for the Toronto Civic Operations Dashboard API.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

import type { CivicTwinLayerKey } from '../types';

export type DashboardPillar =
  | 'overview'
  | 'map'
  | 'roads'
  | 'transit'
  | 'safety'
  | 'housing'
  | 'climate'
  | 'renters'
  | 'finances'
  | 'education'
  | 'governance'
  | 'waste'
  | 'infrastructure'
  | 'hospitals'
  | 'parks';

export type PillarCoverageState = 'live' | 'federal_provincial' | 'planned';

export interface CivicMapFocusTarget {
  lon: number;
  lat: number;
  label: string;
  layer?: CivicTwinLayerKey;
  ward?: number | null;
}

export interface JurisdictionSummary {
  jurisdiction_id: string;
  name: string;
  province_code: string;
  region_group: 'Toronto' | 'GTA' | 'Ontario' | 'Canada' | string;
  statcan_csd_uid: string;
  centroid_lon: number;
  centroid_lat: number;
  bbox: number[];
  geo_unit_label: string;
  has_wards: boolean;
  has_neighbourhoods: boolean;
  public_visible?: boolean;
  official_portal_url: string;
  pillar_coverage: Partial<Record<DashboardPillar, PillarCoverageState>>;
  climate_months_synced?: number;
  climate_year_range?: number[] | null;
}

export interface JurisdictionsCatalogResponse {
  default_jurisdiction: string;
  total_jurisdictions: number;
  groups: string[];
  jurisdictions: JurisdictionSummary[];
  coverage_summary: {
    live_full_cities: number;
    live_climate_cities: number;
    total_catalog_cities: number;
  };
}

export interface CoverageNotice {
  status: PillarCoverageState;
  phase: string;
  message: string;
  official_portal_url: string;
  live_pillars: DashboardPillar[];
}

export type DashboardTheme = 'light' | 'dark';

export type GeoLevel = 'ward' | 'neighbourhood';

export interface NeighbourhoodItem {
  area_code: string;
  area_name: string;
  ward_number: number | null;
  area_km2: number;
}

export interface NeighbourhoodFeatureProps {
  area_code: string;
  area_name: string;
  area_km2: number;
  centroid_lon: number;
  centroid_lat: number;
  ward_number: number | null;
}

export interface NeighbourhoodScorecardRow {
  area_code: string;
  area_name: string;
  ward_number: number | null;
  area_km2: number;
  ksi_total: number;
  ksi_fatal: number;
  ase_cameras?: number;
  waste_bins: number;
  watermain_breaks: number;
  bridges: number;
  health_facilities: number;
  hospitals: number;
  ambulance_stations: number;
  parkland_ha: number;
  parkland_pct: number;
  park_facilities: number;
  active_permits: number;
  total_apps: number;
}

export interface ProvenanceBadge {
  dataset_id: string;
  source: string;
  title: string;
  coverage: string;
  synced_at?: string | null;
  sha256_prefix?: string | null;
  source_url?: string | null;
}

export interface DatasetReceipt {
  dataset_id: string;
  provider: string;
  title: string;
  source_url?: string | null;
  license: string;
  sha256_prefix: string;
  source_crs: string;
  retrieved_at?: string | null;
  quality_notes?: string | null;
}

export interface WardFeatureProps {
  ward_number: number;
  ward_name: string;
  ward_short_code?: string;
  area_km2: number;
  centroid_lon: number;
  centroid_lat: number;
}

export interface LiveOpsSnapshot {
  road_restrictions: {
    active_total: number;
    high_impact: number;
    synced_at?: string | null;
    status: string;
  };
  ttc: {
    active_vehicles: number;
    active_alerts: number;
    status: string;
    fetched_at?: string | null;
  };
  bikeshare: {
    stations_total: number;
    bikes_available: number;
    ebikes_available: number;
    docks_available: number;
    status: string;
    fetched_at?: string | null;
  };
  traffic_cameras: {
    total: number;
    status: string;
  };
}

export interface DashboardMeta {
  wards: WardFeatureProps[];
  wards_geojson: GeoJSON.FeatureCollection<GeoJSON.Geometry, WardFeatureProps>;
  neighbourhoods: string[];
  neighbourhood_items?: NeighbourhoodItem[];
  neighbourhoods_geojson?: GeoJSON.FeatureCollection<GeoJSON.Geometry, NeighbourhoodFeatureProps>;
  available_years?: number[];
  pillar_years?: Partial<Record<DashboardPillar, number[]>>;
  year_ranges: Record<string, { min: number | null; max: number | null }>;
  datasets: DatasetReceipt[];
  live_ops: LiveOpsSnapshot;
  active_jurisdiction?: JurisdictionSummary;
  jurisdictions?: JurisdictionSummary[];
  coverage_summary?: {
    live_full_cities: number;
    live_climate_cities: number;
    total_catalog_cities: number;
  };
}

export interface YearCompareMetric {
  id: string;
  pillar: DashboardPillar;
  label: string;
  unit: string;
  value_a: number | null;
  value_b: number | null;
  diff: number | null;
  pct_change: number | null;
  good_direction: 'up' | 'down' | 'neutral';
  coverage_note: string;
  has_both: boolean;
}

export interface YearCompareMonthlyPoint {
  month: string;
  value_a: number | null;
  value_b: number | null;
}

export interface YearCompareResponse {
  year_a: number;
  year_b: number;
  scope: {
    ward_number: number | null;
    neighbourhood: string | null;
    containing_ward: number | null;
    label: string;
  };
  metrics: YearCompareMetric[];
  monthly_series: {
    roads: YearCompareMonthlyPoint[];
    roads_fatal?: YearCompareMonthlyPoint[];
    roads_ped?: YearCompareMonthlyPoint[];
    roads_cyc?: YearCompareMonthlyPoint[];
    transit: YearCompareMonthlyPoint[];
    transit_subway?: YearCompareMonthlyPoint[];
    transit_bus?: YearCompareMonthlyPoint[];
    transit_streetcar?: YearCompareMonthlyPoint[];
    transit_ridership?: YearCompareMonthlyPoint[];
    waste: YearCompareMonthlyPoint[];
    infrastructure: YearCompareMonthlyPoint[];
    infrastructure_open?: YearCompareMonthlyPoint[];
    hospitals_er?: YearCompareMonthlyPoint[];
    safety?: YearCompareMonthlyPoint[];
    housing_homeless?: YearCompareMonthlyPoint[];
    housing_moved?: YearCompareMonthlyPoint[];
    climate_precip?: YearCompareMonthlyPoint[];
    climate_temp?: YearCompareMonthlyPoint[];
  };
}

export interface DashboardKpi {
  id: string;
  pillar?: DashboardPillar;
  label: string;
  value?: number;
  display_value: string;
  sublabel: string;
  delta_pct?: number | null;
  delta_hint?: string;
  good_direction?: 'up' | 'down' | 'neutral';
  provenance: ProvenanceBadge;
}

export interface WardScorecardRow {
  ward_number: number;
  ward_name: string;
  area_km2: number;
  ksi_total: number;
  ksi_fatal: number;
  ase_cameras?: number;
  waste_bins: number;
  requests_311: number;
  waste_311: number;
  open_311: number;
  watermain_breaks: number;
  bridges: number;
  health_facilities: number;
  hospitals: number;
  ambulance_stations: number;
  parkland_ha: number;
  parkland_pct: number;
  park_facilities: number;
  street_trees: number;
}

export interface CivicSignal {
  pillar: DashboardPillar;
  severity: 'warn' | 'info' | 'good';
  title: string;
  detail: string;
  ward_number: number | null;
}

export interface MapPointFeature {
  id: string;
  label: string;
  category: string;
  lon: number;
  lat: number;
}

export interface ScopeInfo {
  jurisdiction_id?: string;
  ward_number: number | null;
  neighbourhood?: string | null;
  containing_ward?: number | null;
  year_from: number | null;
  year_to: number | null;
  station_id?: string;
  station_name?: string;
  note?: string;
}

export interface GtaWardScorecardRow {
  ward_number: number;
  ward_name: string;
  area_km2: number;
  park_count: number;
  parkland_ha: number;
  parkland_pct: number;
  cycling_km: number;
  civic_assets: number;
  transit_stops: number;
  centroid_lon?: number | null;
  centroid_lat?: number | null;
}

export interface OverviewResponse {
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  scope: ScopeInfo;
  live_ops: LiveOpsSnapshot;
  kpis: DashboardKpi[];
  ward_scorecard: WardScorecardRow[];
  gta_ward_scorecard?: GtaWardScorecardRow[];
  neighbourhood_scorecard?: NeighbourhoodScorecardRow[];
  signals: CivicSignal[];
  provenance: ProvenanceBadge;
}

export interface ClimateResponse {
  pillar: 'climate';
  coverage_status: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  annual_trend: Array<{
    year: number;
    mean_temp_c: number | null;
    max_temp_c: number | null;
    min_temp_c: number | null;
    total_precip_mm: number | null;
    extreme_heat_days: number;
    extreme_cold_days: number;
    heavy_rain_days: number;
    obs_days: number;
  }>;
  monthly_climate: Array<{
    period: string;
    month_label: string;
    mean_temp_c: number | null;
    max_temp_c: number | null;
    min_temp_c: number | null;
    total_precip_mm: number | null;
    extreme_heat_days: number;
    heavy_rain_days: number;
  }>;
  aqhi_live: Array<{
    location_name: string;
    aqhi_value: number | null;
    risk_level: string;
    observed_at: string | null;
  }>;
  hydrometric_gauges: Array<{
    station_number: string;
    station_name: string;
    water_level_m: number | null;
    discharge_cms: number | null;
    observed_at: string | null;
  }>;
  beach_water_quality: {
    annual_summary: Array<{
      year: number;
      samples: number;
      safe_samples: number;
      advisory_samples: number;
      safe_pct: number;
      mean_ecoli: number | null;
    }>;
    by_beach: Array<{
      beach_name: string;
      samples: number;
      safe_samples: number;
      advisory_samples: number;
      safe_pct: number;
      mean_ecoli: number | null;
      max_ecoli: number | null;
    }>;
  };
  storm_311_trend: Array<{
    year: number;
    storm_requests: number;
  }>;
  city_benchmark: Array<{
    jurisdiction_id: string;
    name: string;
    province_code: string;
    region_group: string;
    station_name: string;
    benchmark_year: number;
    mean_temp_c: number | null;
    total_precip_mm: number | null;
    extreme_heat_days: number;
    extreme_cold_days: number;
    heavy_rain_days: number;
    latest_aqhi: number | null;
  }>;
  provenance: Record<string, ProvenanceBadge>;
}

export interface RentersResponse {
  pillar: 'renters';
  coverage_status: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  rentsafe_by_ward?: Array<{
    ward_number: number;
    ward_name: string;
    buildings: number;
    total_units: number;
    avg_score: number;
    below_65_count: number;
  }>;
  rentsafe_score_bands?: Array<{ band: string; count: number }>;
  rentsafe_buildings_table?: Array<{
    rsn: string;
    site_address: string;
    ward_number: number | null;
    ward_name: string | null;
    year_built: number | null;
    confirmed_storeys: number | null;
    confirmed_units: number | null;
    property_type: string | null;
    current_score: number | null;
    evaluation_year: number | null;
    lon: number | null;
    lat: number | null;
  }>;
  str_by_ward?: Array<{
    ward_number: number;
    ward_name: string;
    active_count: number;
  }>;
  str_by_property_type?: Array<{
    property_type: string;
    active_count: number;
  }>;
  dinesafe_annual?: Array<{
    year: number;
    pass_count: number;
    conditional_count: number;
    closed_count: number;
    total_inspections: number;
    pass_rate_pct: number;
  }>;
  dinesafe_by_ward?: Array<{
    ward_number: number;
    ward_name: string;
    pass_count: number;
    conditional_count: number;
    closed_count: number;
    issue_count: number;
    total_inspections: number;
    pass_rate_pct: number;
  }>;
  dinesafe_by_type?: Array<{
    establishment_type: string;
    total_inspections: number;
    pass_count: number;
    conditional_count: number;
    closed_count: number;
    issue_rate_pct: number;
  }>;
  provenance: Record<string, ProvenanceBadge>;
}

export interface RoadsResponse {
  pillar: 'roads';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  annual_trend: Array<{
    year: number;
    fatal: number;
    non_fatal: number;
    pedestrian: number;
    cyclist: number;
    automobile: number;
    motorcycle: number;
  }>;
  monthly_trend?: Array<{
    month: string;
    fatal: number;
    non_fatal: number;
    pedestrian: number;
    cyclist: number;
    automobile: number;
    motorcycle: number;
  }>;
  by_ward: Array<{
    ward_number: number;
    ward_name: string;
    ksi_count?: number;
    fatal_count?: number;
    ase_cameras?: number;
    area_km2?: number;
    segments?: number;
    km?: number;
  }>;
  by_type?: Array<{ name: string; segments: number; km: number }>;
  by_neighbourhood?: Array<{
    neighbourhood_name: string;
    ksi_count: number;
    fatal_count: number;
    ase_cameras?: number;
  }>;
  restrictions_by_severity: Array<{ name: string; value: number }>;
  restrictions_by_road_class: Array<{ name: string; value: number }>;
  closures_table: Array<{
    id: string;
    name: string;
    road_class: string;
    impact: string;
    type: string;
    lon: number | null;
    lat: number | null;
  }>;
  cycling_summary?: {
    total_km: number;
    segments: number;
    by_type: Array<{ name: string; km: number }>;
    by_ward: Array<{ ward_number: number; ward_name: string; km: number }>;
  };
  traffic_volumes?: {
    total_sites: number;
    avg_daily_vol: number;
    avg_speed: number | null;
    avg_p85_speed: number | null;
    busiest_corridors: Array<{
      count_id: string;
      location_name: string;
      avg_daily_vol: number;
      avg_weekday_vol: number | null;
      avg_speed: number | null;
      p85_speed: number | null;
      ward_number: number | null;
      neighbourhood_name: string | null;
    }>;
    by_ward: Array<{
      ward_number: number;
      ward_name: string;
      avg_daily_vol: number;
      sites: number;
    }>;
  };
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface TransitResponse {
  pillar: 'transit';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  agency_name?: string;
  by_ward?: Array<{ ward_number: number; ward_name: string; stop_count: number }>;
  gta_top_routes?: Array<{
    route_id: string;
    route_short_name: string;
    route_long_name: string;
    route_type_label: string;
    trip_count: number;
  }>;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  by_mode: Array<{ mode: string; incidents: number; delay_min: number; avg_delay_min: number }>;
  monthly_trend: Array<{
    period: string;
    subway_min: number;
    bus_min: number;
    streetcar_min: number;
    lrt_min?: number;
    total_incidents: number;
  }>;
  ridership_monthly?: Array<{
    period: string;
    rides: number;
    target: number | null;
    rides_m: number;
    target_m: number | null;
  }>;
  ridership_latest?: {
    monthly_rides: number | null;
    weekday_rides: number | null;
    period: string | null;
  };
  top_causes: Array<{ cause: string; mode: string; incidents: number; delay_min: number }>;
  top_routes: Array<{ mode: string; route: string; incidents: number; delay_min: number }>;
  live_alerts: Array<{
    id?: string;
    header?: string;
    description?: string;
    effect?: string;
    routes?: string[];
  }>;
  bikeshare: {
    summary: LiveOpsSnapshot['bikeshare'] & {
      mechanical_available?: number;
      empty_stations?: number;
      full_stations?: number;
      utilization_pct?: number;
    };
    source_status: string;
    fetched_at?: string | null;
    top_stations: Array<{
      station_id: string;
      name: string;
      capacity: number;
      bikes_available: number;
      ebikes_available: number;
      mechanical_available: number;
      docks_available: number;
    }>;
  };
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface WasteResponse {
  pillar: 'waste';
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  bins_by_ward: Array<{ ward_number: number; ward_name: string; waste_bins: number }>;
  bins_by_neighbourhood?: Array<{ neighbourhood_name: string; waste_bins: number }>;
  by_frequency: Array<{ freq: string; count: number }>;
  sw_311_monthly: Array<{ period: string; requests: number; open_requests: number }>;
  sw_311_categories: Array<{ name: string; value: number }>;
  schedule_by_year: Array<{
    year: number;
    garbage: number;
    recycling: number;
    green_bin: number;
    yard_waste: number;
  }>;
  highlighted_year?: number | null;
  capital_plan: Array<{ year: number; cad_millions: number }>;
  park_waste_summary?: {
    total_sites: number;
    total_litter_bins: number;
    total_recycling_bins: number;
    recycling_share_pct: number;
    by_ward: Array<{
      ward_number: number;
      ward_name: string;
      litter_bins: number;
      recycling_bins: number;
    }>;
    top_parks: Array<{
      park_name: string;
      ward_number: number | null;
      litter_bins: number;
      recycling_bins: number;
    }>;
  };
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface InfrastructureResponse {
  pillar: 'infrastructure';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  sr_monthly: Array<{ period: string; total: number; open: number }>;
  by_division: Array<{ name: string; total: number; open_cnt: number }>;
  by_type?: Array<{ name: string; total: number; open_cnt: number }>;
  by_ward: Array<{
    ward_number: number;
    ward_name: string;
    requests_311: number;
    open_311: number;
    closed_311?: number;
  }>;
  by_neighbourhood?: Array<{
    neighbourhood_name: string;
    watermain_breaks: number;
    bridges: number;
    active_permits: number;
  }>;
  watermain_trend: Array<{ year: number; breaks: number }>;
  highlighted_watermain_year?: number | null;
  bridges_by_decade: Array<{ decade: string; count: number }>;
  capital_by_program: Array<{ name: string; cad_millions: number }>;
  existing_assets: { active_building_permits: number; municipal_energy_facilities: number };
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface ErHospitalRow {
  org_id: number;
  org_name: string;
  ward_number: number | null;
  neighbourhood_name: string | null;
  pia_mean_hrs: number | null;
  pia_p90_hrs: number | null;
  pia_cases: number | null;
  low_mean_hrs: number | null;
  low_pct_target: number | null;
  nah_mean_hrs: number | null;
  nah_pct_target: number | null;
  admit_mean_hrs: number | null;
  admit_p90_hrs: number | null;
  admit_pct_target: number | null;
}

export interface ErMonthlyPoint {
  period: string;
  toronto_pia?: number | null;
  ontario_pia?: number | null;
  toronto_l?: number | null;
  ontario_l?: number | null;
  toronto_nah?: number | null;
  ontario_nah?: number | null;
  toronto_a?: number | null;
  ontario_a?: number | null;
}

export interface ErWaitTimesSummary {
  latest_period: string | null;
  source_status: string;
  scope_note?: string | null;
  fetched_at?: string | null;
  ontario_benchmark: Record<
    string,
    {
      mean_hrs: number | null;
      p90_hrs: number | null;
      pct_within_target: number | null;
      target_hrs: number | null;
    }
  >;
  toronto_summary: {
    reporting_eds: number;
    avg_pia_hrs: number | null;
    avg_admit_hrs: number | null;
    total_monthly_visits: number;
  };
  hospitals_latest: ErHospitalRow[];
  monthly_trend: ErMonthlyPoint[];
  provenance?: ProvenanceBadge | null;
}

export interface SyncRunRow {
  run_id: string;
  started_at: string | null;
  finished_at: string | null;
  status: string;
  mode: string;
  datasets_updated: string[];
  summary: Record<string, unknown>;
}

export interface SyncStatusResponse {
  total_datasets: number;
  verified_sha256_count: number;
  latest_retrieved_at: string | null;
  runs: SyncRunRow[];
}

export interface HospitalCityBenchmarkRow {
  jurisdiction_id: string;
  city_name: string;
  reporting_eds: number;
  avg_pia_hrs: number | null;
  avg_admit_hrs: number | null;
  low_pct_target: number | null;
  total_monthly_visits: number;
}

export interface CmhcHousingAnnualRow {
  jurisdiction_id: string;
  year: number;
  cma_name: string;
  is_cma_proxy: boolean;
  avg_rent_bachelor: number | null;
  avg_rent_1br: number | null;
  avg_rent_2br: number | null;
  avg_rent_3br: number | null;
  vacancy_rate_pct: number | null;
  housing_starts_total: number | null;
  housing_starts_single: number | null;
  housing_starts_multi: number | null;
}

export interface CmhcCityBenchmarkRow {
  jurisdiction_id: string;
  city_name: string;
  province_code: string;
  avg_rent_2br: number | null;
  avg_rent_1br: number | null;
  vacancy_rate_pct: number | null;
  housing_starts_total: number | null;
  rent_year: number | null;
}

export interface StatcanCsiAnnualRow {
  year: number;
  cma_name: string;
  is_cma_proxy: boolean;
  csi_overall: number | null;
  csi_violent: number | null;
  csi_non_violent: number | null;
  csi_yoy_pct: number | null;
  canada_csi: number | null;
  ontario_csi: number | null;
}

export interface StatcanCsiBenchmarkRow {
  jurisdiction_id: string;
  city_name: string;
  province_code: string;
  csi_overall: number | null;
  csi_violent: number | null;
  csi_non_violent: number | null;
  csi_yoy_pct: number | null;
}

export interface OntarioFirAnnualRow {
  year: number;
  municipality_label: string;
  population: number | null;
  households: number | null;
  revenues_m: number;
  expenses_m: number;
  property_tax_m: number;
  spend_per_capita: number | null;
  net_financial_assets_m: number;
}

export interface OntarioFirCategoryRow {
  category: string;
  amount_m: number;
}

export interface OntarioFirBenchmarkRow {
  jurisdiction_id: string;
  city_name: string;
  year: number;
  population: number | null;
  expenses_m: number;
  revenues_m: number;
  spend_per_capita: number | null;
  tax_per_capita: number | null;
}

export interface HospitalsResponse {
  pillar: 'hospitals';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  city_benchmark?: HospitalCityBenchmarkRow[];
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  by_type: Array<{ name: string; value: number }>;
  by_ward: Array<{
    ward_number: number;
    ward_name: string;
    total: number;
    hospitals: number;
    ambulance_stations: number;
  }>;
  by_neighbourhood?: Array<{
    neighbourhood_name: string;
    total: number;
    hospitals: number;
    ambulance_stations: number;
  }>;
  ems_response_trend: Array<{
    year: number;
    SCA?: number;
    SCA_target?: number;
    CTAS_1?: number;
    CTAS_1_target?: number;
    CTAS_2?: number;
    CTAS_2_target?: number;
    CTAS_3?: number;
  }>;
  prehospital_trend: Array<{ year: number; requests?: number; transports?: number }>;
  highlighted_year?: number | null;
  er_wait_times?: ErWaitTimesSummary;
  facilities: Array<{
    facility_id: string;
    name: string;
    facility_type: string;
    address: string | null;
    hospital_group: string | null;
    ward_number: number | null;
    neighbourhood_name: string | null;
    lon: number;
    lat: number;
  }>;
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface ParksResponse {
  pillar: 'parks';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  by_ward: Array<{
    ward_number: number;
    ward_name: string;
    area_km2: number;
    parkland_ha: number;
    parkland_pct: number;
    green_space_count: number;
  }>;
  by_neighbourhood?: Array<{
    neighbourhood_name: string;
    area_km2: number;
    parkland_ha: number;
    parkland_pct: number;
    green_space_count: number;
  }>;
  by_class: Array<{ name: string; count: number; hectares: number }>;
  facilities_by_type: Array<{ name: string; value: number }>;
  top_amenities: Array<{ name: string; value: number }>;
  top_species: Array<{ species: string; count: number; avg_dbh_cm: number | null }>;
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface AskCivicHighlight {
  label: string;
  value: string;
  detail: string;
}

export interface AskCivicTable {
  title: string;
  columns: string[];
  rows: string[][];
}

export interface AskCivicNavigation {
  label: string;
  pillar: DashboardPillar;
  ward: number | null;
  neighbourhood: string | null;
  year: number | null;
  compare_year: number | null;
}

export interface AskCivicResponse {
  question: string;
  intent: string;
  headline: string;
  answer: string;
  highlights: AskCivicHighlight[];
  table: AskCivicTable | null;
  sources: string[];
  navigate: AskCivicNavigation | null;
  follow_ups: string[];
}

export interface SafetyResponse {
  pillar: 'safety';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  csi_annual?: StatcanCsiAnnualRow[];
  city_benchmark?: StatcanCsiBenchmarkRow[];
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  annual_trend: Array<{
    year: number;
    total: number;
    assault: number;
    auto_theft: number;
    break_enter: number;
    robbery: number;
    theft_over: number;
  }>;
  monthly_trend: Array<{
    month: string;
    total: number;
    assault: number;
    auto_theft: number;
    break_enter: number;
    robbery: number;
  }>;
  by_category: Array<{ name: string; value: number }>;
  by_premises: Array<{ name: string; value: number }>;
  by_ward: Array<{
    ward_number: number;
    ward_name: string;
    incident_count: number;
    assault: number;
    auto_theft: number;
    break_enter: number;
  }>;
  by_neighbourhood: Array<{
    neighbourhood_name: string;
    incident_count: number;
    assault: number;
    auto_theft: number;
    break_enter: number;
  }>;
  provenance: Record<string, ProvenanceBadge>;
}

export interface HousingResponse {
  pillar: 'housing';
  coverage_status?: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction?: JurisdictionSummary;
  cmhc_annual?: CmhcHousingAnnualRow[];
  city_benchmark?: CmhcCityBenchmarkRow[];
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  shelter_monthly: Array<{
    period: string;
    actively_homeless: number;
    newly_identified: number;
    moved_to_housing: number;
    returned_from_housing: number;
    returned_to_shelter: number;
    age_under_16: number;
    age_16_24: number;
    age_25_34: number;
    age_35_44: number;
    age_45_54: number;
    age_55_64: number;
    age_65_over: number;
  }>;
  shelter_by_group: Array<{
    group_name: string;
    actively_homeless: number;
    newly_identified: number;
    moved_to_housing: number;
  }>;
  social_quarterly: Array<{
    quarter: string;
    year: number;
    quarter_num: number;
    subsidized_units: number | null;
    affordable_units: number | null;
  }>;
  pipeline_by_status: Array<{ name: string; projects: number; affordable_homes: number }>;
  pipeline_by_ward: Array<{
    ward_number: number;
    ward_name: string;
    projects: number;
    affordable_homes: number;
    rgi_homes: number;
    supportive_homes: number;
  }>;
  pipeline_by_neighbourhood: Array<{
    neighbourhood_name: string;
    projects: number;
    affordable_homes: number;
    rgi_homes: number;
  }>;
  projects_table: Array<{
    project_id: string;
    address: string;
    status: string;
    ward_number: number | null;
    neighbourhood_name: string | null;
    affordable_homes: number;
    rent_controlled_homes: number;
    rgi_homes: number;
    supportive_homes: number;
    lon: number | null;
    lat: number | null;
  }>;
  map_points: MapPointFeature[];
  provenance: Record<string, ProvenanceBadge>;
}

export interface LocateAreaResponse {
  matched: boolean;
  match_type: string;
  query: string;
  resolved_label: string | null;
  lon: number | null;
  lat: number | null;
  ward_number: number | null;
  ward_name: string | null;
  neighbourhood_name: string | null;
  area_code: string | null;
  message: string;
}

export interface ReportCardMetric {
  id: string;
  pillar: DashboardPillar;
  label: string;
  value: number;
  display_value: string;
  toronto_avg: number;
  display_avg: string;
  rank: number;
  total_areas: number;
  percentile: number;
  higher_is_better: boolean | null;
  note: string;
}

export interface AreaReportCardResponse {
  level: 'ward' | 'neighbourhood';
  area_label: string;
  ward_number: number | null;
  neighbourhood_name: string | null;
  area_km2: number;
  total_areas: number;
  overall_score: number;
  metrics: ReportCardMetric[];
  strengths: string[];
  watch_areas: string[];
  sources: string[];
}

export interface DossierLocationInfo {
  matched: boolean;
  match_type: string;
  query: string;
  resolved_label: string | null;
  lon: number | null;
  lat: number | null;
  ward_number: number | null;
  ward_name: string | null;
  neighbourhood_name: string | null;
  area_code: string | null;
  message: string;
}

export interface DossierNearbyHospital {
  facility_id: string;
  name: string;
  address: string | null;
  hospital_group: string | null;
  distance_km: number;
}

export interface DossierNearbyEr {
  org_id: number;
  name: string;
  distance_km: number;
  pia_mean_hrs: number | null;
  admit_mean_hrs: number | null;
  latest_period: string | null;
}

export interface DossierNearbyLibrary {
  branch_code: string;
  branch_name: string;
  tier: string;
  address: string;
  distance_km: number;
}

export interface DossierNearbyChildcareItem {
  centre_id: string;
  name: string;
  address: string;
  auspice: string;
  totspace: number;
  cwelcc_flag: boolean;
  subsidy: boolean;
  distance_km: number;
}

export interface DossierNearbySchoolItem {
  school_id: string;
  name: string;
  board: string;
  school_level: string;
  school_type: string;
  address: string;
  distance_km: number;
}

export interface DossierNearbyRentsafeItem {
  rsn: string;
  site_address: string;
  current_score: number | null;
  confirmed_units: number | null;
  year_built: number | null;
  evaluation_year: number | null;
  distance_m: number;
}

export interface DossierNearbySummary {
  anchor_lon: number;
  anchor_lat: number;
  anchor_source: 'address' | 'neighbourhood_centroid' | 'ward_centroid';
  nearest_hospital: DossierNearbyHospital | null;
  nearest_er: DossierNearbyEr | null;
  nearest_library: DossierNearbyLibrary | null;
  libraries_top3: DossierNearbyLibrary[];
  childcare_1500m: {
    radius_m: number;
    centres_count: number;
    total_spaces: number;
    cwelcc_centres: number;
    cwelcc_spaces: number;
    closest: DossierNearbyChildcareItem[];
  };
  schools_1500m: {
    radius_m: number;
    count: number;
    by_level: Record<string, number>;
    closest: DossierNearbySchoolItem[];
  };
  rentsafe_500m: {
    radius_m: number;
    count: number;
    avg_score: number | null;
    below_65_count: number;
    exact_building: DossierNearbyRentsafeItem | null;
    closest: DossierNearbyRentsafeItem[];
  };
}

export interface AddressDossierResponse {
  matched: boolean;
  query: string;
  location: DossierLocationInfo;
  anchor_source: 'address' | 'neighbourhood_centroid' | 'ward_centroid' | null;
  nearby: DossierNearbySummary | null;
  report_card: AreaReportCardResponse | null;
  message: string;
}

export interface AreaCompareMetricRow {
  id: string;
  pillar: DashboardPillar;
  label: string;
  value_a: number;
  value_b: number;
  display_a: string;
  display_b: string;
  rank_a: number;
  rank_b: number;
  percentile_a: number;
  percentile_b: number;
  diff: number;
  higher_is_better: boolean | null;
}

export interface AreaCompareResponse {
  level: 'ward' | 'neighbourhood';
  area_a: string;
  area_b: string;
  label_a: string;
  label_b: string;
  area_km2_a: number;
  area_km2_b: number;
  total_areas: number;
  metrics: AreaCompareMetricRow[];
  sources: string[];
}

export interface TrafficCameraItem {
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
  updated_at?: string | null;
}

export interface TrafficCamerasResponse {
  total: number;
  returned: number;
  rows: TrafficCameraItem[];
}

export interface FinancesResponse {
  pillar: 'finances';
  coverage_status: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction: JurisdictionSummary;
  scope: ScopeInfo & { focus_year?: number };
  kpis: DashboardKpi[];
  fir_annual?: OntarioFirAnnualRow[];
  fir_by_category?: OntarioFirCategoryRow[];
  city_benchmark?: OntarioFirBenchmarkRow[];
  operating_annual?: Array<{
    year: number;
    gross_expenses_b: number;
    revenue_offsets_b: number;
    net_tax_supported_b: number;
  }>;
  operating_by_program?: Array<{
    program: string;
    expenses_m: number;
    revenue_m: number;
    net_m: number;
  }>;
  operating_by_category?: Array<{
    category_name: string;
    amount_m: number;
  }>;
  capital_by_program?: Array<{
    program_name: string;
    total_m: number;
  }>;
  provenance: Record<string, ProvenanceBadge>;
}

export interface EducationResponse {
  pillar: 'education';
  coverage_status: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  childcare_by_ward?: Array<{
    ward_number: number;
    ward_name: string;
    centres: number;
    total_spaces: number;
    cwelcc_centres: number;
  }>;
  childcare_by_neighbourhood?: Array<{
    neighbourhood_name: string;
    centres: number;
    total_spaces: number;
  }>;
  childcare_age_breakdown?: Array<{ group: string; spaces: number }>;
  childcare_by_auspice?: Array<{ auspice: string; centres: number; spaces: number }>;
  schools_by_ward?: Array<{ ward_number: number; ward_name: string; schools: number }>;
  schools_by_neighbourhood?: Array<{ neighbourhood_name: string; schools: number }>;
  schools_by_type?: Array<{ school_type: string; schools: number }>;
  libraries_by_ward?: Array<{ ward_number: number; ward_name: string; branches: number }>;
  libraries_by_neighbourhood?: Array<{ neighbourhood_name: string; branches: number }>;
  library_annual?: Array<{ year: number; circulation: number; visits: number }>;
  centres_table?: Array<{
    centre_id: string;
    name: string;
    address: string;
    auspice: string;
    cwelcc_flag: boolean;
    ward_number: number | null;
    ward_name: string | null;
    neighbourhood_name: string | null;
    igspace: number;
    tgspace: number;
    pgspace: number;
    totspace: number;
    subsidy: boolean;
    lon: number | null;
    lat: number | null;
  }>;
  branches_table?: Array<{
    branch_code: string;
    branch_name: string;
    tier: string;
    address: string;
    ward_number: number | null;
    ward_name: string | null;
    neighbourhood_name: string | null;
    square_footage: number | null;
    workstations: number | null;
    lon: number | null;
    lat: number | null;
  }>;
  map_points?: MapPointFeature[];
  by_ward?: Array<{
    ward_number: number;
    ward_name: string;
    libraries: number;
    schools: number;
    recreation: number;
    emergency: number;
    total_assets: number;
  }>;
  assets?: Array<{
    asset_id: string;
    asset_type: string;
    name: string;
    category: string;
    address: string | null;
    ward_number: number | null;
    lon: number | null;
    lat: number | null;
    extra: Record<string, unknown>;
  }>;
  counts_by_type?: Record<string, number>;
  provenance: Record<string, ProvenanceBadge>;
}

export interface GovernanceResponse {
  pillar: 'governance';
  coverage_status: PillarCoverageState;
  coverage_notice?: CoverageNotice;
  jurisdiction: JurisdictionSummary;
  scope: ScopeInfo;
  kpis: DashboardKpi[];
  council_annual?: Array<{
    year: number;
    total_motions: number;
    total_ballots: number;
    yes_ballots: number;
    no_ballots: number;
    absent_ballots: number;
    attendance_pct: number;
  }>;
  council_members?: Array<{
    term: string;
    councillor_name: string;
    total_votes: number;
    yes_votes: number;
    no_votes: number;
    absent_votes: number;
    attendance_pct: number;
  }>;
  lobbyist_subjects?: Array<{
    subject_category: string;
    registration_count: number;
    active_count: number;
    communication_count: number;
  }>;
  lobbyist_annual?: Array<{
    year: number;
    registrations: number;
    communications: number;
  }>;
  ward_311_equity?: Array<{
    ward_number: number;
    ward_name: string;
    total_311: number;
    open_311: number;
    closure_rate_pct: number;
  }>;
  provenance: Record<string, ProvenanceBadge>;
}
