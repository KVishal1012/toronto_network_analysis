/**
 * Housing & Shelter Pillar — Shelter System Flow, Affordable Housing Pipeline & Social Stock.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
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
import { TWIN_COMING_SOON, TWIN_EXTERNAL_URL } from '../edition';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { CivicMapFocusTarget, DashboardMeta, DashboardTheme, GeoLevel, HousingResponse } from './dashboardTypes';

interface HousingViewProps {
  data: HousingResponse;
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

export function HousingView({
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
}: HousingViewProps) {
  const show3dBtn = Boolean(onInspectIn3D && (!TWIN_COMING_SOON || TWIN_EXTERNAL_URL));
  const showActionsCol = Boolean(onInspectOnMap || show3dBtn);
  const [search, setSearch] = useState('');
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardValues = useMemo(() => {
    const out: Record<number, number> = {};
    for (const w of data.pipeline_by_ward) out[w.ward_number] = w.affordable_homes;
    return out;
  }, [data.pipeline_by_ward]);

  const nbhdValues = useMemo(() => {
    const out: Record<string, number> = {};
    for (const n of data.pipeline_by_neighbourhood) out[n.neighbourhood_name] = n.affordable_homes;
    return out;
  }, [data.pipeline_by_neighbourhood]);

  const filteredProjects = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q
      ? data.projects_table.filter(
          (p) =>
            p.address.toLowerCase().includes(q) ||
            p.status.toLowerCase().includes(q) ||
            (p.neighbourhood_name || '').toLowerCase().includes(q)
        )
      : data.projects_table;
  }, [data.projects_table, search]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="housing" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('housing')} />

      <div className="cd-grid-2">
        <ChartCard
          title="Toronto Shelter System Flow (Monthly)"
          subtitle="Citywide actively homeless count alongside monthly moves to permanent housing & new intake."
          provenance={data.provenance.shelter}
          theme={theme}
          csvRows={data.shelter_monthly as unknown as Record<string, unknown>[]}
          csvFilename="toronto-shelter-system-flow.csv"
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.shelter_monthly} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="period" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={26} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {getBreakpointsForPillar('housing').map((bp, idx) => {
                  const xVal = resolveBreakpointX(
                    bp,
                    data.shelter_monthly.map((d) => d.period),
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
                <Line type="monotone" dataKey="actively_homeless" name="Actively Homeless" stroke={FUTURISTIC_COLORS.violet} strokeWidth={2.5} dot={false} />
                <Line type="monotone" dataKey="newly_identified" name="Newly Identified" stroke={FUTURISTIC_COLORS.amber} strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="moved_to_housing" name="Moved to Housing" stroke={FUTURISTIC_COLORS.emerald} strokeWidth={2.2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Affordable Housing Pipeline by Status"
          subtitle="Net new affordable homes approved & completed across pipeline stages."
          provenance={data.provenance.pipeline}
          theme={theme}
          csvRows={data.pipeline_by_status as unknown as Record<string, unknown>[]}
          csvFilename="toronto-affordable-pipeline-status.csv"
        >
          <div style={{ width: '100%', height: 285 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.pipeline_by_status.slice(0, 8)} layout="vertical" margin={{ top: 8, right: 20, left: 10, bottom: 4 }}>
                <defs>
                  <linearGradient id="grad-hsg-pipe" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor={FUTURISTIC_COLORS.violet} stopOpacity={0.78} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.96} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={135} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="affordable_homes" name="Affordable Homes" fill="url(#grad-hsg-pipe)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Affordable Housing Pipeline Map"
          subtitle="Approved & recently completed affordable rental housing projects across Toronto."
          provenance={data.provenance.pipeline}
          showImageExport={false}
          headerRight={
            <div className="cd-seg-toggle">
              <button
                type="button"
                className={`cd-seg-btn${geoLevel === 'ward' ? ' active' : ''}`}
                onClick={() => onGeoLevelChange('ward')}
              >
                25 Wards
              </button>
              <button
                type="button"
                className={`cd-seg-btn${geoLevel === 'neighbourhood' ? ' active' : ''}`}
                onClick={() => onGeoLevelChange('neighbourhood')}
              >
                158 Neighbourhoods
              </button>
            </div>
          }
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            neighbourhoodsGeoJson={meta.neighbourhoods_geojson}
            geoLevel={geoLevel}
            metricValues={wardValues}
            neighbourhoodMetricValues={nbhdValues}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            metricLabel="Affordable Homes in Pipeline"
            colorRamp={['#f3e8ff', '#a855f7', '#6b21a8']}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Active Subsidized & Affordable Stock"
          subtitle="Quarterly City of Toronto inventory of subsidized & affordable rental units."
          provenance={data.provenance.social}
          theme={theme}
          csvRows={data.social_quarterly as unknown as Record<string, unknown>[]}
          csvFilename="toronto-active-social-housing.csv"
        >
          <div style={{ width: '100%', height: 345 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.social_quarterly} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="grad-hsg-sub" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.indigo} stopOpacity={0.04} />
                  </linearGradient>
                  <linearGradient id="grad-hsg-aff" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.emerald} stopOpacity={0.55} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.emerald} stopOpacity={0.04} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="quarter" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} minTickGap={18} />
                <YAxis tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="subsidized_units" name="Subsidized Units" stroke={FUTURISTIC_COLORS.indigo} strokeWidth={2.2} fill="url(#grad-hsg-sub)" />
                <Area type="monotone" dataKey="affordable_units" name="Affordable Units" stroke={FUTURISTIC_COLORS.emerald} strokeWidth={2.2} fill="url(#grad-hsg-aff)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Affordable Housing Pipeline Projects"
        subtitle={`${filteredProjects.length} projects from Toronto Housing Secretariat pipeline.`}
        showImageExport={false}
        csvRows={filteredProjects as unknown as Record<string, unknown>[]}
        csvFilename="toronto-affordable-housing-projects.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search address, status, or neighbourhood…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Project / Address</th>
                <th>Status</th>
                <th>Area</th>
                <th className="cd-num">Affordable</th>
                <th className="cd-num">RGI</th>
                <th className="cd-num">Supportive</th>
                {showActionsCol && <th className="cd-num">View</th>}
              </tr>
            </thead>
            <tbody>
              {filteredProjects.map((p) => (
                <tr key={p.project_id}>
                  <td>{p.address}</td>
                  <td><span className="cd-badge info">{p.status}</span></td>
                  <td>
                    {p.neighbourhood_name
                      ? `${p.neighbourhood_name}${p.ward_number ? ` (W${p.ward_number})` : ''}`
                      : p.ward_number
                        ? `Ward ${p.ward_number}`
                        : '—'}
                  </td>
                  <td className="cd-num">{p.affordable_homes.toLocaleString()}</td>
                  <td className="cd-num">{p.rgi_homes.toLocaleString()}</td>
                  <td className="cd-num">{p.supportive_homes.toLocaleString()}</td>
                  {showActionsCol && (
                    <td className="cd-num">
                      {p.lon != null && p.lat != null ? (
                        <span className="cd-row-actions">
                          {onInspectOnMap && (
                            <button
                              type="button"
                              className="cd-row-map-btn"
                              data-testid="row-view-map-btn"
                              onClick={() =>
                                onInspectOnMap({
                                  lon: p.lon!,
                                  lat: p.lat!,
                                  label: p.address,
                                  layer: 'affordable_housing',
                                  ward: p.ward_number,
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
                                  lon: p.lon!,
                                  lat: p.lat!,
                                  label: p.address,
                                  ward: p.ward_number,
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
              {filteredProjects.length === 0 && (
                <tr>
                  <td colSpan={showActionsCol ? 7 : 6} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>
                    No affordable housing projects in this filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
