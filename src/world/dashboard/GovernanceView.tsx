/**
 * Governance & Service Equity Pillar — City Council Roll-Call Voting,
 * Lobbyist Registry Subject Activity & 25-Ward 311 Closure Equity.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { getBreakpointsForPillar } from './civicBreakpoints';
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
import type { DashboardMeta, DashboardTheme, GovernanceResponse } from './dashboardTypes';

interface GovernanceViewProps {
  data: GovernanceResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
}

export function GovernanceView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
}: GovernanceViewProps) {
  const [search, setSearch] = useState('');
  const [termFilter, setTermFilter] = useState<string>('2022-2026');

  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardClosureValues = useMemo(() => {
    const out: Record<number, number> = {};
    for (const w of data.ward_311_equity ?? []) out[w.ward_number] = w.closure_rate_pct;
    return out;
  }, [data.ward_311_equity]);

  const terms = useMemo(() => {
    const set = new Set<string>();
    for (const m of data.council_members ?? []) set.add(m.term);
    return Array.from(set);
  }, [data.council_members]);

  const filteredMembers = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data.council_members ?? []).filter((m) => {
      if (termFilter !== 'all' && m.term !== termFilter) return false;
      if (q && !m.councillor_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data.council_members, termFilter, search]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="governance" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('governance')} />

      <div className="cd-grid-map-side">
        <ChartCard
          title="Ward 311 Service Closure Equity (%)"
          subtitle="Percentage of 311 requests marked Completed/Closed/Cancelled across all 25 wards."
          provenance={data.provenance.requests_311}
          showImageExport={false}
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            geoLevel="ward"
            metricValues={wardClosureValues}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            metricLabel="311 Closure Rate"
            unitSuffix="%"
            colorRamp={['#fef3c7', '#0ea5e9', '#10b981']}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Top Lobbied Subject Matters"
          subtitle="City of Toronto Lobbyist Registry communications logged by subject category."
          provenance={data.provenance.lobbyist}
          theme={theme}
          csvRows={data.lobbyist_subjects as unknown as Record<string, unknown>[]}
          csvFilename="toronto-lobbyist-subjects.csv"
        >
          <div style={{ width: '100%', height: 345 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={(data.lobbyist_subjects ?? []).slice(0, 12)}
                layout="vertical"
                margin={{ top: 6, right: 16, left: 10, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="subject_category" width={145} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="communication_count" name="Logged Communications" fill={FUTURISTIC_COLORS.indigo} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Annual Council Motions & Voting Attendance"
          subtitle="Recorded City Council roll-call motions and member ballot attendance rate (%)."
          provenance={data.provenance.council}
          theme={theme}
          csvRows={data.council_annual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-council-votes-annual.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.council_annual ?? []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="yes_ballots" name="Yes Ballots" stackId="v" fill={FUTURISTIC_COLORS.emerald} />
                <Bar dataKey="no_ballots" name="No Ballots" stackId="v" fill={FUTURISTIC_COLORS.amber} />
                <Bar dataKey="absent_ballots" name="Absent" stackId="v" fill={FUTURISTIC_COLORS.crimson} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Annual Lobbyist Registrations & Communications"
          subtitle="Subject-matter filings and logged lobbying communications since 2016."
          provenance={data.provenance.lobbyist}
          theme={theme}
          csvRows={data.lobbyist_annual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-lobbyist-annual.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.lobbyist_annual ?? []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Line type="monotone" dataKey="communications" name="Communications" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2.4} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="registrations" name="New Filings" stroke={FUTURISTIC_COLORS.violet} strokeWidth={2.2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="City Council Roll-Call Voting Record by Member"
        subtitle={`${filteredMembers.length} councillor-term records from City Clerk's official roll-call log.`}
        provenance={data.provenance.council}
        showImageExport={false}
        csvRows={filteredMembers as unknown as Record<string, unknown>[]}
        csvFilename="toronto-council-member-votes.csv"
        headerRight={
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <select
              className="cd-select"
              aria-label="Filter council term"
              value={termFilter}
              onChange={(e) => setTermFilter(e.target.value)}
            >
              <option value="all">All Terms</option>
              {terms.map((t) => (
                <option key={t} value={t}>Term {t}</option>
              ))}
            </select>
            <input
              type="search"
              className="cd-search-input"
              placeholder="Search councillor…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Councillor / Mayor</th>
                <th>Term</th>
                <th className="cd-num">Total Ballots</th>
                <th className="cd-num">Yes</th>
                <th className="cd-num">No</th>
                <th className="cd-num">Absent</th>
                <th className="cd-num">Vote Attendance</th>
              </tr>
            </thead>
            <tbody>
              {filteredMembers.map((m) => (
                <tr key={`${m.term}:${m.councillor_name}`}>
                  <td><strong>{m.councillor_name}</strong></td>
                  <td><span className="cd-badge">{m.term}</span></td>
                  <td className="cd-num">{m.total_votes.toLocaleString()}</td>
                  <td className="cd-num">{m.yes_votes.toLocaleString()}</td>
                  <td className="cd-num">{m.no_votes.toLocaleString()}</td>
                  <td className="cd-num">{m.absent_votes.toLocaleString()}</td>
                  <td className="cd-num">
                    <span className={`cd-badge ${m.attendance_pct >= 85 ? 'good' : m.attendance_pct >= 70 ? 'info' : 'warn'}`}>
                      {m.attendance_pct.toFixed(1)}%
                    </span>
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
