/**
 * Renters, Buildings & Main Street Pillar — RentSafeTO Evaluations,
 * Short-Term Rental Registrations & DineSafe Food Safety Inspections.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
  formatCompactNumber,
  FUTURISTIC_COLORS,
  getAxisTick,
  getBarCursor,
  getGridStroke,
  getTooltipStyle,
} from './chartFormat';
import { TWIN_COMING_SOON, TWIN_EXTERNAL_URL } from '../edition';
import { JurisdictionCoverageNotice } from './JurisdictionCoverageNotice';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type {
  CivicMapFocusTarget,
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  GeoLevel,
  RentersResponse,
} from './dashboardTypes';

interface RentersViewProps {
  data: RentersResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  onSelectPillar: (pillar: DashboardPillar) => void;
  onSwitchToToronto?: () => void;
  onInspectOnMap?: (target: CivicMapFocusTarget) => void;
  onInspectIn3D?: (target: { lon: number; lat: number; label: string; ward?: number | null }) => void;
}

type MapMetricMode = 'rentsafe' | 'str' | 'dinesafe';

export function RentersView({
  data,
  meta,
  theme,
  selectedWard,
  onSelectWard,
  onSelectPillar,
  onSwitchToToronto,
  onInspectOnMap,
  onInspectIn3D,
}: RentersViewProps) {
  const show3dBtn = Boolean(onInspectIn3D && (!TWIN_COMING_SOON || TWIN_EXTERNAL_URL));
  const showActionsCol = Boolean(onInspectOnMap || show3dBtn);

  const [mapMode, setMapMode] = useState<MapMetricMode>('rentsafe');
  const [search, setSearch] = useState('');

  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardValues = useMemo(() => {
    const out: Record<number, number> = {};
    if (mapMode === 'rentsafe') {
      for (const w of data.rentsafe_by_ward ?? []) out[w.ward_number] = w.avg_score;
    } else if (mapMode === 'str') {
      for (const w of data.str_by_ward ?? []) out[w.ward_number] = w.active_count;
    } else {
      for (const w of data.dinesafe_by_ward ?? []) out[w.ward_number] = w.issue_count;
    }
    return out;
  }, [data.rentsafe_by_ward, data.str_by_ward, data.dinesafe_by_ward, mapMode]);

  const mapConfig =
    mapMode === 'rentsafe'
      ? {
          label: 'Avg RentSafeTO Score (%)',
          unit: '%',
          ramp: ['#be123c', '#f59e0b', '#10b981'] as [string, string, string],
        }
      : mapMode === 'str'
        ? {
            label: 'Active Short-Term Rentals',
            unit: '',
            ramp: ['#ecfeff', '#06b6d4', '#1e3a8a'] as [string, string, string],
          }
        : {
            label: 'DineSafe Conditional / Closed',
            unit: '',
            ramp: ['#fef3c7', '#f97316', '#9f1239'] as [string, string, string],
          };

  const filteredBuildings = useMemo(() => {
    const rows = data.rentsafe_buildings_table ?? [];
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (b) =>
        b.site_address.toLowerCase().includes(q) ||
        (b.ward_name || '').toLowerCase().includes(q) ||
        (b.property_type || '').toLowerCase().includes(q)
    );
  }, [data.rentsafe_buildings_table, search]);

  if (data.coverage_status === 'planned') {
    return (
      <JurisdictionCoverageNotice
        pillar="renters"
        jurisdiction={data.jurisdiction}
        notice={data.coverage_notice}
        onSelectPillar={onSelectPillar}
        onSwitchToToronto={onSwitchToToronto}
      />
    );
  }

  const bandColors = [
    FUTURISTIC_COLORS.emerald,
    FUTURISTIC_COLORS.cyan,
    FUTURISTIC_COLORS.amber,
    FUTURISTIC_COLORS.crimson,
  ];

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => (
          <KpiCard key={kpi.id} kpi={kpi} pillar="renters" />
        ))}
      </div>

      <ContinuityNotesStrip breakpoints={getBreakpointsForPillar('renters')} />

      <div className="cd-grid-map-side">
        <ChartCard
          title="Ward Choropleth: Building Quality, STRs & Main Street"
          subtitle="Click any ward to cross-filter RentSafeTO buildings, short-term rentals, and DineSafe inspections."
          provenance={
            mapMode === 'rentsafe'
              ? data.provenance.rentsafe
              : mapMode === 'str'
                ? data.provenance.str
                : data.provenance.dinesafe
          }
          showImageExport={false}
          headerRight={
            <div className="cd-seg-toggle">
              <button
                type="button"
                className={`cd-seg-btn${mapMode === 'rentsafe' ? ' active' : ''}`}
                onClick={() => setMapMode('rentsafe')}
              >
                RentSafeTO
              </button>
              <button
                type="button"
                className={`cd-seg-btn${mapMode === 'str' ? ' active' : ''}`}
                onClick={() => setMapMode('str')}
              >
                Short-Term Rentals
              </button>
              <button
                type="button"
                className={`cd-seg-btn${mapMode === 'dinesafe' ? ' active' : ''}`}
                onClick={() => setMapMode('dinesafe')}
              >
                DineSafe Issues
              </button>
            </div>
          }
        >
          <WardChoroplethMap
            wardsGeoJson={meta.wards_geojson}
            geoLevel="ward"
            metricValues={wardValues}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            metricLabel={mapConfig.label}
            unitSuffix={mapConfig.unit}
            colorRamp={mapConfig.ramp}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="RentSafeTO Score Distribution & STR Mix"
          subtitle="Apartment building evaluation tiers and active short-term rental property types."
          provenance={data.provenance.rentsafe}
          theme={theme}
          csvRows={data.rentsafe_score_bands as unknown as Record<string, unknown>[]}
          csvFilename="toronto-rentsafe-score-bands.csv"
        >
          <div style={{ width: '100%', height: 185 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.rentsafe_score_bands ?? []} margin={{ top: 8, right: 14, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="band" tick={axisTickSmall} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="count" name="Evaluated Buildings" radius={[6, 6, 0, 0]}>
                  {(data.rentsafe_score_bands ?? []).map((entry, idx) => (
                    <Cell key={entry.band} fill={bandColors[idx % bandColors.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div style={{ width: '100%', height: 145, marginTop: 8 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(data.str_by_property_type ?? []).slice(0, 6)} layout="vertical" margin={{ top: 4, right: 16, left: 6, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTickSmall} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="property_type" width={125} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="active_count" name="Active STRs" fill={FUTURISTIC_COLORS.cyan} radius={[0, 5, 5, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="Main Street Food Safety Inspections (DineSafe)"
          subtitle="Annual Toronto Public Health inspection outcomes across restaurants, cafés, and grocers."
          provenance={data.provenance.dinesafe}
          theme={theme}
          csvRows={data.dinesafe_annual as unknown as Record<string, unknown>[]}
          csvFilename="toronto-dinesafe-annual.csv"
        >
          <div style={{ width: '100%', height: 270 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.dinesafe_annual ?? []} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                <XAxis dataKey="year" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
                <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="pass_count" name="Pass" stackId="ds" fill={FUTURISTIC_COLORS.emerald} />
                <Bar dataKey="conditional_count" name="Conditional Pass" stackId="ds" fill={FUTURISTIC_COLORS.amber} />
                <Bar dataKey="closed_count" name="Closed" stackId="ds" fill={FUTURISTIC_COLORS.crimson} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top Main Street Establishment Categories"
          subtitle="Inspection volume and conditional/closed rate by establishment type."
          provenance={data.provenance.dinesafe}
          showImageExport={false}
          csvRows={data.dinesafe_by_type as unknown as Record<string, unknown>[]}
          csvFilename="toronto-dinesafe-types.csv"
        >
          <div className="cd-table-wrap">
            <table className="cd-table">
              <thead>
                <tr>
                  <th>Establishment Type</th>
                  <th className="cd-num">Inspections</th>
                  <th className="cd-num">Conditional</th>
                  <th className="cd-num">Closed</th>
                  <th className="cd-num">Issue %</th>
                </tr>
              </thead>
              <tbody>
                {(data.dinesafe_by_type ?? []).map((t) => (
                  <tr key={t.establishment_type}>
                    <td>{t.establishment_type}</td>
                    <td className="cd-num">{t.total_inspections.toLocaleString()}</td>
                    <td className="cd-num">{t.conditional_count.toLocaleString()}</td>
                    <td className="cd-num">{t.closed_count.toLocaleString()}</td>
                    <td className="cd-num">
                      <span className={`cd-badge ${t.issue_rate_pct >= 12 ? 'warn' : 'good'}`}>
                        {t.issue_rate_pct.toFixed(1)}%
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="RentSafeTO Evaluated Apartment Buildings"
        subtitle={`${filteredBuildings.length} buildings shown (sorted lowest score first for tenant due diligence).`}
        provenance={data.provenance.rentsafe}
        showImageExport={false}
        csvRows={filteredBuildings as unknown as Record<string, unknown>[]}
        csvFilename="toronto-rentsafe-buildings.csv"
        headerRight={
          <input
            type="search"
            className="cd-search-input"
            placeholder="Search address, ward, or type…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        }
      >
        <div className="cd-table-wrap">
          <table className="cd-table">
            <thead>
              <tr>
                <th>Address</th>
                <th>Ward</th>
                <th>Type</th>
                <th className="cd-num">Built</th>
                <th className="cd-num">Units</th>
                <th className="cd-num">Score</th>
                {showActionsCol && <th className="cd-num">View</th>}
              </tr>
            </thead>
            <tbody>
              {filteredBuildings.slice(0, 120).map((b) => {
                const score = b.current_score;
                const badgeClass =
                  score == null ? 'cd-badge' : score < 65 ? 'cd-badge warn' : score >= 80 ? 'cd-badge good' : 'cd-badge info';
                return (
                  <tr key={b.rsn}>
                    <td>{b.site_address}</td>
                    <td>{b.ward_number ? `Ward ${b.ward_number}${b.ward_name ? `: ${b.ward_name}` : ''}` : '—'}</td>
                    <td>{b.property_type || '—'}</td>
                    <td className="cd-num">{b.year_built ?? '—'}</td>
                    <td className="cd-num">{b.confirmed_units != null ? b.confirmed_units.toLocaleString() : '—'}</td>
                    <td className="cd-num">
                      <span className={badgeClass}>{score != null ? `${score.toFixed(0)}%` : '—'}</span>
                    </td>
                    {showActionsCol && (
                      <td className="cd-num">
                        {b.lon != null && b.lat != null ? (
                          <span className="cd-row-actions">
                            {onInspectOnMap && (
                              <button
                                type="button"
                                className="cd-row-map-btn"
                                data-testid="row-view-map-btn"
                                onClick={() =>
                                  onInspectOnMap({
                                    lon: b.lon!,
                                    lat: b.lat!,
                                    label: b.site_address,
                                    layer: 'rentsafe',
                                    ward: b.ward_number,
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
                                    lon: b.lon!,
                                    lat: b.lat!,
                                    label: b.site_address,
                                    ward: b.ward_number,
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
              {filteredBuildings.length === 0 && (
                <tr>
                  <td colSpan={showActionsCol ? 7 : 6} style={{ color: 'var(--cd-text-subtle)', padding: 14 }}>
                    No RentSafeTO buildings match this filter.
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
