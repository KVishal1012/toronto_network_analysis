/**
 * Unified App Shell — Civic Operations Dashboard (default) ↔ 3D Civic Twin
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { TWIN_COMING_SOON } from './edition';
import { CivicDashboard } from './dashboard/CivicDashboard';

type AppMode = 'dashboard' | 'twin';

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

  const switchMode = useCallback((next: AppMode) => {
    setMode(next);
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.set('app', next);
      window.history.replaceState(null, '', url.toString());
    }
  }, []);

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
        <LazyWorldApp onSwitchToDashboard={() => switchMode('dashboard')} />
      </Suspense>
    );
  }

  return (
    <CivicDashboard
      onSwitchToTwin={() => switchMode('twin')}
      initialShowTwinSoon={TWIN_COMING_SOON && hasTwinDeepLink()}
    />
  );
}
