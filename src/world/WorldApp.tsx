/**
 * Proprietary Commercial Application — Toronto Urban & Subsurface Intelligence
 * Unified 3D Surface + Subsurface World Model:
 *   - CSA Z662 / PIR Compliance Auditor
 *   - Phase 3 Rewind & Replay (2018 vs 2025 Skyline & Encroachment Diff)
 *   - Enterprise BYON ("Bring Your Own Network") GeoJSON / Shapefile Tenant Uploader
 *   - 3D What-If Proposed Tower Massing Simulator
 *   - Coupled Integrity Dig & Street Closure City Ripple + SHA-256 Evidence Briefs
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { worldApi } from './api';
import {
  formatClock,
  interpolateActiveVehicles,
  interpolatePipelineFlowPulses,
} from './matrixSim';
import type {
  AccessibilityMode,
  AccessibilityResult,
  BuildingProfile360,
  BuildingsCollection,
  ByonUploadResult,
  CascadeSimulationResult,
  CivicWorkspace,
  CorridorAuditResult,
  EnergyFacilitiesCollection,
  EvidenceBriefResponse,
  FlyToTarget,
  IntegrityDigRippleResult,
  MatrixTelemetryResponse,
  MatrixTransitSchedule,
  PermitsCollection,
  PipelinesPayload,
  PlanningAppsCollection,
  ProposedMassingResult,
  RenderMode3D,
  RewindDiffResponse,
  RoadClosureRippleResult,
  RoadRestrictionsCollection,
  RoadsCollection,
  SelectedEntity,
  ShadowHousingResult,
  SolarDatePreset,
  StudyAreaSummary,
  TenantSummaryItem,
  UnifiedSearchItem,
  ZoningCollection,
} from './types';
import { WorldMap2D } from './WorldMap2D';
import { WorldScene3D } from './WorldScene3D';

type ViewLayout = 'split' | '3d' | '2d';
type TimelineMode = '2025' | '2018' | 'diff';

const SNAP_2025 = 'yonge-eglinton-2026-pilot-v1';
const SNAP_2018 = 'yonge-eglinton-2018-historical-v1';
const ENV_GOOGLE_MAPS_KEY = (import.meta.env.VITE_GOOGLE_MAPS_API_KEY || '').trim();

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
      geometry: {
        type: 'Point',
        coordinates: [-79.3941, 43.7107],
      },
    },
  ],
};

function formatAnomalySummary(anomalyType: string): string {
  if (anomalyType === 'metal_loss_external') return 'Severe Pipe Corrosion';
  if (anomalyType === 'dent') return 'Minor Pipe Dent';
  return anomalyType
    .split('_')
    .map((w) => (w ? w[0].toUpperCase() + w.slice(1) : ''))
    .join(' ');
}

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function WorldApp() {
  const [layout, setLayout] = useState<ViewLayout>('3d');
  const [workspace, setWorkspace] = useState<CivicWorkspace>('planning');
  const [utilitiesSubTab, setUtilitiesSubTab] = useState<'audit' | 'outage'>('audit');
  const [showSubsurface, setShowSubsurface] = useState(false);
  const [layersMenuOpen, setLayersMenuOpen] = useState(false);
  const [timelineMode, setTimelineMode] = useState<TimelineMode>('2025');
  const [subsurfaceXray, setSubsurfaceXray] = useState(false);
  const [showPermits, setShowPermits] = useState(false);

  function handleSelectWorkspace(next: CivicWorkspace) {
    setWorkspace(next);
    if (next === 'planning') {
      setShowSubsurface(false);
    } else if (next === 'mobility') {
      setShowSubsurface(false);
      setShowRoadRestrictions(true);
    } else if (next === 'climate') {
      setShowSubsurface(false);
      setShowEnergyFacilities(true);
    } else if (next === 'utilities') {
      setShowSubsurface(true);
    }
  }

  const [tenantId, setTenantId] = useState<string>('public_demo');
  const [tenants, setTenants] = useState<TenantSummaryItem[]>([]);
  const [byonModalOpen, setByonModalOpen] = useState(false);
  const [byonTenantInput, setByonTenantInput] = useState('utility_alpha');
  const [lastByonReceipt, setLastByonReceipt] = useState<ByonUploadResult | null>(null);

  const [summary, setSummary] = useState<StudyAreaSummary | null>(null);
  const [pipelines, setPipelines] = useState<PipelinesPayload | null>(null);
  const [buildings, setBuildings] = useState<BuildingsCollection | null>(null);
  const [roads, setRoads] = useState<RoadsCollection | null>(null);
  const [permits, setPermits] = useState<PermitsCollection | null>(null);
  const [roadRestrictions, setRoadRestrictions] = useState<RoadRestrictionsCollection | null>(null);
  const [showRoadRestrictions, setShowRoadRestrictions] = useState(false);
  const [zoning, setZoning] = useState<ZoningCollection | null>(null);
  const [showZoning, setShowZoning] = useState(false);
  const [planningApps, setPlanningApps] = useState<PlanningAppsCollection | null>(null);
  const [showPlanningApps, setShowPlanningApps] = useState(false);
  const [energyFacilities, setEnergyFacilities] = useState<EnergyFacilitiesCollection | null>(null);
  const [showEnergyFacilities, setShowEnergyFacilities] = useState(false);
  const [buildingProfile, setBuildingProfile] = useState<BuildingProfile360 | null>(null);
  const [profileLoading, setProfileLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<UnifiedSearchItem[]>([]);
  const [searchOpen, setSearchOpen] = useState(false);
  const [flyToTarget, setFlyToTarget] = useState<FlyToTarget | null>(null);
  const [showKeyEditor, setShowKeyEditor] = useState(false);
  const [keyDraft, setKeyDraft] = useState('');

  const [selectedSegmentId, setSelectedSegmentId] = useState<string>('SEG-YE-EGLINTON-01');
  const [audit, setAudit] = useState<CorridorAuditResult | null>(null);
  const [rewindDiff, setRewindDiff] = useState<RewindDiffResponse | null>(null);
  const [selectedEntity, setSelectedEntity] = useState<SelectedEntity | null>(null);

  // 3D What-If Proposed Massing + Shadow/Housing + 15-Min/EMS Accessibility controls
  const [pickTargetMode, setPickTargetMode] = useState<'none' | 'tower' | 'accessibility'>('none');
  const placementMode = pickTargetMode !== 'none';
  const pickModeLabel =
    pickTargetMode === 'tower'
      ? 'Click any lot on the map to choose proposed tower site'
      : pickTargetMode === 'accessibility'
        ? 'Click any point on the map to set accessibility origin'
        : null;
  const [propLon, setPropLon] = useState<number>(-79.3992);
  const [propLat, setPropLat] = useState<number>(43.7066);
  const [propHeight, setPropHeight] = useState<number>(120);
  const [propWidth, setPropWidth] = useState<number>(38);
  const [propDepth, setPropDepth] = useState<number>(28);
  const [propLabel, setPropLabel] = useState<string>('Hypothetical 38-Storey Transit Tower');
  const [proposedMassing, setProposedMassing] = useState<ProposedMassingResult | null>(null);
  const [shadowDatePreset, setShadowDatePreset] = useState<SolarDatePreset>('spring_equinox');
  const [shadowHour, setShadowHour] = useState<number>(12);
  const [floorToFloorM, setFloorToFloorM] = useState<number>(3.1);
  const [avgUnitAreaM2, setAvgUnitAreaM2] = useState<number>(65);
  const [shadowHousing, setShadowHousing] = useState<ShadowHousingResult | null>(null);

  const [accessMode, setAccessMode] = useState<AccessibilityMode>('walk');
  const [accessLon, setAccessLon] = useState<number>(-79.3985);
  const [accessLat, setAccessLat] = useState<number>(43.7066);
  const [accessOriginLabel, setAccessOriginLabel] = useState<string>('Yonge & Eglinton');
  const [accessIncludeRestrictions, setAccessIncludeRestrictions] = useState<boolean>(true);
  const [accessibilityResult, setAccessibilityResult] = useState<AccessibilityResult | null>(null);

  // City Ripple scenarios
  const [digScenario, setDigScenario] = useState<IntegrityDigRippleResult | null>(null);
  const [roadScenario, setRoadScenario] = useState<RoadClosureRippleResult | null>(null);
  const [activeAnomalyId, setActiveAnomalyId] = useState<string | null>(null);

  // Milestone 2 — Time-Stepped Cascade Physics
  const [includeRoadRestrictions, setIncludeRoadRestrictions] = useState(true);
  const [cascadeResult, setCascadeResult] = useState<CascadeSimulationResult | null>(null);
  const [cascadeStepIdx, setCascadeStepIdx] = useState(0);
  const [cascadePlaying, setCascadePlaying] = useState(false);

  const [briefModal, setBriefModal] = useState<EvidenceBriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Milestone 1 — 24h Matrix Pulse State
  const [matrixMode, setMatrixMode] = useState(false);
  const [isPlaying, setIsPlaying] = useState(true);
  const [simSpeed, setSimSpeed] = useState<1 | 30 | 120>(30);
  const [simSeconds, setSimSeconds] = useState<number>(8 * 3600 + 15 * 60); // 08:15 AM weekday rush
  const [ambientTempC, setAmbientTempC] = useState<number>(-12);
  const [gtfsSchedule, setGtfsSchedule] = useState<MatrixTransitSchedule | null>(null);
  const [matrixTelemetry, setMatrixTelemetry] = useState<MatrixTelemetryResponse | null>(null);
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
  const [renderMode, setRenderMode] = useState<RenderMode3D>(() =>
    activeGoogleKey ? 'photoreal' : 'architectural'
  );

  function handleSetSessionGoogleKey(key: string) {
    setSessionGoogleKey(key);
    try {
      if (key) {
        sessionStorage.setItem('world-google-maps-key', key);
      } else {
        sessionStorage.removeItem('world-google-maps-key');
      }
    } catch {
      // Ignore browser sessionStorage restrictions
    }
  }

  const activeBuildingSnapshot = timelineMode === '2018' ? SNAP_2018 : SNAP_2025;

  // Load road graph, available tenants, and Toronto Road Restrictions once on mount
  useEffect(() => {
    let cancelled = false;
    Promise.all([worldApi.getRoads(), worldApi.getTenants(), worldApi.getRoadRestrictions()])
      .then(([rds, tList, rrs]) => {
        if (cancelled) return;
        setRoads(rds);
        setTenants(tList);
        setRoadRestrictions(rrs);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to connect to FastAPI World Engine (:8050)');
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Reload tenant pipelines & summary whenever tenantId or activeBuildingSnapshot changes
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([worldApi.getSummary(activeBuildingSnapshot, tenantId), worldApi.getPipelines(tenantId)])
      .then(([sum, pipes]) => {
        if (cancelled) return;
        setSummary(sum);
        setPipelines(pipes);
        if (pipes.features.length > 0) {
          const exists = pipes.features.some((f) => f.properties.segment_id === selectedSegmentId);
          if (!exists) {
            setSelectedSegmentId(pipes.features[0].properties.segment_id);
          }
        }
        setDigScenario(null);
        setActiveAnomalyId(null);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load tenant pipelines');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [tenantId, activeBuildingSnapshot]);

  // Reload corridor audit, building exposure, permits, and (when in diff mode) 2018->2025 Rewind Diff
  useEffect(() => {
    if (!selectedSegmentId) return;
    let cancelled = false;

    const tasks: Promise<unknown>[] = [
      worldApi.getCorridorAudit(selectedSegmentId, tenantId),
      worldApi.getBuildings(activeBuildingSnapshot, selectedSegmentId, tenantId),
      worldApi.getPermits(selectedSegmentId, tenantId, true),
      timelineMode === 'diff' ? worldApi.getRewindDiff(selectedSegmentId, tenantId) : Promise.resolve(null),
    ];

    Promise.all(tasks)
      .then(([aud, bldgs, perms, diff]) => {
        if (cancelled) return;
        setAudit(aud as CorridorAuditResult);
        setBuildings(bldgs as BuildingsCollection);
        setPermits(perms as PermitsCollection);
        setRewindDiff(diff as RewindDiffResponse | null);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load corridor intelligence');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedSegmentId, tenantId, activeBuildingSnapshot, timelineMode]);

  const activeRipple: RoadClosureRippleResult | null = digScenario ? digScenario.surface_ripple : roadScenario;
  const activeCascadeFrame = cascadeResult ? cascadeResult.steps[cascadeStepIdx] ?? cascadeResult.steps[0] : null;
  const dependentBuildingIds = cascadeResult ? cascadeResult.dependent_feature_ids : [];
  const disabledEdgeIds: number[] = activeRipple
    ? activeRipple.disabled_edge_ids
    : cascadeResult
      ? [cascadeResult.coupled_surface_edge_id]
      : [];
  const isEnterpriseTenant = tenantId !== 'public_demo';
  const isolatedSegmentId = digScenario
    ? digScenario.segment_id
    : cascadeResult
      ? cascadeResult.segment_id
      : null;

  // Step through 30-min Cascade Wave automatically when Play Wave is active
  useEffect(() => {
    if (!cascadePlaying || !cascadeResult) return;
    const timer = window.setInterval(() => {
      setCascadeStepIdx((prev) => (prev + 1) % cascadeResult.steps.length);
    }, 900);
    return () => window.clearInterval(timer);
  }, [cascadePlaying, cascadeResult]);

  // Lazy-load full weekday GTFS trajectories when Matrix Pulse mode is activated
  useEffect(() => {
    if (!matrixMode || gtfsSchedule) return;
    let cancelled = false;
    worldApi
      .getMatrixTransitSchedule()
      .then((sched) => {
        if (!cancelled) setGtfsSchedule(sched);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load TTC GTFS schedule');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [matrixMode, gtfsSchedule]);

  // Throttled 15 Hz animation loop driving the 24-hour Matrix Simulation Clock
  useEffect(() => {
    if (!matrixMode || !isPlaying) {
      lastFrameRef.current = null;
      return;
    }
    let rafId = 0;
    let lastEmit = 0;

    const tick = (now: number) => {
      if (lastFrameRef.current === null) {
        lastFrameRef.current = now;
      }
      const dtSec = Math.min(0.25, (now - lastFrameRef.current) / 1000);
      lastFrameRef.current = now;
      const nextSec = (simSecondsRef.current + dtSec * simSpeed) % 86400;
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
  }, [matrixMode, isPlaying, simSpeed]);

  // Refresh backend Matrix telemetry (5-minute buckets while playing, exact minute when paused/scrubbed)
  const rawMinute = Math.floor(((simSeconds % 86400) + 86400) % 86400 / 60);
  const telemetryMinute = isPlaying ? Math.floor(rawMinute / 5) * 5 : rawMinute;

  useEffect(() => {
    if (!matrixMode || !selectedSegmentId) return;
    let cancelled = false;
    worldApi
      .getMatrixTelemetry(telemetryMinute, ambientTempC, selectedSegmentId, tenantId)
      .then((res) => {
        if (!cancelled) setMatrixTelemetry(res);
      })
      .catch(() => {
        // Keep last valid telemetry frame during rapid scrubbing
      });
    return () => {
      cancelled = true;
    };
  }, [matrixMode, telemetryMinute, ambientTempC, selectedSegmentId, tenantId]);

  const activeVehicles = useMemo(
    () => (matrixMode && gtfsSchedule ? interpolateActiveVehicles(gtfsSchedule.trajectories, simSeconds) : []),
    [matrixMode, gtfsSchedule, simSeconds]
  );

  const flowPulses = useMemo(
    () => (matrixMode ? interpolatePipelineFlowPulses(pipelines, simSeconds, isolatedSegmentId) : []),
    [matrixMode, pipelines, simSeconds, isolatedSegmentId]
  );

  const thermalBand = matrixTelemetry ? Math.round(matrixTelemetry.corridor_thermal_load_index / 15) : 0;

  function handleSelectEntity(entity: SelectedEntity) {
    setSelectedEntity(entity);
    if (entity.kind === 'pipeline') {
      setSelectedSegmentId(entity.data.segment_id);
    } else if (entity.kind === 'anomaly') {
      setSelectedSegmentId(entity.data.segment_id);
    }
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

  async function handleRunShadowHousing() {
    setBusyAction('Computing 3D Cast Shadows & Housing Yield…');
    setError(null);
    try {
      const res = await worldApi.runShadowHousing({
        lon: propLon,
        lat: propLat,
        width_m: propWidth,
        depth_m: propDepth,
        height_m: propHeight,
        label: propLabel,
        date_preset: shadowDatePreset,
        selected_hour: shadowHour,
        floor_to_floor_m: floorToFloorM,
        avg_unit_area_m2: avgUnitAreaM2,
        tenant_id: tenantId,
      });
      setShadowHousing(res);
      setProposedMassing(null);
      setSimSeconds(shadowHour * 3600);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Shadow & housing simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunAccessibility(
    overrideLon?: number,
    overrideLat?: number,
    overrideLabel?: string,
    overrideMode?: AccessibilityMode
  ) {
    const targetLon = overrideLon ?? accessLon;
    const targetLat = overrideLat ?? accessLat;
    const targetLabel = overrideLabel ?? accessOriginLabel;
    const targetMode = overrideMode ?? accessMode;
    setBusyAction(
      `Computing ${targetMode === 'ems_drive' ? 'EMS/Fire Response' : '15-Minute City'} isochrones…`
    );
    setError(null);
    try {
      const res = await worldApi.runAccessibility({
        lon: targetLon,
        lat: targetLat,
        origin_label: targetLabel,
        mode: targetMode,
        include_road_restrictions: accessIncludeRestrictions,
        extra_disabled_edge_ids: disabledEdgeIds,
        minute_of_day: rawMinute,
        tenant_id: tenantId,
      });
      setAccessibilityResult(res);
      if (accessIncludeRestrictions) {
        setShowRoadRestrictions(true);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Accessibility simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunProposedMassing() {
    setBusyAction('Evaluating 3D What-If Proposed Massing…');
    setError(null);
    try {
      const res = await worldApi.runProposedMassing({
        lon: propLon,
        lat: propLat,
        width_m: propWidth,
        depth_m: propDepth,
        height_m: propHeight,
        label: propLabel,
        segment_id: selectedSegmentId,
        tenant_id: tenantId,
      });
      setProposedMassing(res);
      setShadowHousing(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Proposed massing evaluation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleByonFileUpload(file: File) {
    setBusyAction(`Uploading BYON file ${file.name} to tenant ${byonTenantInput}…`);
    setError(null);
    try {
      const buf = await file.arrayBuffer();
      const res = await worldApi.uploadByonNetwork(byonTenantInput, file.name, buf);
      setLastByonReceipt(res);
      const updatedTenants = await worldApi.getTenants();
      setTenants(updatedTenants);
      setTenantId(res.tenant_id);
      if (res.segment_ids.length > 0) {
        setSelectedSegmentId(res.segment_ids[0]);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'BYON upload failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleLoadSampleEnterpriseByon() {
    setBusyAction(`Seeding sample Enterprise BYON network (${byonTenantInput})…`);
    setError(null);
    try {
      const payload = JSON.stringify(SAMPLE_ENTERPRISE_GEOJSON, null, 2);
      const res = await worldApi.uploadByonNetwork(byonTenantInput, 'broadway-sample-corridor.geojson', payload);
      setLastByonReceipt(res);
      const updatedTenants = await worldApi.getTenants();
      setTenants(updatedTenants);
      setTenantId(res.tenant_id);
      if (res.segment_ids.length > 0) {
        setSelectedSegmentId(res.segment_ids[0]);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Sample BYON upload failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunIntegrityDig(anomalyId: string) {
    setBusyAction(`Running coupled Integrity Dig (${anomalyId})…`);
    setError(null);
    try {
      const res = await worldApi.runIntegrityDig(anomalyId, tenantId);
      setDigScenario(res);
      setRoadScenario(null);
      setActiveAnomalyId(anomalyId);
      setSelectedSegmentId(res.segment_id);
      setAudit(res.corridor_audit);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Integrity Dig simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleRunRoadClosure(edgeId: number) {
    setBusyAction(`Simulating street closure (#${edgeId})…`);
    setError(null);
    try {
      const res = await worldApi.runRoadClosure([edgeId], tenantId);
      setRoadScenario(res);
      setDigScenario(null);
      setActiveAnomalyId(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Street closure simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  function handleRestoreBaseline() {
    setDigScenario(null);
    setRoadScenario(null);
    setActiveAnomalyId(null);
    setCascadeResult(null);
    setCascadePlaying(false);
    setCascadeStepIdx(0);
  }

  async function handleRunCascade() {
    const targetAnom =
      activeAnomalyId ||
      pipelines?.anomalies.find((a) => a.segment_id === selectedSegmentId)?.anomaly_id ||
      pipelines?.anomalies[0]?.anomaly_id;
    if (!targetAnom) {
      setError('No integrity anomaly available in active tenant to trigger cascade physics.');
      return;
    }
    setBusyAction(`Computing 30-min Cascade Physics (${targetAnom})…`);
    setError(null);
    try {
      const res = await worldApi.runCascadeSimulation({
        anomaly_id: targetAnom,
        minute_of_day: rawMinute,
        ambient_temp_c: ambientTempC,
        include_road_restrictions: includeRoadRestrictions,
        tenant_id: tenantId,
      });
      setCascadeResult(res);
      setCascadeStepIdx(res.steps.length - 1);
      setCascadePlaying(true);
      if (includeRoadRestrictions) {
        setShowRoadRestrictions(true);
      }
      setDigScenario(null);
      setRoadScenario(null);
      setActiveAnomalyId(targetAnom);
      setSelectedSegmentId(res.segment_id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Cascade simulation failed');
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExportBrief() {
    setBusyAction('Compiling SHA-256 signed Evidence Brief…');
    setError(null);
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

  const activeExtraLayersCount =
    (showSubsurface ? 1 : 0) +
    (showPermits ? 1 : 0) +
    (showRoadRestrictions ? 1 : 0) +
    (showZoning ? 1 : 0) +
    (showPlanningApps ? 1 : 0) +
    (showEnergyFacilities ? 1 : 0) +
    (subsurfaceXray ? 1 : 0) +
    (timelineMode !== '2025' ? 1 : 0);

  // Lazy-load ASTER ontology layers when toggled ON in Map Layers
  useEffect(() => {
    if (!showZoning || zoning) return;
    worldApi.getZoning().then(setZoning).catch(() => {});
  }, [showZoning, zoning]);

  useEffect(() => {
    if (!showPlanningApps || planningApps) return;
    worldApi.getPlanningApplications().then(setPlanningApps).catch(() => {});
  }, [showPlanningApps, planningApps]);

  useEffect(() => {
    if (!showEnergyFacilities || energyFacilities) return;
    worldApi.getEnergyFacilities().then(setEnergyFacilities).catch(() => {});
  }, [showEnergyFacilities, energyFacilities]);

  // Resolve full 360-degree linked ontology profile whenever a 3D/2D building is clicked
  useEffect(() => {
    if (!selectedEntity || selectedEntity.kind !== 'building') {
      setBuildingProfile(null);
      setProfileLoading(false);
      return;
    }
    let cancelled = false;
    setProfileLoading(true);
    worldApi
      .getBuildingProfile360(
        selectedEntity.data.feature_id,
        activeBuildingSnapshot,
        selectedSegmentId,
        tenantId
      )
      .then((profile) => {
        if (!cancelled) setBuildingProfile(profile);
      })
      .catch(() => {
        if (!cancelled) setBuildingProfile(null);
      })
      .finally(() => {
        if (!cancelled) setProfileLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedEntity, activeBuildingSnapshot, selectedSegmentId, tenantId]);

  // Debounced Omnibox unified search across 525k Toronto addresses, pipes, planning & energy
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
        .catch(() => {
          if (!cancelled) setSearchResults([]);
        });
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [searchQuery, tenantId]);

  function handlePickSearchResult(item: UnifiedSearchItem) {
    setFlyToTarget({ lon: item.lon, lat: item.lat, label: item.label, nonce: Date.now() });
    setSearchOpen(false);
    setSearchQuery(item.label);
    if (item.kind === 'pipeline') {
      const seg = pipelines?.features.find((f) => f.properties.segment_id === item.id);
      if (seg) handleSelectEntity({ kind: 'pipeline', data: seg.properties });
    } else if (item.kind === 'planning') {
      setShowPlanningApps(true);
    } else if (item.kind === 'energy') {
      setShowEnergyFacilities(true);
    }
  }

  return (
    <div className="world-shell">
      <header className="world-topbar">
        <div className="brand-block">
          <div className="brand-title-row">
            <h1>ASTER CIVIC TWIN</h1>
            {showSubsurface ? (
              <span
                className={isEnterpriseTenant ? 'safety-badge badge-enterprise' : 'safety-badge'}
                title="Unremovable asset classification disclosure"
              >
                {isEnterpriseTenant ? `CUSTOMER PIPES (${tenantId})` : 'DEMO PIPELINES (SYNTHETIC)'}
              </span>
            ) : (
              <span className="crs-badge">TORONTO &middot; CITYWIDE ONTOLOGY</span>
            )}
          </div>
          <p className="brand-subtitle">
            {summary
              ? `Toronto · ${summary.counts.buildings_3d.toLocaleString()} Pilot 3D Buildings · 525k Addresses · Zoning · EWRB Energy · 2023 LiDAR`
              : 'Connecting to spatial database…'}
          </p>
        </div>

        <div className="omnibox-wrap">
          <input
            type="search"
            aria-label="Search Toronto addresses, pipelines, planning apps, or energy facilities"
            className="omnibox-input"
            placeholder="Search address, pipe, zoning, or project…"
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
                    <span className="status-chip">{item.kind.toUpperCase()}</span>
                  </div>
                  <small>{item.subtitle}</small>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="topbar-controls">
          <div className="segmented-group" role="group" aria-label="Viewport layout">
            <button
              type="button"
              className={layout === '3d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('3d')}
            >
              3D View
            </button>
            <button
              type="button"
              className={layout === '2d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('2d')}
            >
              2D Map
            </button>
            <button
              type="button"
              className={layout === 'split' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('split')}
            >
              Split
            </button>
          </div>

          <div className="layers-menu-wrap">
            <button
              type="button"
              className={layersMenuOpen || activeExtraLayersCount > 0 ? 'toggle-chip active' : 'toggle-chip'}
              onClick={() => setLayersMenuOpen((v) => !v)}
            >
              Map Layers{activeExtraLayersCount > 0 ? ` (${activeExtraLayersCount})` : ''}
            </button>

            {layersMenuOpen && (
              <div className="layers-popover" role="dialog" aria-label="Map Layers and Timeline">
                <div className="layers-popover-header">
                  <strong>Map Layers &amp; Year</strong>
                  <button type="button" className="mini-btn" onClick={() => setLayersMenuOpen(false)}>
                    Done
                  </button>
                </div>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showPermits}
                    onChange={(e) => setShowPermits(e.target.checked)}
                  />
                  <div>
                    <span>Active Construction Permits</span>
                    <small>Show nearby excavation sites</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showRoadRestrictions}
                    onChange={(e) => setShowRoadRestrictions(e.target.checked)}
                  />
                  <div>
                    <span>Active Road Closures ({roadRestrictions?.returned ?? 0})</span>
                    <small>City of Toronto street work</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={subsurfaceXray}
                    onChange={(e) => setSubsurfaceXray(e.target.checked)}
                  />
                  <div>
                    <span>X-Ray Buildings</span>
                    <small>Make towers see-through (Sun / Matrix views)</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showZoning}
                    onChange={(e) => setShowZoning(e.target.checked)}
                  />
                  <div>
                    <span>Zoning &amp; Height Caps</span>
                    <small>By-law 569-2013 zones &amp; max permitted heights</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showPlanningApps}
                    onChange={(e) => setShowPlanningApps(e.target.checked)}
                  />
                  <div>
                    <span>Development Applications</span>
                    <small>Official City of Toronto AIC rezoning &amp; site plans</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showEnergyFacilities}
                    onChange={(e) => setShowEnergyFacilities(e.target.checked)}
                  />
                  <div>
                    <span>Energy &amp; GHG Facilities</span>
                    <small>Ontario EWRB &amp; municipal energy reporting sites</small>
                  </div>
                </label>

                <label className="layer-check-item">
                  <input
                    type="checkbox"
                    checked={showSubsurface}
                    onChange={(e) => setShowSubsurface(e.target.checked)}
                  />
                  <div>
                    <span>Buried Pipelines &amp; Hazard Zones</span>
                    <small>Subsurface mains, PIR danger zone &amp; defects</small>
                  </div>
                </label>

                <div className="layers-timeline-block">
                  <span className="field-label">Skyline Year</span>
                  <div className="segmented-group" role="group" aria-label="Skyline year">
                    <button
                      type="button"
                      className={timelineMode === '2025' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setTimelineMode('2025')}
                    >
                      2025 Now
                    </button>
                    <button
                      type="button"
                      className={timelineMode === '2018' ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setTimelineMode('2018')}
                    >
                      2018 Past
                    </button>
                    <button
                      type="button"
                      className={timelineMode === 'diff' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                      onClick={() => setTimelineMode('diff')}
                    >
                      Growth
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            className={matrixMode ? 'toggle-chip toggle-matrix active' : 'toggle-chip toggle-matrix'}
            onClick={() => setMatrixMode((v) => !v)}
          >
            {matrixMode ? 'Live City (24h): ON' : 'Live City (24h)'}
          </button>

          <button
            type="button"
            className="export-cta-btn"
            disabled={!!busyAction || loading}
            onClick={() => void handleExportBrief()}
          >
            Export Report
          </button>
        </div>
      </header>

      <nav className="workspace-nav-bar" aria-label="Civic Twin Workspaces">
        <button
          type="button"
          className={workspace === 'planning' ? 'workspace-tab active' : 'workspace-tab'}
          onClick={() => handleSelectWorkspace('planning')}
        >
          <strong>1. Urban Planning</strong>
          <small>Zoning &middot; Skyline &middot; Proposed Towers</small>
        </button>
        <button
          type="button"
          className={workspace === 'mobility' ? 'workspace-tab active' : 'workspace-tab'}
          onClick={() => handleSelectWorkspace('mobility')}
        >
          <strong>2. Mobility &amp; Transit</strong>
          <small>Live TTC &middot; Road Closures &middot; Detours</small>
        </button>
        <button
          type="button"
          className={workspace === 'climate' ? 'workspace-tab active' : 'workspace-tab'}
          onClick={() => handleSelectWorkspace('climate')}
        >
          <strong>3. Climate &amp; Energy</strong>
          <small>Ontario EWRB &middot; GHG &middot; 2023 LiDAR</small>
        </button>
        <button
          type="button"
          className={workspace === 'utilities' ? 'workspace-tab active' : 'workspace-tab'}
          onClick={() => handleSelectWorkspace('utilities')}
        >
          <strong>4. Utilities &amp; Subsurface</strong>
          <small>Pipelines &middot; Safety Audits &middot; Outage Sim</small>
        </button>
      </nav>

      {error && (
        <div className="error-banner" role="alert">
          <strong>Engine Alert:</strong> {error}
        </div>
      )}

      {busyAction && (
        <div className="status-toast" role="status">
          {busyAction}
        </div>
      )}

      <div className="world-main-grid">
        {/* LEFT CONTROL RAIL — WORKSPACE SPECIFIC */}
        <aside className="panel-rail left-rail">
          {workspace === 'planning' && (
            <>
              <section className="panel-section">
                <div className="section-header">
                  <h2>Urban Planning &amp; Zoning</h2>
                  <span className="pill-tag">City of Toronto</span>
                </div>
                <p className="tab-intro">
                  Explore Toronto&rsquo;s 3D skyline, official Zoning By-law 569-2013 height caps, development
                  applications, and 2018&ndash;2025 urban growth.
                </p>

                <div className="civic-chip-grid">
                  <button
                    type="button"
                    className={showZoning ? 'sim-btn sim-btn-cyan active' : 'sim-btn'}
                    onClick={() => setShowZoning((v) => !v)}
                  >
                    <span>
                      <b>{showZoning ? 'Hide' : 'Show'} Zoning &amp; Height Caps</b>
                    </span>
                    <small>By-law 569-2013 zones &amp; maximum building heights</small>
                  </button>
                  <button
                    type="button"
                    className={showPlanningApps ? 'sim-btn sim-btn-cyan active' : 'sim-btn'}
                    onClick={() => setShowPlanningApps((v) => !v)}
                  >
                    <span>
                      <b>{showPlanningApps ? 'Hide' : 'Show'} Development Applications</b>
                    </span>
                    <small>Active &amp; archived City AIC rezoning &amp; site plans</small>
                  </button>
                  <button
                    type="button"
                    className={showPermits ? 'sim-btn sim-btn-cyan active' : 'sim-btn'}
                    onClick={() => setShowPermits((v) => !v)}
                  >
                    <span>
                      <b>{showPermits ? 'Hide' : 'Show'} Building Permits</b>
                    </span>
                    <small>Administrative construction permit records nearby</small>
                  </button>
                </div>
              </section>

              <section className={rewindDiff ? 'panel-section diff-highlight-panel' : 'panel-section'}>
                <div className="section-header">
                  <h2>Skyline Growth (2018 vs. 2025)</h2>
                  <span className="pill-tag text-emerald">4D Compare</span>
                </div>

                <div className="segmented-group full-width-seg" role="group" aria-label="Skyline comparison">
                  <button
                    type="button"
                    className={timelineMode === '2025' ? 'seg-btn active' : 'seg-btn'}
                    onClick={() => setTimelineMode('2025')}
                  >
                    2025 Now
                  </button>
                  <button
                    type="button"
                    className={timelineMode === '2018' ? 'seg-btn active' : 'seg-btn'}
                    onClick={() => setTimelineMode('2018')}
                  >
                    2018 Past
                  </button>
                  <button
                    type="button"
                    className={timelineMode === 'diff' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                    onClick={() => setTimelineMode('diff')}
                  >
                    Show Growth
                  </button>
                </div>

                {rewindDiff && (
                  <div className="kpi-grid">
                    <div className="kpi-box">
                      <span className="kpi-label">New Buildings</span>
                      <strong className="kpi-value text-emerald">+{rewindDiff.corridor_added_buildings}</strong>
                      <span className="kpi-sub">Added since 2018</span>
                    </div>
                    <div className="kpi-box">
                      <span className="kpi-label">Tall Redevelopments</span>
                      <strong className="kpi-value text-emerald">
                        +{rewindDiff.corridor_vertical_redevelopments}
                      </strong>
                      <span className="kpi-sub">Height up &ge; 6 m</span>
                    </div>
                  </div>
                )}
              </section>

              <section className="panel-section">
                <div className="section-header">
                  <h2>Shadow, Sun-Access &amp; Housing</h2>
                  <span className="pill-tag badge-hypo">HYPOTHETICAL</span>
                </div>
                <p className="tab-intro">
                  Place a proposed tower on any lot to test cast shadows (Mar/Sep Equinox, Jun/Dec Solstice), residential
                  unit yield, and By-law 569-2013 height compliance.
                </p>

                <div className="form-row-2">
                  <div>
                    <label className="field-label">Lot Longitude</label>
                    <input
                      type="number"
                      step="0.0002"
                      className="world-input"
                      value={propLon}
                      onChange={(e) => setPropLon(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="field-label">Lot Latitude</label>
                    <input
                      type="number"
                      step="0.0002"
                      className="world-input"
                      value={propLat}
                      onChange={(e) => setPropLat(Number(e.target.value))}
                    />
                  </div>
                </div>

                <div className="form-row-3">
                  <div>
                    <label className="field-label">Height (m)</label>
                    <input
                      type="number"
                      min={6}
                      max={300}
                      className="world-input"
                      value={propHeight}
                      onChange={(e) => setPropHeight(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="field-label">Width (m)</label>
                    <input
                      type="number"
                      min={10}
                      max={180}
                      className="world-input"
                      value={propWidth}
                      onChange={(e) => setPropWidth(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="field-label">Depth (m)</label>
                    <input
                      type="number"
                      min={10}
                      max={180}
                      className="world-input"
                      value={propDepth}
                      onChange={(e) => setPropDepth(Number(e.target.value))}
                    />
                  </div>
                </div>

                <div className="form-row-2" style={{ marginTop: 6 }}>
                  <div>
                    <label className="field-label">Floor-to-Floor (m)</label>
                    <input
                      type="number"
                      step="0.1"
                      min={2.5}
                      max={5.5}
                      className="world-input"
                      value={floorToFloorM}
                      onChange={(e) => setFloorToFloorM(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="field-label">Avg Unit (m&sup2;)</label>
                    <input
                      type="number"
                      step="5"
                      min={30}
                      max={160}
                      className="world-input"
                      value={avgUnitAreaM2}
                      onChange={(e) => setAvgUnitAreaM2(Number(e.target.value))}
                    />
                  </div>
                </div>

                <span className="field-label" style={{ marginTop: 6 }}>
                  Solar Benchmark Date
                </span>
                <div className="segmented-group full-width-seg" role="group" aria-label="Solar benchmark date">
                  {(Object.keys(SOLAR_DATE_CONFIG) as SolarDatePreset[]).map((preset) => (
                    <button
                      key={preset}
                      type="button"
                      className={shadowDatePreset === preset ? 'seg-btn active' : 'seg-btn'}
                      onClick={() => setShadowDatePreset(preset)}
                    >
                      {SOLAR_DATE_CONFIG[preset].shortLabel}
                    </button>
                  ))}
                </div>

                <div style={{ marginTop: 6 }}>
                  <div className="slider-header-row">
                    <label className="field-label" htmlFor="shadow-hour-slider">
                      Solar Time of Day
                    </label>
                    <strong className="shadow-clock-pill">{String(shadowHour).padStart(2, '0')}:00</strong>
                  </div>
                  <input
                    id="shadow-hour-slider"
                    aria-label="Solar time of day"
                    className="matrix-time-scrubber"
                    type="range"
                    min={9}
                    max={18}
                    step={1}
                    value={shadowHour}
                    onChange={(e) => {
                      const h = Number(e.target.value);
                      setShadowHour(h);
                      setSimSeconds(h * 3600);
                    }}
                  />
                </div>

                <div className="stack-buttons">
                  <button
                    type="button"
                    className={pickTargetMode === 'tower' ? 'sim-btn sim-btn-cyan active' : 'sim-btn'}
                    onClick={() => setPickTargetMode((m) => (m === 'tower' ? 'none' : 'tower'))}
                  >
                    <span>
                      {pickTargetMode === 'tower' ? 'Click Any Lot on Map Now… (Cancel)' : 'Click Map to Choose Lot'}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="sim-btn sim-btn-violet"
                    disabled={!!busyAction}
                    onClick={() => void handleRunShadowHousing()}
                  >
                    <span>
                      <b>Run Shadow &amp; Housing Study</b> ({propHeight}m)
                    </span>
                    <small>Cast shadows, open-space sun access &amp; residential unit yield</small>
                  </button>
                  {(shadowHousing || proposedMassing) && (
                    <div className="form-row-2">
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          setRenderMode('architectural');
                          setSimSeconds(shadowHour * 3600);
                        }}
                      >
                        View Live 3D Shadows
                      </button>
                      <button
                        type="button"
                        className="restore-btn"
                        onClick={() => {
                          setShadowHousing(null);
                          setProposedMassing(null);
                        }}
                      >
                        Clear Tower Study
                      </button>
                    </div>
                  )}
                </div>

                {shadowHousing && (() => {
                  const activeFrame =
                    shadowHousing.hourly_frames.find((f) => Math.abs(f.hour_local - shadowHour) < 0.05) ??
                    shadowHousing.selected_frame;
                  return (
                    <div className="hypo-result-card shadow-study-card">
                      <div className="hypo-card-title">
                        HYPOTHETICAL &middot; {shadowHousing.housing_yield.estimated_total_units} UNITS &middot;{' '}
                        {shadowHousing.housing_yield.estimated_storeys} FLOORS ({shadowHousing.height_m}m)
                      </div>
                      <div className="ripple-metrics-row">
                        <div>
                          <span>Estimated Housing Yield</span>
                          <strong className="text-emerald">
                            {shadowHousing.housing_yield.estimated_total_units.toLocaleString()} units (~
                            {shadowHousing.housing_yield.estimated_residents.toLocaleString()} residents)
                          </strong>
                        </div>
                        <div>
                          <span>Unit Mix (1BR / 2BR / 3BR)</span>
                          <strong>
                            {shadowHousing.housing_yield.unit_mix.studio_1br} /{' '}
                            {shadowHousing.housing_yield.unit_mix.two_br} /{' '}
                            {shadowHousing.housing_yield.unit_mix.three_br_family}
                          </strong>
                        </div>
                        <div>
                          <span>GFA &amp; Implied FSI</span>
                          <strong>
                            {Math.round(shadowHousing.housing_yield.gross_floor_area_m2).toLocaleString()} m&sup2; (FSI{' '}
                            {shadowHousing.housing_yield.implied_fsi.toFixed(1)}
                            {shadowHousing.housing_yield.zoning_fsi_cap
                              ? ` / Cap ${shadowHousing.housing_yield.zoning_fsi_cap}`
                              : ''}
                            )
                          </strong>
                        </div>
                        <div>
                          <span>Shadow @ {activeFrame.clock_label}</span>
                          <strong>
                            {activeFrame.shadow_length_m.toFixed(0)}m long ·{' '}
                            {Math.round(activeFrame.shadow_area_m2).toLocaleString()} m&sup2;
                          </strong>
                        </div>
                        <div>
                          <span>09:00–18:00 Sweep &amp; Open Space</span>
                          <strong className={shadowHousing.shaded_open_space_m2_sweep > 0 ? 'text-amber' : ''}>
                            {Math.round(shadowHousing.cumulative_sweep_area_m2).toLocaleString()} m&sup2; ·{' '}
                            {Math.round(shadowHousing.shaded_open_space_m2_sweep).toLocaleString()} m&sup2; park
                          </strong>
                        </div>
                        <div>
                          <span>Shaded Buildings</span>
                          <strong>
                            {shadowHousing.shaded_buildings_at_selected_hour} @ {shadowHousing.selected_frame.clock_label}{' '}
                            ({shadowHousing.shaded_buildings_in_sweep} in sweep)
                          </strong>
                        </div>
                        {shadowHousing.zoning_code && (
                          <div>
                            <span>Zoning &amp; Height Cap</span>
                            <strong className={shadowHousing.exceeds_zoning_height_cap ? 'text-danger' : 'text-emerald'}>
                              {shadowHousing.zoning_code}
                              {shadowHousing.zoning_height_cap_m !== null &&
                              shadowHousing.zoning_height_cap_m !== undefined
                                ? ` (Cap ${shadowHousing.zoning_height_cap_m.toFixed(0)}m${
                                    shadowHousing.exceeds_zoning_height_cap
                                      ? ` · +${shadowHousing.height_over_cap_m?.toFixed(1)}m over`
                                      : ' · Compliant'
                                  })`
                                : ''}
                            </strong>
                          </div>
                        )}
                        {shadowHousing.housing_yield.estimated_annual_ghg_tonnes !== null && (
                          <div>
                            <span>Est. Annual GHG (EWRB)</span>
                            <strong>
                              {shadowHousing.housing_yield.estimated_annual_ghg_tonnes.toLocaleString()} tCO&#8322;e/yr
                            </strong>
                          </div>
                        )}
                        {shadowHousing.ground_elevation_cgvd2013_m !== null &&
                          shadowHousing.ground_elevation_cgvd2013_m !== undefined && (
                            <div>
                              <span>2023 LiDAR Ground</span>
                              <strong>{shadowHousing.ground_elevation_cgvd2013_m.toFixed(2)} m CGVD2013</strong>
                            </div>
                          )}
                      </div>
                    </div>
                  );
                })()}

                {proposedMassing && (
                  <div className="hypo-result-card">
                    <div className="hypo-card-title">
                      HYPOTHETICAL &middot; {proposedMassing.height_m}m ({proposedMassing.footprint_area_m2} m&sup2;)
                    </div>
                    <div className="ripple-metrics-row">
                      {proposedMassing.zoning_code && (
                        <div>
                          <span>Zoning &amp; Height Cap</span>
                          <strong className={proposedMassing.exceeds_zoning_height_cap ? 'text-danger' : 'text-emerald'}>
                            {proposedMassing.zoning_code}
                            {proposedMassing.zoning_height_cap_m !== null &&
                            proposedMassing.zoning_height_cap_m !== undefined
                              ? ` (Cap ${proposedMassing.zoning_height_cap_m.toFixed(0)}m${
                                  proposedMassing.exceeds_zoning_height_cap
                                    ? ` · +${proposedMassing.height_over_cap_m?.toFixed(1)}m over`
                                    : ' · Compliant'
                                })`
                              : ''}
                          </strong>
                        </div>
                      )}
                      {proposedMassing.ground_elevation_cgvd2013_m !== null &&
                        proposedMassing.ground_elevation_cgvd2013_m !== undefined && (
                          <div>
                            <span>2023 LiDAR Ground</span>
                            <strong>{proposedMassing.ground_elevation_cgvd2013_m.toFixed(2)} m CGVD2013</strong>
                          </div>
                        )}
                      <div>
                        <span>Existing Footprints Replaced</span>
                        <strong>{proposedMassing.replaced_existing_buildings} existing</strong>
                      </div>
                      <div>
                        <span>Nearest Gas Pipe</span>
                        <strong className={proposedMassing.encroaches_30m_critical_zone ? 'text-danger' : ''}>
                          {proposedMassing.distance_to_pipeline_m.toFixed(1)} m
                        </strong>
                      </div>
                    </div>
                  </div>
                )}
              </section>
            </>
          )}

          {workspace === 'mobility' && (
            <section className="panel-section">
              <div className="section-header">
                <h2>Mobility &amp; Transit</h2>
                <span className="pill-tag text-emerald">GTFS + Road Ops</span>
              </div>
              <p className="tab-intro">
                Monitor live 24-hour scheduled TTC subways and buses, inspect active City of Toronto road closures, and
                test how street closures ripple across the road network.
              </p>

              <div className="stack-buttons">
                <button
                  type="button"
                  className={matrixMode ? 'sim-btn sim-btn-emerald active' : 'sim-btn sim-btn-emerald'}
                  onClick={() => setMatrixMode((v) => !v)}
                >
                  <span>
                    <b>{matrixMode ? 'Live 24h TTC Transit: ON' : 'Start Live 24h TTC Transit'}</b>
                  </span>
                  <small>Animate scheduled TTC trains, buses &amp; 24-hour rush-hour clock</small>
                </button>

                <button
                  type="button"
                  className={showRoadRestrictions ? 'sim-btn sim-btn-cascade active' : 'sim-btn'}
                  onClick={() => setShowRoadRestrictions((v) => !v)}
                >
                  <span>
                    <b>{showRoadRestrictions ? 'Hide' : 'Show'} Active Road Closures</b> (
                    {roadRestrictions?.returned ?? 0})
                  </span>
                  <small>City of Toronto Road Restrictions v3 feed</small>
                </button>
              </div>

              <div className="kpi-grid" style={{ marginTop: 10 }}>
                <div className="kpi-box">
                  <span className="kpi-label">Active TTC Vehicles</span>
                  <strong className="kpi-value text-emerald">{matrixMode ? activeVehicles.length : 'Paused'}</strong>
                  <span className="kpi-sub">Subway + Bus/LRT</span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Active Closures</span>
                  <strong className="kpi-value text-amber">{roadRestrictions?.returned ?? 0}</strong>
                  <span className="kpi-sub">In pilot corridor</span>
                </div>
              </div>

              <div className="profile-360-group">
                <div className="section-header">
                  <h2>15-Min City &amp; EMS Access</h2>
                  <span className="pill-tag text-emerald">Isochrones</span>
                </div>
                <p className="tab-intro">
                  Compute deterministic walk, cycling, or EMS/Fire response catchments and measure how active Toronto road
                  closures delay civic access.
                </p>

                <div className="segmented-group full-width-seg" role="group" aria-label="Accessibility travel mode">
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

                <div className="preset-row-3" style={{ marginTop: 6 }}>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => {
                      setAccessLon(-79.3985);
                      setAccessLat(43.7066);
                      setAccessOriginLabel('Yonge & Eglinton');
                    }}
                  >
                    Yonge &amp; Eglinton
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
                    Fire Stn 134
                  </button>
                  <button
                    type="button"
                    className={pickTargetMode === 'accessibility' ? 'mini-btn active' : 'mini-btn'}
                    onClick={() => setPickTargetMode((m) => (m === 'accessibility' ? 'none' : 'accessibility'))}
                  >
                    {pickTargetMode === 'accessibility' ? 'Cancel Pick' : 'Pick on Map'}
                  </button>
                </div>

                <div className="access-origin-readout">
                  Origin: <b>{accessOriginLabel}</b>
                  {buildingProfile && (
                    <button
                      type="button"
                      className="mini-btn"
                      style={{ marginLeft: 6 }}
                      onClick={() => {
                        const lbl = buildingProfile.matched_address || buildingProfile.feature_id;
                        setAccessLon(buildingProfile.lon);
                        setAccessLat(buildingProfile.lat);
                        setAccessOriginLabel(lbl);
                      }}
                    >
                      Use Inspected Building
                    </button>
                  )}
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={accessIncludeRestrictions}
                    onChange={(e) => setAccessIncludeRestrictions(e.target.checked)}
                  />
                  <span>Factor in {roadRestrictions?.returned ?? 0} active Toronto road closures</span>
                </label>

                <div className="stack-buttons">
                  <button
                    type="button"
                    className="sim-btn sim-btn-cyan"
                    disabled={!!busyAction}
                    onClick={() => void handleRunAccessibility()}
                  >
                    <span>
                      <b>Compute Reachability &amp; Isochrones</b>
                    </span>
                    <small>
                      {accessMode === 'ems_drive'
                        ? 'NFPA 1710 4-min EMS benchmark & facility delays'
                        : '15-min civic access score, buildings reached & TTC stops'}
                    </small>
                  </button>
                  {accessibilityResult && (
                    <button
                      type="button"
                      className="restore-btn"
                      onClick={() => setAccessibilityResult(null)}
                    >
                      Clear Isochrones
                    </button>
                  )}
                </div>

                {accessibilityResult && (
                  <div className="hypo-result-card">
                    <div className="hypo-card-title">
                      {accessibilityResult.mode_label.toUpperCase()} &middot; {accessibilityResult.origin_label}
                    </div>
                    <div className="kpi-grid" style={{ marginTop: 4 }}>
                      <div className="kpi-box">
                        <span className="kpi-label">Civic Access Score</span>
                        <strong className="kpi-value text-emerald">
                          {accessibilityResult.civic_access_score_scenario.toFixed(0)}/100
                        </strong>
                        <span className="kpi-sub">
                          Baseline {accessibilityResult.civic_access_score_baseline.toFixed(0)}/100
                        </span>
                      </div>
                      <div className="kpi-box">
                        <span className="kpi-label">
                          {accessibilityResult.target_benchmark_min}-Min Coverage
                        </span>
                        <strong className="kpi-value text-amber">
                          {accessibilityResult.target_coverage_pct_scenario.toFixed(1)}%
                        </strong>
                        <span className="kpi-sub">
                          {accessibilityResult.target_coverage_delta_pct >= 0 ? '+' : ''}
                          {accessibilityResult.target_coverage_delta_pct.toFixed(1)}% vs baseline ·{' '}
                          {accessibilityResult.transit_stops_within_5min_scenario} TTC stops &le;5m
                        </span>
                      </div>
                    </div>

                    <div className="ewrb-table-wrap" style={{ marginTop: 8 }}>
                      <table className="ewrb-table isochrone-band-table">
                        <thead>
                          <tr>
                            <th>Band</th>
                            <th>Area</th>
                            <th>Buildings</th>
                            <th>Delta</th>
                          </tr>
                        </thead>
                        <tbody>
                          {accessibilityResult.bands.map((b) => (
                            <tr key={b.minutes}>
                              <td>{b.minutes} min</td>
                              <td>{b.scenario_area_km2.toFixed(2)} km&sup2;</td>
                              <td>{b.scenario_buildings_reached.toLocaleString()}</td>
                              <td className={b.buildings_delta < 0 ? 'text-danger' : ''}>
                                {b.buildings_delta >= 0 ? `+${b.buildings_delta}` : b.buildings_delta}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>

                    {accessibilityResult.civic_destinations.length > 0 && (
                      <ul className="dest-access-list">
                        {accessibilityResult.civic_destinations.slice(0, 6).map((d) => (
                          <li key={d.destination_id}>
                            <span>{d.name}</span>
                            <strong
                              className={
                                d.scenario_status === 'UNREACHABLE'
                                  ? 'text-danger'
                                  : d.within_target_scenario
                                    ? 'text-emerald'
                                    : 'text-amber'
                              }
                            >
                              {d.scenario_travel_min !== null ? `${d.scenario_travel_min.toFixed(1)}m` : 'CUT OFF'}
                              {d.delay_sec !== null && d.delay_sec >= 5 ? ` (+${Math.round(d.delay_sec)}s)` : ''}
                            </strong>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>

              <div className="profile-360-group">
                <h3>Street Detour Simulator</h3>
                <p className="tab-intro">
                  Switch to <b>2D Map</b> (or click a road segment in Sun/Matrix view) to select any street and test
                  closing it for construction or an event.
                </p>
                {selectedEntity?.kind === 'road' && (
                  <button
                    type="button"
                    className="sim-btn sim-btn-cyan"
                    disabled={!!busyAction}
                    onClick={() => void handleRunRoadClosure(selectedEntity.data.edge_id)}
                  >
                    <span>
                      Close Selected Street &middot; <b>{selectedEntity.data.street_name}</b>
                    </span>
                    <small>
                      Segment #{selectedEntity.data.edge_id} ({selectedEntity.data.length_m} m)
                    </small>
                  </button>
                )}
                {activeRipple && (
                  <button
                    type="button"
                    className="restore-btn"
                    style={{ marginTop: 6, width: '100%' }}
                    onClick={handleRestoreBaseline}
                  >
                    Restore Normal Traffic
                  </button>
                )}
                {activeRipple && (
                  <div className="ripple-result-card">
                    <div className="ripple-card-title">
                      STREET CLOSURE: {activeRipple.disabled_streets.join(', ')}
                    </div>
                    <div className="ripple-metrics-row">
                      <div>
                        <span>Avg / Max Detour</span>
                        <strong>
                          {activeRipple.mean_detour_m !== null ? `+${activeRipple.mean_detour_m.toFixed(0)}m` : '—'} /{' '}
                          {activeRipple.max_detour_m !== null ? `+${activeRipple.max_detour_m.toFixed(0)}m` : '—'}
                        </strong>
                      </div>
                      <div>
                        <span>Rerouted Trips</span>
                        <strong>
                          {activeRipple.affected_pairs} / {activeRipple.evaluated_pairs}
                        </strong>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </section>
          )}

          {workspace === 'climate' && (
            <section className="panel-section">
              <div className="section-header">
                <h2>Climate, Energy &amp; Terrain</h2>
                <span className="pill-tag text-emerald">EWRB + LiDAR</span>
              </div>
              <p className="tab-intro">
                Inspect Toronto municipal energy reporting facilities, benchmark building gas and carbon intensity
                (Ontario EWRB 2024), and query 2023 bare-earth LiDAR elevation.
              </p>

              <button
                type="button"
                className={showEnergyFacilities ? 'sim-btn sim-btn-emerald active' : 'sim-btn'}
                style={{ width: '100%' }}
                onClick={() => setShowEnergyFacilities((v) => !v)}
              >
                <span>
                  <b>{showEnergyFacilities ? 'Hide' : 'Show'} Energy &amp; GHG Facilities</b> (
                  {energyFacilities?.returned ?? 247})
                </span>
                <small>Municipal buildings reporting energy &amp; emissions</small>
              </button>

              {energyFacilities && energyFacilities.cohorts.length > 0 && (
                <div className="ewrb-table-wrap">
                  <table className="ewrb-table">
                    <thead>
                      <tr>
                        <th>Property Type</th>
                        <th>Gas (GJ/m&sup2;)</th>
                        <th>GHG (kg/m&sup2;)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {energyFacilities.cohorts
                        .filter((c) => c.median_gas_intensity !== null || c.median_ghg_intensity !== null)
                        .slice(0, 9)
                        .map((c) => (
                          <tr key={c.cohort_id}>
                            <td title={`${c.reporting_records} reporting properties`}>{c.property_type}</td>
                            <td>{c.median_gas_intensity !== null ? c.median_gas_intensity.toFixed(2) : '—'}</td>
                            <td>{c.median_ghg_intensity !== null ? c.median_ghg_intensity.toFixed(1) : '—'}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              )}

              <p className="energy-note-small">
                2024 Ontario EWRB reported medians for Toronto cohorts (50,000+ sq ft). Click any 3D building to view its
                matched EWRB cohort benchmark and exact <b>2023 LiDAR TIN elevation</b> (<code>CGVD2013</code> m).
              </p>
            </section>
          )}

          {workspace === 'utilities' && (
            <>
              <div className="sidebar-tabs" role="tablist" aria-label="Utilities tools">
                <button
                  type="button"
                  role="tab"
                  aria-selected={utilitiesSubTab === 'audit'}
                  className={utilitiesSubTab === 'audit' ? 'sidebar-tab active' : 'sidebar-tab'}
                  onClick={() => setUtilitiesSubTab('audit')}
                >
                  Safety Audit
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={utilitiesSubTab === 'outage'}
                  className={utilitiesSubTab === 'outage' ? 'sidebar-tab active' : 'sidebar-tab'}
                  onClick={() => setUtilitiesSubTab('outage')}
                >
                  Outage Sim
                </button>
              </div>

              {utilitiesSubTab === 'audit' && (
                <section className="panel-section">
                  <p className="tab-intro">
                    Inspect which buildings sit inside a buried gas pipeline&rsquo;s danger zone and how 2018&ndash;2025
                    high-rise growth changed safety rules.
                  </p>

                  <div className="section-header">
                    <h2>Pipeline Dataset</h2>
                    <button type="button" className="mini-btn" onClick={() => setByonModalOpen(true)}>
                      + Upload Your Pipes
                    </button>
                  </div>

                  <select
                    aria-label="Active pipeline dataset"
                    className="world-select"
                    value={tenantId}
                    onChange={(e) => setTenantId(e.target.value)}
                  >
                    {tenants.map((t) => (
                      <option key={t.tenant_id} value={t.tenant_id}>
                        {t.tenant_id === 'public_demo' ? 'Toronto Pilot Demo' : t.tenant_id} ({t.segment_count} pipes)
                      </option>
                    ))}
                  </select>

                  <div className="section-header">
                    <h2>Selected Pipeline</h2>
                    <span className="pill-tag">Safety Zone</span>
                  </div>

                  <select
                    aria-label="Active pipeline segment"
                    className="world-select"
                    value={selectedSegmentId}
                    onChange={(e) => setSelectedSegmentId(e.target.value)}
                  >
                    {pipelines?.features.map((f) => (
                      <option key={f.properties.segment_id} value={f.properties.segment_id}>
                        {f.properties.segment_id} ({f.properties.nominal_diameter_mm}mm &middot; {f.properties.maop_kpa}{' '}
                        kPa)
                      </option>
                    ))}
                  </select>

                  {audit && (
                    <>
                      {audit.class_upgrade_review_triggered && (
                        <div className="upgrade-alert">
                          <strong>SAFETY UPGRADE REVIEW NEEDED</strong>
                          <span>
                            High-rise growth pushed this corridor from Class {audit.reported_class_location} &rarr;{' '}
                            <b>Class {audit.recommended_class_location}</b> ({audit.four_plus_storey_proxy_in_200m}{' '}
                            high-rises &ge;12m)
                          </span>
                        </div>
                      )}

                      <div className="kpi-grid">
                        <div className="kpi-box">
                          <span className="kpi-label">Danger Zone Radius</span>
                          <strong className="kpi-value text-danger">{audit.pir_m.toFixed(1)} m</strong>
                          <span className="kpi-sub">{audit.buildings_in_pir} buildings inside</span>
                        </div>
                        <div className="kpi-box">
                          <span className="kpi-label">200m Safety Zone</span>
                          <strong className="kpi-value text-amber">{audit.buildings_in_200m_corridor}</strong>
                          <span className="kpi-sub">
                            {audit.four_plus_storey_proxy_in_200m} high-rises (&ge;4 floors)
                          </span>
                        </div>
                      </div>
                    </>
                  )}
                </section>
              )}

              {utilitiesSubTab === 'outage' && (
                <section className="panel-section">
                  <p className="tab-intro">
                    Test what happens if crews close a street to dig up and repair a damaged pipe: see 30-minute
                    traffic jams, gas pressure drop, and how much gridlock is avoided by working at 2:30 AM.
                  </p>

                  <label className="checkbox-row">
                    <input
                      type="checkbox"
                      checked={includeRoadRestrictions}
                      onChange={(e) => setIncludeRoadRestrictions(e.target.checked)}
                    />
                    <span>Factor in {roadRestrictions?.returned ?? 0} active Toronto road closures</span>
                  </label>

                  <div className="stack-buttons">
                    <button
                      type="button"
                      className={cascadeResult ? 'sim-btn sim-btn-cascade active' : 'sim-btn sim-btn-cascade'}
                      disabled={!!busyAction}
                      onClick={() => void handleRunCascade()}
                    >
                      <span>
                        <b>Run 30-Min Street &amp; Gas Outage Sim</b> &middot; {formatClock(simSeconds).slice(0, 5)}
                      </span>
                      <small>
                        Traffic spillover + winter heating risk at {formatClock(simSeconds).slice(0, 5)} (
                        {ambientTempC > 0 ? `+${ambientTempC}°C` : `${ambientTempC}°C`})
                      </small>
                    </button>

                    {pipelines?.anomalies.map((anom) => (
                      <button
                        key={anom.anomaly_id}
                        type="button"
                        className={
                          activeAnomalyId === anom.anomaly_id
                            ? 'sim-btn sim-btn-danger active'
                            : anom.requires_integrity_dig
                              ? 'sim-btn sim-btn-danger'
                              : 'sim-btn'
                        }
                        disabled={!!busyAction}
                        onClick={() => void handleRunIntegrityDig(anom.anomaly_id)}
                      >
                        <div className="sim-btn-top-row">
                          <span>
                            Test Street Dig: <b>{anom.anomaly_id}</b>
                          </span>
                          <span className={anom.requires_integrity_dig ? 'status-chip chip-danger' : 'status-chip'}>
                            {anom.requires_integrity_dig ? 'Dig Needed' : 'Monitor Only'}
                          </span>
                        </div>
                        <small>
                          {formatAnomalySummary(anom.anomaly_type)} ({anom.depth_pct}% pipe depth)
                        </small>
                      </button>
                    ))}

                    {(activeRipple || cascadeResult) && (
                      <button type="button" className="restore-btn" onClick={handleRestoreBaseline}>
                        Restore Normal Traffic
                      </button>
                    )}
                  </div>

                  {cascadeResult && activeCascadeFrame && (
                    <div className="cascade-card">
                      <div className="cascade-card-header">
                        <strong>
                          30-MIN OUTAGE WAVE &middot; t+{activeCascadeFrame.t_min}m ({cascadeResult.clock_label})
                        </strong>
                        <button
                          type="button"
                          className="mini-btn"
                          onClick={() => setCascadePlaying((p) => !p)}
                        >
                          {cascadePlaying ? 'Pause Wave' : 'Play Wave'}
                        </button>
                      </div>

                      <input
                        aria-label="Outage wave time step"
                        className="matrix-time-scrubber"
                        type="range"
                        min={0}
                        max={cascadeResult.steps.length - 1}
                        value={cascadeStepIdx}
                        onChange={(e) => {
                          setCascadePlaying(false);
                          setCascadeStepIdx(Number(e.target.value));
                        }}
                      />

                      <div className="ripple-metrics-row">
                        <div>
                          <span>Pipe Pressure</span>
                          <strong className="text-amber">
                            {activeCascadeFrame.isolated_pipe_pressure_kpa.toFixed(0)} kPa
                          </strong>
                        </div>
                        <div>
                          <span>Peak Street Congestion</span>
                          <strong className={activeCascadeFrame.max_vc_ratio >= 1.15 ? 'text-danger' : 'text-amber'}>
                            {activeCascadeFrame.max_vc_ratio.toFixed(2)}x
                          </strong>
                        </div>
                        <div>
                          <span>Jammed / Gridlocked Streets</span>
                          <strong>
                            {activeCascadeFrame.congested_edge_count} / {activeCascadeFrame.gridlock_edge_count}{' '}
                            streets
                          </strong>
                        </div>
                        <div>
                          <span>Buildings Needing Backup Heat</span>
                          <strong className={cascadeResult.winter_heating_risk_level === 'CRITICAL' ? 'text-danger' : ''}>
                            {cascadeResult.dependent_buildings_count} ({cascadeResult.winter_heating_risk_level})
                          </strong>
                        </div>
                      </div>

                      <div className="deferral-callout">
                        2:30 AM Night Work Savings:{' '}
                        <b>
                          {cascadeResult.congestion_reduction_pct_if_deferred_to_night.toFixed(0)}% less traffic
                          spillover
                        </b>{' '}
                        (overnight congested streets: {cascadeResult.offpeak_congested_edges})
                      </div>
                    </div>
                  )}

                  {activeRipple && (
                    <div className="ripple-result-card">
                      <div className="ripple-card-title">
                        {digScenario
                          ? `STREET DIG DETOURS: ${digScenario.anomaly_id}`
                          : `STREET CLOSURE: ${activeRipple.disabled_streets.join(', ')}`}
                      </div>
                      <div className="ripple-metrics-row">
                        <div>
                          <span>Closed Street</span>
                          <strong>{activeRipple.disabled_streets.join(', ')}</strong>
                        </div>
                        <div>
                          <span>Avg / Max Detour</span>
                          <strong>
                            {activeRipple.mean_detour_m !== null
                              ? `+${activeRipple.mean_detour_m.toFixed(0)}m`
                              : '—'}{' '}
                            /{' '}
                            {activeRipple.max_detour_m !== null
                              ? `+${activeRipple.max_detour_m.toFixed(0)}m`
                              : '—'}
                          </strong>
                        </div>
                        <div>
                          <span>Rerouted Trips</span>
                          <strong>
                            {activeRipple.affected_pairs} / {activeRipple.evaluated_pairs}
                          </strong>
                        </div>
                        <div>
                          <span>Cut Off</span>
                          <strong className={activeRipple.newly_unreachable_pairs > 0 ? 'text-danger' : ''}>
                            {activeRipple.newly_unreachable_pairs}
                          </strong>
                        </div>
                      </div>
                    </div>
                  )}
                </section>
              )}
            </>
          )}
        </aside>

        {/* CENTER VIEWPORTS + MATRIX PULSE CLOCK DOCK */}
        <main className="center-stage-column">
          <div className={`viewports-stage layout-${layout}`}>
            {(layout === 'split' || layout === '3d') && (
              <WorldScene3D
                buildings={buildings}
                roads={roads}
                pipelines={pipelines}
                permits={permits}
                roadRestrictions={roadRestrictions}
                zoning={zoning}
                planningApps={planningApps}
                energyFacilities={energyFacilities}
                rewindDiff={rewindDiff}
                proposedMassing={proposedMassing}
                shadowHousing={shadowHousing}
                activeShadowHour={shadowHour}
                solarDateIso={SOLAR_DATE_CONFIG[shadowDatePreset].iso}
                solarUtcOffsetHours={SOLAR_DATE_CONFIG[shadowDatePreset].offset}
                accessibilityResult={accessibilityResult}
                activeCascadeFrame={activeCascadeFrame}
                dependentBuildingIds={dependentBuildingIds}
                placementMode={placementMode}
                pickModeLabel={pickModeLabel}
                matrixMode={matrixMode}
                thermalBand={thermalBand}
                activeVehicles={activeVehicles}
                flowPulses={flowPulses}
                selectedSegmentId={selectedSegmentId}
                disabledEdgeIds={disabledEdgeIds}
                subsurfaceXray={subsurfaceXray}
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
                onSelectEntity={handleSelectEntity}
                onPickCoordinate={handlePickCoordinate}
              />
            )}
            {(layout === 'split' || layout === '2d') && (
              <WorldMap2D
                buildings={buildings}
                roads={roads}
                pipelines={pipelines}
                permits={permits}
                roadRestrictions={roadRestrictions}
                zoning={zoning}
                planningApps={planningApps}
                energyFacilities={energyFacilities}
                rewindDiff={rewindDiff}
                proposedMassing={proposedMassing}
                shadowHousing={shadowHousing}
                activeShadowHour={shadowHour}
                accessibilityResult={accessibilityResult}
                activeCascadeFrame={activeCascadeFrame}
                dependentBuildingIds={dependentBuildingIds}
                placementMode={placementMode}
                pickModeLabel={pickModeLabel}
                matrixMode={matrixMode}
                activeVehicles={activeVehicles}
                flowPulses={flowPulses}
                selectedSegmentId={selectedSegmentId}
                disabledEdgeIds={disabledEdgeIds}
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
                showZoning={showZoning}
                showPlanningApps={showPlanningApps}
                showEnergyFacilities={showEnergyFacilities}
                showSubsurface={showSubsurface}
                flyToTarget={flyToTarget}
                onSelectEntity={handleSelectEntity}
                onPickCoordinate={handlePickCoordinate}
              />
            )}
          </div>

          {matrixMode && (
            <section className="matrix-clock-dock" aria-label="24-Hour Real-Data Matrix Simulation Dock">
              <div className="matrix-dock-top">
                <div className="matrix-clock-controls">
                  <button
                    type="button"
                    className={isPlaying ? 'matrix-play-btn active' : 'matrix-play-btn'}
                    onClick={() => setIsPlaying((p) => !p)}
                  >
                    {isPlaying ? 'Pause' : 'Play'}
                  </button>
                  <div className="segmented-group" role="group" aria-label="Simulation speed">
                    {([1, 30, 120] as const).map((spd) => (
                      <button
                        key={spd}
                        type="button"
                        className={simSpeed === spd ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
                        onClick={() => setSimSpeed(spd)}
                      >
                        {spd}x
                      </button>
                    ))}
                  </div>
                  <span className="matrix-clock-readout">{formatClock(simSeconds)}</span>
                  <div className="matrix-presets">
                    <button type="button" className="mini-btn" onClick={() => setSimSeconds(2 * 3600 + 30 * 60)}>
                      02:30 Off-Peak
                    </button>
                    <button type="button" className="mini-btn" onClick={() => setSimSeconds(8 * 3600 + 15 * 60)}>
                      08:15 AM Rush
                    </button>
                    <button type="button" className="mini-btn" onClick={() => setSimSeconds(18 * 3600 + 30 * 60)}>
                      18:30 PM Peak
                    </button>
                  </div>
                </div>

                <div className="matrix-temp-control">
                  <label htmlFor="ambient-temp-slider">
                    Ambient Temp: <b>{ambientTempC > 0 ? `+${ambientTempC}°C` : `${ambientTempC}°C`}</b>
                  </label>
                  <input
                    id="ambient-temp-slider"
                    type="range"
                    min={-20}
                    max={35}
                    step={1}
                    value={ambientTempC}
                    onChange={(e) => setAmbientTempC(Number(e.target.value))}
                  />
                </div>
              </div>

              <input
                aria-label="24-hour time scrubber"
                className="matrix-time-scrubber"
                type="range"
                min={0}
                max={1439}
                value={rawMinute}
                onChange={(e) => {
                  setIsPlaying(false);
                  setSimSeconds(Number(e.target.value) * 60);
                }}
              />

              <div className="matrix-telemetry-strip">
                <div className="matrix-stat">
                  <span>Live TTC Vehicles (GTFS)</span>
                  <strong>
                    {activeVehicles.length}{' '}
                    <small>
                      ({activeVehicles.filter((v) => v.mode === 'subway').length} subway ·{' '}
                      {activeVehicles.filter((v) => v.mode !== 'subway').length} bus/LRT)
                    </small>
                  </strong>
                </div>
                <div className="matrix-stat">
                  <span>Gas Feeder Load Proxy</span>
                  <strong
                    className={
                      (matrixTelemetry?.estimated_feeder_utilization_pct ?? 0) >= 78
                        ? 'text-danger'
                        : 'text-emerald'
                    }
                  >
                    {matrixTelemetry ? `${matrixTelemetry.estimated_feeder_utilization_pct.toFixed(1)}%` : '—'}
                  </strong>
                </div>
                <div className="matrix-stat">
                  <span>Corridor Thermal Index</span>
                  <strong>{matrixTelemetry ? `${matrixTelemetry.corridor_thermal_load_index.toFixed(1)} / 100` : '—'}</strong>
                </div>
                <div className="matrix-advisory">
                  <div className="tier-pills-row">
                    <span className="tier-pill">TIER 1 · OBSERVED</span>
                    <span className="tier-pill tier-2">TIER 2 · SCHEDULED GTFS</span>
                    <span className="tier-pill tier-3">TIER 3 · COUNTERFACTUAL</span>
                  </div>
                  <p>{matrixTelemetry?.dig_window_advisory || 'Computing corridor maintenance advisory…'}</p>
                </div>
              </div>
            </section>
          )}
        </main>

        {/* RIGHT INSPECTOR RAIL */}
        <aside className="panel-rail right-rail">
          <section className="panel-section">
            <div className="section-header">
              <h2>Feature Inspector</h2>
            </div>

            {!selectedEntity ? (
              <div className="starter-guide-card">
                <strong>How to Explore ASTER Civic Twin</strong>
                <ol className="starter-steps">
                  <li>
                    <b>Search citywide:</b> Type any of 525,000+ Toronto addresses, projects, or facilities in the top
                    search bar.
                  </li>
                  <li>
                    <b>Click any 3D building</b> for its 360&deg; Civic Profile (height, 2023 LiDAR elevation, zoning
                    cap, nearby planning apps &amp; EWRB energy benchmarks).
                  </li>
                  <li>
                    <b>Switch workspaces above</b> to move seamlessly between <b>Urban Planning</b>,{' '}
                    <b>Mobility &amp; Transit</b>, <b>Climate &amp; Energy</b>, and <b>Utilities &amp; Subsurface</b>.
                  </li>
                </ol>
              </div>
            ) : selectedEntity.kind === 'building' ? (
              <>
                <dl className="inspector-dl">
                  <dt>Entity Type</dt>
                  <dd>3D Building Object ({timelineMode === '2018' ? '2018 Historical' : '2025 Baseline'})</dd>
                  {buildingProfile?.matched_address && (
                    <>
                      <dt>Street Address</dt>
                      <dd><strong>{buildingProfile.matched_address}</strong></dd>
                    </>
                  )}
                  <dt>Feature ID</dt>
                  <dd><code>{selectedEntity.data.feature_id}</code></dd>
                  <dt>Roof Height (AVG_HEIGHT)</dt>
                  <dd>
                    {selectedEntity.data.max_height_m !== null
                      ? `${selectedEntity.data.max_height_m.toFixed(2)} m`
                      : 'Missing (NULL preserved)'}
                    {buildingProfile?.height_delta_since_2018_m !== null &&
                    buildingProfile?.height_delta_since_2018_m !== undefined
                      ? ` (${buildingProfile.height_delta_since_2018_m >= 0 ? '+' : ''}${buildingProfile.height_delta_since_2018_m.toFixed(1)} m since 2018)`
                      : ''}
                  </dd>
                  <dt>2023 LiDAR Ground Elevation</dt>
                  <dd>
                    {profileLoading
                      ? 'Sampling LiDAR TIN…'
                      : buildingProfile?.lidar_elevation.elevation_cgvd2013_m !== null &&
                          buildingProfile?.lidar_elevation.elevation_cgvd2013_m !== undefined
                        ? `${buildingProfile.lidar_elevation.elevation_cgvd2013_m.toFixed(2)} m CGVD2013`
                        : 'Outside TIN coverage'}
                  </dd>
                  <dt>Pipeline Corridor Exposure</dt>
                  <dd>
                    {selectedEntity.data.in_pir
                      ? 'INSIDE PIR DANGER ZONE'
                      : selectedEntity.data.in_200m_corridor
                        ? `Inside 200m Safety Zone (${buildingProfile?.distance_to_pipeline_m?.toFixed(1) ?? '—'} m)`
                        : `Outside corridor (${buildingProfile?.distance_to_pipeline_m?.toFixed(1) ?? '—'} m)`}
                  </dd>
                  <dt>CSA Z662 Class 4 Proxy</dt>
                  <dd>{selectedEntity.data.estimated_four_plus_storeys ? 'YES (>= 12.0 m)' : 'No (< 12.0 m)'}</dd>
                </dl>

                {buildingProfile && (
                  <>
                    <div className="profile-360-group">
                      <h3>Zoning &amp; Planning (ASTER)</h3>
                      <dl className="inspector-dl">
                        <dt>Zoning By-law 569-2013</dt>
                        <dd>
                          <b>{buildingProfile.zoning_code || '—'}</b>
                          {buildingProfile.zoning_height_cap_m !== null
                            ? ` · Height Cap ${buildingProfile.zoning_height_cap_m}m`
                            : ''}
                          {buildingProfile.zoning_fsi_total !== null
                            ? ` · FSI ${buildingProfile.zoning_fsi_total}`
                            : ''}
                        </dd>
                        <dt>Permits within 35 m</dt>
                        <dd>{buildingProfile.active_permits_within_35m} administrative records</dd>
                      </dl>
                      {buildingProfile.nearby_planning_applications.length > 0 && (
                        <ul className="profile-app-list">
                          {buildingProfile.nearby_planning_applications.slice(0, 3).map((app) => (
                            <li key={app.application_id}>
                              <div>
                                <b>{app.application_num}</b> &middot; {app.status || 'Recorded'} ({app.distance_m}m)
                              </div>
                              <div>{app.address || app.application_type}</div>
                              {app.application_url && (
                                <a href={app.application_url} target="_blank" rel="noreferrer">
                                  City AIC Record &#8599;
                                </a>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {buildingProfile.energy_benchmark && (
                      <div className="profile-360-group">
                        <h3>Energy &amp; Carbon (Ontario EWRB)</h3>
                        <dl className="inspector-dl">
                          <dt>Cohort Benchmark ({buildingProfile.energy_benchmark.reporting_year})</dt>
                          <dd>
                            {buildingProfile.energy_benchmark.property_type} (
                            {buildingProfile.energy_benchmark.reporting_records} Toronto properties)
                          </dd>
                          <dt>Median Gas / Site EUI</dt>
                          <dd>
                            {buildingProfile.energy_benchmark.median_gas_gj_m2 !== null
                              ? `${buildingProfile.energy_benchmark.median_gas_gj_m2.toFixed(2)} GJ/m²`
                              : '—'}{' '}
                            gas &middot;{' '}
                            {buildingProfile.energy_benchmark.median_site_eui_gj_m2 !== null
                              ? `${buildingProfile.energy_benchmark.median_site_eui_gj_m2.toFixed(2)} GJ/m²`
                              : '—'}{' '}
                            site
                          </dd>
                          <dt>Median GHG Intensity</dt>
                          <dd>
                            {buildingProfile.energy_benchmark.median_ghg_kgco2e_m2 !== null
                              ? `${buildingProfile.energy_benchmark.median_ghg_kgco2e_m2.toFixed(1)} kgCO₂e/m²`
                              : '—'}
                          </dd>
                        </dl>
                        <p className="energy-note-small">{buildingProfile.energy_benchmark.limitation}</p>
                      </div>
                    )}
                  </>
                )}
              </>
            ) : selectedEntity.kind === 'planning_app' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>City Development Application</dd>
                <dt>Application #</dt>
                <dd><code>{selectedEntity.data.application_num}</code></dd>
                <dt>Address / Ward</dt>
                <dd>{selectedEntity.data.address || '—'} ({selectedEntity.data.ward_name || 'Toronto'})</dd>
                <dt>Publisher Status</dt>
                <dd><strong>{selectedEntity.data.status || 'Unspecified'}</strong></dd>
                <dt>Description</dt>
                <dd>{selectedEntity.data.description || '—'}</dd>
              </dl>
            ) : selectedEntity.kind === 'energy_facility' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Municipal Energy Reporting Facility</dd>
                <dt>Name</dt>
                <dd><strong>{selectedEntity.data.name}</strong></dd>
                <dt>Address / Type</dt>
                <dd>{selectedEntity.data.address || '—'} · {selectedEntity.data.property_type || 'Facility'}</dd>
                <dt>Publisher ID</dt>
                <dd><code>{selectedEntity.data.publisher_id || selectedEntity.data.facility_id}</code></dd>
              </dl>
            ) : selectedEntity.kind === 'road' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Routable Street Edge (TCL v2)</dd>
                <dt>Street Name</dt>
                <dd><strong>{selectedEntity.data.street_name}</strong></dd>
                <dt>Edge ID / Length</dt>
                <dd>
                  <code>#{selectedEntity.data.edge_id}</code> · {selectedEntity.data.length_m.toFixed(2)} m
                </dd>
              </dl>
            ) : selectedEntity.kind === 'pipeline' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Subsurface Gas Pipeline</dd>
                <dt>Classification</dt>
                <dd><span className="safety-badge">{selectedEntity.data.data_classification}</span></dd>
                <dt>Segment ID</dt>
                <dd><code>{selectedEntity.data.segment_id}</code></dd>
                <dt>Diameter / MAOP / PIR</dt>
                <dd>
                  {selectedEntity.data.nominal_diameter_mm} mm / {selectedEntity.data.maop_kpa} kPa /{' '}
                  <b>{selectedEntity.data.pir_m} m</b>
                </dd>
                <dt>Coupled Surface Edge</dt>
                <dd><code>#{selectedEntity.data.coupled_surface_edge_id ?? 'None'}</code></dd>
              </dl>
            ) : selectedEntity.kind === 'anomaly' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>ILI Integrity Anomaly</dd>
                <dt>Anomaly ID</dt>
                <dd><code>{selectedEntity.data.anomaly_id}</code></dd>
                <dt>Wall Loss / ERF</dt>
                <dd>
                  {selectedEntity.data.depth_pct}% · ERF {selectedEntity.data.estimated_repair_factor}
                </dd>
              </dl>
            ) : selectedEntity.kind === 'restriction' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Toronto Road Restriction (Archived Feed)</dd>
                <dt>Road / Event</dt>
                <dd><strong>{selectedEntity.data.road}</strong> · {selectedEntity.data.name}</dd>
                <dt>Agency / Contractor</dt>
                <dd>{selectedEntity.data.source} ({selectedEntity.data.contractor})</dd>
                <dt>Impact / Capacity Penalty</dt>
                <dd>
                  <b>{selectedEntity.data.max_impact}</b> (-{Math.round(selectedEntity.data.capacity_penalty * 100)}% capacity)
                </dd>
                <dt>Schedule / Directions</dt>
                <dd>{selectedEntity.data.schedule} · {selectedEntity.data.directions_affected}</dd>
                <dt>Description</dt>
                <dd>{selectedEntity.data.description || '—'}</dd>
              </dl>
            ) : (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Active Municipal Building Permit</dd>
                <dt>Permit # / Address</dt>
                <dd>
                  <code>{selectedEntity.data.permit_num}</code> · {selectedEntity.data.address || '—'}
                </dd>
                <dt>Distance to Pipeline</dt>
                <dd>
                  {selectedEntity.data.distance_to_segment_m !== null
                    ? `${selectedEntity.data.distance_to_segment_m.toFixed(2)} m`
                    : '—'}
                </dd>
              </dl>
            )}
          </section>

          {audit && audit.critical_permit_hits.length > 0 && (
            <section className="panel-section">
              <div className="section-header">
                <h2>30m Excavation Alerts ({audit.critical_permit_hits.length})</h2>
              </div>
              <ul className="permit-alert-list">
                {audit.critical_permit_hits.slice(0, 5).map((p) => (
                  <li key={p.permit_id}>
                    <div className="permit-row-top">
                      <code>{p.permit_num}</code>
                      <span className="dist-pill">{p.distance_m.toFixed(1)} m</span>
                    </div>
                    <div className="permit-row-addr">{p.address || p.permit_type}</div>
                    <div className="permit-row-sub">{p.work_type || p.permit_type}</div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="panel-section disclosures-section">
            <h2>Epistemic &amp; Licence Disclosures</h2>
            <ul className="disclosure-list">
              <li>Contains information licensed under the Open Government Licence &ndash; Toronto.</li>
              <li>Metric safety zones computed in PostGIS EPSG:2952 (NAD83 / MTM Zone 10).</li>
              <li>2018 vs. 2025 Rewind &amp; Replay reconciles footprints spatially and quarantines minor polygon edits.</li>
              <li>Enterprise BYON uploads stay isolated per <code>tenant_id</code> and never overwrite <code>public_demo</code>.</li>
              <li>3D What-If towers are strictly hypothetical and never modify baseline records.</li>
              <li>Google Photorealistic 3D Tiles (when active) are strictly visual context; zero tile geometry is cached or used in PostGIS calculations.</li>
            </ul>
            <button
              type="button"
              className="mini-btn disclosure-key-btn"
              onClick={() => setShowKeyEditor((v) => !v)}
            >
              {showKeyEditor ? 'Hide Google Maps API Key' : 'Configure Google Maps API Key'}
            </button>
            {showKeyEditor && (
              <form
                className="photoreal-key-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSetSessionGoogleKey(keyDraft.trim());
                  setKeyDraft('');
                  setShowKeyEditor(false);
                }}
              >
                <input
                  type="password"
                  className="world-input"
                  placeholder="Session-only Map Tiles key"
                  value={keyDraft}
                  onChange={(e) => setKeyDraft(e.target.value)}
                />
                <button type="submit" className="mini-btn">
                  Apply
                </button>
              </form>
            )}
          </section>
        </aside>
      </div>

      {/* ENTERPRISE BYON UPLOAD MODAL */}
      {byonModalOpen && (
        <div className="modal-backdrop" onClick={() => setByonModalOpen(false)}>
          <div className="brief-modal byon-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>Enterprise BYON (&ldquo;Bring Your Own Network&rdquo;) Upload</h2>
                <p>
                  Upload confidential customer pipeline segments &amp; ILI anomalies (<code>.geojson</code>,{' '}
                  <code>.json</code>, or zipped Shapefile <code>.zip</code>) into an isolated tenant workspace.
                </p>
              </div>
              <button type="button" className="mini-btn" onClick={() => setByonModalOpen(false)}>
                Close
              </button>
            </div>

            <div className="byon-modal-body">
              <label className="field-label" htmlFor="byon-tenant-id">
                Target Enterprise Tenant ID (isolated from <code>public_demo</code>)
              </label>
              <input
                id="byon-tenant-id"
                type="text"
                className="world-input"
                value={byonTenantInput}
                onChange={(e) => setByonTenantInput(e.target.value)}
                placeholder="e.g. utility_alpha"
              />

              <div className="byon-actions-box">
                <div>
                  <strong>Upload GeoJSON or Zipped Shapefile (.zip)</strong>
                  <p className="helper-copy">
                    Auto-detects <code>.prj</code> CRS, computes ASME B31.8S PIR, and couples segments within 45 m to
                    overlying Toronto Centreline street edges for Integrity Dig simulations.
                  </p>
                  <input
                    type="file"
                    accept=".geojson,.json,.zip"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleByonFileUpload(f);
                    }}
                  />
                </div>

                <div className="byon-divider">OR</div>

                <div>
                  <strong>Instant Enterprise Trial Fixture</strong>
                  <p className="helper-copy">
                    Load a realistic 508 mm @ 4,800 kPa customer lateral + active corrosion anomaly along
                    Broadway–Roehampton into <code>{byonTenantInput}</code>.
                  </p>
                  <button
                    type="button"
                    className="export-cta-btn"
                    disabled={!!busyAction}
                    onClick={() => void handleLoadSampleEnterpriseByon()}
                  >
                    Load Sample Enterprise GeoJSON
                  </button>
                </div>
              </div>

              {lastByonReceipt && (
                <div className="byon-receipt-box">
                  <strong>Ingested into Tenant `{lastByonReceipt.tenant_id}`</strong> ({lastByonReceipt.classification_badge})
                  <div>
                    Segments: <b>{lastByonReceipt.segments_ingested}</b> · Anomalies:{' '}
                    <b>{lastByonReceipt.anomalies_ingested}</b> · Auto-coupled Road Edges:{' '}
                    <b>{lastByonReceipt.auto_coupled_road_segments}</b>
                  </div>
                  <div>
                    SHA-256: <code>{lastByonReceipt.content_sha256.slice(0, 28)}…</code>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* AUDIT-READY EVIDENCE BRIEF MODAL */}
      {briefModal && (
        <div className="modal-backdrop" onClick={() => setBriefModal(null)}>
          <div className="brief-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>Traceable Engineering &amp; Municipal Impact Brief</h2>
                <p>
                  Brief ID: <code>{briefModal.brief_id}</code> · Tenant: <code>{briefModal.tenant_id}</code> · SHA-256:{' '}
                  <code>{briefModal.brief_sha256.slice(0, 24)}…</code>
                </p>
              </div>
              <div className="brief-modal-actions">
                <button
                  type="button"
                  className="export-cta-btn"
                  onClick={() =>
                    triggerDownload(`${briefModal.brief_id}.md`, briefModal.markdown, 'text/markdown;charset=utf-8')
                  }
                >
                  Download .MD
                </button>
                <button
                  type="button"
                  className="toggle-chip"
                  onClick={() =>
                    triggerDownload(
                      `${briefModal.brief_id}-receipt.json`,
                      JSON.stringify(briefModal, null, 2),
                      'application/json;charset=utf-8'
                    )
                  }
                >
                  Download JSON Receipt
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
    </div>
  );
}
