/**
 * Proprietary Commercial 2D Engineering Plan — Toronto Urban & Subsurface Intelligence
 * Commercial-safe MapLibre GL vector canvas supporting Rewind & Replay diffs,
 * BYON pipelines, and click-to-place 3D What-If tower footprints.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useRef, useState } from 'react';
import {
  Map as MapLibreMap,
  NavigationControl,
  type GeoJSONSource,
  type MapMouseEvent,
  type StyleSpecification,
  type VectorTileSource,
} from 'maplibre-gl';
import type { FeatureCollection, Geometry } from 'geojson';
import 'maplibre-gl/dist/maplibre-gl.css';
import {
  BASEMAP_OPTIONS,
  TORONTO_AERIAL_2025_TILES,
  TORONTO_TOPO_TILES,
  resolveInitial2DStyle,
} from './basemaps';
import {
  formatArea,
  formatDistance,
  measurePolygonMetrics,
  measurePolylineMeters,
} from './geoMeasure';
import { describeAppType, formatCurrencyCAD } from './humanize';
import type {
  AccessibilityResult,
  ActiveVehiclePoint,
  BasemapMode,
  BuildingsCollection,
  CascadeStepFrame,
  ChoroplethMetric,
  CivicApplicationsResponse,
  CivicEnergyResponse,
  CivicRoadRestrictionsResponse,
  CivicTwinLayerCollection,
  CivicTwinLayerKey,
  EnergyFacilitiesCollection,
  FlowPulsePoint,
  FlyToTarget,
  LiveTtcFeedResponse,
  MapBbox,
  PermitsCollection,
  PipelinesPayload,
  PlanningAppsCollection,
  ProposedMassingResult,
  RewindDiffResponse,
  RoadRestrictionsCollection,
  RoadsCollection,
  SelectedEntity,
  ShadowHousingResult,
  TrafficCamerasResponse,
  TwinTheme,
  WardCivicOverlayResponse,
  WardOverlayMetricKey,
  ZoningCollection,
} from './types';

interface WorldMap2DProps {
  buildings: BuildingsCollection | null;
  roads: RoadsCollection | null;
  pipelines: PipelinesPayload | null;
  permits: PermitsCollection | null;
  roadRestrictions: RoadRestrictionsCollection | CivicRoadRestrictionsResponse['features'] | null;
  zoning: ZoningCollection | null;
  planningApps: PlanningAppsCollection | CivicApplicationsResponse['features'] | null;
  energyFacilities: EnergyFacilitiesCollection | CivicEnergyResponse['features'] | null;
  rewindDiff: RewindDiffResponse | null;
  proposedMassing: ProposedMassingResult | null;
  shadowHousing: ShadowHousingResult | null;
  activeShadowHour: number;
  accessibilityResult: AccessibilityResult | null;
  activeCascadeFrame: CascadeStepFrame | null;
  dependentBuildingIds: string[];
  placementMode: boolean;
  pickModeLabel: string | null;
  matrixMode: boolean;
  activeVehicles: ActiveVehiclePoint[];
  flowPulses: FlowPulsePoint[];
  selectedSegmentId: string | null;
  selectedSitePoint?: { lon: number; lat: number } | null;
  disabledEdgeIds: number[];
  showBuildings?: boolean;
  basemapMode?: BasemapMode;
  onChangeBasemapMode?: (mode: BasemapMode) => void;
  showParcels?: boolean;
  showPlanningOverlays?: boolean;
  showCoaDecisions?: boolean;
  showGtaLayer?: boolean;
  selectedParcelGeometry?: Geometry | null;
  assembledGeometry?: Geometry | null;
  assemblyMode?: boolean;
  assembledParcelCount?: number;
  onToggleAssemblyMode?: () => void;
  showPermits: boolean;
  showRoadRestrictions: boolean;
  showZoning: boolean;
  showPlanningApps: boolean;
  appTileFilterQuery?: string;
  showCitywidePermits?: boolean;
  permitTileFilterQuery?: string;
  choroplethMetric?: ChoroplethMetric;
  showTrafficCameras?: boolean;
  trafficCameras?: TrafficCamerasResponse['features'] | null;
  showLiveTtc?: boolean;
  liveTtcVehicles?: LiveTtcFeedResponse['features'] | null;
  showEnergyFacilities: boolean;
  civicTwinLayers?: Partial<Record<CivicTwinLayerKey, CivicTwinLayerCollection>>;
  showRentSafe?: boolean;
  showHospitalsEr?: boolean;
  showChildcare?: boolean;
  showSchools?: boolean;
  showLibraries?: boolean;
  showAffordableHousing?: boolean;
  wardOverlayMetric?: WardOverlayMetricKey;
  wardOverlayData?: WardCivicOverlayResponse | null;
  twinTheme?: TwinTheme;
  showSubsurface: boolean;
  flyToTarget: FlyToTarget | null;
  onSelectEntity: (entity: SelectedEntity) => void;
  onPickCoordinate: (lon: number, lat: number) => void;
  onInspectCoordinate?: (lon: number, lat: number, featureId?: string | null) => void;
  onSelectNeighbourhood?: (areaCode: string) => void;
  onViewportChange?: (bbox: MapBbox, center?: { lon: number; lat: number }) => void;
}

const EMPTY_FC: FeatureCollection = { type: 'FeatureCollection', features: [] };

export function WorldMap2D({
  buildings,
  roads,
  pipelines,
  permits,
  roadRestrictions,
  zoning,
  planningApps,
  energyFacilities,
  rewindDiff,
  proposedMassing,
  shadowHousing,
  activeShadowHour,
  accessibilityResult,
  activeCascadeFrame,
  dependentBuildingIds,
  placementMode,
  pickModeLabel,
  matrixMode,
  activeVehicles,
  flowPulses,
  selectedSegmentId,
  selectedSitePoint,
  disabledEdgeIds,
  showBuildings = true,
  basemapMode = 'light',
  onChangeBasemapMode,
  showParcels = true,
  showPlanningOverlays = false,
  showCoaDecisions = false,
  showGtaLayer = false,
  selectedParcelGeometry = null,
  assembledGeometry = null,
  assemblyMode = false,
  assembledParcelCount = 0,
  onToggleAssemblyMode,
  showPermits,
  showRoadRestrictions,
  showZoning,
  showPlanningApps,
  appTileFilterQuery = '',
  showCitywidePermits = false,
  permitTileFilterQuery = '',
  choroplethMetric = 'none',
  showTrafficCameras = false,
  trafficCameras = null,
  showLiveTtc = false,
  liveTtcVehicles = null,
  showEnergyFacilities,
  civicTwinLayers,
  showRentSafe = false,
  showHospitalsEr = false,
  showChildcare = false,
  showSchools = false,
  showLibraries = false,
  showAffordableHousing = false,
  wardOverlayMetric = 'none',
  wardOverlayData = null,
  twinTheme = 'light',
  showSubsurface,
  flyToTarget,
  onSelectEntity,
  onPickCoordinate,
  onInspectCoordinate,
  onSelectNeighbourhood,
  onViewportChange,
}: WorldMap2DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [measureMode, setMeasureMode] = useState<'off' | 'distance' | 'area'>('off');
  const [measurePts, setMeasurePts] = useState<[number, number][]>([]);
  const [hoverInfo, setHoverInfo] = useState<{
    x: number;
    y: number;
    badge: string;
    title: string;
    detail: string;
  } | null>(null);

  const refs = useRef({
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    planningApps,
    energyFacilities,
    placementMode,
    measureMode,
    choroplethMetric,
    onSelectEntity,
    onPickCoordinate,
    onInspectCoordinate,
    onSelectNeighbourhood,
    onViewportChange,
  });
  refs.current = {
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    planningApps,
    energyFacilities,
    placementMode,
    measureMode,
    choroplethMetric,
    onSelectEntity,
    onPickCoordinate,
    onInspectCoordinate,
    onSelectNeighbourhood,
    onViewportChange,
  };

  useEffect(() => {
    if (!containerRef.current) return;
    let cancelled = false;
    let localMap: MapLibreMap | null = null;
    const customStyle = import.meta.env.VITE_COMMERCIAL_MAP_STYLE_URL?.trim();

    void (async () => {
      const initialStyle = await resolveInitial2DStyle(customStyle);
      if (cancelled || !containerRef.current) return;

      const map = new MapLibreMap({
        container: containerRef.current,
        style: initialStyle,
        center: [-79.3984, 43.7068],
        zoom: 14.2,
        attributionControl: false,
      });
      localMap = map;
      mapRef.current = map;

      map.addControl(new NavigationControl({ showCompass: true }), 'bottom-right');

      map.on('load', () => {
        if (cancelled) return;
        const origin = window.location.origin;
        const appQs = appTileFilterQuery ? `?${appTileFilterQuery}` : '';
        const permQs = permitTileFilterQuery ? `?${permitTileFilterQuery}` : '';

        map.addSource('cot-topo-src', {
          type: 'raster',
          tiles: [TORONTO_TOPO_TILES],
          tileSize: 256,
          minzoom: 10,
          maxzoom: 21,
          attribution: '© City of Toronto',
        });
        map.addSource('cot-aerial-src', {
          type: 'raster',
          tiles: [TORONTO_AERIAL_2025_TILES],
          tileSize: 256,
          minzoom: 10,
          maxzoom: 21,
          attribution: '© City of Toronto (2025 8cm Orthophoto)',
        });

        map.addSource('neighbourhoods-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/neighbourhoods/{z}/{x}/{y}.pbf`],
        minzoom: 9,
        maxzoom: 16,
      });
      map.addSource('zoning-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/zoning_areas/{z}/{x}/{y}.pbf`],
        minzoom: 11,
        maxzoom: 17,
      });
      map.addSource('buildings-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/buildings/{z}/{x}/{y}.pbf`],
        minzoom: 13,
        maxzoom: 18,
      });
      map.addSource('property-parcels-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/property_parcels/{z}/{x}/{y}.pbf`],
        minzoom: 15,
        maxzoom: 19,
      });
      map.addSource('planning-overlays-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/planning_overlays/{z}/{x}/{y}.pbf`],
        minzoom: 11,
        maxzoom: 17,
      });
      map.addSource('coa-decisions-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/coa_decisions/{z}/{x}/{y}.pbf`],
        minzoom: 12,
        maxzoom: 18,
      });
      map.addSource('gta-munis-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/gta_municipalities/{z}/{x}/{y}.pbf`],
        minzoom: 7,
        maxzoom: 15,
      });
      map.addSource('gta-apps-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/gta_applications/{z}/{x}/{y}.pbf`],
        minzoom: 9,
        maxzoom: 17,
      });
      map.addSource('permits-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/permits/{z}/{x}/{y}.pbf${permQs}`],
        minzoom: 12,
        maxzoom: 18,
      });
      map.addSource('planning-apps-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/planning_applications/{z}/{x}/{y}.pbf${appQs}`],
        minzoom: 10,
        maxzoom: 17,
      });
      map.addSource('energy-fac-vt', {
        type: 'vector',
        tiles: [`${origin}/v1/tiles/energy_facilities/{z}/{x}/{y}.pbf`],
        minzoom: 9,
        maxzoom: 17,
      });

      map.addSource('zones-200m', { type: 'geojson', data: EMPTY_FC });
      map.addSource('zones-pir', { type: 'geojson', data: EMPTY_FC });
      map.addSource('zoning-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('buildings-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('dependent-bldgs-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('rewind-diff-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('isochrone-scen-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('isochrone-base-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('shadow-sweep-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('shadow-hour-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('proposed-massing-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('civic-dest-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('access-origin-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('roads-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('roads-closed-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('cascade-spill-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('restrictions-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('permits-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('planning-apps-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('energy-fac-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('pipelines-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('valves-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('anomalies-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('live-flow-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('live-transit-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('traffic-cameras-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('live-ttc-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('civic-twin-layers-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('ward-civic-overlay-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('selected-parcel-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('assembled-parcel-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('selected-site-src', { type: 'geojson', data: EMPTY_FC });
      map.addSource('measure-src', { type: 'geojson', data: EMPTY_FC });

      map.addLayer({
        id: 'cot-topo-basemap',
        type: 'raster',
        source: 'cot-topo-src',
        layout: { visibility: basemapMode === 'toronto_topo' ? 'visible' : 'none' },
        paint: { 'raster-opacity': 0.96 },
      });
      map.addLayer({
        id: 'cot-aerial-basemap',
        type: 'raster',
        source: 'cot-aerial-src',
        layout: { visibility: basemapMode === 'aerial' ? 'visible' : 'none' },
        paint: { 'raster-opacity': 0.96 },
      });

      map.addLayer({
        id: 'nbhd-choro-fill',
        type: 'fill',
        source: 'neighbourhoods-vt',
        'source-layer': 'neighbourhoods',
        layout: { visibility: 'none' },
        paint: {
          'fill-color': '#93c5fd',
          'fill-opacity': 0.36,
        },
      });
      map.addLayer({
        id: 'nbhd-choro-line',
        type: 'line',
        source: 'neighbourhoods-vt',
        'source-layer': 'neighbourhoods',
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#1d4ed8',
          'line-width': 1.2,
          'line-opacity': 0.7,
        },
      });

      map.addLayer({
        id: 'ward-civic-overlay-fill',
        type: 'fill',
        source: 'ward-civic-overlay-src',
        paint: {
          'fill-color': ['coalesce', ['get', 'color'], '#0ea5e9'],
          'fill-opacity': 0.34,
        },
      });

      map.addLayer({
        id: 'ward-civic-overlay-line',
        type: 'line',
        source: 'ward-civic-overlay-src',
        paint: {
          'line-color': ['coalesce', ['get', 'color'], '#0ea5e9'],
          'line-width': 1.8,
          'line-opacity': 0.85,
        },
      });

      map.addLayer({
        id: 'planning-overlays-fill',
        type: 'fill',
        source: 'planning-overlays-vt',
        'source-layer': 'planning_overlays',
        layout: { visibility: 'none' },
        paint: {
          'fill-color': [
            'match',
            ['get', 'overlay_type'],
            'mtsa',
            '#7c3aed',
            'ravine',
            '#059669',
            'hcd',
            '#d97706',
            'secondary_plan',
            '#2563eb',
            'esa',
            '#0d9488',
            'sasp',
            '#db2777',
            '#64748b',
          ],
          'fill-opacity': 0.14,
        },
      });
      map.addLayer({
        id: 'planning-overlays-line',
        type: 'line',
        source: 'planning-overlays-vt',
        'source-layer': 'planning_overlays',
        layout: { visibility: 'none' },
        paint: {
          'line-color': [
            'match',
            ['get', 'overlay_type'],
            'mtsa',
            '#7c3aed',
            'ravine',
            '#059669',
            'hcd',
            '#d97706',
            'secondary_plan',
            '#2563eb',
            'esa',
            '#0d9488',
            'sasp',
            '#db2777',
            '#64748b',
          ],
          'line-width': 1.4,
          'line-opacity': 0.75,
        },
      });
      map.addLayer({
        id: 'property-parcels-line',
        type: 'line',
        source: 'property-parcels-vt',
        'source-layer': 'property_parcels',
        minzoom: 15,
        layout: { visibility: 'visible' },
        paint: {
          'line-color': '#64748b',
          'line-width': 0.85,
          'line-opacity': 0.45,
        },
      });
      map.addLayer({
        id: 'zoning-vt-fill',
        type: 'fill',
        source: 'zoning-vt',
        'source-layer': 'zoning_areas',
        layout: { visibility: 'none' },
        paint: { 'fill-color': '#0284c7', 'fill-opacity': 0.1 },
      });
      map.addLayer({
        id: 'zoning-vt-line',
        type: 'line',
        source: 'zoning-vt',
        'source-layer': 'zoning_areas',
        layout: { visibility: 'none' },
        paint: { 'line-color': '#0369a1', 'line-width': 1.1, 'line-opacity': 0.65 },
      });

      map.addLayer({
        id: 'buildings-vt-fill',
        type: 'fill',
        source: 'buildings-vt',
        'source-layer': 'buildings',
        layout: { visibility: 'visible' },
        paint: {
          'fill-color': ['case', ['boolean', ['get', 'four_plus'], false], '#94a3b8', '#cbd5e1'],
          'fill-opacity': 0.72,
          'fill-outline-color': '#64748b',
        },
      });

      map.addLayer({
        id: 'zoning-2d-fill',
        type: 'fill',
        source: 'zoning-src',
        paint: { 'fill-color': '#0284c7', 'fill-opacity': 0.1 },
      });
      map.addLayer({
        id: 'zoning-2d-line',
        type: 'line',
        source: 'zoning-src',
        paint: { 'line-color': '#0369a1', 'line-width': 1.2, 'line-opacity': 0.6 },
      });

      map.addLayer({
        id: 'zones-200m-fill',
        type: 'fill',
        source: 'zones-200m',
        paint: { 'fill-color': '#f59e0b', 'fill-opacity': 0.07 },
      });
      map.addLayer({
        id: 'zones-200m-line',
        type: 'line',
        source: 'zones-200m',
        paint: { 'line-color': '#f59e0b', 'line-width': 1.5, 'line-dasharray': [4, 3], 'line-opacity': 0.75 },
      });

      map.addLayer({
        id: 'zones-pir-fill',
        type: 'fill',
        source: 'zones-pir',
        paint: { 'fill-color': '#ef4444', 'fill-opacity': 0.18 },
      });
      map.addLayer({
        id: 'zones-pir-line',
        type: 'line',
        source: 'zones-pir',
        paint: { 'line-color': '#ef4444', 'line-width': 2 },
      });

      map.addLayer({
        id: 'buildings-2d',
        type: 'fill',
        source: 'buildings-src',
        paint: {
          'fill-color': [
            'case',
            ['boolean', ['get', 'in_pir'], false],
            '#ef4444',
            [
              'all',
              ['boolean', ['get', 'in_200m_corridor'], false],
              ['boolean', ['get', 'estimated_four_plus_storeys'], false],
            ],
            '#f59e0b',
            ['boolean', ['get', 'in_200m_corridor'], false],
            '#0284c7',
            ['boolean', ['get', 'estimated_four_plus_storeys'], false],
            '#334155',
            '#1e293b',
          ],
          'fill-opacity': 0.72,
          'fill-outline-color': '#64748b',
        },
      });

      map.addLayer({
        id: 'rewind-diff-2d',
        type: 'fill',
        source: 'rewind-diff-src',
        paint: {
          'fill-color': '#10b981',
          'fill-opacity': 0.92,
          'fill-outline-color': '#ecfdf5',
        },
      });

      map.addLayer({
        id: 'dependent-bldgs-2d',
        type: 'fill',
        source: 'dependent-bldgs-src',
        paint: {
          'fill-color': '#d946ef',
          'fill-opacity': 0.85,
          'fill-outline-color': '#fdf4ff',
        },
      });

      map.addLayer({
        id: 'roads-2d',
        type: 'line',
        source: 'roads-src',
        paint: {
          'line-color': '#64748b',
          'line-width': ['interpolate', ['linear'], ['zoom'], 13, 1.2, 16, 3.2],
          'line-opacity': 0.72,
        },
      });

      map.addLayer({
        id: 'roads-closed-2d',
        type: 'line',
        source: 'roads-closed-src',
        paint: {
          'line-color': '#ec4899',
          'line-width': 7,
        },
      });

      map.addLayer({
        id: 'cascade-spill-2d',
        type: 'line',
        source: 'cascade-spill-src',
        paint: {
          'line-color': [
            'match',
            ['get', 'severity'],
            'gridlock',
            '#dc2626',
            'congested',
            '#f97316',
            '#facc15',
          ],
          'line-width': [
            'match',
            ['get', 'severity'],
            'gridlock',
            7,
            'congested',
            5.5,
            3.5,
          ],
          'line-opacity': 0.94,
        },
      });

      map.addLayer({
        id: 'restrictions-line-2d',
        type: 'line',
        source: 'restrictions-src',
        filter: ['==', ['geometry-type'], 'LineString'],
        paint: {
          'line-color': ['case', ['==', ['get', 'max_impact'], 'High'], '#f97316', '#fbbf24'],
          'line-width': 4.5,
        },
      });

      map.addLayer({
        id: 'restrictions-pt-2d',
        type: 'circle',
        source: 'restrictions-src',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': 6,
          'circle-color': ['case', ['==', ['get', 'max_impact'], 'High'], '#f97316', '#fbbf24'],
          'circle-stroke-color': '#090d16',
          'circle-stroke-width': 1.5,
        },
      });

      map.addLayer({
        id: 'isochrone-scen-fill',
        type: 'fill',
        source: 'isochrone-scen-src',
        paint: {
          'fill-color': ['get', 'color'],
          'fill-opacity': ['get', 'opacity'],
        },
      });
      map.addLayer({
        id: 'isochrone-scen-line',
        type: 'line',
        source: 'isochrone-scen-src',
        paint: {
          'line-color': ['get', 'color'],
          'line-width': 2,
          'line-opacity': 0.9,
        },
      });
      map.addLayer({
        id: 'isochrone-base-line',
        type: 'line',
        source: 'isochrone-base-src',
        paint: {
          'line-color': '#f8fafc',
          'line-width': 1.5,
          'line-dasharray': [4, 3],
          'line-opacity': 0.72,
        },
      });

      map.addLayer({
        id: 'shadow-sweep-fill',
        type: 'fill',
        source: 'shadow-sweep-src',
        paint: { 'fill-color': '#6366f1', 'fill-opacity': 0.14 },
      });
      map.addLayer({
        id: 'shadow-sweep-line',
        type: 'line',
        source: 'shadow-sweep-src',
        paint: { 'line-color': '#818cf8', 'line-width': 1.5, 'line-opacity': 0.78 },
      });
      map.addLayer({
        id: 'shadow-hour-fill',
        type: 'fill',
        source: 'shadow-hour-src',
        paint: { 'fill-color': '#1e1b4b', 'fill-opacity': 0.56 },
      });
      map.addLayer({
        id: 'shadow-hour-line',
        type: 'line',
        source: 'shadow-hour-src',
        paint: { 'line-color': '#a5b4fc', 'line-width': 2 },
      });

      map.addLayer({
        id: 'proposed-massing-fill',
        type: 'fill',
        source: 'proposed-massing-src',
        paint: {
          'fill-color': '#a855f7',
          'fill-opacity': 0.8,
        },
      });

      map.addLayer({
        id: 'proposed-massing-line',
        type: 'line',
        source: 'proposed-massing-src',
        paint: {
          'line-color': '#ffffff',
          'line-width': 2,
          'line-dasharray': [2, 2],
        },
      });

      map.addLayer({
        id: 'permits-2d',
        type: 'circle',
        source: 'permits-src',
        paint: {
          'circle-radius': ['case', ['boolean', ['get', 'within_30m_critical'], false], 5.5, 3.5],
          'circle-color': ['case', ['boolean', ['get', 'within_30m_critical'], false], '#fb7185', '#a855f7'],
          'circle-stroke-color': '#090d16',
          'circle-stroke-width': 1,
          'circle-opacity': 0.88,
        },
      });

      map.addLayer({
        id: 'planning-apps-2d',
        type: 'circle',
        source: 'planning-apps-src',
        paint: {
          'circle-radius': 6,
          'circle-color': [
            'match',
            ['get', 'status'],
            ['Under Review', 'Application Received'],
            '#2563eb',
            ['OMB Appeal', 'Appeal Received'],
            '#d97706',
            ['Council Approved', 'NOAC Issued', 'OMB Approved', 'Final Approval Completed', 'Draft Plan Approved'],
            '#059669',
            '#64748b',
          ],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.6,
        },
      });

      map.addLayer({
        id: 'energy-fac-2d',
        type: 'circle',
        source: 'energy-fac-src',
        paint: {
          'circle-radius': 6,
          'circle-color': '#059669',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.6,
        },
      });

      map.addLayer({
        id: 'planning-apps-vt-pt',
        type: 'circle',
        source: 'planning-apps-vt',
        'source-layer': 'planning_applications',
        layout: { visibility: 'visible' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10, 3.2, 14, 5.5],
          'circle-color': [
            'match',
            ['get', 'status'],
            ['Under Review', 'Application Received'],
            '#2563eb',
            ['OMB Appeal', 'Appeal Received'],
            '#d97706',
            ['Council Approved', 'NOAC Issued', 'OMB Approved', 'Final Approval Completed', 'Draft Plan Approved'],
            '#059669',
            '#64748b',
          ],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.2,
        },
      });

      map.addLayer({
        id: 'energy-fac-vt-pt',
        type: 'circle',
        source: 'energy-fac-vt',
        'source-layer': 'energy_facilities',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': 5.8,
          'circle-color': '#059669',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      });

      map.addLayer({
        id: 'permits-vt-pt',
        type: 'circle',
        source: 'permits-vt',
        'source-layer': 'permits',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 12, 3.0, 15, 5.2],
          'circle-color': ['case', ['boolean', ['get', 'ground_disturbance_flag'], false], '#dc2626', '#d97706'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.0,
          'circle-opacity': 0.88,
        },
      });

      map.addLayer({
        id: 'coa-decisions-pt',
        type: 'circle',
        source: 'coa-decisions-vt',
        'source-layer': 'coa_decisions',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 12, 3.5, 16, 6.0],
          'circle-color': [
            'match',
            ['get', 'outcome_bucket'],
            'approved',
            '#10b981',
            'refused',
            '#ef4444',
            '#f59e0b',
          ],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.1,
          'circle-opacity': 0.9,
        },
      });

      map.addLayer({
        id: 'gta-munis-line',
        type: 'line',
        source: 'gta-munis-vt',
        'source-layer': 'gta_municipalities',
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#0f766e',
          'line-width': ['interpolate', ['linear'], ['zoom'], 7, 1.2, 12, 2.2],
          'line-dasharray': [4, 2],
          'line-opacity': 0.72,
        },
      });

      map.addLayer({
        id: 'gta-apps-pt',
        type: 'circle',
        source: 'gta-apps-vt',
        'source-layer': 'gta_applications',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 3.5, 14, 6.5],
          'circle-color': '#0d9488',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.2,
          'circle-opacity': 0.88,
        },
      });

      map.addLayer({
        id: 'pipelines-2d',
        type: 'line',
        source: 'pipelines-src',
        paint: {
          'line-color': ['case', ['boolean', ['get', 'is_selected'], false], '#22d3ee', '#0ea5e9'],
          'line-width': ['case', ['boolean', ['get', 'is_selected'], false], 6, 3.5],
        },
      });

      map.addLayer({
        id: 'valves-2d',
        type: 'circle',
        source: 'valves-src',
        paint: {
          'circle-radius': 4.5,
          'circle-color': '#fde047',
          'circle-stroke-color': '#0f172a',
          'circle-stroke-width': 1.5,
        },
      });

      map.addLayer({
        id: 'anomalies-2d',
        type: 'circle',
        source: 'anomalies-src',
        paint: {
          'circle-radius': ['case', ['boolean', ['get', 'requires_integrity_dig'], false], 8, 6],
          'circle-color': ['case', ['boolean', ['get', 'requires_integrity_dig'], false], '#ef4444', '#f59e0b'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 2,
        },
      });

      map.addLayer({
        id: 'live-flow-2d',
        type: 'circle',
        source: 'live-flow-src',
        paint: {
          'circle-radius': 4.5,
          'circle-color': ['case', ['boolean', ['get', 'halted'], false], '#ef4444', '#34d399'],
          'circle-stroke-color': '#02060c',
          'circle-stroke-width': 1,
        },
      });

      map.addLayer({
        id: 'live-transit-2d',
        type: 'circle',
        source: 'live-transit-src',
        paint: {
          'circle-radius': ['case', ['==', ['get', 'mode'], 'subway'], 6.5, 4.8],
          'circle-color': ['case', ['==', ['get', 'mode'], 'subway'], '#facc15', '#22d3ee'],
          'circle-stroke-color': '#02060c',
          'circle-stroke-width': 1.2,
        },
      });

      map.addLayer({
        id: 'traffic-cameras-pt',
        type: 'circle',
        source: 'traffic-cameras-src',
        paint: {
          'circle-radius': 6.5,
          'circle-color': '#7c3aed',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.8,
        },
      });

      map.addLayer({
        id: 'live-ttc-pt',
        type: 'circle',
        source: 'live-ttc-src',
        paint: {
          'circle-radius': 5.2,
          'circle-color': '#e11d48',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.4,
        },
      });

      map.addLayer({
        id: 'civic-twin-layers-pt',
        type: 'circle',
        source: 'civic-twin-layers-src',
        paint: {
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            10,
            ['case', ['==', ['get', 'layer'], 'hospitals_er'], 6, 3.2],
            14,
            ['case', ['==', ['get', 'layer'], 'hospitals_er'], 8.5, 5.2],
            17,
            ['case', ['==', ['get', 'layer'], 'hospitals_er'], 10.5, 7],
          ],
          'circle-color': ['coalesce', ['get', 'color'], '#0ea5e9'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': ['case', ['==', ['get', 'layer'], 'hospitals_er'], 2, 1.2],
          'circle-opacity': 0.92,
        },
      });

      map.addLayer({
        id: 'civic-twin-er-labels',
        type: 'symbol',
        source: 'civic-twin-layers-src',
        filter: ['==', ['get', 'layer'], 'hospitals_er'],
        layout: {
          'text-field': ['coalesce', ['get', 'badge'], 'Hospital'],
          'text-size': 11,
          'text-font': ['Open Sans Bold', 'Arial Unicode MS Bold'],
          'text-offset': [0, -1.45],
          'text-anchor': 'bottom',
          'text-allow-overlap': false,
        },
        paint: {
          'text-color': '#0f172a',
          'text-halo-color': '#ffffff',
          'text-halo-width': 1.8,
        },
      });

      map.addLayer({
        id: 'civic-dest-pt',
        type: 'circle',
        source: 'civic-dest-src',
        paint: {
          'circle-radius': 6,
          'circle-color': ['get', 'color'],
          'circle-stroke-color': '#090d16',
          'circle-stroke-width': 1.5,
        },
      });

      map.addLayer({
        id: 'access-origin-pt',
        type: 'circle',
        source: 'access-origin-src',
        paint: {
          'circle-radius': 8,
          'circle-color': '#0284c7',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 2.2,
        },
      });

      map.addLayer({
        id: 'selected-parcel-fill',
        type: 'fill',
        source: 'selected-parcel-src',
        paint: {
          'fill-color': '#2563eb',
          'fill-opacity': 0.14,
        },
      });
      map.addLayer({
        id: 'selected-parcel-line',
        type: 'line',
        source: 'selected-parcel-src',
        paint: {
          'line-color': '#1d4ed8',
          'line-width': 2.5,
        },
      });
      map.addLayer({
        id: 'assembled-parcel-fill',
        type: 'fill',
        source: 'assembled-parcel-src',
        paint: {
          'fill-color': '#059669',
          'fill-opacity': 0.22,
        },
      });
      map.addLayer({
        id: 'assembled-parcel-line',
        type: 'line',
        source: 'assembled-parcel-src',
        paint: {
          'line-color': '#047857',
          'line-width': 3.0,
        },
      });
      map.addLayer({
        id: 'selected-site-pt',
        type: 'circle',
        source: 'selected-site-src',
        paint: {
          'circle-radius': 9,
          'circle-color': '#2563eb',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 2.5,
        },
      });

      map.addLayer({
        id: 'measure-fill',
        type: 'fill',
        source: 'measure-src',
        filter: ['==', ['geometry-type'], 'Polygon'],
        paint: { 'fill-color': '#0284c7', 'fill-opacity': 0.18 },
      });
      map.addLayer({
        id: 'measure-line',
        type: 'line',
        source: 'measure-src',
        paint: { 'line-color': '#0369a1', 'line-width': 2.5, 'line-dasharray': [2, 1.5] },
      });
      map.addLayer({
        id: 'measure-pts',
        type: 'circle',
        source: 'measure-src',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': 5,
          'circle-color': '#ffffff',
          'circle-stroke-color': '#0369a1',
          'circle-stroke-width': 2,
        },
      });

      const interactiveLayers = [
        'anomalies-2d',
        'pipelines-2d',
        'traffic-cameras-pt',
        'live-ttc-pt',
        'civic-twin-layers-pt',
        'planning-apps-vt-pt',
        'planning-apps-2d',
        'coa-decisions-pt',
        'gta-apps-pt',
        'permits-vt-pt',
        'energy-fac-vt-pt',
        'energy-fac-2d',
        'restrictions-line-2d',
        'restrictions-pt-2d',
        'permits-2d',
        'roads-2d',
        'buildings-2d',
        'buildings-vt-fill',
        'nbhd-choro-fill',
      ];

      map.on('click', (e: MapMouseEvent) => {
        const {
          buildings: bCol,
          roads: rCol,
          pipelines: pCol,
          permits: pmCol,
          roadRestrictions: rrCol,
          planningApps: paCol,
          energyFacilities: efCol,
          placementMode: isPlacing,
          measureMode: mMode,
          onSelectEntity: select,
          onPickCoordinate: pickCoord,
          onInspectCoordinate: inspectCoord,
          onSelectNeighbourhood: selectNbhd,
        } = refs.current;

        const lng = Number(e.lngLat.lng.toFixed(6));
        const lat = Number(e.lngLat.lat.toFixed(6));

        if (mMode !== 'off') {
          setMeasurePts((prev) => [...prev, [lng, lat]]);
          return;
        }

        if (isPlacing) {
          pickCoord(lng, lat);
          return;
        }

        const hits = map.queryRenderedFeatures(e.point, { layers: interactiveLayers });
        if (!hits.length) {
          inspectCoord?.(lng, lat, null);
          return;
        }
        const top = hits[0];

        if (top.layer.id === 'anomalies-2d') {
          const aid = String(top.properties?.anomaly_id);
          const found = pCol?.anomalies.find((a) => a.anomaly_id === aid);
          if (found) select({ kind: 'anomaly', data: found });
        } else if (top.layer.id === 'pipelines-2d') {
          const sid = String(top.properties?.segment_id);
          const found = pCol?.features.find((f) => f.properties.segment_id === sid);
          if (found) select({ kind: 'pipeline', data: found.properties });
        } else if (
          top.layer.id === 'traffic-cameras-pt' ||
          top.layer.id === 'live-ttc-pt' ||
          top.layer.id === 'civic-twin-layers-pt'
        ) {
          const tLon = Number(top.properties?.lon ?? lng);
          const tLat = Number(top.properties?.lat ?? lat);
          inspectCoord?.(tLon, tLat, null);
        } else if (top.layer.id === 'planning-apps-vt-pt' || top.layer.id === 'planning-apps-2d') {
          const paid = String(top.properties?.application_id);
          const found = paCol?.features.find((f) => f.properties.application_id === paid);
          if (found) {
            select({ kind: 'planning_app', data: found.properties });
            const pt = found.geometry.coordinates;
            inspectCoord?.(pt[0], pt[1], null);
          } else {
            const pLon = Number(top.properties?.lon ?? lng);
            const pLat = Number(top.properties?.lat ?? lat);
            select({
              kind: 'planning_app',
              data: {
                application_id: paid,
                application_num: String(top.properties?.application_num ?? ''),
                application_type: (top.properties?.application_type as string) || null,
                status: (top.properties?.status as string) || null,
                address: (top.properties?.address as string) || null,
                ward_name: (top.properties?.ward_name as string) || null,
                date_submitted: (top.properties?.date_submitted as string) || null,
                description: null,
                application_url: null,
              },
            });
            inspectCoord?.(pLon, pLat, null);
          }
        } else if (top.layer.id === 'permits-vt-pt' || top.layer.id === 'coa-decisions-pt' || top.layer.id === 'gta-apps-pt') {
          const pLon = Number(top.properties?.lon ?? lng);
          const pLat = Number(top.properties?.lat ?? lat);
          inspectCoord?.(pLon, pLat, null);
        } else if (top.layer.id === 'energy-fac-vt-pt' || top.layer.id === 'energy-fac-2d') {
          const efid = String(top.properties?.facility_id);
          const found = efCol?.features.find((f) => f.properties.facility_id === efid);
          if (found) {
            select({ kind: 'energy_facility', data: found.properties });
            const pt = found.geometry.coordinates;
            inspectCoord?.(pt[0], pt[1], null);
          } else {
            const fLon = Number(top.properties?.lon ?? lng);
            const fLat = Number(top.properties?.lat ?? lat);
            select({
              kind: 'energy_facility',
              data: {
                facility_id: efid,
                publisher_id: null,
                name: String(top.properties?.name ?? efid),
                address: (top.properties?.address as string) || null,
                property_type: (top.properties?.property_type as string) || null,
                region: 'Toronto',
              },
            });
            inspectCoord?.(fLon, fLat, null);
          }
        } else if (top.layer.id === 'restrictions-line-2d' || top.layer.id === 'restrictions-pt-2d') {
          const rid = String(top.properties?.id);
          const found = rrCol?.features.find((f) => f.properties.id === rid);
          if (found) select({ kind: 'restriction', data: found.properties as never });
        } else if (top.layer.id === 'permits-2d') {
          const pid = String(top.properties?.permit_id);
          const found = pmCol?.features.find((f) => f.properties.permit_id === pid);
          if (found) select({ kind: 'permit', data: found.properties });
        } else if (top.layer.id === 'roads-2d') {
          const eid = Number(top.properties?.edge_id);
          const found = rCol?.features.find((f) => f.properties.edge_id === eid);
          if (found) select({ kind: 'road', data: found.properties });
        } else if (top.layer.id === 'buildings-2d' || top.layer.id === 'buildings-vt-fill') {
          const fid = String(top.properties?.feature_id);
          const found = bCol?.features.find((f) => f.properties.feature_id === fid);
          if (found) select({ kind: 'building', data: found.properties });
          inspectCoord?.(lng, lat, fid);
        } else if (top.layer.id === 'nbhd-choro-fill') {
          const code = String(top.properties?.area_code ?? '');
          if (code) selectNbhd?.(code);
        }
      });

      const emitBounds = () => {
        const b = map.getBounds();
        const c = map.getCenter();
        refs.current.onViewportChange?.(
          {
            west: Number(b.getWest().toFixed(5)),
            south: Number(b.getSouth().toFixed(5)),
            east: Number(b.getEast().toFixed(5)),
            north: Number(b.getNorth().toFixed(5)),
          },
          { lon: Number(c.lng.toFixed(6)), lat: Number(c.lat.toFixed(6)) }
        );
      };
      let moveTimer: number | undefined;
      map.on('moveend', () => {
        if (moveTimer) window.clearTimeout(moveTimer);
        moveTimer = window.setTimeout(emitBounds, 220);
      });
      emitBounds();

      for (const lyr of interactiveLayers) {
        map.on('mouseenter', lyr, () => {
          map.getCanvas().style.cursor = refs.current.placementMode ? 'crosshair' : 'pointer';
        });
        map.on('mouseleave', lyr, () => {
          map.getCanvas().style.cursor = refs.current.placementMode ? 'crosshair' : '';
        });
      }

      map.on('mousemove', (e: MapMouseEvent) => {
        if (refs.current.measureMode !== 'off' || refs.current.placementMode) {
          setHoverInfo(null);
          return;
        }
        const hits = map.queryRenderedFeatures(e.point, { layers: interactiveLayers });
        if (!hits.length) {
          setHoverInfo(null);
          return;
        }
        const top = hits[0];
        const p = top.properties || {};
        let badge = 'Toronto Parcel';
        let title = 'Selected Feature';
        let detail = 'Click to open Site Report';

        if (top.layer.id === 'planning-apps-vt-pt' || top.layer.id === 'planning-apps-2d') {
          badge = String(p.status || 'Development Filing');
          title = String(p.address || p.application_num || 'Development Application');
          detail = `${describeAppType(p.application_type ? String(p.application_type) : null)} · Click to inspect`;
        } else if (top.layer.id === 'coa-decisions-pt') {
          badge = `CoA Variance · ${String(p.decision || 'Recorded')}`;
          title = String(p.address || p.reference_num || 'Committee of Adjustment');
          detail = `${String(p.reference_num || '')} · ${String(p.hearing_date || 'Recent')} · Click to inspect parcel`;
        } else if (top.layer.id === 'gta-apps-pt') {
          badge = `GTA · ${String(p.municipality_name || 'Region')}`;
          title = String(p.address || p.file_num || 'GTA Filing');
          detail = `${String(p.file_num || '')} · ${String(p.status || 'Recorded')} · Click to inspect`;
        } else if (top.layer.id === 'permits-vt-pt' || top.layer.id === 'permits-2d') {
          badge = p.ground_disturbance_flag ? 'Excavation / New Build Permit' : 'Building Permit';
          title = String(p.address || p.permit_num || 'Building Permit');
          const costVal = p.est_const_cost !== undefined && p.est_const_cost !== null ? Number(p.est_const_cost) : null;
          detail = `${String(p.permit_type || 'Permit')} · Est. ${formatCurrencyCAD(costVal)}`;
        } else if (top.layer.id === 'restrictions-line-2d' || top.layer.id === 'restrictions-pt-2d') {
          badge = `${String(p.max_impact || 'Active')} Impact Road Closure`;
          title = String(p.road || 'Toronto Street');
          detail = String(p.name || p.schedule || 'Active restriction · Click for details');
        } else if (top.layer.id === 'energy-fac-vt-pt' || top.layer.id === 'energy-fac-2d') {
          badge = String(p.property_type || 'Civic Facility');
          title = String(p.name || 'Municipal Facility');
          detail = String(p.address || 'City of Toronto facility · Click for details');
        } else if (top.layer.id === 'nbhd-choro-fill') {
          badge = `Neighbourhood #${String(p.area_code || '')}`;
          title = String(p.area_name || 'Toronto Neighbourhood');
          detail = `${Number(p.under_review_apps || 0)} under review · ${Number(p.active_permits || 0).toLocaleString()} permits · $${Number(p.est_const_cost_m || 0).toLocaleString()}M`;
        } else if (top.layer.id === 'buildings-vt-fill' || top.layer.id === 'buildings-2d') {
          const rawH = p.height_m ?? p.max_height_m;
          const hNum = rawH !== undefined && rawH !== null ? Number(rawH) : null;
          badge = 'Building Footprint';
          title = hNum && Number.isFinite(hNum) && hNum > 0
            ? `${hNum.toFixed(1)} m tall (~${Math.max(1, Math.round(hNum / 3.1))} floors)`
            : 'Existing Building';
          detail = 'Click to open full Zoning, Permit & Energy Report';
        } else if (top.layer.id === 'traffic-cameras-pt') {
          badge = `RESCU Camera #${String(p.number || '')}`;
          title = String(p.name || 'Toronto Traffic Camera');
          detail = 'Click to open intersection dossier & live JPEG snapshot';
        } else if (top.layer.id === 'live-ttc-pt') {
          badge = `Live TTC · Route ${String(p.route_id || '')}`;
          title = `Vehicle ${String(p.label || p.vehicle_id || '')} (${String(p.status || 'In Transit')})`;
          const spd = p.speed_kmh !== undefined && p.speed_kmh !== null ? `${Number(p.speed_kmh)} km/h` : 'Live GPS';
          detail = `${spd} · Real-time Bustime GTFS-RT`;
        } else if (top.layer.id === 'pipelines-2d' || top.layer.id === 'anomalies-2d') {
          badge = top.layer.id === 'anomalies-2d' ? 'Pipeline Inspection Anomaly' : 'Subsurface Pipeline';
          title = String(p.corridor_name || p.anomaly_id || p.segment_id || 'Utility Segment');
          detail = 'Click to view CSA Z662 corridor safety metrics';
        }

        const cw = containerRef.current?.clientWidth ?? 800;
        const ch = containerRef.current?.clientHeight ?? 600;
        const left = Math.min(e.point.x + 14, Math.max(12, cw - 295));
        const topPx = Math.min(e.point.y + 14, Math.max(12, ch - 110));
        setHoverInfo({ x: left, y: topPx, badge, title, detail });
      });

      map.on('mouseout', () => setHoverInfo(null));
      map.on('dragstart', () => setHoverInfo(null));

      setLoaded(true);
      });
    })();

    return () => {
      cancelled = true;
      setLoaded(false);
      if (localMap) {
        localMap.remove();
      }
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    mapRef.current.getCanvas().style.cursor = placementMode || measureMode !== 'off' ? 'crosshair' : '';
  }, [loaded, placementMode, measureMode]);

  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    const map = mapRef.current;
    const src = map.getSource('measure-src') as GeoJSONSource | undefined;
    if (!src) return;
    if (measureMode === 'off' || measurePts.length === 0) {
      src.setData(EMPTY_FC);
      return;
    }
    const features: FeatureCollection['features'] = measurePts.map((pt) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: pt },
      properties: {},
    }));
    if (measurePts.length >= 2) {
      features.push({
        type: 'Feature',
        geometry: {
          type: 'LineString',
          coordinates: measureMode === 'area' && measurePts.length >= 3 ? [...measurePts, measurePts[0]] : measurePts,
        },
        properties: {},
      });
    }
    if (measureMode === 'area' && measurePts.length >= 3) {
      features.push({
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [[...measurePts, measurePts[0]]] },
        properties: {},
      });
    }
    src.setData({ type: 'FeatureCollection', features });
  }, [loaded, measureMode, measurePts]);

  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    const map = mapRef.current;
    const src = map.getSource('planning-apps-vt') as VectorTileSource | undefined;
    if (src) {
      const qs = appTileFilterQuery ? `?${appTileFilterQuery}` : '';
      src.setTiles([`${window.location.origin}/v1/tiles/planning_applications/{z}/{x}/{y}.pbf${qs}`]);
    }
  }, [loaded, appTileFilterQuery]);

  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    const map = mapRef.current;
    const src = map.getSource('permits-vt') as VectorTileSource | undefined;
    if (src) {
      const qs = permitTileFilterQuery ? `?${permitTileFilterQuery}` : '';
      src.setTiles([`${window.location.origin}/v1/tiles/permits/{z}/{x}/{y}.pbf${qs}`]);
    }
  }, [loaded, permitTileFilterQuery]);

  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    const map = mapRef.current;

    const showChoro = choroplethMetric !== 'none';
    map.setLayoutProperty('nbhd-choro-fill', 'visibility', showChoro ? 'visible' : 'none');
    map.setLayoutProperty('nbhd-choro-line', 'visibility', showChoro ? 'visible' : 'none');
    if (showChoro) {
      const stops: Record<Exclude<ChoroplethMetric, 'none'>, [number, number, number, number]> = {
        under_review_apps: [5, 20, 45, 90],
        active_permits: [400, 1000, 2000, 4500],
        est_const_cost_m: [150, 600, 1500, 4000],
        high_impact_roads_count: [1, 3, 6, 12],
      };
      const [s1, s2, s3, s4] = stops[choroplethMetric];
      map.setPaintProperty('nbhd-choro-fill', 'fill-color', [
        'interpolate',
        ['linear'],
        ['coalesce', ['get', choroplethMetric], 0],
        0,
        '#eff6ff',
        s1,
        '#bfdbfe',
        s2,
        '#60a5fa',
        s3,
        '#2563eb',
        s4,
        '#1e3a8a',
      ]);
    }

    map.setLayoutProperty('cot-topo-basemap', 'visibility', basemapMode === 'toronto_topo' ? 'visible' : 'none');
    map.setLayoutProperty('cot-aerial-basemap', 'visibility', basemapMode === 'aerial' ? 'visible' : 'none');
    map.setPaintProperty('buildings-vt-fill', 'fill-opacity', basemapMode === 'aerial' ? 0.36 : 0.72);
    map.setPaintProperty('property-parcels-line', 'line-color', basemapMode === 'aerial' ? '#fde047' : '#64748b');
    map.setPaintProperty('property-parcels-line', 'line-opacity', basemapMode === 'aerial' ? 0.8 : 0.45);

    map.setLayoutProperty('zoning-vt-fill', 'visibility', showZoning ? 'visible' : 'none');
    map.setLayoutProperty('zoning-vt-line', 'visibility', showZoning ? 'visible' : 'none');
    map.setLayoutProperty('property-parcels-line', 'visibility', showParcels ? 'visible' : 'none');
    map.setLayoutProperty('planning-overlays-fill', 'visibility', showPlanningOverlays ? 'visible' : 'none');
    map.setLayoutProperty('planning-overlays-line', 'visibility', showPlanningOverlays ? 'visible' : 'none');
    map.setLayoutProperty('coa-decisions-pt', 'visibility', showCoaDecisions ? 'visible' : 'none');
    map.setLayoutProperty('gta-munis-line', 'visibility', showGtaLayer ? 'visible' : 'none');
    map.setLayoutProperty('gta-apps-pt', 'visibility', showGtaLayer ? 'visible' : 'none');
    map.setLayoutProperty('buildings-vt-fill', 'visibility', showBuildings && !showSubsurface ? 'visible' : 'none');
    map.setLayoutProperty('planning-apps-vt-pt', 'visibility', showPlanningApps ? 'visible' : 'none');
    map.setLayoutProperty('permits-vt-pt', 'visibility', showCitywidePermits ? 'visible' : 'none');
    map.setLayoutProperty('energy-fac-vt-pt', 'visibility', showEnergyFacilities ? 'visible' : 'none');

    (map.getSource('selected-parcel-src') as GeoJSONSource | undefined)?.setData(
      selectedParcelGeometry
        ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: selectedParcelGeometry, properties: {} }] }
        : EMPTY_FC
    );
    (map.getSource('assembled-parcel-src') as GeoJSONSource | undefined)?.setData(
      assembledGeometry
        ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: assembledGeometry, properties: {} }] }
        : EMPTY_FC
    );

    if (buildings && showBuildings && showSubsurface) {
      (map.getSource('buildings-src') as GeoJSONSource | undefined)?.setData(buildings);
      map.setPaintProperty('buildings-2d', 'fill-color', [
        'case',
        ['boolean', ['get', 'in_pir'], false],
        '#ef4444',
        [
          'all',
          ['boolean', ['get', 'in_200m_corridor'], false],
          ['boolean', ['get', 'estimated_four_plus_storeys'], false],
        ],
        '#f59e0b',
        ['boolean', ['get', 'in_200m_corridor'], false],
        '#0284c7',
        ['boolean', ['get', 'estimated_four_plus_storeys'], false],
        '#94a3b8',
        '#cbd5e1',
      ]);
      if (dependentBuildingIds.length > 0) {
        const depSet = new Set(dependentBuildingIds);
        (map.getSource('dependent-bldgs-src') as GeoJSONSource | undefined)?.setData({
          type: 'FeatureCollection',
          features: buildings.features.filter((f) => depSet.has(f.properties.feature_id)),
        });
      } else {
        (map.getSource('dependent-bldgs-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      }
    } else {
      (map.getSource('buildings-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('dependent-bldgs-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (rewindDiff) {
      (map.getSource('rewind-diff-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: rewindDiff.changed_features_4326,
      });
    } else {
      (map.getSource('rewind-diff-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (proposedMassing) {
      (map.getSource('proposed-massing-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [proposedMassing.proposed_feature_4326],
      });
    } else if (shadowHousing) {
      (map.getSource('proposed-massing-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [shadowHousing.proposed_feature_4326],
      });
    } else {
      (map.getSource('proposed-massing-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (shadowHousing) {
      (map.getSource('shadow-sweep-src') as GeoJSONSource | undefined)?.setData(
        shadowHousing.cumulative_sweep_feature_4326
          ? { type: 'FeatureCollection', features: [shadowHousing.cumulative_sweep_feature_4326] }
          : EMPTY_FC
      );
      const matchedFrame =
        shadowHousing.hourly_frames.find((f) => Math.abs(f.hour_local - activeShadowHour) < 0.05) ??
        shadowHousing.selected_frame;
      (map.getSource('shadow-hour-src') as GeoJSONSource | undefined)?.setData(
        matchedFrame?.shadow_feature_4326
          ? { type: 'FeatureCollection', features: [matchedFrame.shadow_feature_4326] }
          : EMPTY_FC
      );
    } else {
      (map.getSource('shadow-sweep-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('shadow-hour-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (accessibilityResult) {
      const bandColors =
        accessibilityResult.mode === 'ems_drive'
          ? ['#22c55e', '#f59e0b', '#dc2626']
          : accessibilityResult.mode === 'cycle'
            ? ['#38bdf8', '#0ea5e9', '#0369a1']
            : ['#34d399', '#10b981', '#047857'];

      const scenFeatures = [...accessibilityResult.bands]
        .map((b, i) => ({ b, i }))
        .reverse()
        .filter(({ b }) => b.scenario_geometry_4326 !== null)
        .map(({ b, i }) => ({
          ...b.scenario_geometry_4326!,
          properties: {
            ...(b.scenario_geometry_4326!.properties ?? {}),
            color: bandColors[i] ?? '#10b981',
            opacity: i === 0 ? 0.25 : i === 1 ? 0.16 : 0.11,
          },
        }));
      (map.getSource('isochrone-scen-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: scenFeatures,
      });

      const outerBase = accessibilityResult.bands[accessibilityResult.bands.length - 1]?.baseline_geometry_4326;
      (map.getSource('isochrone-base-src') as GeoJSONSource | undefined)?.setData(
        outerBase && (accessibilityResult.include_road_restrictions || accessibilityResult.disabled_edge_ids.length > 0)
          ? { type: 'FeatureCollection', features: [outerBase] }
          : EMPTY_FC
      );

      (map.getSource('civic-dest-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: accessibilityResult.civic_destinations.map((d) => ({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [d.lon, d.lat] },
          properties: {
            name: d.name,
            color: d.within_target_scenario
              ? '#10b981'
              : d.scenario_status === 'REACHABLE'
                ? '#f59e0b'
                : '#ef4444',
          },
        })),
      });

      (map.getSource('access-origin-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [
          {
            type: 'Feature',
            geometry: { type: 'Point', coordinates: [accessibilityResult.origin_lon, accessibilityResult.origin_lat] },
            properties: { label: accessibilityResult.origin_label },
          },
        ],
      });
    } else {
      (map.getSource('isochrone-scen-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('isochrone-base-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('civic-dest-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('access-origin-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (roads) {
      (map.getSource('roads-src') as GeoJSONSource | undefined)?.setData(roads);
      const disabledSet = new Set(disabledEdgeIds);
      const closedFc: FeatureCollection = {
        type: 'FeatureCollection',
        features: roads.features.filter((f) => disabledSet.has(f.properties.edge_id)),
      };
      (map.getSource('roads-closed-src') as GeoJSONSource | undefined)?.setData(closedFc);
    }

    if (permits && showPermits) {
      (map.getSource('permits-src') as GeoJSONSource | undefined)?.setData(permits);
    } else {
      (map.getSource('permits-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (roadRestrictions && showRoadRestrictions) {
      (map.getSource('restrictions-src') as GeoJSONSource | undefined)?.setData(roadRestrictions as FeatureCollection);
    } else {
      (map.getSource('restrictions-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (trafficCameras && showTrafficCameras) {
      (map.getSource('traffic-cameras-src') as GeoJSONSource | undefined)?.setData(trafficCameras as FeatureCollection);
    } else {
      (map.getSource('traffic-cameras-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (liveTtcVehicles && showLiveTtc) {
      (map.getSource('live-ttc-src') as GeoJSONSource | undefined)?.setData(liveTtcVehicles as FeatureCollection);
    } else {
      (map.getSource('live-ttc-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    const civicFeatures: FeatureCollection['features'] = [];
    const activeCivicPairs: Array<[boolean, CivicTwinLayerKey]> = [
      [showRentSafe, 'rentsafe'],
      [showHospitalsEr, 'hospitals_er'],
      [showChildcare, 'childcare'],
      [showSchools, 'schools'],
      [showLibraries, 'libraries'],
      [showAffordableHousing, 'affordable_housing'],
    ];
    for (const [enabled, key] of activeCivicPairs) {
      if (!enabled) continue;
      const fc = civicTwinLayers?.[key];
      if (fc?.features?.length) {
        for (const f of fc.features) {
          civicFeatures.push(f as FeatureCollection['features'][number]);
        }
      }
    }
    (map.getSource('civic-twin-layers-src') as GeoJSONSource | undefined)?.setData({
      type: 'FeatureCollection',
      features: civicFeatures,
    });

    if (wardOverlayMetric !== 'none' && wardOverlayData?.features?.length) {
      const rng = wardOverlayData.ranges?.[wardOverlayMetric] ?? { min: 0, max: 100 };
      const span = Math.max(1e-6, rng.max - rng.min);
      const isBad = wardOverlayMetric === 'crime_total' || wardOverlayMetric === 'collisions';
      const isGood = wardOverlayMetric === 'rentsafe_avg_score' || wardOverlayMetric === 'parkland_pct';
      const wardFc: FeatureCollection = {
        type: 'FeatureCollection',
        features: wardOverlayData.features.map((wf) => {
          const val = Number(wf.properties[wardOverlayMetric] ?? 0);
          const t = Math.max(0, Math.min(1, (val - rng.min) / span));
          const color = isBad
            ? (t >= 0.66 ? '#ef4444' : t >= 0.33 ? '#f59e0b' : '#10b981')
            : isGood
              ? (t >= 0.66 ? '#10b981' : t >= 0.33 ? '#f59e0b' : '#ef4444')
              : (t >= 0.66 ? '#a855f7' : t >= 0.33 ? '#6366f1' : '#0ea5e9');
          return {
            type: 'Feature',
            geometry: wf.geometry,
            properties: { ...wf.properties, color },
          };
        }),
      };
      (map.getSource('ward-civic-overlay-src') as GeoJSONSource | undefined)?.setData(wardFc);
    } else {
      (map.getSource('ward-civic-overlay-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (selectedSitePoint) {
      (map.getSource('selected-site-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [
          {
            type: 'Feature',
            geometry: { type: 'Point', coordinates: [selectedSitePoint.lon, selectedSitePoint.lat] },
            properties: {},
          },
        ],
      });
    } else {
      (map.getSource('selected-site-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    // Vector tiles render all citywide zoning polygons, planning applications & civic facilities at 60 FPS.
    (map.getSource('zoning-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    (map.getSource('planning-apps-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    (map.getSource('energy-fac-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);

    if (activeCascadeFrame) {
      (map.getSource('cascade-spill-src') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: activeCascadeFrame.spilled_edges.map((e) => ({
          type: 'Feature',
          geometry: e.geometry_4326,
          properties: { edge_id: e.edge_id, vc_ratio: e.vc_ratio, severity: e.severity },
        })),
      });
    } else {
      (map.getSource('cascade-spill-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }

    if (showSubsurface && pipelines) {
      const pipeFc: FeatureCollection = {
        type: 'FeatureCollection',
        features: pipelines.features.map((f) => ({
          type: 'Feature',
          geometry: f.geometry,
          properties: {
            ...f.properties,
            is_selected: f.properties.segment_id === selectedSegmentId,
          },
        })),
      };
      (map.getSource('pipelines-src') as GeoJSONSource | undefined)?.setData(pipeFc);

      const valvesFc: FeatureCollection = {
        type: 'FeatureCollection',
        features: pipelines.components.map((c) => ({
          type: 'Feature',
          geometry: c.geometry_4326,
          properties: { component_id: c.component_id, label: c.label },
        })),
      };
      (map.getSource('valves-src') as GeoJSONSource | undefined)?.setData(valvesFc);

      const anomsFc: FeatureCollection = {
        type: 'FeatureCollection',
        features: pipelines.anomalies.map((a) => ({
          type: 'Feature',
          geometry: a.geometry_4326,
          properties: {
            anomaly_id: a.anomaly_id,
            requires_integrity_dig: a.requires_integrity_dig,
          },
        })),
      };
      (map.getSource('anomalies-src') as GeoJSONSource | undefined)?.setData(anomsFc);

      const activeSeg = pipelines.features.find((f) => f.properties.segment_id === selectedSegmentId);
      if (activeSeg) {
        (map.getSource('zones-pir') as GeoJSONSource | undefined)?.setData({
          type: 'FeatureCollection',
          features: [{ type: 'Feature', properties: {}, geometry: activeSeg.zones.pir_buffer_4326 }],
        });
        (map.getSource('zones-200m') as GeoJSONSource | undefined)?.setData({
          type: 'FeatureCollection',
          features: [{ type: 'Feature', properties: {}, geometry: activeSeg.zones.corridor_200m_4326 }],
        });
      } else {
        (map.getSource('zones-pir') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
        (map.getSource('zones-200m') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      }
    } else {
      (map.getSource('pipelines-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('valves-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('anomalies-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('zones-pir') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('zones-200m') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
    }
  }, [
    loaded,
    buildings,
    rewindDiff,
    proposedMassing,
    shadowHousing,
    activeShadowHour,
    accessibilityResult,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    activeCascadeFrame,
    dependentBuildingIds,
    selectedSegmentId,
    selectedSitePoint,
    disabledEdgeIds,
    showBuildings,
    basemapMode,
    showParcels,
    showPlanningOverlays,
    showCoaDecisions,
    showGtaLayer,
    selectedParcelGeometry,
    assembledGeometry,
    showPermits,
    showRoadRestrictions,
    zoning,
    showZoning,
    planningApps,
    showPlanningApps,
    showCitywidePermits,
    choroplethMetric,
    energyFacilities,
    showEnergyFacilities,
    civicTwinLayers,
    showRentSafe,
    showHospitalsEr,
    showChildcare,
    showSchools,
    showLibraries,
    showAffordableHousing,
    wardOverlayMetric,
    wardOverlayData,
    showTrafficCameras,
    trafficCameras,
    showLiveTtc,
    liveTtcVehicles,
    showSubsurface,
  ]);

  useEffect(() => {
    if (!loaded || !mapRef.current || !flyToTarget) return;
    mapRef.current.flyTo({ center: [flyToTarget.lon, flyToTarget.lat], zoom: 16.4, duration: 900 });
  }, [loaded, flyToTarget]);

  // High-frequency live TTC transit & gas flow pulse updates
  useEffect(() => {
    if (!loaded || !mapRef.current) return;
    const map = mapRef.current;

    if (!matrixMode) {
      (map.getSource('live-transit-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      (map.getSource('live-flow-src') as GeoJSONSource | undefined)?.setData(EMPTY_FC);
      return;
    }

    (map.getSource('live-transit-src') as GeoJSONSource | undefined)?.setData({
      type: 'FeatureCollection',
      features: activeVehicles.map((v) => ({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [v.lon, v.lat] },
        properties: { trip_id: v.trip_id, route: v.route, mode: v.mode },
      })),
    });

    (map.getSource('live-flow-src') as GeoJSONSource | undefined)?.setData({
      type: 'FeatureCollection',
      features: showSubsurface
        ? flowPulses.map((p) => ({
            type: 'Feature',
            geometry: { type: 'Point', coordinates: [p.lon, p.lat] },
            properties: { segment_id: p.segment_id, halted: p.halted },
          }))
        : [],
    });
  }, [loaded, matrixMode, activeVehicles, flowPulses, showSubsurface]);

  const measureReadout =
    measureMode === 'distance' && measurePts.length >= 2
      ? `Distance: ${formatDistance(measurePolylineMeters(measurePts).total_m)}`
      : measureMode === 'area' && measurePts.length >= 3
        ? (() => {
            const m = measurePolygonMetrics(measurePts);
            return `Area: ${formatArea(m.area_m2)} · Perimeter ${formatDistance(m.perimeter_m)}`;
          })()
        : measureMode !== 'off'
          ? `Click points on map (${measurePts.length} set)`
          : null;

  return (
    <div className="viewport-card">
      <div className="viewport-overlay-bar">
        {(measureReadout || placementMode) && (
          <span className="viewport-label">
            {measureReadout || pickModeLabel || 'Click any site on the map'}
          </span>
        )}
        <div className="overlay-btn-row">
          {onChangeBasemapMode && (
            <div className="segmented-group" role="group" aria-label="Basemap style" data-testid="basemap-switcher">
              {BASEMAP_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  title={opt.title}
                  className={basemapMode === opt.id ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => onChangeBasemapMode(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
          <div className="segmented-group" role="group" aria-label="Metric measurement tool">
            <button
              type="button"
              className={measureMode === 'off' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => {
                setMeasureMode('off');
                setMeasurePts([]);
              }}
            >
              Inspect
            </button>
            <button
              type="button"
              className={measureMode === 'distance' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => {
                setMeasureMode('distance');
                setMeasurePts([]);
              }}
            >
              Distance
            </button>
            <button
              type="button"
              className={measureMode === 'area' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => {
                setMeasureMode('area');
                setMeasurePts([]);
              }}
            >
              Area
            </button>
          </div>
          {measureMode !== 'off' && measurePts.length > 0 && (
            <>
              <button
                type="button"
                className="mini-btn"
                onClick={() => setMeasurePts((pts) => pts.slice(0, -1))}
              >
                Undo
              </button>
              <button type="button" className="mini-btn" onClick={() => setMeasurePts([])}>
                Clear
              </button>
            </>
          )}
          <button
            type="button"
            className="mini-btn"
            onClick={() => mapRef.current?.flyTo({ center: [-79.3984, 43.7068], zoom: 14.4, duration: 800 })}
          >
            Recenter
          </button>
          {onToggleAssemblyMode && (
            <button
              type="button"
              data-testid="map-assemble-btn"
              className={assemblyMode ? 'mini-btn active' : 'mini-btn'}
              onClick={onToggleAssemblyMode}
              title="Click adjacent parcels on the map to merge lot area & zoning"
            >
              {assemblyMode ? `Assembling (${assembledParcelCount})` : 'Assemble'}
            </button>
          )}
        </div>
      </div>
      <div ref={containerRef} className={assemblyMode || placementMode ? 'viewport-canvas placing-cursor' : 'viewport-canvas'} />
      {hoverInfo && (
        <div className="map-hover-tooltip" style={{ left: hoverInfo.x, top: hoverInfo.y }}>
          <span className="map-hover-tooltip-badge">{hoverInfo.badge}</span>
          <strong className="map-hover-tooltip-title">{hoverInfo.title}</strong>
          <span className="map-hover-tooltip-detail">{hoverInfo.detail}</span>
        </div>
      )}
      {(showSubsurface ||
        Boolean(rewindDiff) ||
        Boolean(proposedMassing) ||
        Boolean(shadowHousing) ||
        Boolean(accessibilityResult) ||
        choroplethMetric !== 'none' ||
        matrixMode ||
        showZoning ||
        showPlanningOverlays ||
        showCoaDecisions ||
        showGtaLayer ||
        Boolean(assembledGeometry) ||
        showCitywidePermits) && (
        <div className="viewport-legend viewport-legend-2d">
          <span><i className="swatch swatch-selected" /> Selected Building</span>
          {showSubsurface && (
            <>
              <span><i className="swatch swatch-pipe" /> Buried Pipe</span>
              <span><i className="swatch swatch-pir" /> Danger Zone</span>
              <span><i className="swatch swatch-corridor" /> 200m Safety Zone</span>
            </>
          )}
          {rewindDiff && <span><i className="swatch swatch-added" /> Built Since 2018</span>}
          {(proposedMassing || shadowHousing) && <span><i className="swatch swatch-hypo" /> Proposed Tower</span>}
          {shadowHousing && <span><i className="swatch swatch-shadow" /> Shadow Sweep</span>}
          {accessibilityResult && <span><i className="swatch swatch-isochrone" /> Isochrone</span>}
          {(showPermits || showCitywidePermits) && <span><i className="swatch swatch-permit" /> Permits</span>}
          {choroplethMetric !== 'none' && <span><i className="swatch swatch-choro" /> Neighbourhood Metric</span>}
          {showRoadRestrictions && <span><i className="swatch swatch-restriction" /> Road Closures</span>}
          {showZoning && <span><i className="swatch swatch-zoning" /> Zoning</span>}
          {showPlanningApps && <span><i className="swatch swatch-planning" /> Dev Apps</span>}
          {showEnergyFacilities && <span><i className="swatch swatch-energy" /> Energy</span>}
          {showRentSafe && <span><i className="swatch swatch-rentsafe" /> RentSafeTO</span>}
          {showHospitalsEr && <span><i className="swatch swatch-hospital" /> Hospitals / ER</span>}
          {showChildcare && <span><i className="swatch swatch-childcare" /> Childcare</span>}
          {showSchools && <span><i className="swatch swatch-school" /> Schools</span>}
          {showLibraries && <span><i className="swatch swatch-library" /> Libraries</span>}
          {showAffordableHousing && <span><i className="swatch swatch-affordable" /> Affordable Housing</span>}
          {wardOverlayMetric !== 'none' && <span><i className="swatch swatch-ward-overlay" /> Ward Overlay</span>}
          {matrixMode && (
            <>
              <span><i className="swatch swatch-subway" /> Subway</span>
              <span><i className="swatch swatch-bus" /> Bus/LRT</span>
              {showSubsurface && <span><i className="swatch swatch-flow" /> Gas Flow</span>}
            </>
          )}
        </div>
      )}
    </div>
  );
}
