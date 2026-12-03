/**
 * Side-by-Side Watchlist Site Comparison Modal
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { downloadTextFile, exportRowsToCsv } from './csvExport';
import { printSiteComparisonReport } from './printReport';
import type { SiteComparisonResponse } from './types';

interface SiteCompareModalProps {
  comparison: SiteComparisonResponse;
  onClose: () => void;
  onInspectSite: (lon: number, lat: number) => void;
}

export function SiteCompareModal({ comparison, onClose, onInspectSite }: SiteCompareModalProps) {
  function handleExportCsv() {
    const csvRows = comparison.sites.map((s) => ({
      site: s.display_label,
      ward: s.ward_name || 'Toronto',
      lon: s.lon,
      lat: s.lat,
      zoning: s.zoning.zn_zone || '',
      fsi_cap: s.zoning.fsi_total ?? '',
      height_cap_m: s.zoning.height_cap_m ?? '',
      existing_height_m: s.building?.max_height_m ?? '',
      headroom_m: s.height_headroom_m ?? '',
      footprint_m2: s.building?.footprint_area_m2 ?? '',
      lidar_m: s.lidar_elevation.elevation_cgvd2013_m ?? '',
      aic_apps_350m: s.nearby_apps_count,
      under_review_apps: s.under_review_apps_count,
      road_closures_350m: s.nearby_roads_count,
      nearest_facility: s.nearest_facility_name || '',
      ewrb_eui: s.energy_benchmark?.median_site_eui_gj_m2 ?? '',
      ewrb_ghg: s.energy_benchmark?.median_ghg_kgco2e_m2 ?? '',
      sha256: s.dossier_sha256,
    }));
    exportRowsToCsv(
      `toronto-site-comparison-${comparison.count}.csv`,
      [
        { key: 'site', header: 'Site / Address' },
        { key: 'ward', header: 'Ward' },
        { key: 'lon', header: 'Longitude' },
        { key: 'lat', header: 'Latitude' },
        { key: 'zoning', header: 'Zoning' },
        { key: 'fsi_cap', header: 'FSI Cap' },
        { key: 'height_cap_m', header: 'Height Cap (m)' },
        { key: 'existing_height_m', header: 'Existing Height (m)' },
        { key: 'headroom_m', header: 'Headroom to Cap (m)' },
        { key: 'footprint_m2', header: 'Footprint (m2)' },
        { key: 'lidar_m', header: 'LiDAR Ground (m)' },
        { key: 'aic_apps_350m', header: 'Nearby AIC Apps (350m)' },
        { key: 'under_review_apps', header: 'Under Review Apps' },
        { key: 'road_closures_350m', header: 'Road Closures (350m)' },
        { key: 'nearest_facility', header: 'Nearest Civic Facility' },
        { key: 'ewrb_eui', header: 'EWRB Median EUI' },
        { key: 'ewrb_ghg', header: 'EWRB Median GHG' },
        { key: 'sha256', header: 'Dossier SHA-256' },
      ],
      csvRows
    );
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="brief-modal compare-modal" onClick={(e) => e.stopPropagation()}>
        <div className="brief-modal-header">
          <div>
            <h2>Side-by-Side Site Dossier Comparison ({comparison.count} Sites)</h2>
            <p>
              Comparison SHA-256: <code>{comparison.comparison_sha256.slice(0, 24)}…</code> · EPSG:2952
            </p>
          </div>
          <div className="brief-modal-actions">
            <button type="button" className="mini-btn" onClick={handleExportCsv}>
              Export CSV
            </button>
            <button
              type="button"
              className="mini-btn"
              onClick={() =>
                downloadTextFile(
                  `toronto-site-comparison-${comparison.count}.md`,
                  comparison.markdown,
                  'text/markdown;charset=utf-8'
                )
              }
            >
              Download .MD
            </button>
            <button
              type="button"
              className="civic-btn-primary"
              style={{ width: 'auto' }}
              onClick={() => printSiteComparisonReport(comparison)}
            >
              Print / Save PDF
            </button>
            <button type="button" className="mini-btn" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        <div className="compare-table-scroll">
          <table className="compare-table">
            <thead>
              <tr>
                <th>Metric</th>
                {comparison.sites.map((s) => (
                  <th key={s.dossier_sha256 + s.lon}>
                    <div className="compare-col-title">{s.display_label}</div>
                    <div className="compare-col-sub">
                      <span>{s.ward_name || 'Toronto'}</span>
                      <button
                        type="button"
                        className="mini-btn"
                        onClick={() => {
                          onInspectSite(s.lon, s.lat);
                          onClose();
                        }}
                      >
                        Fly Here
                      </button>
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th>Zoning By-law 569-2013</th>
                {comparison.sites.map((s) => (
                  <td key={`z-${s.lon}-${s.lat}`}>
                    <strong>{s.zoning.zn_zone || '—'}</strong>
                    {s.zoning.zn_holding ? ` (H: ${s.zoning.zn_holding})` : ''}
                  </td>
                ))}
              </tr>
              <tr>
                <th>Height Overlay &amp; FSI Cap</th>
                {comparison.sites.map((s) => (
                  <td key={`cap-${s.lon}-${s.lat}`}>
                    {s.zoning.height_cap_m !== null ? `${s.zoning.height_cap_m} m` : 'No overlay'}
                    {s.zoning.fsi_total !== null ? ` · FSI ${s.zoning.fsi_total}` : ''}
                  </td>
                ))}
              </tr>
              <tr>
                <th>Existing Building Massing</th>
                {comparison.sites.map((s) => (
                  <td key={`bldg-${s.lon}-${s.lat}`}>
                    {s.building
                      ? `${s.building.max_height_m ?? '—'} m (~${s.building.estimated_storeys ?? '?'} fl) · ${s.building.footprint_area_m2.toLocaleString()} m²`
                      : 'Open parcel / no massing'}
                  </td>
                ))}
              </tr>
              <tr>
                <th>Vertical Headroom to Cap</th>
                {comparison.sites.map((s) => (
                  <td key={`hr-${s.lon}-${s.lat}`}>
                    {s.height_headroom_m !== null ? (
                      <span className={s.height_headroom_m > 0 ? 'pill pill-emerald' : 'pill pill-amber'}>
                        {s.height_headroom_m > 0
                          ? `+${s.height_headroom_m.toFixed(1)} m available`
                          : `${s.height_headroom_m.toFixed(1)} m vs cap`}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                ))}
              </tr>
              <tr>
                <th>2023 LiDAR Ground (CGVD2013)</th>
                {comparison.sites.map((s) => (
                  <td key={`lid-${s.lon}-${s.lat}`}>
                    {s.lidar_elevation.elevation_cgvd2013_m !== null
                      ? `${s.lidar_elevation.elevation_cgvd2013_m.toFixed(1)} m`
                      : 'Outside TIN'}
                  </td>
                ))}
              </tr>
              <tr>
                <th>Nearby AIC Apps (350m)</th>
                {comparison.sites.map((s) => (
                  <td key={`aic-${s.lon}-${s.lat}`}>
                    <strong>{s.nearby_apps_count}</strong> total ·{' '}
                    <span className="pill pill-blue">{s.under_review_apps_count} Under Review</span>
                  </td>
                ))}
              </tr>
              <tr>
                <th>Active Road Closures (350m)</th>
                {comparison.sites.map((s) => (
                  <td key={`rd-${s.lon}-${s.lat}`}>
                    {s.nearby_roads_count} closures ·{' '}
                    <span className={s.high_impact_roads_count > 0 ? 'pill pill-red' : 'pill pill-slate'}>
                      {s.high_impact_roads_count} High
                    </span>
                  </td>
                ))}
              </tr>
              <tr>
                <th>Nearest Civic Facility</th>
                {comparison.sites.map((s) => (
                  <td key={`fac-${s.lon}-${s.lat}`}>
                    {s.nearest_facility_name && s.nearest_facility_m !== null
                      ? `${s.nearest_facility_name} (${Math.round(s.nearest_facility_m)} m)`
                      : 'None within 1 km'}
                  </td>
                ))}
              </tr>
              <tr>
                <th>2024 EWRB Benchmark</th>
                {comparison.sites.map((s) => (
                  <td key={`ewrb-${s.lon}-${s.lat}`}>
                    {s.energy_benchmark ? (
                      <>
                        {s.energy_benchmark.property_type}:{' '}
                        <strong>{s.energy_benchmark.median_site_eui_gj_m2?.toFixed(2) ?? '—'} GJ/m²</strong> ·{' '}
                        {s.energy_benchmark.median_ghg_kgco2e_m2?.toFixed(1) ?? '—'} kgCO₂e/m²
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                ))}
              </tr>
              <tr>
                <th>Dossier Proof SHA-256</th>
                {comparison.sites.map((s) => (
                  <td key={`sha-${s.lon}-${s.lat}`}>
                    <code>{s.dossier_sha256.slice(0, 16)}…</code>
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
