/**
 * Shareable Deep-Link URL State Persistence for ASTER Civic Twin.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { ChoroplethMetric, CivicTwinLayerKey, WardOverlayMetricKey, WorkbenchTab } from './types';

export type ViewLayout = '2d' | '3d' | 'split';
export type PipelineSubView = 'apps' | 'permits';

export interface ShareableAppState {
  tab: WorkbenchTab;
  layout: ViewLayout;
  pipelineView: PipelineSubView;
  site: { lon: number; lat: number } | null;
  label?: string | null;
  status: string;
  ward: string;
  appType: string;
  choro: ChoroplethMetric;
  project?: string | null;
  share?: string | null;
  civicLayers?: CivicTwinLayerKey[];
  wardOverlay?: WardOverlayMetricKey;
  liveTtc?: boolean;
  fromPillar?: string | null;
}

const VALID_TABS = new Set<WorkbenchTab>(['applications', 'neighbourhoods', 'roads', 'energy', 'tools']);
const VALID_LAYOUTS = new Set<ViewLayout>(['2d', '3d', 'split']);
const VALID_CHOROS = new Set<ChoroplethMetric>([
  'none',
  'under_review_apps',
  'active_permits',
  'est_const_cost_m',
  'high_impact_roads_count',
]);
const VALID_CIVIC_LAYERS = new Set<CivicTwinLayerKey>([
  'rentsafe',
  'hospitals_er',
  'childcare',
  'schools',
  'libraries',
  'affordable_housing',
]);
const VALID_WARD_OVERLAYS = new Set<WardOverlayMetricKey>([
  'none',
  'crime_total',
  'rentsafe_avg_score',
  'parkland_pct',
  'requests_311',
  'childcare_spaces',
  'collisions',
]);

export function parseInitialUrlState(): Partial<ShareableAppState> {
  if (typeof window === 'undefined') return {};
  const params = new URLSearchParams(window.location.search);
  const out: Partial<ShareableAppState> = {};

  const tab = params.get('tab') as WorkbenchTab | null;
  if (tab && VALID_TABS.has(tab)) out.tab = tab;

  const layout = params.get('layout') as ViewLayout | null;
  if (layout && VALID_LAYOUTS.has(layout)) out.layout = layout;

  const pv = params.get('pv') as PipelineSubView | null;
  if (pv === 'apps' || pv === 'permits') out.pipelineView = pv;

  const choro = params.get('choro') as ChoroplethMetric | null;
  if (choro && VALID_CHOROS.has(choro)) out.choro = choro;

  const siteRaw = params.get('site');
  if (siteRaw) {
    const parts = siteRaw.split(',').map((s) => Number(s.trim()));
    if (parts.length === 2 && Number.isFinite(parts[0]) && Number.isFinite(parts[1])) {
      out.site = { lon: parts[0], lat: parts[1] };
    }
  }

  const labelRaw = params.get('label');
  if (labelRaw && labelRaw.trim()) {
    out.label = labelRaw.trim();
  }

  const projectRaw = params.get('project');
  if (projectRaw && projectRaw.trim()) {
    out.project = projectRaw.trim();
  }

  const shareRaw = params.get('share');
  if (shareRaw && shareRaw.trim()) {
    out.share = shareRaw.trim();
  }

  if (params.has('status')) out.status = params.get('status') ?? '';
  if (params.has('ward')) out.ward = params.get('ward') ?? '';
  if (params.has('appType')) out.appType = params.get('appType') ?? '';

  const clRaw = params.get('civicLayers');
  if (clRaw) {
    const parsed = clRaw
      .split(',')
      .map((s) => s.trim() as CivicTwinLayerKey)
      .filter((k) => VALID_CIVIC_LAYERS.has(k));
    if (parsed.length > 0) out.civicLayers = parsed;
  }

  const woRaw = params.get('wardOverlay') as WardOverlayMetricKey | null;
  if (woRaw && VALID_WARD_OVERLAYS.has(woRaw)) out.wardOverlay = woRaw;

  if (params.get('liveTtc') === '1') out.liveTtc = true;

  const fpRaw = params.get('fromPillar');
  if (fpRaw && fpRaw.trim()) out.fromPillar = fpRaw.trim();

  return out;
}

export function buildShareUrl(state: ShareableAppState): string {
  if (typeof window === 'undefined') return '';
  const url = new URL(window.location.href);
  const p = new URLSearchParams();
  p.set('app', 'twin');
  const curTheme = url.searchParams.get('theme');
  if (curTheme === 'light' || curTheme === 'dark') p.set('theme', curTheme);
  if (state.tab !== 'applications') p.set('tab', state.tab);
  if (state.layout !== '2d') p.set('layout', state.layout);
  if (state.pipelineView !== 'apps') p.set('pv', state.pipelineView);
  if (state.choro !== 'none') p.set('choro', state.choro);
  if (state.site) p.set('site', `${state.site.lon.toFixed(5)},${state.site.lat.toFixed(5)}`);
  if (state.label) p.set('label', state.label);
  if (state.project) p.set('project', state.project);
  if (state.share) p.set('share', state.share);
  if (state.status !== 'Under Review') p.set('status', state.status);
  if (state.ward) p.set('ward', state.ward);
  if (state.appType) p.set('appType', state.appType);
  if (state.civicLayers?.length) p.set('civicLayers', state.civicLayers.join(','));
  if (state.wardOverlay && state.wardOverlay !== 'none') p.set('wardOverlay', state.wardOverlay);
  if (state.liveTtc) p.set('liveTtc', '1');
  if (state.fromPillar) p.set('fromPillar', state.fromPillar);

  url.search = p.toString();
  return url.toString();
}

export function syncUrlState(state: ShareableAppState): void {
  if (typeof window === 'undefined') return;
  const next = buildShareUrl(state);
  if (next && next !== window.location.href) {
    window.history.replaceState(null, '', next);
  }
}
