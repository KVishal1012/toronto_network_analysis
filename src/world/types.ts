/**
 * Proprietary Commercial Types — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { Feature, FeatureCollection, Geometry, LineString, Point, Polygon, MultiPolygon } from 'geojson';

export interface StudyAreaSummary {
  snapshot_id: string;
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

export type SelectedEntity =
  | { kind: 'building'; data: BuildingProperties }
  | { kind: 'road'; data: RoadProperties }
  | { kind: 'pipeline'; data: PipelineSegmentProperties }
  | { kind: 'anomaly'; data: PipelineAnomaly }
  | { kind: 'permit'; data: PermitProperties };
