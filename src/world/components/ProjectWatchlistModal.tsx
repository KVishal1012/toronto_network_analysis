/**
 * Persistent PostGIS Civic Projects, Team/Private Scoping & Weekly Change Digest Modal.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useState } from 'react';
import { worldApi } from '../api';
import { describeAppType, formatCurrencyCAD } from '../humanize';
import type {
  CivicChangeDigestResponse,
  CivicProject,
  CivicProjectItem,
  ProjectChangeDigestResponse,
  WorkspaceUser,
} from '../types';

interface ProjectWatchlistModalProps {
  projects: CivicProject[];
  activeProjectId: string | null;
  currentUser: WorkspaceUser | null;
  wards: string[];
  onSelectProject: (projectId: string | null) => void;
  onCreateProject: (payload: {
    name: string;
    description: string;
    ward_focus: string | null;
    visibility: 'team' | 'org' | 'private';
    alert_frequency?: 'none' | 'weekly' | 'daily';
  }) => Promise<void>;
  onDeleteProject: (projectId: string) => Promise<void>;
  onDeleteItem: (projectId: string, itemId: string) => Promise<void>;
  onInspectItem: (item: CivicProjectItem) => void;
  onInspectCoords: (lon: number, lat: number, label: string) => void;
  onCopyProjectShareLink: (projectId: string) => void;
  onOpenAuth: () => void;
  onClose: () => void;
}

export function ProjectWatchlistModal({
  projects,
  activeProjectId,
  currentUser,
  wards,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  onDeleteItem,
  onInspectItem,
  onInspectCoords,
  onCopyProjectShareLink,
  onOpenAuth,
  onClose,
}: ProjectWatchlistModalProps) {
  const [name, setName] = useState('');
  const [wardFocus, setWardFocus] = useState('');
  const [description, setDescription] = useState('');
  const [visibility, setVisibility] = useState<'team' | 'org' | 'private'>('team');
  const [alertFreq, setAlertFreq] = useState<'none' | 'weekly'>('none');
  const [creating, setCreating] = useState(false);

  const [detailTab, setDetailTab] = useState<'items' | 'project_digest' | 'city_digest'>('items');
  const [projectDigest, setProjectDigest] = useState<ProjectChangeDigestResponse | null>(null);
  const [cityDigest, setCityDigest] = useState<CivicChangeDigestResponse | null>(null);
  const [digestLoading, setDigestLoading] = useState(false);

  const selectedProject = projects.find((p) => p.project_id === activeProjectId) ?? projects[0] ?? null;

  useEffect(() => {
    if (detailTab === 'project_digest' && selectedProject) {
      setDigestLoading(true);
      worldApi
        .getProjectDigest(selectedProject.project_id)
        .then(setProjectDigest)
        .catch(() => setProjectDigest(null))
        .finally(() => setDigestLoading(false));
    } else if (detailTab === 'city_digest') {
      setDigestLoading(true);
      worldApi
        .getCivicDigest(30)
        .then(setCityDigest)
        .catch(() => setCityDigest(null))
        .finally(() => setDigestLoading(false));
    }
  }, [detailTab, selectedProject?.project_id]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    try {
      await onCreateProject({
        name: name.trim(),
        description: description.trim(),
        ward_focus: wardFocus || null,
        visibility: currentUser ? visibility : 'team',
        alert_frequency: currentUser ? alertFreq : 'none',
      });
      setName('');
      setDescription('');
      setWardFocus('');
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Civic Projects, Watchlists &amp; Weekly Change Digest</h2>
            <p>
              Organize sites into Team or Private PostGIS folders and track new filings &amp; construction permits.
            </p>
          </div>
          <div className="inline-actions">
            <button type="button" className="mini-btn" onClick={onOpenAuth}>
              {currentUser ? `${currentUser.display_name}` : 'Sign In for Private'}
            </button>
            <button type="button" className="mini-btn" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        <div className="nbhd-brief-body">
          <div className="project-modal-grid">
            <div className="project-sidebar">
              <form className="project-create-form" onSubmit={(e) => void handleSubmit(e)}>
                <strong>Create Project Folder</strong>
                <input
                  type="text"
                  className="civic-input"
                  placeholder="Project name (e.g. Eglinton LRT Sites)"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
                <select
                  className="civic-select"
                  value={wardFocus}
                  onChange={(e) => setWardFocus(e.target.value)}
                  aria-label="Ward focus"
                >
                  <option value="">Citywide Toronto</option>
                  {wards.map((w) => (
                    <option key={w} value={w}>
                      {w}
                    </option>
                  ))}
                </select>
                <div className="filter-grid-2">
                  <select
                    className="civic-select"
                    aria-label="Project visibility"
                    value={currentUser ? visibility : 'team'}
                    onChange={(e) => setVisibility(e.target.value as 'team' | 'org' | 'private')}
                  >
                    <option value="team">Public / Showcase</option>
                    <option value="org" disabled={!currentUser}>
                      {currentUser ? 'Firm / Org Only' : 'Org Only (Sign In)'}
                    </option>
                    <option value="private" disabled={!currentUser}>
                      {currentUser ? 'Private (Only Me)' : 'Private (Sign In)'}
                    </option>
                  </select>
                  <select
                    className="civic-select"
                    aria-label="Email digest alerts"
                    value={currentUser ? alertFreq : 'none'}
                    onChange={(e) => setAlertFreq(e.target.value as 'none' | 'weekly')}
                  >
                    <option value="none">No Email Alerts</option>
                    <option value="weekly" disabled={!currentUser}>
                      {currentUser ? 'Weekly Email Digest' : 'Alerts (Sign In)'}
                    </option>
                  </select>
                </div>
                <input
                  type="text"
                  className="civic-input"
                  placeholder="Short goal (optional)"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
                <button type="submit" className="civic-btn-primary" disabled={creating || !name.trim()}>
                  {creating ? 'Creating…' : '+ Create Project'}
                </button>
              </form>

              <div className="project-list-col">
                {projects.length === 0 ? (
                  <p className="record-desc">No project folders yet. Create one above to start pinning sites.</p>
                ) : (
                  projects.map((proj) => (
                    <button
                      key={proj.project_id}
                      type="button"
                      className={
                        selectedProject?.project_id === proj.project_id ? 'record-card selected' : 'record-card'
                      }
                      onClick={() => onSelectProject(proj.project_id)}
                    >
                      <div className="record-card-top">
                        <span className="record-title">{proj.name}</span>
                        <span className="pill pill-blue">{proj.item_count}</span>
                      </div>
                      <div className="record-meta">
                        <span>{proj.ward_focus || 'Citywide Toronto'}</span>
                        <span> · {(proj.visibility || 'team').toUpperCase()}</span>
                      </div>
                      {proj.recent_activity &&
                        (proj.recent_activity.recent_apps_nearby > 0 ||
                          proj.recent_activity.active_permits_nearby > 0) && (
                          <div className="record-meta" style={{ color: '#0369a1', fontWeight: 600 }}>
                            {proj.recent_activity.recent_apps_nearby} active filings ·{' '}
                            {proj.recent_activity.active_permits_nearby} permits nearby
                          </div>
                        )}
                    </button>
                  ))
                )}
              </div>
            </div>

            <div className="project-detail-pane">
              <div className="segmented-group subtab-seg-3 full-width-seg" style={{ marginBottom: 12 }}>
                <button
                  type="button"
                  className={detailTab === 'items' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setDetailTab('items')}
                >
                  Pinned Items ({selectedProject?.item_count ?? 0})
                </button>
                <button
                  type="button"
                  className={detailTab === 'project_digest' ? 'seg-btn active' : 'seg-btn'}
                  disabled={!selectedProject}
                  onClick={() => setDetailTab('project_digest')}
                >
                  Project Change Digest
                </button>
                <button
                  type="button"
                  className={detailTab === 'city_digest' ? 'seg-btn active' : 'seg-btn'}
                  onClick={() => setDetailTab('city_digest')}
                >
                  Citywide Weekly Feed
                </button>
              </div>

              {detailTab === 'city_digest' && (
                <div>
                  {digestLoading || !cityDigest ? (
                    <p className="record-desc">Loading Toronto 30-day civic change feed…</p>
                  ) : (
                    <>
                      <div className="nbhd-kpi-strip" style={{ padding: 0, borderBottom: 'none', marginBottom: 12 }}>
                        <div className="kpi-box">
                          <span className="kpi-label">Latest AIC Filings</span>
                          <strong className="kpi-value">{cityDigest.apps_count.toLocaleString()}</strong>
                          <span className="kpi-sub">
                            {cityDigest.apps_window.from} → {cityDigest.apps_window.to}
                          </span>
                        </div>
                        <div className="kpi-box">
                          <span className="kpi-label">Latest Permits</span>
                          <strong className="kpi-value">{cityDigest.permits_count.toLocaleString()}</strong>
                          <span className="kpi-sub">${cityDigest.permits_est_cost_m.toLocaleString()}M value</span>
                        </div>
                        <div className="kpi-box">
                          <span className="kpi-label">Housing Added</span>
                          <strong className="kpi-value">+{cityDigest.permits_units_created.toLocaleString()}</strong>
                          <span className="kpi-sub">New dwelling units</span>
                        </div>
                        <div className="kpi-box">
                          <span className="kpi-label">High Closures</span>
                          <strong className="kpi-value">{cityDigest.high_impact_roads_count}</strong>
                          <span className="kpi-sub">Active citywide</span>
                        </div>
                      </div>
                      <strong style={{ fontSize: 13 }}>Major Recent Permits</strong>
                      <div className="project-items-list">
                        {cityDigest.top_permits.slice(0, 5).map((p) => (
                          <div key={p.permit_num} className="project-card">
                            <div className="record-card-top">
                              <strong>{p.address || p.permit_num}</strong>
                              <span className="pill pill-emerald">{formatCurrencyCAD(p.est_const_cost)}</span>
                            </div>
                            <div className="record-meta">
                              {p.permit_type} · Issued {p.issued_date || 'Recent'}
                            </div>
                            {p.lon !== undefined && p.lat !== undefined && (
                              <button
                                type="button"
                                className="mini-btn"
                                style={{ alignSelf: 'flex-start' }}
                                onClick={() => {
                                  onInspectCoords(p.lon!, p.lat!, p.address || p.permit_num);
                                  onClose();
                                }}
                              >
                                Inspect on Map
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}

              {detailTab === 'project_digest' && selectedProject && (
                <div>
                  {digestLoading || !projectDigest ? (
                    <p className="record-desc">Computing nearby applications &amp; permits around pinned items…</p>
                  ) : (
                    <>
                      <div className="site-verdict-box" style={{ marginBottom: 10 }}>
                        <strong>Watchlist Activity Around &ldquo;{projectDigest.project_name}&rdquo;</strong>
                        Found <strong>{projectDigest.apps_count}</strong> planning filings (within 350 m) and{' '}
                        <strong>{projectDigest.permits_count}</strong> active building permits (within 150 m) near
                        saved sites.
                      </div>
                      <div className="project-items-list">
                        {projectDigest.nearby_recent_applications.map((a) => (
                          <div key={a.application_num} className="project-card">
                            <div className="record-card-top">
                              <strong>{a.address || a.application_num}</strong>
                              <span className="pill pill-blue">{a.status || 'Filing'}</span>
                            </div>
                            <div className="record-meta">
                              {describeAppType(a.application_type)} · {a.distance_m} m from {a.near_item} ·{' '}
                              {a.date_submitted || 'Recorded'}
                            </div>
                          </div>
                        ))}
                        {projectDigest.nearby_recent_permits.map((p) => (
                          <div key={p.permit_num} className="project-card">
                            <div className="record-card-top">
                              <strong>{p.address || p.permit_num}</strong>
                              <span className="pill pill-amber">{formatCurrencyCAD(p.est_const_cost)}</span>
                            </div>
                            <div className="record-meta">
                              {p.permit_type} · {p.distance_m} m from {p.near_item} · Issued {p.issued_date || 'Active'}
                            </div>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}

              {detailTab === 'items' &&
                (!selectedProject ? (
                  <div className="project-empty-state">
                    <strong>Select or create a project</strong>
                    <p className="record-desc">
                      Use &ldquo;Save to Project&rdquo; inside any Site Dossier or Neighbourhood Brief to pin locations
                      with notes and export clean stakeholder briefs.
                    </p>
                  </div>
                ) : (
                  <>
                    <div className="wb-header-row" style={{ marginBottom: 10 }}>
                      <div>
                        <h3 style={{ margin: 0, fontSize: 16 }}>{selectedProject.name}</h3>
                        <span className="record-meta">
                          {selectedProject.ward_focus || 'Citywide Toronto'} · {selectedProject.item_count} saved
                          item(s) · {(selectedProject.visibility || 'team').toUpperCase()}
                        </span>
                      </div>
                      <div className="inline-actions">
                        <button
                          type="button"
                          className="mini-btn"
                          onClick={() => onCopyProjectShareLink(selectedProject.project_id)}
                        >
                          Share Link
                        </button>
                        <a
                          className="mini-btn"
                          style={{ textDecoration: 'none' }}
                          href={worldApi.getProjectBriefUrl(selectedProject.project_id)}
                          download={`civic-project-${selectedProject.project_id}.md`}
                        >
                          Export Brief (.MD)
                        </a>
                        <button
                          type="button"
                          className="mini-btn"
                          onClick={() => void onDeleteProject(selectedProject.project_id)}
                        >
                          Delete Project
                        </button>
                      </div>
                    </div>
                    {selectedProject.description && <p className="record-desc">{selectedProject.description}</p>}

                    {selectedProject.items.length === 0 ? (
                      <div className="project-empty-state" style={{ marginTop: 12 }}>
                        <p className="record-desc">
                          This project is empty. Open any site on the map and click <strong>+ Save to Project</strong> to
                          pin it here.
                        </p>
                      </div>
                    ) : (
                      <div className="project-items-list">
                        {selectedProject.items.map((item) => (
                          <div key={item.item_id} className="project-card">
                            <div className="record-card-top">
                              <div>
                                <strong>{item.label}</strong>
                                <div className="record-meta">
                                  {item.subtitle || `${item.lat.toFixed(5)}, ${item.lon.toFixed(5)}`}
                                </div>
                              </div>
                              <span className="pill pill-slate">{item.item_type.toUpperCase()}</span>
                            </div>
                            {item.notes && <p className="record-desc">{item.notes}</p>}
                            <div className="inline-actions">
                              <button
                                type="button"
                                className="mini-btn active"
                                onClick={() => {
                                  onInspectItem(item);
                                  onClose();
                                }}
                              >
                                Fly to Map / Inspect
                              </button>
                              <button
                                type="button"
                                className="mini-btn"
                                onClick={() => void onDeleteItem(selectedProject.project_id, item.item_id)}
                              >
                                Remove
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </>
                ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
