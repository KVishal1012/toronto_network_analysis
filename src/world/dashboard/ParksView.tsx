/**
 * Parks & Green Space Pillar — Parkland Coverage, Amenities, Green Classes & Street Tree Canopy.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useMemo } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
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
  getTooltipStyle,
} from './chartFormat';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, ParksResponse } from './dashboardTypes';

const GREEN_PALETTE = [
  FUTURISTIC_COLORS.emerald,
  FUTURISTIC_COLORS.teal,
  FUTURISTIC_COLORS.cyan,
  '#4ade80',
  '#38bdf8',
  '#84cc16',
  '#2dd4bf',
];

interface ParksViewProps {
  data: ParksResponse;
  meta: DashboardMeta;
  theme: DashboardTheme;
  geoLevel: GeoLevel;
  onGeoLevelChange: (level: GeoLevel) => void;
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (name: string | null) => void;
}

export function ParksView({
  data,
  meta,
  theme,
  geoLevel,
  onGeoLevelChange,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
}: ParksViewProps) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 11);
  const axisTickSmall = getAxisTick(theme, 10);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const wardMetricValues = useMemo(() => {
    const rec: Record<number, number> = {};
    for (const w of data.by_ward) rec[w.ward_number] = w.parkland_pct;
    return rec;
  }, [data.by_ward]);

  const nbhdMetricValues = useMemo(() => {
    const rec: Record<string, number> = {};
    for (const n of data.by_neighbourhood ?? []) rec[n.neighbourhood_name] = n.parkland_pct;
    return rec;
  }, [data.by_neighbourhood]);

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} pillar="parks" />)}
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Green Space Share (%) & Park Sites Map"
          subtitle="Shaded by green space share (%) with parks and recreation locations."
          provenance={data.provenance.green_spaces}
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
            metricLabel="Green Space %"
            unitSuffix="%"
            colorRamp={['#dcfce7', '#22c55e', '#14532d']}
            selectedWard={selectedWard}
            onSelectWard={onSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={onSelectNeighbourhood}
            points={data.map_points}
            theme={theme}
          />
        </ChartCard>

        <ChartCard
          title="Green Space by Classification (ha)"
          subtitle="Official City of Toronto green-space polygon categories."
          provenance={data.provenance.green_spaces}
          theme={theme}
          csvRows={data.by_class as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data.by_class.slice(0, 7)} dataKey="hectares" nameKey="name" innerRadius={58} outerRadius={92} paddingAngle={3} stroke="none">
                  {data.by_class.slice(0, 7).map((_, i) => <Cell key={i} fill={GREEN_PALETTE[i % GREEN_PALETTE.length]} />)}
                </Pie>
                <Tooltip {...tooltipStyle} formatter={(v) => [`${Number(v ?? 0).toLocaleString()} ha`, 'Area']} />
                <Legend wrapperStyle={{ fontSize: 10.5 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Parkland Hectares by Ward"
        subtitle="Click any ward bar to cross-filter amenities and street trees."
        provenance={data.provenance.green_spaces}
        theme={theme}
        csvRows={data.by_ward as unknown as Record<string, unknown>[]}
      >
        <div style={{ width: '100%', height: 260 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.by_ward.map((w) => ({ ...w, label: `W${w.ward_number}` }))}>
              <defs>
                <linearGradient id="holo-parks-ward" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={FUTURISTIC_COLORS.emerald} stopOpacity={0.96} />
                  <stop offset="100%" stopColor="#047857" stopOpacity={0.5} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
              <XAxis dataKey="label" tick={axisTick} axisLine={{ stroke: gridStroke }} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} unit=" ha" tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} cursor={barCursor} />
              <Bar
                dataKey="parkland_ha"
                name="Green Space (ha)"
                radius={[6, 6, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? FUTURISTIC_COLORS.amber : 'url(#holo-parks-ward)'} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <div className="cd-grid-2">
        <ChartCard
          title="Top Park Amenities"
          subtitle="Playgrounds, sports fields, washrooms, pools & outdoor amenities."
          provenance={data.provenance.facilities}
          theme={theme}
          csvRows={data.top_amenities as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 300 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.top_amenities.slice(0, 12)} layout="vertical" margin={{ left: 10, right: 16 }}>
                <defs>
                  <linearGradient id="holo-parks-amen" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#0f766e" stopOpacity={0.62} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.teal} stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={150} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="value" name="Locations" fill="url(#holo-parks-amen)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Top 15 Street Tree Species"
          subtitle="Counts & average trunk width (cm) across 663k+ city street trees."
          provenance={data.provenance.trees}
          theme={theme}
          csvRows={data.top_species as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 300 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.top_species} layout="vertical" margin={{ left: 10, right: 16 }}>
                <defs>
                  <linearGradient id="holo-parks-trees" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stopColor="#047857" stopOpacity={0.62} />
                    <stop offset="100%" stopColor={FUTURISTIC_COLORS.emerald} stopOpacity={0.98} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke={gridStroke} />
                <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="species" width={155} tick={axisTickSmall} axisLine={false} tickLine={false} />
                <Tooltip {...tooltipStyle} cursor={barCursor} />
                <Bar dataKey="count" name="Trees" fill="url(#holo-parks-trees)" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>
    </>
  );
}
