/**
 * Childcare, Schools & Libraries Pillar — Licensed Childcare & CWELCC ($10/day),
 * Toronto School Locations, and Toronto Public Library Branches & Usage.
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
import type { CivicMapFocusTarget, DashboardMeta, DashboardTheme, EducationResponse, GeoLevel } from './dashboardTypes';

interface EducationViewProps {
  data: EducationResponse;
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

type EduMapMode = 'childcare' | 'schools' | 'libraries';

export function EducationView({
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
}: EducationViewProps) {
  const show3dBtn = Boolean(onInspectIn3D && (!TWIN_COMING_SOON || TWIN_EXTERNAL_URL));
  const showActionsCol = Boolean(onInspectOnMap || show3dBtn);
  const [mapMode, setMapMode] = useState<EduMapMode>('childcare');
  const [search, setSearch] = useState('');

  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardValues = useMemo(() => {
    const out: Record<number, number> = {};
    if (mapMode === 'childcare') {
      for (const w of data.childcare_by_ward ?? []) out[w.ward_number] = w.total_spaces;
    } else if (mapMode === 'schools') {
      for (const w of data.schools_by_ward ?? []) out[w.ward_number] = w.schools;
    } else {
      for (const w of data.libraries_by_ward ?? []) out[w.ward_number] = w.branches;
    }
    return out;
  }, [data.childcare_by_ward, data.schools_by_ward, data.libraries_by_ward, mapMode]);

  const nbhdValues = useMemo(() => {
    const out: Record<string, number> = {};
    if (mapMode === 'childcare') {
      for (const n of data.childcare_by_neighbourhood ?? []) out[n.neighbourhood_name] = n.total_spaces;
    } else if (mapMode === 'schools') {
      for (const n of data.schools_by_neighbourhood ?? []) out[n.neighbourhood_name] = n.schools;
    } else {
      for (const n of data.libraries_by_neighbourhood ?? []) out[n.neighbourhood_name] = n.branches;
    }
    return out;
  }, [data.childcare_by_neighbourhood, data.schools_by_neighbourhood, data.libraries_by_neighbourhood, mapMode]);

  const filteredCentres = useMemo(() => {
    const rows = data.centres_table ?? [];
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.address.toLowerCase().includes(q) ||
        (c.neighbourhood_name || '').toLowerCase().includes(q) ||
        c.auspice.toLowerCase().includes(q)
    );
  }, [data.centres_table, search]);

  const mapConfig =
    mapMode === 'childcare'
      ? { label: 'Licensed Childcare Spaces', ramp: ['#ede9fe', '#8b5cf6', '#4c1d95'] as [string, string, string] }
      : mapMode === 'schools'
        ? { label: 'Schools', ramp: ['#dbeafe', '#3b82f6', '#1e3a8a'] as [string, string, string] }
        : { label: 'TPL Library Branches', ramp: ['#d1fae5', '#10b981', '#065f46'] as [string, string, string] };

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="education" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('education')} />

      <div className="cd-grid-map-side">
        <ChartCard
          title="Childcare, Schools & TPL Branches Map"
          subtitle="Click any ward or neighbourhood to filter licensed childcare centres, schools, and library usage."
          provenance={data.provenance.childcare}
          showImageExport={false}
          headerRight={
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <div className="cd-seg-toggle">
                <button type="button" className={`cd-seg-btn${mapMode === 'childcare' ? ' active' : ''}`} onClick={() => setMapMode('childcare')}>Childcare</button>
                <button type="button" className={`cd-seg-btn${mapMode === 'schools' ? ' active' : ''}`} onClick={() => setMapMode('schools')}>Schools</button>
                <button type="button" className={`cd-seg-btn${mapMode === 'libraries' ? ' active' : ''}`} onClick={() => setMapMode('libraries')}>Libraries</button>
              </div>
              <div className="cd-seg-toggle">
                <button type="button" className={`cd-seg-btn${geoLevel === 'ward' ? ' active' : ''}`} onClick={() => onGeoLevelChange('ward')}>25 Wards</button>
                <button type="button" className={`cd-seg-btn${geoLevel === 'neighbourhood' ? ' active' : ''}`} onClick={() => onGeoLevelChange('neighbourhood')}>158 Nbhds</button>
              </div>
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
            points={data.map_points ?? []}
            metricLabel={mapConfig.label}
            colorRamp={mapConfig.ramp}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Childcare Capacity by Age Group & Operator Type"
          subtitle="Licensed capacity from infant (<18m) to school-age alongside public/non-profit vs commercial mix."
          provenance={data.provenance.childcare}
          theme={theme}
          csvRows={data.childcare_age_breakdown as unknown as Record<string, unknown>[]}
          csvFilename="toronto-childcare-age-groups.csv"
        >
          <div style={{ width: '100%', height: 190 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.childcare_age_breakdown ?? []} margin={{ top: 8, right: 14, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="group" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="spaces" name="Licensed Spaces" fill={FUTURISTIC_COLORS.violet} radius={[5, 5, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div style={{ width: '100%', height: 150, marginTop: 6 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.childcare_by_auspice ?? []} layout="vertical" margin={{ top: 4, right: 14, left: 8, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="auspice" width={135} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="spaces" name="Spaces" fill={FUTURISTIC_COLORS.emerald} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Toronto Public Library Visits & Circulation (Annual)"
          subtitle="Annual branch visits and item circulation across filtered branches."
          provenance={data.provenance.library_usage}
          theme={theme}
          csvRows={data.library_annual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-library-annual-usage.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.library_annual ?? []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {getBreakpointsForPillar('education').map((bp, idx) => {
                  const xVal = resolveBreakpointX(bp, (data.library_annual ?? []).map((d) => d.year), 'year_num');
                  if (xVal == null) return null;
                  return (
                    <ReferenceLine
                      key={bp.id}
                      x={xVal}
                      stroke="rgba(56, 189, 248, 0.72)"
                      strokeDasharray="4 4"
                      label={{ value: bp.shortLabel, position: 'insideTopRight', dy: 2 + (idx % 2) * 14, fill: '#38bdf8', fontSize: 9 }}
                    />
                  );
                })}
                <Line type="monotone" dataKey="circulation" name="Annual Circulation" stroke={FUTURISTIC_COLORS.cyan} strokeWidth={2.4} dot={{ r: 3 }} />
                <Line type="monotone" dataKey="visits" name="Annual Visits" stroke={FUTURISTIC_COLORS.emerald} strokeWidth={2.4} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Schools Breakdown by Type"
          subtitle="Public, Catholic, French & Private schools inside the selected area."
          provenance={data.provenance.schools}
          theme={theme}
          csvRows={data.schools_by_type as unknown as Record<string, unknown>[]}
          csvFilename="toronto-schools-by-type.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.schools_by_type ?? []} layout="vertical" margin={{ top: 8, right: 18, left: 10, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} />
                <YAxis type="category" dataKey="school_type" width={145} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="schools" name="Schools" fill={FUTURISTIC_COLORS.amber} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Licensed Childcare & CWELCC ($10/day) Directory"
        subtitle={`${filteredCentres.length} centres matched. Search by centre name, street, auspice, or neighbourhood.`}
        provenance={data.provenance.childcare}
        showImageExport={false}
        csvRows={filteredCentres as unknown as Record<string, unknown>[]}
        csvFilename="toronto-childcare-directory.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search childcare centre, street, or neighbourhood…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Centre Name</th>
                <th>Address</th>
                <th>Area</th>
                <th>Auspice</th>
                <th>CWELCC</th>
                <th className="cd-num">Infant</th>
                <th className="cd-num">Toddler</th>
                <th className="cd-num">Total Spaces</th>
                {showActionsCol && <th className="cd-num">View</th>}
              </tr>
            </thead>
            <tbody>
              {filteredCentres.slice(0, 120).map((c) => (
                <tr key={c.centre_id}>
                  <td><strong>{c.name}</strong></td>
                  <td>{c.address}</td>
                  <td>{c.neighbourhood_name ? `${c.neighbourhood_name} (W${c.ward_number ?? '—'})` : c.ward_number ? `Ward ${c.ward_number}` : '—'}</td>
                  <td>{c.auspice}</td>
                  <td>
                    <span className={`cd-badge ${c.cwelcc_flag ? 'good' : ''}`}>
                      {c.cwelcc_flag ? '$10/day Enrolled' : 'Not Enrolled'}
                    </span>
                  </td>
                  <td className="cd-num">{c.igspace}</td>
                  <td className="cd-num">{c.tgspace}</td>
                  <td className="cd-num"><strong>{c.totspace}</strong></td>
                  {showActionsCol && (
                    <td className="cd-num">
                      {c.lon != null && c.lat != null ? (
                        <span className="cd-row-actions">
                          {onInspectOnMap && (
                            <button
                              type="button"
                              className="cd-row-map-btn"
                              data-testid="row-view-map-btn"
                              onClick={() =>
                                onInspectOnMap({
                                  lon: c.lon!,
                                  lat: c.lat!,
                                  label: c.name,
                                  layer: 'childcare',
                                  ward: c.ward_number,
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
                                  lon: c.lon!,
                                  lat: c.lat!,
                                  label: c.name,
                                  ward: c.ward_number,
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
