/**
 * Clean Daylight Print / PDF Report Generators for City of Toronto Site Dossiers
 * and Side-by-Side Watchlist Comparisons.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { downloadTextFile } from './csvExport';
import type { BylawFeasibilityResult } from './feasibility';
import type {
  NeighbourhoodBrief,
  ParcelAssemblyResult,
  ShadowHousingResult,
  SiteComparisonResponse,
  SiteDossier,
} from './types';

function escapeHtml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const PRINT_STYLES = `
  @page { margin: 14mm; size: letter portrait; }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 20px 24px;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 12px;
    line-height: 1.45;
  }
  .report-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    border-bottom: 2px solid #0f172a;
    padding-bottom: 10px;
    margin-bottom: 16px;
  }
  .brand-kicker {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #2563eb;
    margin-bottom: 4px;
  }
  h1 { margin: 0; font-size: 20px; line-height: 1.2; }
  .subtitle { color: #475569; font-size: 12px; margin-top: 3px; }
  .meta-right { text-align: right; font-size: 11px; color: #475569; }
  .kpi-row {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .kpi-card {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 9px 11px;
    background: #f8fafc;
  }
  .kpi-card .k { font-size: 10px; text-transform: uppercase; color: #64748b; font-weight: 600; }
  .kpi-card .v { font-size: 15px; font-weight: 700; color: #0f172a; margin-top: 2px; }
  .kpi-card .s { font-size: 10.5px; color: #475569; margin-top: 2px; }
  h2 {
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #334155;
    border-bottom: 1px solid #e2e8f0;
    padding-bottom: 4px;
    margin: 16px 0 8px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 12px;
    font-size: 11.5px;
  }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 6px 8px;
    text-align: left;
    vertical-align: top;
  }
  th { background: #f1f5f9; font-weight: 700; color: #0f172a; }
  .footer {
    margin-top: 18px;
    padding-top: 10px;
    border-top: 1px solid #cbd5e1;
    font-size: 10px;
    color: #64748b;
    display: flex;
    justify-content: space-between;
  }
  .no-print {
    margin-bottom: 14px;
    display: flex;
    gap: 8px;
    justify-content: flex-end;
  }
  .print-btn {
    background: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 7px 13px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  @media print {
    .no-print { display: none; }
    body { padding: 0; }
  }
`;

function safeAccentHex(hex?: string | null): string {
  const clean = (hex || '').trim();
  return /^#[0-9a-fA-F]{6}$/.test(clean) ? clean : '#1d4ed8';
}

function openPrintHtml(title: string, bodyHtml: string, fallbackFilename: string, accentHex?: string | null): void {
  const accent = safeAccentHex(accentHex);
  const customStyles = `${PRINT_STYLES}
    .brand-kicker { color: ${accent}; }
    .print-btn { background: ${accent}; }
    .report-header { border-bottom-color: ${accent}; }
    .brand-logo-img { max-height: 36px; max-width: 140px; object-fit: contain; display: block; margin-bottom: 6px; }
  `;
  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>${escapeHtml(title)}</title>
  <style>${customStyles}</style>
</head>
<body>
  <div class="no-print">
    <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
  </div>
  ${bodyHtml}
</body>
</html>`;

  const popup = window.open('', '_blank', 'width=1040,height=820');
  if (!popup) {
    downloadTextFile(fallbackFilename, html, 'text/html;charset=utf-8');
    return;
  }
  popup.document.open();
  popup.document.write(html);
  popup.document.close();
  popup.focus();
  window.setTimeout(() => {
    try {
      popup.print();
    } catch {
      // User can trigger button directly
    }
  }, 220);
}

export interface ReportBranding {
  firmName?: string | null;
  preparedBy?: string | null;
  logoUrl?: string | null;
  accentHex?: string | null;
  shareId?: string | null;
  receiptSha256?: string | null;
}

const LEGAL_DISCLAIMER =
  'Preliminary informational screening only based on City of Toronto Open Data (OGL-Toronto). Does not constitute legal advice or a Registered Professional Planner (RPP) planning opinion; verify site-specific By-law 569-2013 exceptions and Official Plan amendments before submission.';

function renderBrandLogoImg(branding?: ReportBranding | null): string {
  const raw = (branding?.logoUrl || '').trim();
  if (!raw) return '';
  if (!raw.startsWith('https://') && !raw.startsWith('data:image/')) return '';
  return `<img src="${escapeHtml(raw)}" alt="Firm Logo" class="brand-logo-img" />`;
}

function formatBrandKicker(defaultLabel: string, branding?: ReportBranding | null): string {
  const firm = branding?.firmName?.trim();
  const author = branding?.preparedBy?.trim();
  if (firm && author) return `${escapeHtml(firm)} · Prepared by ${escapeHtml(author)} · ${escapeHtml(defaultLabel)}`;
  if (firm) return `${escapeHtml(firm)} · ${escapeHtml(defaultLabel)}`;
  if (author) return `Prepared by ${escapeHtml(author)} · ${escapeHtml(defaultLabel)}`;
  return `Toronto Civic Twin · ${escapeHtml(defaultLabel)}`;
}

export function printSiteDossierReport(dossier: SiteDossier, branding?: ReportBranding | null): void {
  const siteTitle =
    dossier.matched_address ||
    dossier.building?.feature_id ||
    `Toronto Site (${dossier.lat.toFixed(5)}, ${dossier.lon.toFixed(5)})`;

  const appsRows =
    dossier.nearby_applications.length > 0
      ? dossier.nearby_applications
          .map(
            (a) =>
              `<tr><td><code>${escapeHtml(a.application_num)}</code></td><td>${escapeHtml(
                a.application_type || '—'
              )}</td><td>${escapeHtml(a.status || '—')}</td><td>${escapeHtml(a.address || '—')}</td><td>${Math.round(
                a.distance_m
              )} m</td></tr>`
          )
          .join('')
      : '<tr><td colspan="5">No City AIC applications recorded within 350 m.</td></tr>';

  const roadRows =
    dossier.nearby_road_restrictions.length > 0
      ? dossier.nearby_road_restrictions
          .map(
            (r) =>
              `<tr><td>${escapeHtml(r.road)}</td><td>${escapeHtml(r.max_impact)}</td><td>${escapeHtml(
                r.source
              )}</td><td>${escapeHtml(r.schedule)}</td><td>${Math.round(r.distance_m)} m</td></tr>`
          )
          .join('')
      : '<tr><td colspan="5">No active road restrictions within 350 m.</td></tr>';

  const permitRows =
    dossier.nearby_permits && dossier.nearby_permits.length > 0
      ? dossier.nearby_permits
          .map(
            (p) =>
              `<tr><td><code>${escapeHtml(p.permit_num)}</code></td><td>${escapeHtml(p.permit_type)}</td><td>${escapeHtml(
                p.status
              )}</td><td>${
                p.est_const_cost !== null ? `$${Math.round(p.est_const_cost).toLocaleString()}` : '—'
              }</td><td>${Math.round(p.distance_m)} m</td></tr>`
          )
          .join('')
      : '<tr><td colspan="5">No citywide building permits recorded within 150 m.</td></tr>';

  const body = `
    <header class="report-header">
      <div>
        ${renderBrandLogoImg(branding)}
        <div class="brand-kicker">${formatBrandKicker('City of Toronto Spatial Dossier', branding)}</div>
        <h1>${escapeHtml(siteTitle)}</h1>
        <div class="subtitle">${escapeHtml(dossier.ward_name || 'City of Toronto')} · WGS84 ${dossier.lat.toFixed(
          5
        )}, ${dossier.lon.toFixed(5)}</div>
      </div>
      <div class="meta-right">
        <div><strong>Generated:</strong> ${new Date().toISOString().slice(0, 10)}</div>
        <div><strong>CRS Engine:</strong> EPSG:2952</div>
      </div>
    </header>

    <section class="kpi-row">
      <div class="kpi-card">
        <div class="k">Zoning By-law 569-2013</div>
        <div class="v">${escapeHtml(dossier.zoning.zn_zone || 'Outside 569-2013')}</div>
        <div class="s">${
          dossier.zoning.height_cap_m !== null ? `Height Cap ${dossier.zoning.height_cap_m} m` : 'No height overlay'
        }${dossier.zoning.fsi_total !== null ? ` · FSI ${dossier.zoning.fsi_total}` : ''}${
          dossier.parcel ? ` · Parcel ${dossier.parcel.lot_area_m2.toLocaleString()} m²` : ''
        }</div>
      </div>
      <div class="kpi-card">
        <div class="k">Existing Massing</div>
        <div class="v">${
          dossier.building?.max_height_m !== null && dossier.building?.max_height_m !== undefined
            ? `${dossier.building.max_height_m} m`
            : 'Open / No Massing'
        }</div>
        <div class="s">${
          dossier.building
            ? `~${dossier.building.estimated_storeys ?? '?'} fl · ${dossier.building.footprint_area_m2.toLocaleString()} m²`
            : 'Toronto 2025 3D Massing'
        }</div>
      </div>
      <div class="kpi-card">
        <div class="k">2023 LiDAR Ground</div>
        <div class="v">${
          dossier.lidar_elevation.elevation_cgvd2013_m !== null
            ? `${dossier.lidar_elevation.elevation_cgvd2013_m.toFixed(1)} m`
            : 'Outside TIN'
        }</div>
        <div class="s">CGVD2013 Orthometric</div>
      </div>
      <div class="kpi-card">
        <div class="k">2024 Ontario EWRB</div>
        <div class="v">${
          dossier.energy_benchmark?.median_site_eui_gj_m2 !== null &&
          dossier.energy_benchmark?.median_site_eui_gj_m2 !== undefined
            ? `${dossier.energy_benchmark.median_site_eui_gj_m2.toFixed(2)} GJ/m²`
            : '—'
        }</div>
        <div class="s">${escapeHtml(dossier.energy_benchmark?.property_type || 'No peer cohort')}</div>
      </div>
    </section>

    <h2>Nearby AIC Development Applications (within 350 m)</h2>
    <table>
      <thead><tr><th>App #</th><th>Type</th><th>Status</th><th>Address</th><th>Dist.</th></tr></thead>
      <tbody>${appsRows}</tbody>
    </table>

    <h2>Nearby Active Building Permits (within 150 m)</h2>
    <table>
      <thead><tr><th>Permit #</th><th>Type</th><th>Status</th><th>Est. Value</th><th>Dist.</th></tr></thead>
      <tbody>${permitRows}</tbody>
    </table>

    <h2>Nearby Road Restrictions (within 350 m)</h2>
    <table>
      <thead><tr><th>Corridor</th><th>Impact</th><th>Agency</th><th>Schedule</th><th>Dist.</th></tr></thead>
      <tbody>${roadRows}</tbody>
    </table>

    <footer class="footer">
      <span>${escapeHtml(LEGAL_DISCLAIMER)}</span>
      <span>SHA-256: <code>${escapeHtml(dossier.dossier_sha256.slice(0, 24))}…</code></span>
    </footer>
  `;

  openPrintHtml(
    `Site Dossier — ${siteTitle}`,
    body,
    `site-dossier-${dossier.lon.toFixed(4)}-${dossier.lat.toFixed(4)}.html`,
    branding?.accentHex
  );
}

export function printSiteComparisonReport(
  comparison: SiteComparisonResponse,
  branding?: ReportBranding | null
): void {
  const thCells = comparison.sites.map((s) => `<th>${escapeHtml(s.display_label)}</th>`).join('');
  const makeRow = (label: string, fn: (s: SiteComparisonResponse['sites'][number]) => string) =>
    `<tr><th>${escapeHtml(label)}</th>${comparison.sites.map((s) => `<td>${fn(s)}</td>`).join('')}</tr>`;

  const rowsHtml = [
    makeRow('Coordinates', (s) => `${s.lat.toFixed(5)}, ${s.lon.toFixed(5)}`),
    makeRow('Ward', (s) => escapeHtml(s.ward_name || 'Toronto')),
    makeRow('Zoning 569-2013', (s) => escapeHtml(s.zoning.zn_zone || '—')),
    makeRow('FSI Cap', (s) => (s.zoning.fsi_total !== null ? String(s.zoning.fsi_total) : '—')),
    makeRow('Height Cap', (s) => (s.zoning.height_cap_m !== null ? `${s.zoning.height_cap_m} m` : '—')),
    makeRow('Existing Massing', (s) =>
      s.building
        ? `${s.building.max_height_m ?? '—'} m · ${s.building.footprint_area_m2.toLocaleString()} m²`
        : 'Open lot'
    ),
    makeRow('Vertical Headroom', (s) =>
      s.height_headroom_m !== null ? `${s.height_headroom_m >= 0 ? '+' : ''}${s.height_headroom_m.toFixed(1)} m` : '—'
    ),
    makeRow('2023 LiDAR (CGVD2013)', (s) =>
      s.lidar_elevation.elevation_cgvd2013_m !== null ? `${s.lidar_elevation.elevation_cgvd2013_m.toFixed(1)} m` : '—'
    ),
    makeRow('AIC Apps (350m)', (s) => `${s.nearby_apps_count} (${s.under_review_apps_count} Under Review)`),
    makeRow('Road Closures (350m)', (s) => `${s.nearby_roads_count} (${s.high_impact_roads_count} High)`),
    makeRow('Nearest Facility', (s) =>
      s.nearest_facility_name && s.nearest_facility_m !== null
        ? `${escapeHtml(s.nearest_facility_name)} (${Math.round(s.nearest_facility_m)} m)`
        : '—'
    ),
    makeRow('EWRB Median EUI / GHG', (s) =>
      s.energy_benchmark?.median_site_eui_gj_m2 !== null &&
      s.energy_benchmark?.median_site_eui_gj_m2 !== undefined
        ? `${s.energy_benchmark.median_site_eui_gj_m2.toFixed(2)} GJ/m² · ${
            s.energy_benchmark.median_ghg_kgco2e_m2?.toFixed(1) ?? '—'
          } kgCO₂e/m²`
        : '—'
    ),
  ].join('');

  const body = `
    <header class="report-header">
      <div>
        <div class="brand-kicker">${formatBrandKicker('Side-by-Side Watchlist Comparison', branding)}</div>
        <h1>Toronto Site Comparison (${comparison.count} Sites)</h1>
        <div class="subtitle">Deterministic EPSG:2952 Zoning, Massing, LiDAR, AIC Pipeline &amp; Energy Benchmarks</div>
      </div>
      <div class="meta-right">
        <div><strong>Generated:</strong> ${new Date().toISOString().slice(0, 10)}</div>
        <div><strong>Version:</strong> ${escapeHtml(comparison.tool_version)}</div>
      </div>
    </header>
    <table>
      <thead><tr><th>Metric</th>${thCells}</tr></thead>
      <tbody>${rowsHtml}</tbody>
    </table>
    <footer class="footer">
      <span>${escapeHtml(LEGAL_DISCLAIMER)}</span>
      <span>Comparison SHA-256: <code>${escapeHtml(comparison.comparison_sha256.slice(0, 24))}…</code></span>
    </footer>
  `;

  openPrintHtml(
    `ASTER Civic — ${comparison.count}-Site Comparison`,
    body,
    `aster-civic-site-comparison-${comparison.count}.html`
  );
}

export function printNeighbourhoodBriefReport(brief: NeighbourhoodBrief): void {
  const appsRows =
    brief.top_applications.length > 0
      ? brief.top_applications
          .map(
            (a) =>
              `<tr><td><code>${escapeHtml(a.application_num)}</code></td><td>${escapeHtml(
                a.application_type || '—'
              )}</td><td>${escapeHtml(a.status || '—')}</td><td>${escapeHtml(a.address || '—')}</td></tr>`
          )
          .join('')
      : '<tr><td colspan="4">No development applications recorded in this neighbourhood.</td></tr>';

  const permitRows =
    brief.top_permits.length > 0
      ? brief.top_permits
          .map(
            (p) =>
              `<tr><td><code>${escapeHtml(p.permit_num)}</code></td><td>${escapeHtml(p.permit_type)}</td><td>${escapeHtml(
                p.address || '—'
              )}</td><td>${
                p.est_const_cost !== null ? `$${Math.round(p.est_const_cost).toLocaleString()}` : '—'
              }</td><td>${p.dwelling_units_created > 0 ? `+${p.dwelling_units_created}` : '0'}</td></tr>`
          )
          .join('')
      : '<tr><td colspan="5">No active building permits recorded.</td></tr>';

  const body = `
    <header class="report-header">
      <div>
        <div class="brand-kicker">ASTER Civic · City of Toronto Neighbourhood Brief</div>
        <h1>${escapeHtml(brief.area_name)} (#${escapeHtml(brief.area_code)})</h1>
        <div class="subtitle">${escapeHtml(brief.classification || 'City of Toronto Neighbourhood')} · ${brief.area_km2.toFixed(
          2
        )} km²</div>
      </div>
      <div class="meta-right">
        <div><strong>Generated:</strong> ${new Date().toISOString().slice(0, 10)}</div>
        <div><strong>CRS Engine:</strong> EPSG:2952</div>
      </div>
    </header>

    <section class="kpi-row">
      <div class="kpi-card">
        <div class="k">AIC Pipeline</div>
        <div class="v">${brief.under_review_apps.toLocaleString()} Under Review</div>
        <div class="s">${brief.total_apps.toLocaleString()} total AIC applications</div>
      </div>
      <div class="kpi-card">
        <div class="k">Active Permits</div>
        <div class="v">${brief.active_permits.toLocaleString()}</div>
        <div class="s">+$${brief.dwelling_units_created.toLocaleString()} new housing units</div>
      </div>
      <div class="kpi-card">
        <div class="k">Est. Construction Value</div>
        <div class="v">$${brief.est_const_cost_m.toLocaleString()}M</div>
        <div class="s">Reported across active permits</div>
      </div>
      <div class="kpi-card">
        <div class="k">Civic Ops &amp; Assets</div>
        <div class="v">${brief.high_impact_roads_count} High-Impact Road Ops</div>
        <div class="s">${brief.civic_facilities_count} municipal reporting facilities</div>
      </div>
    </section>

    <h2>Key AIC Development Applications</h2>
    <table>
      <thead><tr><th>App #</th><th>Type</th><th>Status</th><th>Address</th></tr></thead>
      <tbody>${appsRows}</tbody>
    </table>

    <h2>Largest Active Building Permits</h2>
    <table>
      <thead><tr><th>Permit #</th><th>Type</th><th>Address</th><th>Est. Value</th><th>New Units</th></tr></thead>
      <tbody>${permitRows}</tbody>
    </table>

    <footer class="footer">
      <span>Sources: City of Toronto Open Data (Neighbourhoods, AIC Applications, Active Building Permits, Road Restrictions)</span>
      <span>SHA-256: <code>${escapeHtml(brief.brief_sha256.slice(0, 24))}…</code></span>
    </footer>
  `;

  openPrintHtml(
    `Neighbourhood Brief — ${brief.area_name}`,
    body,
    `toronto-neighbourhood-${brief.area_code}.html`
  );
}

export function printPreAppScreeningMemo(
  dossier: SiteDossier,
  result: BylawFeasibilityResult,
  proposed: { heightM: number; storeys: number; lotAreaM2: number; gfaM2: number },
  shadowHousing?: ShadowHousingResult | null,
  branding?: ReportBranding | null,
  assembly?: ParcelAssemblyResult | null
): void {
  const title = dossier.matched_address || `Toronto Site (${dossier.lat.toFixed(5)}, ${dossier.lon.toFixed(5)})`;
  const flagItems = result.flags.map((f) => `<li>${escapeHtml(f)}</li>`).join('');
  const nextStepItems = result.nextSteps.map((s) => `<li>${escapeHtml(s)}</li>`).join('');
  const exceptionLine = dossier.zoning.zn_string
    ? `${dossier.zoning.zn_string}${dossier.zoning.has_exception && dossier.zoning.exception_number ? ` (Exception x${dossier.zoning.exception_number})` : ''}`
    : result.zoningLabel;
  const assemblyHtml =
    assembly && assembly.parcel_count > 1
      ? `<h2>Multi-Parcel Land Assembly (${assembly.parcel_count} Parcels · ${
          assembly.is_contiguous ? 'Contiguous' : 'Non-Contiguous'
        })</h2>
         <table>
           <thead><tr><th>Parcel ID</th><th>Address</th><th>Area (m²)</th><th>Est. Frontage × Depth</th></tr></thead>
           <tbody>
             ${assembly.parcels
               .map(
                 (p) =>
                   `<tr><td><code>${escapeHtml(p.parcel_id)}</code></td><td>${escapeHtml(
                     p.address || 'Parcel'
                   )}</td><td>${p.area_m2.toLocaleString()}</td><td>${p.est_frontage_m ?? '—'} m × ${
                     p.est_depth_m ?? '—'
                   } m</td></tr>`
               )
               .join('')}
           </tbody>
         </table>`
      : '';

  const body = `
    <header class="report-header">
      <div>
        ${renderBrandLogoImg(branding)}
        <div class="brand-kicker">${formatBrandKicker('Pre-Application By-law 569-2013 Screening Memo', branding)}</div>
        <h1>${escapeHtml(title)}</h1>
        <div class="subtitle">${
          dossier.neighbourhood_name ? `${escapeHtml(dossier.neighbourhood_name)} · ` : ''
        }${escapeHtml(dossier.ward_name || 'City of Toronto')} · ${dossier.lat.toFixed(5)}, ${dossier.lon.toFixed(5)}</div>
      </div>
      <div class="meta-right">
        <div><strong>Pathway:</strong> ${escapeHtml(result.pathwayLabel)}</div>
        <div><strong>Date:</strong> ${new Date().toISOString().slice(0, 10)}</div>
      </div>
    </header>

    <section class="kpi-row">
      <div class="kpi-card">
        <div class="k">Approval Pathway</div>
        <div class="v">${escapeHtml(result.pathwayLabel)}</div>
        <div class="s">${escapeHtml(exceptionLine)}</div>
      </div>
      <div class="kpi-card">
        <div class="k">Proposed Height</div>
        <div class="v">${proposed.heightM} m (~${proposed.storeys} fl)</div>
        <div class="s">Cap: ${
          dossier.zoning.height_cap_m !== null ? `${dossier.zoning.height_cap_m} m` : 'No fixed overlay'
        }</div>
      </div>
      <div class="kpi-card">
        <div class="k">Proposed GFA / FSI</div>
        <div class="v">${proposed.gfaM2.toLocaleString()} m² (${result.impliedFsi}×)</div>
        <div class="s">Lot area ${proposed.lotAreaM2.toLocaleString()} m²${
          dossier.zoning.fsi_total !== null ? ` · Cap ${dossier.zoning.fsi_total}×` : ''
        }</div>
      </div>
      <div class="kpi-card">
        <div class="k">Site Context &amp; CoA (500 m)</div>
        <div class="v">${
          dossier.coa_precedent_stats && dossier.coa_precedent_stats.approval_rate_pct !== null
            ? `${dossier.coa_precedent_stats.approval_rate_pct}% CoA Approval`
            : `${dossier.nearby_applications.length} Nearby Filings`
        }</div>
        <div class="s">${
          dossier.coa_precedent_stats && dossier.coa_precedent_stats.total_500m > 0
            ? `${dossier.coa_precedent_stats.approved_500m} approved / ${dossier.coa_precedent_stats.refused_500m} refused · `
            : ''
        }${dossier.nearby_applications.length} AIC · ${dossier.nearby_permits?.length ?? 0} permits</div>
      </div>
    </section>

    <h2>Assessment Summary</h2>
    <p>${escapeHtml(result.summary)}</p>

    ${assemblyHtml}

    <h2>By-law 569-2013 Compliance Flags</h2>
    <ul>${flagItems}</ul>

    ${
      shadowHousing
        ? `<h2>3D Shadow &amp; Yield Simulation Context</h2>
           <table>
             <tbody>
               <tr><th>Estimated Units</th><td>${shadowHousing.housing_yield.estimated_total_units} units (~${shadowHousing.housing_yield.estimated_residents} residents)</td></tr>
               <tr><th>Buildings Shaded (Selected Hour / Sweep)</th><td>${shadowHousing.shaded_buildings_at_selected_hour} / ${shadowHousing.shaded_buildings_in_sweep}</td></tr>
               <tr><th>Open Space / Parks Shaded (Sweep)</th><td>${Math.round(shadowHousing.shaded_open_space_m2_sweep).toLocaleString()} m²</td></tr>
             </tbody>
           </table>`
        : ''
    }

    <h2>Recommended Pre-Application Steps</h2>
    <ol>${nextStepItems}</ol>

    <footer class="footer">
      <span>${escapeHtml(LEGAL_DISCLAIMER)}</span>
      <span>${branding?.shareId ? `Share ID: <code>${escapeHtml(branding.shareId)}</code> · ` : ''}SHA-256: <code>${escapeHtml(
        (branding?.receiptSha256 || assembly?.assembly_sha256 || dossier.dossier_sha256).slice(0, 20)
      )}…</code></span>
    </footer>
  `;

  openPrintHtml(
    `Pre-App Screening Memo — ${title}`,
    body,
    `pre-app-screening-${dossier.lon.toFixed(4)}-${dossier.lat.toFixed(4)}.html`,
    branding?.accentHex
  );
}
