/**
 * City Finances Pillar — Toronto Approved Operating Budget (Expenses & Revenues)
 * alongside the 10-Year Capital Plan.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { getBreakpointsForPillar } from './civicBreakpoints';
import { ContinuityNotesStrip } from './ContinuityNotesStrip';
import {
  FUTURISTIC_COLORS,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getTooltipStyle,
} from './chartFormat';
import { KpiCard } from './KpiCard';
import type { DashboardTheme, FinancesResponse } from './dashboardTypes';

interface FinancesViewProps {
  data: FinancesResponse;
  theme: DashboardTheme;
}

export function FinancesView({ data, theme }: FinancesViewProps) {
  const [search, setSearch] = useState('');
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const filteredPrograms = useMemo(() => {
    const rows = data.operating_by_program ?? [];
    const q = search.trim().toLowerCase();
    return q ? rows.filter((r) => r.program.toLowerCase().includes(q)) : rows;
  }, [data.operating_by_program, search]);

  const focusYear = data.scope.focus_year ?? 2026;

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="finances" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('finances')} />

      <div className="cd-grid-2">
        <ChartCard
          title="Approved Operating Budget Trajectory (2019–2026)"
          subtitle="Gross operating expenditures alongside subsidies/user fees and total revenues ($ Billions)."
          provenance={data.provenance.operating}
          theme={theme}
          csvRows={data.operating_annual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-operating-budget-annual.csv"
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.operating_annual ?? []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} unit="B" />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="gross_expenses_b" name="Gross Operating ($B)" fill={FUTURISTIC_COLORS.indigo} radius={[4, 4, 0, 0]} />
                <Bar dataKey="net_tax_supported_b" name="Subsidies & User Fees ($B)" fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
                <Bar dataKey="revenue_offsets_b" name="Total Revenues ($B)" fill={FUTURISTIC_COLORS.emerald} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title={`Top Operating Programs (${focusYear})`}
          subtitle="Largest city services and agencies by approved gross operating expenditure ($ Millions)."
          provenance={data.provenance.operating}
          theme={theme}
          csvRows={data.operating_by_program as unknown as Record<string, unknown>[]}
          csvFilename={`toronto-operating-programs-${focusYear}.csv`}
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={(data.operating_by_program ?? []).slice(0, 10)}
                layout="vertical"
                margin={{ top: 6, right: 18, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} unit="M" />
                <YAxis type="category" dataKey="program" width={155} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="expenses_m" name="Gross Expenditure ($M)" fill={FUTURISTIC_COLORS.amber} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title={`Operating Spend by Expenditure Category (${focusYear})`}
          subtitle="Salaries & benefits, contracted services, transfers, and debt/capital contributions ($ Millions)."
          provenance={data.provenance.operating}
          theme={theme}
          csvRows={data.operating_by_category as unknown as Record<string, unknown>[]}
          csvFilename={`toronto-operating-categories-${focusYear}.csv`}
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data.operating_by_category ?? []}
                layout="vertical"
                margin={{ top: 6, right: 18, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} unit="M" />
                <YAxis type="category" dataKey="category_name" width={145} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="amount_m" name="Amount ($M)" fill={FUTURISTIC_COLORS.violet} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="10-Year Capital Plan Allocations (2026–2035)"
          subtitle="Multi-year infrastructure, transit, housing, and water capital program totals ($ Millions)."
          provenance={data.provenance.capital}
          theme={theme}
          csvRows={data.capital_by_program as unknown as Record<string, unknown>[]}
          csvFilename="toronto-10yr-capital-programs.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={(data.capital_by_program ?? []).slice(0, 10)}
                layout="vertical"
                margin={{ top: 6, right: 18, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} unit="M" />
                <YAxis type="category" dataKey="program_name" width={155} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="total_m" name="10-Year Capital ($M)" fill={FUTURISTIC_COLORS.cyan} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`All Operating Budget Programs (${focusYear})`}
        subtitle={`${filteredPrograms.length} city programs and agencies with gross spend, non-tax revenue offsets & net requirement.`}
        provenance={data.provenance.operating}
        showImageExport={false}
        csvRows={filteredPrograms as unknown as Record<string, unknown>[]}
        csvFilename={`toronto-operating-table-${focusYear}.csv`}
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Filter programs…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>City Program / Agency</th>
                <th className="cd-num">Gross Spend ($M)</th>
                <th className="cd-num">Revenue Offsets ($M)</th>
                <th className="cd-num">Net Tax / Rate ($M)</th>
              </tr>
            </thead>
            <tbody>
              {filteredPrograms.map((p) => (
                <tr key={p.program}>
                  <td><strong>{p.program}</strong></td>
                  <td className="cd-num">${p.expenses_m.toLocaleString()}M</td>
                  <td className="cd-num">${p.revenue_m.toLocaleString()}M</td>
                  <td className="cd-num">${p.net_m.toLocaleString()}M</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
