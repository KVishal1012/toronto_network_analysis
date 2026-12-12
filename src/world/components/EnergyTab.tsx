/**
 * Energy Tab (247 Municipal Civic Facilities & 2024 Ontario EWRB Benchmarks).
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { exportRowsToCsv } from '../csvExport';
import type {
  CivicEnergyFacilityRow,
  CivicEnergyResponse,
  CivicSummary,
  SelectedEntity,
} from '../types';

interface EnergyTabProps {
  civicSummary: CivicSummary | null;
  energyData: CivicEnergyResponse | null;
  energySubTab: 'facilities' | 'ewrb';
  energyQuery: string;
  energyType: string;
  energyMapBoundsOnly: boolean;
  selectedEntity: SelectedEntity | null;
  onChangeSubTab: (tab: 'facilities' | 'ewrb') => void;
  onChangeQuery: (value: string) => void;
  onChangeType: (value: string) => void;
  onChangeBoundsOnly: (value: boolean) => void;
  onClickRow: (row: CivicEnergyFacilityRow) => void;
}

export function EnergyTab({
  civicSummary,
  energyData,
  energySubTab,
  energyQuery,
  energyType,
  energyMapBoundsOnly,
  selectedEntity,
  onChangeSubTab,
  onChangeQuery,
  onChangeType,
  onChangeBoundsOnly,
  onClickRow,
}: EnergyTabProps) {
  return (
    <>
      <div className="tab-intro-banner">
        <div style={{ marginBottom: 4 }}>
          <span className="pill pill-amber">Annual 2024 Ontario EWRB · Not Real-Time</span>
        </div>
        Benchmarks building energy &amp; carbon efficiency across 247 City of Toronto municipal facilities and 2024
        Ontario large-building cohorts (annual utility filings, not live smart-meter telemetry).
      </div>
      <div className="wb-filter-bar">
        <div className="segmented-group full-width-seg">
          <button
            type="button"
            className={energySubTab === 'facilities' ? 'seg-btn active' : 'seg-btn'}
            onClick={() => onChangeSubTab('facilities')}
          >
            Municipal Sites ({energyData?.returned ?? 247})
          </button>
          <button
            type="button"
            className={energySubTab === 'ewrb' ? 'seg-btn active' : 'seg-btn'}
            onClick={() => onChangeSubTab('ewrb')}
          >
            EWRB 2024 Benchmarks ({energyData?.cohorts.length ?? 37})
          </button>
        </div>

        {energySubTab === 'facilities' ? (
          <>
            <div className="wb-header-row">
              <span className="wb-count-copy">
                <strong>{energyData?.returned ?? 0}</strong> of {energyData?.total_facilities ?? 247} sites
              </span>
              <button
                type="button"
                className="mini-btn"
                disabled={!energyData?.facilities.length}
                onClick={() =>
                  energyData &&
                  exportRowsToCsv(
                    'toronto-municipal-energy-facilities.csv',
                    [
                      { key: 'name', header: 'Facility Name' },
                      { key: 'property_type', header: 'Property Type' },
                      { key: 'address', header: 'Address' },
                      { key: 'region', header: 'Region' },
                      { key: 'lon', header: 'Longitude' },
                      { key: 'lat', header: 'Latitude' },
                    ],
                    energyData.facilities
                  )
                }
              >
                Export CSV
              </button>
            </div>
            <input
              type="search"
              className="civic-input"
              placeholder="Search library, fire station, rec centre…"
              value={energyQuery}
              onChange={(e) => onChangeQuery(e.target.value)}
            />
            <select className="civic-select" value={energyType} onChange={(e) => onChangeType(e.target.value)}>
              <option value="">All Property Types</option>
              {civicSummary?.facets.energy_property_types.map((pt) => (
                <option key={pt} value={pt}>
                  {pt}
                </option>
              ))}
            </select>
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={energyMapBoundsOnly}
                onChange={(e) => onChangeBoundsOnly(e.target.checked)}
              />
              <span>Current map area</span>
            </label>
          </>
        ) : (
          <div className="wb-header-row">
            <span className="wb-count-copy">2024 Ontario EWRB Large Building Medians</span>
            <button
              type="button"
              className="mini-btn"
              disabled={!energyData?.cohorts.length}
              onClick={() =>
                energyData &&
                exportRowsToCsv(
                  'ontario-ewrb-2024-toronto-benchmarks.csv',
                  [
                    { key: 'property_type', header: 'Property Type' },
                    { key: 'reporting_records', header: 'Records' },
                    { key: 'median_site_eui', header: 'Site EUI (GJ/m2)' },
                    { key: 'median_gas_intensity', header: 'Gas (GJ/m2)' },
                    { key: 'median_electricity_intensity', header: 'Electricity (GJ/m2)' },
                    { key: 'median_ghg_intensity', header: 'GHG (kgCO2e/m2)' },
                  ],
                  energyData.cohorts
                )
              }
            >
              Export CSV
            </button>
          </div>
        )}
      </div>

      <div className="wb-scroll-list">
        {energySubTab === 'facilities'
          ? energyData?.facilities.map((fac) => (
              <button
                key={fac.facility_id}
                type="button"
                className={
                  selectedEntity?.kind === 'energy_facility' &&
                  selectedEntity.data.facility_id === fac.facility_id
                    ? 'record-card selected'
                    : 'record-card'
                }
                onClick={() => onClickRow(fac)}
              >
                <div className="record-card-top">
                  <span className="record-title">{fac.name}</span>
                  <span className="pill pill-emerald">{fac.property_type || 'Facility'}</span>
                </div>
                <div className="record-meta">
                  <span>{fac.address || fac.region || 'City of Toronto'}</span>
                </div>
              </button>
            ))
          : energyData && (
              <div className="data-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Building Type</th>
                      <th>Energy Use</th>
                      <th>Natural Gas</th>
                      <th>Emissions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {energyData.cohorts.map((c) => (
                      <tr key={c.cohort_id}>
                        <td title={`${c.reporting_records} properties`}>{c.property_type}</td>
                        <td>{c.median_site_eui !== null ? c.median_site_eui.toFixed(2) : '—'}</td>
                        <td>{c.median_gas_intensity !== null ? c.median_gas_intensity.toFixed(2) : '—'}</td>
                        <td>{c.median_ghg_intensity !== null ? c.median_ghg_intensity.toFixed(1) : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
      </div>
    </>
  );
}
