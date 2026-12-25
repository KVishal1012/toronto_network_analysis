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
import { formatCompactNumber, getTooltipStyle } from './chartFormat';
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, ParksResponse } from './dashboardTypes';

const GREEN_PALETTE = ['#15803d', '#16a34a', '#22c55e', '#4ade80', '#0d9488', '#0284c7', '#84cc16', '#65a30d'];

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
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';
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
                <Pie data={data.by_class.slice(0, 7)} dataKey="hectares" nameKey="name" innerRadius={56} outerRadius={90} paddingAngle={2}>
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
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} unit=" ha" tickFormatter={formatCompactNumber} />
              <Tooltip {...tooltipStyle} />
              <Bar
                dataKey="parkland_ha"
                name="Green Space (ha)"
                radius={[5, 5, 0, 0]}
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? '#f59e0b' : '#16a34a'} />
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
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="name" width={150} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="value" name="Locations" fill="#0d9488" radius={[0, 6, 6, 0]} />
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
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis type="number" tick={{ fill: tickFill, fontSize: 11 }} tickFormatter={formatCompactNumber} />
                <YAxis type="category" dataKey="species" width={155} tick={{ fill: tickFill, fontSize: 10 }} />
                <Tooltip {...tooltipStyle} />
                <Bar dataKey="count" name="Trees" fill="#15803d" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>
    </>
  );
}
