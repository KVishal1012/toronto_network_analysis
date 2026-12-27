/**
 * Ward / Neighbourhood Civic Report Card Modal — 8-Domain Percentile Scorecard & Radar Chart.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { Award, Printer, X } from 'lucide-react';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { FUTURISTIC_COLORS, getTooltipStyle } from './chartFormat';
import type { AreaReportCardResponse, DashboardTheme } from './dashboardTypes';

interface ReportCardPanelProps {
  open: boolean;
  data: AreaReportCardResponse | null;
  loading: boolean;
  theme: DashboardTheme;
  onClose: () => void;
}

export function ReportCardPanel({ open, data, loading, theme, onClose }: ReportCardPanelProps) {
  if (!open) return null;
  const tooltipStyle = getTooltipStyle(theme);

  const radarData =
    data?.metrics
      .filter((m) => m.higher_is_better !== null)
      .map((m) => ({
        subject: m.label.split('(')[0].trim().slice(0, 18),
        score: m.percentile,
        baseline: 50,
      })) ?? [];

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="cd-modal-backdrop" role="dialog" aria-modal="true" onClick={onClose}>
      <div
        className="cd-modal cd-report-card-modal"
        data-testid="report-card-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cd-modal-header">
          <div>
            <h2>
              <Award size={18} style={{ verticalAlign: '-3px', marginRight: 7, color: FUTURISTIC_COLORS.cyan }} />
              {data ? `Civic Report Card — ${data.area_label}` : 'Loading Civic Report Card…'}
            </h2>
            {data && (
              <div style={{ fontSize: 12, color: 'var(--cd-text-subtle)', marginTop: 2 }}>
                Compared against all {data.total_areas}{' '}
                {data.level === 'neighbourhood' ? 'Toronto Neighbourhoods' : 'Toronto Wards'} · Area{' '}
                {data.area_km2} km²
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="cd-btn cd-btn-accent" onClick={handlePrint}>
              <Printer size={13} /> Print / PDF
            </button>
            <button type="button" className="cd-btn" onClick={onClose}>
              <X size={13} /> Close
            </button>
          </div>
        </div>

        <div className="cd-modal-body">
          {loading && !data ? (
            <div style={{ padding: 24, color: 'var(--cd-text-muted)' }}>
              Calculating cross-pillar ranks and percentiles…
            </div>
          ) : data ? (
            <div className="cd-rc-layout">
              <div className="cd-rc-top">
                <div className="cd-rc-score-box">
                  <div className="cd-rc-score-label">COMPOSITE CIVIC PERCENTILE</div>
                  <div className="cd-rc-score-num">{data.overall_score}<span>/100</span></div>
                  <p className="cd-rc-score-sub">
                    Average relative percentile across scored safety, mobility, housing, waste,
                    healthcare, and green-space metrics (higher = stronger relative performance).
                  </p>
                  {data.strengths.length > 0 && (
                    <div className="cd-rc-tags">
                      <span className="cd-rc-tag-head">Top Strengths:</span>
                      {data.strengths.map((s) => (
                        <span key={s} className="cd-badge low">{s}</span>
                      ))}
                    </div>
                  )}
                  {data.watch_areas.length > 0 && (
                    <div className="cd-rc-tags">
                      <span className="cd-rc-tag-head">Priority Watch:</span>
                      {data.watch_areas.map((w) => (
                        <span key={w} className="cd-badge medium">{w}</span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="cd-rc-radar">
                  <ResponsiveContainer width="100%" height={250}>
                    <RadarChart data={radarData} cx="50%" cy="50%" outerRadius="72%">
                      <PolarGrid stroke="var(--cd-border-strong)" />
                      <PolarAngleAxis
                        dataKey="subject"
                        tick={{ fill: 'var(--cd-text-muted)', fontSize: 10 }}
                      />
                      <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                      <Radar
                        name="Toronto Median (50th)"
                        dataKey="baseline"
                        stroke="#64748b"
                        strokeDasharray="4 4"
                        fill="transparent"
                      />
                      <Radar
                        name={data.area_label}
                        dataKey="score"
                        stroke={FUTURISTIC_COLORS.cyan}
                        strokeWidth={2.2}
                        fill={FUTURISTIC_COLORS.cyan}
                        fillOpacity={0.28}
                      />
                      <Tooltip {...tooltipStyle} />
                    </RadarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="cd-rc-grid">
                {data.metrics.map((m) => (
                  <div key={m.id} className="cd-rc-metric-card">
                    <div className="cd-rc-metric-head">
                      <span className="cd-rc-metric-label">{m.label}</span>
                      <span className="cd-rc-rank-pill">
                        #{m.rank} / {m.total_areas}
                      </span>
                    </div>
                    <div className="cd-rc-metric-val">{m.display_value}</div>
                    <div className="cd-rc-bar-track">
                      <div
                        className="cd-rc-bar-fill"
                        style={{ width: `${Math.max(6, m.percentile)}%` }}
                      />
                    </div>
                    <div className="cd-rc-metric-foot">
                      <span>Toronto Avg: {m.display_avg}</span>
                      <span>{m.note}</span>
                    </div>
                  </div>
                ))}
              </div>

              <div className="cd-ask-sources" style={{ marginTop: 8 }}>
                Sources: {data.sources.join(' · ')}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
