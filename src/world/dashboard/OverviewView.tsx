/**
 * Executive Overview — 6-Pillar KPIs, Interactive 25-Ward / 158-Neighbourhood Choropleth,
 * Civic Signals & Sortable Cross-Pillar Comparison Table.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import { Box, Map as MapIcon, Sparkles } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { TWIN_COMING_SOON } from '../edition';
import {
  formatCompactNumber,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getTooltipStyle,
} from './chartFormat';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type {
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  GeoLevel,
  NeighbourhoodScorecardRow,
  OverviewResponse,
  WardScorecardRow,
} from './dashboardTypes';

type MapMetricKey =
  | 'ksi_total'
  | 'requests_311'
  | 'open_311'
  | 'parkland_pct'
  | 'waste_bins'
  | 'health_facilities'
  | 'street_trees';

const METRIC_META: Record<
  MapMetricKey,
  { label: string; unit: string; ramp: [string, string, string]; nbhdSupported: boolean }
> = {
  ksi_total: { label: 'Serious & Fatal Collisions', unit: '', ramp: ['#3b0a22', '#fb3767', '#fda4af'], nbhdSupported: true },
  requests_311: { label: '311 Requests', unit: '', ramp: ['#0c2d5e', '#22d3ee', '#a5f3fc'], nbhdSupported: false },
  open_311: { label: 'Open 311 Requests', unit: '', ramp: ['#451a03', '#fbbf24', '#fef08a'], nbhdSupported: false },
  parkland_pct: { label: 'Green Space %', unit: '%', ramp: ['#052e16', '#10b981', '#a7f3d0'], nbhdSupported: true },
  waste_bins: { label: 'Public Litter Bins', unit: '', ramp: ['#1e1b4b', '#818cf8', '#c7d2fe'], nbhdSupported: true },
  health_facilities: { label: 'Health Facilities', unit: '', ramp: ['#4c0519', '#f43f5e', '#fecdd3'], nbhdSupported: true },
  street_trees: { label: 'Street Trees', unit: '', ramp: ['#042f2e', '#14b8a6', '#99f6e4'], nbhdSupported: false },
};

interface OverviewViewProps {
  data: OverviewResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
  onSelectPillar: (pillar: DashboardPillar) => void;
  onOpenCivicMap: () => void;
  onOpenTwinSoon?: () => void;
}

export function OverviewView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
  onSelectPillar,
  onOpenCivicMap,
  onOpenTwinSoon,
}: OverviewViewProps) {
  const [mapMetric, setMapMetric] = useState<MapMetricKey>('ksi_total');
  const [sortKey, setSortKey] = useState<keyof WardScorecardRow>('requests_311');
  const [nbhdSortKey, setNbhdSortKey] = useState<keyof NeighbourhoodScorecardRow>('ksi_total');
  const [sortDesc, setSortDesc] = useState(true);
  const [search, setSearch] = useState('');

  const mInfo = METRIC_META[mapMetric];
  const effectiveNbhdMetric: MapMetricKey = mInfo.nbhdSupported ? mapMetric : 'ksi_total';
  const isNbhdView = geoLevel === 'neighbourhood' && Boolean(data.neighbourhood_scorecard?.length);
  const activeMetricInfo = isNbhdView ? METRIC_META[effectiveNbhdMetric] : mInfo;

  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const metricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.ward_scorecard) rec[w.ward_number] = Number(w[mapMetric] ?? 0);
    return rec;
  }, [data.ward_scorecard, mapMetric]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.neighbourhood_scorecard ?? []) {
      rec[n.area_name] = Number(
        effectiveNbhdMetric === 'ksi_total'
          ? n.ksi_total
          : effectiveNbhdMetric === 'parkland_pct'
            ? n.parkland_pct
            : effectiveNbhdMetric === 'waste_bins'
              ? n.waste_bins
              : n.health_facilities
      );
    }
    return rec;
  }, [data.neighbourhood_scorecard, effectiveNbhdMetric]);

  const rankedData = useMemo(() => {
    if (isNbhdView && data.neighbourhood_scorecard) {
      return [...data.neighbourhood_scorecard]
        .map((n) => ({
          id: n.area_name,
          label: n.area_name.length > 16 ? `${n.area_name.slice(0, 15)}…` : n.area_name,
          full_name: n.ward_number ? `${n.area_name} (W${n.ward_number})` : n.area_name,
          value: nbhdMetricValues[n.area_name] ?? 0,
        }))
        .sort((a, b) => b.value - a.value)
        .slice(0, 15);
    }
    return [...data.ward_scorecard]
      .sort((a, b) => Number(b[mapMetric]) - Number(a[mapMetric]))
      .slice(0, 15)
      .map((w) => ({
        id: String(w.ward_number),
        ward_number: w.ward_number,
        label: `W${w.ward_number}`,
        full_name: `Ward ${w.ward_number}: ${w.ward_name}`,
        value: Number(w[mapMetric]),
      }));
  }, [isNbhdView, data.neighbourhood_scorecard, data.ward_scorecard, mapMetric, nbhdMetricValues]);

  const wardTableRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = q
      ? data.ward_scorecard.filter(
          (w) => w.ward_name.toLowerCase().includes(q) || `ward ${w.ward_number}`.includes(q)
        )
      : data.ward_scorecard;
    return [...filtered].sort((a, b) => {
      const av = a[sortKey];
      const bv = b[sortKey];
      if (typeof av === 'number' && typeof bv === 'number') return sortDesc ? bv - av : av - bv;
      return sortDesc ? String(bv).localeCompare(String(av)) : String(av).localeCompare(String(bv));
    });
  }, [data.ward_scorecard, search, sortKey, sortDesc]);

  const nbhdTableRows = useMemo(() => {
    const list = data.neighbourhood_scorecard ?? [];
    const q = search.trim().toLowerCase();
    const filtered = q
      ? list.filter(
          (n) =>
            n.area_name.toLowerCase().includes(q) ||
            (n.ward_number ? `w${n.ward_number}`.includes(q) : false)
        )
      : list;
    return [...filtered].sort((a, b) => {
      const av = a[nbhdSortKey];
      const bv = b[nbhdSortKey];
      if (typeof av === 'number' && typeof bv === 'number') return sortDesc ? bv - av : av - bv;
      return sortDesc ? String(bv).localeCompare(String(av)) : String(av).localeCompare(String(bv));
    });
  }, [data.neighbourhood_scorecard, search, nbhdSortKey, sortDesc]);

  const toggleWardSort = (k: keyof WardScorecardRow) => {
    if (sortKey === k) setSortDesc((d) => !d);
    else {
      setSortKey(k);
      setSortDesc(true);
    }
  };

  const toggleNbhdSort = (k: keyof NeighbourhoodScorecardRow) => {
    if (nbhdSortKey === k) setSortDesc((d) => !d);
    else {
      setNbhdSortKey(k);
      setSortDesc(true);
    }
  };

  return (
    <>
      <div className="cd-kpi-grid">
        {data.kpis.map((kpi) => (
          <KpiCard
            key={kpi.id}
            kpi={kpi}
            onClick={kpi.pillar ? () => onSelectPillar(kpi.pillar!) : undefined}
          />
        ))}
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title={isNbhdView ? 'Neighbourhood Comparison Map' : 'Ward Comparison Map'}
          subtitle={`Click any ${isNbhdView ? 'neighbourhood' : 'ward'} on the map to filter the dashboard.`}
          provenance={data.provenance}
          theme={theme}
          showImageExport={false}
          headerRight={
            <>
              <div className="cd-seg-toggle" role="group" aria-label="Geography level toggle">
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
              <select
                className="cd-select"
                value={isNbhdView ? effectiveNbhdMetric : mapMetric}
                onChange={(e) => setMapMetric(e.target.value as MapMetricKey)}
                aria-label="Map indicator"
              >
                {Object.entries(METRIC_META)
                  .filter(([, v]) => !isNbhdView || v.nbhdSupported)
                  .map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.label}
                    </option>
                  ))}
              </select>
            </>
          }
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            neighbourhoodsGeoJson={meta.neighbourhoods_geojson}
            geoLevel={geoLevel}
            metricValues={metricValues}
            neighbourhoodMetricValues={nbhdMetricValues}
            metricLabel={activeMetricInfo.label}
            unitSuffix={activeMetricInfo.unit}
            colorRamp={activeMetricInfo.ramp}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Key City Highlights"
          subtitle="Notable findings from City of Toronto & Ontario public records."
          showImageExport={false}
        >
          <div className="cd-signals-list">
            {data.signals.map((sig, idx) => (
              <button
                key={idx}
                type="button"
                className={`cd-signal-item ${sig.severity}`}
                onClick={() => {
                  if (sig.ward_number != null) onSelectWard(sig.ward_number);
                  onSelectPillar(sig.pillar);
                }}
              >
                <div className="cd-signal-title">{sig.title}</div>
                <div className="cd-signal-detail">{sig.detail}</div>
              </button>
            ))}
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title={`Top 15 ${isNbhdView ? 'Neighbourhoods' : 'Wards'}: ${activeMetricInfo.label}`}
        subtitle={`Click any bar to filter by ${isNbhdView ? 'neighbourhood' : 'ward'}.`}
        provenance={data.provenance}
        theme={theme}
        csvRows={
          (isNbhdView ? data.neighbourhood_scorecard ?? [] : data.ward_scorecard) as unknown as Record<string, unknown>[]
        }
        csvFilename={isNbhdView ? 'toronto-158-neighbourhood-scorecard.csv' : 'toronto-25-ward-scorecard.csv'}
      >
        <div style={{ width: '100%', height: 290 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rankedData} margin={{ top: 8, right: 16, left: 8, bottom: isNbhdView ? 42 : 8 }}>
              <defs>
                <linearGradient id="holo-overview-bar" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={activeMetricInfo.ramp[1]} stopOpacity={0.96} />
                  <stop offset="100%" stopColor={activeMetricInfo.ramp[0]} stopOpacity={0.55} />
                </linearGradient>
                <linearGradient id="holo-overview-bar-active" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#fbbf24" stopOpacity={1} />
                  <stop offset="100%" stopColor="#d97706" stopOpacity={0.65} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis
                dataKey="label"
                tick={isNbhdView ? axisTickSmall : axisTick}
                axisLine={{ stroke: gridStroke }}
                tickLine={false}
                angle={isNbhdView ? -28 : 0}
                textAnchor={isNbhdView ? 'end' : 'middle'}
                interval={0}
              />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
              <Tooltip
                {...tooltipStyle}
                cursor={barCursor}
                formatter={(v) => [`${Number(v ?? 0).toLocaleString()}${activeMetricInfo.unit}`, activeMetricInfo.label]}
                labelFormatter={(_, payload) => {
                  const p = payload?.[0]?.payload;
                  return p ? String(p.full_name) : '';
                }}
              />
              <Bar
                dataKey="value"
                radius={[6, 6, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { id?: string; ward_number?: number } })?.payload;
                  if (isNbhdView && p?.id) {
                    onSelectNeighbourhood(selectedNeighbourhood === p.id ? null : p.id);
                    return;
                  }
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {rankedData.map((row) => {
                  const active = isNbhdView
                    ? selectedNeighbourhood === row.id
                    : selectedWard === Number(row.id);
                  return (
                    <Cell
                      key={row.id}
                      fill={active ? 'url(#holo-overview-bar-active)' : 'url(#holo-overview-bar)'}
                    />
                  );
                })}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <ChartCard
        title={isNbhdView ? 'Neighbourhood Comparison Table' : 'Ward-by-Ward Comparison Table'}
        subtitle={
          isNbhdView
            ? 'Click any neighbourhood to filter (311 requests and trees reflect the containing ward).'
            : 'Click any column heading to sort or click a row to filter by ward.'
        }
        provenance={data.provenance}
        showImageExport={false}
        csvRows={(isNbhdView ? nbhdTableRows : wardTableRows) as unknown as Record<string, unknown>[]}
        csvFilename={isNbhdView ? 'toronto-neighbourhood-comparison.csv' : 'toronto-ward-comparison.csv'}
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder={isNbhdView ? 'Search 158 neighbourhoods…' : 'Search wards…'}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          {isNbhdView ? (
            <table className="cd-table">
              <thead>
                <tr>
                  <th className="sortable" onClick={() => toggleNbhdSort('area_name')}>Neighbourhood</th>
                  <th className="sortable" onClick={() => toggleNbhdSort('ward_number')}>Ward</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('ksi_total')}>Collisions</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('waste_bins')}>Litter Bins</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('watermain_breaks')}>Watermain</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('bridges')}>Bridges</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('health_facilities')}>Health Sites</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('parkland_pct')}>Green %</th>
                  <th className="sortable cd-num" onClick={() => toggleNbhdSort('park_facilities')}>Park Sites</th>
                </tr>
              </thead>
              <tbody>
                {nbhdTableRows.map((n) => (
                  <tr
                    key={n.area_code}
                    className={`clickable${selectedNeighbourhood === n.area_name ? ' selected' : ''}`}
                    onClick={() =>
                      onSelectNeighbourhood(selectedNeighbourhood === n.area_name ? null : n.area_name)
                    }
                  >
                    <td style={{ fontWeight: 600 }}>{n.area_name}</td>
                    <td>{n.ward_number ? `W${n.ward_number}` : '—'}</td>
                    <td className="cd-num">{n.ksi_total.toLocaleString()}</td>
                    <td className="cd-num">{n.waste_bins.toLocaleString()}</td>
                    <td className="cd-num">{n.watermain_breaks.toLocaleString()}</td>
                    <td className="cd-num">{n.bridges.toLocaleString()}</td>
                    <td className="cd-num">{n.health_facilities.toLocaleString()}</td>
                    <td className="cd-num">{n.parkland_pct}%</td>
                    <td className="cd-num">{n.park_facilities.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <table className="cd-table">
              <thead>
                <tr>
                  <th className="sortable" onClick={() => toggleWardSort('ward_number')}>Ward</th>
                  <th className="sortable" onClick={() => toggleWardSort('ward_name')}>Name</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('ksi_total')}>Collisions</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('requests_311')}>311 Total</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('open_311')}>311 Open</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('waste_bins')}>Litter Bins</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('health_facilities')}>Health Sites</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('parkland_pct')}>Green %</th>
                  <th className="sortable cd-num" onClick={() => toggleWardSort('street_trees')}>Trees</th>
                </tr>
              </thead>
              <tbody>
                {wardTableRows.map((w) => (
                  <tr
                    key={w.ward_number}
                    className={`clickable${selectedWard === w.ward_number ? ' selected' : ''}`}
                    onClick={() => onSelectWard(selectedWard === w.ward_number ? null : w.ward_number)}
                  >
                    <td>W{w.ward_number}</td>
                    <td>{w.ward_name}</td>
                    <td className="cd-num">{w.ksi_total.toLocaleString()}</td>
                    <td className="cd-num">{w.requests_311.toLocaleString()}</td>
                    <td className="cd-num">{w.open_311.toLocaleString()}</td>
                    <td className="cd-num">{w.waste_bins.toLocaleString()}</td>
                    <td className="cd-num">{w.health_facilities.toLocaleString()}</td>
                    <td className="cd-num">{w.parkland_pct}%</td>
                    <td className="cd-num">{w.street_trees.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </ChartCard>

      {onOpenTwinSoon ? (
        <section className="cd-twin-banner" data-testid="twin-coming-soon-banner">
          <div className="cd-twin-banner-copy">
            <div className="cd-twin-banner-badge">
              <Sparkles size={12} /> {TWIN_COMING_SOON ? 'Coming Soon' : 'Live 3D Explorer'}
            </div>
            <h3>ASTER Twin: Interactive 3D Toronto Explorer</h3>
            <p>
              Explore 428k+ 3D Toronto buildings, sunlight shadows, zoning envelopes, and instant site dossiers right alongside ASTER Civic.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              type="button"
              className="cd-btn"
              onClick={onOpenCivicMap}
            >
              <MapIcon size={15} /> Open 2D Civic Map
            </button>
            <button
              type="button"
              className="cd-twin-banner-btn"
              onClick={onOpenTwinSoon}
            >
              <Box size={15} /> {TWIN_COMING_SOON ? "Preview What's Coming" : 'Launch Toronto 3D Twin'}
            </button>
          </div>
        </section>
      ) : (
        <section className="cd-twin-banner" data-testid="civic-map-banner">
          <div className="cd-twin-banner-copy">
            <div className="cd-twin-banner-badge">
              <Sparkles size={12} /> 6 Live Civic GIS Layers
            </div>
            <h3>Toronto Civic Map: Interactive Point &amp; Ward Explorer</h3>
            <p>
              Inspect Hospital ER wait times, 3,600+ RentSafeTO apartment scores, licensed childcare ($10/day), schools, libraries, and affordable housing across all 25 Wards.
            </p>
          </div>
          <button
            type="button"
            className="cd-twin-banner-btn"
            onClick={onOpenCivicMap}
          >
            <MapIcon size={15} /> Open Toronto Civic Map
          </button>
        </section>
      )}
    </>
  );
}
