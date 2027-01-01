/**
 * Standalone Entry — ASTER Twin (Toronto 3D Urban Explorer)
 * Independent product entrypoint; links back to ASTER Civic if VITE_CIVIC_URL is set
 * or on localhost via /civic.html.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { StrictMode, useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import type { CivicReturnTarget } from './AppShell';
import { buildExternalCivicUrl, CIVIC_EXTERNAL_URL } from './edition';
import { WorldApp } from './WorldApp';
import './world.css';

function resolveInitialTheme(): 'dark' | 'light' {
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

function StandaloneTwinRoot() {
  const [suiteTheme, setSuiteTheme] = useState<'dark' | 'light'>(resolveInitialTheme);

  const toggleSuiteTheme = useCallback(() => {
    setSuiteTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  useEffect(() => {
    document.documentElement.dataset.appMode = 'twin';
    try {
      localStorage.setItem('aster-suite-theme', suiteTheme);
    } catch {
      // Ignore storage quota errors
    }
  }, [suiteTheme]);

  const isLocalHost =
    typeof window !== 'undefined' &&
    (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost');

  const civicReturnBase = CIVIC_EXTERNAL_URL || (isLocalHost ? '/civic.html' : '');

  const handleReturnToCivic = civicReturnBase
    ? (target?: CivicReturnTarget) => {
        window.location.href = buildExternalCivicUrl(civicReturnBase, {
          ...target,
          theme: suiteTheme,
        });
      }
    : undefined;

  return (
    <WorldApp
      onSwitchToDashboard={handleReturnToCivic}
      theme={suiteTheme}
      onToggleTheme={toggleSuiteTheme}
    />
  );
}

const rootEl = document.getElementById('twin-root');
if (!rootEl) {
  throw new Error('Missing #twin-root container in twin.html');
}

createRoot(rootEl).render(
  <StrictMode>
    <StandaloneTwinRoot />
  </StrictMode>
);
