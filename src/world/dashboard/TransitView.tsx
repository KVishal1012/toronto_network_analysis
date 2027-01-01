/**
 * Transit Pillar — TTC Multi-Mode Delays, Top Causes, Delayed Routes, Live Alerts & Bike Share GBFS.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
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
import { KpiCard } from './KpiCard';
import type { DashboardTheme, TransitResponse } from './dashboardTypes';

interface TransitViewProps {
  data: TransitResponse;
  theme: DashboardTheme;
}

const MODE_COLORS: Record<string, string> = {
  subway: FUTURISTIC_COLORS.cyan,
  bus: FUTURISTIC_COLORS.cobalt,
  streetcar: FUTURISTIC_COLORS.crimson,
  lrt: FUTURISTIC_COLORS.violet,
};

export function TransitView({ data, theme }: TransitViewProps) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const bsPie = [
    { name: 'Mechanical Bikes', value: data.bikeshare.summary.mechanical_available ?? Math.max(0, data.bikeshare.summary.bikes_available - data.bikeshare.summary.ebikes_available), color: FUTURISTIC_COLORS.emerald },
    { name: 'E-Bikes', value: data.bikeshare.summary.ebikes_available, color: FUTURISTIC_COLORS.cyan },
    { name: 'Open Docks', value: data.bikeshare.summary.docks_available, color: theme === 'dark' ? '#475569' : '#94a3b8' },
  ].filter((x) => x.value > 0);

  return (
    <>
      {data.scope.note && (
        <div className="cd-note-banner">ℹ️ {data.scope.note}</div>
      )}

      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="transit" />)}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('transit')} />

      <ChartCard
        title="Monthly TTC Delay Minutes by Mode"
        subtitle="Subway, bus, streetcar, and LRT delays from TTC public records."
        provenance={data.provenance.bus}
        theme={theme}
        csvRows={data.monthly_trend as unknown as Record<string, unknown>[]}
        csvFilename="ttc-monthly-delays.csv"
      >
        <div style={{ width: '100%', height: 290 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.monthly_trend} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
              <defs>
                <filter id="glow-ttc" x="-15%" y="-15%" width="130%" height="130%">
                  <feGaussianBlur stdDeviation="2.2" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
                <linearGradient id="grad-ttc-bus" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={FUTURISTIC_COLORS.cobalt} stopOpacity={0.48} />
                  <stop offset="95%" stopColor={FUTURISTIC_COLORS.cobalt} stopOpacity={0.04} />
                </linearGradient>
                <linearGradient id="grad-ttc-streetcar" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.55} />
                  <stop offset="95%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.06} />
                </linearGradient>
                <linearGradient id="grad-ttc-subway" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.62} />
                  <stop offset="95%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.08} />
                </linearGradient>
                <linearGradient id="grad-ttc-lrt" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={FUTURISTIC_COLORS.violet} stopOpacity={0.58} />
                  <stop offset="95%" stopColor={FUTURISTIC_COLORS.violet} stopOpacity={0.06} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={18} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} cursor={lineCursor} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {getBreakpointsForPillar('transit').map((bp, idx) => {
                const xVal = resolveBreakpointX(
                  bp,
                  data.monthly_trend.map((d) => d.period),
                  'ym'
                );
                if (xVal == null) return null;
                return (
                  <ReferenceLine
                    key={bp.id}
                    x={xVal}
                    stroke="rgba(192, 132, 252, 0.85)"
                    strokeDasharray="4 4"
                    label={{
                      value: bp.shortLabel,
                      position: 'insideTopRight',
                      dy: 2 + (idx % 2) * 14,
                      fill: '#c084fc',
                      fontSize: 9.5,
                    }}
                  />
                );
              })}
              <Area type="monotone" dataKey="bus_min" stackId="1" name="Bus (min)" stroke={FUTURISTIC_COLORS.cobalt} strokeWidth={2} fill="url(#grad-ttc-bus)" />
              <Area type="monotone" dataKey="streetcar_min" stackId="1" name="Streetcar (min)" stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2} fill="url(#grad-ttc-streetcar)" />
              <Area type="monotone" dataKey="subway_min" stackId="1" name="Subway (min)" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2.2} fill="url(#grad-ttc-subway)" filter={theme === 'dark' ? 'url(#glow-ttc)' : undefined} />
              <Area type="monotone" dataKey="lrt_min" stackId="1" name="LRT (min)" stroke={FUTURISTIC_COLORS.violet} strokeWidth={2} fill="url(#grad-ttc-lrt)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      {data.ridership_monthly && data.ridership_monthly.length > 0 && (
        <ChartCard
          title="TTC Monthly Ridership vs City Target"
          subtitle={
            data.ridership_latest?.weekday_rides
              ? `Latest average weekday ridership: ${data.ridership_latest.weekday_rides.toLocaleString()} rides/day (${data.ridership_latest.period || ''})`
              : "Monthly passenger boardings (millions) from Toronto's Dashboard Key Indicators."
          }
          provenance={data.provenance.subway}
          theme={theme}
          csvRows={data.ridership_monthly as unknown as Record<string, unknown>[]}
          csvFilename="ttc-monthly-ridership.csv"
        >
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.ridership_monthly} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
                <defs>
                  <linearGradient id="holo-ttc-rides" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.95} />
                    <stop offset="100%" stopColor="#1d4ed8" stopOpacity={0.48} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={16} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} unit="M" />
                <Tooltip {...tooltipStyle} cursor={barCursor} formatter={(v) => [`${Number(v ?? 0).toFixed(2)}M rides`, undefined]} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="rides_m" name="Monthly Ridership (M)" fill="url(#holo-ttc-rides)" radius={[6, 6, 0, 0]} />
                <Line type="monotone" dataKey="target_m" name="City Target (M)" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2.4} dot={false} activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      )}

      <div className="cd-grid-2">
        <ChartCard
          title="Top Delay Causes (Total Minutes)"
          subtitle="Most common reasons for TTC delays."
          provenance={data.provenance.subway}
          theme={theme}
          csvRows={data.top_causes as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.top_causes.slice(0, 10)} layout="vertical" margin={{ left: 10, right: 18 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="cause" width={165} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="delay_min" name="Delay min" radius={[0, 6, 6, 0]}>
                  {data.top_causes.slice(0, 10).map((c, idx) => (
                    <Cell key={idx} fill={MODE_COLORS[c.mode] || FUTURISTIC_COLORS.cyan} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Most Delayed Lines & Routes"
          subtitle="Cumulative delay minutes across subway lines, bus routes & streetcars."
          provenance={data.provenance.streetcar}
          theme={theme}
          csvRows={data.top_routes as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.top_routes.slice(0, 12)} layout="vertical" margin={{ left: 10, right: 18 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="route" width={135} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="delay_min" name="Delay min" radius={[0, 6, 6, 0]}>
                  {data.top_routes.slice(0, 12).map((r, idx) => (
                    <Cell key={idx} fill={MODE_COLORS[r.mode] || FUTURISTIC_COLORS.sky} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Live Bike Share Toronto Fleet"
          subtitle={`Status: ${data.bikeshare.source_status} · ${data.bikeshare.summary.stations_total} stations reporting`}
          theme={theme}
          csvRows={data.bikeshare.top_stations as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 240 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={bsPie} dataKey="value" nameKey="name" innerRadius={60} outerRadius={90} paddingAngle={3} stroke="none">
                  {bsPie.map((slice, i) => <Cell key={i} fill={slice.color} />)}
                </Pie>
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11.5 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top Bike Share Stations (Bikes Ready)"
          subtitle="Live station availability: stations with the most bikes right now."
          showImageExport={false}
          csvRows={data.bikeshare.top_stations as unknown as Record<string, unknown>[]}
        >
          <div className="cd-table-wrap" style={{ maxHeight: 240 }}>
            <table className="cd-table">
              <thead>
                <tr>
                  <th>Station</th>
                  <th className="cd-num">Bikes</th>
                  <th className="cd-num">E-Bikes</th>
                  <th className="cd-num">Docks</th>
                </tr>
              </thead>
              <tbody>
                {data.bikeshare.top_stations.map((s) => (
                  <tr key={s.station_id}>
                    <td>{s.name}</td>
                    <td className="cd-num">{s.bikes_available}</td>
                    <td className="cd-num">{s.ebikes_available}</td>
                    <td className="cd-num">{s.docks_available}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>
    </>
  );
}
