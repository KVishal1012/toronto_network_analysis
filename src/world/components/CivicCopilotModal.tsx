/**
 * Grounded Natural-Language Civic Copilot Modal ("Ask Toronto Civic Twin").
 * Backed deterministically by PostGIS queries, Toronto Open Data, and GTFS-RT.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import { worldApi } from '../api';
import type { CivicCopilotRecord, CivicCopilotResponse } from '../types';

const STARTER_PROMPTS = [
  'Which neighbourhoods lead in construction value?',
  'Show under-review rezoning applications in Scarborough',
  'Compare 2200 Yonge St and 100 Queen St W',
  'Show active TTC service alerts and high-impact road closures',
  'Show major excavation building permits',
];

interface CivicCopilotModalProps {
  onApplyMapAction: (action: Record<string, unknown>) => void;
  onInspectRecord: (rec: CivicCopilotRecord) => void;
  onClose: () => void;
}

export function CivicCopilotModal({
  onApplyMapAction,
  onInspectRecord,
  onClose,
}: CivicCopilotModalProps) {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CivicCopilotResponse | null>(null);

  async function runQuestion(qText: string) {
    const clean = qText.trim();
    if (clean.length < 3) return;
    setQuestion(clean);
    setLoading(true);
    setError(null);
    try {
      const res = await worldApi.askCopilot(clean);
      setResult(res);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Unable to query Civic Copilot');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Ask Toronto Civic Twin</h2>
            <p>
              Plain-English queries backed 100% by live PostGIS parcels, permits, neighbourhoods &amp; real-time TTC.
            </p>
          </div>
          <button type="button" className="mini-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="nbhd-brief-body" style={{ padding: '14px 18px', gap: 12 }}>
          <form
            className="copilot-form-row"
            onSubmit={(e) => {
              e.preventDefault();
              void runQuestion(question);
            }}
          >
            <input
              type="search"
              className="civic-input"
              aria-label="Ask a Toronto civic question"
              placeholder="Ask about zoning, permits, neighbourhoods, comparisons, or live TTC…"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button
              type="submit"
              className="civic-btn-primary"
              style={{ width: 'auto', minWidth: 110 }}
              disabled={loading || question.trim().length < 3}
            >
              {loading ? 'Querying…' : 'Ask Twin'}
            </button>
          </form>

          <div className="copilot-chips-row">
            {STARTER_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="quickstart-pill"
                onClick={() => void runQuestion(prompt)}
              >
                {prompt}
              </button>
            ))}
          </div>

          {error && <div className="error-banner">{error}</div>}

          {result && (
            <div className="copilot-result-box" data-testid="copilot-result">
              <div className="wb-header-row">
                <span className="pill pill-blue">{result.intent.replace('_', ' ').toUpperCase()}</span>
                {result.map_action && (
                  <button
                    type="button"
                    className="mini-btn active"
                    onClick={() => {
                      onApplyMapAction(result.map_action!);
                      onClose();
                    }}
                  >
                    Apply to Map
                  </button>
                )}
              </div>

              <div className="site-verdict-box">
                <strong>Verified Civic Answer</strong>
                {result.answer_summary}
              </div>

              {result.citations.length > 0 && (
                <div className="copilot-citations-grid">
                  {result.citations.map((cit, i) => (
                    <div key={i} className="kpi-box">
                      <span className="kpi-label">{cit.label}</span>
                      <strong className="kpi-value" style={{ fontSize: 13.5 }}>
                        {cit.value}
                      </strong>
                      <span className="kpi-sub">{cit.source}</span>
                    </div>
                  ))}
                </div>
              )}

              {result.records.length > 0 && (
                <div className="project-items-list">
                  {result.records.map((rec, idx) => (
                    <div key={`${rec.kind}:${idx}`} className="project-card">
                      <div className="record-card-top">
                        <div>
                          <strong>{rec.label}</strong>
                          <div className="record-meta">{rec.subtitle}</div>
                        </div>
                        <button
                          type="button"
                          className="mini-btn active"
                          onClick={() => {
                            onInspectRecord(rec);
                            onClose();
                          }}
                        >
                          Inspect on Map
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {result.suggested_followups.length > 0 && (
                <div className="copilot-chips-row" style={{ marginTop: 4 }}>
                  {result.suggested_followups.map((f) => (
                    <button key={f} type="button" className="mini-btn" onClick={() => void runQuestion(f)}>
                      {f}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
