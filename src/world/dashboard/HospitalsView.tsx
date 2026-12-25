/**
 * Hospitals & Health Pillar — MOHSERLO Providers, EMS Response Time Standards & Hospital Directory.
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
import { KpiCard } from './KpiCard';
import { WardChoroplethMap } from './WardChoroplethMap';
import type { DashboardMeta, DashboardTheme, GeoLevel, HospitalsResponse } from './dashboardTypes';

const TYPE_COLORS = ['#dc2626', '#2563eb', '#0d9488', '#d97706', '#7c3aed', '#64748b'];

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
}: HospitalsViewProps) {
  const [search, setSearch] = useState('');
  const gridStroke = theme === 'dark' ? 'rgba(148,163,184,0.16)' : '#e2e8f0';
  const tickFill = theme === 'dark' ? '#cbd5e1' : '#475569';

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

  return (
    <>
      <div className="cd-kpi-grid-4">
        {data.kpis.map((kpi) => <KpiCard key={kpi.id} kpi={kpi} />)}
      </div>

      <div className="cd-grid-2">
        <ChartCard
          title="EMS Land Ambulance Response Compliance (%)"
          subtitle="Official 2013–2025 compliance vs Ontario provincial CTAS 1 (75%) target."
          provenance={data.provenance.ems_rt}
          theme={theme}
          csvRows={data.ems_response_trend as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.ems_response_trend} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="year" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis domain={[40, 100]} unit="%" tick={{ fill: tickFill, fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <ReferenceLine y={75} stroke="#ef4444" strokeDasharray="4 4" label={{ value: 'CTAS 1 Target 75%', fill: '#ef4444', fontSize: 10, position: 'insideBottomRight' }} />
                <Line type="monotone" dataKey="CTAS_1" name="CTAS 1 (8 min)" stroke="#dc2626" strokeWidth={2.2} dot={{ r: 2.5 }} />
                <Line type="monotone" dataKey="CTAS_2" name="CTAS 2 (10 min)" stroke="#2563eb" strokeWidth={2.2} dot={{ r: 2.5 }} />
                <Line type="monotone" dataKey="SCA" name="SCA (6 min)" stroke="#0d9488" strokeWidth={2.2} dot={{ r: 2.5 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard
          title="Pre-Hospital Emergency Requests & Transports"
          subtitle="Annual Toronto Paramedic Services demand (2014–2025)."
          provenance={data.provenance.prehospital}
          theme={theme}
          csvRows={data.prehospital_trend as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 280 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.prehospital_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
                <XAxis dataKey="year" tick={{ fill: tickFill, fontSize: 11 }} />
                <YAxis tick={{ fill: tickFill, fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="requests" name="Emergency Requests" fill="#e11d48" radius={[4, 4, 0, 0]} />
                <Bar dataKey="transports" name="Patient Transports" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="cd-grid-map-side">
        <ChartCard
          title="Hospitals, Clinics & Ambulance Stations Map"
          subtitle="Ontario GeoHub MOHSERLO + Toronto Paramedic Services registry."
          provenance={data.provenance.mohserlo}
          theme={theme}
          showImageExport={false}
          headerRight={
            <div className="cd-seg-toggle">
              <button type="button" className={`cd-seg-btn${geoLevel === 'ward' ? ' active' : ''}`} onClick={() => onGeoLevelChange('ward')}>25 Wards</button>
              <button type="button" className={`cd-seg-btn${geoLevel === 'neighbourhood' ? ' active' : ''}`} onClick={() => onGeoLevelChange('neighbourhood')}>158 Nbhd</button>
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
          subtitle="Breakdown of official MOHSERLO & EMS registries."
          provenance={data.provenance.mohserlo}
          theme={theme}
          csvRows={data.by_type as unknown as Record<string, unknown>[]}
        >
          <div style={{ width: '100%', height: 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data.by_type} dataKey="value" nameKey="name" innerRadius={58} outerRadius={92} paddingAngle={2}>
                  {data.by_type.map((_, i) => <Cell key={i} fill={TYPE_COLORS[i % TYPE_COLORS.length]} />)}
                </Pie>
                <Tooltip />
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
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} />
              <XAxis dataKey="label" tick={{ fill: tickFill, fontSize: 11 }} />
              <YAxis tick={{ fill: tickFill, fontSize: 11 }} />
              <Tooltip />
              <Bar
                dataKey="total"
                name="Health Sites"
                cursor="pointer"
                onClick={(entry) => {
                  const p = (entry as { payload?: { ward_number?: number } })?.payload;
                  const wn = Number(p?.ward_number);
                  if (Number.isFinite(wn)) onSelectWard(selectedWard === wn ? null : wn);
                }}
              >
                {data.by_ward.map((w) => (
                  <Cell key={w.ward_number} fill={selectedWard === w.ward_number ? '#f59e0b' : '#ec4899'} />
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
              </tr>
            </thead>
            <tbody>
              {filteredFacilities.map((f) => (
                <tr key={f.facility_id}>
                  <td style={{ fontWeight: 600 }}>{f.name}</td>
                  <td>
                    <span className={`cd-badge ${f.facility_type === 'hospital' ? 'high' : f.facility_type === 'ambulance_station' ? 'medium' : 'info'}`}>
                      {f.facility_type.replace('_', ' ')}
                    </span>
                  </td>
                  <td>{f.hospital_group || '—'}</td>
                  <td>{f.address || '—'}</td>
                  <td>{f.ward_number ? `W${f.ward_number}` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </>
  );
}
