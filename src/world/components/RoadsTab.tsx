/**
 * Roads Tab (Citywide Road Restrictions with Normalized Agency Categories).
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { exportRowsToCsv } from '../csvExport';
import { impactPillClass } from '../humanize';
import type {
  CivicRoadRestrictionRow,
  CivicRoadRestrictionsResponse,
  CivicSummary,
  SelectedEntity,
} from '../types';

interface RoadsTabProps {
  civicSummary: CivicSummary | null;
  roadsData: CivicRoadRestrictionsResponse | null;
  roadQuery: string;
  roadImpact: string;
  roadSource: string;
  roadMapBoundsOnly: boolean;
  selectedEntity: SelectedEntity | null;
  onChangeQuery: (value: string) => void;
  onChangeImpact: (value: string) => void;
  onChangeSource: (value: string) => void;
  onChangeBoundsOnly: (value: boolean) => void;
  onClickRow: (row: CivicRoadRestrictionRow) => void;
}

export function RoadsTab({
  civicSummary,
  roadsData,
  roadQuery,
  roadImpact,
  roadSource,
  roadMapBoundsOnly,
  selectedEntity,
  onChangeQuery,
  onChangeImpact,
  onChangeSource,
  onChangeBoundsOnly,
  onClickRow,
}: RoadsTabProps) {
  const sourceCategories = civicSummary?.facets.road_source_categories ?? [];

  return (
    <>
      <div className="tab-intro-banner">
        Active street and lane closures across Toronto. Click any closure to inspect nearby detours.
      </div>
      <div className="wb-filter-bar">
        <div className="wb-header-row">
          <span className="wb-count-copy">
            <strong>{roadsData?.total_matching.toLocaleString() ?? '—'}</strong> restrictions (
            {roadsData?.impact_counts.High ?? 0} High)
          </span>
          <button
            type="button"
            className="mini-btn"
            disabled={!roadsData?.rows.length}
            onClick={() =>
              roadsData &&
              exportRowsToCsv(
                'toronto-road-restrictions.csv',
                [
                  { key: 'road', header: 'Road' },
                  { key: 'name', header: 'Location' },
                  { key: 'max_impact', header: 'Impact' },
                  { key: 'source_category', header: 'Category' },
                  { key: 'source', header: 'Agency / Source' },
                  { key: 'contractor', header: 'Contractor' },
                  { key: 'schedule', header: 'Schedule' },
                  { key: 'directions_affected', header: 'Directions' },
                  { key: 'description', header: 'Description' },
                ],
                roadsData.rows
              )
            }
          >
            Export CSV
          </button>
        </div>
        <input
          type="search"
          className="civic-input"
          placeholder="Filter by street, intersection, or contractor…"
          value={roadQuery}
          onChange={(e) => onChangeQuery(e.target.value)}
        />
        <div className="filter-grid-2">
          <select className="civic-select" value={roadImpact} onChange={(e) => onChangeImpact(e.target.value)}>
            <option value="">All Impacts ({civicSummary?.counts.road_restrictions_citywide ?? 2489})</option>
            <option value="High">High Impact Only</option>
            <option value="Medium">Medium Impact Only</option>
            <option value="Low">Low Impact Only</option>
          </select>
          <select className="civic-select" value={roadSource} onChange={(e) => onChangeSource(e.target.value)}>
            <option value="">All Categories</option>
            {sourceCategories.map((cat) => (
              <option key={cat.value} value={cat.value}>
                {cat.value} ({cat.count})
              </option>
            ))}
          </select>
        </div>
        <label className="checkbox-inline">
          <input
            type="checkbox"
            checked={roadMapBoundsOnly}
            onChange={(e) => onChangeBoundsOnly(e.target.checked)}
          />
          <span>Current map area</span>
        </label>
      </div>

      <div className="wb-scroll-list">
        {roadsData?.rows.map((rr) => (
          <button
            key={rr.id}
            type="button"
            className={
              selectedEntity?.kind === 'restriction' && selectedEntity.data.id === rr.id
                ? 'record-card selected'
                : 'record-card'
            }
            onClick={() => onClickRow(rr)}
          >
            <div className="record-card-top">
              <span className="record-title">{rr.road}</span>
              <span className={impactPillClass(rr.max_impact)}>{rr.max_impact}</span>
            </div>
            <div className="record-meta">
              <span>{rr.name}</span>
            </div>
            <div className="record-meta">
              <span>{rr.source_category || rr.source}</span>
              <span>&middot; {rr.schedule}</span>
            </div>
          </button>
        ))}
      </div>
    </>
  );
}
