/**
 * Standalone Entry — ASTER Civic (Zero Cesium / Three.js / 3D Twin Bundle Bloat)
 * Connects optionally to a separately hosted ASTER Twin only when VITE_TWIN_URL is configured.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { StrictMode, useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { TwinLaunchTarget } from './AppShell';
import { CivicDashboard } from './dashboard/CivicDashboard';
import type { DashboardTheme } from './dashboard/dashboardTypes';
import './dashboard/dashboard.css';
import { buildExternalTwinUrl, TWIN_EXTERNAL_URL } from './edition';

function resolveInitialTheme(): DashboardTheme {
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

function StandaloneCivicRoot() {
  const [theme, setTheme] = useState<DashboardTheme>(resolveInitialTheme);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  useEffect(() => {
    document.documentElement.dataset.appMode = 'dashboard';
    try {
      localStorage.setItem('aster-suite-theme', theme);
    } catch {
      // Ignore storage quota errors
    }
  }, [theme]);

  const handleOpenExternalTwin = TWIN_EXTERNAL_URL
    ? (target?: TwinLaunchTarget) => {
        const dest = buildExternalTwinUrl({ ...target, theme });
        if (dest) {
          window.open(dest, '_blank', 'noopener,noreferrer');
        }
      }
    : undefined;

  return (
    <CivicDashboard
      onSwitchToTwin={handleOpenExternalTwin}
      theme={theme}
      onToggleTheme={toggleTheme}
    />
  );
}

const rootEl = document.getElementById('civic-root');
if (!rootEl) {
  throw new Error('Missing #civic-root container in civic.html');
}

createRoot(rootEl).render(
  <StrictMode>
    <StandaloneCivicRoot />
  </StrictMode>
);

if (
  typeof window !== 'undefined' &&
  window.location.hostname !== '127.0.0.1' &&
  window.location.hostname !== 'localhost' &&
  !document.querySelector('script[src="/_vercel/insights/script.js"]')
) {
  const vaScript = document.createElement('script');
  vaScript.defer = true;
  vaScript.src = '/_vercel/insights/script.js';
  document.head.appendChild(vaScript);
}
