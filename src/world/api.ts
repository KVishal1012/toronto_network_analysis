/**
 * Proprietary Commercial API Client — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type {
  AccessibilityMode,
  AccessibilityResult,
  AuthMeResponse,
  BuildingProfile360,
  BuildingsCollection,
  ByonUploadResult,
  CascadeSimulationResult,
  CivicApplicationsResponse,
  CivicChangeDigestResponse,
  CivicCopilotResponse,
  CivicEnergyResponse,
  CivicNeighbourhoodsResponse,
  CivicPermitsResponse,
  CivicProject,
  CivicProjectItem,
  CivicProjectItemType,
  CivicRoadRestrictionsResponse,
  CivicSummary,
  CivicTwinLayerKey,
  CivicTwinLayersResponse,
  CorridorAuditResult,
  DatasetFreshnessResponse,
  EnergyFacilitiesCollection,
  EvidenceBriefResponse,
  IntegrityDigRippleResult,
  LiveTtcFeedResponse,
  MapBbox,
  MatrixTelemetryResponse,
  MatrixTransitSchedule,
  NeighbourhoodBrief,
  PermitsCollection,
  PipelinesPayload,
  PlanningAppsCollection,
  ProjectChangeDigestResponse,
  ProposedMassingResult,
  RewindDiffResponse,
  RoadClosureRippleResult,
  RoadRestrictionsCollection,
  RoadsCollection,
  SavedScenarioItem,
  ShadowHousingResult,
  SiteComparisonResponse,
  SiteDossier,
  SolarDatePreset,
  StudyAreaSummary,
  TenantSummaryItem,
  TerrainElevationResult,
  TrafficCamerasResponse,
  UnifiedSearchItem,
  WardCivicOverlayResponse,
  WorkspaceUser,
  ZoningCollection,
} from './types';
import type { AddressDossierResponse } from './dashboard/dashboardTypes';

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { credentials: 'same-origin', ...init });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

export const worldApi = {
  getSummary: (snapshotId: string, tenantId: string) =>
    fetchJson<StudyAreaSummary>(
      `/v1/study-area/summary?snapshot_id=${encodeURIComponent(snapshotId)}&tenant_id=${encodeURIComponent(tenantId)}`
    ),

  getTenants: () => fetchJson<TenantSummaryItem[]>('/v1/tenants'),

  uploadByonNetwork: (tenantId: string, filename: string, body: Blob | ArrayBuffer | string) =>
    fetchJson<ByonUploadResult>(
      `/v1/byon/upload?tenant_id=${encodeURIComponent(tenantId)}&filename=${encodeURIComponent(filename)}`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body,
      }
    ),

  getPipelines: (tenantId: string) =>
    fetchJson<PipelinesPayload>(`/v1/pipelines?tenant_id=${encodeURIComponent(tenantId)}`),

  getBuildings: (snapshotId: string, segmentId?: string | null, tenantId = 'public_demo') => {
    const params = new URLSearchParams({ snapshot_id: snapshotId, tenant_id: tenantId });
    if (segmentId) params.set('segment_id', segmentId);
    return fetchJson<BuildingsCollection>(`/v1/buildings?${params.toString()}`);
  },

  getRoads: () => fetchJson<RoadsCollection>('/v1/roads'),

  getPermits: (segmentId?: string | null, tenantId = 'public_demo', groundDisturbanceOnly = true) => {
    const params = new URLSearchParams({
      tenant_id: tenantId,
      ground_disturbance_only: String(groundDisturbanceOnly),
      limit: '1200',
    });
    if (segmentId) params.set('segment_id', segmentId);
    return fetchJson<PermitsCollection>(`/v1/permits?${params.toString()}`);
  },

  getCorridorAudit: (segmentId: string, tenantId = 'public_demo') =>
    fetchJson<CorridorAuditResult>(
      `/v1/pipelines/${encodeURIComponent(segmentId)}/audit?tenant_id=${encodeURIComponent(tenantId)}`
    ),

  getRewindDiff: (segmentId: string, tenantId = 'public_demo') =>
    fetchJson<RewindDiffResponse>(
      `/v1/rewind/diff?segment_id=${encodeURIComponent(segmentId)}&tenant_id=${encodeURIComponent(tenantId)}`
    ),

  runProposedMassing: (payload: {
    lon: number;
    lat: number;
    width_m: number;
    depth_m: number;
    height_m: number;
    rotation_deg?: number;
    label: string;
    segment_id: string;
    tenant_id: string;
  }) =>
    fetchJson<ProposedMassingResult>('/v1/scenarios/proposed-massing', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, persist: true }),
    }),

  runRoadClosure: (disabledEdgeIds: number[], tenantId = 'public_demo') =>
    fetchJson<RoadClosureRippleResult>('/v1/scenarios/road-closure', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ disabled_edge_ids: disabledEdgeIds, tenant_id: tenantId, persist: true }),
    }),

  runIntegrityDig: (anomalyId: string, tenantId = 'public_demo') =>
    fetchJson<IntegrityDigRippleResult>('/v1/scenarios/integrity-dig', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ anomaly_id: anomalyId, tenant_id: tenantId, persist: true }),
    }),

  exportEvidenceBrief: (payload: {
    segment_id?: string | null;
    anomaly_id?: string | null;
    disabled_edge_ids?: number[] | null;
    tenant_id?: string;
  }) =>
    fetchJson<EvidenceBriefResponse>('/v1/brief/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, persist_scenarios: false }),
    }),

  getMatrixTransitSchedule: () =>
    fetchJson<MatrixTransitSchedule>('/v1/matrix/transit-schedule'),

  getMatrixTelemetry: (
    minuteOfDay: number,
    ambientTempC: number,
    segmentId: string,
    tenantId = 'public_demo'
  ) => {
    const params = new URLSearchParams({
      minute_of_day: String(Math.max(0, Math.min(1439, Math.floor(minuteOfDay)))),
      ambient_temp_c: String(ambientTempC),
      segment_id: segmentId,
      tenant_id: tenantId,
    });
    return fetchJson<MatrixTelemetryResponse>(`/v1/matrix/telemetry?${params.toString()}`);
  },

  getRoadRestrictions: () =>
    fetchJson<RoadRestrictionsCollection>('/v1/road-restrictions'),

  runCascadeSimulation: (payload: {
    anomaly_id: string;
    minute_of_day: number;
    ambient_temp_c: number;
    include_road_restrictions: boolean;
    tenant_id?: string;
  }) =>
    fetchJson<CascadeSimulationResult>('/v1/scenarios/cascade', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  search: (q: string, tenantId = 'public_demo', limit = 12) =>
    fetchJson<UnifiedSearchItem[]>(
      `/v1/search?q=${encodeURIComponent(q)}&limit=${limit}&tenant_id=${encodeURIComponent(tenantId)}`
    ),

  getBuildingProfile360: (
    featureId: string,
    snapshotId: string,
    segmentId?: string | null,
    tenantId = 'public_demo'
  ) => {
    const params = new URLSearchParams({ snapshot_id: snapshotId, tenant_id: tenantId });
    if (segmentId) params.set('segment_id', segmentId);
    return fetchJson<BuildingProfile360>(
      `/v1/objects/building/${encodeURIComponent(featureId)}?${params.toString()}`
    );
  },

  getTerrainElevation: (lon: number, lat: number) =>
    fetchJson<TerrainElevationResult>(`/v1/terrain/elevation?lon=${lon}&lat=${lat}`),

  getZoning: (bbox?: MapBbox) => {
    const params = new URLSearchParams();
    if (bbox) {
      params.set('west', String(bbox.west));
      params.set('south', String(bbox.south));
      params.set('east', String(bbox.east));
      params.set('north', String(bbox.north));
    }
    const qs = params.toString();
    return fetchJson<ZoningCollection>(`/v1/planning/zoning${qs ? `?${qs}` : ''}`);
  },

  getCivicSummary: () => fetchJson<CivicSummary>('/v1/civic/summary'),

  getCitywideBuildings: (bbox: MapBbox, limit = 2500) => {
    const params = new URLSearchParams({
      west: String(bbox.west),
      south: String(bbox.south),
      east: String(bbox.east),
      north: String(bbox.north),
      limit: String(limit),
    });
    return fetchJson<BuildingsCollection & { zoom_required?: boolean }>(`/v1/civic/buildings?${params.toString()}`);
  },

  queryApplications: (args: {
    q?: string;
    ward?: string;
    status?: string;
    appType?: string;
    bbox?: MapBbox | null;
    limit?: number;
    offset?: number;
  }) => {
    const params = new URLSearchParams();
    if (args.q) params.set('q', args.q);
    if (args.ward) params.set('ward', args.ward);
    if (args.status) params.set('status', args.status);
    if (args.appType) params.set('app_type', args.appType);
    if (args.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    if (args.limit !== undefined) params.set('limit', String(args.limit));
    if (args.offset !== undefined) params.set('offset', String(args.offset));
    return fetchJson<CivicApplicationsResponse>(`/v1/civic/applications?${params.toString()}`);
  },

  queryCitywideRoadRestrictions: (args: {
    q?: string;
    impact?: string;
    source?: string;
    bbox?: MapBbox | null;
    limit?: number;
  }) => {
    const params = new URLSearchParams();
    if (args.q) params.set('q', args.q);
    if (args.impact) params.set('impact', args.impact);
    if (args.source) params.set('source', args.source);
    if (args.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    if (args.limit !== undefined) params.set('limit', String(args.limit));
    return fetchJson<CivicRoadRestrictionsResponse>(`/v1/civic/road-restrictions?${params.toString()}`);
  },

  queryCitywideEnergy: (args: {
    q?: string;
    propertyType?: string;
    bbox?: MapBbox | null;
  }) => {
    const params = new URLSearchParams();
    if (args.q) params.set('q', args.q);
    if (args.propertyType) params.set('property_type', args.propertyType);
    if (args.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    const qs = params.toString();
    return fetchJson<CivicEnergyResponse>(`/v1/civic/energy${qs ? `?${qs}` : ''}`);
  },

  getSiteDossier: (lon: number, lat: number, featureId?: string | null) => {
    const params = new URLSearchParams({ lon: String(lon), lat: String(lat) });
    if (featureId) params.set('feature_id', featureId);
    return fetchJson<SiteDossier>(`/v1/civic/site-dossier?${params.toString()}`);
  },

  compareCivicSites: (
    sites: Array<{ lon: number; lat: number; label?: string; feature_id?: string | null }>
  ) =>
    fetchJson<SiteComparisonResponse>('/v1/civic/compare-sites', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sites }),
    }),

  queryCitywidePermits: (args: {
    q?: string;
    permitType?: string;
    status?: string;
    groundDisturbanceOnly?: boolean;
    minCost?: number;
    bbox?: MapBbox | null;
    limit?: number;
    offset?: number;
  }) => {
    const params = new URLSearchParams();
    if (args.q) params.set('q', args.q);
    if (args.permitType) params.set('permit_type', args.permitType);
    if (args.status) params.set('status', args.status);
    if (args.groundDisturbanceOnly) params.set('ground_disturbance_only', 'true');
    if (args.minCost && args.minCost > 0) params.set('min_cost', String(args.minCost));
    if (args.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    if (args.limit !== undefined) params.set('limit', String(args.limit));
    if (args.offset !== undefined) params.set('offset', String(args.offset));
    return fetchJson<CivicPermitsResponse>(`/v1/civic/permits?${params.toString()}`);
  },

  listNeighbourhoods: (q?: string, sortBy = 'under_review_apps') => {
    const params = new URLSearchParams({ sort_by: sortBy });
    if (q) params.set('q', q);
    return fetchJson<CivicNeighbourhoodsResponse>(`/v1/civic/neighbourhoods?${params.toString()}`);
  },

  getNeighbourhoodBrief: (areaCode: string) =>
    fetchJson<NeighbourhoodBrief>(`/v1/civic/neighbourhoods/${encodeURIComponent(areaCode)}`),

  listScenarios: (scenarioType?: string, limit = 25) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (scenarioType) params.set('scenario_type', scenarioType);
    return fetchJson<SavedScenarioItem[]>(`/v1/scenarios?${params.toString()}`);
  },

  deleteScenario: (scenarioId: string) =>
    fetchJson<{ deleted: boolean; scenario_id: string }>(
      `/v1/scenarios/${encodeURIComponent(scenarioId)}`,
      { method: 'DELETE' }
    ),

  getFreshness: () => fetchJson<DatasetFreshnessResponse>('/v1/civic/freshness'),

  listProjects: () => fetchJson<CivicProject[]>('/v1/civic/projects'),

  getProject: (projectId: string) =>
    fetchJson<CivicProject>(`/v1/civic/projects/${encodeURIComponent(projectId)}`),

  createProject: (payload: {
    name: string;
    description?: string;
    ward_focus?: string | null;
    visibility?: 'team' | 'org' | 'private';
    alert_frequency?: 'none' | 'weekly' | 'daily';
  }) =>
    fetchJson<CivicProject>('/v1/civic/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteProject: (projectId: string) =>
    fetchJson<{ deleted: boolean; project_id: string }>(
      `/v1/civic/projects/${encodeURIComponent(projectId)}`,
      { method: 'DELETE' }
    ),

  addProjectItem: (
    projectId: string,
    payload: {
      item_type: CivicProjectItemType;
      label: string;
      subtitle?: string | null;
      lon: number;
      lat: number;
      ref_id?: string | null;
      notes?: string;
      tags?: string[];
      metrics?: Record<string, unknown>;
    }
  ) =>
    fetchJson<CivicProjectItem>(`/v1/civic/projects/${encodeURIComponent(projectId)}/items`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteProjectItem: (projectId: string, itemId: string) =>
    fetchJson<{ deleted: boolean; project_id: string; item_id: string }>(
      `/v1/civic/projects/${encodeURIComponent(projectId)}/items/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' }
    ),

  getProjectBriefUrl: (projectId: string) => `/v1/civic/projects/${encodeURIComponent(projectId)}/brief.md`,

  queryTrafficCameras: (args?: { q?: string; bbox?: MapBbox | null; limit?: number }) => {
    const params = new URLSearchParams();
    if (args?.q) params.set('q', args.q);
    if (args?.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    if (args?.limit !== undefined) params.set('limit', String(args.limit));
    const qs = params.toString();
    return fetchJson<TrafficCamerasResponse>(`/v1/civic/traffic-cameras${qs ? `?${qs}` : ''}`);
  },

  getTrafficCameraSnapshotUrl: (cameraId: string, cacheBust?: number) =>
    `/v1/civic/traffic-cameras/${encodeURIComponent(cameraId)}/snapshot.jpg${cacheBust ? `?t=${cacheBust}` : ''}`,

  getLiveTtc: (args?: { routeId?: string; bbox?: MapBbox | null; forceRefresh?: boolean }) => {
    const params = new URLSearchParams();
    if (args?.routeId) params.set('route_id', args.routeId);
    if (args?.bbox) {
      params.set('west', String(args.bbox.west));
      params.set('south', String(args.bbox.south));
      params.set('east', String(args.bbox.east));
      params.set('north', String(args.bbox.north));
    }
    if (args?.forceRefresh) params.set('force_refresh', 'true');
    const qs = params.toString();
    return fetchJson<LiveTtcFeedResponse>(`/v1/civic/ttc/live${qs ? `?${qs}` : ''}`);
  },

  askCopilot: (question: string) =>
    fetchJson<CivicCopilotResponse>('/v1/civic/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question }),
    }),

  getCivicDigest: (days = 30, ward?: string) => {
    const params = new URLSearchParams({ days: String(days) });
    if (ward) params.set('ward', ward);
    return fetchJson<CivicChangeDigestResponse>(`/v1/civic/digest?${params.toString()}`);
  },

  getProjectDigest: (projectId: string, days = 90) =>
    fetchJson<ProjectChangeDigestResponse>(
      `/v1/civic/projects/${encodeURIComponent(projectId)}/digest?days=${days}`
    ),

  getAuthMe: () => fetchJson<AuthMeResponse>('/v1/auth/me'),

  register: (payload: {
    email: string;
    password: string;
    display_name: string;
    role?: string;
    org_name?: string;
    invite_code?: string;
  }) =>
    fetchJson<{ user: WorkspaceUser; token: string }>('/v1/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    fetchJson<{ user: WorkspaceUser; token: string }>('/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  logout: () => fetchJson<{ logged_out: boolean }>('/v1/auth/logout', { method: 'POST' }),

  requestPasswordReset: (email: string) =>
    fetchJson<{ requested: boolean }>('/v1/auth/password-reset/request', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    }),

  getOrgMe: () =>
    fetchJson<{
      org_id: string;
      name: string;
      slug: string;
      plan_tier: string;
      seat_limit: number;
      brand_display_name: string | null;
      member_count: number;
      members: Array<{ user_id: string; email: string; display_name: string; org_role: string }>;
    }>('/v1/org/me'),

  updateOrgBranding: (payload: {
    brand_display_name: string;
    brand_logo_url?: string | null;
    brand_accent_hex?: string | null;
  }) =>
    fetchJson<{
      org_id: string;
      brand_display_name: string;
      brand_logo_url?: string | null;
      brand_accent_hex?: string | null;
    }>('/v1/org/branding', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  computeParcelAssembly: (payload: { points?: [number, number][]; parcel_ids?: string[] }) =>
    fetchJson<import('./types').ParcelAssemblyResult>('/v1/civic/parcel-assembly', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  createSharedDossier: (payload: {
    title: string;
    lon: number;
    lat: number;
    payload: Record<string, unknown>;
    brand?: Record<string, unknown>;
  }) =>
    fetchJson<import('./types').SharedDossierResponse>('/v1/civic/shared-dossiers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getSharedDossier: (shareId: string) =>
    fetchJson<import('./types').SharedDossierResponse>(
      `/v1/civic/shared-dossiers/${encodeURIComponent(shareId)}`
    ),

  watchSiteRadius: (payload: { lon: number; lat: number; label: string; radius_m?: number; frequency?: 'daily' | 'weekly' }) =>
    fetchJson<import('./types').WatchRadiusResponse>('/v1/civic/watch-radius', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  getGtaSummary: () => fetchJson<import('./types').GtaSummaryResponse>('/v1/gta/summary'),

  getGtaApplications: (params: { municipality?: string; status?: string; q?: string; limit?: number } = {}) => {
    const usp = new URLSearchParams();
    if (params.municipality) usp.set('municipality', params.municipality);
    if (params.status) usp.set('status', params.status);
    if (params.q) usp.set('q', params.q);
    if (params.limit) usp.set('limit', String(params.limit));
    return fetchJson<{ total_matching: number; returned: number; rows: import('./types').GtaApplicationRow[] }>(
      `/v1/gta/applications?${usp.toString()}`
    );
  },

  getTerrainProfile: (lon: number, lat: number, radiusM = 60) =>
    fetchJson<import('./types').TerrainReliefProfile>(
      `/v1/terrain/profile?lon=${encodeURIComponent(String(lon))}&lat=${encodeURIComponent(String(lat))}&radius_m=${encodeURIComponent(String(radiusM))}`
    ),

  createOrgInvite: (invited_email?: string) =>
    fetchJson<{ invite_code: string; org_id: string; expires_at: string }>('/v1/org/invites', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ invited_email: invited_email || null }),
    }),

  getBillingPlans: () => fetchJson<{ plans: import('./types').BillingPlanInfo[] }>('/v1/billing/plans'),

  createCheckoutSession: (plan_tier: 'pilot' | 'pro' | 'firm') =>
    fetchJson<{ mode: string; checkout_url: string | null; message?: string }>('/v1/billing/checkout', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        plan_tier,
        success_url: window.location.href,
        cancel_url: window.location.href,
      }),
    }),

  getProjectDigestPreview: (projectId: string) =>
    fetchJson<{ subject: string; deep_link: string; html: string; text: string; apps_count: number; permits_count: number }>(
      `/v1/civic/projects/${encodeURIComponent(projectId)}/digest-preview`
    ),

  getPlanningApplications: () => fetchJson<PlanningAppsCollection>('/v1/planning/applications'),

  getEnergyFacilities: () => fetchJson<EnergyFacilitiesCollection>('/v1/energy/facilities'),

  getCivicTwinLayers: (layers: CivicTwinLayerKey[], bbox?: MapBbox | null, limit = 4000) => {
    const params = new URLSearchParams({
      layers: layers.join(','),
      limit: String(limit),
    });
    if (bbox) {
      params.set('west', String(bbox.west));
      params.set('south', String(bbox.south));
      params.set('east', String(bbox.east));
      params.set('north', String(bbox.north));
    }
    return fetchJson<CivicTwinLayersResponse>(`/v1/civic/twin-layers?${params.toString()}`);
  },

  getPointCivicDossier: (lon: number, lat: number, label?: string | null) => {
    const params = new URLSearchParams({
      lon: String(lon),
      lat: String(lat),
    });
    if (label && label.trim()) params.set('label', label.trim());
    return fetchJson<AddressDossierResponse>(`/v1/dashboard/address-dossier?${params.toString()}`);
  },

  getWardCivicMetricOverlay: () =>
    fetchJson<WardCivicOverlayResponse>('/v1/civic/ward-metric-overlay'),

  runShadowHousing: (payload: {
    lon: number;
    lat: number;
    width_m: number;
    depth_m: number;
    height_m: number;
    rotation_deg?: number;
    label: string;
    date_preset: SolarDatePreset;
    selected_hour: number;
    floor_to_floor_m?: number;
    efficiency_ratio?: number;
    avg_unit_area_m2?: number;
    lot_area_m2?: number | null;
    tenant_id?: string;
    persist?: boolean;
  }) =>
    fetchJson<ShadowHousingResult>('/v1/scenarios/shadow-housing', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ persist: true, ...payload }),
    }),

  runAccessibility: (payload: {
    lon: number;
    lat: number;
    origin_label: string;
    mode: AccessibilityMode;
    include_road_restrictions: boolean;
    extra_disabled_edge_ids?: number[];
    minute_of_day?: number;
    tenant_id?: string;
    persist?: boolean;
  }) =>
    fetchJson<AccessibilityResult>('/v1/scenarios/accessibility', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ persist: true, ...payload }),
    }),
};
