/**
 * Proprietary Commercial 3D Viewport — Toronto Urban & Subsurface Intelligence
 * 3-Mode 3D Visual Renderer:
 *   1. Photoreal 3D (Google Photorealistic 3D Tiles — visual context only, draped overlays)
 *   2. Sun & Shadows (Offline-safe OGL-Toronto 3D Massing + real-time solar lighting & shadows)
 *   3. Matrix Telemetry (Dark cybernetic subsurface X-Ray + thermal band view)
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useRef, useState } from 'react';
import type {
  Viewer,
  Primitive,
  CustomDataSource,
  PointPrimitiveCollection,
  Cesium3DTileset,
  ImageryLayer,
} from 'cesium';
import type { Geometry, Polygon, MultiPolygon } from 'geojson';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import {
  TORONTO_ELLIPSOID_GROUND_M,
  findBuildingAtLonLat,
  simSecondsToTorontoIsoDate,
} from './photorealHelpers';
import { BASEMAP_OPTIONS, TORONTO_AERIAL_2025_TILES, TORONTO_TOPO_TILES } from './basemaps';
import type {
  AccessibilityResult,
  ActiveVehiclePoint,
  BasemapMode,
  BuildingsCollection,
  CascadeStepFrame,
  CivicApplicationsResponse,
  CivicEnergyResponse,
  CivicRoadRestrictionsResponse,
  CivicTwinLayerCollection,
  CivicTwinLayerKey,
  EnergyFacilitiesCollection,
  FlowPulsePoint,
  FlyToTarget,
  MapBbox,
  PermitsCollection,
  PhotorealStatus,
  PipelinesPayload,
  PlanningAppsCollection,
  ProposedMassingResult,
  RenderMode3D,
  RewindDiffResponse,
  RoadRestrictionsCollection,
  RoadsCollection,
  SelectedEntity,
  ShadowHousingResult,
  TwinTheme,
  WardCivicOverlayResponse,
  WardOverlayMetricKey,
  ZoningCollection,
} from './types';

interface WorldScene3DProps {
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
  solarDateIso: string;
  solarUtcOffsetHours: number;
  accessibilityResult: AccessibilityResult | null;
  activeCascadeFrame: CascadeStepFrame | null;
  dependentBuildingIds: string[];
  placementMode: boolean;
  pickModeLabel: string | null;
  matrixMode: boolean;
  thermalBand: number;
  activeVehicles: ActiveVehiclePoint[];
  flowPulses: FlowPulsePoint[];
  selectedSegmentId: string | null;
  selectedSitePoint?: { lon: number; lat: number } | null;
  disabledEdgeIds: number[];
  subsurfaceXray: boolean;
  showBuildings?: boolean;
  showCitywide3DTiles?: boolean;
  showPermits: boolean;
  showRoadRestrictions: boolean;
  showZoning: boolean;
  showPlanningApps: boolean;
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
  selectedEntity: SelectedEntity | null;
  renderMode: RenderMode3D;
  basemapMode?: BasemapMode;
  simSeconds: number;
  googleApiKey: string;
  onSelectRenderMode: (mode: RenderMode3D) => void;
  onChangeBasemapMode?: (mode: BasemapMode) => void;
  onChangeSimSeconds?: (sec: number) => void;
  onSetSessionGoogleKey: (key: string) => void;
  onSelectEntity: (entity: SelectedEntity) => void;
  onPickCoordinate: (lon: number, lat: number) => void;
  onInspectCoordinate?: (lon: number, lat: number, featureId?: string | null) => void;
  onViewportChange?: (bbox: MapBbox) => void;
}

const HOME_CAMERA = {
  lon: -79.3985,
  lat: 43.6982,
  height: 780,
  headingDeg: 0,
  pitchDeg: -38,
};

const SKYLINE_CAMERA_PRESETS: Array<{
  id: string;
  label: string;
  lon: number;
  lat: number;
  height: number;
  headingDeg: number;
  pitchDeg: number;
}> = [
  { id: 'yonge-eglinton', label: 'Yonge & Eglinton', lon: -79.3984, lat: 43.7022, height: 460, headingDeg: 0, pitchDeg: -35 },
  { id: 'downtown-cn', label: 'Downtown & CN Tower', lon: -79.3871, lat: 43.6388, height: 520, headingDeg: 15, pitchDeg: -30 },
  { id: 'financial', label: 'Financial District / Union', lon: -79.3814, lat: 43.6435, height: 480, headingDeg: 340, pitchDeg: -34 },
  { id: 'hospital-row', label: 'Hospital Row & UofT', lon: -79.3895, lat: 43.6555, height: 460, headingDeg: 10, pitchDeg: -36 },
  { id: 'waterfront', label: 'Waterfront / Queens Quay', lon: -79.3804, lat: 43.6345, height: 440, headingDeg: 35, pitchDeg: -28 },
  { id: 'north-york', label: 'North York Centre', lon: -79.4134, lat: 43.7630, height: 520, headingDeg: 0, pitchDeg: -36 },
  { id: 'scarborough', label: 'Scarborough Town Centre', lon: -79.2578, lat: 43.7690, height: 540, headingDeg: 350, pitchDeg: -36 },
  { id: 'etobicoke', label: 'Etobicoke / Six Points', lon: -79.5348, lat: 43.6415, height: 520, headingDeg: 15, pitchDeg: -36 },
];

const WARD_OVERLAY_META: Record<
  Exclude<WardOverlayMetricKey, 'none'>,
  { label: string; suffix: string; ramp: 'higher_bad' | 'higher_good' | 'volume' }
> = {
  crime_total: { label: 'Major Crime', suffix: '', ramp: 'higher_bad' },
  collisions: { label: 'Serious Collisions', suffix: '', ramp: 'higher_bad' },
  rentsafe_avg_score: { label: 'RentSafeTO Score', suffix: '%', ramp: 'higher_good' },
  parkland_pct: { label: 'Green Space', suffix: '%', ramp: 'higher_good' },
  requests_311: { label: '311 Requests', suffix: '', ramp: 'volume' },
  childcare_spaces: { label: 'Childcare Spaces', suffix: '', ramp: 'volume' },
};

function wardOverlayHex(
  metric: Exclude<WardOverlayMetricKey, 'none'>,
  val: number,
  minV: number,
  maxV: number
): string {
  const span = Math.max(1e-6, maxV - minV);
  const t = Math.max(0, Math.min(1, (val - minV) / span));
  const ramp = WARD_OVERLAY_META[metric].ramp;
  if (ramp === 'higher_bad') {
    return t >= 0.66 ? '#ef4444' : t >= 0.33 ? '#f59e0b' : '#10b981';
  }
  if (ramp === 'higher_good') {
    return t >= 0.66 ? '#10b981' : t >= 0.33 ? '#f59e0b' : '#ef4444';
  }
  return t >= 0.66 ? '#a855f7' : t >= 0.33 ? '#6366f1' : '#0ea5e9';
}

function formatSolarClock(totalSeconds: number): string {
  const clamped = Math.max(0, Math.min(86340, Math.round(totalSeconds)));
  const hh = Math.floor(clamped / 3600);
  const mm = Math.floor((clamped % 3600) / 60);
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

function extractRings(geometry: Geometry): number[][][] {
  if (geometry.type === 'Polygon') {
    return [(geometry as Polygon).coordinates[0]];
  }
  if (geometry.type === 'MultiPolygon') {
    return (geometry as MultiPolygon).coordinates.map((poly) => poly[0]);
  }
  return [];
}

export function WorldScene3D({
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
  solarDateIso,
  solarUtcOffsetHours,
  accessibilityResult,
  activeCascadeFrame,
  dependentBuildingIds,
  placementMode,
  pickModeLabel,
  matrixMode,
  thermalBand,
  activeVehicles,
  flowPulses,
  selectedSegmentId,
  selectedSitePoint,
  disabledEdgeIds,
  subsurfaceXray,
  showBuildings = true,
  showCitywide3DTiles = true,
  showPermits,
  showRoadRestrictions,
  showZoning,
  showPlanningApps,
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
  selectedEntity,
  renderMode,
  basemapMode = 'light',
  simSeconds,
  googleApiKey,
  onSelectRenderMode,
  onChangeBasemapMode,
  onChangeSimSeconds,
  onSetSessionGoogleKey,
  onSelectEntity,
  onPickCoordinate,
  onInspectCoordinate,
  onViewportChange,
}: WorldScene3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const bldgPrimitiveRef = useRef<Primitive | null>(null);
  const cityTilesetRef = useRef<Cesium3DTileset | null>(null);
  const tilesetRef = useRef<Cesium3DTileset | null>(null);
  const daylightLayerRef = useRef<ImageryLayer | null>(null);
  const daylightBasemapRef = useRef<BasemapMode | null>(null);
  const overlayRef = useRef<CustomDataSource | null>(null);
  const livePointsRef = useRef<PointPrimitiveCollection | null>(null);
  const civicPointsRef = useRef<PointPrimitiveCollection | null>(null);
  const cesiumRef = useRef<typeof import('cesium') | null>(null);
  const prevPhotorealRef = useRef<boolean>(false);

  const [ready, setReady] = useState(false);
  const [photorealStatus, setPhotorealStatus] = useState<PhotorealStatus>('idle');
  const [photorealMessage, setPhotorealMessage] = useState<string>('');
  const [keyInputOpen, setKeyInputOpen] = useState(false);
  const [keyDraft, setKeyDraft] = useState('');
  const [guideOpen, setGuideOpen] = useState(false);
  const [legendCollapsed, setLegendCollapsed] = useState(true);
  const [activeSkylinePreset, setActiveSkylinePreset] = useState('yonge-eglinton');

  const isPhotorealActive =
    renderMode === 'photoreal' && (photorealStatus === 'loading' || photorealStatus === 'ready');

  const dataRefs = useRef({
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    planningApps,
    energyFacilities,
    placementMode,
    isPhotorealActive,
    onSelectEntity,
    onPickCoordinate,
    onInspectCoordinate,
    onViewportChange,
  });
  dataRefs.current = {
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    planningApps,
    energyFacilities,
    placementMode,
    isPhotorealActive,
    onSelectEntity,
    onPickCoordinate,
    onInspectCoordinate,
    onViewportChange,
  };

  // Initialize Cesium Viewer once
  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;

    void (async () => {
      const C = await import('cesium');
      if (disposed || !containerRef.current) return;

      const viewer = new C.Viewer(containerRef.current, {
        baseLayer: false,
        baseLayerPicker: false,
        geocoder: false,
        timeline: false,
        animation: false,
        homeButton: false,
        sceneModePicker: false,
        navigationHelpButton: false,
        fullscreenButton: false,
        selectionIndicator: false,
        infoBox: false,
        skyBox: false,
        skyAtmosphere: new C.SkyAtmosphere(),
        shadows: false,
        requestRenderMode: true,
        maximumRenderTimeChange: Infinity,
      });

      viewer.scene.backgroundColor = C.Color.fromCssColorString('#060b16');
      viewer.scene.globe.baseColor = C.Color.fromCssColorString('#0b1324');
      viewer.scene.globe.depthTestAgainstTerrain = false;
      viewer.scene.screenSpaceCameraController.enableCollisionDetection = false;

      viewer.camera.setView({
        destination: C.Cartesian3.fromDegrees(HOME_CAMERA.lon, HOME_CAMERA.lat, HOME_CAMERA.height),
        orientation: {
          heading: C.Math.toRadians(HOME_CAMERA.headingDeg),
          pitch: C.Math.toRadians(HOME_CAMERA.pitchDeg),
          roll: 0,
        },
      });

      cesiumRef.current = C;
      const ds = new C.CustomDataSource('world-overlays');
      await viewer.dataSources.add(ds);
      overlayRef.current = ds;

      const ptsCol = new C.PointPrimitiveCollection();
      viewer.scene.primitives.add(ptsCol);
      livePointsRef.current = ptsCol;

      const civicPtsCol = new C.PointPrimitiveCollection();
      viewer.scene.primitives.add(civicPtsCol);
      civicPointsRef.current = civicPtsCol;

      viewer.screenSpaceEventHandler.setInputAction((movement: { position: import('cesium').Cartesian2 }) => {
        const {
          buildings: bCol,
          roads: rCol,
          pipelines: pCol,
          permits: pmCol,
          roadRestrictions: rrCol,
          planningApps: paCol,
          energyFacilities: efCol,
          placementMode: isPlacing,
          isPhotorealActive: photorealOn,
          onSelectEntity: select,
          onPickCoordinate: pickCoord,
          onInspectCoordinate: inspectCoord,
        } = dataRefs.current;

        let clickLonLat: [number, number] | null = null;
        const pickedPos =
          photorealOn && viewer.scene.pickPositionSupported ? viewer.scene.pickPosition(movement.position) : undefined;
        const globeRay = viewer.camera.getPickRay(movement.position);
        const hitCart =
          pickedPos ??
          (globeRay ? viewer.scene.globe.pick(globeRay, viewer.scene) : undefined) ??
          viewer.camera.pickEllipsoid(movement.position, viewer.scene.globe.ellipsoid);
        if (hitCart) {
          const carto = C.Cartographic.fromCartesian(hitCart);
          clickLonLat = [
            Number(C.Math.toDegrees(carto.longitude).toFixed(6)),
            Number(C.Math.toDegrees(carto.latitude).toFixed(6)),
          ];
        }

        if (isPlacing && clickLonLat) {
          pickCoord(clickLonLat[0], clickLonLat[1]);
          return;
        }

        const picked = viewer.scene.pick(movement.position);
        if (picked && picked.id) {
          if (typeof picked.id === 'string' && picked.id.startsWith('bldg-pick:')) {
            const fid = picked.id.slice('bldg-pick:'.length);
            const found = bCol?.features.find((f) => f.properties.feature_id === fid);
            if (found) select({ kind: 'building', data: found.properties });
            if (clickLonLat) inspectCoord?.(clickLonLat[0], clickLonLat[1], fid);
            return;
          }

          const entId = typeof picked.id?.id === 'string' ? (picked.id.id as string) : '';
          if (entId.startsWith('bldg-ar:')) {
            const fid = entId.slice('bldg-ar:'.length).split(':')[0];
            const found = bCol?.features.find((f) => f.properties.feature_id === fid);
            if (found) select({ kind: 'building', data: found.properties });
            if (clickLonLat) inspectCoord?.(clickLonLat[0], clickLonLat[1], fid);
            return;
          }
          if (entId.startsWith('pipe:')) {
            const sid = entId.slice('pipe:'.length);
            const seg = pCol?.features.find((f) => f.properties.segment_id === sid);
            if (seg) select({ kind: 'pipeline', data: seg.properties });
            return;
          }
          if (entId.startsWith('anom:')) {
            const aid = entId.slice('anom:'.length);
            const anom = pCol?.anomalies.find((a) => a.anomaly_id === aid);
            if (anom) select({ kind: 'anomaly', data: anom });
            return;
          }
          if (entId.startsWith('road:')) {
            const eid = Number(entId.slice('road:'.length));
            const road = rCol?.features.find((f) => f.properties.edge_id === eid);
            if (road) select({ kind: 'road', data: road.properties });
            return;
          }
          if (entId.startsWith('permit:')) {
            const pid = entId.slice('permit:'.length);
            const perm = pmCol?.features.find((f) => f.properties.permit_id === pid);
            if (perm) select({ kind: 'permit', data: perm.properties });
            return;
          }
          if (entId.startsWith('restriction:')) {
            const rid = entId.slice('restriction:'.length);
            const rr = rrCol?.features.find((f) => f.properties.id === rid);
            if (rr) select({ kind: 'restriction', data: rr.properties as never });
            return;
          }
          if (entId.startsWith('planapp:')) {
            const aid = entId.slice('planapp:'.length);
            const app = paCol?.features.find((f) => f.properties.application_id === aid);
            if (app) {
              select({ kind: 'planning_app', data: app.properties });
              inspectCoord?.(app.geometry.coordinates[0], app.geometry.coordinates[1], null);
            }
            return;
          }
          if (entId.startsWith('energyfac:')) {
            const fid = entId.slice('energyfac:'.length);
            const fac = efCol?.features.find((f) => f.properties.facility_id === fid);
            if (fac) {
              select({ kind: 'energy_facility', data: fac.properties });
              inspectCoord?.(fac.geometry.coordinates[0], fac.geometry.coordinates[1], null);
            }
            return;
          }
        }

        // Fallback: click-to-inspect any ground parcel or Photoreal 3D tile building
        if (clickLonLat) {
          const found = findBuildingAtLonLat(bCol, clickLonLat[0], clickLonLat[1]);
          if (found) {
            select({ kind: 'building', data: found.properties });
          }
          inspectCoord?.(clickLonLat[0], clickLonLat[1], found?.properties.feature_id ?? null);
        }
      }, C.ScreenSpaceEventType.LEFT_CLICK);

      let camTimer: number | undefined;
      viewer.camera.moveEnd.addEventListener(() => {
        if (camTimer) window.clearTimeout(camTimer);
        camTimer = window.setTimeout(() => {
          if (viewer.isDestroyed()) return;
          const rect = viewer.camera.computeViewRectangle(viewer.scene.globe.ellipsoid);
          if (rect) {
            const w = C.Math.toDegrees(rect.west);
            const s = C.Math.toDegrees(rect.south);
            const e = C.Math.toDegrees(rect.east);
            const n = C.Math.toDegrees(rect.north);
            if (Math.abs(e - w) <= 0.12 && Math.abs(n - s) <= 0.09) {
              dataRefs.current.onViewportChange?.({
                west: Number(w.toFixed(5)),
                south: Number(s.toFixed(5)),
                east: Number(e.toFixed(5)),
                north: Number(n.toFixed(5)),
              });
              return;
            }
          }
          const carto = viewer.camera.positionCartographic;
          const cLon = C.Math.toDegrees(carto.longitude);
          const cLat = C.Math.toDegrees(carto.latitude);
          dataRefs.current.onViewportChange?.({
            west: Number((cLon - 0.012).toFixed(5)),
            south: Number((cLat - 0.008).toFixed(5)),
            east: Number((cLon + 0.012).toFixed(5)),
            north: Number((cLat + 0.008).toFixed(5)),
          });
        }, 260);
      });

      viewerRef.current = viewer;
      setReady(true);
      viewer.scene.requestRender();
    })();

    return () => {
      disposed = true;
      setReady(false);
      bldgPrimitiveRef.current = null;
      tilesetRef.current = null;
      daylightLayerRef.current = null;
      overlayRef.current = null;
      livePointsRef.current = null;
      civicPointsRef.current = null;
      cesiumRef.current = null;
      if (viewerRef.current && !viewerRef.current.isDestroyed()) {
        viewerRef.current.destroy();
      }
      viewerRef.current = null;
    };
  }, []);

  // Google Photorealistic 3D Tiles lifecycle
  useEffect(() => {
    if (!ready || !viewerRef.current) return;
    const viewer = viewerRef.current;

    if (renderMode !== 'photoreal') {
      if (tilesetRef.current && !viewer.isDestroyed()) {
        viewer.scene.primitives.remove(tilesetRef.current);
        tilesetRef.current = null;
        viewer.scene.requestRender();
      }
      setPhotorealStatus('idle');
      setPhotorealMessage('');
      return;
    }

    const trimmedKey = googleApiKey.trim();
    if (!trimmedKey) {
      if (tilesetRef.current && !viewer.isDestroyed()) {
        viewer.scene.primitives.remove(tilesetRef.current);
        tilesetRef.current = null;
      }
      setPhotorealStatus('missing_key');
      setPhotorealMessage(
        'No Google Maps API key detected. Enter a browser key with Map Tiles API enabled, or switch to offline Sun & Shadows.'
      );
      return;
    }

    let cancelled = false;
    let loadedTileset: Cesium3DTileset | null = null;
    setPhotorealStatus('loading');
    setPhotorealMessage('Streaming Google Photorealistic 3D Tiles…');

    const failTiles = (detail?: string) => {
      if (cancelled) return;
      if (loadedTileset && !viewer.isDestroyed()) {
        viewer.scene.primitives.remove(loadedTileset);
        if (tilesetRef.current === loadedTileset) {
          tilesetRef.current = null;
        }
      }
      setPhotorealStatus('error');
      setPhotorealMessage(
        detail ||
          'Google 3D Tiles blocked or failed. Ensure Map Tiles API is enabled and http://127.0.0.1:5180/* is allowed on your API key HTTP referrers.'
      );
    };

    const timeout = window.setTimeout(() => {
      failTiles();
    }, 25000);

    void (async () => {
      try {
        const C = await import('cesium');
        if (cancelled || viewer.isDestroyed()) return;

        const tileset = await C.createGooglePhotorealistic3DTileset(
          { key: trimmedKey, onlyUsingWithGoogleGeocoder: true },
          {
            showCreditsOnScreen: true,
            maximumScreenSpaceError: 8,
            cacheBytes: 268435456,
            maximumCacheOverflowBytes: 134217728,
            enableCollision: false,
          }
        );

        if (cancelled || viewer.isDestroyed()) {
          viewer.scene.primitives.remove(tileset);
          return;
        }

        loadedTileset = tileset;
        tilesetRef.current = tileset;

        let markedReady = false;
        tileset.tileVisible.addEventListener(() => {
          if (cancelled || markedReady) return;
          markedReady = true;
          window.clearTimeout(timeout);
          setPhotorealStatus('ready');
          setPhotorealMessage('Google Photorealistic 3D Tiles active · Visual context only');
          if (!viewer.isDestroyed()) viewer.scene.requestRender();
        });

        tileset.tileFailed.addEventListener(() => {
          window.clearTimeout(timeout);
          failTiles();
        });

        viewer.scene.primitives.add(tileset);
        viewer.scene.requestRender();
      } catch {
        window.clearTimeout(timeout);
        failTiles();
      }
    })();

    return () => {
      cancelled = true;
      window.clearTimeout(timeout);
      if (loadedTileset && !viewer.isDestroyed()) {
        viewer.scene.primitives.remove(loadedTileset);
        if (tilesetRef.current === loadedTileset) {
          tilesetRef.current = null;
        }
      }
    };
  }, [ready, renderMode, googleApiKey]);

  // Environment, solar clock lighting, shadows, and camera ellipsoid offset transition
  useEffect(() => {
    const C = cesiumRef.current;
    const viewer = viewerRef.current;
    if (!ready || !C || !viewer || viewer.isDestroyed()) return;

    viewer.clock.currentTime = C.JulianDate.fromIso8601(
      simSecondsToTorontoIsoDate(simSeconds, solarDateIso, solarUtcOffsetHours)
    );

    if (isPhotorealActive) {
      if (daylightLayerRef.current) {
        viewer.imageryLayers.remove(daylightLayerRef.current, true);
        daylightLayerRef.current = null;
        daylightBasemapRef.current = null;
      }
      viewer.scene.globe.show = false;
      viewer.shadows = false;
      viewer.scene.backgroundColor = C.Color.fromCssColorString('#0b1628');
      if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = true;
    } else if (renderMode === 'architectural' || renderMode === 'photoreal') {
      if (subsurfaceXray) {
        if (daylightLayerRef.current) {
          viewer.imageryLayers.remove(daylightLayerRef.current, true);
          daylightLayerRef.current = null;
          daylightBasemapRef.current = null;
        }
      } else if (!daylightLayerRef.current || daylightBasemapRef.current !== basemapMode) {
        if (daylightLayerRef.current) {
          viewer.imageryLayers.remove(daylightLayerRef.current, true);
          daylightLayerRef.current = null;
        }
        const isAerial = basemapMode === 'aerial';
        const provider = new C.UrlTemplateImageryProvider({
          url: isAerial ? TORONTO_AERIAL_2025_TILES : TORONTO_TOPO_TILES,
          maximumLevel: 20,
          credit: isAerial
            ? '© City of Toronto · 2025 8cm Aerial Orthophoto'
            : '© City of Toronto Official Topo Basemap',
        });
        daylightLayerRef.current = viewer.imageryLayers.addImageryProvider(provider);
        daylightBasemapRef.current = basemapMode;
      }
      viewer.scene.globe.show = true;
      viewer.scene.globe.baseColor = C.Color.fromCssColorString(
        subsurfaceXray || twinTheme === 'dark' ? '#070f20' : '#e2e8f0'
      );
      viewer.scene.globe.enableLighting = !daylightLayerRef.current;
      viewer.scene.backgroundColor = C.Color.fromCssColorString(
        subsurfaceXray || twinTheme === 'dark' ? '#030712' : '#dbeafe'
      );
      if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = true;
      viewer.shadows = !subsurfaceXray;
      viewer.shadowMap.softShadows = true;
      viewer.shadowMap.darkness = 0.36;
      viewer.terrainShadows = C.ShadowMode.ENABLED;
    } else {
      if (daylightLayerRef.current) {
        viewer.imageryLayers.remove(daylightLayerRef.current, true);
        daylightLayerRef.current = null;
        daylightBasemapRef.current = null;
      }
      viewer.scene.globe.show = true;
      viewer.scene.globe.baseColor = C.Color.fromCssColorString('#030b14');
      viewer.scene.globe.enableLighting = false;
      viewer.scene.backgroundColor = C.Color.fromCssColorString('#02060c');
      if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = false;
      viewer.shadows = false;
    }

    if (isPhotorealActive !== prevPhotorealRef.current) {
      prevPhotorealRef.current = isPhotorealActive;
      const carto = viewer.camera.positionCartographic;
      const delta = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : -TORONTO_ELLIPSOID_GROUND_M;
      const nextHeight = Math.max(isPhotorealActive ? 160 : 60, carto.height + delta);
      viewer.camera.setView({
        destination: C.Cartesian3.fromRadians(carto.longitude, carto.latitude, nextHeight),
        orientation: {
          heading: viewer.camera.heading,
          pitch: viewer.camera.pitch,
          roll: viewer.camera.roll,
        },
      });
    }

    viewer.scene.requestRender();
  }, [ready, renderMode, basemapMode, isPhotorealActive, subsurfaceXray, twinTheme, simSeconds, solarDateIso, solarUtcOffsetHours]);

  // Citywide OGC 3D Tiles 1.1 streaming (all 428k Toronto 3D buildings)
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!ready || !viewer || viewer.isDestroyed()) return;

    const shouldStream = !isPhotorealActive && showBuildings && showCitywide3DTiles !== false;
    if (!shouldStream) {
      if (cityTilesetRef.current) {
        viewer.scene.primitives.remove(cityTilesetRef.current);
        cityTilesetRef.current = null;
        viewer.scene.requestRender();
      }
      return;
    }

    let cancelled = false;
    void (async () => {
      const C = await import('cesium');
      if (cancelled || viewer.isDestroyed()) return;
      if (!cityTilesetRef.current) {
        try {
          const ts = await C.Cesium3DTileset.fromUrl('/v1/3dtiles/toronto/tileset.json', {
            maximumScreenSpaceError: 18,
            skipLevelOfDetail: true,
            cacheBytes: 134217728,
            shadows: renderMode === 'architectural' && !subsurfaceXray ? C.ShadowMode.ENABLED : C.ShadowMode.DISABLED,
          });
          if (cancelled || viewer.isDestroyed()) return;
          cityTilesetRef.current = ts;
          viewer.scene.primitives.add(ts);
        } catch {
          return;
        }
      }
      const ts = cityTilesetRef.current;
      if (ts) {
        ts.shadows =
          renderMode === 'architectural' && !subsurfaceXray ? C.ShadowMode.ENABLED : C.ShadowMode.DISABLED;
        if (renderMode === 'matrix') {
          ts.style = new C.Cesium3DTileStyle({
            color: subsurfaceXray ? "color('#065f46', 0.35)" : "color('#0f766e', 0.68)",
          });
        } else if (subsurfaceXray) {
          ts.style = new C.Cesium3DTileStyle({
            color: "color('#cbd5e1', 0.32)",
          });
        } else {
          ts.style = undefined;
        }
        viewer.scene.requestRender();
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [ready, isPhotorealActive, showBuildings, showCitywide3DTiles, renderMode, subsurfaceXray]);

  // Rebuild batched highlight 3D buildings primitive (all buildings when 3D Tiles disabled, or highlighted subset otherwise)
  useEffect(() => {
    if (!ready || !viewerRef.current) return;
    let cancelled = false;

    void (async () => {
      const C = await import('cesium');
      const viewer = viewerRef.current;
      if (cancelled || !viewer || viewer.isDestroyed()) return;

      if (bldgPrimitiveRef.current) {
        viewer.scene.primitives.remove(bldgPrimitiveRef.current);
        bldgPrimitiveRef.current = null;
      }

      if (isPhotorealActive || !buildings || !showBuildings) {
        viewer.scene.requestRender();
        return;
      }

      const selectedBldgId = selectedEntity?.kind === 'building' ? selectedEntity.data.feature_id : null;
      const changedIds = new Set(rewindDiff?.changed_features_4326.map((f) => f.properties.feature_id) ?? []);
      const dependentSet = new Set(dependentBuildingIds);
      const isArchitectural = renderMode === 'architectural' || renderMode === 'photoreal';
      const alphaScale = subsurfaceXray ? 0.34 : 1.0;
      const matrixNonPirHex =
        thermalBand >= 5 ? '#f59e0b' : thermalBand >= 3 ? '#10b981' : '#065f46';
      const instances: import('cesium').GeometryInstance[] = [];

      for (const feat of buildings.features) {
        const p = feat.properties;
        const isHighlighted =
          p.feature_id === selectedBldgId ||
          changedIds.has(p.feature_id) ||
          dependentSet.has(p.feature_id) ||
          (showSubsurface && (p.in_pir || p.in_200m_corridor));
        if (showCitywide3DTiles !== false && !isHighlighted) {
          continue;
        }
        const height = p.max_height_m !== null && p.max_height_m > 0 ? p.max_height_m : 3.5;
        const rings = extractRings(feat.geometry);

        let color: import('cesium').Color;
        if (p.feature_id === selectedBldgId) {
          color = C.Color.fromCssColorString('#2563eb').withAlpha(0.95);
        } else if (changedIds.has(p.feature_id)) {
          color = C.Color.fromCssColorString('#10b981').withAlpha(subsurfaceXray ? 0.78 : 0.94);
        } else if (showSubsurface && p.in_pir) {
          color = C.Color.fromCssColorString('#ef4444').withAlpha(subsurfaceXray ? 0.68 : 0.92);
        } else if (dependentSet.has(p.feature_id)) {
          color = C.Color.fromCssColorString('#d946ef').withAlpha(subsurfaceXray ? 0.72 : 0.92);
        } else if (!isArchitectural && matrixMode) {
          if (showSubsurface && p.in_200m_corridor && p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString(matrixNonPirHex).withAlpha(0.82 * (subsurfaceXray ? 0.45 : 1.0));
          } else if (p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString('#064e3b').withAlpha(0.64 * (subsurfaceXray ? 0.45 : 1.0));
          } else {
            color = C.Color.fromCssColorString('#0f172a').withAlpha(0.45 * (subsurfaceXray ? 0.45 : 1.0));
          }
        } else if (isArchitectural) {
          if (showSubsurface && p.in_200m_corridor && p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString('#f59e0b').withAlpha(0.92 * alphaScale);
          } else if (showSubsurface && p.in_200m_corridor) {
            color = C.Color.fromCssColorString('#60a5fa').withAlpha(0.86 * alphaScale);
          } else if (p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString('#cbd5e1').withAlpha(0.96 * alphaScale);
          } else {
            color = C.Color.fromCssColorString('#e2e8f0').withAlpha(0.94 * alphaScale);
          }
        } else if (showSubsurface && p.in_200m_corridor && p.estimated_four_plus_storeys) {
          color = C.Color.fromCssColorString('#f59e0b').withAlpha(0.84 * alphaScale);
        } else if (showSubsurface && p.in_200m_corridor) {
          color = C.Color.fromCssColorString('#38bdf8').withAlpha(0.62 * alphaScale);
        } else if (p.estimated_four_plus_storeys) {
          color = C.Color.fromCssColorString('#64748b').withAlpha(0.55 * alphaScale);
        } else {
          color = C.Color.fromCssColorString('#334155').withAlpha(0.42 * alphaScale);
        }

        for (const ring of rings) {
          if (ring.length < 4) continue;
          const flat: number[] = [];
          for (const pt of ring) {
            flat.push(pt[0], pt[1]);
          }
          instances.push(
            new C.GeometryInstance({
              id: `bldg-pick:${p.feature_id}`,
              geometry: new C.PolygonGeometry({
                polygonHierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat)),
                height: 0,
                extrudedHeight: height,
                vertexFormat: C.PerInstanceColorAppearance.VERTEX_FORMAT,
              }),
              attributes: {
                color: C.ColorGeometryInstanceAttribute.fromColor(color),
              },
            })
          );
        }
      }

      if (instances.length > 0 && !viewer.isDestroyed()) {
        const primitive = new C.Primitive({
          geometryInstances: instances,
          appearance: new C.PerInstanceColorAppearance({
            translucent: isArchitectural ? subsurfaceXray : true,
            closed: true,
          }),
          shadows: isArchitectural && !subsurfaceXray ? C.ShadowMode.ENABLED : C.ShadowMode.DISABLED,
          asynchronous: true,
        });
        viewer.scene.primitives.add(primitive);
        bldgPrimitiveRef.current = primitive;
      }
      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
    };
  }, [
    ready,
    buildings,
    rewindDiff,
    dependentBuildingIds,
    subsurfaceXray,
    matrixMode,
    thermalBand,
    selectedEntity,
    isPhotorealActive,
    renderMode,
    showSubsurface,
    showBuildings,
    showCitywide3DTiles,
    selectedSitePoint,
  ]);

  // High-frequency 60 FPS update of live TTC GTFS vehicles & subsurface gas flow pulses
  useEffect(() => {
    const C = cesiumRef.current;
    const viewer = viewerRef.current;
    const ptsCol = livePointsRef.current;
    if (!ready || !C || !viewer || viewer.isDestroyed() || !ptsCol) return;

    ptsCol.removeAll();
    if (matrixMode) {
      const baseZ = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : 0;
      const depthTestDist = isPhotorealActive ? Number.POSITIVE_INFINITY : 0;
      const subwayColor = C.Color.fromCssColorString('#facc15');
      const busColor = C.Color.fromCssColorString('#22d3ee');
      const outlineDark = C.Color.fromCssColorString('#02060c');

      for (const v of activeVehicles) {
        const isSubway = v.mode === 'subway';
        ptsCol.add({
          position: C.Cartesian3.fromDegrees(v.lon, v.lat, baseZ + (isSubway ? 18.0 : 14.0)),
          pixelSize: isSubway ? 10 : 8,
          color: isSubway ? subwayColor : busColor,
          outlineColor: outlineDark,
          outlineWidth: 1.5,
          disableDepthTestDistance: depthTestDist,
        });
      }

      if (showSubsurface) {
        const flowActiveColor = C.Color.fromCssColorString('#34d399');
        const flowHaltedColor = C.Color.fromCssColorString('#ef4444');
        const pipeZ = baseZ + (subsurfaceXray ? 8.0 : 4.5);
        for (const p of flowPulses) {
          ptsCol.add({
            position: C.Cartesian3.fromDegrees(p.lon, p.lat, pipeZ),
            pixelSize: 7,
            color: p.halted ? flowHaltedColor : flowActiveColor,
            outlineColor: outlineDark,
            outlineWidth: 1,
            disableDepthTestDistance: depthTestDist,
          });
        }
      }
    }
    viewer.scene.requestRender();
  }, [ready, matrixMode, activeVehicles, flowPulses, subsurfaceXray, isPhotorealActive, showSubsurface]);

  // Render roads, PIR/corridor buffers, AR highlights, pipelines, valves, anomalies, permits, and HYPOTHETICAL 3D tower
  useEffect(() => {
    if (!ready || !viewerRef.current || !overlayRef.current) return;
    let cancelled = false;

    void (async () => {
      const C = await import('cesium');
      const viewer = viewerRef.current;
      const ds = overlayRef.current;
      if (cancelled || !viewer || viewer.isDestroyed() || !ds) return;

      ds.entities.removeAll();
      const disabledSet = new Set(disabledEdgeIds);
      const baseZ = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : 0;
      const depthTestDist = isPhotorealActive ? Number.POSITIVE_INFINITY : undefined;
      const isArchitectural = renderMode === 'architectural' || renderMode === 'photoreal';

      // 1. Metric 200m Corridor & PIR Buffer Zones (Subsurface / Utilities workspace only)
      const activeSeg = showSubsurface
        ? pipelines?.features.find((f) => f.properties.segment_id === selectedSegmentId)
        : undefined;
      if (activeSeg) {
        for (const ring of extractRings(activeSeg.zones.corridor_200m_4326)) {
          const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
          if (isPhotorealActive) {
            ds.entities.add({
              polygon: {
                hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                material: C.Color.fromCssColorString('#f59e0b').withAlpha(0.1),
                outline: false,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
            ds.entities.add({
              polyline: {
                positions: C.Cartesian3.fromDegreesArray(flat2d),
                width: 2.5,
                material: C.Color.fromCssColorString('#f59e0b').withAlpha(0.85),
                clampToGround: true,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          } else {
            ds.entities.add({
              polygon: {
                hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                height: 0.4,
                material: C.Color.fromCssColorString('#f59e0b').withAlpha(0.08),
                outline: true,
                outlineColor: C.Color.fromCssColorString('#f59e0b').withAlpha(0.65),
              },
            });
          }
        }
        for (const ring of extractRings(activeSeg.zones.pir_buffer_4326)) {
          const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
          if (isPhotorealActive) {
            ds.entities.add({
              polygon: {
                hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                material: C.Color.fromCssColorString('#ef4444').withAlpha(0.18),
                outline: false,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
            ds.entities.add({
              polyline: {
                positions: C.Cartesian3.fromDegreesArray(flat2d),
                width: 3.5,
                material: C.Color.fromCssColorString('#ef4444').withAlpha(0.95),
                clampToGround: true,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          } else {
            ds.entities.add({
              polygon: {
                hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                height: 0.8,
                material: C.Color.fromCssColorString('#ef4444').withAlpha(0.18),
                outline: true,
                outlineColor: C.Color.fromCssColorString('#ef4444').withAlpha(0.95),
              },
            });
          }
        }
      }

      // 1b. Photorealistic AR Building Highlights (draped onto Google 3D Tile meshes)
      if (isPhotorealActive && buildings) {
        const selectedBldgId = selectedEntity?.kind === 'building' ? selectedEntity.data.feature_id : null;
        const changedIds = new Set(rewindDiff?.changed_features_4326.map((f) => f.properties.feature_id) ?? []);
        const dependentSet = new Set(dependentBuildingIds);

        for (const feat of buildings.features) {
          const p = feat.properties;
          let tint: import('cesium').Color | null = null;
          if (p.feature_id === selectedBldgId) {
            tint = C.Color.fromCssColorString('#22d3ee').withAlpha(0.45);
          } else if (changedIds.has(p.feature_id)) {
            tint = C.Color.fromCssColorString('#10b981').withAlpha(0.36);
          } else if (showSubsurface && p.in_pir) {
            tint = C.Color.fromCssColorString('#ef4444').withAlpha(0.36);
          } else if (dependentSet.has(p.feature_id)) {
            tint = C.Color.fromCssColorString('#d946ef').withAlpha(0.36);
          }
          if (!tint) continue;

          const rings = extractRings(feat.geometry);
          rings.forEach((ring, idx) => {
            if (ring.length < 4) return;
            ds.entities.add({
              id: `bldg-ar:${p.feature_id}:${idx}`,
              polygon: {
                hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(ring.flatMap((pt) => [pt[0], pt[1]]))),
                material: tint!,
                outline: false,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          });
        }
      }

      // 2. Surface Road Network
      if (roads) {
        for (const road of roads.features) {
          const eid = road.properties.edge_id;
          const isClosed = disabledSet.has(eid);
          const isSelectedRoad = selectedEntity?.kind === 'road' && selectedEntity.data.edge_id === eid;
          if (isPhotorealActive) {
            if (!isClosed && !isSelectedRoad) continue;
            const flat2d = road.geometry.coordinates.flatMap((c) => [c[0], c[1]]);
            ds.entities.add({
              id: `road:${eid}`,
              polyline: {
                positions: C.Cartesian3.fromDegreesArray(flat2d),
                width: isClosed ? 9 : 6,
                material: isClosed
                  ? C.Color.fromCssColorString('#ec4899')
                  : C.Color.fromCssColorString('#22d3ee'),
                clampToGround: true,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          } else {
            const z = isClosed ? 3.0 : 0.8;
            const flat = road.geometry.coordinates.flatMap((c) => [c[0], c[1], z]);
            ds.entities.add({
              id: `road:${eid}`,
              polyline: {
                positions: C.Cartesian3.fromDegreesArrayHeights(flat),
                width: isClosed ? 9 : isSelectedRoad ? 6 : 1.5,
                material: isClosed
                  ? C.Color.fromCssColorString('#ec4899')
                  : isSelectedRoad
                    ? C.Color.fromCssColorString('#22d3ee')
                    : C.Color.fromCssColorString(isArchitectural ? '#64748b' : '#475569').withAlpha(
                        isArchitectural ? 0.65 : 0.48
                      ),
              },
            });
          }
        }
      }

      // 3. Subsurface Pipeline Segments, Valves & Anomalies (Utilities workspace or layer toggle)
      if (showSubsurface && pipelines) {
        const pipeZ = baseZ + (subsurfaceXray ? 7.5 : 3.5);
        for (const seg of pipelines.features) {
          const sid = seg.properties.segment_id;
          const isSelected = sid === selectedSegmentId;
          if (isPhotorealActive) {
            const flat2d = seg.geometry.coordinates.flatMap((c) => [c[0], c[1]]);
            ds.entities.add({
              id: `pipe:${sid}`,
              polyline: {
                positions: C.Cartesian3.fromDegreesArray(flat2d),
                width: isSelected ? 9 : 6,
                material: isSelected
                  ? C.Color.fromCssColorString('#22d3ee')
                  : C.Color.fromCssColorString('#0ea5e9').withAlpha(0.92),
                clampToGround: true,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          } else {
            const nonPhotoZ = subsurfaceXray ? 6.0 : 2.2;
            const flat = seg.geometry.coordinates.flatMap((c) => [c[0], c[1], nonPhotoZ]);
            ds.entities.add({
              id: `pipe:${sid}`,
              polyline: {
                positions: C.Cartesian3.fromDegreesArrayHeights(flat),
                width: isSelected ? 8 : 5,
                material: isSelected
                  ? C.Color.fromCssColorString('#22d3ee')
                  : C.Color.fromCssColorString('#0ea5e9').withAlpha(0.85),
              },
            });
          }
        }

        for (const comp of pipelines.components) {
          const [lon, lat] = comp.geometry_4326.coordinates;
          ds.entities.add({
            position: C.Cartesian3.fromDegrees(lon, lat, pipeZ),
            point: {
              pixelSize: 9,
              color: C.Color.fromCssColorString('#fde047'),
              outlineColor: C.Color.fromCssColorString('#0f172a'),
              outlineWidth: 2,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }

        const anomTopOffset = isPhotorealActive ? 48 : 32;
        for (const anom of pipelines.anomalies) {
          const [lon, lat] = anom.geometry_4326.coordinates;
          const isCrit = anom.requires_integrity_dig;
          ds.entities.add({
            polyline: {
              positions: C.Cartesian3.fromDegreesArrayHeights([lon, lat, baseZ, lon, lat, baseZ + anomTopOffset]),
              width: 2.5,
              material: C.Color.fromCssColorString(isCrit ? '#ef4444' : '#f59e0b'),
            },
          });
          ds.entities.add({
            id: `anom:${anom.anomaly_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + anomTopOffset),
            point: {
              pixelSize: isCrit ? 15 : 11,
              color: C.Color.fromCssColorString(isCrit ? '#ef4444' : '#f59e0b'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 2,
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
            label: {
              text: isCrit ? `Repair Site · ${anom.anomaly_id}` : anom.anomaly_id,
              font: '600 11px Inter, -apple-system, BlinkMacSystemFont, sans-serif',
              fillColor: C.Color.WHITE,
              outlineColor: C.Color.BLACK,
              outlineWidth: 2,
              showBackground: true,
              backgroundColor: C.Color.fromCssColorString('#0f172a').withAlpha(0.82),
              style: C.LabelStyle.FILL_AND_OUTLINE,
              pixelOffset: new C.Cartesian2(0, -20),
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
          });
        }
      }

      // 4. Active Ground-Disturbance Permits
      if (showPermits && permits) {
        for (const perm of permits.features.slice(0, 250)) {
          const [lon, lat] = perm.geometry.coordinates;
          const isCrit30m = perm.properties.within_30m_critical;
          if (!isCrit30m && (perm.properties.distance_to_segment_m ?? 999) > 200) continue;
          const zOffset = isPhotorealActive ? (isCrit30m ? 18 : 10) : isCrit30m ? 14 : 6;
          ds.entities.add({
            id: `permit:${perm.properties.permit_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + zOffset),
            point: {
              pixelSize: isCrit30m ? 9 : 6,
              color: C.Color.fromCssColorString(isCrit30m ? '#fb7185' : '#a855f7'),
              outlineColor: C.Color.fromCssColorString('#0f172a'),
              outlineWidth: 1.5,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      // 5. Time-Stepped Cascade Congestion Spillover Layer
      if (activeCascadeFrame) {
        for (const edge of activeCascadeFrame.spilled_edges) {
          const hex =
            edge.severity === 'gridlock' ? '#dc2626' : edge.severity === 'congested' ? '#f97316' : '#facc15';
          const width = edge.severity === 'gridlock' ? 9 : edge.severity === 'congested' ? 7 : 4.5;
          if (isPhotorealActive) {
            const flat2d = edge.geometry_4326.coordinates.flatMap((c) => [c[0], c[1]]);
            ds.entities.add({
              polyline: {
                positions: C.Cartesian3.fromDegreesArray(flat2d),
                width,
                material: C.Color.fromCssColorString(hex),
                clampToGround: true,
                classificationType: C.ClassificationType.CESIUM_3D_TILE,
              },
            });
          } else {
            const flat = edge.geometry_4326.coordinates.flatMap((c) => [c[0], c[1], 2.6]);
            ds.entities.add({
              polyline: {
                positions: C.Cartesian3.fromDegreesArrayHeights(flat),
                width,
                material: C.Color.fromCssColorString(hex),
              },
            });
          }
        }
      }

      // 6. Live / Archived Toronto Road Restrictions Layer
      if (showRoadRestrictions && roadRestrictions) {
        for (const rr of roadRestrictions.features) {
          const rid = rr.properties.id;
          const colorHex = rr.properties.max_impact === 'High' ? '#f97316' : '#fbbf24';
          if (rr.geometry.type === 'LineString') {
            if (isPhotorealActive) {
              const flat2d = rr.geometry.coordinates.flatMap((c) => [c[0], c[1]]);
              ds.entities.add({
                id: `restriction:${rid}`,
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 6,
                  material: C.Color.fromCssColorString(colorHex),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              const flat = rr.geometry.coordinates.flatMap((c) => [c[0], c[1], 3.4]);
              ds.entities.add({
                id: `restriction:${rid}`,
                polyline: {
                  positions: C.Cartesian3.fromDegreesArrayHeights(flat),
                  width: 6,
                  material: C.Color.fromCssColorString(colorHex),
                },
              });
            }
          } else {
            const [lon, lat] = rr.geometry.coordinates;
            ds.entities.add({
              id: `restriction:${rid}`,
              position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 20 : 16)),
              point: {
                pixelSize: 10,
                color: C.Color.fromCssColorString(colorHex),
                outlineColor: C.Color.BLACK,
                outlineWidth: 2,
                disableDepthTestDistance: depthTestDist,
              },
            });
          }
        }
      }

      // 7. ASTER Ontology Layers (Zoning By-law 569-2013, Development Applications, Energy Facilities)
      if (showZoning && zoning) {
        for (const zf of zoning.features) {
          const rings = extractRings(zf.geometry);
          for (const ring of rings) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  material: C.Color.fromCssColorString('#38bdf8').withAlpha(0.14),
                  outline: false,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 1.5,
                  material: C.Color.fromCssColorString('#38bdf8').withAlpha(0.65),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  height: 0.25,
                  material: C.Color.fromCssColorString('#38bdf8').withAlpha(0.12),
                  outline: true,
                  outlineColor: C.Color.fromCssColorString('#38bdf8').withAlpha(0.6),
                },
              });
            }
          }
        }
      }

      if (showPlanningApps && planningApps) {
        for (const app of planningApps.features) {
          const [lon, lat] = app.geometry.coordinates;
          ds.entities.add({
            id: `planapp:${app.properties.application_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 22 : 18)),
            point: {
              pixelSize: 10,
              color: C.Color.fromCssColorString('#14b8a6'),
              outlineColor: C.Color.fromCssColorString('#ecfeff'),
              outlineWidth: 2,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      if (showEnergyFacilities && energyFacilities) {
        for (const fac of energyFacilities.features) {
          const [lon, lat] = fac.geometry.coordinates;
          ds.entities.add({
            id: `energyfac:${fac.properties.facility_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 24 : 20)),
            point: {
              pixelSize: 11,
              color: C.Color.fromCssColorString('#22c55e'),
              outlineColor: C.Color.fromCssColorString('#052e16'),
              outlineWidth: 2,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      // 7b. Toronto Civic Intelligence Layers (3D Cesium — PointPrimitives for high-volume layers)
      const civicPts = civicPointsRef.current;
      if (civicPts) {
        civicPts.removeAll();
        const ptZ = baseZ + (isPhotorealActive ? 22 : 16);
        const addBulkLayer = (enabled: boolean, key: CivicTwinLayerKey, px: number) => {
          if (!enabled) return;
          const fc = civicTwinLayers?.[key];
          if (!fc?.features?.length) return;
          for (const feat of fc.features) {
            const [lon, lat] = feat.geometry.coordinates;
            civicPts.add({
              position: C.Cartesian3.fromDegrees(lon, lat, ptZ),
              pixelSize: px,
              color: C.Color.fromCssColorString(feat.properties.color || '#0ea5e9'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 1,
              disableDepthTestDistance: depthTestDist,
            });
          }
        };
        addBulkLayer(showRentSafe, 'rentsafe', 6.5);
        addBulkLayer(showChildcare, 'childcare', 6.5);
        addBulkLayer(showSchools, 'schools', 6.5);
      }

      if (showHospitalsEr && civicTwinLayers?.hospitals_er?.features?.length) {
        for (const feat of civicTwinLayers.hospitals_er.features) {
          const [lon, lat] = feat.geometry.coordinates;
          const p = feat.properties;
          const shortName = p.title.split(' - ').slice(-1)[0].replace(/Hospital|Health Sciences Centre/gi, '').trim() || p.title;
          const labelTxt = p.is_er && p.pia_mean_hrs != null ? `${shortName} · ER ${p.pia_mean_hrs.toFixed(1)}h` : shortName;
          ds.entities.add({
            id: `civhosp:${p.id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 42 : 34)),
            point: {
              pixelSize: p.is_er ? 13 : 10,
              color: C.Color.fromCssColorString(p.color || '#f43f5e'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 2,
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
            label: {
              text: labelTxt,
              font: '700 10px Inter, -apple-system, BlinkMacSystemFont, sans-serif',
              fillColor: C.Color.WHITE,
              outlineColor: C.Color.BLACK,
              outlineWidth: 2,
              showBackground: true,
              backgroundColor: C.Color.fromCssColorString('#0f172a').withAlpha(0.86),
              style: C.LabelStyle.FILL_AND_OUTLINE,
              pixelOffset: new C.Cartesian2(0, -16),
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
          });
        }
      }

      if (showLibraries && civicTwinLayers?.libraries?.features?.length) {
        for (const feat of civicTwinLayers.libraries.features) {
          const [lon, lat] = feat.geometry.coordinates;
          ds.entities.add({
            id: `civlib:${feat.properties.id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 26 : 20)),
            point: {
              pixelSize: 9,
              color: C.Color.fromCssColorString('#0ea5e9'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 1.5,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      if (showAffordableHousing && civicTwinLayers?.affordable_housing?.features?.length) {
        for (const feat of civicTwinLayers.affordable_housing.features) {
          const [lon, lat] = feat.geometry.coordinates;
          ds.entities.add({
            id: `civahp:${feat.properties.id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, baseZ + (isPhotorealActive ? 28 : 22)),
            point: {
              pixelSize: 10,
              color: C.Color.fromCssColorString('#ec4899'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 1.5,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      // 7c. 25-Ward Civic Metric Overlay (draped translucent ward zones + metric badges)
      if (wardOverlayMetric !== 'none' && wardOverlayData?.features?.length) {
        const range = wardOverlayData.ranges?.[wardOverlayMetric] ?? { min: 0, max: 100 };
        const wMeta = WARD_OVERLAY_META[wardOverlayMetric];
        for (const wFeat of wardOverlayData.features) {
          const props = wFeat.properties;
          const val = Number(props[wardOverlayMetric] ?? 0);
          const hex = wardOverlayHex(wardOverlayMetric, val, range.min, range.max);
          const rings = extractRings(wFeat.geometry);
          for (const ring of rings) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  material: C.Color.fromCssColorString(hex).withAlpha(0.24),
                  outline: false,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 2.0,
                  material: C.Color.fromCssColorString(hex).withAlpha(0.88),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  height: 0.6,
                  material: C.Color.fromCssColorString(hex).withAlpha(0.24),
                  outline: true,
                  outlineColor: C.Color.fromCssColorString(hex).withAlpha(0.88),
                },
              });
            }
          }
          const formattedVal =
            wardOverlayMetric === 'rentsafe_avg_score' || wardOverlayMetric === 'parkland_pct'
              ? `${val.toFixed(1)}${wMeta.suffix}`
              : val >= 1000
                ? `${(val / 1000).toFixed(1)}k`
                : String(val);
          ds.entities.add({
            position: C.Cartesian3.fromDegrees(
              props.centroid_lon,
              props.centroid_lat,
              baseZ + (isPhotorealActive ? 65 : 52)
            ),
            label: {
              text: `W${props.ward_number} · ${formattedVal}`,
              font: '700 10px Inter, -apple-system, BlinkMacSystemFont, sans-serif',
              fillColor: C.Color.WHITE,
              outlineColor: C.Color.BLACK,
              outlineWidth: 2,
              showBackground: true,
              backgroundColor: C.Color.fromCssColorString(hex).withAlpha(0.9),
              style: C.LabelStyle.FILL_AND_OUTLINE,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      // 8. Unified Search Fly-To Pin (when user picks an address/project from top search)
      if (flyToTarget) {
        ds.entities.add({
          position: C.Cartesian3.fromDegrees(flyToTarget.lon, flyToTarget.lat, baseZ + (isPhotorealActive ? 54 : 38)),
          point: {
            pixelSize: 14,
            color: C.Color.fromCssColorString('#38bdf8'),
            outlineColor: C.Color.WHITE,
            outlineWidth: 2.5,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
          label: {
            text: flyToTarget.label,
            font: '700 11px Inter, -apple-system, BlinkMacSystemFont, sans-serif',
            fillColor: C.Color.WHITE,
            outlineColor: C.Color.BLACK,
            outlineWidth: 2,
            showBackground: true,
            backgroundColor: C.Color.fromCssColorString('#0c4a6e').withAlpha(0.9),
            style: C.LabelStyle.FILL_AND_OUTLINE,
            pixelOffset: new C.Cartesian2(0, -18),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        });
      }

      // 8b. Inspected Site Pin (Citywide Click-to-Inspect)
      if (selectedSitePoint) {
        ds.entities.add({
          position: C.Cartesian3.fromDegrees(
            selectedSitePoint.lon,
            selectedSitePoint.lat,
            baseZ + (isPhotorealActive ? 38 : 26)
          ),
          point: {
            pixelSize: 13,
            color: C.Color.fromCssColorString('#2563eb'),
            outlineColor: C.Color.WHITE,
            outlineWidth: 2.5,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        });
      }

      // 9. 3D What-If HYPOTHETICAL Proposed Massing Volume
      if (proposedMassing) {
        const ring = proposedMassing.proposed_feature_4326.geometry.coordinates[0];
        const flat = ring.flatMap((pt) => [pt[0], pt[1]]);
        ds.entities.add({
          polygon: {
            hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat)),
            height: baseZ,
            extrudedHeight: baseZ + proposedMassing.height_m,
            material: C.Color.fromCssColorString('#a855f7').withAlpha(0.84),
            outline: true,
            outlineColor: C.Color.WHITE,
          },
        });
        ds.entities.add({
          position: C.Cartesian3.fromDegrees(
            proposedMassing.lon,
            proposedMassing.lat,
            baseZ + proposedMassing.height_m + 14
          ),
          label: {
            text: `HYPOTHETICAL · ${proposedMassing.height_m}m`,
            font: '700 12px ui-monospace, SFMono-Regular, Menlo, monospace',
            fillColor: C.Color.fromCssColorString('#f3e8ff'),
            outlineColor: C.Color.BLACK,
            outlineWidth: 3,
            style: C.LabelStyle.FILL_AND_OUTLINE,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        });
      }

      // 10. 3D Shadow, Sun-Access & Housing Yield Study Overlays
      if (shadowHousing) {
        if (shadowHousing.cumulative_sweep_feature_4326) {
          for (const ring of extractRings(shadowHousing.cumulative_sweep_feature_4326.geometry)) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  material: C.Color.fromCssColorString('#6366f1').withAlpha(0.12),
                  outline: false,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 2,
                  material: C.Color.fromCssColorString('#818cf8').withAlpha(0.72),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  height: 0.45,
                  material: C.Color.fromCssColorString('#6366f1').withAlpha(0.12),
                  outline: true,
                  outlineColor: C.Color.fromCssColorString('#818cf8').withAlpha(0.75),
                },
              });
            }
          }
        }

        const matchedFrame =
          shadowHousing.hourly_frames.find((f) => Math.abs(f.hour_local - activeShadowHour) < 0.05) ??
          shadowHousing.selected_frame;
        if (matchedFrame?.shadow_feature_4326) {
          for (const ring of extractRings(matchedFrame.shadow_feature_4326.geometry)) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  material: C.Color.fromCssColorString('#1e1b4b').withAlpha(0.55),
                  outline: false,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 2.5,
                  material: C.Color.fromCssColorString('#a5b4fc').withAlpha(0.92),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  height: 0.75,
                  material: C.Color.fromCssColorString('#1e1b4b').withAlpha(0.58),
                  outline: true,
                  outlineColor: C.Color.fromCssColorString('#a5b4fc').withAlpha(0.92),
                },
              });
            }
          }
        }

        if (!proposedMassing) {
          const ring = shadowHousing.proposed_feature_4326.geometry.coordinates[0];
          const flat = ring.flatMap((pt) => [pt[0], pt[1]]);
          ds.entities.add({
            polygon: {
              hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat)),
              height: baseZ,
              extrudedHeight: baseZ + shadowHousing.height_m,
              material: C.Color.fromCssColorString('#a855f7').withAlpha(0.86),
              outline: true,
              outlineColor: C.Color.WHITE,
            },
          });
          ds.entities.add({
            position: C.Cartesian3.fromDegrees(
              shadowHousing.lon,
              shadowHousing.lat,
              baseZ + shadowHousing.height_m + 14
            ),
            label: {
              text: `HYPOTHETICAL · ${shadowHousing.height_m}m · ${shadowHousing.housing_yield.estimated_total_units} units`,
              font: '700 11.5px ui-monospace, SFMono-Regular, Menlo, monospace',
              fillColor: C.Color.fromCssColorString('#f3e8ff'),
              outlineColor: C.Color.BLACK,
              outlineWidth: 3,
              style: C.LabelStyle.FILL_AND_OUTLINE,
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
          });
        }
      }

      // 11. 15-Minute City & EMS/Fire Accessibility Isochrones
      if (accessibilityResult) {
        const bandColors =
          accessibilityResult.mode === 'ems_drive'
            ? ['#22c55e', '#f59e0b', '#dc2626']
            : accessibilityResult.mode === 'cycle'
              ? ['#38bdf8', '#0ea5e9', '#0369a1']
              : ['#34d399', '#10b981', '#047857'];

        const outerBaseline = accessibilityResult.bands[accessibilityResult.bands.length - 1]?.baseline_geometry_4326;
        if (
          outerBaseline &&
          (accessibilityResult.include_road_restrictions || accessibilityResult.disabled_edge_ids.length > 0)
        ) {
          for (const ring of extractRings(outerBaseline.geometry)) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 2,
                  material: C.Color.WHITE.withAlpha(0.72),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArrayHeights(
                    ring.flatMap((pt) => [pt[0], pt[1], 1.45])
                  ),
                  width: 2,
                  material: C.Color.WHITE.withAlpha(0.72),
                },
              });
            }
          }
        }

        const bandsReversed = [...accessibilityResult.bands].map((b, i) => ({
          band: b,
          hex: bandColors[i] ?? '#10b981',
          layerIdx: i,
        })).reverse();

        for (const { band, hex, layerIdx } of bandsReversed) {
          if (!band.scenario_geometry_4326) continue;
          const alpha = layerIdx === 0 ? 0.24 : layerIdx === 1 ? 0.16 : 0.11;
          for (const ring of extractRings(band.scenario_geometry_4326.geometry)) {
            if (ring.length < 4) continue;
            const flat2d = ring.flatMap((pt) => [pt[0], pt[1]]);
            if (isPhotorealActive) {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  material: C.Color.fromCssColorString(hex).withAlpha(alpha),
                  outline: false,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
              ds.entities.add({
                polyline: {
                  positions: C.Cartesian3.fromDegreesArray(flat2d),
                  width: 2.2,
                  material: C.Color.fromCssColorString(hex).withAlpha(0.92),
                  clampToGround: true,
                  classificationType: C.ClassificationType.CESIUM_3D_TILE,
                },
              });
            } else {
              ds.entities.add({
                polygon: {
                  hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat2d)),
                  height: 0.45 + (2 - layerIdx) * 0.35,
                  material: C.Color.fromCssColorString(hex).withAlpha(alpha),
                  outline: true,
                  outlineColor: C.Color.fromCssColorString(hex).withAlpha(0.92),
                },
              });
            }
          }
        }

        ds.entities.add({
          position: C.Cartesian3.fromDegrees(
            accessibilityResult.origin_lon,
            accessibilityResult.origin_lat,
            baseZ + (isPhotorealActive ? 36 : 26)
          ),
          point: {
            pixelSize: 13,
            color: C.Color.fromCssColorString('#22d3ee'),
            outlineColor: C.Color.WHITE,
            outlineWidth: 2.5,
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
          label: {
            text: `${accessibilityResult.origin_label} · ${accessibilityResult.mode_label}`,
            font: '700 11px Inter, -apple-system, BlinkMacSystemFont, sans-serif',
            fillColor: C.Color.WHITE,
            outlineColor: C.Color.BLACK,
            outlineWidth: 2,
            showBackground: true,
            backgroundColor: C.Color.fromCssColorString('#0f172a').withAlpha(0.88),
            style: C.LabelStyle.FILL_AND_OUTLINE,
            pixelOffset: new C.Cartesian2(0, -18),
            disableDepthTestDistance: Number.POSITIVE_INFINITY,
          },
        });

        for (const dest of accessibilityResult.civic_destinations) {
          const pinHex = dest.within_target_scenario
            ? '#10b981'
            : dest.scenario_status === 'REACHABLE'
              ? '#f59e0b'
              : '#ef4444';
          ds.entities.add({
            position: C.Cartesian3.fromDegrees(dest.lon, dest.lat, baseZ + (isPhotorealActive ? 22 : 16)),
            point: {
              pixelSize: 9,
              color: C.Color.fromCssColorString(pinHex),
              outlineColor: C.Color.fromCssColorString('#090d16'),
              outlineWidth: 1.5,
              disableDepthTestDistance: depthTestDist,
            },
          });
        }
      }

      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
    };
  }, [
    ready,
    buildings,
    rewindDiff,
    dependentBuildingIds,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    activeCascadeFrame,
    proposedMassing,
    shadowHousing,
    activeShadowHour,
    accessibilityResult,
    selectedSegmentId,
    disabledEdgeIds,
    subsurfaceXray,
    showPermits,
    showRoadRestrictions,
    zoning,
    showZoning,
    planningApps,
    showPlanningApps,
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
    flyToTarget,
    selectedEntity,
    isPhotorealActive,
    renderMode,
    showSubsurface,
    showBuildings,
    showCitywide3DTiles,
    selectedSitePoint,
  ]);

  // Smooth camera flight when user selects a search hit from the Omnibox
  useEffect(() => {
    if (!ready || !flyToTarget || !viewerRef.current) return;
    let cancelled = false;
    void (async () => {
      const C = await import('cesium');
      const viewer = viewerRef.current;
      if (cancelled || !viewer || viewer.isDestroyed()) return;
      const zOffset = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : 0;
      viewer.camera.flyTo({
        destination: C.Cartesian3.fromDegrees(flyToTarget.lon, flyToTarget.lat - 0.0022, 340 + zOffset),
        orientation: {
          heading: C.Math.toRadians(0),
          pitch: C.Math.toRadians(-38),
          roll: 0,
        },
        duration: 1.0,
      });
    })();
    return () => {
      cancelled = true;
    };
  }, [ready, flyToTarget, isPhotorealActive]);

  async function resetCamera() {
    if (!viewerRef.current) return;
    const C = await import('cesium');
    const zOffset = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : 0;
    viewerRef.current.camera.flyTo({
      destination: C.Cartesian3.fromDegrees(HOME_CAMERA.lon, HOME_CAMERA.lat, HOME_CAMERA.height + zOffset),
      orientation: {
        heading: C.Math.toRadians(HOME_CAMERA.headingDeg),
        pitch: C.Math.toRadians(HOME_CAMERA.pitchDeg),
        roll: 0,
      },
      duration: 1.1,
    });
  }

  async function flyToSkylinePreset(presetId: string) {
    setActiveSkylinePreset(presetId);
    const preset = SKYLINE_CAMERA_PRESETS.find((p) => p.id === presetId);
    if (!preset || !viewerRef.current) return;
    const C = await import('cesium');
    const zOffset = isPhotorealActive ? TORONTO_ELLIPSOID_GROUND_M : 0;
    viewerRef.current.camera.flyTo({
      destination: C.Cartesian3.fromDegrees(preset.lon, preset.lat, preset.height + zOffset),
      orientation: {
        heading: C.Math.toRadians(preset.headingDeg),
        pitch: C.Math.toRadians(preset.pitchDeg),
        roll: 0,
      },
      duration: 1.2,
    });
  }

  const showPhotorealAlert =
    renderMode === 'photoreal' && photorealStatus !== 'ready' && photorealStatus !== 'idle';

  return (
    <div className="viewport-card">
      <div className="viewport-overlay-bar viewport-overlay-bar-3d">
        <div className="viewport-toolbar-left">
          <div className="segmented-group" role="group" aria-label="3D visual style">
            <button
              type="button"
              className={renderMode === 'photoreal' ? 'seg-btn seg-btn-photoreal active' : 'seg-btn'}
              onClick={() => onSelectRenderMode('photoreal')}
            >
              Photoreal
            </button>
            <button
              type="button"
              className={renderMode === 'architectural' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => onSelectRenderMode('architectural')}
            >
              Daylight 3D
            </button>
            <button
              type="button"
              className={renderMode === 'matrix' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
              onClick={() => onSelectRenderMode('matrix')}
            >
              Matrix
            </button>
          </div>
          {!isPhotorealActive && onChangeBasemapMode && (
            <div className="segmented-group" role="group" aria-label="3D basemap">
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
          {renderMode === 'architectural' && onChangeSimSeconds && (
            <div className="solar-scrubber-pill" data-testid="solar-scrubber-3d" title="Adjust 3D solar shadow time">
              <span className="solar-clock-tag">{formatSolarClock(simSeconds)}</span>
              <input
                type="range"
                min={21600}
                max={73800}
                step={900}
                value={Math.max(21600, Math.min(73800, simSeconds))}
                aria-label="Solar time of day"
                onChange={(e) => onChangeSimSeconds(Number(e.target.value))}
              />
              <button type="button" className="mini-btn" onClick={() => onChangeSimSeconds(9 * 3600)}>
                09:00
              </button>
              <button type="button" className="mini-btn" onClick={() => onChangeSimSeconds(12 * 3600)}>
                12:00
              </button>
              <button type="button" className="mini-btn" onClick={() => onChangeSimSeconds(16 * 3600)}>
                16:00
              </button>
            </div>
          )}
          {placementMode && (
            <span className="placing-pill">{pickModeLabel || 'Click any site on the map to select location'}</span>
          )}
        </div>

        <div className="viewport-btn-group">
          <select
            className="civic-select skyline-preset-select"
            data-testid="skyline-preset-select"
            aria-label="Fly to Toronto 3D skyline preset"
            value={activeSkylinePreset}
            onChange={(e) => void flyToSkylinePreset(e.target.value)}
          >
            {SKYLINE_CAMERA_PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <button type="button" className="mini-btn" onClick={() => void resetCamera()}>
            Reset
          </button>
          <button
            type="button"
            className={!legendCollapsed ? 'mini-btn active' : 'mini-btn'}
            onClick={() => setLegendCollapsed((c) => !c)}
          >
            Key
          </button>
          <button
            type="button"
            className={guideOpen ? 'mini-btn active' : 'mini-btn'}
            onClick={() => setGuideOpen((v) => !v)}
          >
            ?
          </button>
        </div>
      </div>

      {showPhotorealAlert && (
        <div
          className={
            photorealStatus === 'error' || photorealStatus === 'missing_key'
              ? 'photoreal-status-bar is-warning'
              : 'photoreal-status-bar'
          }
          role="status"
        >
          <span>{photorealMessage}</span>
          <div className="photoreal-status-actions">
            {(photorealStatus === 'error' || photorealStatus === 'missing_key') && (
              <button
                type="button"
                className="mini-btn"
                onClick={() => onSelectRenderMode('architectural')}
              >
                Switch to Sun &amp; Shadows
              </button>
            )}
            <button type="button" className="mini-btn" onClick={() => setKeyInputOpen((v) => !v)}>
              {keyInputOpen ? 'Hide Key' : 'API Key'}
            </button>
          </div>
          {keyInputOpen && (
            <form
              className="photoreal-key-form"
              onSubmit={(e) => {
                e.preventDefault();
                onSetSessionGoogleKey(keyDraft.trim());
                setKeyDraft('');
                setKeyInputOpen(false);
              }}
            >
              <input
                type="password"
                className="world-input"
                placeholder="Paste Google Maps Map Tiles API key (session only)"
                value={keyDraft}
                onChange={(e) => setKeyDraft(e.target.value)}
              />
              <button type="submit" className="mini-btn">
                Apply
              </button>
            </form>
          )}
        </div>
      )}

      {guideOpen && (
        <div className="map-guide-popover" role="dialog" aria-label="How to read this 3D map">
          <div className="map-guide-header">
            <strong>How to Read This 3D Map</strong>
            <button type="button" className="mini-btn" onClick={() => setGuideOpen(false)}>
              Close
            </button>
          </div>
          <ul className="map-guide-list">
            <li>
              <b>Search citywide:</b> Use the top search bar to jump to any of 525,000+ Toronto addresses, projects, or energy facilities.
            </li>
            <li>
              <b>360° Building Profile:</b> Click any 3D tower to inspect height, 2023 LiDAR elevation, zoning cap, nearby planning apps &amp; EWRB energy benchmarks.
            </li>
            <li>
              <b>Switch Workspaces:</b> Explore <b>Urban Planning</b>, <b>Mobility &amp; Transit</b>, <b>Climate &amp; Energy</b>, or <b>Utilities &amp; Subsurface</b> in the top bar.
            </li>
            <li>
              <b>Navigate 3D:</b> Left-drag to move, <code>Ctrl</code> + drag (or right-drag) to tilt, scroll to zoom.
            </li>
          </ul>
        </div>
      )}

      <div ref={containerRef} className={placementMode ? 'viewport-canvas placing-cursor' : 'viewport-canvas'} />

      {!legendCollapsed && (
        <div className="map-key-card hud-glass" aria-label="Map Key">
          <div className="map-key-header">
            <span>MAP KEY</span>
            <button
              type="button"
              className="map-key-toggle"
              onClick={() => setLegendCollapsed(true)}
            >
              Close
            </button>
          </div>
          <div className="map-key-list">
            <span><i className="swatch swatch-selected" /> Selected Building</span>
            {showSubsurface && (
              <>
                <span><i className="swatch swatch-pipe" /> Buried Gas Pipeline</span>
                <span><i className="swatch swatch-pir" /> Rupture Danger Zone &amp; Buildings</span>
                <span><i className="swatch swatch-corridor" /> 200m High-Rise Safety Zone</span>
                <span><i className="swatch swatch-anomaly" /> Pipe Defect / Repair Site</span>
                <span><i className="swatch swatch-valve" /> Shut-Off Valve</span>
              </>
            )}
            {rewindDiff && <span><i className="swatch swatch-added" /> Built Since 2018</span>}
            {(proposedMassing || shadowHousing) && (
              <span><i className="swatch swatch-hypo" /> Proposed Tower (Hypothetical)</span>
            )}
            {shadowHousing && <span><i className="swatch swatch-shadow" /> Shadow Sweep / Cast Shadow</span>}
            {accessibilityResult && (
              <>
                <span><i className="swatch swatch-isochrone" /> {accessibilityResult.mode_label}</span>
                <span><i className="swatch swatch-civic" /> Civic Destinations</span>
              </>
            )}
            {showPermits && <span><i className="swatch swatch-permit" /> Active Construction Permits</span>}
            {showRoadRestrictions && <span><i className="swatch swatch-restriction" /> Active Road Closures</span>}
            {showZoning && <span><i className="swatch swatch-zoning" /> Zoning By-law Zones</span>}
            {showPlanningApps && <span><i className="swatch swatch-planning" /> Development Applications</span>}
            {showEnergyFacilities && <span><i className="swatch swatch-energy" /> Energy &amp; GHG Facilities</span>}
            {showRentSafe && <span><i className="swatch swatch-rentsafe" /> RentSafeTO Buildings</span>}
            {showHospitalsEr && <span><i className="swatch swatch-hospital" /> Hospitals &amp; ER Wait Times</span>}
            {showChildcare && <span><i className="swatch swatch-childcare" /> Childcare &amp; $10/day</span>}
            {showSchools && <span><i className="swatch swatch-school" /> Toronto Schools</span>}
            {showLibraries && <span><i className="swatch swatch-library" /> Public Library Branches</span>}
            {showAffordableHousing && <span><i className="swatch swatch-affordable" /> Affordable Housing Pipeline</span>}
            {wardOverlayMetric !== 'none' && (
              <span><i className="swatch swatch-ward-overlay" /> 25-Ward {WARD_OVERLAY_META[wardOverlayMetric].label}</span>
            )}
            {activeCascadeFrame && <span><i className="swatch swatch-jam" /> Traffic Spillover Jam</span>}
            {matrixMode && (
              <>
                <span><i className="swatch swatch-subway" /> TTC Subway Trains</span>
                <span><i className="swatch swatch-bus" /> TTC Buses &amp; LRT</span>
                {showSubsurface && <span><i className="swatch swatch-flow" /> Pipeline Gas Flow</span>}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
