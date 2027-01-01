/**
 * Unified App Shell — Civic Operations Dashboard (default) ↔ 3D Civic Twin
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { TWIN_COMING_SOON } from './edition';
import { CivicDashboard } from './dashboard/CivicDashboard';
import type { DashboardPillar } from './dashboard/dashboardTypes';
import type { CivicTwinLayerKey, WardOverlayMetricKey } from './types';

type AppMode = 'dashboard' | 'twin';
export type SuiteTheme = 'dark' | 'light';

export interface TwinLaunchTarget {
  lon?: number;
  lat?: number;
  label?: string;
  layout?: '2d' | '3d' | 'split';
  ward?: number | null;
  fromPillar?: DashboardPillar;
  civicLayers?: CivicTwinLayerKey[];
  wardOverlay?: WardOverlayMetricKey;
  enableLiveTtc?: boolean;
}

export interface CivicReturnTarget {
  ward?: number | null;
  neighbourhood?: string | null;
  pillar?: DashboardPillar;
  openReportCard?: boolean;
}

function resolveInitialTheme(): SuiteTheme {
  if (typeof window === 'undefined') return 'dark';
  const params = new URLSearchParams(window.location.search);
  const t = params.get('theme');
  if (t === 'light' || t === 'dark') return t;
  try {
    const saved = localStorage.getItem('aster-suite-theme');
    if (saved === 'light' || saved === 'dark') return saved;
  } catch {
    // Ignore storage read errors
  }
  return 'dark';
}

const LazyWorldApp = lazy(() =>
  import('./WorldApp').then((mod) => ({ default: mod.WorldApp }))
);

function resolveInitialAppMode(): AppMode {
  if (TWIN_COMING_SOON) return 'dashboard';
  if (typeof window === 'undefined') return 'dashboard';
  const params = new URLSearchParams(window.location.search);
  const explicit = params.get('app');
  if (explicit === 'dashboard' || explicit === 'twin') {
    return explicit;
  }
  // Preserve legacy 3D Twin deep links automatically
  if (params.has('share') || params.has('view') || (params.has('lat') && params.has('lon'))) {
    return 'twin';
  }
  return 'dashboard';
}

function hasTwinDeepLink(): boolean {
  if (typeof window === 'undefined') return false;
  const params = new URLSearchParams(window.location.search);
  return (
    params.get('app') === 'twin' ||
    params.has('share') ||
    params.has('view') ||
    (params.has('lat') && params.has('lon'))
  );
}

export function AppShell() {
  const [mode, setMode] = useState<AppMode>(resolveInitialAppMode);
  const [suiteTheme, setSuiteTheme] = useState<SuiteTheme>(resolveInitialTheme);

  const toggleSuiteTheme = useCallback(() => {
    setSuiteTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem('aster-suite-theme', suiteTheme);
    } catch {
      // Ignore storage quota errors
    }
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      if (url.searchParams.get('theme') !== suiteTheme) {
        url.searchParams.set('theme', suiteTheme);
        window.history.replaceState(null, '', url.toString());
      }
    }
  }, [suiteTheme]);

  const switchMode = useCallback((next: AppMode, target?: TwinLaunchTarget | CivicReturnTarget) => {
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      if (next === 'twin') {
        const twinTarget = target as TwinLaunchTarget | undefined;
        for (const k of [
          'pillar',
          'neighbourhood',
          'year',
          'year_from',
          'year_to',
          'compareYear',
          'compareArea',
          'geo',
          'jurisdiction',
          'reportCard',
        ]) {
          url.searchParams.delete(k);
        }
        url.searchParams.set('app', 'twin');
        url.searchParams.set('theme', suiteTheme);
        if (twinTarget?.layout) url.searchParams.set('layout', twinTarget.layout);
        if (twinTarget?.lon != null && twinTarget?.lat != null) {
          url.searchParams.set('site', `${twinTarget.lon.toFixed(5)},${twinTarget.lat.toFixed(5)}`);
        }
        if (twinTarget?.label) url.searchParams.set('label', twinTarget.label);
        else url.searchParams.delete('label');
        if (twinTarget?.ward != null) url.searchParams.set('ward', String(twinTarget.ward));
        if (twinTarget?.fromPillar) url.searchParams.set('fromPillar', twinTarget.fromPillar);
        else url.searchParams.delete('fromPillar');
        if (twinTarget?.civicLayers?.length) {
          url.searchParams.set('civicLayers', twinTarget.civicLayers.join(','));
        } else {
          url.searchParams.delete('civicLayers');
        }
        if (twinTarget?.wardOverlay && twinTarget.wardOverlay !== 'none') {
          url.searchParams.set('wardOverlay', twinTarget.wardOverlay);
        } else {
          url.searchParams.delete('wardOverlay');
        }
        if (twinTarget?.enableLiveTtc) url.searchParams.set('liveTtc', '1');
        else url.searchParams.delete('liveTtc');
      } else {
        const civicTarget = target as CivicReturnTarget | undefined;
        for (const k of [
          'layout',
          'site',
          'label',
          'tab',
          'pv',
          'choro',
          'project',
          'share',
          'status',
          'appType',
          'ward',
          'neighbourhood',
          'civicLayers',
          'wardOverlay',
          'liveTtc',
          'fromPillar',
          'reportCard',
        ]) {
          url.searchParams.delete(k);
        }
        url.searchParams.set('app', 'dashboard');
        url.searchParams.set('theme', suiteTheme);
        if (civicTarget?.pillar) url.searchParams.set('pillar', civicTarget.pillar);
        if (civicTarget?.neighbourhood) {
          url.searchParams.set('neighbourhood', civicTarget.neighbourhood);
          url.searchParams.set('geo', 'neighbourhood');
        } else if (civicTarget?.ward != null) {
          url.searchParams.set('ward', String(civicTarget.ward));
          url.searchParams.set('geo', 'ward');
        }
        if (civicTarget?.openReportCard) url.searchParams.set('reportCard', '1');
      }
      window.history.replaceState(null, '', url.toString());
    }
    setMode(next);
  }, [suiteTheme]);

  useEffect(() => {
    document.documentElement.dataset.appMode = mode;
    window.scrollTo(0, 0);
  }, [mode]);

  useEffect(() => {
    const onPopState = () => setMode(resolveInitialAppMode());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  if (mode === 'twin' && !TWIN_COMING_SOON) {
    return (
      <Suspense
        fallback={
          <div className="cd-twin-loading">
            <div className="cd-spinner" />
            <span>Loading Toronto 3D Civic Twin…</span>
          </div>
        }
      >
        <LazyWorldApp
          onSwitchToDashboard={(target) => switchMode('dashboard', target)}
          theme={suiteTheme}
          onToggleTheme={toggleSuiteTheme}
        />
      </Suspense>
    );
  }

  return (
    <CivicDashboard
      onSwitchToTwin={(target) => switchMode('twin', target)}
      initialShowTwinSoon={TWIN_COMING_SOON && hasTwinDeepLink()}
      theme={suiteTheme}
      onToggleTheme={toggleSuiteTheme}
    />
  );
}
