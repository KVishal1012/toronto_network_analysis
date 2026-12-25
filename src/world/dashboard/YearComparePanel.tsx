/**
 * Side-by-Side Year Comparison Panel — KPI Cards, Monthly Comparison Chart & Full Summary Table.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeftRight, X } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import type { DashboardPillar, DashboardTheme, YearCompareResponse } from './dashboardTypes';

type MonthlySeriesKey = 'roads' | 'transit' | 'waste' | 'infrastructure';

const MONTHLY_OPTIONS: Array<{ key: MonthlySeriesKey; label: string; short: string; unit: string }> = [
  { key: 'roads', label: 'Serious Collisions', short: 'Collisions', unit: 'collisions' },
  { key: 'transit', label: 'TTC Delay Minutes', short: 'Transit', unit: 'min' },
  { key: 'infrastructure', label: '311 Service Requests', short: '311 Requests', unit: 'requests' },
  { key: 'waste', label: 'Solid Waste 311 Requests', short: 'Waste 311', unit: 'requests' },
];

interface YearComparePanelProps {
  activePillar: DashboardPillar;
  data: YearCompareResponse | null;
  loading: boolean;
  theme: DashboardTheme;
  yearA: number;
  yearB: number;
  onSwapYears: () => void;
  onClose: () => void;
}

function formatMetricVal(val: number | null, unit: string): string {
  if (val == null) return '—';
  return `${val.toLocaleString()}${unit}`;
}

export function YearComparePanel({
  activePillar,
  data,
  loading,
  theme,
  yearA,
  yearB,
  onSwapYears,
  onClose,
}: YearComparePanelProps) {
  const defaultSeries: MonthlySeriesKey =
    activePillar === 'transit'
      ? 'transit'
      : activePillar === 'waste'
        ? 'waste'
        : activePillar === 'infrastructure'
          ? 'infrastructure'
          : 'roads';

  const [seriesKey, setSeriesKey] = useState<MonthlySeriesKey>(defaultSeries);

  useEffect(() => {
    if (
      activePillar === 'roads' ||
      activePillar === 'transit' ||
      activePillar === 'waste' ||
      activePillar === 'infrastructure'
    ) {
      setSeriesKey(activePillar);
    }
  }, [activePillar]);

  const orderedMetrics = useMemo(() => {
    if (!data?.metrics) return [];
    if (activePillar === 'overview' || activePillar === 'parks') {
      return data.metrics;
    }
    const matching = data.metrics.filter((m) => m.pillar === activePillar);
    const others = data.metrics.filter((m) => m.pillar !== activePillar);
    return [...matching, ...others];
  }, [data, activePillar]);

  const featuredMetrics = useMemo(() => {
    if (activePillar === 'overview' || activePillar === 'parks') {
      return orderedMetrics.filter((m) =>
        [
          'roads_ksi',
          'roads_fatal',
          'transit_delay_min',
          'infra_311_total',
          'waste_311',
          'hospitals_ems_ctas1',
          'hospitals_ambulance_calls',
          'hospitals_er_pia',
        ].includes(m.id)
      );
    }
    return orderedMetrics.filter((m) => m.pillar === activePillar);
  }, [orderedMetrics, activePillar]);

  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
  const activeSeriesInfo = MONTHLY_OPTIONS.find((o) => o.key === seriesKey) ?? MONTHLY_OPTIONS[0];
  const monthlyData = data?.monthly_series?.[seriesKey] ?? [];
  const hasMonthlyValues = monthlyData.some((p) => p.value_a != null || p.value_b != null);

  return (
    <section className="cd-compare-panel" data-testid="year-compare-panel">
      <div className="cd-compare-header">
        <div>
          <div className="cd-compare-title-row">
            <h2>
              Year Comparison: {yearA} vs {yearB}
            </h2>
            {data?.scope.label && <span className="cd-badge info">{data.scope.label}</span>}
          </div>
          <p className="cd-card-subtitle">
            Side-by-side comparison across Toronto and Ontario public records. Metrics only show years with published data.
          </p>
        </div>
        <div className="cd-card-actions">
          <button type="button" className="cd-btn cd-btn-sm" onClick={onSwapYears}>
            <ArrowLeftRight size={12} /> Swap {yearA} ⇄ {yearB}
          </button>
          <button type="button" className="cd-btn cd-btn-sm" onClick={onClose}>
            <X size={12} /> Close
          </button>
        </div>
      </div>

      {loading && !data ? (
        <div style={{ padding: 14, fontSize: 13, color: 'var(--cd-text-subtle)' }}>
          Loading {yearA} vs {yearB} comparison…
        </div>
      ) : (
        <>
          <div className="cd-compare-grid">
            {featuredMetrics.map((m) => {
              let pillClass = 'neutral';
              if (m.pct_change != null) {
                if (m.good_direction === 'down') pillClass = m.pct_change <= 0 ? 'good' : 'bad';
                else if (m.good_direction === 'up') pillClass = m.pct_change >= 0 ? 'good' : 'bad';
              }
              return (
                <div key={m.id} className="cd-compare-card">
                  <div className="cd-kpi-top">
                    <span className="cd-kpi-label">{m.label}</span>
                    {m.pct_change != null && (
                      <span className={`cd-delta-pill ${pillClass}`}>
                        {m.pct_change > 0 ? `+${m.pct_change}%` : `${m.pct_change}%`}
                      </span>
                    )}
                  </div>
                  <div className="cd-compare-pair">
                    <div>
                      <div className="cd-compare-yr-tag">{yearA}</div>
                      <div className="cd-compare-yr-val">{formatMetricVal(m.value_a, m.unit)}</div>
                    </div>
                    <div className="cd-compare-divider" />
                    <div>
                      <div className="cd-compare-yr-tag">{yearB}</div>
                      <div className="cd-compare-yr-val cd-muted">{formatMetricVal(m.value_b, m.unit)}</div>
                    </div>
                  </div>
                  <div className="cd-compare-foot">
                    {m.has_both && m.diff != null
                      ? `Change: ${m.diff > 0 ? `+${m.diff.toLocaleString()}` : m.diff.toLocaleString()}${m.unit}`
                      : `Published for ${m.value_a != null ? yearA : m.value_b != null ? yearB : 'other years'} only`}
                    {' · '}
                    {m.coverage_note}
                  </div>
                </div>
              );
            })}
          </div>

          <div className="cd-grid-2" style={{ marginTop: 12 }}>
            <ChartCard
              title={`Monthly Comparison: ${activeSeriesInfo.label} (${yearA} vs ${yearB})`}
              subtitle={`Month-by-month ${activeSeriesInfo.unit} side by side.`}
              theme={theme}
              csvRows={monthlyData as unknown as Record<string, unknown>[]}
              csvFilename={`compare-${seriesKey}-${yearA}-vs-${yearB}.csv`}
              headerRight={
                <div className="cd-seg-toggle" role="group" aria-label="Monthly comparison metric">
                  {MONTHLY_OPTIONS.map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      className={`cd-seg-btn${seriesKey === opt.key ? ' active' : ''}`}
                      onClick={() => setSeriesKey(opt.key)}
                    >
                      {opt.short}
                    </button>
                  ))}
                </div>
              }
            >
              {hasMonthlyValues ? (
                <div style={{ width: '100%', height: 250 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={monthlyData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                      <XAxis dataKey="month" tick={{ fill: tickFill, fontSize: 11 }} />
                      <YAxis tick={{ fill: tickFill, fontSize: 11 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="value_a" name={String(yearA)} fill="#2563eb" radius={[3, 3, 0, 0]} />
                      <Bar dataKey="value_b" name={String(yearB)} fill="#14b8a6" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div style={{ padding: 24, fontSize: 12.5, color: 'var(--cd-text-subtle)' }}>
                  No monthly data published for {activeSeriesInfo.label} in {yearA} or {yearB}.
                </div>
              )}
            </ChartCard>

            <ChartCard
              title={`All Metrics Comparison (${yearA} vs ${yearB})`}
              subtitle="Complete cross-city summary table across available records."
              showImageExport={false}
              csvRows={orderedMetrics as unknown as Record<string, unknown>[]}
              csvFilename={`toronto-compare-${yearA}-vs-${yearB}.csv`}
            >
              <div className="cd-table-wrap" style={{ maxHeight: 250 }}>
                <table className="cd-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th className="cd-num">{yearA}</th>
                      <th className="cd-num">{yearB}</th>
                      <th className="cd-num">Change</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orderedMetrics.map((m) => (
                      <tr key={m.id}>
                        <td style={{ fontWeight: 600 }}>{m.label}</td>
                        <td className="cd-num">{formatMetricVal(m.value_a, m.unit)}</td>
                        <td className="cd-num">{formatMetricVal(m.value_b, m.unit)}</td>
                        <td className="cd-num">
                          {m.has_both && m.diff != null ? (
                            <span>
                              {m.diff > 0 ? `+${m.diff.toLocaleString()}` : m.diff.toLocaleString()}
                              {m.unit}
                              {m.pct_change != null
                                ? ` (${m.pct_change > 0 ? `+${m.pct_change}%` : `${m.pct_change}%`})`
                                : ''}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          </div>
        </>
      )}
    </section>
  );
}
