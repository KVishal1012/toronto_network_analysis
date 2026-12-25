/**
 * Official Dataset Sources, SHA-256 Provenance & Scheduled Sync History Modal.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { dashboardApi } from './dashboardApi';
import type { DatasetReceipt, SyncStatusResponse } from './dashboardTypes';

interface ProvenanceModalProps {
  open: boolean;
  datasets: DatasetReceipt[];
  onClose: () => void;
}

export function ProvenanceModal({ open, datasets, onClose }: ProvenanceModalProps) {
  const [tab, setTab] = useState<'datasets' | 'sync'>('datasets');
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null);
  const [syncLoading, setSyncLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    const ctrl = new AbortController();
    setSyncLoading(true);
    dashboardApi
      .getSyncStatus(ctrl.signal)
      .then((res) => setSyncStatus(res))
      .catch(() => undefined)
      .finally(() => {
        if (!ctrl.signal.aborted) setSyncLoading(false);
      });
    return () => ctrl.abort();
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="cd-modal-backdrop"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Official Data Sources and Sync History"
    >
      <div className="cd-modal" onClick={(e) => e.stopPropagation()}>
        <div className="cd-modal-header">
          <div>
            <h2>Official Data Sources &amp; Scheduled Sync ({datasets.length} datasets)</h2>
            <div style={{ fontSize: 12, color: 'var(--cd-text-subtle)', marginTop: 2 }}>
              Every chart and KPI traces back directly to an official municipal or provincial portal with SHA-256 receipts.
            </div>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div className="cd-seg-toggle" role="tablist" aria-label="Provenance view tabs">
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'datasets'}
                className={`cd-seg-btn${tab === 'datasets' ? ' active' : ''}`}
                onClick={() => setTab('datasets')}
              >
                Official Datasets ({datasets.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'sync'}
                className={`cd-seg-btn${tab === 'sync' ? ' active' : ''}`}
                onClick={() => setTab('sync')}
              >
                Scheduled Sync History
              </button>
            </div>
            <button type="button" className="cd-btn cd-btn-sm" onClick={onClose} aria-label="Close modal">
              <X size={14} /> Close
            </button>
          </div>
        </div>
        <div className="cd-modal-body">
          {tab === 'datasets' ? (
            <div className="cd-table-wrap" style={{ maxHeight: '64vh' }}>
              <table className="cd-table">
                <thead>
                  <tr>
                    <th>Dataset</th>
                    <th>Provider</th>
                    <th>License</th>
                    <th>CRS</th>
                    <th>Synced (UTC)</th>
                    <th>SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.map((d) => (
                    <tr key={d.dataset_id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{d.title}</div>
                        <div style={{ fontSize: 11, color: 'var(--cd-text-subtle)' }}>
                          {d.dataset_id}
                          {d.quality_notes ? ` · ${d.quality_notes}` : ''}
                        </div>
                      </td>
                      <td>{d.provider}</td>
                      <td>{d.license}</td>
                      <td>{d.source_crs}</td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        {d.retrieved_at ? d.retrieved_at.slice(0, 19).replace('T', ' ') : '—'}
                      </td>
                      <td style={{ fontFamily: 'monospace', fontSize: 11 }}>{d.sha256_prefix || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div>
              {syncStatus && (
                <div className="cd-note-banner" style={{ marginBottom: 12 }}>
                  Verified receipts: <strong>{syncStatus.verified_sha256_count}</strong> /{' '}
                  {syncStatus.total_datasets} datasets · Latest sync:{' '}
                  {syncStatus.latest_retrieved_at
                    ? syncStatus.latest_retrieved_at.slice(0, 19).replace('T', ' ')
                    : '—'}{' '}
                  UTC · Automated schedule: Daily 08:00 UTC (GitHub Actions &amp; Render Cron)
                </div>
              )}
              {syncLoading && !syncStatus ? (
                <div style={{ padding: 16, fontSize: 13, color: 'var(--cd-text-subtle)' }}>
                  Loading scheduled sync runs…
                </div>
              ) : (
                <div className="cd-table-wrap" style={{ maxHeight: '58vh' }}>
                  <table className="cd-table">
                    <thead>
                      <tr>
                        <th>Run ID</th>
                        <th>Mode</th>
                        <th>Status</th>
                        <th>Started (UTC)</th>
                        <th>Finished (UTC)</th>
                        <th>Datasets Updated</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(syncStatus?.runs ?? []).map((r) => (
                        <tr key={r.run_id}>
                          <td style={{ fontFamily: 'monospace', fontSize: 11.5 }}>{r.run_id}</td>
                          <td>{r.mode}</td>
                          <td>
                            <span className={`cd-badge ${r.status === 'completed' ? 'low' : 'medium'}`}>
                              {r.status}
                            </span>
                          </td>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            {r.started_at ? r.started_at.slice(0, 19).replace('T', ' ') : '—'}
                          </td>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            {r.finished_at ? r.finished_at.slice(0, 19).replace('T', ' ') : '—'}
                          </td>
                          <td>{r.datasets_updated.join(', ') || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
