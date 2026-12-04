/**
 * ASTER Civic Twin — Citywide Toronto Daylight Civic GIS Workbench
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { worldApi } from './api';
import { downloadTextFile, exportRowsToCsv } from './csvExport';
import {
  buildSiteVerdict,
  describeAppType,
  describeScenarioType,
  describeZoningCode,
  formatCurrencyCAD,
} from './humanize';
import { formatClock, interpolateActiveVehicles, interpolatePipelineFlowPulses } from './matrixSim';
import { printNeighbourhoodBriefReport, printSiteDossierReport } from './printReport';
import { SiteCompareModal } from './SiteCompareModal';
import { buildShareUrl, parseInitialUrlState, syncUrlState, type PipelineSubView, type ViewLayout } from './urlState';
import type {
  AccessibilityMode,
  AccessibilityResult,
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
  CivicRoadRestrictionRow,
  CivicRoadRestrictionsResponse,
  CivicSummary,
  CitywidePermitRow,
  CorridorAuditResult,
  EvidenceBriefResponse,
  FlyToTarget,
  IntegrityDigRippleResult,
  MapBbox,
  NeighbourhoodBrief,
  NeighbourhoodRow,
  PermitsCollection,
  PipelinesPayload,
  RenderMode3D,
  RoadClosureRippleResult,
  RoadsCollection,
  SavedScenarioItem,
  SavedSiteItem,
  SelectedEntity,
  ShadowHousingResult,
  SiteComparisonResponse,
  SiteDossier,
  SolarDatePreset,
  TenantSummaryItem,
  UnifiedSearchItem,
  WorkbenchTab,
  ZoningCollection,
} from './types';
import { WorldMap2D } from './WorldMap2D';
import { WorldScene3D } from './WorldScene3D';

const SNAP_2025 = 'yonge-eglinton-2026-pilot-v1';
const WATCHLIST_KEY = 'aster-civic-watchlist-v1';
const ENV_GOOGLE_MAPS_KEY = (import.meta.env.VITE_GOOGLE_MAPS_API_KEY || '').trim();

const TORONTO_DISTRICTS: { id: string; label: string; lon: number; lat: number }[] = [
  { id: 'yonge-eglinton', label: 'Yonge & Eglinton (Midtown)', lon: -79.3984, lat: 43.7068 },
  { id: 'downtown', label: 'Downtown / City Hall', lon: -79.3839, lat: 43.6534 },
  { id: 'financial', label: 'Financial District / Union', lon: -79.3814, lat: 43.6476 },
  { id: 'north-york', label: 'North York Centre', lon: -79.4134, lat: 43.7675 },
  { id: 'scarborough', label: 'Scarborough Town Centre', lon: -79.2578, lat: 43.7731 },
  { id: 'etobicoke', label: 'Etobicoke / Six Points', lon: -79.5348, lat: 43.6458 },
  { id: 'waterfront', label: 'Waterfront / Queens Quay', lon: -79.3804, lat: 43.6388 },
];

const SOLAR_DATE_CONFIG: Record<SolarDatePreset, { iso: string; offset: number; shortLabel: string }> = {
  spring_equinox: { iso: '2026-03-21', offset: -4, shortLabel: 'Mar 21 Eqx' },
  summer_solstice: { iso: '2026-06-21', offset: -4, shortLabel: 'Jun 21 Sum' },
  autumn_equinox: { iso: '2026-09-21', offset: -4, shortLabel: 'Sep 21 Eqx' },
  winter_solstice: { iso: '2026-12-21', offset: -5, shortLabel: 'Dec 21 Win' },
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

function appStatusPillClass(status: string | null): string {
  const s = (status || '').toLowerCase();
  if (s.includes('review') || s.includes('received')) return 'pill pill-blue';
  if (s.includes('appeal')) return 'pill pill-amber';
  if (s.includes('approved') || s.includes('noac') || s.includes('issued')) return 'pill pill-emerald';
  return 'pill pill-slate';
}

function impactPillClass(impact: string): string {
  const s = impact.toLowerCase();
  if (s === 'high') return 'pill pill-red';
  if (s === 'medium') return 'pill pill-amber';
  return 'pill pill-blue';
}

export function WorldApp() {
  const initialUrl = useMemo(() => parseInitialUrlState(), []);

  const [layout, setLayout] = useState<ViewLayout>(initialUrl.layout ?? '2d');
  const [renderMode, setRenderMode] = useState<RenderMode3D>('architectural');
  const [activeTab, setActiveTab] = useState<WorkbenchTab>(initialUrl.tab ?? 'applications');
  const [pipelineView, setPipelineView] = useState<PipelineSubView>(initialUrl.pipelineView ?? 'apps');
  const [leftOpen, setLeftOpen] = useState(true);
  const [layersMenuOpen, setLayersMenuOpen] = useState(false);
  const [syncSplitCamera, setSyncSplitCamera] = useState(true);
  const [copiedShareLink, setCopiedShareLink] = useState(false);

  // Layer toggles
  const [showBuildings, setShowBuildings] = useState(true);
  const [showZoning, setShowZoning] = useState(false);
  const [showPlanningApps, setShowPlanningApps] = useState(true);
  const [showCitywidePermits, setShowCitywidePermits] = useState(false);
  const [choroplethMetric, setChoroplethMetric] = useState<ChoroplethMetric>(initialUrl.choro ?? 'none');
  const [showRoadRestrictions, setShowRoadRestrictions] = useState(true);
  const [showEnergyFacilities, setShowEnergyFacilities] = useState(false);
  const [showPermits, setShowPermits] = useState(false);
  const [showSubsurface, setShowSubsurface] = useState(false);
  const [subsurfaceXray, setSubsurfaceXray] = useState(false);

  // Citywide summary & viewport bbox
  const [civicSummary, setCivicSummary] = useState<CivicSummary | null>(null);
  const [viewportBbox, setViewportBbox] = useState<MapBbox | null>(null);
  const [districtId, setDistrictId] = useState('yonge-eglinton');
  const [flyToTarget, setFlyToTarget] = useState<FlyToTarget | null>(() =>
    initialUrl.site ? { lon: initialUrl.site.lon, lat: initialUrl.site.lat, label: 'Shared Site', nonce: Date.now() } : null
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

  // Tab 2: Road Ops filter state
  const [roadQuery, setRoadQuery] = useState('');
  const [roadImpact, setRoadImpact] = useState('');
  const [roadSource, setRoadSource] = useState('');
  const [roadMapBoundsOnly, setRoadMapBoundsOnly] = useState(false);
  const [roadsData, setRoadsData] = useState<CivicRoadRestrictionsResponse | null>(null);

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
  const [dossierOpen, setDossierOpen] = useState(false);
  const [dossierLoading, setDossierLoading] = useState(false);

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

  // Initial load: summary, road graph, tenants, initial applications, road ops, and energy
  useEffect(() => {
    let cancelled = false;
    Promise.all([worldApi.getCivicSummary(), worldApi.getRoads(), worldApi.getTenants()])
      .then(([sum, rds, tList]) => {
        if (cancelled) return;
        setCivicSummary(sum);
        setRoadsGraph(rds);
        setTenants(tList);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to connect to FastAPI Civic Engine (:8050)');
      });
    return () => {
      cancelled = true;
    };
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

  // URL Deep-Link Synchronization + initial site inspection if ?site=lon,lat
  useEffect(() => {
    syncUrlState({
      tab: activeTab,
      layout,
      pipelineView,
      site: selectedSitePoint,
      status: appStatus,
      ward: appWard,
      appType,
      choro: choroplethMetric,
    });
  }, [activeTab, layout, pipelineView, selectedSitePoint, appStatus, appWard, appType, choroplethMetric]);

  useEffect(() => {
    const startSite = initialUrl.site ?? { lon: -79.3984, lat: 43.7068 };
    void inspectSiteAt(startSite.lon, startSite.lat, null);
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

  async function inspectSiteAt(lon: number, lat: number, featureId?: string | null) {
    setSelectedSitePoint({ lon, lat });
    setDossierOpen(true);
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
    void inspectSiteAt(item.lon, item.lat, null);
  }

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
      status: appStatus,
      ward: appWard,
      appType,
      choro: choroplethMetric,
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
    (showZoning ? 1 : 0) +
    (showPlanningApps ? 1 : 0) +
    (showCitywidePermits ? 1 : 0) +
    (choroplethMetric !== 'none' ? 1 : 0) +
    (showRoadRestrictions ? 1 : 0) +
    (showEnergyFacilities ? 1 : 0) +
    (showSubsurface ? 1 : 0);

  return (
    <div className="civic-shell">
      {/* TOP BAR */}
      <header className="civic-topbar">
        <div className="brand-block">
          <div className="brand-title-row">
            <h1>Toronto Civic Twin</h1>
            <span className={showSubsurface && tenantId !== 'public_demo' ? 'safety-badge badge-enterprise' : 'crs-badge'}>
              {showSubsurface ? (tenantId === 'public_demo' ? 'PIPELINE MODE' : `TENANT: ${tenantId}`) : 'CITY OF TORONTO'}
            </span>
          </div>
          <p className="brand-subtitle">
            {civicSummary
              ? `${civicSummary.counts.buildings_3d_citywide.toLocaleString()} Buildings · ${civicSummary.counts.planning_applications.toLocaleString()} Dev Applications · ${civicSummary.counts.citywide_building_permits.toLocaleString()} Permits`
              : 'Connecting to City of Toronto Spatial DB…'}
          </p>
        </div>

        <div className="omnibox-wrap">
          <input
            type="search"
            className="omnibox-input"
            aria-label="Search Toronto addresses, development applications, or facilities"
            placeholder="Search any Toronto address, street, or project (e.g. 100 Queen St W)…"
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

        <div className="topbar-controls">
          <select
            aria-label="Jump to Toronto district"
            className="civic-select"
            style={{ width: 195 }}
            value={districtId}
            onChange={(e) => handleSelectDistrict(e.target.value)}
          >
            {TORONTO_DISTRICTS.map((d) => (
              <option key={d.id} value={d.id}>
                {d.label}
              </option>
            ))}
          </select>

          <div className="segmented-group" role="group" aria-label="Viewport layout">
            <button
              type="button"
              className={layout === '2d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('2d')}
            >
              2D Map
            </button>
            <button
              type="button"
              className={layout === '3d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('3d')}
            >
              3D View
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
            className={copiedShareLink ? 'civic-btn active' : 'civic-btn'}
            onClick={handleCopyShareLink}
            title="Copy deep link to current map view, filters, and selected site"
          >
            {copiedShareLink ? 'Copied!' : 'Share Link'}
          </button>

          {layout === 'split' && (
            <button
              type="button"
              className={syncSplitCamera ? 'civic-btn active' : 'civic-btn'}
              onClick={() => setSyncSplitCamera((v) => !v)}
              title="Synchronize 3D camera when panning the 2D map"
            >
              Sync 2D&rarr;3D
            </button>
          )}

          <div className="layers-menu-wrap">
            <button
              type="button"
              className={layersMenuOpen ? 'civic-btn active' : 'civic-btn'}
              onClick={() => setLayersMenuOpen((v) => !v)}
            >
              Map Layers ({activeLayerCount})
            </button>
            {layersMenuOpen && (
              <div className="layers-popover" role="dialog" aria-label="Map layers">
                <div className="layers-popover-header">
                  <strong>Choose What Appears on Map</strong>
                  <button type="button" className="mini-btn" onClick={() => setLayersMenuOpen(false)}>
                    Done
                  </button>
                </div>
                <label className="layer-check-item">
                  <input type="checkbox" checked={showBuildings} onChange={(e) => setShowBuildings(e.target.checked)} />
                  <div>
                    <span>Building Footprints (428k)</span>
                    <small>All Toronto 3D building outlines</small>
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
                    <span>Development Applications (25.7k)</span>
                    <small>Rezoning, site plan &amp; official plan filings</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showCitywidePermits}
                    onChange={(e) => setShowCitywidePermits(e.target.checked)}
                  />
                  <div>
                    <span>Active Building Permits (192k)</span>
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
                    <span>Road Closures (2,489)</span>
                    <small>Active lane closures &amp; construction detours</small>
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
                <label className="layer-check-item">
                  <input type="checkbox" checked={matrixMode} onChange={(e) => setMatrixMode(e.target.checked)} />
                  <div>
                    <span>Live TTC Transit (Midtown)</span>
                    <small>Scheduled subway, LRT &amp; bus movement</small>
                  </div>
                </label>
                <label className="layer-check-item">
                  <input type="checkbox" checked={showSubsurface} onChange={(e) => setShowSubsurface(e.target.checked)} />
                  <div>
                    <span>Underground Pipelines (Demo / Upload)</span>
                    <small>Buried gas lines &amp; safety setback zones</small>
                  </div>
                </label>
              </div>
            )}
          </div>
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
        {leftOpen && (
          <aside className="left-workbench-rail" aria-label="Civic Data Workbench">
            <div className="workbench-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'applications'}
                className={activeTab === 'applications' ? 'wb-tab active' : 'wb-tab'}
                onClick={() => setActiveTab('applications')}
              >
                Development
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

            {/* TAB 1: DEVELOPMENT APPLICATIONS & ACTIVE BUILDING PERMITS */}
            {activeTab === 'applications' && (
              <>
                <div className="tab-intro-banner">
                  Browse Toronto planning filings and active construction permits. Click any project to inspect it on
                  the map.
                </div>
                <div className="wb-filter-bar">
                  <div className="segmented-group full-width-seg">
                    <button
                      type="button"
                      className={pipelineView === 'apps' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setPipelineView('apps')}
                    >
                      Dev Applications ({civicSummary?.counts.planning_applications.toLocaleString() ?? '25,760'})
                    </button>
                    <button
                      type="button"
                      className={pipelineView === 'permits' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => {
                        setPipelineView('permits');
                        setShowCitywidePermits(true);
                      }}
                    >
                      Building Permits ({civicSummary?.counts.citywide_building_permits.toLocaleString() ?? '192,048'})
                    </button>
                  </div>
                </div>

                {pipelineView === 'apps' ? (
                  <>
                    <div className="wb-filter-bar">
                      <div className="wb-header-row">
                        <span className="wb-count-copy">
                          <strong>{appsData?.total_matching.toLocaleString() ?? '—'}</strong> matching AIC records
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
              <>
                <div className="tab-intro-banner">
                  Compare all 158 Toronto neighbourhoods by active development, construction value, and road closures.
                </div>
                <div className="wb-filter-bar">
                  <div className="wb-header-row">
                    <span className="wb-count-copy">
                      <strong>{nbhdsData?.total ?? 158}</strong> Toronto Neighbourhoods
                    </span>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!nbhdsData?.rows.length}
                      onClick={() =>
                        nbhdsData &&
                        exportRowsToCsv(
                          'toronto-158-neighbourhoods.csv',
                          [
                            { key: 'area_code', header: 'Code' },
                            { key: 'area_name', header: 'Neighbourhood' },
                            { key: 'under_review_apps', header: 'Under Review Apps' },
                            { key: 'total_apps', header: 'Total AIC Apps' },
                            { key: 'active_permits', header: 'Active Permits' },
                            { key: 'est_const_cost_m', header: 'Est Const Cost ($M)' },
                            { key: 'dwelling_units_created', header: 'Units Created' },
                            { key: 'high_impact_roads_count', header: 'High-Impact Roads' },
                            { key: 'civic_facilities_count', header: 'Civic Facilities' },
                          ],
                          nbhdsData.rows
                        )
                      }
                    >
                      Export CSV
                    </button>
                  </div>
                  <input
                    type="search"
                    className="civic-input"
                    placeholder="Filter 158 neighbourhoods (e.g. Annex, Scarborough)…"
                    value={nbhdQuery}
                    onChange={(e) => setNbhdQuery(e.target.value)}
                  />
                  <div className="filter-grid-2">
                    <select
                      aria-label="Map choropleth shading"
                      className="civic-select"
                      value={choroplethMetric}
                      onChange={(e) => setChoroplethMetric(e.target.value as ChoroplethMetric)}
                    >
                      <option value="none">Map Shade: Off</option>
                      <option value="under_review_apps">Shade: Under Review Apps</option>
                      <option value="active_permits">Shade: Active Permits</option>
                      <option value="est_const_cost_m">Shade: Construction ($M)</option>
                      <option value="high_impact_roads_count">Shade: High Road Ops</option>
                    </select>
                    <select
                      aria-label="Sort neighbourhoods"
                      className="civic-select"
                      value={nbhdSortBy}
                      onChange={(e) => setNbhdSortBy(e.target.value)}
                    >
                      <option value="under_review_apps">Sort: Under Review</option>
                      <option value="est_const_cost_m">Sort: Construction $M</option>
                      <option value="active_permits">Sort: Active Permits</option>
                      <option value="dwelling_units_created">Sort: Units Created</option>
                      <option value="high_impact_roads_count">Sort: Road Ops</option>
                      <option value="area_name">Sort: A–Z Name</option>
                    </select>
                  </div>
                </div>

                <div className="wb-scroll-list">
                  {nbhdsData?.rows.map((nb: NeighbourhoodRow) => (
                    <button
                      key={nb.area_code}
                      type="button"
                      className={
                        neighbourhoodBrief?.area_code === nb.area_code ? 'record-card selected' : 'record-card'
                      }
                      onClick={() => void handleOpenNeighbourhoodBrief(nb.area_code)}
                    >
                      <div className="record-card-top">
                        <span className="record-title">{nb.area_name}</span>
                        <span className="pill pill-blue">{nb.under_review_apps} Review</span>
                      </div>
                      <div className="record-meta">
                        {nb.active_permits.toLocaleString()} permits · ${nb.est_const_cost_m.toLocaleString()}M · +
                        {nb.dwelling_units_created.toLocaleString()} units
                      </div>
                    </button>
                  ))}
                </div>
              </>
            )}

            {/* TAB 3: CITYWIDE ROAD OPS */}
            {activeTab === 'roads' && (
              <>
                <div className="tab-intro-banner">
                  Active street and lane closures across Toronto. Click any closure to inspect nearby detours.
                </div>
                <div className="wb-filter-bar">
                  <div className="wb-header-row">
                    <span className="wb-count-copy">
                      <strong>{roadsData?.total_matching.toLocaleString() ?? '—'}</strong> restrictions (
                      {roadsData?.impact_counts.High ?? 0} High)
                    </span>
                    <button
                      type="button"
                      className="mini-btn"
                      disabled={!roadsData?.rows.length}
                      onClick={() =>
                        roadsData &&
                        exportRowsToCsv(
                          'toronto-road-restrictions.csv',
                          [
                            { key: 'road', header: 'Road' },
                            { key: 'name', header: 'Location' },
                            { key: 'max_impact', header: 'Impact' },
                            { key: 'source', header: 'Agency' },
                            { key: 'contractor', header: 'Contractor' },
                            { key: 'schedule', header: 'Schedule' },
                            { key: 'directions_affected', header: 'Directions' },
                            { key: 'description', header: 'Description' },
                          ],
                          roadsData.rows
                        )
                      }
                    >
                      Export CSV
                    </button>
                  </div>
                  <input
                    type="search"
                    className="civic-input"
                    placeholder="Filter by street, intersection, or contractor…"
                    value={roadQuery}
                    onChange={(e) => setRoadQuery(e.target.value)}
                  />
                  <div className="filter-grid-2">
                    <select className="civic-select" value={roadImpact} onChange={(e) => setRoadImpact(e.target.value)}>
                      <option value="">All Impacts ({civicSummary?.counts.road_restrictions_citywide ?? 2489})</option>
                      <option value="High">High Impact Only</option>
                      <option value="Medium">Medium Impact Only</option>
                      <option value="Low">Low Impact Only</option>
                    </select>
                    <select className="civic-select" value={roadSource} onChange={(e) => setRoadSource(e.target.value)}>
                      <option value="">All Agencies</option>
                      {civicSummary?.facets.road_sources.slice(0, 15).map((src) => (
                        <option key={src} value={src}>
                          {src}
                        </option>
                      ))}
                    </select>
                  </div>
                  <label className="checkbox-inline">
                    <input
                      type="checkbox"
                      checked={roadMapBoundsOnly}
                      onChange={(e) => setRoadMapBoundsOnly(e.target.checked)}
                    />
                    <span>Current map area</span>
                  </label>
                </div>

                <div className="wb-scroll-list">
                  {roadsData?.rows.map((rr) => (
                    <button
                      key={rr.id}
                      type="button"
                      className={
                        selectedEntity?.kind === 'restriction' && selectedEntity.data.id === rr.id
                          ? 'record-card selected'
                          : 'record-card'
                      }
                      onClick={() => handleClickRoadRow(rr)}
                    >
                      <div className="record-card-top">
                        <span className="record-title">{rr.road}</span>
                        <span className={impactPillClass(rr.max_impact)}>{rr.max_impact}</span>
                      </div>
                      <div className="record-meta">
                        <span>{rr.name}</span>
                      </div>
                      <div className="record-meta">
                        <span>{rr.source}</span>
                        <span>&middot; {rr.schedule}</span>
                      </div>
                    </button>
                  ))}
                </div>
              </>
            )}

            {/* TAB 4: ENERGY & DECARBONIZATION REGISTRY */}
            {activeTab === 'energy' && (
              <>
                <div className="tab-intro-banner">
                  Toronto&apos;s 247 municipal reporting facilities and 2024 Ontario building energy &amp; carbon
                  benchmarks.
                </div>
                <div className="wb-filter-bar">
                  <div className="segmented-group full-width-seg">
                    <button
                      type="button"
                      className={energySubTab === 'facilities' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setEnergySubTab('facilities')}
                    >
                      Municipal Sites ({energyData?.returned ?? 247})
                    </button>
                    <button
                      type="button"
                      className={energySubTab === 'ewrb' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setEnergySubTab('ewrb')}
                    >
                      EWRB 2024 Benchmarks ({energyData?.cohorts.length ?? 37})
                    </button>
                  </div>

                  {energySubTab === 'facilities' ? (
                    <>
                      <div className="wb-header-row">
                        <span className="wb-count-copy">
                          <strong>{energyData?.returned ?? 0}</strong> of {energyData?.total_facilities ?? 247} sites
                        </span>
                        <button
                          type="button"
                          className="mini-btn"
                          disabled={!energyData?.facilities.length}
                          onClick={() =>
                            energyData &&
                            exportRowsToCsv(
                              'toronto-municipal-energy-facilities.csv',
                              [
                                { key: 'name', header: 'Facility Name' },
                                { key: 'property_type', header: 'Property Type' },
                                { key: 'address', header: 'Address' },
                                { key: 'region', header: 'Region' },
                                { key: 'lon', header: 'Longitude' },
                                { key: 'lat', header: 'Latitude' },
                              ],
                              energyData.facilities
                            )
                          }
                        >
                          Export CSV
                        </button>
                      </div>
                      <input
                        type="search"
                        className="civic-input"
                        placeholder="Search library, fire station, rec centre…"
                        value={energyQuery}
                        onChange={(e) => setEnergyQuery(e.target.value)}
                      />
                      <select
                        className="civic-select"
                        value={energyType}
                        onChange={(e) => setEnergyType(e.target.value)}
                      >
                        <option value="">All Property Types</option>
                        {civicSummary?.facets.energy_property_types.map((pt) => (
                          <option key={pt} value={pt}>
                            {pt}
                          </option>
                        ))}
                      </select>
                      <label className="checkbox-inline">
                        <input
                          type="checkbox"
                          checked={energyMapBoundsOnly}
                          onChange={(e) => setEnergyMapBoundsOnly(e.target.checked)}
                        />
                        <span>Current map area</span>
                      </label>
                    </>
                  ) : (
                    <div className="wb-header-row">
                      <span className="wb-count-copy">2024 Ontario EWRB Large Building Medians</span>
                      <button
                        type="button"
                        className="mini-btn"
                        disabled={!energyData?.cohorts.length}
                        onClick={() =>
                          energyData &&
                          exportRowsToCsv(
                            'ontario-ewrb-2024-toronto-benchmarks.csv',
                            [
                              { key: 'property_type', header: 'Property Type' },
                              { key: 'reporting_records', header: 'Records' },
                              { key: 'median_site_eui', header: 'Site EUI (GJ/m2)' },
                              { key: 'median_gas_intensity', header: 'Gas (GJ/m2)' },
                              { key: 'median_electricity_intensity', header: 'Electricity (GJ/m2)' },
                              { key: 'median_ghg_intensity', header: 'GHG (kgCO2e/m2)' },
                            ],
                            energyData.cohorts
                          )
                        }
                      >
                        Export CSV
                      </button>
                    </div>
                  )}
                </div>

                <div className="wb-scroll-list">
                  {energySubTab === 'facilities'
                    ? energyData?.facilities.map((fac) => (
                        <button
                          key={fac.facility_id}
                          type="button"
                          className={
                            selectedEntity?.kind === 'energy_facility' &&
                            selectedEntity.data.facility_id === fac.facility_id
                              ? 'record-card selected'
                              : 'record-card'
                          }
                          onClick={() => handleClickEnergyRow(fac)}
                        >
                          <div className="record-card-top">
                            <span className="record-title">{fac.name}</span>
                            <span className="pill pill-emerald">{fac.property_type || 'Facility'}</span>
                          </div>
                          <div className="record-meta">
                            <span>{fac.address || fac.region || 'City of Toronto'}</span>
                          </div>
                        </button>
                      ))
                    : energyData && (
                        <div className="data-table-wrap">
                          <table className="data-table">
                            <thead>
                              <tr>
                                <th>Building Type</th>
                                <th>Energy Use</th>
                                <th>Natural Gas</th>
                                <th>Emissions</th>
                              </tr>
                            </thead>
                            <tbody>
                              {energyData.cohorts.map((c) => (
                                <tr key={c.cohort_id}>
                                  <td title={`${c.reporting_records} properties`}>{c.property_type}</td>
                                  <td>{c.median_site_eui !== null ? c.median_site_eui.toFixed(2) : '—'}</td>
                                  <td>{c.median_gas_intensity !== null ? c.median_gas_intensity.toFixed(2) : '—'}</td>
                                  <td>{c.median_ghg_intensity !== null ? c.median_ghg_intensity.toFixed(1) : '—'}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                </div>
              </>
            )}

            {/* TAB 5: SAVED WATCHLIST & ON-DEMAND SIMULATORS */}
            {activeTab === 'tools' && (
              <div className="wb-scroll-list">
                <div className="tab-intro-banner" style={{ borderRadius: 7, border: '1px solid var(--border-subtle)' }}>
                  Compare saved parcels side-by-side, replay past studies, or run shadow, housing &amp; 15-minute access
                  analysis on any Toronto site.
                </div>
                <details className="tool-accordion" open>
                  <summary>
                    <span>Saved Sites Watchlist ({watchlist.length})</span>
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
                      <ul className="mini-list">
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

                <details className="tool-accordion" open>
                  <summary>
                    <span>Saved Scenarios History ({savedScenarios.length})</span>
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
                      <ul className="mini-list">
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
                    <span>Shadow, Sun-Access &amp; Housing Yield (Citywide)</span>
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
                        <button type="button" className="mini-btn" onClick={() => setShadowHousing(null)}>
                          Clear Shadow
                        </button>
                      </div>
                    )}
                  </div>
                </details>

                <details className="tool-accordion">
                  <summary>
                    <span>15-Min City &amp; EMS Isochrones (Citywide)</span>
                    <span className="pill pill-emerald">Citywide</span>
                  </summary>
                  <div className="tool-accordion-body">
                    <div className="segmented-group full-width-seg">
                      <button
                        type="button"
                        className={accessMode === 'walk' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('walk')}
                      >
                        Walk 5/10/15m
                      </button>
                      <button
                        type="button"
                        className={accessMode === 'cycle' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('cycle')}
                      >
                        Cycle 3/6/10m
                      </button>
                      <button
                        type="button"
                        className={accessMode === 'ems_drive' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setAccessMode('ems_drive')}
                      >
                        EMS 2/4/6m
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
                            <span className="kpi-label">{accessibilityResult.target_benchmark_min}m Coverage</span>
                            <strong className="kpi-value">
                              {accessibilityResult.target_coverage_pct_scenario.toFixed(1)}%
                            </strong>
                            <span className="kpi-sub">
                              {accessibilityResult.transit_stops_within_5min_scenario} TTC stops &le;5m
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
              </div>
            )}
          </aside>
        )}

        <button
          type="button"
          className={leftOpen ? 'rail-collapse-btn' : 'rail-collapse-btn is-collapsed'}
          title={leftOpen ? 'Collapse workbench panel' : 'Expand workbench panel'}
          onClick={() => setLeftOpen((v) => !v)}
        >
          {leftOpen ? '‹' : '›'}
        </button>

        {/* CENTER MAP / 3D VIEWPORT */}
        <main className="center-stage-column">
          <div className={`viewports-stage layout-${layout}`}>
            {(layout === 'split' || layout === '3d') && (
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
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
                showZoning={showZoning}
                showPlanningApps={showPlanningApps}
                showEnergyFacilities={showEnergyFacilities}
                showSubsurface={showSubsurface}
                flyToTarget={flyToTarget}
                selectedEntity={selectedEntity}
                renderMode={renderMode}
                simSeconds={simSeconds}
                googleApiKey={activeGoogleKey}
                onSelectRenderMode={setRenderMode}
                onSetSessionGoogleKey={handleSetSessionGoogleKey}
                onSelectEntity={setSelectedEntity}
                onPickCoordinate={handlePickCoordinate}
                onInspectCoordinate={(lon, lat, fid) => void inspectSiteAt(lon, lat, fid)}
                onViewportChange={setViewportBbox}
              />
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
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
                showZoning={showZoning}
                showPlanningApps={showPlanningApps}
                appTileFilterQuery={appTileFilterQuery}
                showCitywidePermits={showCitywidePermits}
                permitTileFilterQuery={permitTileFilterQuery}
                choroplethMetric={choroplethMetric}
                showEnergyFacilities={showEnergyFacilities}
                showSubsurface={showSubsurface}
                flyToTarget={flyToTarget}
                onSelectEntity={setSelectedEntity}
                onPickCoordinate={handlePickCoordinate}
                onInspectCoordinate={(lon, lat, fid) => void inspectSiteAt(lon, lat, fid)}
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

        {/* CONTEXTUAL RIGHT SITE DOSSIER DRAWER */}
        {dossierOpen && (
          <aside className="dossier-drawer" aria-label="Toronto Site Dossier">
            <div className="dossier-header">
              <div className="dossier-title-row">
                <div>
                  <h2>
                    {dossierLoading
                      ? 'Resolving Site Dossier…'
                      : siteDossier?.matched_address ||
                        siteDossier?.building?.feature_id ||
                        'Selected Toronto Site'}
                  </h2>
                  <span className="dossier-subtitle">
                    {siteDossier
                      ? `${siteDossier.neighbourhood_name ? `${siteDossier.neighbourhood_name} · ` : ''}${siteDossier.ward_name || 'City of Toronto'} · ${siteDossier.lat.toFixed(5)}, ${siteDossier.lon.toFixed(5)}`
                      : 'Querying PostGIS & 2023 LiDAR…'}
                  </span>
                </div>
                <button type="button" className="mini-btn" onClick={() => setDossierOpen(false)}>
                  Close
                </button>
              </div>

              {siteDossier && (
                <div className="dossier-actions">
                  <button
                    type="button"
                    className={isCurrentSiteSaved ? 'mini-btn active' : 'mini-btn'}
                    onClick={toggleSaveActiveSite}
                  >
                    {isCurrentSiteSaved ? 'Saved' : '+ Save Site'}
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() =>
                      downloadTextFile(
                        `site-dossier-${siteDossier.lon.toFixed(4)}-${siteDossier.lat.toFixed(4)}.md`,
                        siteDossier.markdown,
                        'text/markdown;charset=utf-8'
                      )
                    }
                  >
                    Export .MD
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => {
                      setLayout('3d');
                      setFlyToTarget({
                        lon: siteDossier.lon,
                        lat: siteDossier.lat,
                        label: siteDossier.matched_address || 'Selected Site',
                        nonce: Date.now(),
                      });
                    }}
                  >
                    View 3D
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => printSiteDossierReport(siteDossier)}
                  >
                    Print / PDF
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => {
                      const label = siteDossier.matched_address || `Toronto Site (${siteDossier.lat.toFixed(4)})`;
                      setAccessLon(siteDossier.lon);
                      setAccessLat(siteDossier.lat);
                      setAccessOriginLabel(label);
                      setActiveTab('tools');
                      void handleRunAccessibility(siteDossier.lon, siteDossier.lat, label);
                    }}
                  >
                    15-Min Access
                  </button>
                  <button
                    type="button"
                    className="mini-btn active"
                    onClick={() => {
                      setPropLon(siteDossier.lon);
                      setPropLat(siteDossier.lat);
                      setActiveTab('tools');
                      void handleRunShadowHousing(siteDossier.lon, siteDossier.lat);
                    }}
                  >
                    Run Shadow &amp; Yield
                  </button>
                </div>
              )}
            </div>

            {siteDossier && (
              <div className="dossier-body">
                <div className="site-verdict-box">
                  <strong>Plain-English Site Summary</strong>
                  {buildSiteVerdict(siteDossier)}
                </div>

                <section className="dossier-section">
                  <h3>Zoning Rules, Building Size &amp; Ground Level</h3>
                  <div className="kpi-grid" style={{ marginBottom: 8 }}>
                    <div className="kpi-box">
                      <span className="kpi-label">Official Zoning</span>
                      <strong className="kpi-value">
                        {siteDossier.zoning.zn_zone
                          ? `${siteDossier.zoning.zn_zone} · ${describeZoningCode(siteDossier.zoning.zn_zone).label}`
                          : 'Outside Zoning Layer'}
                      </strong>
                      <span className="kpi-sub">
                        {siteDossier.zoning.height_cap_m !== null
                          ? `Max Height ${siteDossier.zoning.height_cap_m} m (~${Math.max(1, Math.round(siteDossier.zoning.height_cap_m / 3.1))} fl)`
                          : 'No fixed height overlay'}
                        {siteDossier.zoning.fsi_total !== null
                          ? ` · Density ${siteDossier.zoning.fsi_total}× lot`
                          : ''}
                      </span>
                    </div>
                    <div className="kpi-box">
                      <span className="kpi-label">Ground Elevation</span>
                      <strong className="kpi-value">
                        {siteDossier.lidar_elevation.elevation_cgvd2013_m !== null
                          ? `${siteDossier.lidar_elevation.elevation_cgvd2013_m.toFixed(1)} m`
                          : 'Not surveyed'}
                      </strong>
                      <span className="kpi-sub">Above sea level (2023 LiDAR)</span>
                    </div>
                  </div>
                  {siteDossier.building && (
                    <dl className="inspector-dl">
                      <dt>Existing Building</dt>
                      <dd>
                        {siteDossier.building.max_height_m !== null
                          ? `${siteDossier.building.max_height_m} m tall (~${siteDossier.building.estimated_storeys} floors)`
                          : 'Height not recorded'}{' '}
                        · {siteDossier.building.footprint_area_m2.toLocaleString()} m&sup2; footprint
                      </dd>
                      <dt>Data Source</dt>
                      <dd>{siteDossier.building.building_source || 'City of Toronto 3D Massing'}</dd>
                    </dl>
                  )}
                </section>

                <section className="dossier-section">
                  <h3>Nearby Development Filings (within 350 m)</h3>
                  {siteDossier.nearby_applications.length === 0 ? (
                    <p className="record-desc">No development filings recorded within 350 m.</p>
                  ) : (
                    <ul className="mini-list">
                      {siteDossier.nearby_applications.map((app) => (
                        <li key={app.application_id}>
                          <div className="wb-header-row">
                            <strong>
                              {describeAppType(app.application_type)} &middot; {app.application_num}
                            </strong>
                            <span className={appStatusPillClass(app.status)}>{app.status || 'Recorded'}</span>
                          </div>
                          <span>
                            {app.address} ({app.distance_m} m away)
                          </span>
                          {app.description && <p className="record-desc">{app.description}</p>}
                          {app.application_url && (
                            <a href={app.application_url} target="_blank" rel="noreferrer">
                              View City of Toronto Filing &#8599;
                            </a>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="dossier-section">
                  <h3>Active Construction Permits (within 150 m)</h3>
                  {!siteDossier.nearby_permits || siteDossier.nearby_permits.length === 0 ? (
                    <p className="record-desc">No active building permits recorded within 150 m.</p>
                  ) : (
                    <ul className="mini-list">
                      {siteDossier.nearby_permits.map((p) => (
                        <li key={p.permit_id}>
                          <div className="wb-header-row">
                            <strong>
                              {p.permit_type} &middot; {p.permit_num}
                            </strong>
                            <span className={p.ground_disturbance_flag ? 'pill pill-red' : 'pill pill-amber'}>
                              {p.est_const_cost !== null ? formatCurrencyCAD(p.est_const_cost) : p.status}
                            </span>
                          </div>
                          <span>
                            {p.address} ({p.distance_m} m away)
                          </span>
                          <span className="record-meta">
                            Status: {p.status}
                            {p.dwelling_units_created > 0 ? ` · +${p.dwelling_units_created} new units` : ''}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="dossier-section">
                  <h3>Nearby Road Restrictions (within 350m)</h3>
                  {siteDossier.nearby_road_restrictions.length === 0 ? (
                    <p className="record-desc">No active restrictions within 350 m.</p>
                  ) : (
                    <ul className="mini-list">
                      {siteDossier.nearby_road_restrictions.map((rr) => (
                        <li key={rr.id}>
                          <div className="wb-header-row">
                            <strong>{rr.road}</strong>
                            <span className={impactPillClass(rr.max_impact)}>{rr.max_impact}</span>
                          </div>
                          <span>
                            {rr.name} ({rr.distance_m} m)
                          </span>
                          <span className="record-meta">
                            {rr.source} &middot; {rr.schedule}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="dossier-section">
                  <h3>Civic Amenities (within 1 km)</h3>
                  {siteDossier.nearby_civic_facilities.length === 0 ? (
                    <p className="record-desc">No municipal reporting facilities within 1 km.</p>
                  ) : (
                    <ul className="mini-list">
                      {siteDossier.nearby_civic_facilities.map((fac) => (
                        <li key={fac.facility_id}>
                          <div className="wb-header-row">
                            <strong>{fac.name}</strong>
                            <span className="pill pill-slate">{fac.distance_m} m</span>
                          </div>
                          <span className="record-meta">{fac.property_type || 'Civic Facility'}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {siteDossier.energy_benchmark && (
                  <section className="dossier-section">
                    <h3>2024 Ontario Building Energy Benchmark</h3>
                    <dl className="inspector-dl">
                      <dt>Typical Peer</dt>
                      <dd>
                        {siteDossier.energy_benchmark.property_type} ({siteDossier.energy_benchmark.reporting_records}{' '}
                        Toronto buildings)
                      </dd>
                      <dt>Energy Use</dt>
                      <dd>
                        {siteDossier.energy_benchmark.median_site_eui_gj_m2?.toFixed(2) ?? '—'} GJ/m&sup2; total ·{' '}
                        {siteDossier.energy_benchmark.median_gas_gj_m2?.toFixed(2) ?? '—'} gas
                      </dd>
                      <dt>Emissions</dt>
                      <dd>{siteDossier.energy_benchmark.median_ghg_kgco2e_m2?.toFixed(1) ?? '—'} kg CO&#8322;e/m&sup2;</dd>
                    </dl>
                  </section>
                )}
              </div>
            )}
          </aside>
        )}
      </div>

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
