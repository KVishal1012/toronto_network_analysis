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
