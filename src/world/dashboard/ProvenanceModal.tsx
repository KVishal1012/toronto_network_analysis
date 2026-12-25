/**
 * Official Dataset Sources & SHA-256 Provenance Modal.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { X } from 'lucide-react';
import type { DatasetReceipt } from './dashboardTypes';

interface ProvenanceModalProps {
  open: boolean;
  datasets: DatasetReceipt[];
  onClose: () => void;
}

export function ProvenanceModal({ open, datasets, onClose }: ProvenanceModalProps) {
  if (!open) return null;

  return (
    <div className="cd-modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Official Data Sources and Receipts">
      <div className="cd-modal" onClick={(e) => e.stopPropagation()}>
        <div className="cd-modal-header">
          <div>
            <h2>Official Data Sources &amp; SHA-256 Provenance ({datasets.length} datasets)</h2>
            <div style={{ fontSize: 12, color: 'var(--cd-text-subtle)', marginTop: 2 }}>
              Every chart and KPI traces back directly to an official municipal or provincial portal. Zero synthetic estimates.
            </div>
          </div>
          <button type="button" className="cd-btn cd-btn-sm" onClick={onClose} aria-label="Close modal">
            <X size={14} /> Close
          </button>
        </div>
        <div className="cd-modal-body">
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
        </div>
      </div>
    </div>
  );
}
