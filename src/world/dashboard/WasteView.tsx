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
  ComposedChart,
  Legend,
  Line,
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
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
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

  const wasteBreakpoints = useMemo(() => getBreakpointsForPillar('waste'), []);

  const { wasteOpsAnnual, total311Ops, totalCurbsideCycles, totalCapital10Yr, capital2026 } = useMemo(() => {
    const reqByYear = new Map<number, { req: number; open: number }>();
    let totReq = 0;
    for (const row of data.sw_311_monthly) {
      const yr = Number(String(row.period || '').slice(0, 4));
      if (!Number.isFinite(yr) || yr < 2016) continue;
      const cur = reqByYear.get(yr) ?? { req: 0, open: 0 };
      cur.req += Number(row.requests || 0);
      cur.open += Number(row.open_requests || 0);
      reqByYear.set(yr, cur);
      totReq += Number(row.requests || 0);
    }

    const schedByYear = new Map<number, number>();
    let totCycles = 0;
    for (const s of data.schedule_by_year) {
      const cycles =
        Number(s.garbage || 0) +
        Number(s.recycling || 0) +
        Number(s.green_bin || 0) +
        Number(s.yard_waste || 0);
      schedByYear.set(Number(s.year), cycles);
      totCycles += cycles;
    }

    const capByYear = new Map<number, number>();
    let totCap = 0;
    for (const c of data.capital_plan) {
      const m = Number(c.cad_millions || 0);
      capByYear.set(Number(c.year), m);
      totCap += m;
    }

    const years = Array.from(new Set([...reqByYear.keys(), ...schedByYear.keys()])).sort((a, b) => a - b);
    const rows = years.map((yr) => ({
      year: yr,
      requests_311: reqByYear.get(yr)?.req ?? 0,
      open_311: reqByYear.get(yr)?.open ?? 0,
      curbside_pickups: schedByYear.get(yr) ?? 0,
      capital_cad_m: capByYear.get(yr) ?? null,
    }));

    return {
      wasteOpsAnnual: rows,
      total311Ops: totReq,
      totalCurbsideCycles: totCycles,
      totalCapital10Yr: totCap,
      capital2026: capByYear.get(2026) ?? 0,
    };
  }, [data.sw_311_monthly, data.schedule_by_year, data.capital_plan]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="waste" />)}
      </div>

      <ContinuityNotesStrip breakpoints={wasteBreakpoints} />

      <div data-testid="waste-operations-panel">
        <ChartCard
          title="Waste Operations Cross-View: 311 Demand · Curbside Schedules · Capital Spend"
          subtitle="Aligns annual Solid Waste 311 demand with scheduled curbside pickup cycles and approved 2026–2035 capital investment."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={wasteOpsAnnual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-waste-operations-crossview.csv"
        >
          <div className="cd-waste-ops-metrics">
            <div className="cd-waste-ops-tile">
              <div className="cd-waste-ops-label">311 Waste Demand</div>
              <div className="cd-waste-ops-val">{total311Ops.toLocaleString()}</div>
              <div className="cd-waste-ops-sub">
                Requests across {wasteOpsAnnual.filter((r) => r.requests_311 > 0).length} reporting years
              </div>
            </div>
            <div className="cd-waste-ops-tile">
              <div className="cd-waste-ops-label">Curbside Collection Cycles</div>
              <div className="cd-waste-ops-val">{totalCurbsideCycles.toLocaleString()}</div>
              <div className="cd-waste-ops-sub">Garbage, Blue Bin, Green Bin &amp; Yard Waste pickups</div>
            </div>
            <div className="cd-waste-ops-tile">
              <div className="cd-waste-ops-label">10-Year Capital Plan (2026–2035)</div>
              <div className="cd-waste-ops-val">${totalCapital10Yr.toFixed(1)}M</div>
              <div className="cd-waste-ops-sub">
                {capital2026 > 0 ? `2026 approved: $${capital2026.toFixed(1)}M · ` : ''}Citywide Solid Waste budget
              </div>
            </div>
          </div>

          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={wasteOpsAnnual} margin={{ top: 14, right: 18, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="holo-waste-ops-req" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.94} />
                    <stop offset="100%" stopColor="#312e81" stopOpacity={0.45} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis
                  yAxisId="left"
                  tick={axisTick}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={formatCompactNumber}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  tick={axisTick}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={formatCompactNumber}
                />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {wasteBreakpoints.map((bp, idx) => {
                  const xVal = resolveBreakpointX(
                    bp,
                    wasteOpsAnnual.map((d) => d.year),
                    'year_num'
                  );
                  if (xVal == null) return null;
                  return (
                    <ReferenceLine
                      key={bp.id}
                      yAxisId="left"
                      x={xVal}
                      stroke={bp.category === 'boundary' ? 'rgba(251, 191, 36, 0.78)' : 'rgba(56, 189, 248, 0.78)'}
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
                <Bar
                  yAxisId="left"
                  dataKey="requests_311"
                  name="311 Waste Requests"
                  fill="url(#holo-waste-ops-req)"
                  radius={[5, 5, 0, 0]}
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="curbside_pickups"
                  name="Curbside Pickup Cycles"
                  stroke={FUTURISTIC_COLORS.emerald}
                  strokeWidth={2.4}
                  dot={{ r: 3 }}
                  activeDot={{ r: 5 }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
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
                  <filter id="glow-waste" x="-15%" y="-15%" width="130%" height="130%">
                    <feGaussianBlur stdDeviation="2.2" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                  <linearGradient id="grad-sw-total" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.04} />
                  </linearGradient>
                  <linearGradient id="grad-sw-open" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.58} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.06} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={18} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {wasteBreakpoints.map((bp, idx) => {
                  const xVal = resolveBreakpointX(
                    bp,
                    data.sw_311_monthly.map((d) => d.period),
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
                <Area type="monotone" dataKey="requests" name="Total Requests" stroke={FUTURISTIC_COLORS.indigo} strokeWidth={2.2} fill="url(#grad-sw-total)" filter={theme === 'dark' ? 'url(#glow-waste)' : undefined} />
                <Area type="monotone" dataKey="open_requests" name="Open/Pending" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2} fill="url(#grad-sw-open)" />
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
                <defs>
                  <linearGradient id="holo-waste-cat" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#4f46e5" stopOpacity={0.62} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={190} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="value" name="Requests" fill="url(#holo-waste-cat)" radius={[0, 6, 6, 0]} />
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
                <defs>
                  <linearGradient id="holo-waste-cap" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.teal} stopOpacity={0.96} />
                    <stop offset="100%" stopColor="#0f766e" stopOpacity={0.48} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} unit="M" />
                <Tooltip {...tooltipStyle} cursor={barCursor} formatter={(v) => [`$${Number(v ?? 0).toFixed(1)}M`, 'Approved Spend']} />
                <Bar dataKey="cad_millions" name="CAD $M" fill="url(#holo-waste-cap)" radius={[6, 6, 0, 0]} />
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
                <defs>
                  <linearGradient id="holo-waste-bins" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.96} />
                    <stop offset="100%" stopColor="#4338ca" stopOpacity={0.5} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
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
                    <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? FUTURISTIC_COLORS.amber : 'url(#holo-waste-bins)'} />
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
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {wasteBreakpoints.map((bp) => {
                  const xVal = resolveBreakpointX(
                    bp,
                    data.schedule_by_year.map((d) => d.year),
                    'year_num'
                  );
                  if (xVal == null) return null;
                  return (
                    <ReferenceLine
                      key={bp.id}
                      x={xVal}
                      stroke={bp.category === 'boundary' ? 'rgba(251, 191, 36, 0.65)' : 'rgba(56, 189, 248, 0.65)'}
                      strokeDasharray="3 3"
                    />
                  );
                })}
                {data.highlighted_year && (
                  <ReferenceLine x={data.highlighted_year} stroke={FUTURISTIC_COLORS.amber} strokeDasharray="4 4" label={{ value: String(data.highlighted_year), fill: FUTURISTIC_COLORS.amber, fontSize: 10, position: 'top' }} />
                )}
                <Bar dataKey="garbage" name="Garbage" fill="#64748b" />
                <Bar dataKey="recycling" name="Blue Bin" fill={FUTURISTIC_COLORS.cyan} />
                <Bar dataKey="green_bin" name="Green Bin" fill={FUTURISTIC_COLORS.emerald} />
                <Bar dataKey="yard_waste" name="Yard Waste" fill={FUTURISTIC_COLORS.amber} radius={[4, 4, 0, 0]} />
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
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                  <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                  <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                  <Tooltip {...tooltipStyle} cursor={barCursor} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="litter_bins" stackId="bins" name="Litter Bins" fill="#64748b" />
                  <Bar dataKey="recycling_bins" stackId="bins" name="Recycling Bins" fill={FUTURISTIC_COLORS.emerald} radius={[5, 5, 0, 0]} />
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
