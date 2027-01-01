/**
 * Lightweight 2D MapLibre Civic Map — 6 Live Toronto Civic Point Layers + 25-Ward Metric Overlay.
 * Built purely on maplibre-gl (ZERO Cesium / Three.js) so ASTER Civic stays lean nationwide.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import * as maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import {
  Box,
  Building2,
  FileSearch,
  Layers,
  MapPin,
  Navigation,
  ShieldCheck,
  X,
} from 'lucide-react';
import { TORONTO_FALLBACK_STYLE } from '../basemaps';
import type {
  CivicTwinLayerCollection,
  CivicTwinLayerFeatureProps,
  CivicTwinLayerKey,
  WardCivicOverlayFeatureProps,
  WardCivicOverlayResponse,
  WardOverlayMetricKey,
} from '../types';
import { dashboardApi } from './dashboardApi';
import type {
  CivicMapFocusTarget,
  DashboardKpi,
  DashboardMeta,
  DashboardTheme,
} from './dashboardTypes';
import { KpiCard } from './KpiCard';

const POSITRON_STYLE = 'https://tiles.openfreemap.org/styles/positron';
const DARK_STYLE = 'https://tiles.openfreemap.org/styles/dark';

const LAYER_META: Array<{
  key: CivicTwinLayerKey;
  label: string;
  color: string;
  description: string;
}> = [
  {
    key: 'hospitals_er',
    label: 'Hospitals & ER Wait',
    color: '#f43f5e',
    description: 'Ontario Health reporting ER wait times & Toronto hospitals',
  },
  {
    key: 'rentsafe',
    label: 'RentSafeTO Buildings',
    color: '#f59e0b',
    description: 'Apartment evaluation scores (3,600+ multi-res buildings)',
  },
  {
    key: 'childcare',
    label: 'Childcare ($10/day)',
    color: '#10b981',
    description: 'Licensed centres & CWELCC $10/day enrollment',
  },
  {
    key: 'schools',
    label: 'Schools',
    color: '#3b82f6',
    description: 'Public, Catholic & private school locations',
  },
  {
    key: 'libraries',
    label: 'Public Libraries',
    color: '#a855f7',
    description: 'Toronto Public Library branch network',
  },
  {
    key: 'affordable_housing',
    label: 'Affordable Housing',
    color: '#06b6d4',
    description: 'City affordable & RGI housing pipeline sites',
  },
];

const WARD_OVERLAY_META: Record<
  WardOverlayMetricKey,
  { label: string; unit: string; ramp: [string, string, string] }
> = {
  none: { label: 'None (Points Only)', unit: '', ramp: ['#0f172a', '#0f172a', '#0f172a'] },
  crime_total: { label: 'Major Crime Indicators', unit: ' incidents', ramp: ['#3b0a22', '#e11d48', '#fda4af'] },
  rentsafe_avg_score: { label: 'RentSafeTO Avg Score (%)', unit: '%', ramp: ['#9f1239', '#f59e0b', '#10b981'] },
  parkland_pct: { label: 'Green Space (%)', unit: '%', ramp: ['#052e16', '#10b981', '#a7f3d0'] },
  requests_311: { label: '311 Service Requests', unit: ' reqs', ramp: ['#0c2d5e', '#06b6d4', '#a5f3fc'] },
  childcare_spaces: { label: 'Licensed Childcare Spaces', unit: ' spaces', ramp: ['#1e1b4b', '#8b5cf6', '#ddd6fe'] },
  collisions: { label: 'Serious Collisions (KSI)', unit: ' collisions', ramp: ['#451a03', '#f97316', '#fed7aa'] },
};

function interpolateHex(c1: string, c2: string, t: number): string {
  const clamped = Math.max(0, Math.min(1, t));
  const a = parseInt(c1.slice(1), 16);
  const b = parseInt(c2.slice(1), 16);
  const r = Math.round(((a >> 16) & 255) + (((b >> 16) & 255) - ((a >> 16) & 255)) * clamped);
  const g = Math.round(((a >> 8) & 255) + (((b >> 8) & 255) - ((a >> 8) & 255)) * clamped);
  const bl = Math.round((a & 255) + ((b & 255) - (a & 255)) * clamped);
  return `#${((1 << 24) | (r << 16) | (g << 8) | bl).toString(16).slice(1)}`;
}

interface InspectedPoint {
  title: string;
  layerLabel: string;
  layerKey?: CivicTwinLayerKey;
  color: string;
  lon: number;
  lat: number;
  address?: string | null;
  wardNumber?: number | null;
  details: Array<{ label: string; value: string }>;
}

interface CivicMapViewProps {
  meta: DashboardMeta;
  theme: DashboardTheme;
  isToronto: boolean;
  hasWards?: boolean;
  jurisdictionId?: string;
  activeJurisdictionName?: string;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  focusTarget?: CivicMapFocusTarget | null;
  onClearFocus?: () => void;
  onOpenDossier: (query: string) => void;
  onSwitchToToronto?: () => void;
  onInspectIn3D?: (target: {
    lon?: number;
    lat?: number;
    label?: string;
    ward?: number | null;
    civicLayers?: CivicTwinLayerKey[];
    wardOverlay?: WardOverlayMetricKey;
  }) => void;
}

const CITY_LAYER_META: Array<{ key: string; label: string; color: string }> = [
  { key: 'libraries', label: 'Public Libraries', color: '#a855f7' },
  { key: 'schools', label: 'Schools', color: '#3b82f6' },
  { key: 'hospitals', label: 'Hospitals', color: '#f43f5e' },
  { key: 'recreation', label: 'Recreation', color: '#10b981' },
  { key: 'emergency', label: 'Fire & Emergency', color: '#f59e0b' },
];

const CITY_OVERLAY_META: Record<string, { label: string; unit: string; ramp: [string, string, string] }> = {
  none: { label: 'None (Points Only)', unit: '', ramp: ['#0f172a', '#0f172a', '#0f172a'] },
  parkland_pct: { label: 'Parkland (%)', unit: '%', ramp: ['#052e16', '#10b981', '#a7f3d0'] },
  cycling_km: { label: 'Cycling Network (km)', unit: ' km', ramp: ['#0c2d5e', '#06b6d4', '#a5f3fc'] },
  civic_assets: { label: 'Civic Assets', unit: ' sites', ramp: ['#1e1b4b', '#8b5cf6', '#ddd6fe'] },
  requests_311: { label: '311 Requests', unit: ' reqs', ramp: ['#451a03', '#f97316', '#fed7aa'] },
};

function MunicipalCivicMapView({
  meta,
  theme,
  jurisdictionId,
  activeJurisdictionName,
  selectedWard,
  onSelectWard,
}: {
  meta: DashboardMeta;
  theme: DashboardTheme;
  jurisdictionId: string;
  activeJurisdictionName?: string;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const [layerCache, setLayerCache] = useState<Record<string, CivicTwinLayerCollection>>({});
  const [activeLayers, setActiveLayers] = useState<string[]>(['libraries', 'hospitals', 'schools', 'recreation', 'emergency']);
  const [overlayMetric, setOverlayMetric] = useState<string>('parkland_pct');
  const [overlayData, setOverlayData] = useState<Array<GeoJSON.Feature<GeoJSON.Geometry, Record<string, unknown>>>>([]);
  const [loading, setLoading] = useState(false);
  const [mapReady, setMapReady] = useState(false);
  const [inspected, setInspected] = useState<{ title: string; category: string; address: string; ward: number | null } | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const jur = meta.active_jurisdiction ?? meta.jurisdictions?.find((j) => j.jurisdiction_id === jurisdictionId);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setLayerCache({});
    setOverlayData([]);
    Promise.all([
      dashboardApi.getCivicMapLayers(['libraries', 'schools', 'hospitals', 'recreation', 'emergency'], 1200, ctrl.signal, jurisdictionId),
      dashboardApi.getWardMetricOverlay(ctrl.signal, jurisdictionId),
    ])
      .then(([ptsRes, wardRes]) => {
        if (ctrl.signal.aborted) return;
        const layersObj = (ptsRes.layers || {}) as Record<string, CivicTwinLayerCollection>;
        setLayerCache(layersObj);
        const nonEmpty = CITY_LAYER_META.map((l) => l.key).filter((k) => (layersObj[k]?.features?.length ?? 0) > 0);
        setActiveLayers(nonEmpty.length > 0 ? nonEmpty : ['libraries']);
        setOverlayData((wardRes.features || []) as unknown as Array<GeoJSON.Feature<GeoJSON.Geometry, Record<string, unknown>>>);
      })
      .catch(() => {})
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [jurisdictionId]);

  const pointsGeoJson = useMemo(() => {
    const features: GeoJSON.Feature[] = [];
    for (const key of activeLayers) {
      const col = layerCache[key];
      if (!col?.features?.length) continue;
      const color = CITY_LAYER_META.find((l) => l.key === key)?.color || '#22d3ee';
      for (const f of col.features) {
        const wn = f.properties.ward_number;
        if (selectedWard != null && wn != null && Number(wn) !== selectedWard) continue;
        features.push({
          ...f,
          properties: { ...f.properties, color },
        });
      }
    }
    return { type: 'FeatureCollection' as const, features };
  }, [activeLayers, layerCache, selectedWard]);

  const wardsGeoJson = useMemo(() => {
    if (!overlayData.length || overlayMetric === 'none') {
      return { type: 'FeatureCollection' as const, features: [] as GeoJSON.Feature[] };
    }
    const vals = overlayData.map((f) => Number(f.properties[overlayMetric] ?? 0)).filter((v) => Number.isFinite(v));
    const mn = vals.length ? Math.min(...vals) : 0;
    const mx = vals.length ? Math.max(...vals) : 1;
    const span = mx > mn ? mx - mn : 1;
    const ramp = CITY_OVERLAY_META[overlayMetric]?.ramp || CITY_OVERLAY_META.parkland_pct.ramp;
    const features = overlayData.map((f) => {
      const val = Number(f.properties[overlayMetric] ?? 0);
      const t = (val - mn) / span;
      const fill = t < 0.5 ? interpolateHex(ramp[0], ramp[1], t * 2) : interpolateHex(ramp[1], ramp[2], (t - 0.5) * 2);
      const isSelected = selectedWard != null && Number(f.properties.ward_number) === selectedWard ? 1 : 0;
      return {
        ...f,
        properties: { ...f.properties, fill_color: fill, is_selected: isSelected },
      };
    });
    return { type: 'FeatureCollection' as const, features };
  }, [overlayData, overlayMetric, selectedWard]);

  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;
    setMapReady(false);
    const mount = async () => {
      const styleUrl = theme === 'dark' ? DARK_STYLE : POSITRON_STYLE;
      let style: string | maplibregl.StyleSpecification = TORONTO_FALLBACK_STYLE;
      const ctrl = new AbortController();
      const timer = window.setTimeout(() => ctrl.abort(), 2400);
      try {
        const resp = await fetch(styleUrl, { signal: ctrl.signal });
        if (resp.ok) {
          const json = await resp.json();
          if (json && json.version === 8 && json.sources && Array.isArray(json.layers)) style = json;
        }
      } catch {
        // fallback
      } finally {
        window.clearTimeout(timer);
      }
      if (disposed || !containerRef.current) return;
      const map = new maplibregl.Map({
        container: containerRef.current,
        style,
        center: [jur?.centroid_lon ?? -75.6972, jur?.centroid_lat ?? 45.4215],
        zoom: 10.5,
        attributionControl: false,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');
      map.on('load', () => {
        if (disposed) return;
        map.addSource('muni-wards', { type: 'geojson', data: wardsGeoJson });
        map.addLayer({
          id: 'muni-ward-fill',
          type: 'fill',
          source: 'muni-wards',
          paint: {
            'fill-color': ['get', 'fill_color'],
            'fill-opacity': ['case', ['==', ['get', 'is_selected'], 1], 0.56, 0.34],
          },
        });
        map.addLayer({
          id: 'muni-ward-line',
          type: 'line',
          source: 'muni-wards',
          paint: {
            'line-color': ['case', ['==', ['get', 'is_selected'], 1], '#22d3ee', 'rgba(148,163,184,0.45)'],
            'line-width': ['case', ['==', ['get', 'is_selected'], 1], 2.8, 1.0],
          },
        });
        map.addSource('muni-pts', { type: 'geojson', data: pointsGeoJson });
        map.addLayer({
          id: 'muni-pts-circle',
          type: 'circle',
          source: 'muni-pts',
          paint: {
            'circle-radius': 5.2,
            'circle-color': ['coalesce', ['get', 'color'], '#22d3ee'],
            'circle-stroke-color': theme === 'dark' ? '#020617' : '#ffffff',
            'circle-stroke-width': 1.4,
            'circle-opacity': 0.92,
          },
        });
        map.on('click', 'muni-pts-circle', (e: maplibregl.MapLayerMouseEvent) => {
          const p = (e.features?.[0]?.properties || {}) as Record<string, unknown>;
          setInspected({
            title: String(p.name || p.label || 'Civic Facility'),
            category: String(p.category || p.layer || 'Facility'),
            address: String(p.address || ''),
            ward: p.ward_number != null && p.ward_number !== '' ? Number(p.ward_number) : null,
          });
        });
        map.on('click', 'muni-ward-fill', (e: maplibregl.MapLayerMouseEvent) => {
          const p = (e.features?.[0]?.properties || {}) as Record<string, unknown>;
          const wn = Number(p.ward_number);
          if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
        });
        setMapReady(true);
      });
      mapRef.current = map;
    };
    mount();
    return () => {
      disposed = true;
      setMapReady(false);
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jurisdictionId, theme]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const ps = map.getSource('muni-pts') as maplibregl.GeoJSONSource | undefined;
    if (ps) ps.setData(pointsGeoJson);
    const ws = map.getSource('muni-wards') as maplibregl.GeoJSONSource | undefined;
    if (ws) ws.setData(wardsGeoJson);
    if (jur?.bbox && jur.bbox.length === 4 && selectedWard == null) {
      map.fitBounds(
        [
          [jur.bbox[0], jur.bbox[1]],
          [jur.bbox[2], jur.bbox[3]],
        ],
        { padding: 20, duration: 0 }
      );
    }
  }, [mapReady, pointsGeoJson, wardsGeoJson, jur, selectedWard]);

  const cityName = activeJurisdictionName?.split(',')[0]?.trim() || jur?.name || 'City';
  return (
    <section className="cd-card cd-civic-map-card" data-testid="civic-map-controls">
      <div className="cd-civic-map-toolbar">
        <div className="cd-civic-map-pills" role="group" aria-label={`${cityName} civic map layers`}>
          {CITY_LAYER_META.map((layer) => {
            const count = layerCache[layer.key]?.returned ?? 0;
            const active = activeLayers.includes(layer.key);
            return (
              <button
                key={layer.key}
                type="button"
                className={`cd-layer-pill${active ? ' active' : ''}`}
                disabled={count === 0}
                onClick={() =>
                  setActiveLayers((prev) =>
                    prev.includes(layer.key) ? prev.filter((k) => k !== layer.key) : [...prev, layer.key]
                  )
                }
              >
                <span className="cd-layer-dot" style={{ background: layer.color }} />
                <span>{layer.label}</span>
                <span className="cd-layer-count">{count.toLocaleString()}</span>
              </button>
            );
          })}
        </div>
        <div className="cd-civic-map-right">
          <label className="cd-civic-overlay-select">
            <Layers size={13} />
            <span>Ward Overlay:</span>
            <select
              className="cd-select"
              data-testid="civic-map-ward-overlay"
              value={overlayMetric}
              onChange={(e) => setOverlayMetric(e.target.value)}
            >
              {Object.entries(CITY_OVERLAY_META).map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      <div className="cd-civic-map-stage-wrap">
        <div ref={containerRef} className="cd-civic-map-canvas" data-testid="civic-map-canvas" />
        {loading && <div className="cd-civic-map-loading">Loading {cityName} GIS layers…</div>}
      </div>
      {inspected && (
        <div className="cd-civic-map-inspector" data-testid="civic-map-inspector">
          <div className="cd-inspector-main">
            <div className="cd-inspector-kicker">
              <span>{inspected.category}</span>
              {inspected.ward != null && <span className="cd-badge info">Ward {inspected.ward}</span>}
            </div>
            <h3 className="cd-inspector-title">{inspected.title}</h3>
            {inspected.address && <p className="cd-inspector-sub"><MapPin size={12} /> {inspected.address}</p>}
          </div>
          <div className="cd-inspector-actions">
            {inspected.ward != null && (
              <button type="button" className="cd-btn cd-btn-sm" onClick={() => onSelectWard(inspected.ward)}>
                Filter to Ward {inspected.ward}
              </button>
            )}
            <button type="button" className="cd-btn cd-btn-sm" onClick={() => setInspected(null)}>
              <X size={13} />
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

export function CivicMapView({
  meta,
  theme,
  isToronto,
  hasWards = false,
  jurisdictionId = 'ca-on-toronto',
  activeJurisdictionName,
  selectedWard,
  onSelectWard,
  focusTarget,
  onClearFocus,
  onOpenDossier,
  onSwitchToToronto,
  onInspectIn3D,
}: CivicMapViewProps) {
  const [activeLayers, setActiveLayers] = useState<CivicTwinLayerKey[]>(() => {
    const base: CivicTwinLayerKey[] = ['hospitals_er', 'rentsafe'];
    if (focusTarget?.layer && !base.includes(focusTarget.layer)) {
      base.push(focusTarget.layer);
    }
    return base;
  });
  const [wardOverlay, setWardOverlay] = useState<WardOverlayMetricKey>('none');
  const [layerCache, setLayerCache] = useState<Partial<Record<CivicTwinLayerKey, CivicTwinLayerCollection>>>({});
  const [wardData, setWardData] = useState<WardCivicOverlayResponse | null>(null);
  const [loadingLayers, setLoadingLayers] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [inspectedPoint, setInspectedPoint] = useState<InspectedPoint | null>(null);
  const [inspectedWard, setInspectedWard] = useState<WardCivicOverlayFeatureProps | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const wardOverlayRef = useRef(wardOverlay);
  wardOverlayRef.current = wardOverlay;

  // Ensure focused layer is enabled & inspector pre-populated when navigating via Map ↗
  useEffect(() => {
    if (!focusTarget) return;
    if (focusTarget.layer) {
      setActiveLayers((prev) => (prev.includes(focusTarget.layer!) ? prev : [...prev, focusTarget.layer!]));
    }
    const metaEntry = LAYER_META.find((l) => l.key === focusTarget.layer);
    setInspectedWard(null);
    setInspectedPoint({
      title: focusTarget.label,
      layerLabel: metaEntry?.label || 'Pinned Site',
      layerKey: focusTarget.layer,
      color: metaEntry?.color || '#22d3ee',
      lon: focusTarget.lon,
      lat: focusTarget.lat,
      address: focusTarget.label,
      wardNumber: focusTarget.ward ?? null,
      details: [
        { label: 'Coordinates', value: `${focusTarget.lat.toFixed(5)}, ${focusTarget.lon.toFixed(5)}` },
        ...(focusTarget.ward != null ? [{ label: 'Ward', value: `Ward ${focusTarget.ward}` }] : []),
      ],
    });
  }, [focusTarget]);

  // Fetch missing civic point layers
  useEffect(() => {
    if (!isToronto || activeLayers.length === 0) return;
    const missing = activeLayers.filter((k) => !layerCache[k]);
    if (missing.length === 0) return;
    const ctrl = new AbortController();
    setLoadingLayers(true);
    setFetchError(null);
    dashboardApi
      .getCivicMapLayers(missing, 1200, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted && res.layers) {
          setLayerCache((prev) => ({ ...prev, ...res.layers }));
        }
      })
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setFetchError(`Failed to load map layers: ${err?.message || String(err)}`);
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoadingLayers(false);
      });
    return () => ctrl.abort();
  }, [isToronto, activeLayers, layerCache]);

  // Fetch 25-ward overlay metrics once when Toronto is active
  useEffect(() => {
    if (!isToronto || wardData) return;
    const ctrl = new AbortController();
    dashboardApi
      .getWardMetricOverlay(ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setWardData(res);
      })
      .catch(() => {
        // Optional overlay
      });
    return () => ctrl.abort();
  }, [isToronto, wardData]);

  const toggleLayer = (key: CivicTwinLayerKey) => {
    setActiveLayers((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  // Build points GeoJSON for active layers (optionally respecting selectedWard when property exists)
  const pointsGeoJson = useMemo(() => {
    const features: GeoJSON.Feature<GeoJSON.Point, CivicTwinLayerFeatureProps & { layer_label: string }>[] = [];
    for (const key of activeLayers) {
      const col = layerCache[key];
      if (!col?.features?.length) continue;
      const metaLabel = LAYER_META.find((l) => l.key === key)?.label || key;
      for (const f of col.features) {
        const wn = f.properties.ward_number;
        if (selectedWard != null && wn != null && Number(wn) !== selectedWard) {
          continue;
        }
        features.push({
          type: 'Feature',
          geometry: f.geometry,
          properties: {
            ...f.properties,
            layer_label: metaLabel,
          },
        });
      }
    }
    return {
      type: 'FeatureCollection' as const,
      features,
    };
  }, [activeLayers, layerCache, selectedWard]);

  // Build 25-ward polygon GeoJSON with ramp coloring
  const { wardsGeoJson, wardRange } = useMemo(() => {
    if (!wardData || wardOverlay === 'none') {
      return {
        wardsGeoJson: { type: 'FeatureCollection' as const, features: [] as GeoJSON.Feature[] },
        wardRange: null as { min: number; max: number } | null,
      };
    }
    const metricKey = wardOverlay;
    const range = wardData.ranges?.[metricKey] ?? { min: 0, max: 1 };
    const span = range.max > range.min ? range.max - range.min : 1;
    const ramp = WARD_OVERLAY_META[metricKey].ramp;

    const features: GeoJSON.Feature[] = wardData.features.map((f) => {
      const val = Number(f.properties[metricKey] ?? 0);
      const t = (val - range.min) / span;
      const fill =
        t < 0.5
          ? interpolateHex(ramp[0], ramp[1], t * 2)
          : interpolateHex(ramp[1], ramp[2], (t - 0.5) * 2);
      const isSelected = selectedWard != null && f.properties.ward_number === selectedWard ? 1 : 0;
      return {
        ...f,
        properties: {
          ...f.properties,
          metric_val: val,
          fill_color: fill,
          is_selected: isSelected,
        },
      };
    });
    return {
      wardsGeoJson: { type: 'FeatureCollection' as const, features },
      wardRange: range,
    };
  }, [wardData, wardOverlay, selectedWard]);

  const focusGeoJson = useMemo(() => {
    if (!focusTarget) {
      return { type: 'FeatureCollection' as const, features: [] as GeoJSON.Feature[] };
    }
    return {
      type: 'FeatureCollection' as const,
      features: [
        {
          type: 'Feature' as const,
          geometry: { type: 'Point' as const, coordinates: [focusTarget.lon, focusTarget.lat] },
          properties: { title: focusTarget.label },
        },
      ],
    };
  }, [focusTarget]);

  // Mount MapLibre GL instance once per theme
  useEffect(() => {
    if (!isToronto || !containerRef.current) return;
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
        // Fallback to City of Toronto Topo
      } finally {
        window.clearTimeout(timer);
      }

      if (disposed || !containerRef.current) return;
      const map = new maplibregl.Map({
        container: containerRef.current,
        style,
        center: focusTarget ? [focusTarget.lon, focusTarget.lat] : [-79.3832, 43.706],
        zoom: focusTarget ? 14.2 : 11.0,
        attributionControl: false,
      });
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');

      map.on('load', () => {
        if (disposed) return;

        map.addSource('civic-map-wards', { type: 'geojson', data: wardsGeoJson });
        map.addLayer({
          id: 'civic-map-ward-fill',
          type: 'fill',
          source: 'civic-map-wards',
          paint: {
            'fill-color': ['get', 'fill_color'],
            'fill-opacity': [
              'case',
              ['==', ['get', 'is_selected'], 1],
              theme === 'dark' ? 0.56 : 0.48,
              theme === 'dark' ? 0.34 : 0.28,
            ],
          },
        });
        map.addLayer({
          id: 'civic-map-ward-line',
          type: 'line',
          source: 'civic-map-wards',
          paint: {
            'line-color': [
              'case',
              ['==', ['get', 'is_selected'], 1],
              '#22d3ee',
              theme === 'dark' ? 'rgba(148, 163, 184, 0.45)' : '#475569',
            ],
            'line-width': ['case', ['==', ['get', 'is_selected'], 1], 2.8, 1.0],
          },
        });

        map.addSource('civic-map-points', { type: 'geojson', data: pointsGeoJson });
        map.addLayer({
          id: 'civic-map-points-halo',
          type: 'circle',
          source: 'civic-map-points',
          paint: {
            'circle-radius': ['case', ['==', ['get', 'layer'], 'hospitals_er'], 13, 8],
            'circle-color': ['coalesce', ['get', 'color'], '#22d3ee'],
            'circle-opacity': theme === 'dark' ? 0.22 : 0.16,
          },
        });
        map.addLayer({
          id: 'civic-map-points-circle',
          type: 'circle',
          source: 'civic-map-points',
          paint: {
            'circle-radius': ['case', ['==', ['get', 'layer'], 'hospitals_er'], 7, 5],
            'circle-color': ['coalesce', ['get', 'color'], '#22d3ee'],
            'circle-stroke-color': theme === 'dark' ? '#020617' : '#ffffff',
            'circle-stroke-width': 1.5,
            'circle-opacity': 0.94,
          },
        });
        map.addLayer({
          id: 'civic-map-er-labels',
          type: 'symbol',
          source: 'civic-map-points',
          filter: ['==', ['get', 'layer'], 'hospitals_er'],
          layout: {
            'text-field': ['coalesce', ['get', 'badge'], ''],
            'text-size': 11,
            'text-offset': [0, 1.35],
            'text-anchor': 'top',
            'text-allow-overlap': false,
          },
          paint: {
            'text-color': theme === 'dark' ? '#f8fafc' : '#0f172a',
            'text-halo-color': theme === 'dark' ? '#020617' : '#ffffff',
            'text-halo-width': 1.6,
          },
        });

        map.addSource('civic-map-focus', { type: 'geojson', data: focusGeoJson });
        map.addLayer({
          id: 'civic-map-focus-ring',
          type: 'circle',
          source: 'civic-map-focus',
          paint: {
            'circle-radius': 18,
            'circle-color': '#22d3ee',
            'circle-opacity': 0.26,
            'circle-stroke-color': '#22d3ee',
            'circle-stroke-width': 2.2,
          },
        });
        map.addLayer({
          id: 'civic-map-focus-dot',
          type: 'circle',
          source: 'civic-map-focus',
          paint: {
            'circle-radius': 7,
            'circle-color': '#22d3ee',
            'circle-stroke-color': '#ffffff',
            'circle-stroke-width': 2,
          },
        });

        map.on('mouseenter', 'civic-map-points-circle', () => {
          map.getCanvas().style.cursor = 'pointer';
        });
        map.on('mouseleave', 'civic-map-points-circle', () => {
          map.getCanvas().style.cursor = '';
        });

        map.on('click', (e: maplibregl.MapMouseEvent) => {
          const pointHits = map.queryRenderedFeatures(e.point, {
            layers: ['civic-map-points-circle'],
          });
          if (pointHits.length > 0) {
            const hit = pointHits[0];
            const props = (hit.properties || {}) as Record<string, unknown>;
            const coords =
              hit.geometry.type === 'Point'
                ? (hit.geometry.coordinates as [number, number])
                : [e.lngLat.lng, e.lngLat.lat];
            const details: Array<{ label: string; value: string }> = [];
            if (props.pia_mean_hrs != null && props.pia_mean_hrs !== '') {
              details.push({ label: 'ER Doctor Wait', value: `${Number(props.pia_mean_hrs).toFixed(1)} hrs` });
            }
            if (props.admit_mean_hrs != null && props.admit_mean_hrs !== '') {
              details.push({ label: 'Admitted Stay', value: `${Number(props.admit_mean_hrs).toFixed(1)} hrs` });
            }
            if (props.score != null && props.score !== '') {
              details.push({ label: 'RentSafeTO Score', value: `${Number(props.score).toFixed(0)}%` });
            }
            if (props.units != null && props.units !== '') {
              details.push({ label: 'Units', value: Number(props.units).toLocaleString() });
            }
            if (props.spaces != null && props.spaces !== '') {
              details.push({ label: 'Licensed Spaces', value: Number(props.spaces).toLocaleString() });
            }
            if (props.cwelcc_flag === true || props.cwelcc_flag === 'true') {
              details.push({ label: 'Program', value: '$10/day CWELCC Enrolled' });
            }
            if (props.affordable_homes != null && props.affordable_homes !== '') {
              details.push({ label: 'Affordable Homes', value: Number(props.affordable_homes).toLocaleString() });
            }
            if (props.status) {
              details.push({ label: 'Status', value: String(props.status) });
            }
            if (props.board) {
              details.push({ label: 'School Board', value: String(props.board) });
            }
            if (props.workstations != null && props.workstations !== '') {
              details.push({ label: 'Workstations', value: Number(props.workstations).toLocaleString() });
            }

            setInspectedWard(null);
            setInspectedPoint({
              title: String(props.title || 'Civic Location'),
              layerLabel: String(props.layer_label || props.layer || 'Civic Feature'),
              layerKey: props.layer as CivicTwinLayerKey | undefined,
              color: String(props.color || '#22d3ee'),
              lon: Number(coords[0]),
              lat: Number(coords[1]),
              address: props.address ? String(props.address) : null,
              wardNumber: props.ward_number != null && props.ward_number !== '' ? Number(props.ward_number) : null,
              details,
            });
            return;
          }

          if (wardOverlayRef.current !== 'none') {
            const wardHits = map.queryRenderedFeatures(e.point, {
              layers: ['civic-map-ward-fill'],
            });
            if (wardHits.length > 0) {
              const props = (wardHits[0].properties || {}) as unknown as WardCivicOverlayFeatureProps;
              setInspectedPoint(null);
              setInspectedWard(props);
            }
          }
        });

        setMapReady(true);
      });

      mapRef.current = map;
    };

    mountMap();

    return () => {
      disposed = true;
      setMapReady(false);
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
      }
    };
  }, [isToronto, theme]);

  // Update GeoJSON sources smoothly without tearing down the map
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const ptsSrc = map.getSource('civic-map-points') as maplibregl.GeoJSONSource | undefined;
    if (ptsSrc) ptsSrc.setData(pointsGeoJson);
  }, [mapReady, pointsGeoJson]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const wardSrc = map.getSource('civic-map-wards') as maplibregl.GeoJSONSource | undefined;
    if (wardSrc) wardSrc.setData(wardsGeoJson);
  }, [mapReady, wardsGeoJson]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const focusSrc = map.getSource('civic-map-focus') as maplibregl.GeoJSONSource | undefined;
    if (focusSrc) focusSrc.setData(focusGeoJson);
    if (focusTarget) {
      map.flyTo({ center: [focusTarget.lon, focusTarget.lat], zoom: 14.8, duration: 800 });
    }
  }, [mapReady, focusGeoJson, focusTarget]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || focusTarget || selectedWard == null || !wardData) return;
    const feat = wardData.features.find((f) => f.properties.ward_number === selectedWard);
    if (feat?.properties?.centroid_lon != null && feat?.properties?.centroid_lat != null) {
      map.flyTo({
        center: [feat.properties.centroid_lon, feat.properties.centroid_lat],
        zoom: 12.2,
        duration: 700,
      });
    }
  }, [mapReady, selectedWard, wardData, focusTarget]);

  // Compute summary KPIs
  const erSummary = useMemo(() => {
    const features = layerCache.hospitals_er?.features ?? [];
    const ers = features.filter((f) => f.properties.is_er && f.properties.pia_mean_hrs != null);
    if (ers.length === 0) return { count: features.length, avgPia: null as number | null };
    const sum = ers.reduce((acc, f) => acc + Number(f.properties.pia_mean_hrs || 0), 0);
    return { count: ers.length, avgPia: Number((sum / ers.length).toFixed(2)) };
  }, [layerCache.hospitals_er]);

  const mapKpis: DashboardKpi[] = useMemo(() => {
    const overlayMeta = WARD_OVERLAY_META[wardOverlay];
    const civicBadge = {
      dataset_id: 'toronto_civic_layers',
      source: 'Toronto Open Data & Ontario Health',
      title: 'Civic GIS Point Layers',
      coverage: '25 Wards · Citywide',
    };
    return [
      {
        id: 'map-visible-points',
        pillar: 'map',
        label: 'Visible Civic Points',
        value: pointsGeoJson.features.length,
        display_value: pointsGeoJson.features.length.toLocaleString(),
        sublabel: selectedWard != null ? `Filtered where ward-tagged (W${selectedWard})` : 'Across active Toronto layers',
        provenance: civicBadge,
      },
      {
        id: 'map-active-layers',
        pillar: 'map',
        label: 'Active Map Layers',
        value: activeLayers.length,
        display_value: `${activeLayers.length} / ${LAYER_META.length}`,
        sublabel: 'Toggle civic feeds below',
        provenance: civicBadge,
      },
      {
        id: 'map-er-hospitals',
        pillar: 'map',
        label: 'ER Wait Reporting Sites',
        value: erSummary.avgPia ?? erSummary.count,
        display_value: erSummary.avgPia != null ? `${erSummary.avgPia.toFixed(1)} hrs avg` : `${erSummary.count} facilities`,
        sublabel: erSummary.avgPia != null ? `${erSummary.count} reporting ERs` : 'Enable Hospitals & ER Wait',
        provenance: {
          dataset_id: 'ontario_health_er',
          source: 'Ontario Health',
          title: 'Hospital ER Wait Times',
          coverage: 'Monthly Reporting',
        },
      },
      {
        id: 'map-ward-overlay',
        pillar: 'map',
        label: '25-Ward Metric Overlay',
        value: wardOverlay === 'none' ? 0 : 25,
        display_value: wardOverlay === 'none' ? 'Off' : '25 Wards',
        sublabel: overlayMeta.label,
        provenance: civicBadge,
      },
    ];
  }, [pointsGeoJson.features.length, activeLayers.length, erSummary, wardOverlay, selectedWard]);

  if (!isToronto) {
    if (hasWards) {
      return (
        <MunicipalCivicMapView
          meta={meta}
          theme={theme}
          jurisdictionId={jurisdictionId}
          activeJurisdictionName={activeJurisdictionName}
          selectedWard={selectedWard}
          onSelectWard={onSelectWard}
        />
      );
    }
    return (
      <section className="cd-card cd-coverage-card" data-testid="civic-map-non-toronto">
        <div className="cd-coverage-top">
          <div>
            <div className="cd-coverage-kicker">
              <Layers size={14} />
              <span>{activeJurisdictionName || 'Selected Municipality'}</span>
            </div>
            <h2 className="cd-coverage-title">Civic Map Layers Are Currently Live for Toronto</h2>
            <p className="cd-coverage-msg">
              All 6 municipal point layers (RentSafeTO, Hospitals &amp; ER Wait, Childcare, Schools,
              Public Libraries, and Affordable Housing) plus the 25-Ward overlay are wired to Toronto
              Open Data &amp; Ontario Health. Regional point feeds for{' '}
              {activeJurisdictionName || 'this municipality'} will populate here during Ontario &amp;
              Canada municipal expansion.
            </p>
          </div>
          {onSwitchToToronto && (
            <button type="button" className="cd-btn cd-btn-accent" onClick={onSwitchToToronto}>
              Switch back to Toronto Civic Map
            </button>
          )}
        </div>
      </section>
    );
  }

  return (
    <>
      <div className="cd-kpi-grid-4">
        {mapKpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="map" />
        ))}
      </div>

      {fetchError && <div className="cd-error-banner">{fetchError}</div>}

      <section className="cd-card cd-civic-map-card" data-testid="civic-map-controls">
        <div className="cd-civic-map-toolbar">
          <div className="cd-civic-map-pills" role="group" aria-label="Civic map layers">
            {LAYER_META.map((layer) => {
              const active = activeLayers.includes(layer.key);
              const count = layerCache[layer.key]?.returned;
              return (
                <button
                  key={layer.key}
                  type="button"
                  data-testid={`civic-layer-pill-${layer.key}`}
                  className={`cd-layer-pill${active ? ' active' : ''}`}
                  onClick={() => toggleLayer(layer.key)}
                  title={layer.description}
                >
                  <span className="cd-layer-dot" style={{ background: layer.color }} />
                  <span>{layer.label}</span>
                  {count != null && <span className="cd-layer-count">{count.toLocaleString()}</span>}
                </button>
              );
            })}
          </div>

          <div className="cd-civic-map-right">
            <label className="cd-civic-overlay-select">
              <Layers size={13} />
              <span>Ward Overlay:</span>
              <select
                className="cd-select"
                data-testid="civic-map-ward-overlay"
                aria-label="25-Ward Metric Overlay"
                value={wardOverlay}
                onChange={(e) => setWardOverlay(e.target.value as WardOverlayMetricKey)}
              >
                {Object.entries(WARD_OVERLAY_META).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>

            {onInspectIn3D && (
              <button
                type="button"
                className="cd-btn cd-btn-accent cd-btn-sm"
                data-testid="civic-map-open-3d-btn"
                onClick={() =>
                  onInspectIn3D({
                    lon: inspectedPoint?.lon ?? focusTarget?.lon,
                    lat: inspectedPoint?.lat ?? focusTarget?.lat,
                    label: inspectedPoint?.title ?? focusTarget?.label,
                    ward: inspectedPoint?.wardNumber ?? selectedWard,
                    civicLayers: activeLayers,
                    wardOverlay,
                  })
                }
              >
                <Box size={13} /> Open in 3D Twin
              </button>
            )}
          </div>
        </div>

        {wardOverlay !== 'none' && wardRange && (
          <div className="cd-civic-map-legend">
            <span>{WARD_OVERLAY_META[wardOverlay].label}:</span>
            <strong>{wardRange.min.toLocaleString()}{WARD_OVERLAY_META[wardOverlay].unit}</strong>
            <span
              className="cd-civic-legend-bar"
              style={{
                background: `linear-gradient(90deg, ${WARD_OVERLAY_META[wardOverlay].ramp[0]}, ${WARD_OVERLAY_META[wardOverlay].ramp[1]}, ${WARD_OVERLAY_META[wardOverlay].ramp[2]})`,
              }}
            />
            <strong>{wardRange.max.toLocaleString()}{WARD_OVERLAY_META[wardOverlay].unit}</strong>
            <span className="cd-civic-map-hint">Click any ward polygon or map marker to inspect</span>
          </div>
        )}

        <div className="cd-civic-map-stage-wrap">
          <div ref={containerRef} className="cd-civic-map-canvas" data-testid="civic-map-canvas" />
          {loadingLayers && (
            <div className="cd-civic-map-loading">Loading civic GIS layer…</div>
          )}
        </div>

        {(inspectedPoint || inspectedWard) && (
          <div className="cd-civic-map-inspector" data-testid="civic-map-inspector">
            {inspectedPoint ? (
              <>
                <div className="cd-inspector-main">
                  <div className="cd-inspector-kicker">
                    <span className="cd-layer-dot" style={{ background: inspectedPoint.color }} />
                    <span>{inspectedPoint.layerLabel}</span>
                    {inspectedPoint.wardNumber != null && (
                      <span className="cd-badge info">Ward {inspectedPoint.wardNumber}</span>
                    )}
                  </div>
                  <h3 className="cd-inspector-title">{inspectedPoint.title}</h3>
                  {inspectedPoint.address && inspectedPoint.address !== inspectedPoint.title && (
                    <p className="cd-inspector-sub">
                      <MapPin size={12} /> {inspectedPoint.address}
                    </p>
                  )}
                  {inspectedPoint.details.length > 0 && (
                    <div className="cd-inspector-metrics">
                      {inspectedPoint.details.map((d) => (
                        <div key={d.label} className="cd-inspector-stat">
                          <span>{d.label}</span>
                          <strong>{d.value}</strong>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="cd-inspector-actions">
                  <button
                    type="button"
                    className="cd-btn cd-btn-accent cd-btn-sm"
                    data-testid="inspector-dossier-btn"
                    onClick={() => onOpenDossier(inspectedPoint.address || inspectedPoint.title)}
                  >
                    <FileSearch size={13} /> Open Address Dossier
                  </button>
                  {inspectedPoint.wardNumber != null && (
                    <button
                      type="button"
                      className="cd-btn cd-btn-sm"
                      onClick={() => onSelectWard(inspectedPoint.wardNumber ?? null)}
                    >
                      <Navigation size={13} /> Filter to Ward {inspectedPoint.wardNumber}
                    </button>
                  )}
                  {onInspectIn3D && (
                    <button
                      type="button"
                      className="cd-btn cd-btn-sm"
                      onClick={() =>
                        onInspectIn3D({
                          lon: inspectedPoint.lon,
                          lat: inspectedPoint.lat,
                          label: inspectedPoint.title,
                          ward: inspectedPoint.wardNumber ?? selectedWard,
                          civicLayers: inspectedPoint.layerKey
                            ? Array.from(new Set([...activeLayers, inspectedPoint.layerKey]))
                            : activeLayers,
                          wardOverlay,
                        })
                      }
                    >
                      <Box size={13} /> 3D Twin
                    </button>
                  )}
                  <button
                    type="button"
                    className="cd-btn cd-btn-sm"
                    aria-label="Close inspector"
                    onClick={() => {
                      setInspectedPoint(null);
                      onClearFocus?.();
                    }}
                  >
                    <X size={13} />
                  </button>
                </div>
              </>
            ) : inspectedWard ? (
              <>
                <div className="cd-inspector-main">
                  <div className="cd-inspector-kicker">
                    <Building2 size={13} style={{ color: 'var(--cd-accent)' }} />
                    <span>Toronto Ward Profile</span>
                  </div>
                  <h3 className="cd-inspector-title">
                    Ward {inspectedWard.ward_number}: {inspectedWard.ward_name}
                  </h3>
                  <div className="cd-inspector-metrics">
                    <div className="cd-inspector-stat">
                      <span>Crime Indicators</span>
                      <strong>{Number(inspectedWard.crime_total || 0).toLocaleString()}</strong>
                    </div>
                    <div className="cd-inspector-stat">
                      <span>RentSafeTO Avg</span>
                      <strong>{Number(inspectedWard.rentsafe_avg_score || 0).toFixed(1)}%</strong>
                    </div>
                    <div className="cd-inspector-stat">
                      <span>Green Space</span>
                      <strong>{Number(inspectedWard.parkland_pct || 0).toFixed(1)}%</strong>
                    </div>
                    <div className="cd-inspector-stat">
                      <span>311 Requests</span>
                      <strong>{Number(inspectedWard.requests_311 || 0).toLocaleString()}</strong>
                    </div>
                    <div className="cd-inspector-stat">
                      <span>Childcare Spaces</span>
                      <strong>{Number(inspectedWard.childcare_spaces || 0).toLocaleString()}</strong>
                    </div>
                    <div className="cd-inspector-stat">
                      <span>Serious Collisions</span>
                      <strong>{Number(inspectedWard.collisions || 0).toLocaleString()}</strong>
                    </div>
                  </div>
                </div>
                <div className="cd-inspector-actions">
                  <button
                    type="button"
                    className="cd-btn cd-btn-accent cd-btn-sm"
                    onClick={() => onSelectWard(inspectedWard.ward_number)}
                  >
                    Filter Dashboard to Ward {inspectedWard.ward_number}
                  </button>
                  <button
                    type="button"
                    className="cd-btn cd-btn-sm"
                    onClick={() => onOpenDossier(`Ward ${inspectedWard.ward_number}`)}
                  >
                    <ShieldCheck size={13} /> Open Report Card
                  </button>
                  <button
                    type="button"
                    className="cd-btn cd-btn-sm"
                    aria-label="Close ward inspector"
                    onClick={() => setInspectedWard(null)}
                  >
                    <X size={13} />
                  </button>
                </div>
              </>
            ) : null}
          </div>
        )}
      </section>
    </>
  );
}
