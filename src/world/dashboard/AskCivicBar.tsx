/**
 * Grounded Civic Q&A Command Bar ("Ask ASTER Civic")
 * Queries verified City of Toronto & Ontario Health Postgres records — zero hallucinated numbers.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { ArrowRight, Loader2, ShieldCheck, Sparkles, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { dashboardApi } from './dashboardApi';
import type { AskCivicNavigation, AskCivicResponse, DashboardPillar } from './dashboardTypes';

interface AskCivicBarProps {
  activePillar: DashboardPillar;
  selectedJurisdiction?: string;
  cityName?: string;
  selectedWard: number | null;
  selectedNeighbourhood: string | null;
  selectedYear: number | null;
  onNavigate: (nav: AskCivicNavigation) => void;
}

const PILLAR_PROMPTS: Record<DashboardPillar, string[]> = {
  overview: [
    'Which hospital has the shortest ER wait time?',
    'Which ward had the biggest drop in collisions from 2023 to 2024?',
    'Compare Ward 10 vs Ward 14',
    'Which ward has the most parkland?',
  ],
  map: [
    'Which hospital has the shortest ER wait time?',
    'Which apartment buildings scored below 65%?',
    'How many licensed childcare spaces are in Ward 10?',
    'Compare Ward 10 vs Ward 14',
  ],
  roads: [
    'Which ward had the biggest drop in collisions from 2023 to 2024?',
    'Which ward has the longest cycling network?',
    'Which ward had the most collisions in 2025?',
    'What are the busiest traffic corridors?',
  ],
  transit: [
    'What are the top TTC delay causes?',
    'Compare 2025 vs 2024 transit delays',
    'How many live TTC vehicles are running right now?',
    'Compare 2024 vs 2023 transit delays',
  ],
  waste: [
    'Which ward has the most public litter bins?',
    'Which ward had the biggest drop in waste 311 requests from 2024 to 2025?',
    'Compare Ward 10 vs Ward 13',
    'Which ward has the most parkland?',
  ],
  infrastructure: [
    'Which ward has the most 311 requests?',
    "What is Toronto's 10-year capital budget?",
    'Which ward had the most watermain breaks?',
    'Compare 2025 vs 2024 311 requests',
  ],
  hospitals: [
    'Which hospital has the shortest ER wait time?',
    'Which hospital has the longest admitted ER stay?',
    'How is Sunnybrook doing on ER wait times?',
    'Which ward has the most health facilities?',
  ],
  parks: [
    'Which ward has the most parkland?',
    'Which ward has the most street trees?',
    'Which neighbourhood has the most green space?',
    'Compare Ward 4 vs Ward 20',
  ],
  safety: [
    'Summarize Public Safety trends citywide',
    'Which ward had the most crime incidents in 2025?',
    'Which neighbourhood had the fewest crime incidents?',
    'Compare Ward 10 vs Ward 14',
  ],
  housing: [
    'Summarize Toronto shelter flow and housing pipeline',
    'Which ward has the most affordable housing?',
    'Compare 2025 vs 2024 actively homeless',
    'Compare Ward 10 vs Ward 13',
  ],
  climate: [
    'Summarize climate extremes and air quality',
    'What is the live air quality in Toronto?',
    'Compare Toronto vs Vancouver and Calgary climate',
    'How many extreme heat and storm days occurred in 2025?',
  ],
  renters: [
    'Summarize RentSafeTO, short-term rentals, and DineSafe',
    'Which apartment buildings scored below 65%?',
    'How many short-term rentals are active in Ward 10?',
    'What is Toronto’s DineSafe pass rate?',
  ],
  finances: [
    'Summarize Toronto operating budget',
    "What is Toronto's 10-year capital budget?",
    'How much is Toronto gross operating spending in 2026?',
    'Summarize City Council voting and lobbyist activity',
  ],
  education: [
    'Summarize Toronto childcare, schools, and libraries',
    'How many licensed childcare spaces are in Ward 10?',
    'What is CWELCC enrollment across Toronto childcare centres?',
    'Which ward has the most parkland?',
  ],
  governance: [
    'Summarize City Council voting and lobbyist activity',
    'What are the top lobbied subjects in Toronto?',
    'Which ward has the most 311 requests?',
    'Compare Ward 10 vs Ward 14',
  ],
};

export function AskCivicBar({
  activePillar,
  selectedJurisdiction,
  cityName = 'Toronto',
  selectedWard,
  selectedNeighbourhood,
  selectedYear,
  onNavigate,
}: AskCivicBarProps) {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AskCivicResponse | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== '/' || e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      e.preventDefault();
      inputRef.current?.focus();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const submitQuestion = async (rawQ: string) => {
    const trimmed = rawQ.trim();
    if (!trimmed) return;
    setQuery(trimmed);
    setError(null);
    setLoading(true);
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const resp = await dashboardApi.askCivic(
        trimmed,
        {
          jurisdiction: selectedJurisdiction,
          pillar: activePillar,
          ward: selectedWard,
          neighbourhood: selectedNeighbourhood,
          year: selectedYear,
        },
        ctrl.signal
      );
      if (!ctrl.signal.aborted) {
        setResult(resp);
      }
    } catch (err) {
      const e = err as { name?: string; message?: string };
      if (e?.name !== 'AbortError') {
        setError(e?.message || 'Unable to query official civic records right now.');
      }
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  };

  const handleClear = () => {
    abortRef.current?.abort();
    setQuery('');
    setResult(null);
    setError(null);
  };

  const isTorontoCity = !selectedJurisdiction || selectedJurisdiction === 'ca-on-toronto';
  const gtaPrompts = [
    `What is ${cityName}'s ER wait time?`,
    `What is the average 2BR rent in ${cityName}?`,
    `Which ward in ${cityName} has the most parkland?`,
    `How long is ${cityName}'s cycling network?`,
  ];
  const prompts = isTorontoCity ? (PILLAR_PROMPTS[activePillar] ?? PILLAR_PROMPTS.overview) : gtaPrompts;

  return (
    <section className="cd-ask-wrap" data-testid="ask-civic-bar" aria-label="Ask ASTER Civic">
      <form
        className="cd-ask-form"
        onSubmit={(e) => {
          e.preventDefault();
          submitQuestion(query);
        }}
      >
        <div className="cd-ask-icon" aria-hidden="true">
          <Sparkles size={16} />
        </div>
        <input
          ref={inputRef}
          type="text"
          className="cd-ask-input"
          aria-label="Ask ASTER Civic a question"
          placeholder={
            isTorontoCity
              ? 'Ask verified Toronto data (e.g., "Compare Ward 10 vs Ward 14" or "Shortest ER wait time?") (press /)'
              : `Ask verified ${cityName} data (e.g., "ER wait time?", "Average 2BR rent?", or "Most parkland?") (press /)`
          }
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {(query || result || error) && (
          <button
            type="button"
            className="cd-ask-clear"
            aria-label="Clear civic query"
            onClick={handleClear}
          >
            <X size={14} />
          </button>
        )}
        <button
          type="submit"
          className="cd-ask-submit"
          data-testid="ask-civic-submit"
          disabled={loading || !query.trim()}
        >
          {loading ? <Loader2 size={14} className="cd-spin-icon" /> : null}
          {loading ? 'Querying…' : 'Ask'}
        </button>
      </form>

      <div className="cd-ask-prompts" aria-label="Example civic questions">
        <span className="cd-ask-prompts-label">Try:</span>
        {prompts.map((p) => (
          <button
            key={p}
            type="button"
            className="cd-ask-pill"
            onClick={() => submitQuestion(p)}
          >
            {p}
          </button>
        ))}
      </div>

      {error && <div className="cd-error-banner">{error}</div>}

      {result && (
        <div className="cd-ask-answer" data-testid="ask-civic-answer">
          <span className="cd-hud-corner-tl" aria-hidden="true" />
          <span className="cd-hud-corner-tr" aria-hidden="true" />

          <div className="cd-ask-answer-top">
            <div>
              <div className="cd-ask-verified-badge">
                <ShieldCheck size={12} /> Verified from Official Postgres Data
              </div>
              <h3 className="cd-ask-headline">{result.headline}</h3>
            </div>
            <div className="cd-ask-answer-actions">
              {result.navigate && (
                <button
                  type="button"
                  className="cd-ask-jump-btn"
                  data-testid="ask-civic-jump-btn"
                  onClick={() => {
                    if (result.navigate) onNavigate(result.navigate);
                  }}
                >
                  {result.navigate.label} <ArrowRight size={13} />
                </button>
              )}
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                aria-label="Close answer card"
                onClick={() => setResult(null)}
              >
                <X size={12} />
              </button>
            </div>
          </div>

          <p className="cd-ask-body">{result.answer}</p>

          {result.highlights.length > 0 && (
            <div className="cd-ask-highlights">
              {result.highlights.map((h) => (
                <div key={`${h.label}-${h.value}`} className="cd-ask-stat">
                  <span className="cd-ask-stat-label">{h.label}</span>
                  <strong className="cd-ask-stat-value">{h.value}</strong>
                  <span className="cd-ask-stat-detail">{h.detail}</span>
                </div>
              ))}
            </div>
          )}

          {result.table && result.table.rows.length > 0 && (
            <div className="cd-table-wrap cd-ask-table-wrap">
              <table className="cd-table">
                <thead>
                  <tr>
                    {result.table.columns.map((col) => (
                      <th key={col}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.table.rows.map((row, idx) => (
                    <tr key={idx}>
                      {row.map((cell, ci) => (
                        <td key={ci} className={ci > 0 ? 'cd-num' : undefined}>
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="cd-ask-footer">
            <span className="cd-ask-sources">
              Sources: {result.sources.join(' · ')}
            </span>
            {result.follow_ups.length > 0 && (
              <div className="cd-ask-followups">
                {result.follow_ups.map((f) => (
                  <button
                    key={f}
                    type="button"
                    className="cd-ask-pill"
                    onClick={() => submitQuestion(f)}
                  >
                    {f}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
