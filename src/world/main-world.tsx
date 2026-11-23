/**
 * Proprietary Commercial Entry — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { WorldApp } from './WorldApp';
import './world.css';

const rootEl = document.getElementById('world-root');
if (!rootEl) {
  throw new Error('Missing #world-root container in world.html');
}

createRoot(rootEl).render(
  <StrictMode>
    <WorldApp />
  </StrictMode>
);
