/**
 * Proprietary Commercial Application — Toronto Urban & Subsurface Intelligence
 * Unified 3D Surface + Subsurface World Model, CSA Z662 / PIR Compliance Auditor,
 * Coupled Integrity Dig City Ripple Simulator, and SHA-256 Evidence Brief Exporter.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useState } from 'react';
import { worldApi } from './api';
import type {
  BuildingsCollection,
  CorridorAuditResult,
  EvidenceBriefResponse,
  IntegrityDigRippleResult,
  PermitsCollection,
  PipelinesPayload,
  RoadClosureRippleResult,
  RoadsCollection,
  SelectedEntity,
  StudyAreaSummary,
} from './types';
import { WorldMap2D } from './WorldMap2D';
import { WorldScene3D } from './WorldScene3D';

type ViewLayout = 'split' | '3d' | '2d';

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
  const [subsurfaceXray, setSubsurfaceXray] = useState(false);
  const [showPermits, setShowPermits] = useState(true);

  const [summary, setSummary] = useState<StudyAreaSummary | null>(null);
  const [pipelines, setPipelines] = useState<PipelinesPayload | null>(null);
  const [buildings, setBuildings] = useState<BuildingsCollection | null>(null);
  const [roads, setRoads] = useState<RoadsCollection | null>(null);
  const [permits, setPermits] = useState<PermitsCollection | null>(null);

  const [selectedSegmentId, setSelectedSegmentId] = useState<string>('SEG-YE-EGLINTON-01');
  const [audit, setAudit] = useState<CorridorAuditResult | null>(null);
  const [selectedEntity, setSelectedEntity] = useState<SelectedEntity | null>(null);

  const [digScenario, setDigScenario] = useState<IntegrityDigRippleResult | null>(null);
  const [roadScenario, setRoadScenario] = useState<RoadClosureRippleResult | null>(null);
  const [activeAnomalyId, setActiveAnomalyId] = useState<string | null>(null);

  const [briefModal, setBriefModal] = useState<EvidenceBriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Initial load of static pilot layers
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([worldApi.getSummary(), worldApi.getPipelines(), worldApi.getRoads()])
      .then(([sum, pipes, rds]) => {
        if (cancelled) return;
        setSummary(sum);
        setPipelines(pipes);
        setRoads(rds);
        if (pipes.features.length > 0) {
          setSelectedSegmentId(pipes.features[0].properties.segment_id);
        }
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to connect to FastAPI World Engine (:8050)');
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Refresh segment-coupled audit, building exposure flags, and permit distances when selectedSegmentId changes
  useEffect(() => {
    if (!selectedSegmentId) return;
    let cancelled = false;
    Promise.all([
      worldApi.getCorridorAudit(selectedSegmentId),
      worldApi.getBuildings(selectedSegmentId),
      worldApi.getPermits(selectedSegmentId, true),
    ])
      .then(([aud, bldgs, perms]) => {
        if (cancelled) return;
        setAudit(aud);
        setBuildings(bldgs);
        setPermits(perms);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load corridor audit');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedSegmentId]);

  const activeRipple: RoadClosureRippleResult | null = digScenario ? digScenario.surface_ripple : roadScenario;
  const disabledEdgeIds: number[] = activeRipple ? activeRipple.disabled_edge_ids : [];

  function handleSelectEntity(entity: SelectedEntity) {
    setSelectedEntity(entity);
    if (entity.kind === 'pipeline') {
      setSelectedSegmentId(entity.data.segment_id);
    } else if (entity.kind === 'anomaly') {
      setSelectedSegmentId(entity.data.segment_id);
    }
  }

  async function handleRunIntegrityDig(anomalyId: string) {
    setBusyAction(`Running coupled Integrity Dig (${anomalyId})…`);
    setError(null);
    try {
      const res = await worldApi.runIntegrityDig(anomalyId);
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
      const res = await worldApi.runRoadClosure([edgeId]);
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
  }

  async function handleExportBrief() {
    setBusyAction('Compiling SHA-256 signed Evidence Brief…');
    setError(null);
    try {
      const brief = await worldApi.exportEvidenceBrief({
        segment_id: selectedSegmentId,
        anomaly_id: activeAnomalyId,
        disabled_edge_ids: !activeAnomalyId && disabledEdgeIds.length > 0 ? disabledEdgeIds : null,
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
            <span className="safety-badge" title="Unremovable classification disclosure per epistemic guardrails">
              SYNTHETIC DEMO CORRIDOR
            </span>
            <span className="crs-badge">EPSG:2952 METRIC</span>
          </div>
          <p className="brand-subtitle">
            {summary
              ? `${summary.study_area.name} · ${summary.counts.buildings_3d.toLocaleString()} 3D Buildings · ${summary.counts.network_edges} Road Edges · ${summary.counts.building_permits.toLocaleString()} Active Permits`
              : 'Connecting to PostGIS Spatial World Engine…'}
          </p>
        </div>

        <div className="topbar-controls">
          <div className="segmented-group" role="group" aria-label="Viewport layout">
            <button
              type="button"
              className={layout === 'split' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('split')}
            >
              Split 3D + 2D
            </button>
            <button
              type="button"
              className={layout === '3d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('3d')}
            >
              3D World
            </button>
            <button
              type="button"
              className={layout === '2d' ? 'seg-btn active' : 'seg-btn'}
              onClick={() => setLayout('2d')}
            >
              2D Plan
            </button>
          </div>

          <button
            type="button"
            className={subsurfaceXray ? 'toggle-chip active' : 'toggle-chip'}
            onClick={() => setSubsurfaceXray((v) => !v)}
          >
            {subsurfaceXray ? 'X-Ray Cutaway: ON' : 'Subsurface X-Ray'}
          </button>

          <button
            type="button"
            className={showPermits ? 'toggle-chip active' : 'toggle-chip'}
            onClick={() => setShowPermits((v) => !v)}
          >
            {showPermits ? 'Permits: ON' : 'Permits: OFF'}
          </button>

          <button
            type="button"
            className="export-cta-btn"
            disabled={!!busyAction || loading}
            onClick={() => void handleExportBrief()}
          >
            Export Evidence Brief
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
        {/* LEFT CONTROL RAIL: Corridor Compliance Audit + City Ripple Simulator */}
        <aside className="panel-rail left-rail">
          <section className="panel-section">
            <div className="section-header">
              <h2>1. Subsurface Corridor Audit</h2>
              <span className="pill-tag">CSA Z662 / PIR</span>
            </div>

            <label className="field-label" htmlFor="corridor-select">
              Active Pipeline Segment
            </label>
            <select
              id="corridor-select"
              className="world-select"
              value={selectedSegmentId}
              onChange={(e) => setSelectedSegmentId(e.target.value)}
            >
              {pipelines?.features.map((f) => (
                <option key={f.properties.segment_id} value={f.properties.segment_id}>
                  {f.properties.segment_id} — {f.properties. nominal_diameter_mm}mm @ {f.properties.maop_kpa} kPa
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
                      12m within 200m)
                    </span>
                  </div>
                )}

                <div className="kpi-grid">
                  <div className="kpi-box">
                    <span className="kpi-label">Potential Impact Radius</span>
                    <strong className="kpi-value text-danger">{audit.pir_m.toFixed(1)} m</strong>
                    <span className="kpi-sub">ASME B31.8S metric</span>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">Buildings in PIR</span>
                    <strong className="kpi-value text-danger">{audit.buildings_in_pir}</strong>
                    <span className="kpi-sub">{audit.four_plus_storey_proxy_in_pir} towers &ge;12m</span>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">200m Corridor Bldgs</span>
                    <strong className="kpi-value text-amber">{audit.buildings_in_200m_corridor}</strong>
                    <span className="kpi-sub">{audit.four_plus_storey_proxy_in_200m} Class 4 proxy</span>
                  </div>
                  <div className="kpi-box">
                    <span className="kpi-label">30m Critical Permits</span>
                    <strong className="kpi-value text-rose">{audit.active_permits_within_30m}</strong>
                    <span className="kpi-sub">{audit.ground_disturbance_permits_within_30m} ground-disturb</span>
                  </div>
                </div>

                <div className="hash-line" title={audit.input_hash_sha256}>
                  Audit SHA-256: <code>{audit.input_hash_sha256.slice(0, 18)}…</code>
                </div>
              </>
            )}
          </section>

          <section className="panel-section">
            <div className="section-header">
              <h2>2. City Ripple Simulator</h2>
              <span className="pill-tag">Surface &harr; Subsurface</span>
            </div>

            <p className="helper-copy">
              Simulate an underground <b>Integrity Dig</b> (isolating bounding valves &amp; excavating the overlying
              street) or close any selected street segment.
            </p>

            <div className="stack-buttons">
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

              {activeRipple && (
                <button type="button" className="restore-btn" onClick={handleRestoreBaseline}>
                  Restore Baseline Network
                </button>
              )}
            </div>

            {activeRipple && (
              <div className="ripple-result-card">
                <div className="ripple-card-title">
                  {digScenario
                    ? `ACTIVE INTEGRITY DIG: ${digScenario.anomaly_id}`
                    : `STREET CLOSURE: #${activeRipple.disabled_edge_ids.join(', #')}`}
                </div>
                {digScenario && (
                  <div className="valve-callout">
                    Isolated Valves: <code>{digScenario.isolation_valve_ids.join(' ↔ ')}</code>
                  </div>
                )}
                <div className="ripple-metrics-row">
                  <div>
                    <span>Closed Street</span>
                    <strong>{activeRipple.disabled_streets.join(', ')}</strong>
                  </div>
                  <div>
                    <span>Affected OD Pairs</span>
                    <strong>
                      {activeRipple.affected_pairs} / {activeRipple.evaluated_pairs}
                    </strong>
                  </div>
                  <div>
                    <span>Mean Detour</span>
                    <strong>
                      {activeRipple.mean_detour_m !== null ? `+${activeRipple.mean_detour_m.toFixed(1)} m` : '—'}
                    </strong>
                  </div>
                  <div>
                    <span>Max Detour</span>
                    <strong>
                      {activeRipple.max_detour_m !== null ? `+${activeRipple.max_detour_m.toFixed(1)} m` : '—'}
                    </strong>
                  </div>
                  <div>
                    <span>Newly Unreachable</span>
                    <strong className={activeRipple.newly_unreachable_pairs > 0 ? 'text-danger' : ''}>
                      {activeRipple.newly_unreachable_pairs} (explicit)
                    </strong>
                  </div>
                </div>
              </div>
            )}
          </section>
        </aside>

        {/* CENTER VIEWPORTS: Linked 3D CesiumJS + 2D MapLibre */}
        <main className={`viewports-stage layout-${layout}`}>
          {(layout === 'split' || layout === '3d') && (
            <WorldScene3D
              buildings={buildings}
              roads={roads}
              pipelines={pipelines}
              permits={permits}
              selectedSegmentId={selectedSegmentId}
              disabledEdgeIds={disabledEdgeIds}
              subsurfaceXray={subsurfaceXray}
              showPermits={showPermits}
              selectedEntity={selectedEntity}
              onSelectEntity={handleSelectEntity}
            />
          )}
          {(layout === 'split' || layout === '2d') && (
            <WorldMap2D
              buildings={buildings}
              roads={roads}
              pipelines={pipelines}
              permits={permits}
              selectedSegmentId={selectedSegmentId}
              disabledEdgeIds={disabledEdgeIds}
              showPermits={showPermits}
              onSelectEntity={handleSelectEntity}
            />
          )}
        </main>

        {/* RIGHT INSPECTOR & PROVENANCE RAIL */}
        <aside className="panel-rail right-rail">
          <section className="panel-section">
            <div className="section-header">
              <h2>Feature Inspector</h2>
              <span className="pill-tag">Click 3D or 2D</span>
            </div>

            {!selectedEntity ? (
              <p className="empty-hint">
                Select any 3D building, street centerline, buried pipeline, ILI anomaly, or active building permit in
                either viewport to inspect verified PostGIS attributes.
              </p>
            ) : selectedEntity.kind === 'building' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>3D Building Massing (OGL-Toronto)</dd>
                <dt>Feature ID</dt>
                <dd><code>{selectedEntity.data.feature_id}</code></dd>
                <dt>Roof Height (AVG_HEIGHT)</dt>
                <dd>
                  {selectedEntity.data.max_height_m !== null
                    ? `${selectedEntity.data.max_height_m.toFixed(2)} m`
                    : 'Missing (NULL preserved)'}
                </dd>
                <dt>CSA Z662 Class 4 Proxy</dt>
                <dd>{selectedEntity.data.estimated_four_plus_storeys ? 'YES (>= 12.0 m proxy)' : 'No (< 12.0 m)'}</dd>
                <dt>Corridor Exposure</dt>
                <dd>
                  {selectedEntity.data.in_pir
                    ? 'INSIDE PIR HAZARD ZONE'
                    : selectedEntity.data.in_200m_corridor
                      ? 'Inside 200 m CSA Z662 Corridor'
                      : 'Outside active corridor'}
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
                <dt>Edge ID / Class</dt>
                <dd>
                  <code>#{selectedEntity.data.edge_id}</code> · {selectedEntity.data.road_class}
                </dd>
                <dt>Metric Length (EPSG:2952)</dt>
                <dd>{selectedEntity.data.length_m.toFixed(2)} m</dd>
                <dt>Graph Nodes</dt>
                <dd>
                  <code>{selectedEntity.data.source_node} &harr; {selectedEntity.data.target_node}</code>
                </dd>
              </dl>
            ) : selectedEntity.kind === 'pipeline' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Subsurface Gas Pipeline Segment</dd>
                <dt>Classification</dt>
                <dd><span className="safety-badge">{selectedEntity.data.data_classification}</span></dd>
                <dt>Segment ID</dt>
                <dd><code>{selectedEntity.data.segment_id}</code></dd>
                <dt>Diameter / MAOP</dt>
                <dd>
                  {selectedEntity.data.nominal_diameter_mm} mm / {selectedEntity.data.maop_kpa} kPa
                </dd>
                <dt>Potential Impact Radius</dt>
                <dd><strong>{selectedEntity.data.pir_m} m</strong></dd>
                <dt>Mean Depth of Cover</dt>
                <dd>{selectedEntity.data.mean_depth_of_cover_m ?? '—'} m</dd>
                <dt>Coupled Surface Edge</dt>
                <dd><code>#{selectedEntity.data.coupled_surface_edge_id ?? 'None'}</code></dd>
              </dl>
            ) : selectedEntity.kind === 'anomaly' ? (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Inline Inspection (ILI) Anomaly</dd>
                <dt>Anomaly ID</dt>
                <dd><code>{selectedEntity.data.anomaly_id}</code></dd>
                <dt>Segment / Chainage</dt>
                <dd>
                  <code>{selectedEntity.data.segment_id}</code> @ {selectedEntity.data.measure_m} m
                </dd>
                <dt>Anomaly Category</dt>
                <dd>{selectedEntity.data.anomaly_type}</dd>
                <dt>Wall Loss / ERF</dt>
                <dd>
                  {selectedEntity.data.depth_pct}% depth · ERF {selectedEntity.data.estimated_repair_factor}
                </dd>
                <dt>Integrity Dig Required</dt>
                <dd>{selectedEntity.data.requires_integrity_dig ? 'YES — Immediate Excavation' : 'Monitoring'}</dd>
              </dl>
            ) : (
              <dl className="inspector-dl">
                <dt>Entity Type</dt>
                <dd>Active Municipal Building Permit</dd>
                <dt>Permit Number</dt>
                <dd><code>{selectedEntity.data.permit_num}</code></dd>
                <dt>Address</dt>
                <dd>{selectedEntity.data.address || '—'}</dd>
                <dt>Permit / Work Type</dt>
                <dd>
                  {selectedEntity.data.permit_type} · {selectedEntity.data.work_type || '—'}
                </dd>
                <dt>Distance to Pipeline</dt>
                <dd>
                  {selectedEntity.data.distance_to_segment_m !== null
                    ? `${selectedEntity.data.distance_to_segment_m.toFixed(2)} m`
                    : '—'}
                </dd>
                <dt>Ground Disturbance Proxy</dt>
                <dd>{selectedEntity.data.ground_disturbance_flag ? 'YES (Screening Flag)' : 'No'}</dd>
              </dl>
            )}
          </section>

          {audit && audit.critical_permit_hits.length > 0 && (
            <section className="panel-section">
              <div className="section-header">
                <h2>30m Excavation Alerts ({audit.critical_permit_hits.length})</h2>
              </div>
              <ul className="permit-alert-list">
                {audit.critical_permit_hits.slice(0, 6).map((p) => (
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
              <li>Subsurface gas segments &amp; ILI anomalies are synthetic demo fixtures, not utility blueprints.</li>
              <li>CSA Z662 Class 4 uses a &ge;12.0 m roof-height proxy; field floor verification required.</li>
              <li>Active permits do not confirm physical excavation or Ontario One Call locates.</li>
            </ul>
          </section>
        </aside>
      </div>

      {/* AUDIT-READY EVIDENCE BRIEF MODAL */}
      {briefModal && (
        <div className="modal-backdrop" onClick={() => setBriefModal(null)}>
          <div className="brief-modal" onClick={(e) => e.stopPropagation()}>
            <div className="brief-modal-header">
              <div>
                <h2>Traceable Engineering &amp; Municipal Impact Brief</h2>
                <p>
                  Brief ID: <code>{briefModal.brief_id}</code> · SHA-256:{' '}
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
