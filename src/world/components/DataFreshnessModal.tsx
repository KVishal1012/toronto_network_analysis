/**
 * Data Provenance & Freshness Modal — Official Toronto Open Data vs Synthetic Layers.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { DatasetFreshnessResponse } from '../types';

interface DataFreshnessModalProps {
  freshness: DatasetFreshnessResponse | null;
  onClose: () => void;
}

export function DataFreshnessModal({ freshness, onClose }: DataFreshnessModalProps) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Data Provenance &amp; Freshness Audit</h2>
            <p>
              Official City of Toronto &amp; Ontario Open Data sources clearly separated from deterministic simulation
              models.
            </p>
          </div>
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="nbhd-brief-body">
          {!freshness ? (
            <p className="record-desc">Loading dataset provenance from PostGIS…</p>
          ) : (
            <>
              <div className="site-verdict-box" style={{ marginBottom: 14 }}>
                <strong>Official Snapshot Summary (As of {freshness.summary_as_of})</strong>
                All 2D/3D civic layers below are loaded into local PostGIS 3.5 &amp; DuckDB from City of Toronto and
                Ontario Ministry of Energy open datasets. Run{' '}
                <code>python -m world_engine.ingest.refresh_open_data --check-ckan</code> to check upstream CKAN updates.
              </div>

              <h3 className="freshness-section-title">Official Municipal &amp; Provincial Datasets</h3>
              <div className="data-table-wrap" style={{ marginBottom: 16 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Dataset</th>
                      <th>Provider</th>
                      <th>Records</th>
                      <th>Data As Of</th>
                    </tr>
                  </thead>
                  <tbody>
                    {freshness.official_datasets.map((ds) => (
                      <tr key={ds.key} title={ds.notes}>
                        <td>
                          <strong>{ds.title}</strong>
                          <div className="freshness-subnote">{ds.notes}</div>
                        </td>
                        <td>{ds.provider}</td>
                        <td>{ds.record_count.toLocaleString()}</td>
                        <td>
                          <span className="pill pill-emerald">{ds.as_of || 'Verified'}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <h3 className="freshness-section-title">Simulated &amp; Demo Overlay Layers</h3>
              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Layer / Model</th>
                      <th>Source / Solver</th>
                      <th>Classification</th>
                    </tr>
                  </thead>
                  <tbody>
                    {freshness.synthetic_layers.map((ds) => (
                      <tr key={ds.key}>
                        <td>
                          <strong>{ds.title}</strong>
                          <div className="freshness-subnote">{ds.notes}</div>
                        </td>
                        <td>{ds.provider}</td>
                        <td>
                          <span className="pill pill-amber">SIMULATED / DEMO</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
