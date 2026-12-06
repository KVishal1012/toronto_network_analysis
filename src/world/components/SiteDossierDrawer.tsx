/**
 * Contextual Right Site Dossier Drawer with:
 *   - By-law 569-2013 Feasibility Screening & Pre-Application Memo Export
 *   - Nearest Live Toronto RESCU Traffic Camera Preview
 *   - Inline Save-to-Project Workflow
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useState } from 'react';
import { worldApi } from '../api';
import { downloadTextFile } from '../csvExport';
import { buildScreeningMemoMarkdown, evaluateBylawCompliance } from '../feasibility';
import {
  appStatusPillClass,
  buildSiteVerdict,
  describeAppType,
  describeZoningCode,
  formatCurrencyCAD,
  impactPillClass,
} from '../humanize';
import { printPreAppScreeningMemo, printSiteDossierReport } from '../printReport';
import type { CivicProject, ShadowHousingResult, SiteDossier } from '../types';

interface SiteDossierDrawerProps {
  siteDossier: SiteDossier | null;
  dossierLoading: boolean;
  isCurrentSiteSaved: boolean;
  projects: CivicProject[];
  activeProjectId: string | null;
  shadowHousing?: ShadowHousingResult | null;
  onClose: () => void;
  onToggleSaveSite: () => void;
  onSaveSiteToProject: (args: {
    projectId?: string;
    newProjectName?: string;
    notes: string;
  }) => Promise<void>;
  onView3D: (dossier: SiteDossier) => void;
  onRunAccessibility: (dossier: SiteDossier) => void;
  onRunShadowHousing: (dossier: SiteDossier) => void;
}

export function SiteDossierDrawer({
  siteDossier,
  dossierLoading,
  isCurrentSiteSaved,
  projects,
  activeProjectId,
  shadowHousing,
  onClose,
  onToggleSaveSite,
  onSaveSiteToProject,
  onView3D,
  onRunAccessibility,
  onRunShadowHousing,
}: SiteDossierDrawerProps) {
  const [projectPickerOpen, setProjectPickerOpen] = useState(false);
  const [targetProjectId, setTargetProjectId] = useState(activeProjectId || '');
  const [newProjectName, setNewProjectName] = useState('');
  const [itemNotes, setItemNotes] = useState('');
  const [savingToProject, setSavingToProject] = useState(false);

  // Interactive By-law Feasibility Screening Inputs
  const [proposedHeightM, setProposedHeightM] = useState<number>(36);
  const [proposedLotAreaM2, setProposedLotAreaM2] = useState<number>(1200);
  const [camCacheBust, setCamCacheBust] = useState<number>(() => Date.now());
  const [camError, setCamError] = useState(false);

  useEffect(() => {
    if (!siteDossier) return;
    const defaultHeight =
      siteDossier.zoning.height_cap_m ??
      (siteDossier.building?.max_height_m ? Math.round(siteDossier.building.max_height_m + 12) : 36);
    const defaultLot = siteDossier.building?.footprint_area_m2
      ? Math.max(400, Math.round(siteDossier.building.footprint_area_m2 * 1.45))
      : 1200;
    setProposedHeightM(defaultHeight);
    setProposedLotAreaM2(defaultLot);
    setCamError(false);
    setCamCacheBust(Date.now());
  }, [siteDossier]);

  const feasibility = useMemo(() => {
    if (!siteDossier) return null;
    return evaluateBylawCompliance({
      zoningCode: siteDossier.zoning.zn_zone,
      znHolding: siteDossier.zoning.zn_holding,
      heightCapM: siteDossier.zoning.height_cap_m,
      fsiCap: siteDossier.zoning.fsi_total,
      proposedHeightM,
      proposedLotAreaM2,
      shadedOpenSpaceM2: shadowHousing?.shaded_open_space_m2_sweep,
    });
  }, [siteDossier, proposedHeightM, proposedLotAreaM2, shadowHousing]);

  const effectiveProjectId = targetProjectId || activeProjectId || projects[0]?.project_id || '';
  const nearestCam = siteDossier?.nearby_traffic_cameras?.[0] ?? null;

  async function handleConfirmSaveToProject(e: React.FormEvent) {
    e.preventDefault();
    setSavingToProject(true);
    try {
      await onSaveSiteToProject({
        projectId: newProjectName.trim() ? undefined : effectiveProjectId || undefined,
        newProjectName: newProjectName.trim() || undefined,
        notes: itemNotes.trim(),
      });
      setItemNotes('');
      setNewProjectName('');
      setProjectPickerOpen(false);
    } finally {
      setSavingToProject(false);
    }
  }

  function pathwayPillClass(pathway: string): string {
    if (pathway === 'as_of_right') return 'pill pill-emerald';
    if (pathway === 'minor_variance') return 'pill pill-amber';
    if (pathway === 'rezoning_required') return 'pill pill-red';
    return 'pill pill-slate';
  }

  return (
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
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
        </div>

        {siteDossier && (
          <div className="dossier-actions">
            <button
              type="button"
              className={isCurrentSiteSaved ? 'mini-btn active' : 'mini-btn'}
              onClick={onToggleSaveSite}
            >
              {isCurrentSiteSaved ? 'Saved' : '+ Save Site'}
            </button>
            <button
              type="button"
              className={projectPickerOpen ? 'mini-btn active' : 'mini-btn'}
              onClick={() => setProjectPickerOpen((v) => !v)}
            >
              + Save to Project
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
            <button type="button" className="mini-btn" onClick={() => onView3D(siteDossier)}>
              View 3D
            </button>
            <button type="button" className="mini-btn" onClick={() => printSiteDossierReport(siteDossier)}>
              Print / PDF
            </button>
            <button type="button" className="mini-btn" onClick={() => onRunAccessibility(siteDossier)}>
              15-Min Access
            </button>
            <button type="button" className="mini-btn active" onClick={() => onRunShadowHousing(siteDossier)}>
              Run Shadow &amp; Yield
            </button>
          </div>
        )}

        {siteDossier && projectPickerOpen && (
          <form className="save-to-project-popover" onSubmit={(e) => void handleConfirmSaveToProject(e)}>
            <strong>Pin Site to PostGIS Project</strong>
            {projects.length > 0 && !newProjectName.trim() && (
              <select
                className="civic-select"
                value={effectiveProjectId}
                onChange={(e) => setTargetProjectId(e.target.value)}
                aria-label="Target project"
              >
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.name} ({p.item_count})
                  </option>
                ))}
              </select>
            )}
            <input
              type="text"
              className="civic-input"
              placeholder={projects.length > 0 ? 'Or type a new project name…' : 'New project name (e.g. Midtown Watch)'}
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
            />
            <input
              type="text"
              className="civic-input"
              placeholder="Planner note (e.g. Height headroom check)…"
              value={itemNotes}
              onChange={(e) => setItemNotes(e.target.value)}
            />
            <div className="inline-actions">
              <button
                type="submit"
                className="civic-btn-primary"
                disabled={savingToProject || (!effectiveProjectId && !newProjectName.trim())}
              >
                {savingToProject ? 'Pinning…' : 'Save Pin'}
              </button>
              <button type="button" className="mini-btn" onClick={() => setProjectPickerOpen(false)}>
                Cancel
              </button>
            </div>
          </form>
        )}
      </div>

      {siteDossier && (
        <div className="dossier-body">
          <div className="site-verdict-box">
            <strong>Plain-English Site Summary</strong>
            {buildSiteVerdict(siteDossier)}
          </div>

          {feasibility && (
            <section className="feasibility-card" aria-label="By-law 569-2013 Feasibility Screening">
              <div className="wb-header-row">
                <strong>By-law 569-2013 Feasibility Check</strong>
                <span className={pathwayPillClass(feasibility.pathway)} data-testid="feasibility-verdict">
                  {feasibility.pathwayLabel}
                </span>
              </div>
              <p className="record-desc" style={{ margin: '2px 0' }}>
                {feasibility.summary}
              </p>
              <div className="filter-grid-2">
                <label className="feasibility-field">
                  <span>Proposed Height (m)</span>
                  <input
                    type="number"
                    min={3}
                    max={350}
                    className="civic-input"
                    value={proposedHeightM}
                    onChange={(e) => setProposedHeightM(Math.max(3, Number(e.target.value) || 12))}
                  />
                </label>
                <label className="feasibility-field">
                  <span>Lot Area (m²)</span>
                  <input
                    type="number"
                    min={100}
                    max={100000}
                    step={50}
                    className="civic-input"
                    value={proposedLotAreaM2}
                    onChange={(e) => setProposedLotAreaM2(Math.max(100, Number(e.target.value) || 1200))}
                  />
                </label>
              </div>
              <div className="record-meta">
                <span>
                  ~{feasibility.proposedStoreys} floors · {feasibility.estimatedGfaM2.toLocaleString()} m² est. GFA ·{' '}
                  {feasibility.impliedFsi}× implied density
                </span>
              </div>
              <ul className="feasibility-flag-list">
                {feasibility.flags.slice(0, 3).map((flag, i) => (
                  <li key={i}>{flag}</li>
                ))}
              </ul>
              <div className="inline-actions">
                <button
                  type="button"
                  className="mini-btn active"
                  onClick={() =>
                    printPreAppScreeningMemo(
                      siteDossier,
                      feasibility,
                      {
                        heightM: proposedHeightM,
                        storeys: feasibility.proposedStoreys,
                        lotAreaM2: proposedLotAreaM2,
                        gfaM2: feasibility.estimatedGfaM2,
                      },
                      shadowHousing
                    )
                  }
                >
                  Pre-App Memo (PDF)
                </button>
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() =>
                    downloadTextFile(
                      `pre-app-memo-${siteDossier.lon.toFixed(4)}-${siteDossier.lat.toFixed(4)}.md`,
                      buildScreeningMemoMarkdown(
                        siteDossier,
                        feasibility,
                        {
                          heightM: proposedHeightM,
                          storeys: feasibility.proposedStoreys,
                          lotAreaM2: proposedLotAreaM2,
                          gfaM2: feasibility.estimatedGfaM2,
                        },
                        shadowHousing
                      ),
                      'text/markdown;charset=utf-8'
                    )
                  }
                >
                  Memo (.MD)
                </button>
              </div>
            </section>
          )}

          {nearestCam && (
            <section className="dossier-section">
              <div className="wb-header-row" style={{ marginBottom: 6 }}>
                <h3 style={{ margin: 0 }}>Nearest Live Traffic Camera</h3>
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() => {
                    setCamError(false);
                    setCamCacheBust(Date.now());
                  }}
                >
                  Refresh Cam
                </button>
              </div>
              <div className="camera-preview-box">
                <div className="record-meta">
                  <strong>{nearestCam.name}</strong>
                  <span> · {nearestCam.distance_m} m away</span>
                </div>
                {camError ? (
                  <div className="camera-fallback-note">
                    Camera #{nearestCam.number} live snapshot unreachable offline.
                  </div>
                ) : (
                  <img
                    className="camera-snapshot-img"
                    src={worldApi.getTrafficCameraSnapshotUrl(nearestCam.camera_id, camCacheBust)}
                    alt={`Live traffic camera near ${nearestCam.name}`}
                    onError={() => setCamError(true)}
                  />
                )}
              </div>
            </section>
          )}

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
                      {rr.source_category || rr.source} &middot; {rr.schedule}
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
  );
}
