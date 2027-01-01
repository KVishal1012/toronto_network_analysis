/**
 * Side-by-Side Year Comparison Panel — Pillar-Scoped KPI Cards, Monthly Comparison Chart & Summary Table.
 * Overview shows cross-city metrics across all domains; specific tabs (Roads, Transit, Waste,
 * Infrastructure, Hospitals) show strictly metrics and monthly charts for that active tab.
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
import { getBreakpointsForYearSpan } from './civicBreakpoints';
import { ContinuityNotesStrip } from './ContinuityNotesStrip';
import {
  formatCompactNumber,
  FUTURISTIC_COLORS,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getTooltipStyle,
} from './chartFormat';
import type {
  DashboardPillar,
  DashboardTheme,
  YearCompareMonthlyPoint,
  YearCompareResponse,
} from './dashboardTypes';

type MonthlySeriesKey = keyof YearCompareResponse['monthly_series'];

interface SeriesOption {
  key: MonthlySeriesKey;
  label: string;
  short: string;
  unit: string;
}

const SERIES_BY_PILLAR: Record<DashboardPillar, SeriesOption[]> = {
  overview: [
    { key: 'roads', label: 'Serious Collisions', short: 'Collisions', unit: 'collisions' },
    { key: 'transit', label: 'TTC Delay Minutes', short: 'Transit', unit: 'min' },
    { key: 'infrastructure', label: '311 Service Requests', short: '311 Requests', unit: 'requests' },
    { key: 'waste', label: 'Solid Waste 311 Requests', short: 'Waste 311', unit: 'requests' },
  ],
  map: [
    { key: 'roads', label: 'Serious Collisions', short: 'Collisions', unit: 'collisions' },
    { key: 'transit', label: 'TTC Delay Minutes', short: 'Transit', unit: 'min' },
    { key: 'infrastructure', label: '311 Service Requests', short: '311 Requests', unit: 'requests' },
    { key: 'waste', label: 'Solid Waste 311 Requests', short: 'Waste 311', unit: 'requests' },
  ],
  roads: [
    { key: 'roads', label: 'Serious & Fatal Collisions', short: 'All Serious', unit: 'collisions' },
    { key: 'roads_fatal', label: 'Fatal Collisions', short: 'Fatal', unit: 'collisions' },
    { key: 'roads_ped', label: 'Pedestrians Involved', short: 'Pedestrians', unit: 'collisions' },
    { key: 'roads_cyc', label: 'Cyclists Involved', short: 'Cyclists', unit: 'collisions' },
  ],
  transit: [
    { key: 'transit', label: 'All TTC Delay Minutes', short: 'All TTC', unit: 'min' },
    { key: 'transit_subway', label: 'Subway Delay Minutes', short: 'Subway', unit: 'min' },
    { key: 'transit_bus', label: 'Bus Delay Minutes', short: 'Bus', unit: 'min' },
    { key: 'transit_streetcar', label: 'Streetcar Delay Minutes', short: 'Streetcar', unit: 'min' },
    { key: 'transit_ridership', label: 'TTC Monthly Ridership', short: 'Ridership', unit: ' rides' },
  ],
  waste: [
    { key: 'waste', label: 'Solid Waste 311 Requests', short: 'Waste 311', unit: 'requests' },
  ],
  infrastructure: [
    { key: 'infrastructure', label: 'Total 311 Requests', short: 'Total 311', unit: 'requests' },
    { key: 'infrastructure_open', label: 'Open 311 Requests', short: 'Open 311', unit: 'requests' },
  ],
  hospitals: [
    { key: 'hospitals_er', label: 'Avg ER Doctor Wait Time', short: 'ER Doctor Wait', unit: 'hrs' },
  ],
  parks: [],
  safety: [
    { key: 'safety', label: 'Major Crime Indicators', short: 'Major Crime', unit: 'incidents' },
  ],
  housing: [
    { key: 'housing_homeless', label: 'Actively Homeless', short: 'Actively Homeless', unit: 'people' },
    { key: 'housing_moved', label: 'Moved to Housing', short: 'Moved to Housing', unit: 'people' },
  ],
  climate: [
    { key: 'climate_precip', label: 'Monthly Precipitation', short: 'Precipitation', unit: 'mm' },
    { key: 'climate_temp', label: 'Monthly Mean Temperature', short: 'Mean Temp', unit: '°C' },
  ],
  renters: [],
  finances: [],
  education: [],
  governance: [],
};

const PILLAR_HEADING_PREFIX: Record<DashboardPillar, string> = {
  overview: 'Year Comparison',
  map: 'Civic Map Year Comparison',
  roads: 'Roads Year Comparison',
  transit: 'Transit Year Comparison',
  safety: 'Public Safety Year Comparison',
  housing: 'Housing & Shelter Year Comparison',
  climate: 'Climate Year Comparison',
  renters: 'Renters & Main Street Year Comparison',
  finances: 'City Finances Year Comparison',
  education: 'Childcare & Libraries Year Comparison',
  governance: 'Governance Year Comparison',
  waste: 'Waste Year Comparison',
  infrastructure: 'Infrastructure Year Comparison',
  hospitals: 'Hospitals & Paramedics Year Comparison',
  parks: 'Parks & Green Space Year Comparison',
};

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
  const seriesOptions = SERIES_BY_PILLAR[activePillar];
  const [seriesKey, setSeriesKey] = useState<MonthlySeriesKey>(
    seriesOptions[0]?.key ?? 'roads'
  );

  // Reset selected sub-series whenever the user switches top pillar tabs
  useEffect(() => {
    const opts = SERIES_BY_PILLAR[activePillar];
    setSeriesKey(opts[0]?.key ?? 'roads');
  }, [activePillar]);

  // Metrics strictly scoped to active tab (or all pillars on Overview)
  const scopedMetrics = useMemo(() => {
    if (!data?.metrics) return [];
    if (activePillar === 'overview') return data.metrics;
    return data.metrics.filter((m) => m.pillar === activePillar);
  }, [data, activePillar]);

  const featuredMetrics = useMemo(() => {
    if (activePillar !== 'overview') return scopedMetrics;
    return scopedMetrics.filter((m) =>
      [
        'roads_ksi',
        'roads_fatal',
        'transit_delay_min',
        'infra_311_total',
        'waste_311',
        'hospitals_ems_ctas1',
        'hospitals_ambulance_calls',
        'hospitals_er_pia',
        'climate_heat_days',
        'finances_gross_b',
      ].includes(m.id)
    );
  }, [scopedMetrics, activePillar]);

  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const activeSeriesInfo = seriesOptions.find((o) => o.key === seriesKey) ?? seriesOptions[0];
  const monthlyData: YearCompareMonthlyPoint[] = activeSeriesInfo
    ? (data?.monthly_series?.[activeSeriesInfo.key] ?? [])
    : [];
  const hasMonthlyValues = monthlyData.some((p) => p.value_a != null || p.value_b != null);
  const spanBreakpoints = useMemo(
    () => getBreakpointsForYearSpan(activePillar, yearA, yearB),
    [activePillar, yearA, yearB]
  );

  return (
    <section className="cd-compare-panel" data-testid="year-compare-panel">
      <div className="cd-compare-header">
        <div>
          <div className="cd-compare-title-row">
            <h2>
              {PILLAR_HEADING_PREFIX[activePillar]}: {yearA} vs {yearB}
            </h2>
            {data?.scope.label && <span className="cd-badge info">{data.scope.label}</span>}
          </div>
          <p className="cd-card-subtitle">
            {activePillar === 'overview'
              ? 'Side-by-side comparison across Toronto and Ontario public records. Metrics only show years with published data.'
              : activePillar === 'parks'
                ? 'Parks and street trees are tracked as current city inventories rather than annual time series.'
                : `Side-by-side ${PILLAR_HEADING_PREFIX[activePillar].replace(' Year Comparison', '').toLowerCase()} comparison for years with published records.`}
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

      {activePillar !== 'parks' && spanBreakpoints.length > 0 && (
        <ContinuityNotesStrip
          breakpoints={spanBreakpoints}
          title={`Data Continuity Notice (${Math.min(yearA, yearB)}–${Math.max(yearA, yearB)})`}
          compact
          defaultExpanded
          testId="year-compare-continuity"
        />
      )}

      {activePillar === 'parks' ? (
        <div className="cd-note-banner">
          Parks, green space coverage, and street trees come from current municipal asset inventories without year-over-year snapshots. Switch to Overview, Roads, Transit, Waste, Infrastructure, or Hospitals to compare {yearA} vs {yearB}.
        </div>
      ) : loading && !data ? (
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

          <div className={activeSeriesInfo ? 'cd-grid-2' : ''} style={{ marginTop: 12 }}>
            {activeSeriesInfo && (
              <ChartCard
                title={`Monthly Comparison: ${activeSeriesInfo.label} (${yearA} vs ${yearB})`}
                subtitle={`Month-by-month ${activeSeriesInfo.unit} side by side.`}
                theme={theme}
                csvRows={monthlyData as unknown as Record<string, unknown>[]}
                csvFilename={`compare-${activeSeriesInfo.key}-${yearA}-vs-${yearB}.csv`}
                headerRight={
                  seriesOptions.length > 1 ? (
                    <div className="cd-seg-toggle" role="group" aria-label="Monthly comparison metric">
                      {seriesOptions.map((opt) => (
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
                  ) : undefined
                }
              >
                {hasMonthlyValues ? (
                  <div style={{ width: '100%', height: 250 }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={monthlyData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                        <defs>
                          <linearGradient id="holo-cmp-a" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.96} />
                            <stop offset="100%" stopColor="#1d4ed8" stopOpacity={0.5} />
                          </linearGradient>
                          <linearGradient id="holo-cmp-b" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={FUTURISTIC_COLORS.violet} stopOpacity={0.96} />
                            <stop offset="100%" stopColor="#6366f1" stopOpacity={0.5} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                        <XAxis dataKey="month" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                        <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                        <Tooltip {...tooltipStyle} cursor={barCursor} />
                        <Legend wrapperStyle={{ fontSize: 11 }} />
                        <Bar dataKey="value_a" name={String(yearA)} fill="url(#holo-cmp-a)" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="value_b" name={String(yearB)} fill="url(#holo-cmp-b)" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <div style={{ padding: 24, fontSize: 12.5, color: 'var(--cd-text-subtle)' }}>
                    No monthly data published for {activeSeriesInfo.label} in {yearA} or {yearB}.
                  </div>
                )}
              </ChartCard>
            )}

            <ChartCard
              title={
                activePillar === 'overview'
                  ? `All Metrics Comparison (${yearA} vs ${yearB})`
                  : `${PILLAR_HEADING_PREFIX[activePillar]} Summary (${yearA} vs ${yearB})`
              }
              subtitle={
                activePillar === 'overview'
                  ? 'Complete cross-city summary table across available records.'
                  : 'Summary comparison for this category.'
              }
              showImageExport={false}
              csvRows={scopedMetrics as unknown as Record<string, unknown>[]}
              csvFilename={`toronto-compare-${activePillar}-${yearA}-vs-${yearB}.csv`}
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
                    {scopedMetrics.map((m) => (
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
