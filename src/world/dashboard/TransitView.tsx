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
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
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
};

export function TransitView({ data, theme }: TransitViewProps) {
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';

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
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} />)}
      </div>

      <ChartCard
        title="Monthly TTC Delay Minutes by Mode"
        subtitle="Subway, Bus & Streetcar cumulative delay minutes from official TTC Open Data logs."
        provenance={data.provenance.bus}
        theme={theme}
        csvRows={data.monthly_trend as unknown as Record<string, unknown>[]}
        csvFilename="ttc-monthly-delays.csv"
      >
        <div style={{ width: '100%', height: 290 }}>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={data.monthly_trend} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="period" tick={{ fill: tickFill, fontSize: 10.5 }} minTickGap={18} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Area type="monotone" dataKey="bus_min" stackId="1" name="Bus (min)" stroke="#0ea5e9" fill="#7dd3fc" fillOpacity={0.55} />
              <Area type="monotone" dataKey="streetcar_min" stackId="1" name="Streetcar (min)" stroke="#e11d48" fill="#fda4af" fillOpacity={0.65} />
              <Area type="monotone" dataKey="subway_min" stackId="1" name="Subway (min)" stroke="#2563eb" fill="#93c5fd" fillOpacity={0.7} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <div className="cd-grid-2">
        <ChartCard
          title="Top Delay Causes (Cumulative Minutes)"
          subtitle="Ranked Pareto view across official TTC incident code descriptions."
          provenance={data.provenance.subway}
          theme={theme}
          csvRows={data.top_causes as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.top_causes.slice(0, 10)} layout="vertical" margin={{ left: 10, right: 18 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis type="category" dataKey="cause" width={165} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip />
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
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis type="category" dataKey="route" width={135} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip />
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
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11.5 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top Bike Share Stations (Live Bikes)"
          subtitle="Real-time GBFS v1 feed — stations with the highest current bike supply."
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
