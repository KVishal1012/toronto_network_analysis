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
  BuildingsCollection,
  ByonUploadResult,
  CascadeSimulationResult,
  CorridorAuditResult,
  EvidenceBriefResponse,
  IntegrityDigRippleResult,
  MatrixTelemetryResponse,
  MatrixTransitSchedule,
  PermitsCollection,
  PipelinesPayload,
  ProposedMassingResult,
  RenderMode3D,
  RewindDiffResponse,
  RoadClosureRippleResult,
  RoadRestrictionsCollection,
  RoadsCollection,
  SelectedEntity,
  StudyAreaSummary,
  TenantSummaryItem,
} from './types';
import { WorldMap2D } from './WorldMap2D';
import { WorldScene3D } from './WorldScene3D';

type ViewLayout = 'split' | '3d' | '2d';
type TimelineMode = '2025' | '2018' | 'diff';

const SNAP_2025 = 'yonge-eglinton-2026-pilot-v1';
const SNAP_2018 = 'yonge-eglinton-2018-historical-v1';
const ENV_GOOGLE_MAPS_KEY = (import.meta.env.VITE_GOOGLE_MAPS_API_KEY || '').trim();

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
  const [layout, setLayout] = useState<ViewLayout>('split');
  const [timelineMode, setTimelineMode] = useState<TimelineMode>('2025');
  const [subsurfaceXray, setSubsurfaceXray] = useState(false);
  const [showPermits, setShowPermits] = useState(true);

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
  const [showRoadRestrictions, setShowRoadRestrictions] = useState(true);

  const [selectedSegmentId, setSelectedSegmentId] = useState<string>('SEG-YE-EGLINTON-01');
  const [audit, setAudit] = useState<CorridorAuditResult | null>(null);
  const [rewindDiff, setRewindDiff] = useState<RewindDiffResponse | null>(null);
  const [selectedEntity, setSelectedEntity] = useState<SelectedEntity | null>(null);

  // 3D What-If Proposed Massing controls
  const [placementMode, setPlacementMode] = useState(false);
  const [propLon, setPropLon] = useState<number>(-79.3992);
  const [propLat, setPropLat] = useState<number>(43.7066);
  const [propHeight, setPropHeight] = useState<number>(120);
  const [propWidth, setPropWidth] = useState<number>(38);
  const [propDepth, setPropDepth] = useState<number>(28);
  const [propLabel, setPropLabel] = useState<string>('Hypothetical 38-Storey Transit Tower');
  const [proposedMassing, setProposedMassing] = useState<ProposedMassingResult | null>(null);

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
    setPropLon(lon);
    setPropLat(lat);
    setPlacementMode(false);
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

  return (
    <div className="world-shell">
      <header className="world-topbar">
        <div className="brand-block">
          <div className="brand-title-row">
            <h1>TORONTO URBAN &amp; SUBSURFACE INTELLIGENCE</h1>
            <span
              className={isEnterpriseTenant ? 'safety-badge badge-enterprise' : 'safety-badge'}
              title="Unremovable asset classification disclosure"
            >
              {isEnterpriseTenant ? `CUSTOMER ASSET LAYER (${tenantId})` : 'SYNTHETIC DEMO CORRIDOR'}
            </span>
            <span className="crs-badge">EPSG:2952 METRIC</span>
          </div>
          <p className="brand-subtitle">
            {summary
              ? `${timelineMode === '2018' ? '2018 Historical Skyline' : '2025/2026 Baseline'} · ${summary.counts.buildings_3d.toLocaleString()} 3D Buildings · ${summary.counts.pipeline_segments} Pipe Segments · ${summary.counts.building_permits.toLocaleString()} Permits`
              : 'Connecting to PostGIS Spatial World Engine…'}
          </p>
        </div>

        <div className="topbar-controls">
          {/* REWIND & REPLAY TIMELINE SCRUBBER */}
          <div className="segmented-group" role="group" aria-label="Rewind and Replay timeline">
            <button
              type="button"
              className={timelineMode === '2018' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setTimelineMode('2018')}
            >
              2018 Skyline
            </button>
            <button
              type="button"
              className={timelineMode === '2025' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setTimelineMode('2025')}
            >
              2025 Baseline
            </button>
            <button
              type="button"
              className={timelineMode === 'diff' ? 'seg-btn seg-btn-emerald active' : 'seg-btn'}
              onClick={() => setTimelineMode('diff')}
            >
              2018&rarr;2025 Diff
            </button>
          </div>

          {/* ENTERPRISE TENANT SWITCHER + BYON UPLOAD */}
          <select
            aria-label="Active workspace tenant"
            className="tenant-select"
            value={tenantId}
            onChange={(e) => setTenantId(e.target.value)}
          >
            {tenants.map((t) => (
              <option key={t.tenant_id} value={t.tenant_id}>
                Tenant: {t.tenant_id} ({t.segment_count} seg)
              </option>
            ))}
          </select>
          <button type="button" className="toggle-chip" onClick={() => setByonModalOpen(true)}>
            + BYON Upload
          </button>

          {/* VIEWPORT SWITCHER */}
          <div className="segmented-group" role="group" aria-label="Viewport layout">
            <button
              type="button"
              className={layout === 'split' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('split')}
            >
              Split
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
              className={layout === '2d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('2d')}
            >
              2D
            </button>
          </div>

          <button
            type="button"
            className={showRoadRestrictions ? 'toggle-chip active' : 'toggle-chip'}
            onClick={() => setShowRoadRestrictions((v) => !v)}
          >
            {`Closures: ${showRoadRestrictions ? 'ON' : 'OFF'} (${roadRestrictions?.returned ?? 0})`}
          </button>

          <button
            type="button"
            className={matrixMode ? 'toggle-chip toggle-matrix active' : 'toggle-chip toggle-matrix'}
            onClick={() => setMatrixMode((v) => !v)}
          >
            {matrixMode ? 'Matrix Pulse: ON' : 'Matrix Pulse'}
          </button>

          <button
            type="button"
            className={subsurfaceXray ? 'toggle-chip active' : 'toggle-chip'}
            onClick={() => setSubsurfaceXray((v) => !v)}
          >
            {subsurfaceXray ? 'X-Ray: ON' : 'X-Ray'}
          </button>

          <button
            type="button"
            className="export-cta-btn"
            disabled={!!busyAction || loading}
            onClick={() => void handleExportBrief()}
          >
            Export Brief
          </button>
        </div>
      </header>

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
        {/* LEFT CONTROL RAIL */}
        <aside className="panel-rail left-rail">
          {/* 1. SUBSURFACE CORRIDOR AUDIT */}
          <section className="panel-section">
            <div className="section-header">
              <h2>1. Corridor Compliance Audit</h2>
              <span className="pill-tag">CSA Z662 / PIR</span>
            </div>

            <select
              aria-label="Active pipeline segment"
              className="world-select"
              value={selectedSegmentId}
              onChange={(e) => setSelectedSegmentId(e.target.value)}
            >
              {pipelines?.features.map((f) => (
                <option key={f.properties.segment_id} value={f.properties.segment_id}>
                  {f.properties.segment_id} ({f.properties.nominal_diameter_mm}mm @ {f.properties.maop_kpa} kPa)
                </option>
              ))}
            </select>

            {audit && (
              <>
                {audit.class_upgrade_review_triggered && (
                  <div className="upgrade-alert">
                    <strong>CLASS UPGRADE REVIEW TRIGGERED</strong>
                    <span>
                      Reported Class {audit.reported_class_location} &rarr; Screened{' '}
                      <b>Class {audit.recommended_class_location}</b> ({audit.four_plus_storey_proxy_in_200m} towers &ge;
                      12m)
                    </span>
                  </div>
                )}

                <div className="kpi-grid">
                  <div className="kpi-box">
                    <span className="kpi-label">PIR Radius</span>
                    <strong className="kpi-value text-danger">{audit.pir_m.toFixed(1)} m</strong>
                    <span className="kpi-sub">{audit.buildings_in_pir} bldgs in PIR</span>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">200m Corridor</span>
                    <strong className="kpi-value text-amber">{audit.buildings_in_200m_corridor}</strong>
                    <span className="kpi-sub">{audit.four_plus_storey_proxy_in_200m} Class 4 (&ge;12m)</span>
                  </div>
                </div>
              </>
            )}
          </section>

          {/* 2. REWIND & REPLAY ENCROACHMENT PANEL */}
          {rewindDiff && (
            <section className="panel-section diff-highlight-panel">
              <div className="section-header">
                <h2>Rewind &amp; Replay (2018&rarr;2025)</h2>
                <span className="pill-tag text-emerald">Observed Diff</span>
              </div>
              <div className="kpi-grid">
                <div className="kpi-box">
                  <span className="kpi-label">Added Structures</span>
                  <strong className="kpi-value text-emerald">+{rewindDiff.corridor_added_buildings}</strong>
                  <span className="kpi-sub">New footprints in 200m</span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Vertical Redevelopments</span>
                  <strong className="kpi-value text-emerald">+{rewindDiff.corridor_vertical_redevelopments}</strong>
                  <span className="kpi-sub">&Delta;Height &ge; +6.0 m</span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Class 4 Tower Delta</span>
                  <strong className="kpi-value text-amber">
                    {rewindDiff.net_four_plus_200m_delta >= 0
                      ? `+${rewindDiff.net_four_plus_200m_delta}`
                      : rewindDiff.net_four_plus_200m_delta}
                  </strong>
                  <span className="kpi-sub">
                    {rewindDiff.from_metrics.four_plus_in_200m} &rarr; {rewindDiff.to_metrics.four_plus_in_200m} towers
                  </span>
                </div>
                <div className="kpi-box">
                  <span className="kpi-label">Quarantined Edits</span>
                  <strong className="kpi-value">{rewindDiff.corridor_ambiguous_edits_flagged}</strong>
                  <span className="kpi-sub">Polygon shifts excluded</span>
                </div>
              </div>
            </section>
          )}

          {/* 3. 3D WHAT-IF PROPOSED MASSING SIMULATOR */}
          <section className="panel-section">
            <div className="section-header">
              <h2>2. 3D What-If Tower Massing</h2>
              <span className="pill-tag badge-hypo">HYPOTHETICAL</span>
            </div>

            <div className="form-row-2">
              <div>
                <label className="field-label">Anchor Lon</label>
                <input
                  type="number"
                  step="0.0002"
                  className="world-input"
                  value={propLon}
                  onChange={(e) => setPropLon(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label">Anchor Lat</label>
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

            <div className="stack-buttons">
              <button
                type="button"
                className={placementMode ? 'sim-btn sim-btn-cyan active' : 'sim-btn'}
                onClick={() => setPlacementMode((v) => !v)}
              >
                <span>{placementMode ? 'Click 3D/2D Map Now… (Cancel)' : 'Pick Site on 3D / 2D Map'}</span>
              </button>
              <button
                type="button"
                className="sim-btn sim-btn-violet"
                disabled={!!busyAction}
                onClick={() => void handleRunProposedMassing()}
              >
                <span>
                  <b>Simulate Hypothetical Massing</b> ({propHeight}m)
                </span>
              </button>
              {proposedMassing && (
                <button type="button" className="restore-btn" onClick={() => setProposedMassing(null)}>
                  Clear Hypothetical Volume
                </button>
              )}
            </div>

            {proposedMassing && (
              <div className="hypo-result-card">
                <div className="hypo-card-title">
                  HYPOTHETICAL · {proposedMassing.height_m}m ({proposedMassing.footprint_area_m2} m&sup2;)
                </div>
                <div className="ripple-metrics-row">
                  <div>
                    <span>Pipeline Distance</span>
                    <strong className={proposedMassing.encroaches_30m_critical_zone ? 'text-danger' : ''}>
                      {proposedMassing.distance_to_pipeline_m.toFixed(1)} m
                    </strong>
                  </div>
                  <div>
                    <span>Inside PIR / 30m</span>
                    <strong>
                      {proposedMassing.inside_pir ? 'IN PIR' : 'Outside'} /{' '}
                      {proposedMassing.encroaches_30m_critical_zone ? 'ALERT <30m' : 'Clear'}
                    </strong>
                  </div>
                  <div>
                    <span>Replaced Footprints</span>
                    <strong>{proposedMassing.replaced_existing_buildings} existing</strong>
                  </div>
                  <div>
                    <span>Class 4 Towers (200m)</span>
                    <strong>
                      {proposedMassing.baseline_four_plus_200m} &rarr; {proposedMassing.scenario_four_plus_200m}
                    </strong>
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* 4. CITY RIPPLE & INTEGRITY DIG SIMULATOR */}
          <section className="panel-section">
            <div className="section-header">
              <h2>3. City Ripple &amp; Cascade Physics</h2>
              <span className="pill-tag">Dig &amp; Spillover</span>
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={includeRoadRestrictions}
                onChange={(e) => setIncludeRoadRestrictions(e.target.checked)}
              />
              <span>Include {roadRestrictions?.returned ?? 0} Toronto Road Restrictions</span>
            </label>

            <div className="stack-buttons">
              <button
                type="button"
                className={cascadeResult ? 'sim-btn sim-btn-cascade active' : 'sim-btn sim-btn-cascade'}
                disabled={!!busyAction}
                onClick={() => void handleRunCascade()}
              >
                <span>
                  <b>Run 30-Min Cascade Physics</b> @ {formatClock(simSeconds).slice(0, 5)}
                </span>
                <small>
                  BPR congestion spillover + pipe pressure decay ({ambientTempC > 0 ? `+${ambientTempC}°C` : `${ambientTempC}°C`})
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
                  <span>
                    Simulate Integrity Dig · <b>{anom.anomaly_id}</b>
                  </span>
                  <small>
                    {anom.anomaly_type} ({anom.depth_pct}% depth · ERF {anom.estimated_repair_factor})
                  </small>
                </button>
              ))}

              {selectedEntity?.kind === 'road' && (
                <button
                  type="button"
                  className="sim-btn sim-btn-cyan"
                  disabled={!!busyAction}
                  onClick={() => void handleRunRoadClosure(selectedEntity.data.edge_id)}
                >
                  <span>
                    Close Selected Street · <b>#{selectedEntity.data.edge_id}</b>
                  </span>
                  <small>
                    {selectedEntity.data.street_name} ({selectedEntity.data.length_m} m)
                  </small>
                </button>
              )}

              {(activeRipple || cascadeResult) && (
                <button type="button" className="restore-btn" onClick={handleRestoreBaseline}>
                  Restore Baseline Network
                </button>
              )}
            </div>

            {cascadeResult && activeCascadeFrame && (
              <div className="cascade-card">
                <div className="cascade-card-header">
                  <strong>
                    30-MIN CASCADE · t+{activeCascadeFrame.t_min}m ({cascadeResult.clock_label})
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
                  aria-label="Cascade wave time step"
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
                    <span>Isolated Pipe Pressure</span>
                    <strong className="text-amber">{activeCascadeFrame.isolated_pipe_pressure_kpa.toFixed(0)} kPa</strong>
                  </div>
                  <div>
                    <span>Max Road V/C Ratio</span>
                    <strong className={activeCascadeFrame.max_vc_ratio >= 1.15 ? 'text-danger' : 'text-amber'}>
                      {activeCascadeFrame.max_vc_ratio.toFixed(2)}x
                    </strong>
                  </div>
                  <div>
                    <span>Congested / Gridlock</span>
                    <strong>
                      {activeCascadeFrame.congested_edge_count} / {activeCascadeFrame.gridlock_edge_count} streets
                    </strong>
                  </div>
                  <div>
                    <span>Lateral Supply Risk</span>
                    <strong className={cascadeResult.winter_heating_risk_level === 'CRITICAL' ? 'text-danger' : ''}>
                      {cascadeResult.dependent_buildings_count} bldgs ({cascadeResult.winter_heating_risk_level})
                    </strong>
                  </div>
                </div>

                <div className="deferral-callout">
                  Night Window ROI (02:30 AM):{' '}
                  <b>{cascadeResult.congestion_reduction_pct_if_deferred_to_night.toFixed(0)}% less street spillover</b>{' '}
                  (off-peak congested: {cascadeResult.offpeak_congested_edges})
                </div>
              </div>
            )}

            {activeRipple && (
              <div className="ripple-result-card">
                <div className="ripple-card-title">
                  {digScenario
                    ? `INTEGRITY DIG: ${digScenario.anomaly_id}`
                    : `STREET CLOSURE: #${activeRipple.disabled_edge_ids.join(', #')}`}
                </div>
                <div className="ripple-metrics-row">
                  <div>
                    <span>Closed Street</span>
                    <strong>{activeRipple.disabled_streets.join(', ')}</strong>
                  </div>
                  <div>
                    <span>Mean / Max Detour</span>
                    <strong>
                      {activeRipple.mean_detour_m !== null ? `+${activeRipple.mean_detour_m.toFixed(0)}m` : '—'} /{' '}
                      {activeRipple.max_detour_m !== null ? `+${activeRipple.max_detour_m.toFixed(0)}m` : '—'}
                    </strong>
                  </div>
                  <div>
                    <span>Affected Pairs</span>
                    <strong>
                      {activeRipple.affected_pairs} / {activeRipple.evaluated_pairs}
                    </strong>
                  </div>
                  <div>
                    <span>Unreachable</span>
                    <strong className={activeRipple.newly_unreachable_pairs > 0 ? 'text-danger' : ''}>
                      {activeRipple.newly_unreachable_pairs}
                    </strong>
                  </div>
                </div>
              </div>
            )}
          </section>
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
                rewindDiff={rewindDiff}
                proposedMassing={proposedMassing}
                activeCascadeFrame={activeCascadeFrame}
                dependentBuildingIds={dependentBuildingIds}
                placementMode={placementMode}
                matrixMode={matrixMode}
                thermalBand={thermalBand}
                activeVehicles={activeVehicles}
                flowPulses={flowPulses}
                selectedSegmentId={selectedSegmentId}
                disabledEdgeIds={disabledEdgeIds}
                subsurfaceXray={subsurfaceXray}
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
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
                rewindDiff={rewindDiff}
                proposedMassing={proposedMassing}
                activeCascadeFrame={activeCascadeFrame}
                dependentBuildingIds={dependentBuildingIds}
                placementMode={placementMode}
                matrixMode={matrixMode}
                activeVehicles={activeVehicles}
                flowPulses={flowPulses}
                selectedSegmentId={selectedSegmentId}
                disabledEdgeIds={disabledEdgeIds}
                showPermits={showPermits}
                showRoadRestrictions={showRoadRestrictions}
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
              <button type="button" className="mini-btn" onClick={() => setShowPermits((v) => !v)}>
                {showPermits ? 'Hide Permits' : 'Show Permits'}
              </button>
            </div>

            {!selectedEntity ? (
              <p className="empty-hint">
                Select any 3D building, street, buried pipeline, ILI anomaly, or active building permit in 3D or 2D to
                inspect verified PostGIS attributes.
              </p>
            ) : selectedEntity.kind === 'building' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>3D Building Massing ({timelineMode === '2018' ? '2018 Historical' : '2025 Baseline'})</dd>
                <dt>Feature ID</dt>
                <dd><code>{selectedEntity.data.feature_id}</code></dd>
                <dt>Roof Height (AVG_HEIGHT)</dt>
                <dd>
                  {selectedEntity.data.max_height_m !== null
                    ? `${selectedEntity.data.max_height_m.toFixed(2)} m`
                    : 'Missing (NULL preserved)'}
                </dd>
                <dt>CSA Z662 Class 4 Proxy</dt>
                <dd>{selectedEntity.data.estimated_four_plus_storeys ? 'YES (>= 12.0 m)' : 'No (< 12.0 m)'}</dd>
                <dt>Corridor Exposure</dt>
                <dd>
                  {selectedEntity.data.in_pir
                    ? 'INSIDE PIR HAZARD ZONE'
                    : selectedEntity.data.in_200m_corridor
                      ? 'Inside 200 m Corridor'
                      : 'Outside corridor'}
                </dd>
                <dt>Height Source</dt>
                <dd>{selectedEntity.data.height_source || 'Unspecified'}</dd>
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
              <li>Contains information licensed under the Open Government Licence – Toronto.</li>
              <li>2018 vs. 2025 Rewind &amp; Replay reconciles footprints spatially and quarantines minor polygon edits.</li>
              <li>Enterprise BYON uploads stay isolated per <code>tenant_id</code> and never overwrite <code>public_demo</code>.</li>
              <li>3D What-If towers are strictly hypothetical and never modify baseline records.</li>
              <li>Google Photorealistic 3D Tiles (when active) are strictly visual context; zero tile geometry is cached or used in PostGIS calculations.</li>
            </ul>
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
