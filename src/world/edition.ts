/**
 * Commercial Edition Flag:
 *   - 'planning' (default): Real Estate, Urban Planning & Land Brokerage build (100% real municipal datasets).
 *   - 'enterprise': Includes the synthetic Yonge-Eglinton subsurface utility/cascade/BYON demo showcase.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
export type AppEdition = 'planning' | 'enterprise';

export const APP_EDITION: AppEdition =
  import.meta.env?.VITE_EDITION === 'enterprise' ? 'enterprise' : 'planning';

export const IS_ENTERPRISE_UTILITY = APP_EDITION === 'enterprise';

const IS_LOCAL_HOST =
  typeof window !== 'undefined' &&
  (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost');

export const ENABLE_LIVE_TWIN =
  import.meta.env?.VITE_ENABLE_LIVE_TWIN === 'true' ||
  (IS_LOCAL_HOST && import.meta.env?.VITE_TWIN_COMING_SOON !== 'true');

export const SHOW_TWIN_SWITCH =
  import.meta.env?.VITE_SHOW_TWIN_SWITCH !== 'false';

export const TWIN_COMING_SOON =
  import.meta.env?.VITE_TWIN_COMING_SOON === 'false' ? false : !ENABLE_LIVE_TWIN;

export const TWIN_EXTERNAL_URL: string = (
  import.meta.env?.VITE_TWIN_URL ?? ''
).trim().replace(/\/+$/, '');

export const CIVIC_EXTERNAL_URL: string = (
  import.meta.env?.VITE_CIVIC_URL ?? ''
).trim().replace(/\/+$/, '');

export interface ExternalTwinUrlTarget {
  lon?: number;
  lat?: number;
  label?: string;
  layout?: '2d' | '3d' | 'split';
  ward?: number | null;
  fromPillar?: string;
  civicLayers?: string[];
  wardOverlay?: string;
  enableLiveTtc?: boolean;
  theme?: 'dark' | 'light';
}

export function buildExternalTwinUrl(target?: ExternalTwinUrlTarget): string | null {
  if (!TWIN_EXTERNAL_URL) return null;
  const qs = new URLSearchParams();
  qs.set('app', 'twin');
  if (target?.theme) qs.set('theme', target.theme);
  if (target?.layout) qs.set('layout', target.layout);
  if (target?.lon != null && target?.lat != null) {
    qs.set('site', `${target.lon.toFixed(5)},${target.lat.toFixed(5)}`);
  }
  if (target?.label) qs.set('label', target.label);
  if (target?.ward != null) qs.set('ward', String(target.ward));
  if (target?.fromPillar) qs.set('fromPillar', target.fromPillar);
  if (target?.civicLayers?.length) qs.set('civicLayers', target.civicLayers.join(','));
  if (target?.wardOverlay && target.wardOverlay !== 'none') {
    qs.set('wardOverlay', target.wardOverlay);
  }
  if (target?.enableLiveTtc) qs.set('liveTtc', '1');
  return `${TWIN_EXTERNAL_URL}/?${qs.toString()}`;
}

export interface ExternalCivicUrlTarget {
  pillar?: string;
  ward?: number | null;
  neighbourhood?: string | null;
  openReportCard?: boolean;
  theme?: 'dark' | 'light';
}

export function buildExternalCivicUrl(baseUrl: string, target?: ExternalCivicUrlTarget): string {
  const clean = baseUrl.replace(/\/+$/, '');
  const qs = new URLSearchParams();
  qs.set('app', 'dashboard');
  if (target?.theme) qs.set('theme', target.theme);
  if (target?.pillar) qs.set('pillar', target.pillar);
  if (target?.neighbourhood) {
    qs.set('neighbourhood', target.neighbourhood);
    qs.set('geo', 'neighbourhood');
  } else if (target?.ward != null) {
    qs.set('ward', String(target.ward));
    qs.set('geo', 'ward');
  }
  if (target?.openReportCard) qs.set('reportCard', '1');
  const sep = clean.includes('?') ? '&' : '?';
  return `${clean}${sep}${qs.toString()}`;
}
