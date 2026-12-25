/**
 * Waste Management Pillar — Solid Waste 311 Requests, Litter Bins, Collection Schedule & Capital Plan.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { formatCompactNumber, getTooltipStyle } from './chartFormat';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, WasteResponse } from './dashboardTypes';

interface WasteViewProps {
  data: WasteResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
}

export function WasteView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
}: WasteViewProps) {
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
  const tooltipStyle = getTooltipStyle(theme);

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.bins_by_ward) rec[w.ward_number] = w.waste_bins;
    return rec;
  }, [data.bins_by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.bins_by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.waste_bins;
    return rec;
  }, [data.bins_by_neighbourhood]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="waste" />)}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Solid Waste 311 Service Requests (Monthly)"
          subtitle="Monthly garbage, recycling, and bin requests submitted to 311."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={data.sw_311_monthly as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.sw_311_monthly} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="grad-sw-total" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#4f46e5" stopOpacity={0.05} />
                  </linearGradient>
                  <linearGradient id="grad-sw-open" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#d97706" stopOpacity={0.55} />
                    <stop offset="95%" stopColor="#d97706" stopOpacity={0.08} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="period" tick={{ fill: tickFill, fontSize: 10.5 }} minTickGap={18} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="requests" name="Total Requests" stroke="#4f46e5" strokeWidth={2} fill="url(#grad-sw-total)" />
                <Area type="monotone" dataKey="open_requests" name="Open/Pending" stroke="#d97706" strokeWidth={2} fill="url(#grad-sw-open)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top Solid Waste Request Categories"
          subtitle="Most frequent citizen waste & recycling issues reported to 311."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={data.sw_311_categories as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 310 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.sw_311_categories.slice(0, 10)} layout="vertical" margin={{ left: 10, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={190} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="value" name="Requests" fill="#6366f1" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Public Litter Bins Map"
          subtitle="Street and park waste bins across Toronto."
          provenance={data.provenance.bins}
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
            metricLabel="Public Litter Bins"
            colorRamp={['#e0e7ff', '#6366f1', '#312e81']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="10-Year Solid Waste Capital Budget"
          subtitle="Approved 2026–2035 citywide budget (CAD $ Millions)."
          provenance={data.provenance.capital}
          theme={theme}
          csvRows={data.capital_plan as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.capital_plan} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="year" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} unit="M" />
                <Tooltip {...tooltipStyle} formatter={(v) => [`$${Number(v ?? 0).toFixed(1)}M`, 'Approved Spend']} />
                <Bar dataKey="cad_millions" name="CAD $M" fill="#0d9488" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Public Litter Bins by Ward"
          subtitle="Click any bar to filter."
          provenance={data.provenance.bins}
          theme={theme}
          csvRows={data.bins_by_ward as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 250 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.bins_by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Bar
                  dataKey="waste_bins"
                  name="Litter Bins"
                  radius={[5, 5, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    const p = (entry as { payload?: { ward_number?: number } })?.payload;
                    const wn = Number(p?.ward_number);
                    if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                  }}
                >
                  {data.bins_by_ward.map((w) => (
                    <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? '#f59e0b' : '#4f46e5'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Collection Service Frequency & Curbside Calendar"
          subtitle={
            data.highlighted_year
              ? `Scheduled pickup cycles across 2016–2026 (highlighting selected year ${data.highlighted_year}).`
              : 'Scheduled pickup cycles across Garbage, Recycling, Green Bin & Yard Waste.'
          }
          provenance={data.provenance.schedule}
          theme={theme}
          csvRows={data.schedule_by_year as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 250 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.schedule_by_year}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="year" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {data.highlighted_year && (
                  <ReferenceLine x={data.highlighted_year} stroke="#f59e0b" strokeDasharray="4 4" label={{ value: String(data.highlighted_year), fill: '#d97706', fontSize: 10, position: 'top' }} />
                )}
                <Bar dataKey="garbage" name="Garbage" fill="#475569" />
                <Bar dataKey="recycling" name="Blue Bin" fill="#2563eb" />
                <Bar dataKey="green_bin" name="Green Bin" fill="#16a34a" />
                <Bar dataKey="yard_waste" name="Yard Waste" fill="#ca8a04" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      {data.park_waste_summary && (
        <div className="cd-grid-2">
          <ChartCard
            title="In-Park Litter vs Recycling Bins by Ward"
            subtitle={`${data.park_waste_summary.total_sites.toLocaleString()} park bin sites · ${data.park_waste_summary.recycling_share_pct}% recycling share`}
            provenance={data.provenance.park_waste}
            theme={theme}
            csvRows={data.park_waste_summary.by_ward as unknown as Record<string, unknown>[]}
            csvFilename="toronto-park-waste-bins-by-ward.csv"
          >
            <div style={{ width: '100%', height: 260 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.park_waste_summary.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}>
                  <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                  <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
                  <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                  <Tooltip {...tooltipStyle} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="litter_bins" stackId="bins" name="Litter Bins" fill="#64748b" />
                  <Bar dataKey="recycling_bins" stackId="bins" name="Recycling Bins" fill="#10b981" radius={[5, 5, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </ChartCard>

          <ChartCard
            title="Top Parks by Litter & Recycling Bins"
            subtitle="City parks with the highest concentration of waste and recycling receptacles."
            provenance={data.provenance.park_waste}
            showImageExport={false}
            csvRows={data.park_waste_summary.top_parks as unknown as Record<string, unknown>[]}
            csvFilename="toronto-top-park-bins.csv"
          >
            <div className="cd-table-wrap" style={{ maxHeight: 260 }}>
              <table className="cd-table">
                <thead>
                  <tr>
                    <th>Park Name</th>
                    <th className="cd-num">Ward</th>
                    <th className="cd-num">Litter Bins</th>
                    <th className="cd-num">Recycling Bins</th>
                  </tr>
                </thead>
                <tbody>
                  {data.park_waste_summary.top_parks.map((p, idx) => (
                    <tr key={`${p.park_name}-${idx}`}>
                      <td>{p.park_name}</td>
                      <td className="cd-num">{p.ward_number != null ? `W${p.ward_number}` : '—'}</td>
                      <td className="cd-num">{p.litter_bins}</td>
                      <td className="cd-num">{p.recycling_bins}</td>
                    </tr>
                  ))}
                  {data.park_waste_summary.top_parks.length === 0 && (
                    <tr><td colSpan={4} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>No park bin records in this filter.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </div>
      )}
    </>
  );
}
