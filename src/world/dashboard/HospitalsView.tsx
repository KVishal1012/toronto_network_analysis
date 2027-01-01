/**
 * Hospitals & Health Pillar — Official Ontario Health ER Wait Times,
 * MOHSERLO Providers, EMS Response Time Standards & Hospital Directory.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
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
import { TWIN_COMING_SOON, TWIN_EXTERNAL_URL } from '../edition';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { CivicMapFocusTarget, DashboardMeta, DashboardTheme, GeoLevel, HospitalsResponse } from './dashboardTypes';

const TYPE_COLORS = [
  FUTURISTIC_COLORS.crimson,
  FUTURISTIC_COLORS.cyan,
  FUTURISTIC_COLORS.teal,
  FUTURISTIC_COLORS.amber,
  FUTURISTIC_COLORS.violet,
  '#64748b',
];

const FACILITY_LABELS: Record<string, string> = {
  hospital: 'Hospital',
  ambulance_station: 'Ambulance Station',
  community_health: 'Community Health',
  clinic: 'Clinic',
  ltc: 'Long-Term Care',
  other: 'Other',
};

type ErMetricKey = 'pia_mean_hrs' | 'low_mean_hrs' | 'nah_mean_hrs' | 'admit_mean_hrs';

const ER_METRICS: Record<
  ErMetricKey,
  {
    label: string;
    short: string;
    benchmarkKey: 'PIA' | 'L' | 'NAH' | 'A';
    torTrendKey: 'toronto_pia' | 'toronto_l' | 'toronto_nah' | 'toronto_a';
    onTrendKey: 'ontario_pia' | 'ontario_l' | 'ontario_nah' | 'ontario_a';
    color: string;
  }
> = {
  pia_mean_hrs: {
    label: 'Time to See a Doctor',
    short: 'Doctor Wait',
    benchmarkKey: 'PIA',
    torTrendKey: 'toronto_pia',
    onTrendKey: 'ontario_pia',
    color: FUTURISTIC_COLORS.crimson,
  },
  low_mean_hrs: {
    label: 'Minor Visits Total Stay (4h Target)',
    short: 'Minor Visits',
    benchmarkKey: 'L',
    torTrendKey: 'toronto_l',
    onTrendKey: 'ontario_l',
    color: FUTURISTIC_COLORS.cyan,
  },
  nah_mean_hrs: {
    label: 'Urgent Visits Total Stay (8h Target)',
    short: 'Urgent Visits',
    benchmarkKey: 'NAH',
    torTrendKey: 'toronto_nah',
    onTrendKey: 'ontario_nah',
    color: FUTURISTIC_COLORS.amber,
  },
  admit_mean_hrs: {
    label: 'Admitted Patients Total Stay (8h Target)',
    short: 'Admitted Stay',
    benchmarkKey: 'A',
    torTrendKey: 'toronto_a',
    onTrendKey: 'ontario_a',
    color: FUTURISTIC_COLORS.violet,
  },
};

interface HospitalsViewProps {
  data: HospitalsResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
  onInspectOnMap?: (target: CivicMapFocusTarget) => void;
  onInspectIn3D?: (target: { lon: number; lat: number; label: string; ward?: number | null }) => void;
}

export function HospitalsView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
  onInspectOnMap,
  onInspectIn3D,
}: HospitalsViewProps) {
  const show3dBtn = Boolean(onInspectIn3D && (!TWIN_COMING_SOON || TWIN_EXTERNAL_URL));
  const showActionsCol = Boolean(onInspectOnMap || show3dBtn);
  const [search, setSearch] = useState('');
  const [erMetric, setErMetric] = useState<ErMetricKey>('pia_mean_hrs');
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.by_ward) rec[w.ward_number] = w.total;
    return rec;
  }, [data.by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.total;
    return rec;
  }, [data.by_neighbourhood]);

  const filteredFacilities = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q
      ? data.facilities.filter(
          (f) =>
            f.name.toLowerCase().includes(q) ||
            f.facility_type.toLowerCase().includes(q) ||
            (f.address || '').toLowerCase().includes(q)
        )
      : data.facilities;
  }, [data.facilities, search]);

  const er = data.er_wait_times;
  const erInfo = ER_METRICS[erMetric];
  const benchObj = er?.ontario_benchmark?.[erInfo.benchmarkKey];
  const erBarData = useMemo(() => {
    if (!er?.hospitals_latest) return [];
    return [...er.hospitals_latest]
      .filter((h) => h[erMetric] != null)
      .sort((a, b) => Number(b[erMetric] ?? 0) - Number(a[erMetric] ?? 0))
      .map((h) => ({
        ...h,
        short_name: h.org_name
          .replace('Scarborough Health - ', 'SHN ')
          .replace('Unity Health - ', '')
          .replace('UHN - ', 'UHN ')
          .replace('Sinai Health - ', '')
          .replace('William Osler - ', '')
          .replace('Trillium Health - ', 'THP ')
          .replace(' Hospital', ''),
        val: Number(h[erMetric] ?? 0),
      }));
  }, [er, erMetric]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="hospitals" />)}
      </div>

      {er && er.hospitals_latest.length > 0 && (
        <>
          {er.scope_note && (
            <div className="cd-note-banner">ℹ️ {er.scope_note}</div>
          )}
          <div className="cd-grid-2">
            <ChartCard
              title={`Toronto Hospital ER Wait Times (${er.latest_period ?? 'Latest'})`}
              subtitle={`${erInfo.label} · Click bar to filter hospital's ward`}
              provenance={er.provenance ?? undefined}
              theme={theme}
              csvRows={er.hospitals_latest as unknown as Record<string, unknown>[]}
              csvFilename={`toronto-er-wait-times-${er.latest_period ?? 'latest'}.csv`}
              headerRight={
                <select
                  className="cd-select"
                  aria-label="Select ER wait time indicator"
                  value={erMetric}
                  onChange={(e) => setErMetric(e.target.value as ErMetricKey)}
                >
                  {Object.entries(ER_METRICS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.short}
                    </option>
                  ))}
                </select>
              }
            >
              <div style={{ width: '100%', height: 360 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={erBarData} layout="vertical" margin={{ left: 10, right: 20, top: 22, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                    <XAxis type="number" unit="h" tick={axisTick} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="short_name" width={168} tick={axisTickSmall} axisLine={false} tickLine={false} />
                    <Tooltip {...tooltipStyle} cursor={barCursor} formatter={(v) => [`${Number(v ?? 0).toFixed(1)} hrs`, erInfo.short]} />
                    {benchObj?.mean_hrs != null && (
                      <ReferenceLine
                        x={benchObj.mean_hrs}
                        stroke={theme === 'dark' ? '#22d3ee' : '#0f766e'}
                        strokeDasharray="4 4"
                        label={{
                          value: `Ontario Avg ${benchObj.mean_hrs}h`,
                          fill: theme === 'dark' ? '#22d3ee' : '#0f766e',
                          fontSize: 10.5,
                          fontWeight: 600,
                          position: 'top',
                          dy: -4,
                        }}
                      />
                    )}
                    <Bar
                      dataKey="val"
                      name={erInfo.short}
                      radius={[0, 6, 6, 0]}
                      cursor="pointer"
                      onClick={(entry) => {
                        const p = (entry as { payload?: { ward_number?: number | null } })?.payload;
                        const wn = p?.ward_number;
                        if (wn != null) onSelectWard(selectedWard === wn ? null : wn);
                      }}
                    >
                      {erBarData.map((row) => (
                        <Cell
                          key={row.org_id}
                          fill={selectedWard === row.ward_number ? FUTURISTIC_COLORS.amber : erInfo.color}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            <ChartCard
              title={`ER Wait Trend vs Ontario Benchmark (${erInfo.short})`}
              subtitle={`Monthly mean hours across ${er.toronto_summary.reporting_eds} Toronto EDs vs Province (${er.toronto_summary.total_monthly_visits.toLocaleString()} monthly visits).`}
              provenance={er.provenance ?? undefined}
              theme={theme}
              csvRows={er.monthly_trend as unknown as Record<string, unknown>[]}
              csvFilename="toronto-vs-ontario-er-trend.csv"
            >
              <div style={{ width: '100%', height: 360 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={er.monthly_trend} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                    <defs>
                      <filter id="glow-hosp-er" x="-15%" y="-15%" width="130%" height="130%">
                        <feGaussianBlur stdDeviation="2.2" result="blur" />
                        <feMerge>
                          <feMergeNode in="blur" />
                          <feMergeNode in="SourceGraphic" />
                        </feMerge>
                      </filter>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                    <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={16} />
                    <YAxis unit="h" tick={axisTick} axisLine={false} tickLine={false} />
                    <Tooltip {...tooltipStyle} cursor={lineCursor} formatter={(v) => [`${Number(v ?? 0).toFixed(2)} hrs`]} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey={erInfo.torTrendKey} name="Toronto ED Avg" stroke={erInfo.color} strokeWidth={2.6} dot={{ r: 2.5 }} activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }} filter={theme === 'dark' ? 'url(#glow-hosp-er)' : undefined} />
                    <Line type="monotone" dataKey={erInfo.onTrendKey} name="Ontario Avg" stroke={FUTURISTIC_COLORS.teal} strokeWidth={2.2} strokeDasharray="5 3" dot={{ r: 2 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          </div>

          <ChartCard
            title={`Toronto Emergency Departments Comparison (${er.latest_period ?? 'Latest'})`}
            subtitle="Monthly Ontario Health emergency room wait times, target completion rates, and patient visits."
            provenance={er.provenance ?? undefined}
            showImageExport={false}
            csvRows={er.hospitals_latest as unknown as Record<string, unknown>[]}
            csvFilename={`toronto-er-scorecard-${er.latest_period ?? 'latest'}.csv`}
          >
            <div className="cd-table-wrap">
              <table className="cd-table">
                <thead>
                  <tr>
                    <th>Hospital Emergency Department</th>
                    <th>Ward</th>
                    <th className="cd-num">Avg Doctor Wait</th>
                    <th className="cd-num">90% Seen Within</th>
                    <th className="cd-num">Minor ≤ 4h</th>
                    <th className="cd-num">Urgent ≤ 8h</th>
                    <th className="cd-num">Admitted Avg</th>
                    <th className="cd-num">Monthly Visits</th>
                  </tr>
                </thead>
                <tbody>
                  {er.hospitals_latest.map((h) => (
                    <tr
                      key={h.org_id}
                      className={h.ward_number ? 'clickable' : undefined}
                      onClick={() => {
                        if (h.ward_number) onSelectWard(selectedWard === h.ward_number ? null : h.ward_number);
                      }}
                    >
                      <td style={{ fontWeight: 600 }}>{h.org_name}</td>
                      <td>{h.ward_number ? `W${h.ward_number}` : '—'}</td>
                      <td className="cd-num">{h.pia_mean_hrs != null ? `${h.pia_mean_hrs}h` : '—'}</td>
                      <td className="cd-num">{h.pia_p90_hrs != null ? `${h.pia_p90_hrs}h` : '—'}</td>
                      <td className="cd-num">{h.low_pct_target != null ? `${h.low_pct_target}%` : '—'}</td>
                      <td className="cd-num">{h.nah_pct_target != null ? `${h.nah_pct_target}%` : '—'}</td>
                      <td className="cd-num">{h.admit_mean_hrs != null ? `${h.admit_mean_hrs}h` : '—'}</td>
                      <td className="cd-num">{h.pia_cases != null ? h.pia_cases.toLocaleString() : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </>
      )}

      <div className="cd-grid-2">
        <ChartCard
          title="911 Ambulance Response On-Time Rate (%)"
          subtitle={
            data.highlighted_year
              ? `Annual compliance (2016–2024) vs 75% target · highlighting ${data.highlighted_year}.`
              : 'Annual performance (2016–2024) vs Ontario 75% target for life-threatening calls.'
          }
          provenance={data.provenance.ems_rt}
          theme={theme}
          csvRows={data.ems_response_trend as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.ems_response_trend} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <filter id="glow-hosp-ems" x="-15%" y="-15%" width="130%" height="130%">
                    <feGaussianBlur stdDeviation="2.2" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis domain={[40, 100]} unit="%" tick={axisTick} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <ReferenceLine y={75} stroke={FUTURISTIC_COLORS.crimson} strokeDasharray="4 4" label={{ value: '75% Target', fill: FUTURISTIC_COLORS.crimson, fontSize: 10, position: 'insideBottomLeft' }} />
                {data.highlighted_year && (
                  <ReferenceLine x={data.highlighted_year} stroke={FUTURISTIC_COLORS.amber} strokeDasharray="4 4" label={{ value: String(data.highlighted_year), fill: FUTURISTIC_COLORS.amber, fontSize: 10, position: 'top' }} />
                )}
                <Line type="monotone" dataKey="CTAS_1" name="Life-Threatening (8 min)" stroke={FUTURISTIC_COLORS.crimson} strokeWidth={2.4} dot={{ r: 2.5 }} activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }} filter={theme === 'dark' ? 'url(#glow-hosp-ems)' : undefined} />
                <Line type="monotone" dataKey="CTAS_2" name="Emergency (10 min)" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2.2} dot={{ r: 2.5 }} activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }} />
                <Line type="monotone" dataKey="SCA" name="Cardiac Arrest (6 min)" stroke={FUTURISTIC_COLORS.teal} strokeWidth={2.2} dot={{ r: 2.5 }} activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Ambulance Calls & Hospital Transports"
          subtitle={
            data.highlighted_year
              ? `Annual emergency calls & transports · highlighting ${data.highlighted_year}.`
              : 'Annual Toronto Paramedic Services emergency calls and hospital transports.'
          }
          provenance={data.provenance.prehospital}
          theme={theme}
          csvRows={data.prehospital_trend as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.prehospital_trend}>
                <defs>
                  <linearGradient id="holo-hosp-calls" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.96} />
                    <stop offset="100%" stopColor="#9f1239" stopOpacity={0.5} />
                  </linearGradient>
                  <linearGradient id="holo-hosp-trans" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.96} />
                    <stop offset="100%" stopColor="#1d4ed8" stopOpacity={0.5} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {data.highlighted_year && (
                  <ReferenceLine x={data.highlighted_year} stroke={FUTURISTIC_COLORS.amber} strokeDasharray="4 4" />
                )}
                <Bar dataKey="requests" name="Ambulance Calls" fill="url(#holo-hosp-calls)" radius={[6, 6, 0, 0]}>
                  {data.prehospital_trend.map((entry) => (
                    <Cell
                      key={`req-${entry.year}`}
                      fill={data.highlighted_year && entry.year === data.highlighted_year ? FUTURISTIC_COLORS.amber : 'url(#holo-hosp-calls)'}
                    />
                  ))}
                </Bar>
                <Bar dataKey="transports" name="Hospital Transports" fill="url(#holo-hosp-trans)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Hospitals, Clinics & Ambulance Stations Map"
          subtitle="Ontario Ministry of Health & Toronto Paramedic Services locations."
          provenance={data.provenance.mohserlo}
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
            metricLabel="Health Facilities"
            colorRamp={['#fce7f3', '#ec4899', '#831843']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Health Facilities by Category"
          subtitle="Ontario Ministry of Health & Toronto Paramedics breakdown."
          provenance={data.provenance.mohserlo}
          theme={theme}
          csvRows={data.by_type as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.by_type.map((d) => ({ ...d, displayName: FACILITY_LABELS[d.name] || d.name }))}
                  dataKey="value"
                  nameKey="displayName"
                  innerRadius={60}
                  outerRadius={94}
                  paddingAngle={3}
                  stroke="none"
                >
                  {data.by_type.map((_, i) => <Cell key={i} fill={TYPE_COLORS[i % TYPE_COLORS.length]} />)}
                </Pie>
                <Tooltip {...tooltipStyle} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Health Facilities by Ward"
        subtitle="Click any ward bar to cross-filter."
        provenance={data.provenance.mohserlo}
        theme={theme}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 240 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}>
              <defs>
                <linearGradient id="holo-hosp-ward" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={FUTURISTIC_COLORS.rose} stopOpacity={0.96} />
                  <stop offset="100%" stopColor="#9f1239" stopOpacity={0.5} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} />
              <Tooltip {...tooltipStyle} cursor={barCursor} />
              <Bar
                dataKey="total"
                name="Health Sites"
                radius={[6, 6, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? FUTURISTIC_COLORS.amber : 'url(#holo-hosp-ward)'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <ChartCard
        title="Hospitals, Ambulance Stations & Community Health Directory"
        subtitle={`${filteredFacilities.length} facilities shown.`}
        provenance={data.provenance.mohserlo}
        showImageExport={false}
        csvRows={filteredFacilities as unknown as Record<string, unknown>[]}
        csvFilename="toronto-health-facilities.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search hospital or address…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Facility Name</th>
                <th>Type</th>
                <th>Group / Class</th>
                <th>Address</th>
                <th>Ward</th>
                {showActionsCol && <th className="cd-num">View</th>}
              </tr>
            </thead>
            <tbody>
              {filteredFacilities.map((f) => (
                <tr key={f.facility_id}>
                  <td style={{ fontWeight: 600 }}>{f.name}</td>
                  <td>
                    <span className={`cd-badge ${f.facility_type === 'hospital' ? 'high' : f.facility_type === 'ambulance_station' ? 'medium' : 'info'}`}>
                      {FACILITY_LABELS[f.facility_type] || f.facility_type.replace('_', ' ')}
                    </span>
                  </td>
                  <td>{f.hospital_group || '—'}</td>
                  <td>{f.address || '—'}</td>
                  <td>{f.ward_number ? `W${f.ward_number}` : '—'}</td>
                  {showActionsCol && (
                    <td className="cd-num">
                      {f.lon != null && f.lat != null ? (
                        <span className="cd-row-actions">
                          {onInspectOnMap && (
                            <button
                              type="button"
                              className="cd-row-map-btn"
                              data-testid="row-view-map-btn"
                              onClick={() =>
                                onInspectOnMap({
                                  lon: f.lon,
                                  lat: f.lat,
                                  label: f.name,
                                  layer: 'hospitals_er',
                                  ward: f.ward_number,
                                })
                              }
                            >
                              Map ↗
                            </button>
                          )}
                          {show3dBtn && onInspectIn3D && (
                            <button
                              type="button"
                              className="cd-row-3d-btn"
                              data-testid="row-view-3d-btn"
                              onClick={() =>
                                onInspectIn3D({
                                  lon: f.lon,
                                  lat: f.lat,
                                  label: f.name,
                                  ward: f.ward_number,
                                })
                              }
                            >
                              3D ↗
                            </button>
                          )}
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
