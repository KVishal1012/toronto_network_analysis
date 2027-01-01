/**
 * Typed API client for the Toronto Civic Operations Dashboard endpoints.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type {
  CivicTwinLayerKey,
  CivicTwinLayersResponse,
  WardCivicOverlayResponse,
} from '../types';
import type {
  AddressDossierResponse,
  AreaCompareResponse,
  AreaReportCardResponse,
  AskCivicResponse,
  ClimateResponse,
  DashboardMeta,
  DashboardPillar,
  EducationResponse,
  ErWaitTimesSummary,
  FinancesResponse,
  GovernanceResponse,
  HospitalsResponse,
  HousingResponse,
  InfrastructureResponse,
  JurisdictionsCatalogResponse,
  LocateAreaResponse,
  OverviewResponse,
  ParksResponse,
  RentersResponse,
  RoadsResponse,
  SafetyResponse,
  SyncStatusResponse,
  TrafficCamerasResponse,
  TransitResponse,
  WasteResponse,
  YearCompareResponse,
} from './dashboardTypes';

export interface DashboardQueryFilters {
  jurisdiction?: string | null;
  ward?: number | null;
  neighbourhood?: string | null;
  yearFrom?: number | null;
  yearTo?: number | null;
}

function buildParams(filters?: DashboardQueryFilters): string {
  if (!filters) return '';
  const qs = new URLSearchParams();
  if (filters.jurisdiction && filters.jurisdiction !== 'ca-on-toronto') {
    qs.set('jurisdiction', filters.jurisdiction);
  }
  if (filters.neighbourhood) qs.set('neighbourhood', filters.neighbourhood);
  else if (filters.ward != null) qs.set('ward', String(filters.ward));
  if (filters.yearFrom != null) qs.set('year_from', String(filters.yearFrom));
  if (filters.yearTo != null) qs.set('year_to', String(filters.yearTo));
  const str = qs.toString();
  return str ? `?${str}` : '';
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(`${res.status} ${res.statusText}${text ? `: ${text.slice(0, 160)}` : ''}`);
  }
  return res.json() as Promise<T>;
}

export const dashboardApi = {
  getJurisdictions: (signal?: AbortSignal) =>
    fetchJson<JurisdictionsCatalogResponse>('/v1/dashboard/jurisdictions', signal),
  getMeta: (jurisdiction?: string | null, signal?: AbortSignal) => {
    const qs = jurisdiction && jurisdiction !== 'ca-on-toronto'
      ? `?jurisdiction=${encodeURIComponent(jurisdiction)}`
      : '';
    return fetchJson<DashboardMeta>(`/v1/dashboard/meta${qs}`, signal);
  },
  getOverview: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<OverviewResponse>(`/v1/dashboard/overview${buildParams(filters)}`, signal),
  getRoads: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<RoadsResponse>(`/v1/dashboard/roads${buildParams(filters)}`, signal),
  getTransit: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<TransitResponse>(`/v1/dashboard/transit${buildParams(filters)}`, signal),
  getWaste: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<WasteResponse>(`/v1/dashboard/waste${buildParams(filters)}`, signal),
  getInfrastructure: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<InfrastructureResponse>(`/v1/dashboard/infrastructure${buildParams(filters)}`, signal),
  getHospitals: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<HospitalsResponse>(`/v1/dashboard/hospitals${buildParams(filters)}`, signal),
  getParks: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<ParksResponse>(`/v1/dashboard/parks${buildParams(filters)}`, signal),
  getSafety: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<SafetyResponse>(`/v1/dashboard/safety${buildParams(filters)}`, signal),
  getHousing: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<HousingResponse>(`/v1/dashboard/housing${buildParams(filters)}`, signal),
  getClimate: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<ClimateResponse>(`/v1/dashboard/climate${buildParams(filters)}`, signal),
  getRenters: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<RentersResponse>(`/v1/dashboard/renters${buildParams(filters)}`, signal),
  getFinances: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<FinancesResponse>(`/v1/dashboard/finances${buildParams(filters)}`, signal),
  getEducation: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<EducationResponse>(`/v1/dashboard/education${buildParams(filters)}`, signal),
  getGovernance: (filters?: DashboardQueryFilters, signal?: AbortSignal) =>
    fetchJson<GovernanceResponse>(`/v1/dashboard/governance${buildParams(filters)}`, signal),
  getCivicMapLayers: (
    layers: string[],
    limit = 1200,
    signal?: AbortSignal,
    jurisdiction?: string | null
  ) => {
    const qs = new URLSearchParams({
      limit: String(limit),
    });
    if (layers.length > 0) qs.set('layers', layers.join(','));
    if (jurisdiction && jurisdiction !== 'ca-on-toronto') {
      qs.set('jurisdiction', jurisdiction);
    }
    return fetchJson<CivicTwinLayersResponse>(`/v1/civic/twin-layers?${qs.toString()}`, signal);
  },
  getWardMetricOverlay: (signal?: AbortSignal, jurisdiction?: string | null) => {
    const qs = jurisdiction && jurisdiction !== 'ca-on-toronto'
      ? `?jurisdiction=${encodeURIComponent(jurisdiction)}`
      : '';
    return fetchJson<WardCivicOverlayResponse>(`/v1/civic/ward-metric-overlay${qs}`, signal);
  },
  locateArea: (query: string, signal?: AbortSignal, jurisdiction?: string | null) => {
    const qs = new URLSearchParams({ q: query });
    if (jurisdiction && jurisdiction !== 'ca-on-toronto') qs.set('jurisdiction', jurisdiction);
    return fetchJson<LocateAreaResponse>(`/v1/dashboard/locate?${qs.toString()}`, signal);
  },
  locateCoords: (lon: number, lat: number, signal?: AbortSignal, jurisdiction?: string | null) => {
    const qs = new URLSearchParams({ lon: String(lon), lat: String(lat) });
    if (jurisdiction && jurisdiction !== 'ca-on-toronto') qs.set('jurisdiction', jurisdiction);
    return fetchJson<LocateAreaResponse>(`/v1/dashboard/locate?${qs.toString()}`, signal);
  },
  getAddressDossier: (query: string, signal?: AbortSignal) =>
    fetchJson<AddressDossierResponse>(`/v1/dashboard/address-dossier?q=${encodeURIComponent(query)}`, signal),
  getReportCard: (
    params: { ward?: number | null; neighbourhood?: string | null },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params.neighbourhood) qs.set('neighbourhood', params.neighbourhood);
    else if (params.ward != null) qs.set('ward', String(params.ward));
    return fetchJson<AreaReportCardResponse>(`/v1/dashboard/report-card?${qs.toString()}`, signal);
  },
  compareAreas: (
    level: 'ward' | 'neighbourhood',
    areaA: string,
    areaB: string,
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams({ level, area_a: areaA, area_b: areaB });
    return fetchJson<AreaCompareResponse>(`/v1/dashboard/compare-areas?${qs.toString()}`, signal);
  },
  getTrafficCameras: (q?: string, limit = 350, signal?: AbortSignal) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (q && q.trim()) qs.set('q', q.trim());
    return fetchJson<TrafficCamerasResponse>(`/v1/civic/traffic-cameras?${qs.toString()}`, signal);
  },
  getErWaitTimes: (filters?: DashboardQueryFilters & { forceRefresh?: boolean }, signal?: AbortSignal) => {
    const base = `/v1/civic/er-wait-times${buildParams(filters)}`;
    const url = filters?.forceRefresh ? `${base}${base.includes('?') ? '&' : '?'}force_refresh=true` : base;
    return fetchJson<ErWaitTimesSummary>(url, signal);
  },
  getSyncStatus: (signal?: AbortSignal) =>
    fetchJson<SyncStatusResponse>('/v1/dashboard/sync-status', signal),
  compareYears: (
    yearA: number,
    yearB: number,
    filters?: { ward?: number | null; neighbourhood?: string | null },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams({ year_a: String(yearA), year_b: String(yearB) });
    if (filters?.neighbourhood) qs.set('neighbourhood', filters.neighbourhood);
    else if (filters?.ward != null) qs.set('ward', String(filters.ward));
    return fetchJson<YearCompareResponse>(`/v1/dashboard/compare-years?${qs.toString()}`, signal);
  },
  refreshLiveBikeshare: () =>
    fetchJson<unknown>('/v1/civic/bikeshare-live?force_refresh=true&limit=10'),
  askCivic: (
    question: string,
    context?: {
      jurisdiction?: string | null;
      pillar?: DashboardPillar;
      ward?: number | null;
      neighbourhood?: string | null;
      year?: number | null;
    },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams({ q: question });
    if (context?.jurisdiction && context.jurisdiction !== 'ca-on-toronto') {
      qs.set('jurisdiction', context.jurisdiction);
    }
    if (context?.pillar) qs.set('pillar', context.pillar);
    if (context?.neighbourhood) qs.set('neighbourhood', context.neighbourhood);
    else if (context?.ward != null) qs.set('ward', String(context.ward));
    if (context?.year != null) qs.set('year', String(context.year));
    return fetchJson<AskCivicResponse>(`/v1/dashboard/ask?${qs.toString()}`, signal);
  },
};
