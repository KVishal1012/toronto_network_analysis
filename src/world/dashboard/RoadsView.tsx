/**
 * Roads Pillar — Vision Zero KSI Collisions, Vulnerable Road Users, ASE Cameras & Live Closures.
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
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { formatCompactNumber, getTooltipStyle } from './chartFormat';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, RoadsResponse } from './dashboardTypes';

interface RoadsViewProps {
  data: RoadsResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
}

export function RoadsView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
}: RoadsViewProps) {
  const [search, setSearch] = useState('');
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
  const tooltipStyle = getTooltipStyle(theme);
  const singleYear =
    data.scope.year_from != null &&
    data.scope.year_to != null &&
    data.scope.year_from === data.scope.year_to
      ? data.scope.year_from
      : null;
  const useMonthly = Boolean(singleYear && data.monthly_trend && data.monthly_trend.length > 0);
  const seriesData = useMemo(
    () =>
      (useMonthly ? (data.monthly_trend ?? []) : data.annual_trend).map((row) => ({
        periodLabel: 'month' in row ? row.month : String(row.year),
        fatal: row.fatal,
        non_fatal: row.non_fatal,
        pedestrian: row.pedestrian,
        cyclist: row.cyclist,
        automobile: row.automobile,
        motorcycle: row.motorcycle,
      })),
    [useMonthly, data.monthly_trend, data.annual_trend]
  );
  const xKey = 'periodLabel';

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.by_ward) rec[w.ward_number] = w.ksi_count;
    return rec;
  }, [data.by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.ksi_count;
    return rec;
  }, [data.by_neighbourhood]);

  const filteredClosures = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q
      ? data.closures_table.filter(
          (c) => c.name.toLowerCase().includes(q) || c.road_class.toLowerCase().includes(q) || c.impact.toLowerCase().includes(q)
        )
      : data.closures_table;
  }, [data.closures_table, search]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="roads" />)}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={singleYear ? `Serious & Fatal Collisions in ${singleYear} (Monthly)` : 'Serious & Fatal Collisions by Year'}
          subtitle={singleYear ? `Monthly breakdown of serious injury and fatal collisions across Toronto in ${singleYear}.` : 'Annual serious injury and fatal collisions across Toronto.'}
          provenance={data.provenance.ksi}
          theme={theme}
          csvRows={seriesData as unknown as Record<string, unknown>[]}
          csvFilename={singleYear ? `toronto-ksi-${singleYear}-monthly.csv` : 'toronto-ksi-annual-trend.csv'}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={seriesData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="grad-roads-nonfatal" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.05} />
                  </linearGradient>
                  <linearGradient id="grad-roads-fatal" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#dc2626" stopOpacity={0.65} />
                    <stop offset="95%" stopColor="#dc2626" stopOpacity={0.12} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey={xKey} tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="non_fatal" stackId="1" name="Non-Fatal Injury" stroke="#3b82f6" strokeWidth={2} fill="url(#grad-roads-nonfatal)" />
                <Area type="monotone" dataKey="fatal" stackId="1" name="Fatal" stroke="#dc2626" strokeWidth={2} fill="url(#grad-roads-fatal)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title={singleYear ? `Road Users Involved in ${singleYear} (Monthly)` : 'Collisions by Road User Involved'}
          subtitle={singleYear ? `Monthly collisions involving pedestrians, cyclists, or motorcycles in ${singleYear}.` : 'Annual count involving pedestrians, cyclists, motorcycles, or automobiles.'}
          provenance={data.provenance.ksi}
          theme={theme}
          csvRows={seriesData as unknown as Record<string, unknown>[]}
          csvFilename={singleYear ? `toronto-ksi-road-users-${singleYear}-monthly.csv` : 'toronto-ksi-road-users.csv'}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={seriesData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey={xKey} tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="pedestrian" stackId="u" name="Pedestrian" fill="#e11d48" />
                <Bar dataKey="cyclist" stackId="u" name="Cyclist" fill="#0ea5e9" />
                <Bar dataKey="motorcycle" stackId="u" name="Motorcycle" fill="#f59e0b" radius={[5, 5, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Collisions & Speed Cameras Map"
          subtitle="Shaded by serious collision counts with live closures and speed camera sites."
          provenance={data.provenance.ase}
          theme={theme}
          showImageExport={false}
          headerRight={
            <div className="cd-seg-toggle">
              <button type="button" className={`cd-seg-btn${geoLevel === 'ward' ? ' active' : ''}`} onClick={() => onGeoLevelChange('ward')}>25 Wards</button>
              <button type="button" className={`cd-seg-btn${geoLevel === 'neighbourhood' ? ' active' : ''}`} onClick={() => onGeoLevelChange('neighbourhood')}>158 Neighbourhoods</button>
            </div>
          }
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            neighbourhoodsGeoJson={meta.neighbourhoods_geojson}
            geoLevel={geoLevel}
            metricValues={wardMetricValues}
            neighbourhoodMetricValues={nbhdMetricValues}
            metricLabel="Serious Collisions"
            colorRamp={['#fee2e2', '#ef4444', '#7f1d1d']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Current Road Closures by Impact"
          subtitle="Live City of Toronto road closures and construction feed."
          theme={theme}
          csvRows={data.restrictions_by_severity as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 180 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.restrictions_by_severity} layout="vertical" margin={{ left: 20, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={90} tick={{ fill: tickFill, fontSize: 11 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="value" fill="#ea580c" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div style={{ width: '100%', height: 160, marginTop: 8 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.restrictions_by_road_class} layout="vertical" margin={{ left: 20, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={110} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="value" fill="#2563eb" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Serious Collisions & Speed Cameras by Ward"
        subtitle="Click any ward bar to filter."
        provenance={data.provenance.ksi}
        theme={theme}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 270 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}
              margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
            >
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar
                dataKey="ksi_count"
                name="Serious Collisions"
                radius={[5, 5, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? '#f59e0b' : '#ef4444'} />
                ))}
              </Bar>
              <Bar dataKey="ase_cameras" name="Speed Cameras" fill="#0ea5e9" radius={[5, 5, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      {(data.cycling_summary || data.traffic_volumes) && (
        <div className="cd-grid-2">
          {data.cycling_summary && (
            <ChartCard
              title="Cycling Network by Infrastructure Type"
              subtitle={`${data.cycling_summary.total_km.toLocaleString()} km across ${data.cycling_summary.segments.toLocaleString()} designated segments`}
              provenance={data.provenance.cycling}
              theme={theme}
              csvRows={data.cycling_summary.by_type as unknown as Record<string, unknown>[]}
              csvFilename="toronto-cycling-network.csv"
            >
              <div style={{ width: '100%', height: 270 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.cycling_summary.by_type.slice(0, 8)} layout="vertical" margin={{ left: 16, right: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                    <XAxis type="number" unit=" km" tick={{ fill: tickFill, fontSize: 11 }} />
                    <YAxis type="category" dataKey="name" width={145} tick={{ fill: tickFill, fontSize: 10.5 }} />
                    <Tooltip {...tooltipStyle} formatter={(v) => [`${Number(v ?? 0).toFixed(1)} km`, 'Bikeway Length']} />
                    <Bar dataKey="km" name="Length (km)" fill="#16a34a" radius={[0, 6, 6, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}

          {data.traffic_volumes && (
            <ChartCard
              title="Midblock Traffic Volumes & Vehicle Speeds"
              subtitle={`${data.traffic_volumes.total_sites.toLocaleString()} count stations · Avg ${data.traffic_volumes.avg_daily_vol.toLocaleString()} vehicles/day${data.traffic_volumes.avg_speed != null ? ` · Avg ${data.traffic_volumes.avg_speed} km/h` : ''}`}
              provenance={data.provenance.traffic_volumes}
              theme={theme}
              showImageExport={false}
              csvRows={data.traffic_volumes.busiest_corridors as unknown as Record<string, unknown>[]}
              csvFilename="toronto-traffic-volumes.csv"
            >
              <div className="cd-table-wrap" style={{ maxHeight: 270 }}>
                <table className="cd-table">
                  <thead>
                    <tr>
                      <th>Road Corridor / Segment</th>
                      <th className="cd-num">Daily Vehicles</th>
                      <th className="cd-num">Avg Speed</th>
                      <th className="cd-num">Typical Fast (85th)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.traffic_volumes.busiest_corridors.slice(0, 10).map((c) => (
                      <tr key={c.count_id}>
                        <td>{c.location_name}</td>
                        <td className="cd-num">{c.avg_daily_vol.toLocaleString()}</td>
                        <td className="cd-num">{c.avg_speed != null ? `${c.avg_speed} km/h` : '—'}</td>
                        <td className="cd-num">{c.p85_speed != null ? `${c.p85_speed} km/h` : '—'}</td>
                      </tr>
                    ))}
                    {data.traffic_volumes.busiest_corridors.length === 0 && (
                      <tr><td colSpan={4} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>No traffic volume stations in this filter.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
        </div>
      )}

      <ChartCard
        title="Active Road Closures Directory"
        subtitle={`${filteredClosures.length} active closures from City of Toronto live feed.`}
        showImageExport={false}
        csvRows={filteredClosures as unknown as Record<string, unknown>[]}
        csvFilename="toronto-road-restrictions.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search street or impact…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Road / Location</th>
                <th>Road Class</th>
                <th>Impact</th>
                <th>Type</th>
              </tr>
            </thead>
            <tbody>
              {filteredClosures.map((c, idx) => {
                const sev = c.impact.toLowerCase();
                const cls = sev.includes('high') ? 'high' : sev.includes('moderate') || sev.includes('med') ? 'medium' : 'low';
                return (
                  <tr key={`${c.id}-${idx}`}>
                    <td>{c.name}</td>
                    <td>{c.road_class}</td>
                    <td><span className={`cd-badge ${cls}`}>{c.impact}</span></td>
                    <td>{c.type || '—'}</td>
                  </tr>
                );
              })}
              {filteredClosures.length === 0 && (
                <tr><td colSpan={4} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>No active closures match your filter.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
