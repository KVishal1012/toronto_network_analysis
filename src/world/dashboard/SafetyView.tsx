/**
 * Public Safety Pillar — Toronto Police Service Major Crime Indicators (2016–present).
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { getBreakpointsForPillar, resolveBreakpointX } from './civicBreakpoints';
import { ContinuityNotesStrip } from './ContinuityNotesStrip';
import {
  formatCompactNumber,
  FUTURISTIC_COLORS,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getLineCursor,
  getTooltipStyle,
} from './chartFormat';

const CATEGORY_COLORS = [
  FUTURISTIC_COLORS.rose,
  FUTURISTIC_COLORS.amber,
  FUTURISTIC_COLORS.cyan,
  FUTURISTIC_COLORS.indigo,
  FUTURISTIC_COLORS.emerald,
  FUTURISTIC_COLORS.violet,
];
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, SafetyResponse } from './dashboardTypes';

interface SafetyViewProps {
  data: SafetyResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
}

export function SafetyView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
}: SafetyViewProps) {
  const [search, setSearch] = useState('');
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const singleYear =
    data.scope.year_from != null &&
    data.scope.year_to != null &&
    data.scope.year_from === data.scope.year_to
      ? data.scope.year_from
      : null;
  const useMonthly = Boolean(
    singleYear && !selectedWard && !selectedNeighbourhood && data.monthly_trend.length > 0
  );

  const trendSeries = useMemo(
    () =>
      (useMonthly ? data.monthly_trend : data.annual_trend).map((r) => ({
        periodLabel: 'month' in r ? r.month : String(r.year),
        assault: r.assault,
        auto_theft: r.auto_theft,
        break_enter: r.break_enter,
        robbery: r.robbery,
        total: r.total,
      })),
    [useMonthly, data.monthly_trend, data.annual_trend]
  );

  const wardValues = useMemo(() => {
    const out: Record<number, number> = {};
    for (const w of data.by_ward) out[w.ward_number] = w.incident_count;
    return out;
  }, [data.by_ward]);

  const nbhdValues = useMemo(() => {
    const out: Record<string, number> = {};
    for (const n of data.by_neighbourhood) out[n.neighbourhood_name] = n.incident_count;
    return out;
  }, [data.by_neighbourhood]);

  const filteredTable = useMemo(() => {
    const q = search.trim().toLowerCase();
    const rows = data.by_neighbourhood;
    return q
      ? rows.filter((r) => r.neighbourhood_name.toLowerCase().includes(q))
      : rows;
  }, [data.by_neighbourhood, search]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="safety" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('safety')} />

      <div className="cd-grid-2">
        <ChartCard
          title={
            useMonthly
              ? `Major Crime Indicators in ${singleYear} (Monthly)`
              : 'Major Crime Indicators by Year (2016–Present)'
          }
          subtitle="Assault, auto theft, break and enter, and robbery trends from Toronto Police Service records."
          provenance={data.provenance.mci}
          theme={theme}
          csvRows={trendSeries as unknown as Record<string, unknown>[]}
          csvFilename="toronto-tps-major-crime-trend.csv"
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trendSeries} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="grad-saf-assault" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.04} />
                  </linearGradient>
                  <linearGradient id="grad-saf-auto" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.04} />
                  </linearGradient>
                  <linearGradient id="grad-saf-be" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.5} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.04} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="periodLabel" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {!useMonthly &&
                  getBreakpointsForPillar('safety').map((bp, idx) => {
                    const xVal = resolveBreakpointX(
                      bp,
                      trendSeries.map((d) => d.periodLabel),
                      'year_str'
                    );
                    if (xVal == null) return null;
                    return (
                      <ReferenceLine
                        key={bp.id}
                        x={xVal}
                        stroke="rgba(251, 191, 36, 0.72)"
                        strokeDasharray="4 4"
                        label={{
                          value: bp.shortLabel,
                          position: 'insideTopRight',
                          dy: 2 + (idx % 2) * 14,
                          fill: '#fbbf24',
                          fontSize: 9.5,
                        }}
                      />
                    );
                  })}
                <Area type="monotone" dataKey="assault" stackId="1" name="Assault" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2.2} fill="url(#grad-saf-assault)" />
                <Area type="monotone" dataKey="auto_theft" stackId="1" name="Auto Theft" stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2.2} fill="url(#grad-saf-auto)" />
                <Area type="monotone" dataKey="break_enter" stackId="1" name="Break & Enter" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2.2} fill="url(#grad-saf-be)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Crime Categories & Premises Breakdown"
          subtitle="Distribution across the 5 official indicator categories."
          provenance={data.provenance.mci}
          theme={theme}
          csvRows={data.by_category as unknown as Record<string, unknown>[]}
          csvFilename="toronto-safety-categories.csv"
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.by_category}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="48%"
                  innerRadius={64}
                  outerRadius={96}
                  paddingAngle={2.5}
                  stroke="none"
                >
                  {data.by_category.map((entry, idx) => (
                    <Cell key={entry.name} fill={CATEGORY_COLORS[idx % CATEGORY_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Public Safety Map"
          subtitle="Reported Major Crime Indicators across Toronto's 25 wards & 158 neighbourhoods."
          provenance={data.provenance.mci}
          showImageExport={false}
          headerRight={
            <div className="cd-seg-toggle">
              <button
                type="button"
                className={`cd-seg-btn${geoLevel === 'ward' ? ' active' : ''}`}
                onClick={() => onGeoLevelChange('ward')}
              >
                25 Wards
              </button>
              <button
                type="button"
                className={`cd-seg-btn${geoLevel === 'neighbourhood' ? ' active' : ''}`}
                onClick={() => onGeoLevelChange('neighbourhood')}
              >
                158 Neighbourhoods
              </button>
            </div>
          }
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            neighbourhoodsGeoJson={meta.neighbourhoods_geojson}
            geoLevel={geoLevel}
            metricValues={wardValues}
            neighbourhoodMetricValues={nbhdValues}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            metricLabel="Major Crime Incidents"
            colorRamp={['#fef3c7', '#f59e0b', '#b45309']}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Location Types (Citywide)"
          subtitle="Reported incidents grouped by premises classification."
          provenance={data.provenance.mci}
          theme={theme}
          csvRows={data.by_premises as unknown as Record<string, unknown>[]}
          csvFilename="toronto-safety-premises.csv"
        >
          <div style={{ width: '100%', height: 345 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_premises} layout="vertical" margin={{ top: 6, right: 20, left: 10, bottom: 4 }}>
                <defs>
                  <linearGradient id="grad-saf-prem" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.78} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.96} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={115} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="value" name="Incidents" fill="url(#grad-saf-prem)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Neighbourhood Safety Breakdown (158 Neighbourhoods)"
        subtitle="Click any neighbourhood row to filter the entire dashboard."
        showImageExport={false}
        csvRows={filteredTable as unknown as Record<string, unknown>[]}
        csvFilename="toronto-safety-neighbourhoods.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search neighbourhood…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Neighbourhood</th>
                <th className="cd-num">Total Major Crime</th>
                <th className="cd-num">Assault</th>
                <th className="cd-num">Auto Theft</th>
                <th className="cd-num">Break &amp; Enter</th>
              </tr>
            </thead>
            <tbody>
              {filteredTable.slice(0, 60).map((r) => (
                <tr
                  key={r.neighbourhood_name}
                  className={`clickable${selectedNeighbourhood === r.neighbourhood_name ? ' selected' : ''}`}
                  onClick={() => onSelectNeighbourhood(r.neighbourhood_name)}
                >
                  <td>{r.neighbourhood_name}</td>
                  <td className="cd-num">{r.incident_count.toLocaleString()}</td>
                  <td className="cd-num">{r.assault.toLocaleString()}</td>
                  <td className="cd-num">{r.auto_theft.toLocaleString()}</td>
                  <td className="cd-num">{r.break_enter.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
