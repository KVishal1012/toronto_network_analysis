/**
 * Interactive MapLibre GL 2D Ward (25) & Neighbourhood (158) Choropleth + Point Layer Map.
 * Click any polygon to cross-filter the active dashboard pillar.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { TORONTO_FALLBACK_STYLE } from '../basemaps';
import type {
  DashboardTheme,
  GeoLevel,
  MapPointFeature,
  NeighbourhoodFeatureProps,
  WardFeatureProps,
} from './dashboardTypes';

const POSITRON_STYLE = 'https://tiles.openfreemap.org/styles/positron';
const DARK_STYLE = 'https://tiles.openfreemap.org/styles/dark';

interface WardChoroplethMapProps {
  wardsGeoJson: GeoJSON.FeatureCollection<GeoJSON.Geometry, WardFeatureProps>;
  neighbourhoodsGeoJson?: GeoJSON.FeatureCollection<GeoJSON.Geometry, NeighbourhoodFeatureProps>;
  geoLevel?: GeoLevel;
  metricValues: Record<number, number>;
  neighbourhoodMetricValues?: Record<string, number>;
  metricLabel: string;
  unitSuffix?: string;
  colorRamp?: [string, string, string];
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood?: string | null;
  onSelectNeighbourhood?: (name: string | null) => void;
  points?: MapPointFeature[];
  theme: DashboardTheme;
}

function interpolateHex(c1: string, c2: string, t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  const a = parseInt(c1.slice(1), 16);
  const b = parseInt(c2.slice(1), 16);
  const r = Math.round(((a >> 16) & 255) + (((b >> 16) & 255) - ((a >> 16) & 255)) * clamped);
  const g = Math.round(((a >> 8) & 255) + (((b >> 8) & 255) - ((a >> 8) & 255)) * clamped);
  const bl = Math.round((a & 255) + ((b & 255) - (a & 255)) * clamped);
  return `#${((1 << 24) | (r << 16) | (g << 8) | bl).toString(16).slice(1)}`;
}

export function WardChoroplethMap({
  wardsGeoJson,
  neighbourhoodsGeoJson,
  geoLevel = 'ward',
  metricValues,
  neighbourhoodMetricValues,
  metricLabel,
  unitSuffix = '',
  colorRamp = ['#dbeafe', '#3b82f6', '#1e3a8a'],
  selectedWard,
  onSelectWard,
  selectedNeighbourhood = null,
  onSelectNeighbourhood,
  points = [],
  theme,
}: WardChoroplethMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const onSelectWardRef = useRef(onSelectWard);
  onSelectWardRef.current = onSelectWard;
  const onSelectNbhdRef = useRef(onSelectNeighbourhood);
  onSelectNbhdRef.current = onSelectNeighbourhood;
  const selectedWardRef = useRef(selectedWard);
  selectedWardRef.current = selectedWard;
  const selectedNbhdRef = useRef(selectedNeighbourhood);
  selectedNbhdRef.current = selectedNeighbourhood;
  const geoLevelRef = useRef(geoLevel);
  geoLevelRef.current = geoLevel;

  const [mapReady, setMapReady] = useState(false);
  const [hovered, setHovered] = useState<{ title: string; value: number } | null>(null);

  const isNbhdMode = geoLevel === 'neighbourhood' && Boolean(neighbourhoodsGeoJson && neighbourhoodMetricValues);

  const { enrichedGeoJson, minVal, maxVal } = useMemo(() => {
    if (isNbhdMode && neighbourhoodsGeoJson && neighbourhoodMetricValues) {
      const vals = Object.values(neighbourhoodMetricValues).filter((v) => Number.isFinite(v));
      const mn = vals.length ? Math.min(...vals) : 0;
      const mx = vals.length ? Math.max(...vals) : 1;
      const span = mx > mn ? mx - mn : 1;
      const features: GeoJSON.Feature[] = neighbourhoodsGeoJson.features.map((f) => {
        const name = f.properties.area_name;
        const val = neighbourhoodMetricValues[name] ?? 0;
        const t = (val - mn) / span;
        const fill =
          t < 0.5
            ? interpolateHex(colorRamp[0], colorRamp[1], t * 2)
            : interpolateHex(colorRamp[1], colorRamp[2], (t - 0.5) * 2);
        return {
          ...f,
          properties: {
            ...f.properties,
            geo_kind: 'neighbourhood',
            hover_title: f.properties.ward_number ? `${name} (W${f.properties.ward_number})` : name,
            metric_val: val,
            fill_color: fill,
            is_selected: selectedNeighbourhood && selectedNeighbourhood.toLowerCase() === name.toLowerCase() ? 1 : 0,
          },
        };
      });
      return {
        enrichedGeoJson: { type: 'FeatureCollection' as const, features },
        minVal: mn,
        maxVal: mx,
      };
    }

    const vals = Object.values(metricValues).filter((v) => Number.isFinite(v));
    const mn = vals.length ? Math.min(...vals) : 0;
    const mx = vals.length ? Math.max(...vals) : 1;
    const span = mx > mn ? mx - mn : 1;
    const features: GeoJSON.Feature[] = wardsGeoJson.features.map((f) => {
      const wn = f.properties.ward_number;
      const val = metricValues[wn] ?? 0;
      const t = (val - mn) / span;
      const fill =
        t < 0.5
          ? interpolateHex(colorRamp[0], colorRamp[1], t * 2)
          : interpolateHex(colorRamp[1], colorRamp[2], (t - 0.5) * 2);
      return {
        ...f,
        properties: {
          ...f.properties,
          geo_kind: 'ward',
          hover_title: `Ward ${wn}: ${f.properties.ward_name}`,
          metric_val: val,
          fill_color: fill,
          is_selected: !selectedNeighbourhood && selectedWard === wn ? 1 : 0,
        },
      };
    });
    return {
      enrichedGeoJson: { type: 'FeatureCollection' as const, features },
      minVal: mn,
      maxVal: mx,
    };
  }, [
    isNbhdMode,
    neighbourhoodsGeoJson,
    neighbourhoodMetricValues,
    wardsGeoJson,
    metricValues,
    colorRamp,
    selectedWard,
    selectedNeighbourhood,
  ]);

  const pointsGeoJson = useMemo(
    () => ({
      type: 'FeatureCollection' as const,
      features: points.map((p) => ({
        type: 'Feature' as const,
        properties: { id: p.id, label: p.label, category: p.category },
        geometry: { type: 'Point' as const, coordinates: [p.lon, p.lat] },
      })),
    }),
    [points]
  );

  // Initialize MapLibre once per theme change
  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;
    setMapReady(false);

    const mountMap = async () => {
      const styleUrl = theme === 'dark' ? DARK_STYLE : POSITRON_STYLE;
      let style: string | maplibregl.StyleSpecification = TORONTO_FALLBACK_STYLE;
      const ctrl = new AbortController();
      const timer = window.setTimeout(() => ctrl.abort(), 2400);
      try {
        const resp = await fetch(styleUrl, { signal: ctrl.signal });
        if (resp.ok) {
          const json = await resp.json();
          if (json && json.version === 8 && json.sources && Array.isArray(json.layers)) {
            style = json;
          }
        }
      } catch {
        // use Toronto official fallback
      } finally {
        window.clearTimeout(timer);
      }

      if (disposed || !containerRef.current) return;
      const map = new maplibregl.Map({
        container: containerRef.current,
        style,
        center: [-79.3832, 43.71],
        zoom: 10.1,
        scrollZoom: false,
        attributionControl: false,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');

      map.on('load', () => {
        if (disposed) return;
        map.addSource('cd-wards', { type: 'geojson', data: enrichedGeoJson });
        map.addLayer({
          id: 'cd-wards-fill',
          type: 'fill',
          source: 'cd-wards',
          paint: {
            'fill-color': ['get', 'fill_color'],
            'fill-opacity': [
              'case',
              ['==', ['get', 'is_selected'], 1],
              theme === 'dark' ? 0.9 : 0.84,
              theme === 'dark' ? 0.66 : 0.56,
            ],
          },
        });
        map.addLayer({
          id: 'cd-wards-outline',
          type: 'line',
          source: 'cd-wards',
          paint: {
            'line-color': [
              'case',
              ['==', ['get', 'is_selected'], 1],
              theme === 'dark' ? '#22d3ee' : '#0f172a',
              theme === 'dark' ? 'rgba(56, 189, 248, 0.36)' : '#475569',
            ],
            'line-width': ['case', ['==', ['get', 'is_selected'], 1], 3.2, 0.9],
          },
        });

        map.addSource('cd-points', { type: 'geojson', data: pointsGeoJson });
        map.addLayer({
          id: 'cd-points-halo',
          type: 'circle',
          source: 'cd-points',
          paint: {
            'circle-radius': 9,
            'circle-color': theme === 'dark' ? '#22d3ee' : '#f43f5e',
            'circle-opacity': theme === 'dark' ? 0.22 : 0.16,
          },
        });
        map.addLayer({
          id: 'cd-points-layer',
          type: 'circle',
          source: 'cd-points',
          paint: {
            'circle-radius': 4.4,
            'circle-color': theme === 'dark' ? '#fbbf24' : '#e11d48',
            'circle-stroke-color': theme === 'dark' ? '#06b6d4' : '#ffffff',
            'circle-stroke-width': 1.4,
            'circle-opacity': 0.92,
          },
        });

        map.on('mousemove', 'cd-wards-fill', (e: maplibregl.MapLayerMouseEvent) => {
          const feat = e.features?.[0];
          if (!feat || !feat.properties) return;
          map.getCanvas().style.cursor = 'pointer';
          setHovered({
            title: String(feat.properties.hover_title || feat.properties.area_name || ''),
            value: Number(feat.properties.metric_val || 0),
          });
        });

        map.on('mouseleave', 'cd-wards-fill', () => {
          map.getCanvas().style.cursor = '';
          setHovered(null);
        });

        map.on('click', 'cd-wards-fill', (e: maplibregl.MapLayerMouseEvent) => {
          const feat = e.features?.[0];
          if (!feat || !feat.properties) return;
          if (geoLevelRef.current === 'neighbourhood' && feat.properties.area_name && onSelectNbhdRef.current) {
            const name = String(feat.properties.area_name);
            onSelectNbhdRef.current(
              selectedNbhdRef.current && selectedNbhdRef.current.toLowerCase() === name.toLowerCase()
                ? null
                : name
            );
            return;
          }
          const wn = Number(feat.properties.ward_number);
          if (Number.isFinite(wn)) {
            onSelectWardRef.current(selectedWardRef.current === wn ? null : wn);
          }
        });

        setMapReady(true);
      });

      mapRef.current = map;
    };

    mountMap();
    return () => {
      disposed = true;
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme]);

  // Keep GeoJSON data fresh and auto-frame non-Toronto cities smoothly without recreating map
  const fittedSigRef = useRef<string>('');
  useEffect(() => {
    if (!mapReady || !mapRef.current) return;
    const map = mapRef.current;
    const wSrc = map.getSource('cd-wards') as maplibregl.GeoJSONSource | undefined;
    if (wSrc) wSrc.setData(enrichedGeoJson);
    const pSrc = map.getSource('cd-points') as maplibregl.GeoJSONSource | undefined;
    if (pSrc) pSrc.setData(pointsGeoJson);

    const activeFc = enrichedGeoJson;
    if (!activeFc.features.length) return;
    const sig = `${activeFc.features.length}:${String(activeFc.features[0]?.properties?.ward_name ?? activeFc.features[0]?.properties?.area_name ?? '')}`;
    if (fittedSigRef.current === sig) return;
    fittedSigRef.current = sig;

    let minLon = Infinity;
    let minLat = Infinity;
    let maxLon = -Infinity;
    let maxLat = -Infinity;
    const walkCoords = (node: unknown): void => {
      if (!Array.isArray(node)) return;
      if (node.length >= 2 && typeof node[0] === 'number' && typeof node[1] === 'number') {
        const lon = node[0];
        const lat = node[1];
        if (Number.isFinite(lon) && Number.isFinite(lat)) {
          if (lon < minLon) minLon = lon;
          if (lon > maxLon) maxLon = lon;
          if (lat < minLat) minLat = lat;
          if (lat > maxLat) maxLat = lat;
        }
        return;
      }
      for (const child of node) walkCoords(child);
    };
    for (const f of activeFc.features) {
      if (f.geometry && 'coordinates' in f.geometry) {
        walkCoords(f.geometry.coordinates);
      }
    }
    if (Number.isFinite(minLon) && Number.isFinite(maxLon) && maxLon > minLon && maxLat > minLat) {
      map.fitBounds(
        [
          [minLon, minLat],
          [maxLon, maxLat],
        ],
        { padding: 26, duration: 0, maxZoom: 12.2 }
      );
    }
  }, [mapReady, enrichedGeoJson, pointsGeoJson]);

  return (
    <div className="cd-map-wrap">
      <div ref={containerRef} className="cd-map-canvas" />
      <div className="cd-map-legend">
        <div style={{ fontWeight: 700 }}>{metricLabel}</div>
        <div
          className="cd-legend-bar"
          style={{
            background: `linear-gradient(90deg, ${colorRamp[0]} 0%, ${colorRamp[1]} 50%, ${colorRamp[2]} 100%)`,
          }}
        />
        <div className="cd-legend-labels">
          <span>
            {minVal.toLocaleString()}
            {unitSuffix}
          </span>
          <span>
            {maxVal.toLocaleString()}
            {unitSuffix}
          </span>
        </div>
        <div style={{ fontSize: 10, color: 'var(--cd-text-subtle)', marginTop: 2 }}>
          Click any {isNbhdMode ? 'neighbourhood' : 'ward'} to cross-filter
        </div>
      </div>

      {hovered && (
        <div className="cd-map-tooltip">
          <div style={{ fontWeight: 700 }}>{hovered.title}</div>
          <div style={{ marginTop: 2, color: 'var(--cd-text-muted)' }}>
            {metricLabel}:{' '}
            <strong>
              {hovered.value.toLocaleString()}
              {unitSuffix}
            </strong>
          </div>
        </div>
      )}
    </div>
  );
}
