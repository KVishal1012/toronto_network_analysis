/**
 * Climate, Flood & Air Quality Pillar — Multi-City ECCC Telemetry, Extremes,
 * Watershed River Gauges, Toronto Beaches Water Quality & 311 Storm Demand.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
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
import type { ClimateResponse, DashboardTheme } from './dashboardTypes';

interface ClimateViewProps {
  data: ClimateResponse;
  theme: DashboardTheme;
  allowedJurisdictions?: Set<string>;
  onSelectJurisdiction?: (jurisdictionId: string) => void;
}

export function ClimateView({ data, theme, allowedJurisdictions, onSelectJurisdiction }: ClimateViewProps) {
  const visibleBench = allowedJurisdictions?.size
    ? data.city_benchmark.filter((r) => allowedJurisdictions.has(r.jurisdiction_id))
    : data.city_benchmark;
  const [showBenchmark, setShowBenchmark] = useState(
    () =>
      data.jurisdiction.jurisdiction_id !== 'ca-on-toronto' ||
      new URLSearchParams(window.location.search).get('multicity') === '1'
  );
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const isToronto = data.jurisdiction.jurisdiction_id === 'ca-on-toronto';

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="climate" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('climate')} />

      <div className="cd-grid-2">
        <ChartCard
          title={`Annual Temperature & Extreme Weather Days (${data.jurisdiction.name})`}
          subtitle={`Mean temperature (°C), extreme heat days (≥30°C) & heavy storm days (≥25 mm) at ${data.scope.station_name || data.jurisdiction.name}.`}
          provenance={data.provenance.climate}
          theme={theme}
          csvRows={data.annual_trend as unknown as Record<string, unknown>[]}
          csvFilename={`aster-climate-annual-${data.jurisdiction.jurisdiction_id}.csv`}
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.annual_trend} margin={{ top: 22, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis yAxisId="days" tick={axisTick} axisLine={false} tickLine={false} />
                <YAxis yAxisId="temp" orientation="right" tick={axisTick} axisLine={false} tickLine={false} unit="°C" />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {getBreakpointsForPillar('climate').map((bp, idx) => {
                  const xVal = resolveBreakpointX(bp, data.annual_trend.map((d) => d.year), 'year_num');
                  if (xVal == null) return null;
                  return (
                    <ReferenceLine
                      key={bp.id}
                      yAxisId="days"
                      x={xVal}
                      stroke="rgba(56, 189, 248, 0.72)"
                      strokeDasharray="4 4"
                      label={{ value: bp.shortLabel, position: 'insideTopRight', dy: 2 + (idx % 2) * 14, fill: '#38bdf8', fontSize: 9 }}
                    />
                  );
                })}
                <Bar yAxisId="days" dataKey="extreme_heat_days" name="Heat Days (≥30°C)" fill={FUTURISTIC_COLORS.amber} radius={[4, 4, 0, 0]} />
                <Bar yAxisId="days" dataKey="heavy_rain_days" name="Heavy Rain Days (≥25mm)" fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
                <Line yAxisId="temp" type="monotone" dataKey="mean_temp_c" name="Mean Temp (°C)" stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2.4} dot={{ r: 3 }} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Monthly Precipitation & Temperature Cycle"
          subtitle="Monthly total rainfall/snowmelt (mm) and mean air temperature (°C)."
          provenance={data.provenance.climate}
          theme={theme}
          csvRows={data.monthly_climate as unknown as Record<string, unknown>[]}
          csvFilename={`aster-climate-monthly-${data.jurisdiction.jurisdiction_id}.csv`}
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={data.monthly_climate} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={26} />
                <YAxis yAxisId="precip" tick={axisTickSmall} axisLine={false} tickLine={false} unit=" mm" />
                <YAxis yAxisId="temp" orientation="right" tick={axisTickSmall} axisLine={false} tickLine={false} unit="°C" />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar yAxisId="precip" dataKey="total_precip_mm" name="Precipitation (mm)" fill={FUTURISTIC_COLORS.indigo} opacity={0.78} radius={[3, 3, 0, 0]} />
                <Line yAxisId="temp" type="monotone" dataKey="mean_temp_c" name="Mean Temp (°C)" stroke={FUTURISTIC_COLORS.emerald} strokeWidth={2.2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`Live Air Quality (AQHI) & Watershed Gauges (${data.jurisdiction.name})`}
          subtitle="Real-time ECCC Air Quality Health Index (1–10+) and Water Survey of Canada river levels."
          provenance={data.provenance.aqhi}
          showImageExport={false}
          csvRows={data.hydrometric_gauges as unknown as Record<string, unknown>[]}
          csvFilename={`aster-hydrometric-${data.jurisdiction.jurisdiction_id}.csv`}
        >
          <div className="cd-climate-live-grid">
            {data.aqhi_live.map((a) => (
              <div key={a.location_name} className="cd-climate-live-tile">
                <div className="cd-climate-live-label">AQHI · {a.location_name}</div>
                <div className="cd-climate-live-val">
                  {a.aqhi_value ?? '—'} <span className={`cd-badge ${(a.aqhi_value ?? 0) <= 3 ? 'good' : (a.aqhi_value ?? 0) <= 6 ? 'info' : 'warn'}`}>{a.risk_level}</span>
                </div>
                <div className="cd-climate-live-meta">
                  {a.observed_at ? `Observed ${a.observed_at.slice(0, 16).replace('T', ' ')}Z` : 'ECCC live station'}
                </div>
              </div>
            ))}
          </div>

          <div className="cd-table-wrap" style={{ marginTop: 10 }}>
            <table className="cd-table">
              <thead>
                <tr>
                  <th>River / Watershed Gauge</th>
                  <th>ID</th>
                  <th className="cd-num">Level (m)</th>
                  <th className="cd-num">Discharge (m³/s)</th>
                </tr>
              </thead>
              <tbody>
                {data.hydrometric_gauges.map((g) => (
                  <tr key={g.station_number}>
                    <td>{g.station_name}</td>
                    <td><code>{g.station_number}</code></td>
                    <td className="cd-num">{g.water_level_m != null ? g.water_level_m.toFixed(2) : '—'}</td>
                    <td className="cd-num">{g.discharge_cms != null ? g.discharge_cms.toFixed(2) : '—'}</td>
                  </tr>
                ))}
                {data.hydrometric_gauges.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ color: 'var(--cd-text-subtle)', padding: 12 }}>
                      No active real-time hydrometric gauges reported inside this bounding box.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </ChartCard>

        {isToronto && data.beach_water_quality.annual_summary.length > 0 ? (
          <ChartCard
            title="Toronto Beaches Water Quality & 311 Storm Demand"
            subtitle="Annual safe-swim E. coli compliance (≤100 CFU/100mL) across supervised Toronto beaches."
            provenance={data.provenance.beaches}
            theme={theme}
            csvRows={data.beach_water_quality.by_beach as unknown as Record<string, unknown>[]}
            csvFilename="toronto-beaches-water-quality.csv"
          >
            <div style={{ width: '100%', height: 225 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.beach_water_quality.annual_summary} margin={{ top: 8, right: 14, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                  <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                  <YAxis domain={[0, 100]} tick={axisTickSmall} axisLine={false} tickLine={false} unit="%" />
                  <Tooltip {...tooltipStyle} cursor={barCursor} />
                  <Bar dataKey="safe_pct" name="Safe-Swim Samples (%)" fill={FUTURISTIC_COLORS.emerald} radius={[5, 5, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            {data.storm_311_trend.length > 0 && (
              <div style={{ width: '100%', height: 125, marginTop: 6 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={data.storm_311_trend} margin={{ top: 6, right: 14, left: 0, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                    <XAxis dataKey="year" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} />
                    <YAxis tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                    <Tooltip {...tooltipStyle} cursor={lineCursor} />
                    <Line type="monotone" dataKey="storm_requests" name="311 Flood / Sewer / Storm Requests" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2} dot={{ r: 2.5 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </ChartCard>
        ) : (
          <ChartCard
            title="Annual Cold & Warm Extremes"
            subtitle={`Extreme cold days (≤ -15°C) vs extreme heat days (≥30°C) in ${data.jurisdiction.name}.`}
            provenance={data.provenance.climate}
            theme={theme}
            csvRows={data.annual_trend as unknown as Record<string, unknown>[]}
            csvFilename={`aster-climate-extremes-${data.jurisdiction.jurisdiction_id}.csv`}
          >
            <div style={{ width: '100%', height: 285 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.annual_trend} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                  <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                  <YAxis tick={axisTick} axisLine={false} tickLine={false} />
                  <Tooltip {...tooltipStyle} cursor={barCursor} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="extreme_heat_days" name="Heat Days (≥30°C)" fill={FUTURISTIC_COLORS.amber} radius={[4, 4, 0, 0]} />
                  <Bar dataKey="extreme_cold_days" name="Cold Days (≤-15°C)" fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </ChartCard>
        )}
      </div>

      <ChartCard
        title={`Toronto & GTA Climate Comparison (${visibleBench[0]?.benchmark_year ?? 'Latest Year'})`}
        subtitle="Compare temperature, precipitation, and air quality across Toronto and GTA municipalities."
        provenance={data.provenance.climate}
        showImageExport={false}
        csvRows={visibleBench as unknown as Record<string, unknown>[]}
        csvFilename="aster-gta-climate-benchmark.csv"
        headerRight={
          <button
            type="button"
            className="cd-btn cd-btn-sm"
            onClick={() => setShowBenchmark((v) => !v)}
          >
            {showBenchmark ? 'Hide Comparison Table' : `Compare ${visibleBench.length} Cities`}
          </button>
        }
      >
        {showBenchmark ? (
          <div className="cd-table-wrap">
            <table className="cd-table">
              <thead>
                <tr>
                  <th>City</th>
                  <th>Region</th>
                  <th>Weather Station</th>
                  <th className="cd-num">Mean Temp</th>
                  <th className="cd-num">Precip (mm)</th>
                  <th className="cd-num">Heat ≥30°C</th>
                  <th className="cd-num">Cold ≤-15°C</th>
                  <th className="cd-num">Storm ≥25mm</th>
                  <th className="cd-num">Live Air Quality</th>
                </tr>
              </thead>
              <tbody>
                {visibleBench.map((row) => {
                  const active = row.jurisdiction_id === data.jurisdiction.jurisdiction_id;
                  return (
                    <tr
                      key={row.jurisdiction_id}
                      className={active ? 'cd-row-selected' : 'cd-row-clickable'}
                      onClick={() => onSelectJurisdiction?.(row.jurisdiction_id)}
                    >
                      <td>
                        <strong>{row.name}</strong>, {row.province_code}
                      </td>
                      <td><span className="cd-badge">{row.region_group}</span></td>
                      <td>{row.station_name}</td>
                      <td className="cd-num">{row.mean_temp_c != null ? `${row.mean_temp_c.toFixed(1)}°C` : '—'}</td>
                      <td className="cd-num">{row.total_precip_mm != null ? row.total_precip_mm.toLocaleString() : '—'}</td>
                      <td className="cd-num">{row.extreme_heat_days}</td>
                      <td className="cd-num">{row.extreme_cold_days}</td>
                      <td className="cd-num">{row.heavy_rain_days}</td>
                      <td className="cd-num">{row.latest_aqhi != null ? row.latest_aqhi.toFixed(1) : '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div style={{ fontSize: 12.5, color: 'var(--cd-text-muted)', padding: '4px 0 8px' }}>
            Toronto view active. Click <strong>Compare {visibleBench.length} Cities</strong> above to compare across Toronto and the GTA.
          </div>
        )}
      </ChartCard>
    </>
  );
}
