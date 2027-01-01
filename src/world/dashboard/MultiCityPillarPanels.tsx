/**
 * Reusable Phase ON-1 Multi-City Executive Panels (Ontario Health ERs, CMHC Housing,
 * StatCan Crime Severity Index & Ontario Municipal FIR Finances).
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import {
  formatCompactNumber,
  FUTURISTIC_COLORS,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getLineCursor,
  getTooltipStyle,
} from './chartFormat';
import type {
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  EducationResponse,
  FinancesResponse,
  GtaWardScorecardRow,
  HospitalsResponse,
  HousingResponse,
  InfrastructureResponse,
  OverviewResponse,
  ParksResponse,
  RoadsResponse,
  SafetyResponse,
  TransitResponse,
} from './dashboardTypes';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';

export function OntarioHospitalsMultiCityView({
  data,
  theme,
  allowedJurisdictions,
  onSelectJurisdiction,
}: {
  data: HospitalsResponse;
  theme: DashboardTheme;
  allowedJurisdictions?: Set<string>;
  onSelectJurisdiction?: (jid: string) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const curId = data.jurisdiction?.jurisdiction_id;
  const er = data.er_wait_times;
  const rawBench = data.city_benchmark ?? [];
  const bench = allowedJurisdictions?.size
    ? rawBench.filter((b) => allowedJurisdictions.has(b.jurisdiction_id))
    : rawBench;
  const hospitals = er?.hospitals_latest ?? [];

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="hospitals" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} ER Wait Trend vs Ontario Benchmark`}
          subtitle="Monthly time to see an ER doctor (hours) compared to Ontario provincial average."
          provenance={data.provenance.er_wait_times}
          theme={theme}
          csvRows={(er?.monthly_trend ?? []) as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={er?.monthly_trend ?? []} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={22} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} unit="h" />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="toronto_pia" name={`${cityName} Doctor Wait (hrs)`} stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2.5} dot={{ r: 2.5 }} />
                <Line type="monotone" dataKey="ontario_pia" name="Ontario Average (hrs)" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2} strokeDasharray="5 4" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Toronto & GTA: Avg ER Doctor Wait"
          subtitle="Click any city bar to switch the dashboard to that municipality."
          provenance={data.provenance.er_wait_times}
          theme={theme}
          csvRows={bench as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bench} margin={{ top: 10, right: 16, left: 0, bottom: 38 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="city_name" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} angle={-28} textAnchor="end" interval={0} height={58} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} unit="h" />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar
                  dataKey="avg_pia_hrs"
                  name="Avg Doctor Wait (hrs)"
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    const row = entry as unknown as { jurisdiction_id?: string };
                    if (row?.jurisdiction_id) onSelectJurisdiction?.(row.jurisdiction_id);
                  }}
                >
                  {bench.map((b) => (
                    <Cell
                      key={b.jurisdiction_id}
                      fill={b.jurisdiction_id === curId ? FUTURISTIC_COLORS.crimson : FUTURISTIC_COLORS.cyan}
                      opacity={b.jurisdiction_id === curId ? 1 : 0.72}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`Reporting Emergency Departments in ${cityName}`}
        subtitle={`Latest Ontario Health period (${er?.latest_period || 'Latest'}).`}
        provenance={data.provenance.er_wait_times}
        showImageExport={false}
        csvRows={hospitals as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Hospital</th>
                <th className="cd-num">Doctor Wait (Mean)</th>
                <th className="cd-num">Doctor Wait (P90)</th>
                <th className="cd-num">Minor % in 4h</th>
                <th className="cd-num">Admitted Stay</th>
                <th className="cd-num">Monthly Visits</th>
              </tr>
            </thead>
            <tbody>
              {hospitals.map((h) => (
                <tr key={h.org_id}>
                  <td><strong>{h.org_name}</strong></td>
                  <td className="cd-num">{h.pia_mean_hrs != null ? `${h.pia_mean_hrs.toFixed(1)}h` : '—'}</td>
                  <td className="cd-num">{h.pia_p90_hrs != null ? `${h.pia_p90_hrs.toFixed(1)}h` : '—'}</td>
                  <td className="cd-num">{h.low_pct_target != null ? `${h.low_pct_target.toFixed(0)}%` : '—'}</td>
                  <td className="cd-num">{h.admit_mean_hrs != null ? `${h.admit_mean_hrs.toFixed(1)}h` : '—'}</td>
                  <td className="cd-num">{h.pia_cases != null ? h.pia_cases.toLocaleString() : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function CmhcHousingMultiCityView({
  data,
  theme,
  allowedJurisdictions,
  onSelectJurisdiction,
}: {
  data: HousingResponse;
  theme: DashboardTheme;
  allowedJurisdictions?: Set<string>;
  onSelectJurisdiction?: (jid: string) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const curId = data.jurisdiction?.jurisdiction_id;
  const series = data.cmhc_annual ?? [];
  const rawBench = data.city_benchmark ?? [];
  const bench = allowedJurisdictions?.size
    ? rawBench.filter((b) => allowedJurisdictions.has(b.jurisdiction_id))
    : rawBench;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="housing" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName}: Average Rent & Vacancy Rate`}
          subtitle="Annual 1BR & 2BR rent and vacancy trends (2016–present)."
          provenance={data.provenance.rents}
          theme={theme}
          csvRows={series as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={series} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis yAxisId="rent" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}`} />
                <YAxis yAxisId="vac" orientation="right" tick={axisTick} axisLine={false} tickLine={false} unit="%" />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar yAxisId="rent" dataKey="avg_rent_1br" name="1BR Avg Rent ($)" fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
                <Bar yAxisId="rent" dataKey="avg_rent_2br" name="2BR Avg Rent ($)" fill={FUTURISTIC_COLORS.indigo} radius={[4, 4, 0, 0]} />
                <Line yAxisId="vac" type="monotone" dataKey="vacancy_rate_pct" name="Vacancy Rate (%)" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2.4} dot={{ r: 3 }} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Toronto & GTA: Avg 2BR Rent"
          subtitle="Click any city bar to compare rents, vacancy, and housing starts."
          provenance={data.provenance.rents}
          theme={theme}
          csvRows={bench as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bench} margin={{ top: 10, right: 16, left: 0, bottom: 42 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="city_name" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} angle={-32} textAnchor="end" interval={0} height={62} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}`} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar
                  dataKey="avg_rent_2br"
                  name="2BR Rent ($)"
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    const row = entry as unknown as { jurisdiction_id?: string };
                    if (row?.jurisdiction_id) onSelectJurisdiction?.(row.jurisdiction_id);
                  }}
                >
                  {bench.map((b) => (
                    <Cell
                      key={b.jurisdiction_id}
                      fill={b.jurisdiction_id === curId ? FUTURISTIC_COLORS.emerald : FUTURISTIC_COLORS.indigo}
                      opacity={b.jurisdiction_id === curId ? 1 : 0.72}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Toronto & GTA Rental & Housing Starts Comparison"
        subtitle="Latest annual rental market figures across public Toronto & GTA jurisdictions."
        provenance={data.provenance.starts}
        showImageExport={false}
        csvRows={bench as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>City</th>
                <th className="cd-num">1BR Avg Rent</th>
                <th className="cd-num">2BR Avg Rent</th>
                <th className="cd-num">Vacancy Rate</th>
                <th className="cd-num">Annual Starts</th>
              </tr>
            </thead>
            <tbody>
              {bench.map((b) => (
                <tr
                  key={b.jurisdiction_id}
                  className={`clickable${b.jurisdiction_id === curId ? ' selected' : ''}`}
                  onClick={() => onSelectJurisdiction?.(b.jurisdiction_id)}
                >
                  <td><strong>{b.city_name}, {b.province_code}</strong></td>
                  <td className="cd-num">{b.avg_rent_1br != null ? `$${b.avg_rent_1br.toLocaleString()}` : '—'}</td>
                  <td className="cd-num">{b.avg_rent_2br != null ? `$${b.avg_rent_2br.toLocaleString()}` : '—'}</td>
                  <td className="cd-num">{b.vacancy_rate_pct != null ? `${b.vacancy_rate_pct.toFixed(1)}%` : '—'}</td>
                  <td className="cd-num">{b.housing_starts_total != null ? b.housing_starts_total.toLocaleString() : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function StatcanSafetyMultiCityView({
  data,
  theme,
  allowedJurisdictions,
  onSelectJurisdiction,
}: {
  data: SafetyResponse;
  theme: DashboardTheme;
  allowedJurisdictions?: Set<string>;
  onSelectJurisdiction?: (jid: string) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const curId = data.jurisdiction?.jurisdiction_id;
  const series = data.csi_annual ?? [];
  const rawBench = data.city_benchmark ?? [];
  const bench = allowedJurisdictions?.size
    ? rawBench.filter((b) => allowedJurisdictions.has(b.jurisdiction_id))
    : rawBench;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="safety" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} Crime Severity Index vs Canada`}
          subtitle="Statistics Canada CSI (base 2006 = 100), violent vs non-violent trends."
          provenance={data.provenance.safety}
          theme={theme}
          csvRows={series as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="csi_overall" name={`${cityName} Overall CSI`} stroke={FUTURISTIC_COLORS.amber} strokeWidth={2.6} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="csi_violent" name="Violent CSI" stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="canada_csi" name="Canada Average" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2} strokeDasharray="5 4" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Toronto & GTA: Crime Severity Index"
          subtitle="Click any city bar to inspect its safety trend."
          provenance={data.provenance.safety}
          theme={theme}
          csvRows={bench as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bench} margin={{ top: 10, right: 16, left: 0, bottom: 42 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="city_name" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} angle={-32} textAnchor="end" interval={0} height={62} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar
                  dataKey="csi_overall"
                  name="Overall CSI"
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    const row = entry as unknown as { jurisdiction_id?: string };
                    if (row?.jurisdiction_id) onSelectJurisdiction?.(row.jurisdiction_id);
                  }}
                >
                  {bench.map((b) => (
                    <Cell
                      key={b.jurisdiction_id}
                      fill={b.jurisdiction_id === curId ? FUTURISTIC_COLORS.amber : FUTURISTIC_COLORS.rose}
                      opacity={b.jurisdiction_id === curId ? 1 : 0.72}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Toronto & GTA: Safety Comparison"
        subtitle="Statistics Canada Crime Severity Index (latest year)."
        provenance={data.provenance.safety}
        showImageExport={false}
        csvRows={bench as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>City</th>
                <th className="cd-num">Overall CSI</th>
                <th className="cd-num">Violent CSI</th>
                <th className="cd-num">Non-Violent CSI</th>
                <th className="cd-num">YoY Change</th>
              </tr>
            </thead>
            <tbody>
              {bench.map((b) => (
                <tr
                  key={b.jurisdiction_id}
                  className={`clickable${b.jurisdiction_id === curId ? ' selected' : ''}`}
                  onClick={() => onSelectJurisdiction?.(b.jurisdiction_id)}
                >
                  <td><strong>{b.city_name}, {b.province_code}</strong></td>
                  <td className="cd-num">{b.csi_overall != null ? b.csi_overall.toFixed(1) : '—'}</td>
                  <td className="cd-num">{b.csi_violent != null ? b.csi_violent.toFixed(1) : '—'}</td>
                  <td className="cd-num">{b.csi_non_violent != null ? b.csi_non_violent.toFixed(1) : '—'}</td>
                  <td className="cd-num">
                    {b.csi_yoy_pct != null ? `${b.csi_yoy_pct > 0 ? '+' : ''}${b.csi_yoy_pct.toFixed(1)}%` : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function OntarioFinancesMultiCityView({
  data,
  theme,
  allowedJurisdictions,
  onSelectJurisdiction,
}: {
  data: FinancesResponse;
  theme: DashboardTheme;
  allowedJurisdictions?: Set<string>;
  onSelectJurisdiction?: (jid: string) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const curId = data.jurisdiction?.jurisdiction_id;
  const firAnnual = data.fir_annual ?? [];
  const cats = data.fir_by_category ?? [];
  const rawBench = data.city_benchmark ?? [];
  const bench = allowedJurisdictions?.size
    ? rawBench.filter((b) => allowedJurisdictions.has(b.jurisdiction_id))
    : rawBench;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="finances" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName}: Revenues vs Expenses ($M)`}
          subtitle="Audited Ontario Financial Information Return (FIR) filings."
          provenance={data.provenance.operating}
          theme={theme}
          csvRows={firAnnual as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={firAnnual} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(v) => `$${formatCompactNumber(Number(v))}M`} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="revenues_m" name="Total Revenues ($M)" fill={FUTURISTIC_COLORS.emerald} radius={[4, 4, 0, 0]} />
                <Bar dataKey="expenses_m" name="Total Expenses ($M)" fill={FUTURISTIC_COLORS.indigo} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Toronto & GTA: Spending per Resident"
          subtitle="Click any municipality to view its municipal finance breakdown."
          provenance={data.provenance.operating}
          theme={theme}
          csvRows={bench as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bench} margin={{ top: 10, right: 16, left: 0, bottom: 38 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="city_name" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} angle={-28} textAnchor="end" interval={0} height={58} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(v) => `$${formatCompactNumber(Number(v))}`} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar
                  dataKey="spend_per_capita"
                  name="Spending / Resident ($)"
                  radius={[4, 4, 0, 0]}
                  cursor="pointer"
                  onClick={(entry) => {
                    const row = entry as unknown as { jurisdiction_id?: string };
                    if (row?.jurisdiction_id) onSelectJurisdiction?.(row.jurisdiction_id);
                  }}
                >
                  {bench.map((b) => (
                    <Cell
                      key={b.jurisdiction_id}
                      fill={b.jurisdiction_id === curId ? FUTURISTIC_COLORS.amber : FUTURISTIC_COLORS.emerald}
                      opacity={b.jurisdiction_id === curId ? 1 : 0.72}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`Service Expenses Breakdown: ${cityName}`}
          subtitle="Audited municipal operating expenses by service area ($ Millions)."
          provenance={data.provenance.operating}
          showImageExport={false}
          csvRows={cats as unknown as Record<string, unknown>[]}
        >
          <div className="cd-table-wrap">
            <table className="cd-table">
              <thead>
                <tr>
                  <th>Service Category</th>
                  <th className="cd-num">Expenses ($M)</th>
                </tr>
              </thead>
              <tbody>
                {cats.map((c) => (
                  <tr key={c.category}>
                    <td><strong>{c.category}</strong></td>
                    <td className="cd-num">${c.amount_m.toLocaleString()}M</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard
          title="Toronto & GTA Municipal Finances"
          subtitle="Latest annual audited financial report per municipality."
          provenance={data.provenance.operating}
          showImageExport={false}
          csvRows={bench as unknown as Record<string, unknown>[]}
        >
          <div className="cd-table-wrap">
            <table className="cd-table">
              <thead>
                <tr>
                  <th>Municipality</th>
                  <th className="cd-num">Year</th>
                  <th className="cd-num">Spend / Res</th>
                  <th className="cd-num">Tax / Res</th>
                </tr>
              </thead>
              <tbody>
                {bench.map((b) => (
                  <tr
                    key={b.jurisdiction_id}
                    className={`clickable${b.jurisdiction_id === curId ? ' selected' : ''}`}
                    onClick={() => onSelectJurisdiction?.(b.jurisdiction_id)}
                  >
                    <td><strong>{b.city_name}</strong></td>
                    <td className="cd-num">{b.year}</td>
                    <td className="cd-num">{b.spend_per_capita != null ? `$${b.spend_per_capita.toLocaleString()}` : '—'}</td>
                    <td className="cd-num">{b.tax_per_capita != null ? `$${b.tax_per_capita.toLocaleString()}` : '—'}</td>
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

// ---------------------------------------------------------------------------
// Phase ON-2 Deep Municipal Ward Views (Ottawa, Mississauga & Hamilton)
// ---------------------------------------------------------------------------

export function MunicipalParksWardView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: {
  data: ParksResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const metricValues: Record<number, number> = {};
  for (const w of data.by_ward) metricValues[w.ward_number] = w.parkland_pct;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="parks" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} Parkland Share by Ward`}
          subtitle="Click any ward polygon to filter parkland totals and categories."
          provenance={data.provenance.parks}
          showImageExport={false}
          csvRows={data.by_ward as unknown as Record<string, unknown>[]}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel="Parkland (%)"
            unitSuffix="%"
            colorRamp={['#052e16', '#10b981', '#a7f3d0']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`Parkland Hectares by Class: ${cityName}`}
          subtitle="Official municipal park inventory categorized by park type."
          provenance={data.provenance.parks}
          theme={theme}
          csvRows={data.by_class as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 310 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.by_class} layout="vertical" margin={{ top: 8, right: 20, left: 10, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} unit=" ha" />
                <YAxis type="category" dataKey="name" tick={axisTick} axisLine={false} tickLine={false} width={130} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="hectares" name="Hectares" fill={FUTURISTIC_COLORS.emerald} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`${cityName} Ward Parkland Scorecard`}
        subtitle="Click a row to focus the dashboard on that ward."
        provenance={data.provenance.parks}
        showImageExport={false}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Ward</th>
                <th className="cd-num">Parks</th>
                <th className="cd-num">Parkland (ha)</th>
                <th className="cd-num">Land Area (km2)</th>
                <th className="cd-num">Parkland %</th>
              </tr>
            </thead>
            <tbody>
              {data.by_ward.map((w) => (
                <tr
                  key={w.ward_number}
                  className={`clickable${selectedWard === w.ward_number ? ' selected' : ''}`}
                  onClick={() => onSelectWard(selectedWard === w.ward_number ? null : w.ward_number)}
                >
                  <td><strong>Ward {w.ward_number}: {w.ward_name}</strong></td>
                  <td className="cd-num">{w.green_space_count.toLocaleString()}</td>
                  <td className="cd-num">{w.parkland_ha.toLocaleString()}</td>
                  <td className="cd-num">{w.area_km2.toFixed(1)}</td>
                  <td className="cd-num">{w.parkland_pct.toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function MunicipalRoadsCyclingView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: {
  data: RoadsResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const metricValues: Record<number, number> = {};
  for (const w of data.by_ward) metricValues[w.ward_number] = Number(w.km ?? 0);
  const byType = data.by_type ?? [];

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="roads" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} Cycling & Bikeways by Ward`}
          subtitle="Click any ward polygon to cross-filter network totals."
          provenance={data.provenance.cycling}
          showImageExport={false}
          csvRows={data.by_ward as unknown as Record<string, unknown>[]}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel="Cycling Network (km)"
            unitSuffix=" km"
            colorRamp={['#0c2d5e', '#06b6d4', '#a5f3fc']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`Network Length by Facility Type: ${cityName}`}
          subtitle="Total kilometres of official bikeways, lanes, and multi-use paths."
          provenance={data.provenance.cycling}
          theme={theme}
          csvRows={byType as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 310 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={byType} layout="vertical" margin={{ top: 8, right: 20, left: 10, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} unit=" km" />
                <YAxis type="category" dataKey="name" tick={axisTick} axisLine={false} tickLine={false} width={140} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="km" name="Kilometres" fill={FUTURISTIC_COLORS.cyan} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`${cityName} Ward Cycling Scorecard`}
        subtitle="Click a row to filter to that ward."
        provenance={data.provenance.cycling}
        showImageExport={false}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Ward</th>
                <th className="cd-num">Segments</th>
                <th className="cd-num">Total Length (km)</th>
                <th className="cd-num">Area (km2)</th>
              </tr>
            </thead>
            <tbody>
              {data.by_ward.map((w) => (
                <tr
                  key={w.ward_number}
                  className={`clickable${selectedWard === w.ward_number ? ' selected' : ''}`}
                  onClick={() => onSelectWard(selectedWard === w.ward_number ? null : w.ward_number)}
                >
                  <td><strong>Ward {w.ward_number}: {w.ward_name}</strong></td>
                  <td className="cd-num">{Number(w.segments ?? 0).toLocaleString()}</td>
                  <td className="cd-num">{Number(w.km ?? 0).toFixed(1)}</td>
                  <td className="cd-num">{w.area_km2 != null ? w.area_km2.toFixed(1) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function MunicipalEducationLibrariesView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: {
  data: EducationResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const cityName = data.jurisdiction?.name || 'City';
  const byWard = data.by_ward ?? [];
  const assets = data.assets ?? [];
  const metricValues: Record<number, number> = {};
  for (const w of byWard) metricValues[w.ward_number] = w.total_assets;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="education" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} Libraries & Civic Assets by Ward`}
          subtitle="Click any ward polygon to filter facilities below."
          provenance={data.provenance.facilities}
          showImageExport={false}
          csvRows={byWard as unknown as Record<string, unknown>[]}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel="Civic Assets"
            colorRamp={['#1e1b4b', '#8b5cf6', '#ddd6fe']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`${cityName} Ward Breakdown`}
          subtitle="Official libraries, schools, recreation, and emergency sites."
          provenance={data.provenance.facilities}
          showImageExport={false}
          csvRows={byWard as unknown as Record<string, unknown>[]}
        >
          <div className="cd-table-wrap">
            <table className="cd-table">
              <thead>
                <tr>
                  <th>Ward</th>
                  <th className="cd-num">Libraries</th>
                  <th className="cd-num">Schools</th>
                  <th className="cd-num">Rec</th>
                  <th className="cd-num">Total</th>
                </tr>
              </thead>
              <tbody>
                {byWard.map((w) => (
                  <tr
                    key={w.ward_number}
                    className={`clickable${selectedWard === w.ward_number ? ' selected' : ''}`}
                    onClick={() => onSelectWard(selectedWard === w.ward_number ? null : w.ward_number)}
                  >
                    <td><strong>W{w.ward_number}: {w.ward_name}</strong></td>
                    <td className="cd-num">{w.libraries}</td>
                    <td className="cd-num">{w.schools}</td>
                    <td className="cd-num">{w.recreation}</td>
                    <td className="cd-num">{w.total_assets}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`Mapped Facility Directory (${assets.length} shown)`}
        subtitle={`Official ${cityName} public facilities directory.`}
        provenance={data.provenance.facilities}
        showImageExport={false}
        csvRows={assets as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Facility</th>
                <th>Type</th>
                <th>Address</th>
                <th className="cd-num">Ward</th>
              </tr>
            </thead>
            <tbody>
              {assets.slice(0, 80).map((a) => (
                <tr key={a.asset_id}>
                  <td><strong>{a.name}</strong></td>
                  <td>{a.category}</td>
                  <td>{a.address || '—'}</td>
                  <td className="cd-num">{a.ward_number != null ? `W${a.ward_number}` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}

export function MunicipalInfra311View({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: {
  data: InfrastructureResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const byType = data.by_type ?? [];
  const metricValues: Record<number, number> = {};
  for (const w of data.by_ward) metricValues[w.ward_number] = w.requests_311;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="infrastructure" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} 311 Service Requests by Ward`}
          subtitle="Click any ward polygon to filter request types and monthly volume."
          provenance={data.provenance.requests_311}
          showImageExport={false}
          csvRows={data.by_ward as unknown as Record<string, unknown>[]}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel="311 Requests"
            colorRamp={['#0c2d5e', '#06b6d4', '#a5f3fc']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`Top 311 Request Categories: ${cityName}`}
          subtitle="Current-year official service requests by category."
          provenance={data.provenance.requests_311}
          theme={theme}
          csvRows={byType as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 310 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={byType.slice(0, 10)} layout="vertical" margin={{ top: 8, right: 20, left: 10, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} tickFormatter={(v) => formatCompactNumber(Number(v))} />
                <YAxis type="category" dataKey="name" tick={axisTick} axisLine={false} tickLine={false} width={145} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="total" name="Requests" fill={FUTURISTIC_COLORS.indigo} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`${cityName} Monthly 311 Volume`}
        subtitle="Total vs open service requests logged per month."
        provenance={data.provenance.requests_311}
        theme={theme}
        csvRows={data.sr_monthly as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 240 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.sr_monthly} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="period" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(v) => formatCompactNumber(Number(v))} />
              <Tooltip {...tooltipStyle} cursor={barCursor} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="total" name="Total Requests" fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
              <Bar dataKey="open" name="Open Requests" fill={FUTURISTIC_COLORS.amber} radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>
    </>
  );
}

type GtaOverviewMetricKey = 'parkland_pct' | 'cycling_km' | 'transit_stops' | 'civic_assets';

const GTA_OVERVIEW_METRICS: Array<{
  key: GtaOverviewMetricKey;
  label: string;
  unit: string;
  ramp: [string, string, string];
}> = [
  { key: 'parkland_pct', label: 'Parkland Share (%)', unit: '%', ramp: ['#064e3b', '#10b981', '#a7f3d0'] },
  { key: 'cycling_km', label: 'Cycling Network (km)', unit: ' km', ramp: ['#0c4a6e', '#06b6d4', '#a5f3fc'] },
  { key: 'transit_stops', label: 'Transit Stops', unit: ' stops', ramp: ['#312e81', '#818cf8', '#e0e7ff'] },
  { key: 'civic_assets', label: 'Schools, Libraries & Rec', unit: '', ramp: ['#78350f', '#f59e0b', '#fef3c7'] },
];

export function MunicipalOverviewPanel({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
  onSelectPillar,
}: {
  data: OverviewResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  onSelectPillar: (pillar: DashboardPillar) => void;
}) {
  const [mapMetric, setMapMetric] = useState<GtaOverviewMetricKey>('parkland_pct');
  const cityName = data.jurisdiction?.name || 'City';
  const rows: GtaWardScorecardRow[] = data.gta_ward_scorecard ?? [];
  const activeMeta = GTA_OVERVIEW_METRICS.find((m) => m.key === mapMetric) ?? GTA_OVERVIEW_METRICS[0];
  const metricValues: Record<number, number> = {};
  for (const r of rows) {
    metricValues[r.ward_number] = Number(r[mapMetric] ?? 0);
  }
  const hasTransit = rows.some((r) => r.transit_stops > 0);
  const quickLinks: Array<{ id: DashboardPillar; label: string }> = [
    { id: 'parks', label: 'Parks & Trails' },
    { id: 'roads', label: 'Roads & Cycling' },
    ...(hasTransit ? [{ id: 'transit' as DashboardPillar, label: 'Transit Network' }] : []),
    { id: 'education', label: 'Schools & Community' },
    { id: 'housing', label: 'Housing & Rents' },
    { id: 'hospitals', label: 'Hospitals & ER' },
    { id: 'safety', label: 'Safety' },
    { id: 'finances', label: 'City Budget' },
  ];

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard
            key={kpi.id}
            kpi={kpi}
            pillar={kpi.pillar ?? 'climate'}
            onClick={() => onSelectPillar(kpi.pillar ?? 'climate')}
          />
        ))}
      </div>

      <ChartCard
        title={`${cityName} Live Civic Sections`}
        subtitle="Jump directly to any verified local or regional dataset for this municipality."
        provenance={data.provenance}
        showImageExport={false}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {quickLinks.map((q) => (
            <button
              key={q.id}
              type="button"
              className="cd-btn cd-btn-sm"
              onClick={() => onSelectPillar(q.id)}
            >
              {q.label}
            </button>
          ))}
        </div>
      </ChartCard>

      <div className="cd-grid-2">
        <ChartCard
          title={`${cityName} Ward Map: ${activeMeta.label}`}
          subtitle="Switch metric or click any ward polygon to cross-filter the dashboard."
          provenance={data.provenance}
          showImageExport={false}
        >
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
            {GTA_OVERVIEW_METRICS.map((m) => (
              <button
                key={m.key}
                type="button"
                className={`cd-btn cd-btn-sm${mapMetric === m.key ? ' cd-btn-accent' : ''}`}
                onClick={() => setMapMetric(m.key)}
              >
                {m.label}
              </button>
            ))}
          </div>
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel={activeMeta.label}
            unitSuffix={activeMeta.unit}
            colorRamp={activeMeta.ramp}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`${cityName} Ward Scorecard (${rows.length} Wards)`}
          subtitle="Verified ward parkland, cycling network, transit stops, and local civic assets."
          provenance={data.provenance}
          showImageExport={false}
          csvRows={rows as unknown as Record<string, unknown>[]}
        >
          <div className="cd-table-wrap">
            <table className="cd-table" data-testid="gta-ward-scorecard-table">
              <thead>
                <tr>
                  <th>Ward</th>
                  <th className="cd-num">Parkland</th>
                  <th className="cd-num">Cycling</th>
                  <th className="cd-num">Transit Stops</th>
                  <th className="cd-num">Civic Assets</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr
                    key={r.ward_number}
                    className={`clickable${selectedWard === r.ward_number ? ' selected' : ''}`}
                    onClick={() => onSelectWard(selectedWard === r.ward_number ? null : r.ward_number)}
                  >
                    <td>
                      <strong>Ward {r.ward_number}: {r.ward_name}</strong>
                    </td>
                    <td className="cd-num">{r.parkland_pct.toFixed(1)}% ({r.park_count})</td>
                    <td className="cd-num">{r.cycling_km.toFixed(1)} km</td>
                    <td className="cd-num">{r.transit_stops > 0 ? r.transit_stops.toLocaleString() : '—'}</td>
                    <td className="cd-num">{r.civic_assets.toLocaleString()}</td>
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

export function MunicipalTransitView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: {
  data: TransitResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const cityName = data.jurisdiction?.name || 'City';
  const agency = data.agency_name || `${cityName} Transit`;
  const byWard = data.by_ward ?? [];
  const topRoutes = data.gta_top_routes ?? [];
  const metricValues: Record<number, number> = {};
  for (const w of byWard) metricValues[w.ward_number] = Number(w.stop_count ?? 0);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="transit" />
        ))}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`${agency}: Stops by Ward`}
          subtitle="Click a ward polygon to inspect transit stop distribution."
          provenance={data.provenance.transit}
          showImageExport={false}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            metricValues={metricValues}
            metricLabel="Transit Stops"
            unitSuffix=" stops"
            colorRamp={['#1e1b4b', '#6366f1', '#c7d2fe']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title={`Top Scheduled Routes: ${agency}`}
          subtitle="Official GTFS scheduled weekly/period trips by route."
          provenance={data.provenance.transit}
          theme={theme}
          csvRows={topRoutes as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={topRoutes.slice(0, 12)}
                layout="vertical"
                margin={{ top: 8, right: 20, left: 10, bottom: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} tickFormatter={(v) => formatCompactNumber(Number(v))} />
                <YAxis type="category" dataKey="route_short_name" tick={axisTick} axisLine={false} tickLine={false} width={58} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="trip_count" name="Scheduled Trips" fill={FUTURISTIC_COLORS.indigo} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`${agency} Route Schedule Directory`}
        subtitle="Verified GTFS routes ranked by scheduled trip frequency."
        provenance={data.provenance.transit}
        showImageExport={false}
        csvRows={topRoutes as unknown as Record<string, unknown>[]}
      >
        <div className="cd-table-wrap">
          <table className="cd-table" data-testid="gta-transit-routes-table">
            <thead>
              <tr>
                <th>Route</th>
                <th>Corridor / Name</th>
                <th>Mode</th>
                <th className="cd-num">Scheduled Trips</th>
              </tr>
            </thead>
            <tbody>
              {topRoutes.map((r) => (
                <tr key={r.route_id || `${r.route_short_name}-${r.route_long_name}`}>
                  <td><strong>{r.route_short_name || r.route_id}</strong></td>
                  <td>{r.route_long_name || '—'}</td>
                  <td>{r.route_type_label || 'Bus'}</td>
                  <td className="cd-num">{r.trip_count != null ? r.trip_count.toLocaleString() : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
