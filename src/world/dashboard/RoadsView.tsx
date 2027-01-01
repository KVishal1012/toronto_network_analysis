/**
 * Roads Pillar — Vision Zero KSI Collisions, Vulnerable Road Users, ASE Cameras & Live Closures.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useMemo, useState } from 'react';
import { Camera, RefreshCw } from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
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
import { dashboardApi } from './dashboardApi';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type {
  CivicMapFocusTarget,
  DashboardMeta,
  DashboardTheme,
  GeoLevel,
  RoadsResponse,
  TrafficCameraItem,
} from './dashboardTypes';

interface RoadsViewProps {
  data: RoadsResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
  onInspectOnMap?: (target: CivicMapFocusTarget) => void;
  onInspectIn3D?: (target: { lon: number; lat: number; label: string }) => void;
}

export function RoadsView({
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
}: RoadsViewProps) {
  const show3dBtn = Boolean(onInspectIn3D && (!TWIN_COMING_SOON || TWIN_EXTERNAL_URL));
  const showActionsCol = Boolean(onInspectOnMap || show3dBtn);
  const [search, setSearch] = useState('');
  const [cameras, setCameras] = useState<TrafficCameraItem[]>([]);
  const [camSearch, setCamSearch] = useState('');
  const [selectedCamId, setSelectedCamId] = useState<string>('');
  const [camTick, setCamTick] = useState(() => Date.now());
  const [camError, setCamError] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    dashboardApi
      .getTrafficCameras(undefined, 350, ctrl.signal)
      .then((res) => {
        setCameras(res.rows || []);
        if (res.rows?.length && !selectedCamId) {
          const yongeCam = res.rows.find((c) => c.name.toLowerCase().includes('yonge') && c.name.toLowerCase().includes('eglinton'));
          setSelectedCamId((yongeCam || res.rows[0]).camera_id);
        }
      })
      .catch(() => {
        /* Camera feed optional on offline runs */
      });
    return () => ctrl.abort();
  }, []);

  const filteredCameras = useMemo(() => {
    const q = camSearch.trim().toLowerCase();
    if (!q) return cameras;
    return cameras.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.main_road || '').toLowerCase().includes(q) ||
        (c.cross_road || '').toLowerCase().includes(q) ||
        (c.district || '').toLowerCase().includes(q)
    );
  }, [cameras, camSearch]);

  const activeCamera = useMemo(
    () => cameras.find((c) => c.camera_id === selectedCamId) || filteredCameras[0] || cameras[0] || null,
    [cameras, filteredCameras, selectedCamId]
  );
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const lineCursor = getLineCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);
  const singleYear =
    data.scope.year_from != null &&
    data.scope.year_to != null &&
    data.scope.year_from === data.scope.year_to
      ? data.scope.year_from
      : null;
  const useMonthly = Boolean(singleYear && data.monthly_trend && data.monthly_trend.length > 0);
  const seriesData = useMemo(
    () =>
      (useMonthly ? (data.monthly_trend ?? []) : data.annual_trend).map((row) => ({
        periodLabel: 'month' in row ? row.month : String(row.year),
        fatal: row.fatal,
        non_fatal: row.non_fatal,
        pedestrian: row.pedestrian,
        cyclist: row.cyclist,
        automobile: row.automobile,
        motorcycle: row.motorcycle,
      })),
    [useMonthly, data.monthly_trend, data.annual_trend]
  );
  const xKey = 'periodLabel';

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.by_ward) rec[w.ward_number] = w.ksi_count ?? 0;
    return rec;
  }, [data.by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.ksi_count;
    return rec;
  }, [data.by_neighbourhood]);

  const filteredClosures = useMemo(() => {
    const q = search.trim().toLowerCase();
    return q
      ? data.closures_table.filter(
          (c) => c.name.toLowerCase().includes(q) || c.road_class.toLowerCase().includes(q) || c.impact.toLowerCase().includes(q)
        )
      : data.closures_table;
  }, [data.closures_table, search]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="roads" />)}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('roads')} />

      <div className="cd-grid-2">
        <ChartCard
          title={singleYear ? `Serious & Fatal Collisions in ${singleYear} (Monthly)` : 'Serious & Fatal Collisions by Year'}
          subtitle={singleYear ? `Monthly breakdown of serious injury and fatal collisions across Toronto in ${singleYear}.` : 'Annual serious injury and fatal collisions across Toronto.'}
          provenance={data.provenance.ksi}
          theme={theme}
          csvRows={seriesData as unknown as Record<string, unknown>[]}
          csvFilename={singleYear ? `toronto-ksi-${singleYear}-monthly.csv` : 'toronto-ksi-annual-trend.csv'}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={seriesData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <filter id="glow-roads" x="-15%" y="-15%" width="130%" height="130%">
                    <feGaussianBlur stdDeviation="2.2" result="blur" />
                    <feMerge>
                      <feMergeNode in="blur" />
                      <feMergeNode in="SourceGraphic" />
                    </feMerge>
                  </filter>
                  <linearGradient id="grad-roads-nonfatal" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.48} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.cyan} stopOpacity={0.03} />
                  </linearGradient>
                  <linearGradient id="grad-roads-fatal" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.62} />
                    <stop offset="95%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.08} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey={xKey} tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={lineCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {!useMonthly &&
                  getBreakpointsForPillar('roads').map((bp, idx) => {
                    const xVal = resolveBreakpointX(
                      bp,
                      seriesData.map((d) => d.periodLabel),
                      'year_str'
                    );
                    if (xVal == null) return null;
                    return (
                      <ReferenceLine
                        key={bp.id}
                        x={xVal}
                        stroke="rgba(251, 191, 36, 0.72)"
                        strokeDasharray="4 4"
                        label={{
                          value: bp.shortLabel,
                          position: 'insideTopRight',
                          dy: 2 + (idx % 2) * 14,
                          fill: '#fbbf24',
                          fontSize: 9.5,
                        }}
                      />
                    );
                  })}
                <Area
                  type="monotone"
                  dataKey="non_fatal"
                  stackId="1"
                  name="Non-Fatal Injury"
                  stroke={FUTURISTIC_COLORS.cyan}
                  strokeWidth={2.4}
                  fill="url(#grad-roads-nonfatal)"
                  activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }}
                />
                <Area
                  type="monotone"
                  dataKey="fatal"
                  stackId="1"
                  name="Fatal"
                  stroke={FUTURISTIC_COLORS.crimson}
                  strokeWidth={2.4}
                  fill="url(#grad-roads-fatal)"
                  filter={theme === 'dark' ? 'url(#glow-roads)' : undefined}
                  activeDot={{ r: 5, stroke: '#ffffff', strokeWidth: 1.5 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title={singleYear ? `Road Users Involved in ${singleYear} (Monthly)` : 'Collisions by Road User Involved'}
          subtitle={singleYear ? `Monthly collisions involving pedestrians, cyclists, or motorcycles in ${singleYear}.` : 'Annual count involving pedestrians, cyclists, motorcycles, or automobiles.'}
          provenance={data.provenance.ksi}
          theme={theme}
          csvRows={seriesData as unknown as Record<string, unknown>[]}
          csvFilename={singleYear ? `toronto-ksi-road-users-${singleYear}-monthly.csv` : 'toronto-ksi-road-users.csv'}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={seriesData} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey={xKey} tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="pedestrian" stackId="u" name="Pedestrian" fill={FUTURISTIC_COLORS.crimson} />
                <Bar dataKey="cyclist" stackId="u" name="Cyclist" fill={FUTURISTIC_COLORS.cyan} />
                <Bar dataKey="motorcycle" stackId="u" name="Motorcycle" fill={FUTURISTIC_COLORS.amber} radius={[5, 5, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Collisions & Road Closures Map"
          subtitle="Shaded by serious collision counts with live road closure locations."
          provenance={data.provenance.ksi}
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
            metricLabel="Serious Collisions"
            colorRamp={['#fee2e2', '#ef4444', '#7f1d1d']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Current Road Closures by Impact"
          subtitle="Live City of Toronto road closures and construction feed."
          theme={theme}
          csvRows={data.restrictions_by_severity as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 180 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.restrictions_by_severity} layout="vertical" margin={{ left: 20, right: 16 }}>
                <defs>
                  <linearGradient id="holo-roads-sev" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#ea580c" stopOpacity={0.65} />
                    <stop offset="100%" stopColor="#fbbf24" stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={90} tick={axisTick} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="value" fill="url(#holo-roads-sev)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div style={{ width: '100%', height: 160, marginTop: 8 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.restrictions_by_road_class} layout="vertical" margin={{ left: 20, right: 16 }}>
                <defs>
                  <linearGradient id="holo-roads-class" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#2563eb" stopOpacity={0.65} />
                    <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={110} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="value" fill="url(#holo-roads-class)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Serious & Fatal Collisions by Ward"
        subtitle="Click any ward bar to filter."
        provenance={data.provenance.ksi}
        theme={theme}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 270 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}
              margin={{ top: 8, right: 16, left: 0, bottom: 0 }}
            >
              <defs>
                <linearGradient id="holo-roads-ward-bar" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={FUTURISTIC_COLORS.crimson} stopOpacity={0.96} />
                  <stop offset="100%" stopColor="#9f1239" stopOpacity={0.55} />
                </linearGradient>
                <linearGradient id="holo-roads-ward-fatal" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={FUTURISTIC_COLORS.amber} stopOpacity={0.96} />
                  <stop offset="100%" stopColor="#b45309" stopOpacity={0.55} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} cursor={barCursor} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar
                dataKey="ksi_count"
                name="Serious Collisions"
                radius={[6, 6, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell
                    key={w.ward_number}
                    fill={selectedWard === w.ward_number ? FUTURISTIC_COLORS.amber : 'url(#holo-roads-ward-bar)'}
                  />
                ))}
              </Bar>
              <Bar dataKey="fatal_count" name="Fatal Collisions" fill="url(#holo-roads-ward-fatal)" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      {(data.cycling_summary || data.traffic_volumes) && (
        <div className="cd-grid-2">
          {data.cycling_summary && (
            <ChartCard
              title="Cycling Network by Infrastructure Type"
              subtitle={`${data.cycling_summary.total_km.toLocaleString()} km across ${data.cycling_summary.segments.toLocaleString()} designated segments`}
              provenance={data.provenance.cycling}
              theme={theme}
              csvRows={data.cycling_summary.by_type as unknown as Record<string, unknown>[]}
              csvFilename="toronto-cycling-network.csv"
            >
              <div style={{ width: '100%', height: 270 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.cycling_summary.by_type.slice(0, 8)} layout="vertical" margin={{ left: 16, right: 20 }}>
                    <defs>
                      <linearGradient id="holo-roads-cycling" x1="0" y1="0" x2="1" y2="0">
                        <stop offset="0%" stopColor="#059669" stopOpacity={0.62} />
                        <stop offset="100%" stopColor="#34d399" stopOpacity={0.98} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                    <XAxis type="number" unit=" km" tick={axisTick} axisLine={false} tickLine={false} />
                    <YAxis type="category" dataKey="name" width={145} tick={axisTickSmall} axisLine={false} tickLine={false} />
                    <Tooltip {...tooltipStyle} cursor={barCursor} formatter={(v) => [`${Number(v ?? 0).toFixed(1)} km`, 'Bikeway Length']} />
                    <Bar dataKey="km" name="Length (km)" fill="url(#holo-roads-cycling)" radius={[0, 6, 6, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          )}

          {data.traffic_volumes && (
            <ChartCard
              title="Midblock Traffic Volumes & Vehicle Speeds"
              subtitle={`${data.traffic_volumes.total_sites.toLocaleString()} count stations · Avg ${data.traffic_volumes.avg_daily_vol.toLocaleString()} vehicles/day${data.traffic_volumes.avg_speed != null ? ` · Avg ${data.traffic_volumes.avg_speed} km/h` : ''}`}
              provenance={data.provenance.traffic_volumes}
              theme={theme}
              showImageExport={false}
              csvRows={data.traffic_volumes.busiest_corridors as unknown as Record<string, unknown>[]}
              csvFilename="toronto-traffic-volumes.csv"
            >
              <div className="cd-table-wrap" style={{ maxHeight: 270 }}>
                <table className="cd-table">
                  <thead>
                    <tr>
                      <th>Road Corridor / Segment</th>
                      <th className="cd-num">Daily Vehicles</th>
                      <th className="cd-num">Avg Speed</th>
                      <th className="cd-num">Typical Fast (85th)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.traffic_volumes.busiest_corridors.slice(0, 10).map((c) => (
                      <tr key={c.count_id}>
                        <td>{c.location_name}</td>
                        <td className="cd-num">{c.avg_daily_vol.toLocaleString()}</td>
                        <td className="cd-num">{c.avg_speed != null ? `${c.avg_speed} km/h` : '—'}</td>
                        <td className="cd-num">{c.p85_speed != null ? `${c.p85_speed} km/h` : '—'}</td>
                      </tr>
                    ))}
                    {data.traffic_volumes.busiest_corridors.length === 0 && (
                      <tr><td colSpan={4} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>No traffic volume stations in this filter.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
        </div>
      )}

      <ChartCard
        title="Live Traffic Cameras"
        subtitle={
          cameras.length > 0
            ? `${cameras.length.toLocaleString()} City of Toronto intersections · select a camera to inspect the current official snapshot.`
            : 'Loading City of Toronto traffic monitoring cameras…'
        }
        showImageExport={false}
        headerRight={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              type="search"
              className="cd-search-input"
              placeholder="Filter intersection…"
              value={camSearch}
              onChange={(e) => setCamSearch(e.target.value)}
            />
            {activeCamera && (
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                onClick={() => {
                  setCamError(false);
                  setCamTick(Date.now());
                }}
              >
                <RefreshCw size={12} /> Refresh Feed
              </button>
            )}
          </div>
        }
      >
        <div className="cd-cam-viewer" data-testid="traffic-cameras-viewer">
          <div className="cd-cam-list">
            <select
              className="cd-select"
              style={{ maxWidth: '100%', width: '100%' }}
              aria-label="Select Toronto traffic camera"
              value={activeCamera?.camera_id || ''}
              onChange={(e) => {
                setCamError(false);
                setSelectedCamId(e.target.value);
                setCamTick(Date.now());
              }}
            >
              {filteredCameras.slice(0, 120).map((c) => (
                <option key={c.camera_id} value={c.camera_id}>
                  {c.name} {c.district ? `(${c.district})` : ''}
                </option>
              ))}
            </select>
            <div className="cd-cam-pills">
              {filteredCameras.slice(0, 8).map((c) => (
                <button
                  key={c.camera_id}
                  type="button"
                  className={`cd-ask-pill${activeCamera?.camera_id === c.camera_id ? ' active' : ''}`}
                  onClick={() => {
                    setCamError(false);
                    setSelectedCamId(c.camera_id);
                    setCamTick(Date.now());
                  }}
                >
                  <Camera size={11} style={{ verticalAlign: '-1px', marginRight: 4 }} />
                  {c.name}
                </button>
              ))}
            </div>
            {activeCamera && (
              <div className="cd-cam-meta">
                <span><strong>Intersection:</strong> {activeCamera.name}</span>
                <span><strong>District:</strong> {activeCamera.district || 'City of Toronto'}</span>
                <span><strong>Corridors:</strong> {[activeCamera.main_road, activeCamera.cross_road].filter(Boolean).join(' / ') || 'Toronto Arterial'}</span>
              </div>
            )}
          </div>

          <div className="cd-cam-frame">
            {activeCamera && !camError ? (
              <img
                src={`/v1/civic/traffic-cameras/${encodeURIComponent(activeCamera.camera_id)}/snapshot.jpg?t=${camTick}`}
                alt={`Live traffic camera view at ${activeCamera.name}`}
                onError={() => setCamError(true)}
              />
            ) : (
              <div className="cd-cam-placeholder">
                <Camera size={24} />
                <span>
                  {camError
                    ? 'Camera image temporarily unavailable from City of Toronto feed.'
                    : 'Select a traffic camera to preview its snapshot.'}
                </span>
              </div>
            )}
          </div>
        </div>
      </ChartCard>

      <ChartCard
        title="Active Road Closures Directory"
        subtitle={`${filteredClosures.length} active closures from City of Toronto live feed.`}
        showImageExport={false}
        csvRows={filteredClosures as unknown as Record<string, unknown>[]}
        csvFilename="toronto-road-restrictions.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search street or impact…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Road / Location</th>
                <th>Road Class</th>
                <th>Impact</th>
                <th>Type</th>
                {showActionsCol && <th className="cd-num">View</th>}
              </tr>
            </thead>
            <tbody>
              {filteredClosures.map((c, idx) => {
                const sev = c.impact.toLowerCase();
                const cls = sev.includes('high') ? 'high' : sev.includes('moderate') || sev.includes('med') ? 'medium' : 'low';
                return (
                  <tr key={`${c.id}-${idx}`}>
                    <td>{c.name}</td>
                    <td>{c.road_class}</td>
                    <td><span className={`cd-badge ${cls}`}>{c.impact}</span></td>
                    <td>{c.type || '—'}</td>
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
                );
              })}
              {filteredClosures.length === 0 && (
                <tr><td colSpan={showActionsCol ? 5 : 4} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>No active closures match your filter.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
