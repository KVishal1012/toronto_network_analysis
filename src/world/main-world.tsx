/**
 * Unified Entry — Toronto Civic Operations Dashboard & 3D Twin
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { AppShell } from './AppShell';
import './world.css';
import './dashboard/dashboard.css';

const rootEl = document.getElementById('world-root');
if (!rootEl) {
  throw new Error('Missing #world-root container in world.html');
}

createRoot(rootEl).render(
  <StrictMode>
    <AppShell />
  </StrictMode>
);
