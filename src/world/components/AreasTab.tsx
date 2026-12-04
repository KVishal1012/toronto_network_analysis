/**
 * Areas Tab (158 Official Toronto Neighbourhoods & Choropleth Shading).
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { exportRowsToCsv } from '../csvExport';
import type {
  ChoroplethMetric,
  CivicNeighbourhoodsResponse,
  NeighbourhoodBrief,
  NeighbourhoodRow,
} from '../types';

interface AreasTabProps {
  nbhdsData: CivicNeighbourhoodsResponse | null;
  nbhdQuery: string;
  nbhdSortBy: string;
  choroplethMetric: ChoroplethMetric;
  activeAreaCode: string | null;
  onChangeQuery: (value: string) => void;
  onChangeSortBy: (value: string) => void;
  onChangeChoropleth: (value: ChoroplethMetric) => void;
  onOpenBrief: (areaCode: string) => void;
}

export function AreasTab({
  nbhdsData,
  nbhdQuery,
  nbhdSortBy,
  choroplethMetric,
  activeAreaCode,
  onChangeQuery,
  onChangeSortBy,
  onChangeChoropleth,
  onOpenBrief,
}: AreasTabProps) {
  return (
    <>
      <div className="tab-intro-banner">
        Compare all 158 Toronto neighbourhoods by active development, construction value, and road closures.
      </div>
      <div className="wb-filter-bar">
        <div className="wb-header-row">
          <span className="wb-count-copy">
            <strong>{nbhdsData?.total ?? 158}</strong> Toronto Neighbourhoods
          </span>
          <button
            type="button"
            className="mini-btn"
            disabled={!nbhdsData?.rows.length}
            onClick={() =>
              nbhdsData &&
              exportRowsToCsv(
                'toronto-158-neighbourhoods.csv',
                [
                  { key: 'area_code', header: 'Code' },
                  { key: 'area_name', header: 'Neighbourhood' },
                  { key: 'under_review_apps', header: 'Under Review Apps' },
                  { key: 'total_apps', header: 'Total AIC Apps' },
                  { key: 'active_permits', header: 'Active Permits' },
                  { key: 'est_const_cost_m', header: 'Est Const Cost ($M)' },
                  { key: 'dwelling_units_created', header: 'Units Created' },
                  { key: 'high_impact_roads_count', header: 'High-Impact Roads' },
                  { key: 'civic_facilities_count', header: 'Civic Facilities' },
                ],
                nbhdsData.rows
              )
            }
          >
            Export CSV
          </button>
        </div>
        <input
          type="search"
          className="civic-input"
          placeholder="Filter 158 neighbourhoods (e.g. Annex, Scarborough)…"
          value={nbhdQuery}
          onChange={(e) => onChangeQuery(e.target.value)}
        />
        <div className="filter-grid-2">
          <select
            aria-label="Map choropleth shading"
            className="civic-select"
            value={choroplethMetric}
            onChange={(e) => onChangeChoropleth(e.target.value as ChoroplethMetric)}
          >
            <option value="none">Map Shade: Off</option>
            <option value="under_review_apps">Shade: Under Review Apps</option>
            <option value="active_permits">Shade: Active Permits</option>
            <option value="est_const_cost_m">Shade: Construction ($M)</option>
            <option value="high_impact_roads_count">Shade: High Road Ops</option>
          </select>
          <select
            aria-label="Sort neighbourhoods"
            className="civic-select"
            value={nbhdSortBy}
            onChange={(e) => onChangeSortBy(e.target.value)}
          >
            <option value="under_review_apps">Sort: Under Review</option>
            <option value="est_const_cost_m">Sort: Construction $M</option>
            <option value="active_permits">Sort: Active Permits</option>
            <option value="dwelling_units_created">Sort: Units Created</option>
            <option value="high_impact_roads_count">Sort: Road Ops</option>
            <option value="area_name">Sort: A–Z Name</option>
          </select>
        </div>
      </div>

      <div className="wb-scroll-list">
        {nbhdsData?.rows.map((nb: NeighbourhoodRow) => (
          <button
            key={nb.area_code}
            type="button"
            className={activeAreaCode === nb.area_code ? 'record-card selected' : 'record-card'}
            onClick={() => onOpenBrief(nb.area_code)}
          >
            <div className="record-card-top">
              <span className="record-title">{nb.area_name}</span>
              <span className="pill pill-blue">{nb.under_review_apps} Review</span>
            </div>
            <div className="record-meta">
              {nb.active_permits.toLocaleString()} permits · ${nb.est_const_cost_m.toLocaleString()}M · +
              {nb.dwelling_units_created.toLocaleString()} units
            </div>
          </button>
        ))}
      </div>
    </>
  );
}

export type { NeighbourhoodBrief };
