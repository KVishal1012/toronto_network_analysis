/**
 * Proprietary Commercial API Client — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type {
  BuildingsCollection,
  CorridorAuditResult,
  EvidenceBriefResponse,
  IntegrityDigRippleResult,
  PermitsCollection,
  PipelinesPayload,
  RoadClosureRippleResult,
  RoadsCollection,
  StudyAreaSummary,
} from './types';

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

export const worldApi = {
  getSummary: () => fetchJson<StudyAreaSummary>('/v1/study-area/summary'),

  getPipelines: () => fetchJson<PipelinesPayload>('/v1/pipelines'),

  getBuildings: (segmentId?: string | null) => {
    const q = segmentId ? `?segment_id=${encodeURIComponent(segmentId)}` : '';
    return fetchJson<BuildingsCollection>(`/v1/buildings${q}`);
  },

  getRoads: () => fetchJson<RoadsCollection>('/v1/roads'),

  getPermits: (segmentId?: string | null, groundDisturbanceOnly = true) => {
    const params = new URLSearchParams({
      ground_disturbance_only: String(groundDisturbanceOnly),
      limit: '1200',
    });
    if (segmentId) params.set('segment_id', segmentId);
    return fetchJson<PermitsCollection>(`/v1/permits?${params.toString()}`);
  },

  getCorridorAudit: (segmentId: string) =>
    fetchJson<CorridorAuditResult>(`/v1/pipelines/${encodeURIComponent(segmentId)}/audit`),

  runRoadClosure: (disabledEdgeIds: number[]) =>
    fetchJson<RoadClosureRippleResult>('/v1/scenarios/road-closure', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ disabled_edge_ids: disabledEdgeIds, persist: true }),
    }),

  runIntegrityDig: (anomalyId: string) =>
    fetchJson<IntegrityDigRippleResult>('/v1/scenarios/integrity-dig', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ anomaly_id: anomalyId, persist: true }),
    }),

  exportEvidenceBrief: (payload: {
    segment_id?: string | null;
    anomaly_id?: string | null;
    disabled_edge_ids?: number[] | null;
  }) =>
    fetchJson<EvidenceBriefResponse>('/v1/brief/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, persist_scenarios: false }),
    }),
};
