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
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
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

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('infrastructure')} />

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
                  <filter id="glow-infra" x="-15%" y="-15%" width="130%" height="130%">
                    <feGaussianBlur stdDeviation="2.2" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                  <linearGradient id="grad-infra-total" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.sky} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.sky} stopOpacity={0.04} />
                  </linearGradient>
                  <linearGradient id="grad-infra-open" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.6} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.06} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={18} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {getBreakpointsForPillar('infrastructure').map((bp, idx) => {
                  const xVal = resolveBreakpointX(
                    bp,
                    data.sr_monthly.map((d) => d.period),
                    'ym'
                  );
                  if (xVal == null) return null;
                  return (
                    <ReferenceLine
                      key={bp.id}
                      x={xVal}
                      stroke={bp.category === 'boundary' ? 'rgba(251, 191, 36, 0.72)' : 'rgba(56, 189, 248, 0.72)'}
                      strokeDasharray="4 4"
                      label={{
                        value: bp.shortLabel,
                        position: 'insideTopRight',
                        dy: 2 + (idx % 2) * 14,
                        fill: bp.category === 'boundary' ? '#fbbf24' : '#38bdf8',
                        fontSize: 9,
                      }}
                    />
                  );
                })}
                <Area type="monotone" dataKey="total" name="Total 311" stroke={FUTURISTIC_COLORS.sky} strokeWidth={2.2} fill="url(#grad-infra-total)" filter={theme === 'dark' ? 'url(#glow-infra)' : undefined} />
                <Area type="monotone" dataKey="open" name="Open" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2} fill="url(#grad-infra-open)" />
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
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={155} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="total" name="Total" fill={FUTURISTIC_COLORS.sky} radius={[0, 6, 6, 0]} />
                <Bar dataKey="open_cnt" name="Open" fill={FUTURISTIC_COLORS.amber} radius={[0, 6, 6, 0]} />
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
                <defs>
                  <linearGradient id="holo-infra-cap" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#0f766e" stopOpacity={0.65} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.teal} stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} unit="M" />
                <YAxis type="category" dataKey="name" width={155} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} formatter={(v) => [`$${Number(v ?? 0).toLocaleString()}M`, '10-Yr Plan']} />
                <Bar dataKey="cad_millions" name="CAD $M" fill="url(#holo-infra-cap)" radius={[0, 6, 6, 0]} />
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
                <defs>
                  <filter id="glow-infra-line" x="-15%" y="-15%" width="130%" height="130%">
                    <feGaussianBlur stdDeviation="2.2" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                {data.highlighted_watermain_year && (
                  <ReferenceLine
                    x={data.highlighted_watermain_year}
                    stroke={FUTURISTIC_COLORS.amber}
                    strokeDasharray="4 4"
                    label={{ value: String(data.highlighted_watermain_year), fill: FUTURISTIC_COLORS.amber, fontSize: 10, position: 'insideTopLeft' }}
                  />
                )}
                <Line
                  type="monotone"
                  dataKey="breaks"
                  name="Breaks"
                  stroke={FUTURISTIC_COLORS.cyan}
                  strokeWidth={2.5}
                  dot={{ r: 2.5, fill: FUTURISTIC_COLORS.cyan }}
                  activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }}
                  filter={theme === 'dark' ? 'url(#glow-infra-line)' : undefined}
                />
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
                <defs>
                  <linearGradient id="holo-infra-bridges" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#94a3b8" stopOpacity={0.95} />
                    <stop offset="100%" stopColor="#475569" stopOpacity={0.5} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="decade" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="count" name="Structures" fill="url(#holo-infra-bridges)" radius={[6, 6, 0, 0]} />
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
              <defs>
                <linearGradient id="holo-infra-ward" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.95} />
                  <stop offset="100%" stopColor="#1d4ed8" stopOpacity={0.48} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} cursor={barCursor} />
              <Bar
                dataKey="requests_311"
                name="311 Requests"
                radius={[6, 6, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? FUTURISTIC_COLORS.amber : 'url(#holo-infra-ward)'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>
    </>
  );
}
