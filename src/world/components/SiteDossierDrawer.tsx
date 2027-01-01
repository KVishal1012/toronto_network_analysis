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
import { printPreAppScreeningMemo, printSiteDossierReport, type ReportBranding } from '../printReport';
import type {
  CivicProject,
  ParcelAssemblyResult,
  ShadowHousingResult,
  SiteDossier,
  WatchRadiusResponse,
  WorkspaceUser,
} from '../types';
import type { AddressDossierResponse } from '../dashboard/dashboardTypes';
import type { CivicReturnTarget } from '../AppShell';

interface SiteDossierDrawerProps {
  siteDossier: SiteDossier | null;
  dossierLoading: boolean;
  civicDossier?: AddressDossierResponse | null;
  civicDossierLoading?: boolean;
  onOpenInCivic?: (target: CivicReturnTarget) => void;
  isCurrentSiteSaved: boolean;
  projects: CivicProject[];
  activeProjectId: string | null;
  shadowHousing?: ShadowHousingResult | null;
  currentUser?: WorkspaceUser | null;
  assemblyMode?: boolean;
  parcelAssembly?: ParcelAssemblyResult | null;
  assemblyLoading?: boolean;
  onToggleAssemblyMode?: () => void;
  onClearAssembly?: () => void;
  onRemoveAssembledParcel?: (parcelId: string) => void;
  onShareClientLink?: () => Promise<void>;
  shareLinkUrl?: string | null;
  sharingLink?: boolean;
  onWatchRadius?: () => Promise<void>;
  watchRadiusStatus?: WatchRadiusResponse | null;
  watchingRadius?: boolean;
  readOnlyShare?: {
    shareId: string;
    sha256: string;
    createdAt?: string | null;
    brand?: ReportBranding;
  } | null;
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
  civicDossier = null,
  civicDossierLoading = false,
  onOpenInCivic,
  isCurrentSiteSaved,
  projects,
  activeProjectId,
  shadowHousing,
  currentUser,
  assemblyMode = false,
  parcelAssembly = null,
  assemblyLoading = false,
  onToggleAssemblyMode,
  onClearAssembly,
  onRemoveAssembledParcel,
  onShareClientLink,
  shareLinkUrl = null,
  sharingLink = false,
  onWatchRadius,
  watchRadiusStatus = null,
  watchingRadius = false,
  readOnlyShare = null,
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
      parcelAssembly?.max_height_cap_m ??
      siteDossier.zoning.height_cap_m ??
      (siteDossier.building?.max_height_m ? Math.round(siteDossier.building.max_height_m + 12) : 36);
    const defaultLot =
      parcelAssembly?.combined_area_m2 ??
      siteDossier.parcel?.lot_area_m2 ??
      (siteDossier.building?.footprint_area_m2
        ? Math.max(400, Math.round(siteDossier.building.footprint_area_m2 * 1.45))
        : 1200);
    setProposedHeightM(defaultHeight);
    setProposedLotAreaM2(Math.round(defaultLot));
    setCamError(false);
    setCamCacheBust(Date.now());
  }, [siteDossier, parcelAssembly]);

  const feasibility = useMemo(() => {
    if (!siteDossier) return null;
    return evaluateBylawCompliance({
      zoningCode: siteDossier.zoning.zn_zone,
      znHolding: siteDossier.zoning.zn_holding,
      heightCapM: siteDossier.zoning.height_cap_m,
      fsiCap: siteDossier.zoning.fsi_total,
      proposedHeightM,
      proposedLotAreaM2,
      lotAreaSource: siteDossier.parcel ? 'parcel' : 'custom',
      coverageCapPct: siteDossier.zoning.coverage_pct ?? null,
      policyArea: siteDossier.zoning.policy_area ?? null,
      shadedOpenSpaceM2: shadowHousing?.shaded_open_space_m2_sweep,
      znString: siteDossier.zoning.zn_string,
      exceptionNumber: siteDossier.zoning.exception_number,
      isHeritage: siteDossier.regulatory_overlays?.is_heritage,
      inHcd: siteDossier.regulatory_overlays?.in_hcd,
      hcdNames: siteDossier.regulatory_overlays?.hcd_names,
      inMtsa: siteDossier.regulatory_overlays?.in_mtsa,
      inSecondaryPlan: siteDossier.regulatory_overlays?.in_secondary_plan,
      secondaryPlanNames: siteDossier.regulatory_overlays?.secondary_plan_names,
      inSasp: siteDossier.regulatory_overlays?.in_sasp,
      saspCodes: siteDossier.regulatory_overlays?.sasp_codes,
      inRavine: siteDossier.regulatory_overlays?.in_ravine,
      inEsa: siteDossier.regulatory_overlays?.in_esa,
    });
  }, [siteDossier, proposedHeightM, proposedLotAreaM2, shadowHousing]);

  const reportBranding: ReportBranding | null = readOnlyShare?.brand
    ? {
        ...readOnlyShare.brand,
        shareId: readOnlyShare.shareId,
        receiptSha256: readOnlyShare.sha256,
      }
    : currentUser
      ? {
          firmName: currentUser.brand_display_name || currentUser.org_name,
          preparedBy: currentUser.display_name,
          logoUrl: currentUser.brand_logo_url,
          accentHex: currentUser.brand_accent_hex,
        }
      : null;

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
            <button type="button" className="mini-btn" onClick={() => printSiteDossierReport(siteDossier, reportBranding)}>
              Print / PDF
            </button>
            <button type="button" className="mini-btn" onClick={() => onRunAccessibility(siteDossier)}>
              15-Min Access
            </button>
            <button type="button" className="mini-btn active" onClick={() => onRunShadowHousing(siteDossier)}>
              Run Shadow &amp; Yield
            </button>
            {onToggleAssemblyMode && (
              <button
                type="button"
                data-testid="toggle-assembly-btn"
                className={assemblyMode ? 'mini-btn active' : 'mini-btn'}
                onClick={onToggleAssemblyMode}
              >
                {assemblyMode ? 'Exit Assembly' : 'Assemble Parcels'}
              </button>
            )}
            {onWatchRadius && (
              <button
                type="button"
                data-testid="watch-radius-btn"
                className={watchRadiusStatus ? 'mini-btn active' : 'mini-btn'}
                disabled={watchingRadius}
                onClick={() => void onWatchRadius()}
              >
                {watchingRadius ? 'Subscribing…' : watchRadiusStatus ? 'Watching 500 m' : 'Watch 500 m'}
              </button>
            )}
            {onShareClientLink && (
              <button
                type="button"
                data-testid="share-client-link-btn"
                className={shareLinkUrl ? 'mini-btn active' : 'mini-btn'}
                disabled={sharingLink}
                onClick={() => void onShareClientLink()}
              >
                {sharingLink ? 'Sharing…' : 'Share Client Link'}
              </button>
            )}
          </div>
        )}

        {shareLinkUrl && (
          <div className="site-verdict-box" data-testid="shared-link-banner" style={{ marginTop: 4 }}>
            <strong>Shareable Client Dossier Link Ready</strong>
            <div className="record-meta" style={{ wordBreak: 'break-all' }}>
              <code>{shareLinkUrl}</code>
            </div>
          </div>
        )}

        {watchRadiusStatus && (
          <div className="site-verdict-box" data-testid="watch-radius-status" style={{ marginTop: 4 }}>
            <strong>500 m Weekly Alert Active ({watchRadiusStatus.frequency})</strong>
            <span className="record-meta">
              Pinned to <b>Site Alerts (500 m)</b> · {watchRadiusStatus.counts.under_review_apps} under-review apps ·{' '}
              {watchRadiusStatus.counts.active_permits} permits · {watchRadiusStatus.counts.coa_24m} CoA (24m)
            </span>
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
            <strong>Site Summary</strong>
            {buildSiteVerdict(siteDossier)}
          </div>

          {feasibility && (
            <section className="feasibility-card" aria-label="By-law 569-2013 Screening">
              <div className="wb-header-row">
                <strong>By-law 569-2013 Screening</strong>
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
                      shadowHousing,
                      reportBranding,
                      parcelAssembly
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
                        shadowHousing,
                        reportBranding,
                        parcelAssembly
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

          {(parcelAssembly || assemblyLoading || assemblyMode) && (
            <section className="feasibility-card" data-testid="parcel-assembly-card" aria-label="Multi-Parcel Assembly">
              <div className="wb-header-row">
                <strong>Multi-Parcel Land Assembly</strong>
                {parcelAssembly && (
                  <span className={parcelAssembly.is_contiguous ? 'pill pill-emerald' : 'pill pill-amber'}>
                    {parcelAssembly.parcel_count} Parcels ·{' '}
                    {parcelAssembly.is_contiguous ? 'Contiguous' : 'Non-Contiguous'}
                  </span>
                )}
              </div>
              {assemblyMode && (
                <p className="record-desc" style={{ margin: '2px 0' }}>
                  Click adjacent parcels on the 2D map to union lot area, frontage, zoning &amp; regulatory flags.
                </p>
              )}
              {assemblyLoading && <span className="record-meta">Computing PostGIS cadastral union…</span>}
              {parcelAssembly && (
                <>
                  <div className="record-meta">
                    Combined: <strong>{parcelAssembly.combined_area_m2.toLocaleString()} m&sup2;</strong> (
                    {parcelAssembly.combined_area_sqft.toLocaleString()} sq ft) · Est.{' '}
                    {parcelAssembly.est_frontage_m} m &times; {parcelAssembly.est_depth_m} m
                  </div>
                  {parcelAssembly.zoning_codes.length > 0 && (
                    <div className="record-meta">
                      Zones: {parcelAssembly.zoning_codes.join(', ')}
                      {parcelAssembly.max_height_cap_m !== null
                        ? ` · Max Height Cap ${parcelAssembly.max_height_cap_m} m`
                        : ''}
                    </div>
                  )}
                  <div className="assembly-chip-list">
                    {parcelAssembly.parcels.map((p) => (
                      <div key={p.parcel_id} className="assembly-chip-row">
                        <span>
                          <strong>{p.address || p.parcel_id}</strong> · {p.area_m2.toLocaleString()} m&sup2;
                        </span>
                        {onRemoveAssembledParcel && (
                          <button
                            type="button"
                            className="mini-btn"
                            onClick={() => onRemoveAssembledParcel(p.parcel_id)}
                          >
                            Remove
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                  {onClearAssembly && (
                    <div className="inline-actions" style={{ marginTop: 4 }}>
                      <button type="button" className="mini-btn" onClick={onClearAssembly}>
                        Clear Assembly
                      </button>
                    </div>
                  )}
                </>
              )}
            </section>
          )}

          {siteDossier.gta_context && (
            <section className="dossier-section" data-testid="gta-context-card">
              <h3>GTA Regional Context</h3>
              <dl className="inspector-dl">
                <dt>Municipality</dt>
                <dd>
                  <strong>{siteDossier.gta_context.name}</strong> ({siteDossier.gta_context.region})
                </dd>
                <dt>Coverage Tier</dt>
                <dd>{siteDossier.gta_context.coverage_tier.replace(/_/g, ' ')}</dd>
                <dt>Verified Holdings</dt>
                <dd>
                  {siteDossier.gta_context.app_count.toLocaleString()} filings ·{' '}
                  {siteDossier.gta_context.address_count.toLocaleString()} addresses
                </dd>
                <dt>Attribution</dt>
                <dd>{siteDossier.gta_context.licence}</dd>
              </dl>
              {siteDossier.gta_context.nearby_gta_applications.length > 0 && (
                <ul className="mini-list" style={{ marginTop: 8 }}>
                  {siteDossier.gta_context.nearby_gta_applications.slice(0, 5).map((ga) => (
                    <li key={ga.gta_app_id}>
                      <div className="wb-header-row">
                        <strong>
                          {ga.file_num} · {ga.app_type || 'Filing'}
                        </strong>
                        <span className="pill pill-slate">{ga.status || 'Recorded'}</span>
                      </div>
                      <span>
                        {ga.address || ga.municipality_name} ({Math.round(ga.distance_m ?? 0)} m)
                      </span>
                    </li>
                  ))}
                </ul>
              )}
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
            <h3>Zoning &amp; Parcel</h3>
            <div className="kpi-grid" style={{ marginBottom: 8 }}>
              <div className="kpi-box">
                <span className="kpi-label">Official Zoning</span>
                <strong className="kpi-value">
                  {siteDossier.zoning.zn_zone
                    ? `${siteDossier.zoning.zn_zone} · ${describeZoningCode(siteDossier.zoning.zn_zone).label}`
                    : 'Outside 569-2013'}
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
                <span className="kpi-sub">
                  {siteDossier.terrain_relief?.relief_m !== null && siteDossier.terrain_relief?.relief_m !== undefined
                    ? `60m relief ${siteDossier.terrain_relief.relief_m} m (~${siteDossier.terrain_relief.avg_slope_pct ?? 0}% grade)`
                    : 'Above sea level (2023 LiDAR)'}
                </span>
              </div>
            </div>
            {(siteDossier.parcel || siteDossier.zoning.coverage_pct || siteDossier.zoning.policy_area) && (
              <div className="site-verdict-box" data-testid="site-parcel-card" style={{ marginBottom: 10 }}>
                <div className="wb-header-row">
                  <strong>
                    Cadastral Parcel{' '}
                    {siteDossier.parcel ? `(${siteDossier.parcel.parcel_id})` : '(Zoning Overlay)'}
                  </strong>
                  {siteDossier.parcel &&
                    Math.round(proposedLotAreaM2) !== Math.round(siteDossier.parcel.lot_area_m2) && (
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => setProposedLotAreaM2(Math.round(siteDossier.parcel!.lot_area_m2))}
                      >
                        Reset to Parcel Area
                      </button>
                    )}
                </div>
                <div className="record-meta" style={{ marginTop: 4 }}>
                  {siteDossier.parcel && (
                    <span>
                      <strong>{siteDossier.parcel.lot_area_m2.toLocaleString()} m²</strong> (
                      {Math.round(siteDossier.parcel.lot_area_m2 * 10.7639).toLocaleString()} sq ft)
                      {siteDossier.parcel.est_frontage_m && siteDossier.parcel.est_depth_m
                        ? ` · Est. ${siteDossier.parcel.est_frontage_m}m × ${siteDossier.parcel.est_depth_m}m`
                        : ''}
                    </span>
                  )}
                  {siteDossier.zoning.coverage_pct !== null && siteDossier.zoning.coverage_pct !== undefined && (
                    <span> · Coverage Cap {siteDossier.zoning.coverage_pct}%</span>
                  )}
                  {siteDossier.zoning.policy_area && <span> · Policy Area {siteDossier.zoning.policy_area}</span>}
                </div>
              </div>
            )}
            {siteDossier.building && (
              <dl className="inspector-dl">
                {siteDossier.zoning.zn_string && (
                  <>
                    <dt>Full Zoning Label</dt>
                    <dd>
                      <code>{siteDossier.zoning.zn_string}</code>
                      {siteDossier.zoning.has_exception && siteDossier.zoning.exception_number
                        ? ` · Exception (x${siteDossier.zoning.exception_number})`
                        : ''}
                    </dd>
                  </>
                )}
                {siteDossier.zoning.bylaw_url && (
                  <>
                    <dt>By-law 569-2013</dt>
                    <dd>
                      <a href={siteDossier.zoning.bylaw_url} target="_blank" rel="noreferrer">
                        {siteDossier.zoning.bylaw_chapter
                          ? `Open Chapter ${siteDossier.zoning.bylaw_chapter} (${siteDossier.zoning.bylaw_section || '569-2013'}) ↗`
                          : 'Open City By-law 569-2013 Text ↗'}
                      </a>
                    </dd>
                  </>
                )}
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

          <section className="dossier-section" data-testid="regulatory-overlays-section">
            <h3>Overlays &amp; CoA (500 m)</h3>
            <div className="inline-actions" style={{ marginBottom: 8, flexWrap: 'wrap' }}>
              <span
                className={
                  siteDossier.regulatory_overlays?.is_heritage ? 'pill pill-amber' : 'pill pill-slate'
                }
              >
                {siteDossier.regulatory_overlays?.is_heritage
                  ? `Heritage Register (${siteDossier.regulatory_overlays.heritage_records.length})`
                  : 'No Heritage ≤30m'}
              </span>
              {siteDossier.regulatory_overlays?.in_hcd && (
                <span className="pill pill-amber">
                  HCD: {siteDossier.regulatory_overlays.hcd_names?.join(', ') || 'Designated'}
                </span>
              )}
              <span
                className={siteDossier.regulatory_overlays?.in_mtsa ? 'pill pill-emerald' : 'pill pill-slate'}
              >
                {siteDossier.regulatory_overlays?.in_mtsa
                  ? `MTSA: ${siteDossier.regulatory_overlays.mtsa_names.join(', ')}`
                  : 'Outside MTSA'}
              </span>
              {siteDossier.regulatory_overlays?.in_secondary_plan && (
                <span className="pill pill-emerald">
                  Secondary Plan: {siteDossier.regulatory_overlays.secondary_plan_names?.join(', ')}
                </span>
              )}
              {siteDossier.regulatory_overlays?.in_sasp && (
                <span className="pill pill-amber">
                  {siteDossier.regulatory_overlays.sasp_codes?.slice(0, 2).join(', ') || 'SASP Applies'}
                </span>
              )}
              {siteDossier.regulatory_overlays?.in_ravine && (
                <span className="pill pill-red">Ravine RNFP (Ch. 658)</span>
              )}
              {siteDossier.regulatory_overlays?.in_esa && (
                <span className="pill pill-red">
                  ESA: {siteDossier.regulatory_overlays.esa_names?.join(', ') || 'Natural Area'}
                </span>
              )}
            </div>
            {siteDossier.coa_precedent_stats && (
              <div className="site-verdict-box" data-testid="coa-precedents-card" style={{ marginBottom: 8 }}>
                <strong>CoA Approval Rate (500 m)</strong>
                <div className="record-meta" style={{ marginTop: 3 }}>
                  {siteDossier.coa_precedent_stats.total_500m === 0 ? (
                    <span>No CoA variance records within 500 m.</span>
                  ) : (
                    <span>
                      <strong>
                        {siteDossier.coa_precedent_stats.approval_rate_pct !== null
                          ? `${siteDossier.coa_precedent_stats.approval_rate_pct}% Approved`
                          : `${siteDossier.coa_precedent_stats.total_500m} Filings`}
                      </strong>{' '}
                      ({siteDossier.coa_precedent_stats.approved_500m} approved ·{' '}
                      {siteDossier.coa_precedent_stats.refused_500m} refused ·{' '}
                      {siteDossier.coa_precedent_stats.recent_24m_count} in last 24m)
                    </span>
                  )}
                </div>
              </div>
            )}
            {siteDossier.regulatory_overlays?.heritage_records &&
              siteDossier.regulatory_overlays.heritage_records.length > 0 && (
                <ul className="mini-list" style={{ marginBottom: 8 }}>
                  {siteDossier.regulatory_overlays.heritage_records.slice(0, 3).map((h) => (
                    <li key={h.overlay_id}>
                      <strong>{h.name}</strong>
                      <span className="record-meta">
                        {h.designation || 'Heritage Register'}
                        {h.reference_code ? ` · By-law ${h.reference_code}` : ''} ({h.distance_m} m)
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            {!siteDossier.nearby_coa_decisions || siteDossier.nearby_coa_decisions.length === 0 ? (
              <p className="record-desc">No Committee of Adjustment precedents recorded within 250 m.</p>
            ) : (
              <ul className="mini-list">
                {siteDossier.nearby_coa_decisions.slice(0, 5).map((coa) => (
                  <li key={coa.coa_id}>
                    <div className="wb-header-row">
                      <strong>
                        {coa.reference_num} · {coa.address || 'Nearby Parcel'}
                      </strong>
                      <span className={appStatusPillClass(coa.decision)}>{coa.decision || 'Recorded'}</span>
                    </div>
                    <span className="record-meta">
                      {coa.application_type || 'MV'} · {coa.hearing_date || 'Recent'} ({coa.distance_m} m away)
                    </span>
                    {coa.description && <p className="record-desc">{coa.description.slice(0, 180)}{coa.description.length > 180 ? '…' : ''}</p>}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="dossier-section" data-testid="site-civic-life-section">
            <div className="wb-header-row" style={{ marginBottom: 6 }}>
              <h3 style={{ margin: 0 }}>Civic Life &amp; Nearby Services</h3>
              {civicDossier?.matched && civicDossier.report_card && (
                <span className="pill pill-emerald">
                  {civicDossier.report_card.overall_score}/100 · {civicDossier.report_card.metrics.length}-Domain Score
                </span>
              )}
            </div>
            {civicDossierLoading && !civicDossier ? (
              <p className="record-desc">Loading nearby ER wait times, libraries, childcare, schools &amp; RentSafeTO…</p>
            ) : civicDossier?.matched && civicDossier.nearby ? (
              <>
                <div className="civic-life-grid">
                  <div className="civic-life-card">
                    <span className="civic-life-label">Nearest Hospital ER</span>
                    <strong>{civicDossier.nearby.nearest_er?.name || '—'}</strong>
                    <span className="record-meta">
                      {civicDossier.nearby.nearest_er
                        ? `${civicDossier.nearby.nearest_er.distance_km} km · ${
                            civicDossier.nearby.nearest_er.pia_mean_hrs != null
                              ? `${civicDossier.nearby.nearest_er.pia_mean_hrs} hrs doctor wait`
                              : 'Wait time pending'
                          }`
                        : 'Outside reporting radius'}
                    </span>
                    {civicDossier.nearby.nearest_er?.admit_mean_hrs != null && (
                      <span className="record-meta">
                        Admitted avg: {civicDossier.nearby.nearest_er.admit_mean_hrs} hrs
                      </span>
                    )}
                  </div>

                  <div className="civic-life-card">
                    <span className="civic-life-label">Nearest Library</span>
                    <strong>{civicDossier.nearby.nearest_library?.branch_name || '—'}</strong>
                    <span className="record-meta">
                      {civicDossier.nearby.nearest_library
                        ? `${civicDossier.nearby.nearest_library.distance_km} km · ${civicDossier.nearby.nearest_library.tier}`
                        : 'No branch data'}
                    </span>
                  </div>

                  <div className="civic-life-card">
                    <span className="civic-life-label">Childcare (1.5 km)</span>
                    <strong>
                      {civicDossier.nearby.childcare_1500m.centres_count} centres ·{' '}
                      {civicDossier.nearby.childcare_1500m.total_spaces.toLocaleString()} spaces
                    </strong>
                    <span className="record-meta">
                      {civicDossier.nearby.childcare_1500m.cwelcc_centres} in $10/day CWELCC (
                      {civicDossier.nearby.childcare_1500m.cwelcc_spaces.toLocaleString()} spaces)
                    </span>
                  </div>

                  <div className="civic-life-card">
                    <span className="civic-life-label">Schools (1.5 km)</span>
                    <strong>{civicDossier.nearby.schools_1500m.count} schools nearby</strong>
                    <span className="record-meta">
                      {Object.entries(civicDossier.nearby.schools_1500m.by_level)
                        .slice(0, 3)
                        .map(([lvl, cnt]) => `${cnt} ${lvl}`)
                        .join(' · ') || 'Public, Catholic & private directory'}
                    </span>
                  </div>

                  <div className="civic-life-card civic-life-card-wide">
                    <span className="civic-life-label">RentSafeTO Buildings (500 m)</span>
                    {civicDossier.nearby.rentsafe_500m.exact_building ? (
                      <>
                        <strong>
                          {civicDossier.nearby.rentsafe_500m.exact_building.site_address} ·{' '}
                          {civicDossier.nearby.rentsafe_500m.exact_building.current_score ?? '—'}%
                        </strong>
                        <span className="record-meta">
                          {civicDossier.nearby.rentsafe_500m.count} buildings within 500 m (avg{' '}
                          {civicDossier.nearby.rentsafe_500m.avg_score ?? '—'}%)
                        </span>
                      </>
                    ) : (
                      <>
                        <strong>
                          {civicDossier.nearby.rentsafe_500m.count} evaluated buildings
                          {civicDossier.nearby.rentsafe_500m.avg_score != null
                            ? ` · Avg ${civicDossier.nearby.rentsafe_500m.avg_score}%`
                            : ''}
                        </strong>
                        <span className="record-meta">
                          {civicDossier.nearby.rentsafe_500m.below_65_count} below 65% audit threshold
                        </span>
                      </>
                    )}
                  </div>
                </div>
                {civicDossier.report_card && (
                  <div className="civic-life-tags">
                    {civicDossier.report_card.strengths.slice(0, 2).map((s) => (
                      <span key={`s-${s}`} className="pill pill-emerald">↑ {s}</span>
                    ))}
                    {civicDossier.report_card.watch_areas.slice(0, 2).map((w) => (
                      <span key={`w-${w}`} className="pill pill-amber">! {w}</span>
                    ))}
                  </div>
                )}
                {onOpenInCivic && (
                  <div className="inline-actions" style={{ marginTop: 8 }}>
                    <button
                      type="button"
                      className="mini-btn active"
                      data-testid="dossier-open-civic-btn"
                      onClick={() =>
                        onOpenInCivic({
                          pillar: 'overview',
                          neighbourhood: civicDossier.location?.neighbourhood_name ?? null,
                          ward: civicDossier.location?.ward_number ?? null,
                        })
                      }
                    >
                      Analyze Area in ASTER Civic
                    </button>
                    <button
                      type="button"
                      className="mini-btn"
                      data-testid="dossier-open-report-card-btn"
                      onClick={() =>
                        onOpenInCivic({
                          pillar: 'overview',
                          neighbourhood: civicDossier.location?.neighbourhood_name ?? null,
                          ward: civicDossier.location?.ward_number ?? null,
                          openReportCard: true,
                        })
                      }
                    >
                      13-Domain Report Card
                    </button>
                  </div>
                )}
              </>
            ) : (
              <p className="record-desc">
                {civicDossier?.message || 'Select a Toronto site to view nearby hospitals, libraries, childcare, schools & RentSafeTO scores.'}
              </p>
            )}
          </section>

          <section className="dossier-section">
            <h3>Nearby Proposals (350 m)</h3>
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
            <h3>Building Permits (150 m)</h3>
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
            <h3>Road Closures (350 m)</h3>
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
            <h3>Civic Facilities (1 km)</h3>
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
              <h3>2024 Energy Benchmark</h3>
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
