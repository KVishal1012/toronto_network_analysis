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
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { formatCompactNumber, getTooltipStyle } from './chartFormat';
import { KpiCard } from './KpiCard';
import type { DashboardTheme, TransitResponse } from './dashboardTypes';

interface TransitViewProps {
  data: TransitResponse;
  theme: DashboardTheme;
}

const MODE_COLORS: Record<string, string> = {
  subway: '#2563eb',
  bus: '#0ea5e9',
  streetcar: '#e11d48',
  lrt: '#9333ea',
};

export function TransitView({ data, theme }: TransitViewProps) {
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
  const tooltipStyle = getTooltipStyle(theme);

  const bsPie = [
    { name: 'Mechanical Bikes', value: data.bikeshare.summary.mechanical_available ?? Math.max(0, data.bikeshare.summary.bikes_available - data.bikeshare.summary.ebikes_available), color: '#10b981' },
    { name: 'E-Bikes', value: data.bikeshare.summary.ebikes_available, color: '#3b82f6' },
    { name: 'Open Docks', value: data.bikeshare.summary.docks_available, color: '#94a3b8' },
  ].filter((x) => x.value > 0);

  return (
    <>
      {data.scope.note && (
        <div className="cd-note-banner">ℹ️ {data.scope.note}</div>
      )}

      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="transit" />)}
      </div>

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
                <linearGradient id="grad-ttc-bus" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.45} />
                  <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0.05} />
                </linearGradient>
                <linearGradient id="grad-ttc-streetcar" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#e11d48" stopOpacity={0.5} />
                  <stop offset="95%" stopColor="#e11d48" stopOpacity={0.08} />
                </linearGradient>
                <linearGradient id="grad-ttc-subway" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#2563eb" stopOpacity={0.55} />
                  <stop offset="95%" stopColor="#2563eb" stopOpacity={0.08} />
                </linearGradient>
                <linearGradient id="grad-ttc-lrt" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#9333ea" stopOpacity={0.55} />
                  <stop offset="95%" stopColor="#9333ea" stopOpacity={0.08} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="period" tick={{ fill: tickFill, fontSize: 10.5 }} minTickGap={18} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area type="monotone" dataKey="bus_min" stackId="1" name="Bus (min)" stroke="#0ea5e9" strokeWidth={1.8} fill="url(#grad-ttc-bus)" />
              <Area type="monotone" dataKey="streetcar_min" stackId="1" name="Streetcar (min)" stroke="#e11d48" strokeWidth={1.8} fill="url(#grad-ttc-streetcar)" />
              <Area type="monotone" dataKey="subway_min" stackId="1" name="Subway (min)" stroke="#2563eb" strokeWidth={1.8} fill="url(#grad-ttc-subway)" />
              <Area type="monotone" dataKey="lrt_min" stackId="1" name="LRT (min)" stroke="#9333ea" strokeWidth={1.8} fill="url(#grad-ttc-lrt)" />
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
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="period" tick={{ fill: tickFill, fontSize: 10.5 }} minTickGap={16} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} unit="M" />
                <Tooltip {...tooltipStyle} formatter={(v) => [`${Number(v ?? 0).toFixed(2)}M rides`, undefined]} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="rides_m" name="Monthly Ridership (M)" fill="#2563eb" radius={[5, 5, 0, 0]} />
                <Line type="monotone" dataKey="target_m" name="City Target (M)" stroke="#f59e0b" strokeWidth={2} dot={false} />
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
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="cause" width={165} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="delay_min" name="Delay min" radius={[0, 4, 4, 0]}>
                  {data.top_causes.slice(0, 10).map((c, idx) => (
                    <Cell key={idx} fill={MODE_COLORS[c.mode] || '#2563eb'} />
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
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="route" width={135} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="delay_min" name="Delay min" radius={[0, 4, 4, 0]}>
                  {data.top_routes.slice(0, 12).map((r, idx) => (
                    <Cell key={idx} fill={MODE_COLORS[r.mode] || '#0ea5e9'} />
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
                <Pie data={bsPie} dataKey="value" nameKey="name" innerRadius={58} outerRadius={88} paddingAngle={2}>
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
          subtitle="Live station availability — stations with the most bikes right now."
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
