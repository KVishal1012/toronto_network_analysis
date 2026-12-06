/**
 * Persistent PostGIS Civic Projects & Watchlist Manager Modal.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import { worldApi } from '../api';
import type { CivicProject, CivicProjectItem } from '../types';

interface ProjectWatchlistModalProps {
  projects: CivicProject[];
  activeProjectId: string | null;
  wards: string[];
  onSelectProject: (projectId: string | null) => void;
  onCreateProject: (payload: { name: string; description: string; ward_focus: string | null }) => Promise<void>;
  onDeleteProject: (projectId: string) => Promise<void>;
  onDeleteItem: (projectId: string, itemId: string) => Promise<void>;
  onInspectItem: (item: CivicProjectItem) => void;
  onCopyProjectShareLink: (projectId: string) => void;
  onClose: () => void;
}

export function ProjectWatchlistModal({
  projects,
  activeProjectId,
  wards,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  onDeleteItem,
  onInspectItem,
  onCopyProjectShareLink,
  onClose,
}: ProjectWatchlistModalProps) {
  const [name, setName] = useState('');
  const [wardFocus, setWardFocus] = useState('');
  const [description, setDescription] = useState('');
  const [creating, setCreating] = useState(false);

  const selectedProject = projects.find((p) => p.project_id === activeProjectId) ?? projects[0] ?? null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    try {
      await onCreateProject({
        name: name.trim(),
        description: description.trim(),
        ward_focus: wardFocus || null,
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
            <h2>Civic Projects &amp; Watchlists</h2>
            <p>
              Organize sites, neighbourhoods, planning applications, and permits into shared PostGIS project folders.
            </p>
          </div>
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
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
                <input
                  type="text"
                  className="civic-input"
                  placeholder="Short goal or note (optional)"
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
                      <div className="record-meta">{proj.ward_focus || 'Citywide Toronto'}</div>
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
              {!selectedProject ? (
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
                        {selectedProject.ward_focus || 'Citywide Toronto'} · {selectedProject.item_count} saved item(s)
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
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
