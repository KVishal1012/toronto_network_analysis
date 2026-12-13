/**
 * Commercial-Safe Toronto Basemap Providers (Zero CARTO / Zero API Key Default).
 *   - Light: OpenFreeMap Positron Vector (ODbL OpenStreetMap) with local Toronto fallback
 *   - Toronto Map: City of Toronto Official Topo Basemap (cot_topo, EPSG:3857)
 *   - 2025 Aerial: City of Toronto 2025 8cm Colour Orthophoto (cot_ortho_2025_color_8cm)
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { StyleSpecification } from 'maplibre-gl';
import type { BasemapMode } from './types';

export const OPENFREEMAP_POSITRON_STYLE_URL = 'https://tiles.openfreemap.org/styles/positron';

export const TORONTO_TOPO_TILES =
  'https://gis.toronto.ca/arcgis/rest/services/basemap/cot_topo/MapServer/tile/{z}/{y}/{x}';

export const TORONTO_AERIAL_2025_TILES =
  'https://gis.toronto.ca/arcgis/rest/services/basemap/cot_ortho_2025_color_8cm/MapServer/tile/{z}/{y}/{x}';

export const BASEMAP_OPTIONS: Array<{ id: BasemapMode; label: string; title: string }> = [
  { id: 'light', label: 'Light', title: 'OpenFreeMap Positron Vector Basemap' },
  { id: 'toronto_topo', label: 'Toronto Map', title: 'City of Toronto Official Topo Basemap' },
  { id: 'aerial', label: '2025 Aerial', title: 'City of Toronto 2025 8cm Aerial Orthophoto' },
];

export const TORONTO_FALLBACK_STYLE: StyleSpecification = {
  version: 8,
  name: 'City of Toronto Official Civic Basemap',
  sources: {
    'cot-topo-fallback': {
      type: 'raster',
      tiles: [TORONTO_TOPO_TILES],
      tileSize: 256,
      minzoom: 10,
      maxzoom: 21,
      attribution: '© City of Toronto',
    },
  },
  layers: [
    {
      id: 'background',
      type: 'background',
      paint: { 'background-color': '#eef2f6' },
    },
    {
      id: 'cot-topo-fallback-layer',
      type: 'raster',
      source: 'cot-topo-fallback',
      paint: { 'raster-opacity': 0.96 },
    },
  ],
};

export async function resolveInitial2DStyle(customStyleUrl?: string): Promise<string | StyleSpecification> {
  if (customStyleUrl && customStyleUrl.trim().length > 0) {
    return customStyleUrl.trim();
  }
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), 2500);
  try {
    const resp = await fetch(OPENFREEMAP_POSITRON_STYLE_URL, { signal: ctrl.signal });
    if (!resp.ok) return TORONTO_FALLBACK_STYLE;
    const style = (await resp.json()) as Partial<StyleSpecification>;
    if (style && style.version === 8 && style.sources && Array.isArray(style.layers)) {
      return style as StyleSpecification;
    }
  } catch {
    // Offline or blocked CDN: fall back immediately so MapLibre never stalls map load.
  } finally {
    window.clearTimeout(timer);
  }
  return TORONTO_FALLBACK_STYLE;
}
