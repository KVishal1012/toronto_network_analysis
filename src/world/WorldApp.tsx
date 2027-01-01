/**
 * ASTER Civic Twin — Citywide Toronto Daylight Civic GIS Workbench
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Box,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  FolderKanban,
  Layers,
  Moon,
  PanelLeft,
  Sparkles,
  Sun,
  User,
} from 'lucide-react';
import { worldApi } from './api';
import { AreasTab } from './components/AreasTab';
import { CivicCopilotModal } from './components/CivicCopilotModal';
import { CommandPaletteModal, type PaletteCommand } from './components/CommandPaletteModal';
import { DataFreshnessModal } from './components/DataFreshnessModal';
import { EnergyTab } from './components/EnergyTab';
import { PricingUpgradeModal } from './components/PricingUpgradeModal';
import { ProjectWatchlistModal } from './components/ProjectWatchlistModal';
import { RoadsTab, type RoadsSubTab } from './components/RoadsTab';
import { SiteDossierDrawer } from './components/SiteDossierDrawer';
import { WorkspaceAuthModal } from './components/WorkspaceAuthModal';
import { IS_ENTERPRISE_UTILITY } from './edition';
import { downloadTextFile, exportRowsToCsv } from './csvExport';
import { evaluateBylawCompliance } from './feasibility';
import {
  appStatusPillClass,
  describeAppType,
  describeScenarioType,
  formatCurrencyCAD,
} from './humanize';
import {
  COMPACT_VIEWPORT_MAX_PX,
  getInitialDrawerState,
  resolveDrawerState,
  type DrawerLayoutState,
} from './layoutHelpers';
import { formatClock, interpolateActiveVehicles, interpolatePipelineFlowPulses } from './matrixSim';
import { printNeighbourhoodBriefReport, printPreAppScreeningMemo } from './printReport';
import { SiteCompareModal } from './SiteCompareModal';
import { buildShareUrl, parseInitialUrlState, syncUrlState, type PipelineSubView, type ViewLayout } from './urlState';
import type {
  AccessibilityMode,
  AccessibilityResult,
  BasemapMode,
  BuildingsCollection,
  ByonUploadResult,
  CascadeSimulationResult,
  ChoroplethMetric,
  CivicApplicationRow,
  CivicApplicationsResponse,
  CivicEnergyFacilityRow,
  CivicEnergyResponse,
  CivicNeighbourhoodsResponse,
  CivicPermitsResponse,
  CivicProject,
  CivicProjectItem,
  CivicRoadRestrictionRow,
  CivicRoadRestrictionsResponse,
  CivicSummary,
  CivicTwinLayerCollection,
  CivicTwinLayerKey,
  CitywidePermitRow,
  CorridorAuditResult,
  EvidenceBriefResponse,
  FlyToTarget,
  IntegrityDigRippleResult,
  LiveTtcFeedResponse,
  MapBbox,
  NeighbourhoodBrief,
  ParcelAssemblyResult,
  PermitsCollection,
  PipelinesPayload,
  RenderMode3D,
  RoadClosureRippleResult,
  RoadsCollection,
  SavedScenarioItem,
  SavedSiteItem,
  SelectedEntity,
  ShadowHousingResult,
  SharedDossierResponse,
  SiteComparisonResponse,
  SiteDossier,
  SolarDatePreset,
  CivicCopilotRecord,
  TenantSummaryItem,
  TrafficCameraRow,
  TrafficCamerasResponse,
  TwinTheme,
  UnifiedSearchItem,
  WardCivicOverlayResponse,
  WardOverlayMetricKey,
  WatchRadiusResponse,
  WorkbenchTab,
  WorkspaceUser,
  ZoningCollection,
} from './types';
import type { AddressDossierResponse, DashboardPillar } from './dashboard/dashboardTypes';
import type { CivicReturnTarget } from './AppShell';
import { WorldMap2D } from './WorldMap2D';

const WorldScene3D = lazy(() =>
  import('./WorldScene3D').then((m) => ({ default: m.WorldScene3D }))
);

const SNAP_2025 = 'yonge-eglinton-2026-pilot-v1';
const WATCHLIST_KEY = 'aster-civic-watchlist-v1';
const ENV_GOOGLE_MAPS_KEY = (import.meta.env.VITE_GOOGLE_MAPS_API_KEY || '').trim();

const TORONTO_DISTRICTS: { id: string; label: string; lon: number; lat: number }[] = [
  { id: 'yonge-eglinton', label: 'Yonge & Eglinton (Midtown)', lon: -79.3984, lat: 43.7068 },
  { id: 'downtown-cn', label: 'Downtown & CN Tower', lon: -79.3871, lat: 43.6426 },
  { id: 'hospital-row', label: 'Hospital Row & UofT', lon: -79.3895, lat: 43.6596 },
  { id: 'downtown', label: 'Downtown / City Hall', lon: -79.3839, lat: 43.6534 },
  { id: 'financial', label: 'Financial District / Union', lon: -79.3814, lat: 43.6476 },
  { id: 'north-york', label: 'North York Centre', lon: -79.4134, lat: 43.7675 },
  { id: 'scarborough', label: 'Scarborough Town Centre', lon: -79.2578, lat: 43.7731 },
  { id: 'etobicoke', label: 'Etobicoke / Six Points', lon: -79.5348, lat: 43.6458 },
  { id: 'waterfront', label: 'Waterfront / Queens Quay', lon: -79.3804, lat: 43.6388 },
];

const SOLAR_DATE_CONFIG: Record<SolarDatePreset, { iso: string; offset: number; shortLabel: string }> = {
  spring_equinox: { iso: '2026-03-21', offset: -4, shortLabel: 'Mar 21' },
  summer_solstice: { iso: '2026-06-21', offset: -4, shortLabel: 'Jun 21' },
  autumn_equinox: { iso: '2026-09-21', offset: -4, shortLabel: 'Sep 21' },
  winter_solstice: { iso: '2026-12-21', offset: -5, shortLabel: 'Dec 21' },
};

const SAMPLE_ENTERPRISE_GEOJSON = {
  type: 'FeatureCollection',
  features: [
    {
      type: 'Feature',
      properties: {
        segment_id: 'BROADWAY-HP-201',
        corridor_name: 'Broadway-Roehampton High-Pressure Lateral (Customer Sample)',
        nominal_diameter_mm: 508.0,
        maop_kpa: 4800.0,
        mean_depth_of_cover_m: 2.6,
        reported_class_location: 3,
        install_year: 1994,
      },
      geometry: {
        type: 'LineString',
        coordinates: [
          [-79.3982, 43.7098],
          [-79.3941, 43.7107],
          [-79.3895, 43.7116],
        ],
      },
    },
    {
      type: 'Feature',
      properties: {
        anomaly_id: 'ILI-BROADWAY-01',
        anomaly_type: 'metal_loss_external',
        depth_pct: 58.5,
        estimated_repair_factor: 1.06,
        requires_integrity_dig: true,
      },
      geometry: { type: 'Point', coordinates: [-79.3941, 43.7107] },
    },
  ],
};

export interface WorldAppProps {
  onSwitchToDashboard?: (target?: CivicReturnTarget) => void;
  theme?: TwinTheme;
  onToggleTheme?: () => void;
}

export function WorldApp({ onSwitchToDashboard, theme: controlledTheme, onToggleTheme: controlledToggleTheme }: WorldAppProps = {}) {
  const initialUrl = useMemo(() => parseInitialUrlState(), []);

  const [layout, setLayout] = useState<ViewLayout>(initialUrl.layout ?? '2d');
  const [renderMode, setRenderMode] = useState<RenderMode3D>('architectural');
  const [activeTab, setActiveTab] = useState<WorkbenchTab>(initialUrl.tab ?? 'applications');
  const [pipelineView, setPipelineView] = useState<PipelineSubView>(initialUrl.pipelineView ?? 'apps');
  const [isCompactViewport, setIsCompactViewport] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth <= COMPACT_VIEWPORT_MAX_PX : true
  );
  const [drawerState, setDrawerState] = useState<DrawerLayoutState>(() =>
    getInitialDrawerState(
      typeof window !== 'undefined' ? window.innerWidth <= COMPACT_VIEWPORT_MAX_PX : true,
      Boolean(initialUrl.site)
    )
  );
  const { leftOpen, dossierOpen, dockBoth } = drawerState;
  const [layersMenuOpen, setLayersMenuOpen] = useState(false);
  const [hudHidden, setHudHidden] = useState(false);
  const [activityOpen, setActivityOpen] = useState(false);
  const [syncSplitCamera, setSyncSplitCamera] = useState(true);
  const [copiedShareLink, setCopiedShareLink] = useState(false);
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (leftOpen) setActivityOpen(false);
  }, [leftOpen]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setHudHidden(false);
        setCommandPaletteOpen((v) => !v);
        return;
      }
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
        if (e.key === 'Escape') {
          setSearchOpen(false);
          setCommandPaletteOpen(false);
          target?.blur();
        }
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === '/') {
        e.preventDefault();
        setHudHidden(false);
        searchInputRef.current?.focus();
      } else if (e.key === 'h' || e.key === 'H') {
        setHudHidden((v) => !v);
      } else if (e.key === 'l' || e.key === 'L') {
        setHudHidden(false);
        setLayersMenuOpen((v) => !v);
      } else if (e.key === 'p' || e.key === 'P') {
        setProjectsModalOpen((v) => !v);
      } else if (e.key === 'd' || e.key === 'D') {
        setHudHidden(false);
        setDrawerState((prev) => resolveDrawerState(prev.leftOpen ? 'close-left' : 'open-left', prev, window.innerWidth <= COMPACT_VIEWPORT_MAX_PX));
      } else if (e.key === 'Escape') {
        setLayersMenuOpen(false);
        setSearchOpen(false);
        setActivityOpen(false);
        setCommandPaletteOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Layer toggles
  const [showBuildings, setShowBuildings] = useState(true);
  const [showCitywide3DTiles, setShowCitywide3DTiles] = useState(true);
  const [showGtaLayer, setShowGtaLayer] = useState(false);
  const [basemapMode, setBasemapMode] = useState<BasemapMode>('light');
  const [showParcels, setShowParcels] = useState(true);
  const [showPlanningOverlays, setShowPlanningOverlays] = useState(false);
  const [showCoaDecisions, setShowCoaDecisions] = useState(false);
  const [showZoning, setShowZoning] = useState(false);
  const [showPlanningApps, setShowPlanningApps] = useState(true);
  const [showCitywidePermits, setShowCitywidePermits] = useState(false);
  const [choroplethMetric, setChoroplethMetric] = useState<ChoroplethMetric>(initialUrl.choro ?? 'none');
  const [showRoadRestrictions, setShowRoadRestrictions] = useState(true);
  const [showTrafficCameras, setShowTrafficCameras] = useState(true);
  const [showLiveTtc, setShowLiveTtc] = useState(() => Boolean(initialUrl.liveTtc));
  const [showEnergyFacilities, setShowEnergyFacilities] = useState(false);
  const [showRentSafe, setShowRentSafe] = useState(() => Boolean(initialUrl.civicLayers?.includes('rentsafe')));
  const [showHospitalsEr, setShowHospitalsEr] = useState(() => Boolean(initialUrl.civicLayers?.includes('hospitals_er')));
  const [showChildcare, setShowChildcare] = useState(() => Boolean(initialUrl.civicLayers?.includes('childcare')));
  const [showSchools, setShowSchools] = useState(() => Boolean(initialUrl.civicLayers?.includes('schools')));
  const [showLibraries, setShowLibraries] = useState(() => Boolean(initialUrl.civicLayers?.includes('libraries')));
  const [showAffordableHousing, setShowAffordableHousing] = useState(() => Boolean(initialUrl.civicLayers?.includes('affordable_housing')));
  const [civicTwinLayers, setCivicTwinLayers] = useState<Partial<Record<CivicTwinLayerKey, CivicTwinLayerCollection>>>({});
  const [wardOverlayMetric, setWardOverlayMetric] = useState<WardOverlayMetricKey>(initialUrl.wardOverlay ?? 'none');
  const [wardOverlayData, setWardOverlayData] = useState<WardCivicOverlayResponse | null>(null);
  const [internalTheme, setInternalTheme] = useState<TwinTheme>(() => {
    try {
      const saved = localStorage.getItem('aster-suite-theme') || localStorage.getItem('aster-twin-theme');
      if (saved === 'dark' || saved === 'light') return saved;
    } catch {
      // Ignore storage read errors
    }
    return 'dark';
  });
  const twinTheme = controlledTheme ?? internalTheme;
  const handleToggleTwinTheme = () => {
    if (controlledToggleTheme) controlledToggleTheme();
    else setInternalTheme((t) => (t === 'dark' ? 'light' : 'dark'));
  };
  const [civicDossier, setCivicDossier] = useState<AddressDossierResponse | null>(null);
  const [civicDossierLoading, setCivicDossierLoading] = useState(false);
  const [showPermits, setShowPermits] = useState(false);
  const [showSubsurface, setShowSubsurface] = useState(false);
  const [subsurfaceXray, setSubsurfaceXray] = useState(false);

  // Citywide summary & viewport bbox
  const [civicSummary, setCivicSummary] = useState<CivicSummary | null>(null);
  const [viewportBbox, setViewportBbox] = useState<MapBbox | null>(null);
  const [districtId, setDistrictId] = useState('yonge-eglinton');
  const [flyToTarget, setFlyToTarget] = useState<FlyToTarget | null>(() =>
    initialUrl.site
      ? { lon: initialUrl.site.lon, lat: initialUrl.site.lat, label: initialUrl.label || 'Shared Site', nonce: Date.now() }
      : null
  );

  // Omnibox search
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<UnifiedSearchItem[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);

  // Tab 1: Applications & Building Permits filter state
  const [appQuery, setAppQuery] = useState('');
  const [appWard, setAppWard] = useState(initialUrl.ward ?? '');
  const [appStatus, setAppStatus] = useState(initialUrl.status ?? 'Under Review');
  const [appType, setAppType] = useState(initialUrl.appType ?? '');
  const [appMapBoundsOnly, setAppMapBoundsOnly] = useState(false);
  const [appsData, setAppsData] = useState<CivicApplicationsResponse | null>(null);

  const [permitQuery, setPermitQuery] = useState('');
  const [permitType, setPermitType] = useState('');
  const [permitGroundOnly, setPermitGroundOnly] = useState(false);
  const [permitMinCost, setPermitMinCost] = useState(0);
  const [permitMapBoundsOnly, setPermitMapBoundsOnly] = useState(false);
  const [permitsData, setPermitsData] = useState<CivicPermitsResponse | null>(null);

  // Tab 2: 158 Neighbourhoods filter state & brief modal
  const [nbhdQuery, setNbhdQuery] = useState('');
  const [nbhdSortBy, setNbhdSortBy] = useState('under_review_apps');
  const [nbhdsData, setNbhdsData] = useState<CivicNeighbourhoodsResponse | null>(null);
  const [neighbourhoodBrief, setNeighbourhoodBrief] = useState<NeighbourhoodBrief | null>(null);

  // Saved Scenarios History
  const [savedScenarios, setSavedScenarios] = useState<SavedScenarioItem[]>([]);
  const [scenarioFilterType, setScenarioFilterType] = useState('');

  // Tab 3: Road Ops, Traffic Cameras & Live TTC filter state
  const [roadsSubTab, setRoadsSubTab] = useState<RoadsSubTab>('closures');
  const [roadQuery, setRoadQuery] = useState('');
  const [roadImpact, setRoadImpact] = useState('');
  const [roadSource, setRoadSource] = useState('');
  const [roadMapBoundsOnly, setRoadMapBoundsOnly] = useState(false);
  const [roadsData, setRoadsData] = useState<CivicRoadRestrictionsResponse | null>(null);
  const [camQuery, setCamQuery] = useState('');
  const [trafficCamerasData, setTrafficCamerasData] = useState<TrafficCamerasResponse | null>(null);
  const [ttcRouteFilter, setTtcRouteFilter] = useState('');
  const [liveTtcData, setLiveTtcData] = useState<LiveTtcFeedResponse | null>(null);

  // Tab 3: Energy filter state
  const [energySubTab, setEnergySubTab] = useState<'facilities' | 'ewrb'>('facilities');
  const [energyQuery, setEnergyQuery] = useState('');
  const [energyType, setEnergyType] = useState('');
  const [energyMapBoundsOnly, setEnergyMapBoundsOnly] = useState(false);
  const [energyData, setEnergyData] = useState<CivicEnergyResponse | null>(null);

  // Spatial map datasets
  const [buildings, setBuildings] = useState<BuildingsCollection | null>(null);
  const [zoning, setZoning] = useState<ZoningCollection | null>(null);
  const [roadsGraph, setRoadsGraph] = useState<RoadsCollection | null>(null);
  const [permits, setPermits] = useState<PermitsCollection | null>(null);

  // Right Site Dossier Drawer & Selection
  const [selectedEntity, setSelectedEntity] = useState<SelectedEntity | null>(null);
  const [siteDossier, setSiteDossier] = useState<SiteDossier | null>(null);
  const [selectedSitePoint, setSelectedSitePoint] = useState<{ lon: number; lat: number } | null>(null);
  const [dossierLoading, setDossierLoading] = useState(false);

  // Persistent PostGIS Civic Projects & Data Freshness Modals
  const [projects, setProjects] = useState<CivicProject[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(initialUrl.project ?? null);
  const [projectsModalOpen, setProjectsModalOpen] = useState<boolean>(Boolean(initialUrl.project));
  const [freshnessModalOpen, setFreshnessModalOpen] = useState(false);
  const [currentUser, setCurrentUser] = useState<WorkspaceUser | null>(null);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [pricingModalOpen, setPricingModalOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);

  // Track 3: Multi-Parcel Land Assembly, Shareable Client Dossier Links & 500 m Alerts
  const [assemblyMode, setAssemblyMode] = useState(false);
  const [assembledPoints, setAssembledPoints] = useState<[number, number][]>([]);
  const [parcelAssembly, setParcelAssembly] = useState<ParcelAssemblyResult | null>(null);
  const [assemblyLoading, setAssemblyLoading] = useState(false);
  const [shareLinkUrl, setShareLinkUrl] = useState<string | null>(null);
  const [sharingLink, setSharingLink] = useState(false);
  const [sharedSnapshot, setSharedSnapshot] = useState<SharedDossierResponse | null>(null);
  const [watchRadiusStatus, setWatchRadiusStatus] = useState<WatchRadiusResponse | null>(null);
  const [watchingRadius, setWatchingRadius] = useState(false);

  // Saved Watchlist
  const [watchlist, setWatchlist] = useState<SavedSiteItem[]>(() => {
    try {
      const raw = localStorage.getItem(WATCHLIST_KEY);
      return raw ? (JSON.parse(raw) as SavedSiteItem[]) : [];
    } catch {
      return [];
    }
  });
  const [selectedCompareIds, setSelectedCompareIds] = useState<string[]>([]);
  const [comparisonData, setComparisonData] = useState<SiteComparisonResponse | null>(null);

  // On-demand Simulation Tools (Shadow/Housing, 15-Min/EMS, Subsurface Utilities)
  const [pickTargetMode, setPickTargetMode] = useState<'none' | 'tower' | 'accessibility'>('none');
  const placementMode = pickTargetMode !== 'none';
  const pickModeLabel =
    pickTargetMode === 'tower'
      ? 'Click any lot on the map to choose proposed tower site'
      : pickTargetMode === 'accessibility'
        ? 'Click any point on the map to set accessibility origin'
        : null;

  const [propLon, setPropLon] = useState(-79.3988);
  const [propLat, setPropLat] = useState(43.7073);
  const [propHeight, setPropHeight] = useState(120);
  const [propWidth, setPropWidth] = useState(38);
  const [propDepth, setPropDepth] = useState(28);
  const [shadowDatePreset, setShadowDatePreset] = useState<SolarDatePreset>('spring_equinox');
  const [shadowHour, setShadowHour] = useState(12);
  const [floorToFloorM, setFloorToFloorM] = useState(3.1);
  const [avgUnitAreaM2, setAvgUnitAreaM2] = useState(65);
  const [shadowHousing, setShadowHousing] = useState<ShadowHousingResult | null>(null);

  const [accessMode, setAccessMode] = useState<AccessibilityMode>('walk');
  const [accessLon, setAccessLon] = useState(-79.3985);
  const [accessLat, setAccessLat] = useState(43.7066);
  const [accessOriginLabel, setAccessOriginLabel] = useState('Yonge & Eglinton');
  const [accessIncludeRestrictions, setAccessIncludeRestrictions] = useState(true);
  const [accessibilityResult, setAccessibilityResult] = useState<AccessibilityResult | null>(null);

  // Subsurface Pilot & BYON State
  const [tenantId, setTenantId] = useState('public_demo');
  const [tenants, setTenants] = useState<TenantSummaryItem[]>([]);
  const [pipelines, setPipelines] = useState<PipelinesPayload | null>(null);
  const [selectedSegmentId, setSelectedSegmentId] = useState('SEG-YE-EGLINTON-01');
  const [audit, setAudit] = useState<CorridorAuditResult | null>(null);
  const [byonModalOpen, setByonModalOpen] = useState(false);
  const [byonTenantInput, setByonTenantInput] = useState('utility_alpha');
  const [lastByonReceipt, setLastByonReceipt] = useState<ByonUploadResult | null>(null);
  const [digScenario, setDigScenario] = useState<IntegrityDigRippleResult | null>(null);
  const [roadScenario, setRoadScenario] = useState<RoadClosureRippleResult | null>(null);
  const [activeAnomalyId, setActiveAnomalyId] = useState<string | null>(null);
  const [cascadeResult, setCascadeResult] = useState<CascadeSimulationResult | null>(null);
  const [cascadeStepIdx, setCascadeStepIdx] = useState(0);
  const [briefModal, setBriefModal] = useState<EvidenceBriefResponse | null>(null);

  // Live 24h TTC Transit Overlay
  const [matrixMode, setMatrixMode] = useState(false);
  const [isPlaying, setIsPlaying] = useState(true);
  const [simSeconds, setSimSeconds] = useState(8 * 3600 + 15 * 60);
  const [gtfsSchedule, setGtfsSchedule] = useState<Awaited<ReturnType<typeof worldApi.getMatrixTransitSchedule>> | null>(
    null
  );
  const lastFrameRef = useRef<number | null>(null);
  const simSecondsRef = useRef<number>(simSeconds);
  simSecondsRef.current = simSeconds;

  const [sessionGoogleKey, setSessionGoogleKey] = useState<string>(() => {
    try {
      return sessionStorage.getItem('world-google-maps-key') || '';
    } catch {
      return '';
    }
  });
  const activeGoogleKey = sessionGoogleKey.trim() || ENV_GOOGLE_MAPS_KEY;

  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  function saveWatchlist(next: SavedSiteItem[]) {
    setWatchlist(next);
    try {
      localStorage.setItem(WATCHLIST_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage quota errors
    }
  }

  function handleSetSessionGoogleKey(key: string) {
    setSessionGoogleKey(key);
    try {
      if (key) sessionStorage.setItem('world-google-maps-key', key);
      else sessionStorage.removeItem('world-google-maps-key');
    } catch {
      // Ignore
    }
  }

  // Resolve optional workspace user session on startup
  useEffect(() => {
    let cancelled = false;
    worldApi
      .getAuthMe()
      .then((res) => {
        if (!cancelled) setCurrentUser(res.user);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Initial load: summary, road graph, tenants, and PostGIS project watchlists
  useEffect(() => {
    let cancelled = false;
    Promise.all([worldApi.getCivicSummary(), worldApi.getRoads(), worldApi.getTenants(), worldApi.listProjects()])
      .then(([sum, rds, tList, projList]) => {
        if (cancelled) return;
        setCivicSummary(sum);
        setRoadsGraph(rds);
        setTenants(tList);
        setProjects(projList);
        if (!activeProjectId && projList.length > 0) {
          setActiveProjectId(projList[0].project_id);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to connect to FastAPI Civic Engine (:8050)');
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Keep compact/laptop viewport (< 1560px) clear by resolving single active drawer unless Dock Both is active
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia(`(max-width: ${COMPACT_VIEWPORT_MAX_PX}px)`);
    const syncViewport = () => {
      const compact = mql.matches;
      setIsCompactViewport(compact);
      if (compact) {
        setDrawerState((prev) => resolveDrawerState('viewport-shrink', prev, compact));
      }
    };
    syncViewport();
    mql.addEventListener('change', syncViewport);
    return () => mql.removeEventListener('change', syncViewport);
  }, []);

  // Filtered Development Applications (25,760 records)
  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .queryApplications({
          q: appQuery.trim() || undefined,
          ward: appWard || undefined,
          status: appStatus || undefined,
          appType: appType || undefined,
          bbox: appMapBoundsOnly ? viewportBbox : null,
          limit: 180,
        })
        .then((res) => {
          if (!cancelled) setAppsData(res);
        })
        .catch(() => {});
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [appQuery, appWard, appStatus, appType, appMapBoundsOnly, viewportBbox]);

  // Filtered Citywide Road Restrictions (2,489 records)
  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .queryCitywideRoadRestrictions({
          q: roadQuery.trim() || undefined,
          impact: roadImpact || undefined,
          source: roadSource || undefined,
          bbox: roadMapBoundsOnly ? viewportBbox : null,
          limit: 300,
        })
        .then((res) => {
          if (!cancelled) setRoadsData(res);
        })
        .catch(() => {});
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [roadQuery, roadImpact, roadSource, roadMapBoundsOnly, viewportBbox]);

  // Filtered City of Toronto RESCU Traffic Cameras
  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .queryTrafficCameras({ q: camQuery.trim() || undefined, limit: 350 })
        .then((res) => {
          if (!cancelled) setTrafficCamerasData(res);
        })
        .catch(() => {});
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [camQuery]);

  // Real-Time TTC GTFS-RT Vehicles & Service Alerts (auto-poll when visible)
  useEffect(() => {
    const active = showLiveTtc || (activeTab === 'roads' && roadsSubTab === 'ttc');
    if (!active) return;
    let cancelled = false;
    const loadLive = (force = false) => {
      worldApi
        .getLiveTtc({ routeId: ttcRouteFilter || undefined, forceRefresh: force })
        .then((res) => {
          if (!cancelled) setLiveTtcData(res);
        })
        .catch(() => {});
    };
    loadLive(false);
    const id = window.setInterval(() => loadLive(true), 25000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [showLiveTtc, activeTab, roadsSubTab, ttcRouteFilter]);

  // Load requested Toronto Civic Intelligence layers lazily & cache them locally
  useEffect(() => {
    const enabled: CivicTwinLayerKey[] = [];
    if (showRentSafe) enabled.push('rentsafe');
    if (showHospitalsEr) enabled.push('hospitals_er');
    if (showChildcare) enabled.push('childcare');
    if (showSchools) enabled.push('schools');
    if (showLibraries) enabled.push('libraries');
    if (showAffordableHousing) enabled.push('affordable_housing');
    const missing = enabled.filter((k) => !civicTwinLayers[k]);
    if (missing.length === 0) return;

    let cancelled = false;
    worldApi
      .getCivicTwinLayers(missing, null, 4000)
      .then((res) => {
        if (!cancelled && res?.layers) {
          setCivicTwinLayers((prev) => ({ ...prev, ...res.layers }));
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [
    showRentSafe,
    showHospitalsEr,
    showChildcare,
    showSchools,
    showLibraries,
    showAffordableHousing,
    civicTwinLayers,
  ]);

  // Hydrate unified Civic Life & Nearby Services Dossier whenever a site is inspected
  useEffect(() => {
    if (!siteDossier) {
      setCivicDossier(null);
      setCivicDossierLoading(false);
      return;
    }
    let cancelled = false;
    setCivicDossierLoading(true);
    worldApi
      .getPointCivicDossier(siteDossier.lon, siteDossier.lat, siteDossier.matched_address)
      .then((res) => {
        if (!cancelled) setCivicDossier(res);
      })
      .catch(() => {
        if (!cancelled) setCivicDossier(null);
      })
      .finally(() => {
        if (!cancelled) setCivicDossierLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [siteDossier?.lon, siteDossier?.lat, siteDossier?.matched_address]);

  // Lazy-load 25-Ward Civic Metric Overlay when user enables a 3D/2D ward metric
  useEffect(() => {
    if (wardOverlayMetric === 'none' || wardOverlayData) return;
    let cancelled = false;
    worldApi
      .getWardCivicMetricOverlay()
      .then((res) => {
        if (!cancelled) setWardOverlayData(res);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [wardOverlayMetric, wardOverlayData]);

  useEffect(() => {
    try {
      localStorage.setItem('aster-twin-theme', twinTheme);
    } catch {
      // Ignore
    }
  }, [twinTheme]);

  // Filtered Citywide Municipal Energy Facilities & EWRB Cohorts
  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .queryCitywideEnergy({
          q: energyQuery.trim() || undefined,
          propertyType: energyType || undefined,
          bbox: energyMapBoundsOnly ? viewportBbox : null,
        })
        .then((res) => {
          if (!cancelled) setEnergyData(res);
        })
        .catch(() => {});
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [energyQuery, energyType, energyMapBoundsOnly, viewportBbox]);

  // Citywide 3D Buildings synced to viewport for 3D scene / CSA Z662 subsurface mode (2D uses MVT)
  useEffect(() => {
    if (!showBuildings && !showSubsurface) return;
    if (layout === '2d' && !showSubsurface) return;
    let cancelled = false;
    if (showSubsurface) {
      Promise.all([
        worldApi.getBuildings(SNAP_2025, selectedSegmentId, tenantId),
        worldApi.getPermits(selectedSegmentId, tenantId, true),
      ])
        .then(([bldgs, perms]) => {
          if (cancelled) return;
          setBuildings(bldgs);
          setPermits(perms);
        })
        .catch(() => {});
    } else if (viewportBbox) {
      worldApi
        .getCitywideBuildings(viewportBbox, 2500)
        .then((res) => {
          if (!cancelled && !res.zoom_required) {
            setBuildings(res);
          }
        })
        .catch(() => {});
    }
    return () => {
      cancelled = true;
    };
  }, [layout, viewportBbox, showBuildings, showSubsurface, selectedSegmentId, tenantId]);

  // Citywide Zoning GeoJSON synced for 3D scene when enabled (2D uses MVT)
  useEffect(() => {
    if (!showZoning || layout === '2d' || !viewportBbox) return;
    let cancelled = false;
    worldApi
      .getZoning(viewportBbox)
      .then((res) => {
        if (!cancelled) setZoning(res);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [layout, showZoning, viewportBbox]);

  // Subsurface Utilities data only loaded when Subsurface layer or Utilities drawer is enabled
  useEffect(() => {
    if (!showSubsurface) return;
    let cancelled = false;
    worldApi
      .getPipelines(tenantId)
      .then((pipes) => {
        if (cancelled) return;
        setPipelines(pipes);
        const sid =
          pipes.features.some((f) => f.properties.segment_id === selectedSegmentId)
            ? selectedSegmentId
            : pipes.features[0]?.properties.segment_id;
        if (sid) {
          setSelectedSegmentId(sid);
          return worldApi.getCorridorAudit(sid, tenantId);
        }
        return null;
      })
      .then((aud) => {
        if (!cancelled && aud) setAudit(aud);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [showSubsurface, tenantId, selectedSegmentId]);

  // Lazy-load TTC GTFS schedule when Live 24h TTC overlay is turned ON
  useEffect(() => {
    if (!matrixMode || gtfsSchedule) return;
    worldApi.getMatrixTransitSchedule().then(setGtfsSchedule).catch(() => {});
  }, [matrixMode, gtfsSchedule]);

  useEffect(() => {
    if (!matrixMode || !isPlaying) {
      lastFrameRef.current = null;
      return;
    }
    let rafId = 0;
    let lastEmit = 0;
    const tick = (now: number) => {
      if (lastFrameRef.current === null) lastFrameRef.current = now;
      const dtSec = Math.min(0.25, (now - lastFrameRef.current) / 1000);
      lastFrameRef.current = now;
      const nextSec = (simSecondsRef.current + dtSec * 30) % 86400;
      simSecondsRef.current = nextSec;
      if (now - lastEmit >= 66) {
        lastEmit = now;
        setSimSeconds(nextSec);
      }
      rafId = requestAnimationFrame(tick);
    };
    rafId = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(rafId);
      lastFrameRef.current = null;
    };
  }, [matrixMode, isPlaying]);

  // Debounced Omnibox unified search
  useEffect(() => {
    const q = searchQuery.trim();
    if (q.length < 2) {
      setSearchResults([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .search(q, tenantId, 10)
        .then((items) => {
          if (!cancelled) {
            setSearchResults(items);
            setSearchOpen(true);
          }
        })
        .catch(() => {});
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [searchQuery, tenantId]);

  const activeVehicles = useMemo(
    () => (matrixMode && gtfsSchedule ? interpolateActiveVehicles(gtfsSchedule.trajectories, simSeconds) : []),
    [matrixMode, gtfsSchedule, simSeconds]
  );

  const appTileFilterQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (appStatus) p.set('status', appStatus);
    if (appWard) p.set('ward', appWard);
    if (appType) p.set('app_type', appType);
    return p.toString();
  }, [appStatus, appWard, appType]);

  const flowPulses = useMemo(
    () =>
      matrixMode && showSubsurface
        ? interpolatePipelineFlowPulses(pipelines, simSeconds, digScenario?.segment_id ?? cascadeResult?.segment_id ?? null)
        : [],
    [matrixMode, showSubsurface, pipelines, simSeconds, digScenario, cascadeResult]
  );

  const permitTileFilterQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (permitType) p.set('permit_type', permitType);
    if (permitGroundOnly) p.set('ground_disturbance', 'true');
    return p.toString();
  }, [permitType, permitGroundOnly]);

  // URL Deep-Link Synchronization + initial site / shared dossier hydration
  useEffect(() => {
    const activeCivicKeys: CivicTwinLayerKey[] = [];
    if (showRentSafe) activeCivicKeys.push('rentsafe');
    if (showHospitalsEr) activeCivicKeys.push('hospitals_er');
    if (showChildcare) activeCivicKeys.push('childcare');
    if (showSchools) activeCivicKeys.push('schools');
    if (showLibraries) activeCivicKeys.push('libraries');
    if (showAffordableHousing) activeCivicKeys.push('affordable_housing');

    syncUrlState({
      tab: activeTab,
      layout,
      pipelineView,
      site: selectedSitePoint,
      label: flyToTarget?.label ?? initialUrl.label ?? null,
      status: appStatus,
      ward: appWard,
      appType,
      choro: choroplethMetric,
      project: activeProjectId,
      share: sharedSnapshot?.share_id ?? initialUrl.share ?? null,
      civicLayers: activeCivicKeys,
      wardOverlay: wardOverlayMetric,
      liveTtc: showLiveTtc,
      fromPillar: initialUrl.fromPillar ?? null,
    });
  }, [
    activeTab,
    layout,
    pipelineView,
    selectedSitePoint,
    flyToTarget?.label,
    appStatus,
    appWard,
    appType,
    choroplethMetric,
    activeProjectId,
    sharedSnapshot,
    showRentSafe,
    showHospitalsEr,
    showChildcare,
    showSchools,
    showLibraries,
    showAffordableHousing,
    wardOverlayMetric,
    showLiveTtc,
  ]);

  useEffect(() => {
    if (initialUrl.share) {
      worldApi
        .getSharedDossier(initialUrl.share)
        .then((snap) => {
          setSharedSnapshot(snap);
          setSiteDossier(snap.payload.dossier);
          setParcelAssembly(snap.payload.assembly ?? null);
          setSelectedSitePoint({ lon: snap.lon, lat: snap.lat });
          setFlyToTarget({ lon: snap.lon, lat: snap.lat, label: snap.title, nonce: Date.now() });
          setDrawerState((prev) => resolveDrawerState('open-dossier', prev, window.innerWidth <= COMPACT_VIEWPORT_MAX_PX));
        })
        .catch((err: unknown) => {
          setError(err instanceof Error ? err.message : 'Unable to load shared client dossier');
        });
      return;
    }
    const startSite = initialUrl.site ?? { lon: -79.3984, lat: 43.7068 };
    const shouldOpenDossierNow = Boolean(initialUrl.site) || window.innerWidth > COMPACT_VIEWPORT_MAX_PX;
    void inspectSiteAt(startSite.lon, startSite.lat, null, { openDrawer: shouldOpenDossierNow });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Filtered Citywide Active Building Permits (192k geocoded rows)
  useEffect(() => {
    if (activeTab !== 'applications' || pipelineView !== 'permits') return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .queryCitywidePermits({
          q: permitQuery.trim() || undefined,
          permitType: permitType || undefined,
          groundDisturbanceOnly: permitGroundOnly,
          minCost: permitMinCost > 0 ? permitMinCost : undefined,
          bbox: permitMapBoundsOnly ? viewportBbox : null,
          limit: 150,
        })
        .then((res) => {
          if (!cancelled) setPermitsData(res);
        })
        .catch(() => {});
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeTab, pipelineView, permitQuery, permitType, permitGroundOnly, permitMinCost, permitMapBoundsOnly, viewportBbox]);

  // Filtered 158 Toronto Neighbourhoods
  useEffect(() => {
    if (activeTab !== 'neighbourhoods') return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      worldApi
        .listNeighbourhoods(nbhdQuery.trim() || undefined, nbhdSortBy)
        .then((res) => {
          if (!cancelled) setNbhdsData(res);
        })
        .catch(() => {});
    }, 160);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeTab, nbhdQuery, nbhdSortBy]);

  function refreshScenarioHistory(typeFilter = scenarioFilterType) {
    worldApi
      .listScenarios(typeFilter || undefined, 25)
      .then(setSavedScenarios)
      .catch(() => {});
  }

  useEffect(() => {
    if (activeTab === 'tools') {
      refreshScenarioHistory(scenarioFilterType);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab, scenarioFilterType]);

  const activeCascadeFrame = cascadeResult ? cascadeResult.steps[cascadeStepIdx] ?? cascadeResult.steps[0] : null;
  const activeRipple: RoadClosureRippleResult | null = digScenario ? digScenario.surface_ripple : roadScenario;
  const disabledEdgeIds: number[] = activeRipple
    ? activeRipple.disabled_edge_ids
    : cascadeResult
      ? [cascadeResult.coupled_surface_edge_id]
      : [];

  async function inspectSiteAt(
    lon: number,
    lat: number,
    featureId?: string | null,
    options?: { openDrawer?: boolean }
  ) {
    const shouldOpen = options?.openDrawer ?? true;
    setSelectedSitePoint({ lon, lat });
    setShareLinkUrl(null);
    setWatchRadiusStatus(null);
    if (shouldOpen) {
      setDrawerState((prev) => resolveDrawerState('open-dossier', prev, isCompactViewport));
    }
    setDossierLoading(true);
    setError(null);
    try {
      const dossier = await worldApi.getSiteDossier(lon, lat, featureId);
      setSiteDossier(dossier);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to resolve site dossier');
    } finally {
      setDossierLoading(false);
    }
  }

  async function runParcelAssemblyFromPoints(points: [number, number][]) {
    if (points.length === 0) {
      setParcelAssembly(null);
      return;
    }
    setAssemblyLoading(true);
    setError(null);
    try {
      const res = await worldApi.computeParcelAssembly({ points });
      setParcelAssembly(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to assemble parcels');
    } finally {
      setAssemblyLoading(false);
    }
  }

  function handleToggleAssemblyMode() {
    setAssemblyMode((prev) => {
      const next = !prev;
      if (next) {
        if (layout === '3d') setLayout('2d');
        setShowParcels(true);
        if (siteDossier && assembledPoints.length === 0) {
          const seedPts: [number, number][] = [[siteDossier.lon, siteDossier.lat]];
          setAssembledPoints(seedPts);
          void runParcelAssemblyFromPoints(seedPts);
        }
      }
      return next;
    });
  }

  function handleClearAssembly() {
    setAssemblyMode(false);
    setAssembledPoints([]);
    setParcelAssembly(null);
  }

  async function handleRemoveAssembledParcel(parcelId: string) {
    if (!parcelAssembly) return;
    const remainingIds = parcelAssembly.parcels
      .filter((p) => p.parcel_id !== parcelId)
      .map((p) => p.parcel_id);
    if (remainingIds.length === 0) {
      handleClearAssembly();
      return;
    }
    setAssemblyLoading(true);
    try {
      const res = await worldApi.computeParcelAssembly({ parcel_ids: remainingIds });
      setParcelAssembly(res);
      setAssembledPoints(res.parcels.map((p) => [p.lon, p.lat]));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to update assembly');
    } finally {
      setAssemblyLoading(false);
    }
  }

  function handleMapInspectOrAssemble(lon: number, lat: number, featureId?: string | null) {
    if (assemblyMode) {
      const nextPts: [number, number][] = [...assembledPoints, [lon, lat] as [number, number]].slice(0, 6);
      setAssembledPoints(nextPts);
      void runParcelAssemblyFromPoints(nextPts);
      return;
    }
    void inspectSiteAt(lon, lat, featureId);
  }

  async function handleShareClientLink() {
    if (!siteDossier) return;
    setSharingLink(true);
    setError(null);
    try {
      const title =
        siteDossier.matched_address ||
        `Toronto Site (${siteDossier.lat.toFixed(4)}, ${siteDossier.lon.toFixed(4)})`;
      const brand = currentUser
        ? {
            firmName: currentUser.brand_display_name || currentUser.org_name,
            preparedBy: currentUser.display_name,
            logoUrl: currentUser.brand_logo_url,
            accentHex: currentUser.brand_accent_hex,
          }
        : {};
      const snap = await worldApi.createSharedDossier({
        title,
        lon: siteDossier.lon,
        lat: siteDossier.lat,
        payload: {
          dossier: siteDossier,
          assembly: parcelAssembly,
        },
        brand,
      });
      const url = `${window.location.origin}/world.html?share=${encodeURIComponent(snap.share_id)}`;
      setShareLinkUrl(url);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(url).catch(() => {});
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to create shareable client dossier link');
    } finally {
      setSharingLink(false);
    }
  }

  async function handleWatchRadius() {
    if (!siteDossier) return;
    setWatchingRadius(true);
    setError(null);
    try {
      const label =
        siteDossier.matched_address ||
        `Toronto Site (${siteDossier.lat.toFixed(4)}, ${siteDossier.lon.toFixed(4)})`;
      const res = await worldApi.watchSiteRadius({
        lon: siteDossier.lon,
        lat: siteDossier.lat,
        label,
        radius_m: 500,
        frequency: 'weekly',
      });
      setWatchRadiusStatus(res);
      await refreshProjects();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to configure 500 m alert watch');
    } finally {
      setWatchingRadius(false);
    }
  }

  async function refreshProjects() {
    try {
      const list = await worldApi.listProjects();
      setProjects(list);
    } catch {
      // Ignore background refresh error
    }
  }

  async function handleCreateProject(payload: {
    name: string;
    description: string;
    ward_focus: string | null;
    visibility?: 'team' | 'org' | 'private';
    alert_frequency?: 'none' | 'weekly' | 'daily';
  }) {
    setBusyAction(`Creating project "${payload.name}"…`);
    try {
      const created = await worldApi.createProject(payload);
      await refreshProjects();
      setActiveProjectId(created.project_id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to create project');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDeleteProject(projectId: string) {
    setBusyAction('Deleting project…');
    try {
      await worldApi.deleteProject(projectId);
      const list = await worldApi.listProjects();
      setProjects(list);
      if (activeProjectId === projectId) {
        setActiveProjectId(list[0]?.project_id ?? null);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to delete project');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDeleteProjectItem(projectId: string, itemId: string) {
    try {
      await worldApi.deleteProjectItem(projectId, itemId);
      await refreshProjects();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to remove project item');
    }
  }

  async function handleSaveSiteToProject(args: { projectId?: string; newProjectName?: string; notes: string }) {
    if (!siteDossier) return;
    setBusyAction('Pinning site to PostGIS project…');
    try {
      let pid = args.projectId;
      if (!pid) {
        const created = await worldApi.createProject({
          name: args.newProjectName || `${siteDossier.neighbourhood_name || siteDossier.ward_name || 'Toronto'} Watch`,
          description: 'Created from Toronto Civic Twin Site Dossier',
          ward_focus: siteDossier.ward_name,
        });
        pid = created.project_id;
      }
      await worldApi.addProjectItem(pid, {
        item_type: 'site',
        label: siteDossier.matched_address || `Toronto Site (${siteDossier.lat.toFixed(4)}, ${siteDossier.lon.toFixed(4)})`,
        subtitle: `${siteDossier.neighbourhood_name ? `${siteDossier.neighbourhood_name} · ` : ''}${siteDossier.zoning.zn_zone || 'Outside Zoning'}`,
        lon: siteDossier.lon,
        lat: siteDossier.lat,
        ref_id: siteDossier.building?.feature_id || null,
        notes: args.notes,
        metrics: {
          zoning: siteDossier.zoning.zn_zone,
          height_cap_m: siteDossier.zoning.height_cap_m,
          building_height_m: siteDossier.building?.max_height_m ?? null,
        },
      });
      await refreshProjects();
      setActiveProjectId(pid);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to pin site to project');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveNeighbourhoodToProject(brief: NeighbourhoodBrief) {
    setBusyAction(`Pinning ${brief.area_name} to project…`);
    try {
      let pid = activeProjectId || projects[0]?.project_id;
      if (!pid) {
        const created = await worldApi.createProject({
          name: `${brief.area_name} Watchlist`,
          description: 'Toronto Neighbourhood Brief Watchlist',
        });
        pid = created.project_id;
      }
      await worldApi.addProjectItem(pid, {
        item_type: 'neighbourhood',
        label: `${brief.area_name} (#${brief.area_code})`,
        subtitle: `${brief.under_review_apps} under review · $${brief.est_const_cost_m.toLocaleString()}M permits`,
        lon: brief.centroid_lon,
        lat: brief.centroid_lat,
        ref_id: brief.area_code,
        notes: `Saved from Neighbourhood Executive Brief (${brief.active_permits.toLocaleString()} active permits).`,
      });
      await refreshProjects();
      setActiveProjectId(pid);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to pin neighbourhood');
    } finally {
      setBusyAction(null);
    }
  }

  function handleInspectProjectItem(item: CivicProjectItem) {
    setFlyToTarget({ lon: item.lon, lat: item.lat, label: item.label, nonce: Date.now() });
    if (item.item_type === 'neighbourhood' && item.ref_id) {
      void handleOpenNeighbourhoodBrief(item.ref_id);
    } else {
      void inspectSiteAt(item.lon, item.lat, item.ref_id);
    }
  }

  function handleCopyProjectShareLink(projectId: string) {
    const shareUrl = buildShareUrl({
      tab: activeTab,
      layout,
      pipelineView,
      site: selectedSitePoint,
      label: flyToTarget?.label ?? initialUrl.label ?? null,
      status: appStatus,
      ward: appWard,
      appType,
      choro: choroplethMetric,
      project: projectId,
    });
    navigator.clipboard?.writeText(shareUrl).then(() => {
      setCopiedShareLink(true);
      window.setTimeout(() => setCopiedShareLink(false), 2000);
    }).catch(() => {});
  }

  function handleAuthChanged(user: WorkspaceUser | null) {
    setCurrentUser(user);
    void refreshProjects();
  }

  function handleApplyCopilotAction(action: Record<string, unknown>) {
    const type = String(action.type || '');
    if (type === 'compare' && Array.isArray(action.sites)) {
      const sites = action.sites as Array<{ lon: number; lat: number; label?: string }>;
      setBusyAction(`Comparing ${sites.length} Toronto sites…`);
      worldApi
        .compareCivicSites(sites)
        .then(setComparisonData)
        .catch((err: unknown) => setError(err instanceof Error ? err.message : 'Unable to compare sites'))
        .finally(() => setBusyAction(null));
    } else if (type === 'choropleth') {
      setActiveTab('neighbourhoods');
      setChoroplethMetric((action.metric as ChoroplethMetric) || 'under_review_apps');
      setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
    } else if (type === 'open_tab') {
      const sub = (action.roadsSubTab as RoadsSubTab) || 'closures';
      setActiveTab('roads');
      setRoadsSubTab(sub);
      if (sub === 'cameras') setShowTrafficCameras(true);
      if (sub === 'ttc') setShowLiveTtc(true);
      setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
    } else if (type === 'open_permits') {
      setActiveTab('applications');
      setPipelineView('permits');
      setShowCitywidePermits(true);
      if (typeof action.groundDisturbanceOnly === 'boolean') {
        setPermitGroundOnly(action.groundDisturbanceOnly);
      }
      setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
    } else if (type === 'filter_apps') {
      setActiveTab('applications');
      setPipelineView('apps');
      setShowPlanningApps(true);
      if (typeof action.ward === 'string') setAppWard(action.ward);
      if (typeof action.status === 'string') setAppStatus(action.status);
      if (typeof action.appType === 'string') setAppType(action.appType);
      setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
    } else if (type === 'inspect_site' && typeof action.lon === 'number' && typeof action.lat === 'number') {
      setFlyToTarget({
        lon: action.lon,
        lat: action.lat,
        label: String(action.label || 'Selected Site'),
        nonce: Date.now(),
      });
      void inspectSiteAt(action.lon, action.lat, null);
    }
  }

  function handleInspectCopilotRecord(rec: CivicCopilotRecord) {
    setFlyToTarget({ lon: rec.lon, lat: rec.lat, label: rec.label, nonce: Date.now() });
    if (rec.kind === 'neighbourhood' && rec.ref_id) {
      void handleOpenNeighbourhoodBrief(rec.ref_id);
    } else {
      void inspectSiteAt(rec.lon, rec.lat, rec.ref_id ?? null);
    }
  }

  function handleSelectDistrict(id: string) {
    setDistrictId(id);
    const d = TORONTO_DISTRICTS.find((x) => x.id === id);
    if (!d) return;
    setFlyToTarget({ lon: d.lon, lat: d.lat, label: d.label, nonce: Date.now() });
  }

  function handlePickSearchResult(item: UnifiedSearchItem) {
    setSearchOpen(false);
    setSearchQuery(item.label);
    setFlyToTarget({ lon: item.lon, lat: item.lat, label: item.label, nonce: Date.now() });
    if (item.kind === 'planning') setShowPlanningApps(true);
    if (item.kind === 'energy') setShowEnergyFacilities(true);
    if (item.kind.startsWith('gta_')) setShowGtaLayer(true);
    void inspectSiteAt(item.lon, item.lat, null);
  }

  const paletteCommands: PaletteCommand[] = useMemo(
    () => [
      {
        id: 'view-2d',
        group: 'Views',
        label: 'Switch to 2D Map',
        subtitle: 'Vector map with 498k property boundaries & MVT layers',
        keywords: '2d map planimetric',
        run: () => setLayout('2d'),
      },
      {
        id: 'view-3d',
        group: 'Views',
        label: 'Switch to 3D View',
        subtitle: 'Citywide OGC 3D Tiles 1.1 & solar shadow simulation',
        keywords: '3d cesium tiles solar shadows',
        run: () => setLayout('3d'),
      },
      {
        id: 'view-split',
        group: 'Views',
        label: 'Switch to Split 2D + 3D View',
        subtitle: 'Synchronized 3D massing & 2D planning plan side by side',
        keywords: 'split compare side by side',
        run: () => setLayout('split'),
      },
      {
        id: 'layer-parcels',
        group: 'Layers',
        label: `${showParcels ? 'Hide' : 'Show'} Property Boundaries (498k)`,
        subtitle: 'Toggle City of Toronto cadastral parcel boundaries',
        keywords: 'parcels cadastral lots boundary',
        run: () => setShowParcels((v) => !v),
      },
      {
        id: 'layer-overlays',
        group: 'Layers',
        label: `${showPlanningOverlays ? 'Hide' : 'Show'} Regulatory Overlays`,
        subtitle: 'MTSA, Secondary Plans, HCD, Heritage, SASP & Ravine RNFP',
        keywords: 'overlays mtsa heritage ravine secondary plan',
        run: () => setShowPlanningOverlays((v) => !v),
      },
      {
        id: 'layer-coa',
        group: 'Layers',
        label: `${showCoaDecisions ? 'Hide' : 'Show'} CoA Precedents (35k)`,
        subtitle: 'Committee of Adjustment minor variance approvals & refusals',
        keywords: 'coa committee of adjustment variance precedents',
        run: () => setShowCoaDecisions((v) => !v),
      },
      {
        id: 'layer-gta',
        group: 'Layers',
        label: `${showGtaLayer ? 'Hide' : 'Show'} GTA 25 Municipalities & Filings`,
        subtitle: 'Brampton OPA/ZBA, Milton applications & 839k GTA addresses',
        keywords: 'gta regional brampton milton vaughan markham mississauga',
        run: () => setShowGtaLayer((v) => !v),
      },
      {
        id: 'workflow-assemble',
        group: 'Workflows',
        label: 'Multi-Parcel Land Assembly Mode',
        subtitle: 'Combine adjacent cadastral parcels into one lot envelope',
        keywords: 'assemble merge union parcels land assembly',
        run: () => handleToggleAssemblyMode(),
      },
      {
        id: 'workflow-copilot',
        group: 'Workflows',
        label: 'Open Ask Civic Twin Copilot',
        subtitle: 'Natural-language spatial lookup over Toronto PostGIS',
        keywords: 'copilot ask ai question query',
        run: () => setCopilotOpen(true),
      },
      {
        id: 'workflow-projects',
        group: 'Workflows',
        label: 'Open Projects & Watchlists',
        subtitle: 'Manage saved team sites & 500 m alert folders',
        keywords: 'projects watchlist saved alerts',
        run: () => setProjectsModalOpen(true),
      },
      {
        id: 'hub-ye',
        group: 'GTA Hubs',
        label: 'Jump to Yonge & Eglinton (Midtown)',
        subtitle: 'Toronto Growth Centre · Eglinton Crosstown',
        keywords: 'yonge eglinton midtown toronto',
        run: () => {
          setFlyToTarget({ lon: -79.3984, lat: 43.7068, label: 'Yonge & Eglinton', nonce: Date.now() });
          void inspectSiteAt(-79.3984, 43.7068, null);
        },
      },
      {
        id: 'hub-brampton',
        group: 'GTA Hubs',
        label: 'Jump to Brampton Downtown (Peel)',
        subtitle: '1,457 OPA/ZBA & Subdivision filings · 253k addresses',
        keywords: 'brampton peel gta',
        run: () => {
          setShowGtaLayer(true);
          setFlyToTarget({ lon: -79.7624, lat: 43.6858, label: 'Brampton Downtown', nonce: Date.now() });
          void inspectSiteAt(-79.7624, 43.6858, null);
        },
      },
      {
        id: 'hub-milton',
        group: 'GTA Hubs',
        label: 'Jump to Milton Downtown (Halton)',
        subtitle: '374 Development Applications · 46k addresses',
        keywords: 'milton halton gta',
        run: () => {
          setShowGtaLayer(true);
          setFlyToTarget({ lon: -79.8829, lat: 43.5183, label: 'Milton Downtown', nonce: Date.now() });
          void inspectSiteAt(-79.8829, 43.5183, null);
        },
      },
      {
        id: 'hub-vaughan',
        group: 'GTA Hubs',
        label: 'Jump to Vaughan Metropolitan Centre (York)',
        subtitle: 'York Region boundary & 431k regional addresses',
        keywords: 'vaughan york centre vmc gta',
        run: () => {
          setShowGtaLayer(true);
          setFlyToTarget({ lon: -79.5276, lat: 43.7942, label: 'Vaughan Metropolitan Centre', nonce: Date.now() });
          void inspectSiteAt(-79.5276, 43.7942, null);
        },
      },
      {
        id: 'hub-markham',
        group: 'GTA Hubs',
        label: 'Jump to Markham Centre (York)',
        subtitle: 'York Region boundary & regional address search',
        keywords: 'markham york gta',
        run: () => {
          setShowGtaLayer(true);
          setFlyToTarget({ lon: -79.3268, lat: 43.8561, label: 'Markham Centre', nonce: Date.now() });
          void inspectSiteAt(-79.3268, 43.8561, null);
        },
      },
    ],
    [showParcels, showPlanningOverlays, showCoaDecisions, showGtaLayer, layout, siteDossier, assembledPoints]
  );

  function handleClickApplicationRow(app: CivicApplicationRow) {
    setFlyToTarget({ lon: app.lon, lat: app.lat, label: app.address || app.application_num, nonce: Date.now() });
    setShowPlanningApps(true);
    setSelectedEntity({ kind: 'planning_app', data: app });
    void inspectSiteAt(app.lon, app.lat, null);
  }

  function handleClickPermitRow(perm: CitywidePermitRow) {
    if (perm.lon === undefined || perm.lat === undefined) return;
    setFlyToTarget({ lon: perm.lon, lat: perm.lat, label: perm.address || perm.permit_num, nonce: Date.now() });
    setShowCitywidePermits(true);
    void inspectSiteAt(perm.lon, perm.lat, null);
  }

  async function handleOpenNeighbourhoodBrief(areaCode: string) {
    setBusyAction('Loading Toronto Neighbourhood Executive Brief…');
    setError(null);
    try {
      const brief = await worldApi.getNeighbourhoodBrief(areaCode);
      setNeighbourhoodBrief(brief);
      setFlyToTarget({ lon: brief.centroid_lon, lat: brief.centroid_lat, label: brief.area_name, nonce: Date.now() });
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to load neighbourhood brief');
    } finally {
      setBusyAction(null);
    }
  }

  function handleCopyShareLink() {
    const shareUrl = buildShareUrl({
      tab: activeTab,
      layout,
      pipelineView,
      site: selectedSitePoint,
      label: flyToTarget?.label ?? initialUrl.label ?? null,
      status: appStatus,
      ward: appWard,
      appType,
      choro: choroplethMetric,
      project: activeProjectId,
    });
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(shareUrl).then(() => {
        setCopiedShareLink(true);
        window.setTimeout(() => setCopiedShareLink(false), 2000);
      }).catch(() => {});
    }
  }

  async function handleReplayScenario(item: SavedScenarioItem) {
    const a = item.assumptions || {};
    const lon = Number(a.lon);
    const lat = Number(a.lat);
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) return;
    setFlyToTarget({ lon, lat, label: item.title, nonce: Date.now() });
    if (item.scenario_type === 'shadow_housing') {
      const h = Number(a.height_m || 120);
      const w = Number(a.width_m || 38);
      const d = Number(a.depth_m || 28);
      const dp = (String(a.date_preset || 'spring_equinox') as SolarDatePreset);
      const hr = Number(a.selected_hour || 12);
      setPropLon(lon);
      setPropLat(lat);
      setPropHeight(h);
      setPropWidth(w);
      setPropDepth(d);
      setShadowDatePreset(dp);
      setShadowHour(hr);
      setBusyAction(`Replaying ${item.title}…`);
      try {
        const res = await worldApi.runShadowHousing({
          lon,
          lat,
          width_m: w,
          depth_m: d,
          height_m: h,
          label: item.title,
          date_preset: dp,
          selected_hour: hr,
          persist: false,
        });
        setShadowHousing(res);
        setSimSeconds(hr * 3600);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Replay failed');
      } finally {
        setBusyAction(null);
      }
    } else if (item.scenario_type === 'accessibility_isochrone') {
      const modeVal = (String(a.mode || 'walk') as AccessibilityMode);
      const incRr = a.include_road_restrictions !== false;
      const modMin = Number(a.minute_of_day || 495);
      setAccessLon(lon);
      setAccessLat(lat);
      setAccessOriginLabel(item.title);
      setAccessMode(modeVal);
      setAccessIncludeRestrictions(incRr);
      setBusyAction(`Replaying ${item.title}…`);
      try {
        const res = await worldApi.runAccessibility({
          lon,
          lat,
          origin_label: item.title,
          mode: modeVal,
          include_road_restrictions: incRr,
          minute_of_day: modMin,
          persist: false,
        });
        setAccessibilityResult(res);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : 'Replay failed');
      } finally {
        setBusyAction(null);
      }
    }
  }

  function handleClickRoadRow(rr: CivicRoadRestrictionRow) {
    setFlyToTarget({ lon: rr.lon, lat: rr.lat, label: rr.road, nonce: Date.now() });
    setShowRoadRestrictions(true);
    setSelectedEntity({
      kind: 'restriction',
      data: { ...rr, matched_edge_ids: [], date_window: 'Archived City feed' },
    });
    void inspectSiteAt(rr.lon, rr.lat, null);
  }

  function handleClickEnergyRow(fac: CivicEnergyFacilityRow) {
    setFlyToTarget({ lon: fac.lon, lat: fac.lat, label: fac.name, nonce: Date.now() });
    setShowEnergyFacilities(true);
    setSelectedEntity({ kind: 'energy_facility', data: fac });
    void inspectSiteAt(fac.lon, fac.lat, null);
  }

  function handlePickCoordinate(lon: number, lat: number) {
    if (pickTargetMode === 'accessibility') {
      setAccessLon(lon);
      setAccessLat(lat);
      setAccessOriginLabel(`Picked (${lon.toFixed(4)}, ${lat.toFixed(4)})`);
    } else {
      setPropLon(lon);
      setPropLat(lat);
    }
    setPickTargetMode('none');
  }

  async function handleRunShadowHousing(overrideLon?: number, overrideLat?: number) {
    const lon = overrideLon ?? propLon;
    const lat = overrideLat ?? propLat;
    setBusyAction('Computing 3D Cast Shadows & Housing Yield…');
    setError(null);
    try {
      const res = await worldApi.runShadowHousing({
        lon,
        lat,
        width_m: propWidth,
        depth_m: propDepth,
        height_m: propHeight,
        label: siteDossier?.matched_address ? `Proposed Massing @ ${siteDossier.matched_address}` : 'Proposed Tower Study',
        date_preset: shadowDatePreset,
        selected_hour: shadowHour,
        floor_to_floor_m: floorToFloorM,
        avg_unit_area_m2: avgUnitAreaM2,
        tenant_id: tenantId,
      });
      setShadowHousing(res);
      setSimSeconds(shadowHour * 3600);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Shadow & housing simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunAccessibility(overrideLon?: number, overrideLat?: number, overrideLabel?: string) {
    const lon = overrideLon ?? accessLon;
    const lat = overrideLat ?? accessLat;
    const label = overrideLabel ?? accessOriginLabel;
    setBusyAction(`Computing ${accessMode === 'ems_drive' ? 'EMS/Fire Response' : '15-Minute City'} isochrones…`);
    setError(null);
    try {
      const res = await worldApi.runAccessibility({
        lon,
        lat,
        origin_label: label,
        mode: accessMode,
        include_road_restrictions: accessIncludeRestrictions,
        extra_disabled_edge_ids: disabledEdgeIds,
        minute_of_day: Math.floor(((simSeconds % 86400) + 86400) % 86400 / 60),
        tenant_id: tenantId,
      });
      setAccessibilityResult(res);
      if (accessIncludeRestrictions) setShowRoadRestrictions(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Accessibility simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  function toggleCompareId(id: string) {
    setSelectedCompareIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 4) return [...prev.slice(1), id];
      return [...prev, id];
    });
  }

  async function handleCompareSelectedSites() {
    const targets = watchlist.filter((w) => selectedCompareIds.includes(w.id));
    if (targets.length < 2 || targets.length > 4) {
      setError('Select between 2 and 4 Watchlist sites to compare side-by-side.');
      return;
    }
    setBusyAction(`Comparing ${targets.length} Toronto sites…`);
    setError(null);
    try {
      const res = await worldApi.compareCivicSites(
        targets.map((w) => ({ lon: w.lon, lat: w.lat, label: w.label }))
      );
      setComparisonData(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to compare sites');
    } finally {
      setBusyAction(null);
    }
  }

  function handleLoadBenchmarkSites() {
    const benchmarks: SavedSiteItem[] = [
      {
        id: '-79.38390,43.65340',
        label: '100 Queen St W (City Hall)',
        subtitle: 'Spadina-Fort York · CR',
        lon: -79.3839,
        lat: 43.6534,
        zoningCode: 'CR',
        heightCapM: null,
        savedAt: new Date().toISOString().slice(0, 10),
      },
      {
        id: '-79.39840,43.70680',
        label: 'Yonge & Eglinton (Midtown Hub)',
        subtitle: 'Toronto-St. Pauls · CR',
        lon: -79.3984,
        lat: 43.7068,
        zoningCode: 'CR',
        heightCapM: 61,
        savedAt: new Date().toISOString().slice(0, 10),
      },
      {
        id: '-79.25780,43.77310',
        label: '150 Borough Dr (Scarborough Civic)',
        subtitle: 'Scarborough Centre · CR',
        lon: -79.2578,
        lat: 43.7731,
        zoningCode: 'CR',
        heightCapM: null,
        savedAt: new Date().toISOString().slice(0, 10),
      },
    ];
    const merged = [...watchlist];
    for (const b of benchmarks) {
      if (!merged.some((x) => x.id === b.id)) merged.push(b);
    }
    saveWatchlist(merged);
    setSelectedCompareIds(benchmarks.map((b) => b.id));
  }

  async function handleByonFileUpload(file: File) {
    setBusyAction(`Uploading BYON file ${file.name}…`);
    setError(null);
    try {
      const buf = await file.arrayBuffer();
      const res = await worldApi.uploadByonNetwork(byonTenantInput, file.name, buf);
      setLastByonReceipt(res);
      setTenants(await worldApi.getTenants());
      setTenantId(res.tenant_id);
      if (res.segment_ids.length > 0) setSelectedSegmentId(res.segment_ids[0]);
      setShowSubsurface(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'BYON upload failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleLoadSampleEnterpriseByon() {
    setBusyAction(`Loading sample enterprise corridor into ${byonTenantInput}…`);
    setError(null);
    try {
      const res = await worldApi.uploadByonNetwork(
        byonTenantInput,
        'broadway-sample-corridor.geojson',
        JSON.stringify(SAMPLE_ENTERPRISE_GEOJSON, null, 2)
      );
      setLastByonReceipt(res);
      setTenants(await worldApi.getTenants());
      setTenantId(res.tenant_id);
      if (res.segment_ids.length > 0) setSelectedSegmentId(res.segment_ids[0]);
      setShowSubsurface(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Sample BYON upload failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunCascade() {
    const targetAnom =
      activeAnomalyId ||
      pipelines?.anomalies.find((a) => a.segment_id === selectedSegmentId)?.anomaly_id ||
      pipelines?.anomalies[0]?.anomaly_id;
    if (!targetAnom) return;
    setBusyAction(`Computing 30-min Cascade Physics (${targetAnom})…`);
    setError(null);
    try {
      const res = await worldApi.runCascadeSimulation({
        anomaly_id: targetAnom,
        minute_of_day: 495,
        ambient_temp_c: -12,
        include_road_restrictions: true,
        tenant_id: tenantId,
      });
      setCascadeResult(res);
      setCascadeStepIdx(res.steps.length - 1);
      setActiveAnomalyId(targetAnom);
      setDigScenario(null);
      setRoadScenario(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Cascade simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunIntegrityDig(anomalyId: string) {
    setBusyAction(`Simulating integrity dig (${anomalyId})…`);
    setError(null);
    try {
      const res = await worldApi.runIntegrityDig(anomalyId, tenantId);
      setDigScenario(res);
      setRoadScenario(null);
      setCascadeResult(null);
      setActiveAnomalyId(anomalyId);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Integrity dig simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExportBrief() {
    setBusyAction('Compiling SHA-256 Brief…');
    try {
      const brief = await worldApi.exportEvidenceBrief({
        segment_id: selectedSegmentId,
        anomaly_id: activeAnomalyId,
        disabled_edge_ids: !activeAnomalyId && disabledEdgeIds.length > 0 ? disabledEdgeIds : null,
        tenant_id: tenantId,
      });
      setBriefModal(brief);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Brief generation failed');
    } finally {
      setBusyAction(null);
    }
  }

  function toggleSaveActiveSite() {
    if (!siteDossier) return;
    const id = `${siteDossier.lon.toFixed(5)},${siteDossier.lat.toFixed(5)}`;
    const exists = watchlist.some((w) => w.id === id);
    if (exists) {
      saveWatchlist(watchlist.filter((w) => w.id !== id));
    } else {
      const item: SavedSiteItem = {
        id,
        label: siteDossier.matched_address || `Toronto Site (${id})`,
        subtitle: `${siteDossier.ward_name || 'Toronto'} · ${siteDossier.zoning.zn_zone || 'No Zone'}`,
        lon: siteDossier.lon,
        lat: siteDossier.lat,
        zoningCode: siteDossier.zoning.zn_zone,
        heightCapM: siteDossier.zoning.height_cap_m,
        savedAt: new Date().toISOString().slice(0, 10),
      };
      saveWatchlist([item, ...watchlist]);
    }
  }

  const isCurrentSiteSaved = siteDossier
    ? watchlist.some((w) => w.id === `${siteDossier.lon.toFixed(5)},${siteDossier.lat.toFixed(5)}`)
    : false;

  const activeLayerCount =
    (showBuildings ? 1 : 0) +
    (showCitywide3DTiles ? 1 : 0) +
    (showGtaLayer ? 1 : 0) +
    (showParcels ? 1 : 0) +
    (showPlanningOverlays ? 1 : 0) +
    (showCoaDecisions ? 1 : 0) +
    (showZoning ? 1 : 0) +
    (showPlanningApps ? 1 : 0) +
    (showCitywidePermits ? 1 : 0) +
    (choroplethMetric !== 'none' ? 1 : 0) +
    (showRoadRestrictions ? 1 : 0) +
    (showTrafficCameras ? 1 : 0) +
    (showLiveTtc ? 1 : 0) +
    (showEnergyFacilities ? 1 : 0) +
    (showRentSafe ? 1 : 0) +
    (showHospitalsEr ? 1 : 0) +
    (showChildcare ? 1 : 0) +
    (showSchools ? 1 : 0) +
    (showLibraries ? 1 : 0) +
    (showAffordableHousing ? 1 : 0) +
    (wardOverlayMetric !== 'none' ? 1 : 0) +
    (showSubsurface ? 1 : 0);

  return (
    <div className="civic-shell" data-twin-theme={twinTheme}>
      {/* FLOATING FROSTED TOP HUD */}
      <header className="hud-top-bar">
        {!hudHidden && (
          <div className="hud-top-left hud-glass">
            <div className="twin-brand-mark" aria-hidden="true">
              <Box size={16} />
            </div>
            <div className="brand-block">
              <div className="brand-title-row">
                <h1 className="twin-brand-title">
                  <span className="twin-brand-parent">ASTER</span>{' '}
                  <span className="twin-brand-subproduct">Twin</span>
                </h1>
                {showSubsurface && (
                  <span className={tenantId !== 'public_demo' ? 'safety-badge badge-enterprise' : 'safety-badge'}>
                    {tenantId === 'public_demo' ? 'PIPELINE DEMO' : `TENANT: ${tenantId}`}
                  </span>
                )}
              </div>
              <p className="brand-subtitle">
                {(civicSummary?.counts.planning_applications ?? 25760).toLocaleString()} filings ·{' '}
                {(civicSummary?.counts.citywide_building_permits ?? 193735).toLocaleString()} permits
              </p>
            </div>

            {onSwitchToDashboard && (
              <div className="twin-suite-switcher" role="group" aria-label="ASTER suite switcher">
                <button
                  type="button"
                  className="twin-switch-btn"
                  data-testid="switch-to-civic-btn"
                  onClick={() =>
                    onSwitchToDashboard({
                      pillar: (initialUrl.fromPillar as DashboardPillar) || 'overview',
                      neighbourhood: civicDossier?.location?.neighbourhood_name ?? siteDossier?.neighbourhood_name ?? null,
                      ward: civicDossier?.location?.ward_number ?? null,
                    })
                  }
                  title="Return to ASTER Civic Dashboard scoped to this area"
                >
                  <BarChart3 size={12} /> <span>ASTER Civic</span>
                </button>
                <button
                  type="button"
                  className="twin-switch-btn active"
                  title="ASTER Twin — Interactive 3D & 2D Toronto Explorer"
                >
                  <Box size={12} /> <span>ASTER Twin</span>
                </button>
              </div>
            )}

            <div className="omnibox-wrap">
              <input
                ref={searchInputRef}
                type="search"
                className="omnibox-input"
                aria-label="Search Toronto addresses, zoning proposals, or facilities"
                placeholder="Search Toronto address or street… (/)"
                value={searchQuery}
                onFocus={() => searchResults.length > 0 && setSearchOpen(true)}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setSearchOpen(false);
                  if (e.key === 'Enter' && searchResults.length > 0) {
                    e.preventDefault();
                    handlePickSearchResult(searchResults[0]);
                  }
                }}
              />
              {searchOpen && searchResults.length > 0 && (
                <div className="omnibox-dropdown" role="listbox" aria-label="Search matches">
                  {searchResults.map((item) => (
                    <button
                      key={`${item.kind}:${item.id}`}
                      type="button"
                      className="omnibox-item"
                      onClick={() => handlePickSearchResult(item)}
                    >
                      <div className="omnibox-item-top">
                        <strong>{item.label}</strong>
                        <span className="pill pill-slate">{item.kind.toUpperCase()}</span>
                      </div>
                      <small>{item.subtitle}</small>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <button
              type="button"
              data-testid="open-command-palette-btn"
              className="mini-btn"
              onClick={() => setCommandPaletteOpen(true)}
              title="Open Quick Command Palette (Cmd/Ctrl+K)"
            >
              &#8984;K
            </button>

            <button
              type="button"
              className="hud-ask-pill"
              onClick={() => setCopilotOpen(true)}
              title="Ask Civic Twin grounded urban planning copilot"
            >
              <Sparkles size={13} aria-hidden="true" />
              <span>Ask Civic Twin</span>
            </button>
          </div>
        )}

        <div className={hudHidden ? 'hud-top-right hud-glass hud-top-right-solo' : 'hud-top-right hud-glass'}>
          {!hudHidden && (
            <>
              <div className="segmented-group" role="group" aria-label="Viewport layout">
                <button
                  type="button"
                  className={layout === '2d' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setLayout('2d')}
                >
                  2D
                </button>
                <button
                  type="button"
                  className={layout === '3d' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setLayout('3d')}
                >
                  3D
                </button>
                <button
                  type="button"
                  className={layout === 'split' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setLayout('split')}
                >
                  Split
                </button>
              </div>

              <button
                type="button"
                className={
                  leftOpen
                    ? 'hud-icon-btn rail-collapse-btn active'
                    : 'hud-icon-btn rail-collapse-btn is-collapsed'
                }
                title="Toggle Explore & Simulators Drawer (D)"
                onClick={() =>
                  setDrawerState((prev) =>
                    resolveDrawerState(prev.leftOpen ? 'close-left' : 'open-left', prev, isCompactViewport)
                  )
                }
              >
                <PanelLeft size={14} aria-hidden="true" />
                <span>Explore</span>
              </button>

              <button
                type="button"
                className={projectsModalOpen ? 'hud-icon-btn active' : 'hud-icon-btn'}
                onClick={() => setProjectsModalOpen(true)}
                title="Saved PostGIS civic projects & watchlists (P)"
              >
                <FolderKanban size={14} aria-hidden="true" />
                <span>Projects ({projects.length})</span>
              </button>

              <button
                type="button"
                className={authModalOpen || currentUser ? 'hud-icon-btn active' : 'hud-icon-btn'}
                onClick={() => setAuthModalOpen(true)}
                title="Workspace account, team invites & plan"
              >
                <User size={14} aria-hidden="true" />
                <span>{currentUser ? currentUser.display_name : 'Sign In'}</span>
              </button>

              <div className="layers-menu-wrap">
                <button
                  type="button"
                  className={layersMenuOpen ? 'hud-icon-btn active' : 'hud-icon-btn'}
                  onClick={() => setLayersMenuOpen((v) => !v)}
                  title="Map layers, districts & view options (L)"
                >
                  <Layers size={14} aria-hidden="true" />
                  <span>Layers ({activeLayerCount})</span>
                </button>
                {layersMenuOpen && (
              <div className="layers-popover" role="dialog" aria-label="Map layers and view tools">
                <div className="layers-popover-header">
                  <strong>View &amp; Map Layers</strong>
                  <button type="button" className="mini-btn" onClick={() => setLayersMenuOpen(false)}>
                    Done
                  </button>
                </div>
                <div className="layers-popover-tools">
                  <select
                    aria-label="Jump to Toronto district"
                    className="civic-select"
                    value={districtId}
                    onChange={(e) => handleSelectDistrict(e.target.value)}
                  >
                    {TORONTO_DISTRICTS.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.label}
                      </option>
                    ))}
                  </select>
                  <div className="inline-actions">
                    <button
                      type="button"
                      className={dockBoth ? 'mini-btn active' : 'mini-btn'}
                      onClick={() => setDrawerState((prev) => resolveDrawerState('toggle-dock-both', prev, isCompactViewport))}
                      title="Show left panel and right Site Dossier together"
                    >
                      Dock Both
                    </button>
                    <button
                      type="button"
                      className={copiedShareLink ? 'mini-btn active' : 'mini-btn'}
                      onClick={handleCopyShareLink}
                      title="Copy deep link to current map view, filters, and selected site"
                    >
                      {copiedShareLink ? 'Copied!' : 'Share Link'}
                    </button>
                    {layout === 'split' && (
                      <button
                        type="button"
                        className={syncSplitCamera ? 'mini-btn active' : 'mini-btn'}
                        onClick={() => setSyncSplitCamera((v) => !v)}
                        title="Synchronize 3D camera when panning the 2D map"
                      >
                        Sync 2D&rarr;3D
                      </button>
                    )}
                    <button
                      type="button"
                      className="mini-btn"
                      onClick={() => {
                        setLayersMenuOpen(false);
                        setPricingModalOpen(true);
                      }}
                    >
                      Plans &amp; Branding
                    </button>
                  </div>
                </div>
                <label className="layer-check-item">
                  <input type="checkbox" checked={showBuildings} onChange={(e) => setShowBuildings(e.target.checked)} />
                  <div>
                    <span>Building Footprints (428k)</span>
                    <small>All Toronto 3D building outlines</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showCitywide3DTiles}
                    onChange={(e) => setShowCitywide3DTiles(e.target.checked)}
                  />
                  <div>
                    <span>Citywide 3D Tiles 1.1</span>
                    <small>Stream all 428k extruded 3D buildings in 3D view</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-gta-layer"
                    checked={showGtaLayer}
                    onChange={(e) => setShowGtaLayer(e.target.checked)}
                  />
                  <div>
                    <span>GTA 25 Municipalities &amp; Filings</span>
                    <small>Brampton, Milton apps &amp; 25 GTA municipal boundaries</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input type="checkbox" checked={showParcels} onChange={(e) => setShowParcels(e.target.checked)} />
                  <div>
                    <span>Property Boundaries (498k)</span>
                    <small>Cadastral parcel lots &amp; frontages (zoom ≥15)</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showPlanningOverlays}
                    onChange={(e) => setShowPlanningOverlays(e.target.checked)}
                  />
                  <div>
                    <span>Planning Overlays (MTSA / Ravine / HCD)</span>
                    <small>Official Plan Secondary Plans, SASP, MTSA &amp; Ravines</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showCoaDecisions}
                    onChange={(e) => setShowCoaDecisions(e.target.checked)}
                  />
                  <div>
                    <span>CoA Variance Precedents (35k)</span>
                    <small>Approved (green) &amp; refused (red) decisions since 2017</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input type="checkbox" checked={showZoning} onChange={(e) => setShowZoning(e.target.checked)} />
                  <div>
                    <span>Zoning Rules (By-law 569-2013)</span>
                    <small>Official zoning districts &amp; height limits</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showPlanningApps}
                    onChange={(e) => setShowPlanningApps(e.target.checked)}
                  />
                  <div>
                    <span>Proposals ({civicSummary?.counts.planning_applications ? `${(civicSummary.counts.planning_applications / 1000).toFixed(1)}k` : '25.8k'})</span>
                    <small>Rezoning, Official Plan, condo &amp; site plan filings</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showCitywidePermits}
                    onChange={(e) => setShowCitywidePermits(e.target.checked)}
                  />
                  <div>
                    <span>Building Permits ({civicSummary?.counts.citywide_building_permits ? `${(civicSummary.counts.citywide_building_permits / 1000).toFixed(1)}k` : '193.7k'})</span>
                    <small>Active construction, renovations &amp; excavation</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={choroplethMetric !== 'none'}
                    onChange={(e) => setChoroplethMetric(e.target.checked ? 'under_review_apps' : 'none')}
                  />
                  <div>
                    <span>Neighbourhood Shading (158 Areas)</span>
                    <small>Shade neighbourhoods by activity or cost</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showRoadRestrictions}
                    onChange={(e) => setShowRoadRestrictions(e.target.checked)}
                  />
                  <div>
                    <span>Road Closures ({(civicSummary?.counts.road_restrictions_citywide ?? roadsData?.total_matching ?? 1858).toLocaleString()})</span>
                    <small>Active lane closures &amp; construction detours</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showTrafficCameras}
                    onChange={(e) => setShowTrafficCameras(e.target.checked)}
                  />
                  <div>
                    <span>RESCU Traffic Cameras ({trafficCamerasData?.total ?? civicSummary?.counts.traffic_cameras ?? 15})</span>
                    <small>Official intersection camera live snapshots</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showLiveTtc}
                    onChange={(e) => setShowLiveTtc(e.target.checked)}
                  />
                  <div>
                    <span>Real-Time TTC Vehicles (GTFS-RT)</span>
                    <small>Live surface bus/streetcar GPS &amp; alerts</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showEnergyFacilities}
                    onChange={(e) => setShowEnergyFacilities(e.target.checked)}
                  />
                  <div>
                    <span>Civic &amp; Energy Facilities (247)</span>
                    <small>Fire stations, libraries, parks &amp; city sites</small>
                  </div>
                </label>
                <div className="layers-group-label" style={{ padding: '8px 10px 4px', fontSize: 10.5, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', opacity: 0.65 }}>
                  Toronto Civic Intelligence
                </div>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-rentsafe"
                    checked={showRentSafe}
                    onChange={(e) => setShowRentSafe(e.target.checked)}
                  />
                  <div>
                    <span>RentSafeTO Buildings (3.6k)</span>
                    <small>Apartment scores: red &lt;65% · amber 65–79% · green 80%+</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-hospitals"
                    checked={showHospitalsEr}
                    onChange={(e) => setShowHospitalsEr(e.target.checked)}
                  />
                  <div>
                    <span>Hospitals &amp; ER Wait Times</span>
                    <small>Live wait-time badges across reporting Toronto EDs</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-childcare"
                    checked={showChildcare}
                    onChange={(e) => setShowChildcare(e.target.checked)}
                  />
                  <div>
                    <span>Licensed Childcare &amp; $10/day</span>
                    <small>1.1k centres (emerald = CWELCC enrolled)</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-schools"
                    checked={showSchools}
                    onChange={(e) => setShowSchools(e.target.checked)}
                  />
                  <div>
                    <span>Toronto Schools (1.1k)</span>
                    <small>Public, Catholic &amp; private school directory</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-libraries"
                    checked={showLibraries}
                    onChange={(e) => setShowLibraries(e.target.checked)}
                  />
                  <div>
                    <span>Public Library Branches (100)</span>
                    <small>Toronto Public Library branches</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    data-testid="toggle-civic-affordable"
                    checked={showAffordableHousing}
                    onChange={(e) => setShowAffordableHousing(e.target.checked)}
                  />
                  <div>
                    <span>Affordable Housing Pipeline</span>
                    <small>Upcoming &amp; recently completed affordable homes</small>
                  </div>
                </label>
                <div style={{ padding: '4px 10px 8px', display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <span style={{ fontSize: 11.5, fontWeight: 600 }}>3D / 2D Ward Civic Metric Overlay</span>
                  <select
                    className="civic-select"
                    data-testid="ward-overlay-metric-select"
                    aria-label="3D Ward Civic Metric Overlay"
                    value={wardOverlayMetric}
                    onChange={(e) => setWardOverlayMetric(e.target.value as WardOverlayMetricKey)}
                  >
                    <option value="none">Off (25 Wards)</option>
                    <option value="rentsafe_avg_score">RentSafeTO Avg Score (%)</option>
                    <option value="crime_total">Major Crime Indicators</option>
                    <option value="parkland_pct">Green Space Coverage (%)</option>
                    <option value="requests_311">311 Service Requests</option>
                    <option value="childcare_spaces">Childcare Spaces</option>
                    <option value="collisions">Serious &amp; Fatal Collisions</option>
                  </select>
                </div>
                <label className="layer-check-item">
                  <input type="checkbox" checked={matrixMode} onChange={(e) => setMatrixMode(e.target.checked)} />
                  <div>
                    <span>Live TTC Transit (Midtown)</span>
                    <small>Scheduled subway, LRT &amp; bus movement</small>
                  </div>
                </label>
                {IS_ENTERPRISE_UTILITY && (
                  <label className="layer-check-item">
                    <input type="checkbox" checked={showSubsurface} onChange={(e) => setShowSubsurface(e.target.checked)} />
                    <div>
                      <span>Underground Pipelines (Demo / Upload)</span>
                      <small>Buried gas lines &amp; safety setback zones</small>
                    </div>
                  </label>
                )}
                  </div>
                )}
              </div>

              <button
                type="button"
                className="hud-icon-btn"
                data-testid="twin-theme-toggle"
                onClick={handleToggleTwinTheme}
                title={twinTheme === 'light' ? 'Switch ASTER Suite to Dark Ops theme' : 'Switch ASTER Suite to Light Daylight theme'}
                aria-label="Toggle dark or light theme"
              >
                {twinTheme === 'light' ? <Moon size={14} aria-hidden="true" /> : <Sun size={14} aria-hidden="true" />}
              </button>
            </>
          )}

          <button
            type="button"
            className={hudHidden ? 'hud-icon-btn active' : 'hud-icon-btn'}
            onClick={() => setHudHidden((v) => !v)}
            title={hudHidden ? 'Show HUD (H)' : 'Hide HUD (H)'}
            aria-label={hudHidden ? 'Show HUD' : 'Hide HUD'}
          >
            {hudHidden ? <Eye size={14} aria-hidden="true" /> : <EyeOff size={14} aria-hidden="true" />}
            {hudHidden && <span>Show HUD</span>}
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>
            <strong>Notice:</strong> {error}
          </span>
          <button type="button" className="mini-btn" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      )}

      {busyAction && <div className="status-toast">{busyAction}</div>}

      {/* WORKBENCH BODY */}
      <div className="workbench-body">
        {!hudHidden && leftOpen && (
          <aside className="left-workbench-rail" aria-label="Civic Data Workbench">
            <div className="workbench-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'applications'}
                className={activeTab === 'applications' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('applications')}
              >
                Planning
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'neighbourhoods'}
                className={activeTab === 'neighbourhoods' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('neighbourhoods')}
              >
                Areas
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'roads'}
                className={activeTab === 'roads' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('roads')}
              >
                Roads
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'energy'}
                className={activeTab === 'energy' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('energy')}
              >
                Energy
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'tools'}
                className={activeTab === 'tools' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('tools')}
              >
                Tools
              </button>
            </div>

            {/* TAB 1: DEVELOPMENT PROPOSALS & BUILDING PERMITS */}
            {activeTab === 'applications' && (
              <>
                <div className="wb-filter-bar">
                  <div className="segmented-group full-width-seg">
                    <button
                      type="button"
                      className={pipelineView === 'apps' ? 'seg-btn active' : 'seg-btn'}
                      title={`Planning & Rezoning Proposals (${civicSummary?.counts.planning_applications.toLocaleString() ?? '25,760'})`}
                      onClick={() => setPipelineView('apps')}
                    >
                      Proposals ({civicSummary?.counts.planning_applications.toLocaleString() ?? '25,760'})
                    </button>
                    <button
                      type="button"
                      className={pipelineView === 'permits' ? 'seg-btn active' : 'seg-btn'}
                      title={`Building Permits (${civicSummary?.counts.citywide_building_permits.toLocaleString() ?? '193,735'})`}
                      onClick={() => {
                        setPipelineView('permits');
                        setShowCitywidePermits(true);
                      }}
                    >
                      Permits ({civicSummary?.counts.citywide_building_permits.toLocaleString() ?? '193,735'})
                    </button>
                  </div>
                </div>

                {pipelineView === 'apps' ? (
                  <>
                    <div className="wb-filter-bar">
                      <div className="wb-header-row">
                        <span className="wb-count-copy">
                          <strong>{appsData?.total_matching.toLocaleString() ?? '—'}</strong> proposals
                        </span>
                        <button
                          type="button"
                          className="mini-btn"
                          disabled={!appsData?.rows.length}
                          onClick={() =>
                            appsData &&
                            exportRowsToCsv(
                              'toronto-development-applications.csv',
                              [
                                { key: 'application_num', header: 'Application #' },
                                { key: 'application_type', header: 'Type' },
                                { key: 'status', header: 'Status' },
                                { key: 'address', header: 'Address' },
                                { key: 'ward_name', header: 'Ward' },
                                { key: 'date_submitted', header: 'Submitted' },
                                { key: 'description', header: 'Description' },
                                { key: 'application_url', header: 'City AIC URL' },
                              ],
                              appsData.rows
                            )
                          }
                        >
                          Export CSV
                        </button>
                      </div>
                  <input
                    type="search"
                    className="civic-input"
                    placeholder="Filter by street, app # (e.g. 24 123456), or keyword…"
                    value={appQuery}
                    onChange={(e) => setAppQuery(e.target.value)}
                  />
                  <div className="filter-grid-2">
                    <select className="civic-select" value={appStatus} onChange={(e) => setAppStatus(e.target.value)}>
                      <option value="">All Statuses ({civicSummary?.counts.planning_applications.toLocaleString() ?? ''})</option>
                      {civicSummary?.facets.statuses.map((s) => (
                        <option key={s.value} value={s.value}>
                          {s.value} ({s.count.toLocaleString()})
                        </option>
                      ))}
                    </select>
                    <select className="civic-select" value={appWard} onChange={(e) => setAppWard(e.target.value)}>
                      <option value="">All Toronto Wards</option>
                      {civicSummary?.facets.wards.map((w) => (
                        <option key={w} value={w}>
                          {w}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="wb-header-row">
                    <select
                      className="civic-select"
                      style={{ width: 135 }}
                      value={appType}
                      onChange={(e) => setAppType(e.target.value)}
                    >
                      <option value="">All App Types</option>
                      {civicSummary?.facets.application_types.map((t) => (
                        <option key={t.value} value={t.value}>
                          {t.value} ({t.count.toLocaleString()})
                        </option>
                      ))}
                    </select>
                    <label className="checkbox-inline">
                      <input
                        type="checkbox"
                        checked={appMapBoundsOnly}
                        onChange={(e) => setAppMapBoundsOnly(e.target.checked)}
                      />
                      <span>Current map area</span>
                    </label>
                  </div>
                </div>

                <div className="wb-scroll-list">
                  {appsData?.rows.map((app) => (
                    <button
                      key={app.application_id}
                      type="button"
                      className={
                        selectedEntity?.kind === 'planning_app' &&
                        selectedEntity.data.application_id === app.application_id
                          ? 'record-card selected'
                          : 'record-card'
                      }
                      onClick={() => handleClickApplicationRow(app)}
                    >
                      <div className="record-card-top">
                        <span className="record-title">{app.address || app.application_num}</span>
                        <span className={appStatusPillClass(app.status)}>{app.status || 'Recorded'}</span>
                      </div>
                      <div className="record-meta">
                        <code>{app.application_num}</code>
                        {app.application_type && <span>&middot; {describeAppType(app.application_type)}</span>}
                        {app.ward_name && <span>&middot; {app.ward_name}</span>}
                        {app.date_submitted && <span>&middot; {app.date_submitted}</span>}
                      </div>
                      {app.description && <p className="record-desc">{app.description}</p>}
                    </button>
                  ))}
                      {appsData && appsData.rows.length === 0 && (
                        <div className="record-card">No development applications match the active filters.</div>
                      )}
                    </div>
                  </>
                ) : (
                  <>
                    <div className="wb-filter-bar">
                      <div className="wb-header-row">
                        <span className="wb-count-copy">
                          <strong>{permitsData?.total_matching.toLocaleString() ?? '—'}</strong> permits ·{' '}
                          <strong>${permitsData?.total_est_cost_m.toLocaleString() ?? '0'}M</strong> · +
                          {permitsData?.total_dwelling_units_created.toLocaleString() ?? '0'} units
                        </span>
                        <button
                          type="button"
                          className="mini-btn"
                          disabled={!permitsData?.rows.length}
                          onClick={() =>
                            permitsData &&
                            exportRowsToCsv(
                              'toronto-building-permits.csv',
                              [
                                { key: 'permit_num', header: 'Permit #' },
                                { key: 'permit_type', header: 'Type' },
                                { key: 'status', header: 'Status' },
                                { key: 'address', header: 'Address' },
                                { key: 'est_const_cost', header: 'Est Cost ($)' },
                                { key: 'dwelling_units_created', header: 'Units Created' },
                                { key: 'builder_name', header: 'Builder' },
                                { key: 'issued_date', header: 'Issued' },
                              ],
                              permitsData.rows
                            )
                          }
                        >
                          Export CSV
                        </button>
                      </div>
                      <input
                        type="search"
                        className="civic-input"
                        placeholder="Search street, permit #, builder, or scope…"
                        value={permitQuery}
                        onChange={(e) => setPermitQuery(e.target.value)}
                      />
                      <div className="filter-grid-2">
                        <select className="civic-select" value={permitType} onChange={(e) => setPermitType(e.target.value)}>
                          <option value="">All Permit Types</option>
                          {civicSummary?.facets.permit_types?.map((pt) => (
                            <option key={pt.value} value={pt.value}>
                              {pt.value} ({pt.count.toLocaleString()})
                            </option>
                          ))}
                        </select>
                        <select
                          className="civic-select"
                          value={permitMinCost}
                          onChange={(e) => setPermitMinCost(Number(e.target.value))}
                        >
                          <option value={0}>Any Cost</option>
                          <option value={500000}>&ge; $500K</option>
                          <option value={5000000}>&ge; $5M</option>
                          <option value={25000000}>&ge; $25M</option>
                        </select>
                      </div>
                      <div className="wb-header-row">
                        <label className="checkbox-inline">
                          <input
                            type="checkbox"
                            checked={permitGroundOnly}
                            onChange={(e) => setPermitGroundOnly(e.target.checked)}
                          />
                          <span>Excavation / New Build</span>
                        </label>
                        <label className="checkbox-inline">
                          <input
                            type="checkbox"
                            checked={permitMapBoundsOnly}
                            onChange={(e) => setPermitMapBoundsOnly(e.target.checked)}
                          />
                          <span>Current map area</span>
                        </label>
                      </div>
                    </div>

                    <div className="wb-scroll-list">
                      {permitsData?.rows.map((p) => (
                        <button
                          key={p.permit_id}
                          type="button"
                          className="record-card"
                          onClick={() => handleClickPermitRow(p)}
                        >
                          <div className="record-card-top">
                            <span className="record-title">{p.address || p.permit_num}</span>
                            <span className={p.ground_disturbance_flag ? 'pill pill-red' : 'pill pill-amber'}>
                              {p.est_const_cost !== null ? formatCurrencyCAD(p.est_const_cost) : p.status}
                            </span>
                          </div>
                          <div className="record-meta">
                            <code>{p.permit_num}</code> · {p.permit_type}
                            {p.dwelling_units_created > 0 && ` · +${p.dwelling_units_created} units`}
                          </div>
                          {p.description && <p className="record-desc">{p.description}</p>}
                        </button>
                      ))}
                      {permitsData && permitsData.rows.length === 0 && (
                        <div className="record-card">No active building permits match the active filters.</div>
                      )}
                    </div>
                  </>
                )}
              </>
            )}

            {/* TAB 2: 158 TORONTO NEIGHBOURHOODS & CHOROPLETH ANALYTICS */}
            {activeTab === 'neighbourhoods' && (
              <AreasTab
                nbhdsData={nbhdsData}
                nbhdQuery={nbhdQuery}
                nbhdSortBy={nbhdSortBy}
                choroplethMetric={choroplethMetric}
                activeAreaCode={neighbourhoodBrief?.area_code ?? null}
                onChangeQuery={setNbhdQuery}
                onChangeSortBy={setNbhdSortBy}
                onChangeChoropleth={setChoroplethMetric}
                onOpenBrief={(code) => void handleOpenNeighbourhoodBrief(code)}
              />
            )}

            {/* TAB 3: CITYWIDE ROAD OPS, TRAFFIC CAMERAS & LIVE TTC */}
            {activeTab === 'roads' && (
              <RoadsTab
                civicSummary={civicSummary}
                roadsData={roadsData}
                roadsSubTab={roadsSubTab}
                roadQuery={roadQuery}
                roadImpact={roadImpact}
                roadSource={roadSource}
                roadMapBoundsOnly={roadMapBoundsOnly}
                trafficCamerasData={trafficCamerasData}
                camQuery={camQuery}
                liveTtcData={liveTtcData}
                ttcRouteFilter={ttcRouteFilter}
                selectedEntity={selectedEntity}
                onChangeSubTab={(sub) => {
                  setRoadsSubTab(sub);
                  if (sub === 'cameras') setShowTrafficCameras(true);
                  if (sub === 'ttc') setShowLiveTtc(true);
                }}
                onChangeQuery={setRoadQuery}
                onChangeImpact={setRoadImpact}
                onChangeSource={setRoadSource}
                onChangeBoundsOnly={setRoadMapBoundsOnly}
                onChangeCamQuery={setCamQuery}
                onChangeTtcRoute={setTtcRouteFilter}
                onRefreshLiveTtc={() => {
                  worldApi
                    .getLiveTtc({ routeId: ttcRouteFilter || undefined, forceRefresh: true })
                    .then(setLiveTtcData)
                    .catch(() => {});
                }}
                onClickRow={handleClickRoadRow}
                onClickCamera={(cam: TrafficCameraRow) => {
                  setShowTrafficCameras(true);
                  setFlyToTarget({ lon: cam.lon, lat: cam.lat, label: cam.name, nonce: Date.now() });
                  void inspectSiteAt(cam.lon, cam.lat, null, { openDrawer: false });
                }}
                onClickVehicle={(veh) => {
                  setShowLiveTtc(true);
                  setFlyToTarget({ lon: veh.lon, lat: veh.lat, label: `TTC Route ${veh.route_id}`, nonce: Date.now() });
                }}
              />
            )}

            {/* TAB 4: ENERGY & DECARBONIZATION REGISTRY */}
            {activeTab === 'energy' && (
              <EnergyTab
                civicSummary={civicSummary}
                energyData={energyData}
                energySubTab={energySubTab}
                energyQuery={energyQuery}
                energyType={energyType}
                energyMapBoundsOnly={energyMapBoundsOnly}
                selectedEntity={selectedEntity}
                onChangeSubTab={setEnergySubTab}
                onChangeQuery={setEnergyQuery}
                onChangeType={setEnergyType}
                onChangeBoundsOnly={setEnergyMapBoundsOnly}
                onClickRow={handleClickEnergyRow}
              />
            )}

            {/* TAB 5: SAVED WATCHLIST & ON-DEMAND SIMULATORS */}
            {activeTab === 'tools' && (
              <div className="wb-scroll-list">
                <details className="tool-accordion">
                  <summary>
                    <span>Saved Sites ({watchlist.length})</span>
                    {watchlist.length > 0 && (
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={(e) => {
                          e.preventDefault();
                          exportRowsToCsv(
                            'aster-civic-watchlist.csv',
                            [
                              { key: 'label', header: 'Site / Address' },
                              { key: 'subtitle', header: 'Ward & Zoning' },
                              { key: 'zoningCode', header: 'Zoning' },
                              { key: 'heightCapM', header: 'Height Cap (m)' },
                              { key: 'lon', header: 'Longitude' },
                              { key: 'lat', header: 'Latitude' },
                              { key: 'savedAt', header: 'Saved Date' },
                            ],
                            watchlist
                          );
                        }}
                      >
                        Export CSV
                      </button>
                    )}
                  </summary>
                  <div className="tool-accordion-body">
                    <div className="wb-header-row">
                      <button
                        type="button"
                        className="civic-btn-primary"
                        disabled={selectedCompareIds.length < 2 || selectedCompareIds.length > 4 || !!busyAction}
                        onClick={() => void handleCompareSelectedSites()}
                      >
                        Compare Selected ({selectedCompareIds.length}/4)
                      </button>
                    </div>
                    {watchlist.length < 2 && (
                      <button type="button" className="mini-btn" onClick={handleLoadBenchmarkSites}>
                        + Load 3 Toronto Benchmarks
                      </button>
                    )}
                    {watchlist.length === 0 ? (
                      <p className="record-desc">
                        Click any site or application on the map and press <b>Save Site</b> in the Dossier to bookmark
                        parcels here, or load benchmarks above.
                      </p>
                    ) : (
                      <ul className="mini-list scenario-history-list">
                        {watchlist.map((w) => (
                          <li key={w.id}>
                            <div className="wb-header-row">
                              <label className="watchlist-check-row">
                                <input
                                  type="checkbox"
                                  checked={selectedCompareIds.includes(w.id)}
                                  onChange={() => toggleCompareId(w.id)}
                                />
                                <strong>{w.label}</strong>
                              </label>
                              <button
                                type="button"
                                className="mini-btn"
                                onClick={() => {
                                  saveWatchlist(watchlist.filter((x) => x.id !== w.id));
                                  setSelectedCompareIds((ids) => ids.filter((id) => id !== w.id));
                                }}
                              >
                                Remove
                              </button>
                            </div>
                            <span className="record-meta">{w.subtitle}</span>
                            <div className="wb-header-row" style={{ marginTop: 4 }}>
                              <button
                                type="button"
                                className="mini-btn"
                                onClick={() => {
                                  setFlyToTarget({ lon: w.lon, lat: w.lat, label: w.label, nonce: Date.now() });
                                  void inspectSiteAt(w.lon, w.lat, null);
                                }}
                              >
                                Open Dossier
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </details>

                <details className="tool-accordion">
                  <summary>
                    <span>Scenario History ({savedScenarios.length})</span>
                    <button
                      type="button"
                      className="mini-btn"
                      onClick={(e) => {
                        e.preventDefault();
                        refreshScenarioHistory(scenarioFilterType);
                      }}
                    >
                      Refresh
                    </button>
                  </summary>
                  <div className="tool-accordion-body">
                    <select
                      className="civic-select"
                      value={scenarioFilterType}
                      onChange={(e) => setScenarioFilterType(e.target.value)}
                    >
                      <option value="">All Scenario Runs</option>
                      <option value="shadow_housing">Shadow &amp; Housing Studies</option>
                      <option value="accessibility_isochrone">15-Min / EMS Access Runs</option>
                    </select>
                    {savedScenarios.length === 0 ? (
                      <p className="record-desc">Run a Shadow/Yield or 15-Min Access study below to record it here.</p>
                    ) : (
                      <ul className="mini-list scenario-history-list">
                        {savedScenarios.slice(0, 12).map((sc) => (
                          <li key={sc.scenario_id}>
                            <div className="wb-header-row">
                              <strong>{sc.title}</strong>
                              <span className="pill pill-slate">
                                {sc.metric_value !== null ? `${sc.metric_value}` : sc.scenario_type}
                              </span>
                            </div>
                            <span className="record-meta">
                              {describeScenarioType(sc.scenario_type)}
                              {sc.input_hash_sha256 ? ` · Receipt #${sc.input_hash_sha256.slice(0, 8)}` : ''}
                            </span>
                            <div className="wb-header-row" style={{ marginTop: 4 }}>
                              <button
                                type="button"
                                className="mini-btn"
                                disabled={!sc.assumptions || sc.assumptions.lon === undefined}
                                onClick={() => void handleReplayScenario(sc)}
                              >
                                Replay
                              </button>
                              <button
                                type="button"
                                className="mini-btn"
                                onClick={() => {
                                  void worldApi
                                    .deleteScenario(sc.scenario_id)
                                    .then(() => refreshScenarioHistory(scenarioFilterType))
                                    .catch(() => {});
                                }}
                              >
                                Delete
                              </button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </details>

                <details className="tool-accordion">
                  <summary>
                    <span>Shadow, Sun-Access &amp; Yield</span>
                    <span className="pill pill-blue">Scenario</span>
                  </summary>
                  <div className="tool-accordion-body">
                    <div className="form-row-3">
                      <div>
                        <label className="field-label">Height (m)</label>
                        <input
                          type="number"
                          className="civic-input"
                          value={propHeight}
                          min={6}
                          max={350}
                          onChange={(e) => setPropHeight(Number(e.target.value))}
                        />
                      </div>
                      <div>
                        <label className="field-label">Width (m)</label>
                        <input
                          type="number"
                          className="civic-input"
                          value={propWidth}
                          min={8}
                          max={200}
                          onChange={(e) => setPropWidth(Number(e.target.value))}
                        />
                      </div>
                      <div>
                        <label className="field-label">Depth (m)</label>
                        <input
                          type="number"
                          className="civic-input"
                          value={propDepth}
                          min={8}
                          max={200}
                          onChange={(e) => setPropDepth(Number(e.target.value))}
                        />
                      </div>
                    </div>
                    <div className="form-row-2">
                      <div>
                        <label className="field-label">Floor Height (m)</label>
                        <input
                          type="number"
                          step="0.1"
                          className="civic-input"
                          value={floorToFloorM}
                          onChange={(e) => setFloorToFloorM(Number(e.target.value))}
                        />
                      </div>
                      <div>
                        <label className="field-label">Avg Unit (m&sup2;)</label>
                        <input
                          type="number"
                          step="5"
                          className="civic-input"
                          value={avgUnitAreaM2}
                          onChange={(e) => setAvgUnitAreaM2(Number(e.target.value))}
                        />
                      </div>
                    </div>
                    <div className="segmented-group full-width-seg">
                      {(Object.keys(SOLAR_DATE_CONFIG) as SolarDatePreset[]).map((p) => (
                        <button
                          key={p}
                          type="button"
                          className={shadowDatePreset === p ? 'seg-btn active' : 'seg-btn'}
                          onClick={() => setShadowDatePreset(p)}
                        >
                          {SOLAR_DATE_CONFIG[p].shortLabel}
                        </button>
                      ))}
                    </div>
                    <div>
                      <div className="wb-header-row">
                        <label className="field-label" htmlFor="wb-solar-hr">
                          Solar Hour
                        </label>
                        <span className="pill pill-blue">{String(shadowHour).padStart(2, '0')}:00</span>
                      </div>
                      <input
                        id="wb-solar-hr"
                        type="range"
                        min={9}
                        max={18}
                        step={1}
                        className="matrix-time-scrubber"
                        value={shadowHour}
                        onChange={(e) => {
                          const h = Number(e.target.value);
                          setShadowHour(h);
                          setSimSeconds(h * 3600);
                        }}
                      />
                    </div>
                    <div className="form-row-2">
                      <button
                        type="button"
                        className={pickTargetMode === 'tower' ? 'civic-btn active' : 'civic-btn'}
                        onClick={() => setPickTargetMode((m) => (m === 'tower' ? 'none' : 'tower'))}
                      >
                        {pickTargetMode === 'tower' ? 'Click Map…' : 'Pick Site on Map'}
                      </button>
                      {siteDossier && (
                        <button
                          type="button"
                          className="civic-btn"
                          onClick={() => {
                            setPropLon(siteDossier.lon);
                            setPropLat(siteDossier.lat);
                          }}
                        >
                          Use Active Site
                        </button>
                      )}
                    </div>
                    <button
                      type="button"
                      className="civic-btn-primary"
                      disabled={!!busyAction}
                      onClick={() => void handleRunShadowHousing()}
                    >
                      Run Shadow &amp; Housing Study
                    </button>
                    {shadowHousing && (
                      <div className="kpi-grid">
                        <div className="kpi-box">
                          <span className="kpi-label">Housing Yield</span>
                          <strong className="kpi-value text-emerald">
                            {shadowHousing.housing_yield.estimated_total_units} units
                          </strong>
                          <span className="kpi-sub">
                            {shadowHousing.housing_yield.unit_mix.studio_1br}/
                            {shadowHousing.housing_yield.unit_mix.two_br}/
                            {shadowHousing.housing_yield.unit_mix.three_br_family} mix
                          </span>
                        </div>
                        <div className="kpi-box">
                          <span className="kpi-label">Sweep &amp; Open Space</span>
                          <strong className="kpi-value">
                            {Math.round(shadowHousing.cumulative_sweep_area_m2).toLocaleString()} m&sup2;
                          </strong>
                          <span className="kpi-sub">
                            {Math.round(shadowHousing.shaded_open_space_m2_sweep)} m&sup2; Open Space
                          </span>
                        </div>
                      </div>
                    )}
                    {shadowHousing && (
                      <div className="form-row-2">
                        <button
                          type="button"
                          className="mini-btn"
                          onClick={() => {
                            setLayout(layout === '2d' ? '3d' : layout);
                            setRenderMode('architectural');
                          }}
                        >
                          View in 3D
                        </button>
                        {siteDossier && (
                          <button
                            type="button"
                            className="mini-btn active"
                            onClick={() => {
                              const comp = evaluateBylawCompliance({
                                zoningCode: shadowHousing.zoning_code ?? siteDossier.zoning.zn_zone,
                                znHolding: siteDossier.zoning.zn_holding,
                                heightCapM: shadowHousing.zoning_height_cap_m ?? siteDossier.zoning.height_cap_m,
                                fsiCap: shadowHousing.housing_yield.zoning_fsi_cap ?? siteDossier.zoning.fsi_total,
                                proposedHeightM: shadowHousing.height_m,
                                proposedLotAreaM2: shadowHousing.housing_yield.effective_lot_area_m2,
                                shadedOpenSpaceM2: shadowHousing.shaded_open_space_m2_sweep,
                              });
                              printPreAppScreeningMemo(
                                siteDossier,
                                comp,
                                {
                                  heightM: shadowHousing.height_m,
                                  storeys: shadowHousing.housing_yield.estimated_storeys,
                                  lotAreaM2: Math.round(shadowHousing.housing_yield.effective_lot_area_m2),
                                  gfaM2: Math.round(shadowHousing.housing_yield.gross_floor_area_m2),
                                },
                                shadowHousing
                              );
                            }}
                          >
                            Pre-App Memo (PDF)
                          </button>
                        )}
                        <button type="button" className="mini-btn" onClick={() => setShadowHousing(null)}>
                          Clear Shadow
                        </button>
                      </div>
                    )}
                  </div>
                </details>

                <details className="tool-accordion">
                  <summary>
                    <span>15-Min Walk &amp; EMS Access</span>
                    <span className="pill pill-emerald">Citywide</span>
                  </summary>
                  <div className="tool-accordion-body">
                    <div className="segmented-group full-width-seg">
                      <button
                        type="button"
                        className={accessMode === 'walk' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('walk')}
                      >
                        Walk (15m)
                      </button>
                      <button
                        type="button"
                        className={accessMode === 'cycle' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('cycle')}
                      >
                        Cycle (10m)
                      </button>
                      <button
                        type="button"
                        className={accessMode === 'ems_drive' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('ems_drive')}
                      >
                        EMS (6m)
                      </button>
                    </div>
                    <div className="form-row-2">
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          setAccessLon(-79.3839);
                          setAccessLat(43.6534);
                          setAccessOriginLabel('Toronto City Hall');
                        }}
                      >
                        City Hall
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          setAccessLon(-79.39977);
                          setAccessLat(43.70966);
                          setAccessOriginLabel('Fire Station 134');
                          setAccessMode('ems_drive');
                        }}
                      >
                        Fire Station 134
                      </button>
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          setAccessLon(-79.2578);
                          setAccessLat(43.7731);
                          setAccessOriginLabel('Scarborough Civic');
                        }}
                      >
                        Scarborough Civic
                      </button>
                      <button
                        type="button"
                        className={pickTargetMode === 'accessibility' ? 'mini-btn active' : 'mini-btn'}
                        onClick={() => setPickTargetMode((m) => (m === 'accessibility' ? 'none' : 'accessibility'))}
                      >
                        {pickTargetMode === 'accessibility' ? 'Click Map…' : 'Pick Origin'}
                      </button>
                    </div>
                    {siteDossier && (
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          setAccessLon(siteDossier.lon);
                          setAccessLat(siteDossier.lat);
                          setAccessOriginLabel(siteDossier.matched_address || 'Active Site');
                        }}
                      >
                        Use Active Site ({siteDossier.matched_address || `${siteDossier.lat.toFixed(4)}, ${siteDossier.lon.toFixed(4)}`})
                      </button>
                    )}
                    <label className="checkbox-inline">
                      <input
                        type="checkbox"
                        checked={accessIncludeRestrictions}
                        onChange={(e) => setAccessIncludeRestrictions(e.target.checked)}
                      />
                      <span>Factor in Toronto road closures</span>
                    </label>
                    <button
                      type="button"
                      className="civic-btn-primary"
                      disabled={!!busyAction}
                      onClick={() => void handleRunAccessibility()}
                    >
                      Compute Isochrones
                    </button>
                    {accessibilityResult && (
                      <>
                        <div className="kpi-grid">
                          <div className="kpi-box">
                            <span className="kpi-label">Access Score</span>
                            <strong className="kpi-value text-emerald">
                              {accessibilityResult.civic_access_score_scenario.toFixed(0)}/100
                            </strong>
                            <span className="kpi-sub">
                              Base {accessibilityResult.civic_access_score_baseline.toFixed(0)}/100
                            </span>
                          </div>
                          <div className="kpi-box">
                            <span className="kpi-label">{accessibilityResult.target_benchmark_min}m Reach (Pedshed)</span>
                            <strong className="kpi-value">
                              {accessibilityResult.target_coverage_pct_scenario.toFixed(1)}%
                            </strong>
                            <span className="kpi-sub">
                              {accessibilityResult.mode === 'ems_drive'
                                ? `${(
                                    accessibilityResult.bands.find(
                                      (b) => b.minutes === accessibilityResult.target_benchmark_min
                                    )?.scenario_buildings_reached ?? 0
                                  ).toLocaleString()} bldgs · ${(
                                    accessibilityResult.bands.find(
                                      (b) => b.minutes === accessibilityResult.target_benchmark_min
                                    )?.scenario_area_km2 ?? 0
                                  ).toFixed(1)} km²`
                                : `${accessibilityResult.transit_stops_within_5min_scenario} TTC stops ≤5m · ${(
                                    accessibilityResult.bands.find(
                                      (b) => b.minutes === accessibilityResult.target_benchmark_min
                                    )?.scenario_buildings_reached ?? 0
                                  ).toLocaleString()} bldgs`}
                            </span>
                          </div>
                        </div>
                        <button type="button" className="mini-btn" onClick={() => setAccessibilityResult(null)}>
                          Clear Isochrones
                        </button>
                      </>
                    )}
                  </div>
                </details>

                {IS_ENTERPRISE_UTILITY && (
                  <details className="tool-accordion">
                    <summary>
                      <span>Subsurface Utilities &amp; BYON Pipelines</span>
                      <span className="pill pill-amber">CSA Z662</span>
                    </summary>
                    <div className="tool-accordion-body">
                      <label className="checkbox-inline">
                        <input
                          type="checkbox"
                          checked={showSubsurface}
                          onChange={(e) => setShowSubsurface(e.target.checked)}
                        />
                        <span>Show Subsurface Mains &amp; PIR Buffer</span>
                      </label>
                      <label className="checkbox-inline">
                        <input
                          type="checkbox"
                          checked={subsurfaceXray}
                          onChange={(e) => setSubsurfaceXray(e.target.checked)}
                        />
                        <span>3D X-Ray Building Transparency</span>
                      </label>
                      <div className="form-row-2">
                        <select className="civic-select" value={tenantId} onChange={(e) => setTenantId(e.target.value)}>
                          {tenants.map((t) => (
                            <option key={t.tenant_id} value={t.tenant_id}>
                              {t.tenant_id} ({t.segment_count})
                            </option>
                          ))}
                        </select>
                        <button type="button" className="mini-btn" onClick={() => setByonModalOpen(true)}>
                          + Upload Pipes
                        </button>
                      </div>
                      {audit && showSubsurface && (
                        <div className="kpi-grid">
                          <div className="kpi-box">
                            <span className="kpi-label">PIR Radius</span>
                            <strong className="kpi-value text-danger">{audit.pir_m.toFixed(1)} m</strong>
                            <span className="kpi-sub">{audit.buildings_in_pir} buildings inside</span>
                          </div>
                          <div className="kpi-box">
                            <span className="kpi-label">Recommended Class</span>
                            <strong className="kpi-value text-amber">Class {audit.recommended_class_location}</strong>
                            <span className="kpi-sub">{audit.four_plus_storey_proxy_in_200m} high-rises</span>
                          </div>
                        </div>
                      )}
                      <div className="form-row-2">
                        <button
                          type="button"
                          className="mini-btn"
                          disabled={!showSubsurface || !!busyAction}
                          onClick={() => void handleRunCascade()}
                        >
                          30m Cascade Sim
                        </button>
                        <button
                          type="button"
                          className="mini-btn"
                          disabled={!showSubsurface || !!busyAction}
                          onClick={() => void handleExportBrief()}
                        >
                          Export SHA Brief
                        </button>
                      </div>
                      {showSubsurface &&
                        pipelines?.anomalies.slice(0, 2).map((a) => (
                          <button
                            key={a.anomaly_id}
                            type="button"
                            className="mini-btn"
                            onClick={() => void handleRunIntegrityDig(a.anomaly_id)}
                          >
                            Dig Sim: {a.anomaly_id} ({a.depth_pct}%)
                          </button>
                        ))}
                    </div>
                  </details>
                )}
              </div>
            )}
          </aside>
        )}

        {/* FULL-BLEED MAP / 3D VIEWPORT */}
        <main className="center-stage-column">
          <div className={`viewports-stage layout-${layout}`}>
            {(layout === 'split' || layout === '3d') && (
              <Suspense fallback={<div className="scene-loading-card">Loading 3D Toronto View…</div>}>
                <WorldScene3D
                  buildings={buildings}
                  roads={roadsGraph}
                  pipelines={pipelines}
                  permits={permits}
                  roadRestrictions={roadsData?.features ?? null}
                  zoning={zoning}
                  planningApps={appsData?.features ?? null}
                  energyFacilities={energyData?.features ?? null}
                  rewindDiff={null}
                  proposedMassing={null}
                  shadowHousing={shadowHousing}
                  activeShadowHour={shadowHour}
                  solarDateIso={SOLAR_DATE_CONFIG[shadowDatePreset].iso}
                  solarUtcOffsetHours={SOLAR_DATE_CONFIG[shadowDatePreset].offset}
                  accessibilityResult={accessibilityResult}
                  activeCascadeFrame={activeCascadeFrame}
                  dependentBuildingIds={cascadeResult?.dependent_feature_ids ?? []}
                  placementMode={placementMode}
                  pickModeLabel={pickModeLabel}
                  matrixMode={matrixMode}
                  thermalBand={0}
                  activeVehicles={activeVehicles}
                  flowPulses={flowPulses}
                  selectedSegmentId={selectedSegmentId}
                  selectedSitePoint={selectedSitePoint}
                  disabledEdgeIds={disabledEdgeIds}
                  subsurfaceXray={subsurfaceXray}
                  showBuildings={showBuildings}
                  showCitywide3DTiles={showCitywide3DTiles}
                  showPermits={showPermits}
                  showRoadRestrictions={showRoadRestrictions}
                  showZoning={showZoning}
                  showPlanningApps={showPlanningApps}
                  showEnergyFacilities={showEnergyFacilities}
                  civicTwinLayers={civicTwinLayers}
                  showRentSafe={showRentSafe}
                  showHospitalsEr={showHospitalsEr}
                  showChildcare={showChildcare}
                  showSchools={showSchools}
                  showLibraries={showLibraries}
                  showAffordableHousing={showAffordableHousing}
                  wardOverlayMetric={wardOverlayMetric}
                  wardOverlayData={wardOverlayData}
                  twinTheme={twinTheme}
                  showSubsurface={showSubsurface}
                  flyToTarget={flyToTarget}
                  selectedEntity={selectedEntity}
                  renderMode={renderMode}
                  basemapMode={basemapMode}
                  simSeconds={simSeconds}
                  googleApiKey={activeGoogleKey}
                  onSelectRenderMode={setRenderMode}
                  onChangeBasemapMode={setBasemapMode}
                  onChangeSimSeconds={setSimSeconds}
                  onSetSessionGoogleKey={handleSetSessionGoogleKey}
                  onSelectEntity={setSelectedEntity}
                  onPickCoordinate={handlePickCoordinate}
                  onInspectCoordinate={(lon, lat, fid) => handleMapInspectOrAssemble(lon, lat, fid)}
                  onViewportChange={setViewportBbox}
                />
              </Suspense>
            )}
            {(layout === 'split' || layout === '2d') && (
              <WorldMap2D
                buildings={buildings}
                roads={roadsGraph}
                pipelines={pipelines}
                permits={permits}
                roadRestrictions={roadsData?.features ?? null}
                zoning={zoning}
                planningApps={appsData?.features ?? null}
                energyFacilities={energyData?.features ?? null}
                rewindDiff={null}
                proposedMassing={null}
                shadowHousing={shadowHousing}
                activeShadowHour={shadowHour}
                accessibilityResult={accessibilityResult}
                activeCascadeFrame={activeCascadeFrame}
                dependentBuildingIds={cascadeResult?.dependent_feature_ids ?? []}
                placementMode={placementMode}
                pickModeLabel={pickModeLabel}
                matrixMode={matrixMode}
                activeVehicles={activeVehicles}
                flowPulses={flowPulses}
                selectedSegmentId={selectedSegmentId}
                selectedSitePoint={selectedSitePoint}
                disabledEdgeIds={disabledEdgeIds}
                showBuildings={showBuildings}
                basemapMode={basemapMode}
                onChangeBasemapMode={setBasemapMode}
                showParcels={showParcels}
                showPlanningOverlays={showPlanningOverlays}
                showCoaDecisions={showCoaDecisions}
                showGtaLayer={showGtaLayer}
                selectedParcelGeometry={siteDossier?.parcel?.geometry_4326 ?? null}
                assembledGeometry={parcelAssembly?.merged_geometry_4326 ?? null}
                assemblyMode={assemblyMode}
                assembledParcelCount={parcelAssembly?.parcel_count ?? assembledPoints.length}
                onToggleAssemblyMode={handleToggleAssemblyMode}
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
                showZoning={showZoning}
                showPlanningApps={showPlanningApps}
                appTileFilterQuery={appTileFilterQuery}
                showCitywidePermits={showCitywidePermits}
                permitTileFilterQuery={permitTileFilterQuery}
                choroplethMetric={choroplethMetric}
                showTrafficCameras={showTrafficCameras}
                trafficCameras={trafficCamerasData?.features ?? null}
                showLiveTtc={showLiveTtc}
                liveTtcVehicles={liveTtcData?.features ?? null}
                showEnergyFacilities={showEnergyFacilities}
                civicTwinLayers={civicTwinLayers}
                showRentSafe={showRentSafe}
                showHospitalsEr={showHospitalsEr}
                showChildcare={showChildcare}
                showSchools={showSchools}
                showLibraries={showLibraries}
                showAffordableHousing={showAffordableHousing}
                wardOverlayMetric={wardOverlayMetric}
                wardOverlayData={wardOverlayData}
                twinTheme={twinTheme}
                showSubsurface={showSubsurface}
                flyToTarget={flyToTarget}
                onSelectEntity={setSelectedEntity}
                onPickCoordinate={handlePickCoordinate}
                onInspectCoordinate={(lon, lat, fid) => handleMapInspectOrAssemble(lon, lat, fid)}
                onSelectNeighbourhood={(code) => void handleOpenNeighbourhoodBrief(code)}
                onViewportChange={(bbox, center) => {
                  setViewportBbox(bbox);
                  if (layout === 'split' && syncSplitCamera && center) {
                    setFlyToTarget({ lon: center.lon, lat: center.lat, label: 'Synced 3D View', nonce: Date.now() });
                  }
                }}
              />
            )}
          </div>

          {matrixMode && (
            <section className="matrix-clock-dock" aria-label="TTC GTFS Schedule Playback">
              <div className="matrix-dock-top">
                <div className="matrix-clock-controls">
                  <button type="button" className="mini-btn" onClick={() => setIsPlaying((p) => !p)}>
                    {isPlaying ? 'Pause' : 'Play'}
                  </button>
                  <span className="matrix-clock-readout">{formatClock(simSeconds)}</span>
                  <div className="matrix-presets">
                    <button type="button" className="mini-btn" onClick={() => setSimSeconds(8 * 3600 + 15 * 60)}>
                      08:15 Rush
                    </button>
                    <button type="button" className="mini-btn" onClick={() => setSimSeconds(17 * 3600 + 30 * 60)}>
                      17:30 Peak
                    </button>
                  </div>
                </div>
                <span className="wb-count-copy">
                  Live TTC GTFS (Yonge&ndash;Eglinton Corridor): <strong>{activeVehicles.length}</strong> vehicles
                </span>
              </div>
            </section>
          )}
        </main>

        {/* BOTTOM-LEFT CALM ACTIVITY FEED & DATA PROVENANCE */}
        {!hudHidden && (
          <div className="hud-bottom-left" aria-label="Live City Activity & Data Status">
            {activityOpen && (
              <div className="activity-feed-card hud-glass" data-testid="city-activity-feed">
                <div className="activity-feed-header">
                  <span>Recent Toronto Activity</span>
                  <button type="button" className="mini-btn" onClick={() => setActivityOpen(false)}>
                    Close
                  </button>
                </div>
                {appsData?.rows.slice(0, 3).map((app) => (
                  <button
                    key={app.application_id}
                    type="button"
                    className="activity-feed-item"
                    onClick={() => {
                      handleClickApplicationRow(app);
                      setActivityOpen(false);
                    }}
                  >
                    <strong>{app.address || app.application_num}</strong>
                    <small>
                      {describeAppType(app.application_type)} · {app.status || 'Under Review'}
                    </small>
                  </button>
                ))}
                {roadsData?.rows
                  .filter((r) => r.max_impact === 'High')
                  .slice(0, 2)
                  .map((rr) => (
                    <button
                      key={rr.id}
                      type="button"
                      className="activity-feed-item"
                      onClick={() => {
                        setFlyToTarget({ lon: rr.lon, lat: rr.lat, label: rr.road, nonce: Date.now() });
                        setActivityOpen(false);
                      }}
                    >
                      <strong>{rr.road} (High Closure)</strong>
                      <small>{rr.name || rr.schedule}</small>
                    </button>
                  ))}
              </div>
            )}

            <div className="hud-bottom-pills">
              <button
                type="button"
                className="hud-bottom-pill-btn"
                onClick={() =>
                  setActivityOpen((open) => {
                    const next = !open;
                    if (next && leftOpen) {
                      setDrawerState((prev) => resolveDrawerState('close-left', prev, isCompactViewport));
                    }
                    return next;
                  })
                }
              >
                <Activity size={13} aria-hidden="true" />
                <span>City activity</span>
                {activityOpen ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronUp size={13} aria-hidden="true" />}
              </button>

              <button
                type="button"
                className="freshness-pill"
                onClick={() => setFreshnessModalOpen(true)}
                title="Dataset provenance & Data Health audit"
              >
                <span className="freshness-dot" aria-hidden="true" />
                <span>Data: {civicSummary?.freshness?.summary_as_of || 'Verified'}</span>
              </button>

              {siteDossier && !dossierOpen && (
                <button
                  type="button"
                  data-testid="inspect-active-site-btn"
                  className="hud-bottom-pill-btn hud-bottom-pill-accent"
                  onClick={() =>
                    setDrawerState((prev) => resolveDrawerState('open-dossier', prev, isCompactViewport))
                  }
                >
                  Inspect {siteDossier.matched_address || 'Site'}
                </button>
              )}
            </div>
          </div>
        )}

        {/* CONTEXTUAL FLOATING RIGHT SITE DOSSIER CARD */}
        {!hudHidden && dossierOpen && (
          <SiteDossierDrawer
            siteDossier={siteDossier}
            dossierLoading={dossierLoading}
            civicDossier={civicDossier}
            civicDossierLoading={civicDossierLoading}
            onOpenInCivic={onSwitchToDashboard}
            isCurrentSiteSaved={isCurrentSiteSaved}
            projects={projects}
            activeProjectId={activeProjectId}
            shadowHousing={shadowHousing}
            currentUser={currentUser}
            assemblyMode={assemblyMode}
            parcelAssembly={parcelAssembly}
            assemblyLoading={assemblyLoading}
            onToggleAssemblyMode={handleToggleAssemblyMode}
            onClearAssembly={handleClearAssembly}
            onRemoveAssembledParcel={(pid) => void handleRemoveAssembledParcel(pid)}
            onShareClientLink={handleShareClientLink}
            shareLinkUrl={shareLinkUrl}
            sharingLink={sharingLink}
            onWatchRadius={handleWatchRadius}
            watchRadiusStatus={watchRadiusStatus}
            watchingRadius={watchingRadius}
            readOnlyShare={
              sharedSnapshot
                ? {
                    shareId: sharedSnapshot.share_id,
                    sha256: sharedSnapshot.payload_sha256,
                    createdAt: sharedSnapshot.created_at,
                    brand: sharedSnapshot.brand,
                  }
                : null
            }
            onClose={() => setDrawerState((prev) => resolveDrawerState('close-dossier', prev, isCompactViewport))}
            onToggleSaveSite={toggleSaveActiveSite}
            onSaveSiteToProject={handleSaveSiteToProject}
            onView3D={(dossier) => {
              setLayout('3d');
              setFlyToTarget({
                lon: dossier.lon,
                lat: dossier.lat,
                label: dossier.matched_address || 'Selected Site',
                nonce: Date.now(),
              });
            }}
            onRunAccessibility={(dossier) => {
              const label = dossier.matched_address || `Toronto Site (${dossier.lat.toFixed(4)})`;
              setAccessLon(dossier.lon);
              setAccessLat(dossier.lat);
              setAccessOriginLabel(label);
              setActiveTab('tools');
              setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
              void handleRunAccessibility(dossier.lon, dossier.lat, label);
            }}
            onRunShadowHousing={(dossier) => {
              setPropLon(dossier.lon);
              setPropLat(dossier.lat);
              setActiveTab('tools');
              setDrawerState((prev) => resolveDrawerState('open-left', prev, isCompactViewport));
              void handleRunShadowHousing(dossier.lon, dossier.lat);
            }}
          />
        )}
      </div>

      {/* DATA PROVENANCE & FRESHNESS MODAL */}
      {freshnessModalOpen && (
        <DataFreshnessModal
          freshness={civicSummary?.freshness ?? null}
          onClose={() => setFreshnessModalOpen(false)}
        />
      )}

      {/* CIVIC PROJECTS & WATCHLIST MODAL */}
      {projectsModalOpen && (
        <ProjectWatchlistModal
          projects={projects}
          activeProjectId={activeProjectId}
          currentUser={currentUser}
          wards={civicSummary?.facets.wards ?? []}
          onSelectProject={setActiveProjectId}
          onCreateProject={handleCreateProject}
          onDeleteProject={handleDeleteProject}
          onDeleteItem={handleDeleteProjectItem}
          onInspectItem={handleInspectProjectItem}
          onInspectCoords={(lon, lat, label) => {
            setFlyToTarget({ lon, lat, label, nonce: Date.now() });
            void inspectSiteAt(lon, lat, null);
          }}
          onCopyProjectShareLink={handleCopyProjectShareLink}
          onOpenAuth={() => {
            setProjectsModalOpen(false);
            setAuthModalOpen(true);
          }}
          onClose={() => setProjectsModalOpen(false)}
        />
      )}

      {/* SHARED CLIENT DOSSIER BANNER (?share=...) */}
      {sharedSnapshot && !hudHidden && (
        <div className="shared-client-banner hud-glass" data-testid="shared-client-banner" role="status">
          <span className={sharedSnapshot.verified ? 'pill pill-emerald' : 'pill pill-amber'}>
            {sharedSnapshot.verified ? 'SHA-256 Verified' : 'Unverified'}
          </span>
          <strong>{sharedSnapshot.brand?.firmName || 'Client Dossier'}</strong>
          <span className="record-meta">{sharedSnapshot.title}</span>
          <button
            type="button"
            className="mini-btn"
            onClick={() => setSharedSnapshot(null)}
          >
            Live Mode
          </button>
        </div>
      )}

      {/* QUICK COMMAND PALETTE (Cmd/Ctrl+K) */}
      {commandPaletteOpen && (
        <CommandPaletteModal
          commands={paletteCommands}
          onSelectSearchItem={handlePickSearchResult}
          onClose={() => setCommandPaletteOpen(false)}
        />
      )}

      {/* GROUNDED CIVIC COPILOT ("ASK TORONTO CIVIC TWIN") */}
      {copilotOpen && (
        <CivicCopilotModal
          onApplyMapAction={handleApplyCopilotAction}
          onInspectRecord={handleInspectCopilotRecord}
          onClose={() => setCopilotOpen(false)}
        />
      )}

      {/* LIGHTWEIGHT WORKSPACE ACCOUNT MODAL */}
      {authModalOpen && (
        <WorkspaceAuthModal
          currentUser={currentUser}
          onAuthChanged={handleAuthChanged}
          onOpenPricing={() => setPricingModalOpen(true)}
          onClose={() => setAuthModalOpen(false)}
        />
      )}

      {/* COMMERCIAL PLANS, WHITE-LABEL BRANDING & TEAM INVITES MODAL */}
      {pricingModalOpen && (
        <PricingUpgradeModal
          currentUser={currentUser}
          onUserUpdated={(u) => setCurrentUser(u)}
          onRequireAuth={() => {
            setPricingModalOpen(false);
            setAuthModalOpen(true);
          }}
          onClose={() => setPricingModalOpen(false)}
        />
      )}

      {/* ENTERPRISE BYON UPLOAD MODAL */}
      {byonModalOpen && (
        <div className="modal-backdrop" onClick={() => setByonModalOpen(false)}>
          <div className="brief-modal byon-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>Enterprise BYON Network Upload</h2>
                <p>Upload customer GeoJSON or zipped Shapefile (.zip) into an isolated tenant workspace.</p>
              </div>
              <button type="button" className="mini-btn" onClick={() => setByonModalOpen(false)}>
                Close
              </button>
            </div>
            <div className="byon-modal-body">
              <label className="field-label" htmlFor="byon-tenant">
                Target Tenant ID
              </label>
              <input
                id="byon-tenant"
                type="text"
                className="civic-input"
                value={byonTenantInput}
                onChange={(e) => setByonTenantInput(e.target.value)}
              />
              <div className="byon-actions-box">
                <input
                  type="file"
                  accept=".geojson,.json,.zip"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleByonFileUpload(f);
                  }}
                />
                <div className="byon-divider">OR</div>
                <button
                  type="button"
                  className="civic-btn-primary"
                  onClick={() => void handleLoadSampleEnterpriseByon()}
                >
                  Load Sample Enterprise GeoJSON
                </button>
              </div>
              {lastByonReceipt && (
                <div className="byon-receipt-box">
                  Ingested {lastByonReceipt.segments_ingested} segment(s) into `{lastByonReceipt.tenant_id}`.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* SHA-256 BRIEF MODAL */}
      {briefModal && (
        <div className="modal-backdrop" onClick={() => setBriefModal(null)}>
          <div className="brief-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>SHA-256 Signed Engineering &amp; Municipal Brief</h2>
                <p>
                  Brief ID: <code>{briefModal.brief_id}</code> · SHA-256: <code>{briefModal.brief_sha256.slice(0, 24)}…</code>
                </p>
              </div>
              <div className="brief-modal-actions">
                <button
                  type="button"
                  className="civic-btn-primary"
                  style={{ width: 'auto' }}
                  onClick={() => downloadTextFile(`${briefModal.brief_id}.md`, briefModal.markdown, 'text/markdown')}
                >
                  Download .MD
                </button>
                <button type="button" className="mini-btn" onClick={() => setBriefModal(null)}>
                  Close
                </button>
              </div>
            </div>
            <pre className="brief-markdown-preview">{briefModal.markdown}</pre>
          </div>
        </div>
      )}

      {/* SIDE-BY-SIDE SITE COMPARISON MODAL */}
      {comparisonData && (
        <SiteCompareModal
          comparison={comparisonData}
          onClose={() => setComparisonData(null)}
          onInspectSite={(lon, lat) => {
            setFlyToTarget({ lon, lat, label: 'Compared Site', nonce: Date.now() });
            void inspectSiteAt(lon, lat, null);
          }}
        />
      )}

      {/* NEIGHBOURHOOD EXECUTIVE BRIEF MODAL */}
      {neighbourhoodBrief && (
        <div className="modal-backdrop" onClick={() => setNeighbourhoodBrief(null)}>
          <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>
                  {neighbourhoodBrief.area_name} (#{neighbourhoodBrief.area_code})
                </h2>
                <p>
                  {neighbourhoodBrief.classification || 'Toronto Neighbourhood'} ·{' '}
                  {neighbourhoodBrief.area_km2.toFixed(2)} km&sup2; · SHA-256:{' '}
                  <code>{neighbourhoodBrief.brief_sha256.slice(0, 20)}…</code>
                </p>
              </div>
              <div className="brief-modal-actions">
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() => void handleSaveNeighbourhoodToProject(neighbourhoodBrief)}
                >
                  + Save to Project
                </button>
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() =>
                    downloadTextFile(
                      `toronto-neighbourhood-${neighbourhoodBrief.area_code}.md`,
                      neighbourhoodBrief.markdown,
                      'text/markdown;charset=utf-8'
                    )
                  }
                >
                  Download .MD
                </button>
                <button
                  type="button"
                  className="civic-btn-primary"
                  style={{ width: 'auto' }}
                  onClick={() => printNeighbourhoodBriefReport(neighbourhoodBrief)}
                >
                  Print / Save PDF
                </button>
                <button type="button" className="mini-btn" onClick={() => setNeighbourhoodBrief(null)}>
                  Close
                </button>
              </div>
            </div>
            <div className="nbhd-brief-body">
              <div className="nbhd-kpi-strip">
                <div className="kpi-box">
                  <span className="kpi-label">Under Review AIC</span>
                  <strong className="kpi-value">{neighbourhoodBrief.under_review_apps}</strong>
                  <span className="kpi-sub">{neighbourhoodBrief.total_apps} total AIC records</span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Active Building Permits</span>
                  <strong className="kpi-value">{neighbourhoodBrief.active_permits.toLocaleString()}</strong>
                  <span className="kpi-sub">
                    +${neighbourhoodBrief.dwelling_units_created.toLocaleString()} dwelling units
                  </span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Est. Construction Value</span>
                  <strong className="kpi-value text-emerald">
                    ${neighbourhoodBrief.est_const_cost_m.toLocaleString()}M
                  </strong>
                  <span className="kpi-sub">Active permit total</span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Civic Ops &amp; Facilities</span>
                  <strong className="kpi-value">{neighbourhoodBrief.high_impact_roads_count} High Closures</strong>
                  <span className="kpi-sub">{neighbourhoodBrief.civic_facilities_count} reporting facilities</span>
                </div>
              </div>
              <pre className="brief-markdown-preview">{neighbourhoodBrief.markdown}</pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
