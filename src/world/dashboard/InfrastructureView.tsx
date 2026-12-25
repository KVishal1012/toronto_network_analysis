/**
 * Infrastructure & 311 Pillar — 311 Divisions, Watermain Breaks, Bridges & 10-Yr Capital Plan.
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
  Line,
  LineChart,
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
import type { DashboardMeta, DashboardTheme, GeoLevel, InfrastructureResponse } from './dashboardTypes';

interface InfrastructureViewProps {
  data: InfrastructureResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
}

export function InfrastructureView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
}: InfrastructureViewProps) {
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
  const tooltipStyle = getTooltipStyle(theme);

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.by_ward) rec[w.ward_number] = w.requests_311;
    return rec;
  }, [data.by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.watermain_breaks;
    return rec;
  }, [data.by_neighbourhood]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="infrastructure" />)}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="311 Service Requests Volume (Monthly)"
          subtitle="Monthly resident requests to 311 (total vs open)."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={data.sr_monthly as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.sr_monthly} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="grad-infra-total" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#2563eb" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#2563eb" stopOpacity={0.05} />
                  </linearGradient>
                  <linearGradient id="grad-infra-open" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#ea580c" stopOpacity={0.55} />
                    <stop offset="95%" stopColor="#ea580c" stopOpacity={0.08} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="period" tick={{ fill: tickFill, fontSize: 10.5 }} minTickGap={18} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="total" name="Total 311" stroke="#2563eb" strokeWidth={2} fill="url(#grad-infra-total)" />
                <Area type="monotone" dataKey="open" name="Open" stroke="#ea580c" strokeWidth={2} fill="url(#grad-infra-open)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top 10 City Services by 311 Requests"
          subtitle="Total requests vs open issues by city department."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={data.by_division as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_division} layout="vertical" margin={{ left: 10, right: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={155} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="total" name="Total" fill="#2563eb" radius={[0, 4, 4, 0]} />
                <Bar dataKey="open_cnt" name="Open" fill="#f59e0b" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title={geoLevel === 'neighbourhood' ? 'Watermain Breaks & Bridges Map (158 Neighbourhoods)' : '311 Requests & Bridges Map'}
          subtitle={geoLevel === 'neighbourhood' ? 'Shaded by watermain breaks (1990–2016) with bridge and culvert sites.' : 'Shaded by 311 volume with bridge and culvert locations.'}
          provenance={data.provenance.bridges}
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
            metricLabel={geoLevel === 'neighbourhood' ? 'Watermain Breaks' : '311 Requests'}
            colorRamp={['#dbeafe', '#3b82f6', '#1e3a8a']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="10-Year Capital Budget by Program (2026–2035)"
          subtitle="Approved citywide capital budget (CAD $ Millions). Reported citywide only."
          provenance={data.provenance.capital}
          theme={theme}
          csvRows={data.capital_by_program as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 340 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.capital_by_program.slice(0, 10)} layout="vertical" margin={{ left: 10, right: 18 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 10.5 }} unit="M" />
                <YAxis type="category" dataKey="name" width={155} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} formatter={(v) => [`$${Number(v ?? 0).toLocaleString()}M`, '10-Yr Plan']} />
                <Bar dataKey="cad_millions" name="CAD $M" fill="#0f766e" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Historical Watermain Breaks (1990–2016)"
          subtitle={
            data.highlighted_watermain_year
              ? `Historical watermain break trend (1990–2016), highlighting ${data.highlighted_watermain_year}.`
              : 'Historical City of Toronto watermain break records (1990–2016).'
          }
          provenance={data.provenance.watermain}
          theme={theme}
          csvRows={data.watermain_trend as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 250 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.watermain_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="year" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                {data.highlighted_watermain_year && (
                  <ReferenceLine
                    x={data.highlighted_watermain_year}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    label={{ value: String(data.highlighted_watermain_year), fill: '#d97706', fontSize: 10, position: 'insideTopLeft' }}
                  />
                )}
                <Line type="monotone" dataKey="breaks" name="Breaks" stroke="#0284c7" strokeWidth={2.2} dot={{ r: 2.5 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Bridges & Culverts by Decade Built"
          subtitle={`Also tracking ${data.existing_assets.active_building_permits.toLocaleString()} active building permits & ${data.existing_assets.municipal_energy_facilities} municipal energy sites.`}
          provenance={data.provenance.bridges}
          theme={theme}
          csvRows={data.bridges_by_decade as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 250 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.bridges_by_decade}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="decade" tick={{ fill: tickFill, fontSize: 10.5 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="count" name="Structures" fill="#64748b" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="311 Requests by Ward"
        subtitle="Click any ward bar to cross-filter."
        provenance={data.provenance.requests_311}
        theme={theme}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 240 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} />
              <Bar
                dataKey="requests_311"
                name="311 Requests"
                radius={[5, 5, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? '#f59e0b' : '#2563eb'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>
    </>
  );
}
