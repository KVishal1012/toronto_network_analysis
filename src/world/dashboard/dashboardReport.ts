/**
 * ASTER Civic — Print / PDF Summary Report Generator
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { downloadTextFile } from '../csvExport';
import type {
  DashboardKpi,
  DashboardPillar,
  HospitalsResponse,
  InfrastructureResponse,
  OverviewResponse,
  ParksResponse,
  RoadsResponse,
  TransitResponse,
  WasteResponse,
  YearCompareResponse,
} from './dashboardTypes';

function escapeHtml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const PILLAR_TITLES: Record<DashboardPillar, string> = {
  overview: 'City Overview',
  map: 'Civic Map',
  roads: 'Roads & Safety',
  transit: 'Transit & Mobility',
  safety: 'Public Safety',
  housing: 'Housing & Shelter',
  climate: 'Climate & Environment',
  renters: 'Renters & Main Street',
  finances: 'City Finances',
  education: 'Childcare, Schools & Libraries',
  governance: 'Governance & Service Equity',
  waste: 'Waste & Recycling',
  infrastructure: 'Infrastructure & 311',
  hospitals: 'Hospitals & Paramedics',
  parks: 'Parks & Green Space',
};

const REPORT_STYLES = `
  @page { margin: 14mm; size: letter portrait; }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 20px 24px;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 11.5px;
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
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 10px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: #1d4ed8;
    margin-bottom: 4px;
  }
  .brand-pill {
    display: inline-block;
    padding: 1px 6px;
    border-radius: 4px;
    background: #0f172a;
    color: #ffffff;
  }
  h1 { margin: 0; font-size: 20px; line-height: 1.2; }
  .subtitle { color: #475569; font-size: 11.5px; margin-top: 3px; }
  .meta-right { text-align: right; font-size: 10.5px; color: #475569; white-space: nowrap; }
  .kpi-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 9px;
    margin-bottom: 14px;
  }
  .kpi-row.cols-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .kpi-card {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 10px;
    background: #f8fafc;
    break-inside: avoid;
  }
  .kpi-card .k { font-size: 9.5px; text-transform: uppercase; color: #64748b; font-weight: 700; }
  .kpi-card .v { font-size: 16px; font-weight: 700; color: #0f172a; margin-top: 2px; }
  .kpi-card .s { font-size: 10px; color: #475569; margin-top: 2px; }
  h2 {
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #334155;
    border-bottom: 1px solid #e2e8f0;
    padding-bottom: 4px;
    margin: 16px 0 8px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 12px;
    font-size: 10.5px;
    break-inside: auto;
  }
  tr { break-inside: avoid; }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 5px 7px;
    text-align: left;
    vertical-align: top;
  }
  th { background: #f1f5f9; font-weight: 700; color: #0f172a; }
  .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .signal-list { margin: 0 0 12px; padding-left: 16px; }
  .signal-list li { margin-bottom: 4px; }
  .footer {
    margin-top: 18px;
    padding-top: 9px;
    border-top: 1px solid #cbd5e1;
    font-size: 9.5px;
    color: #64748b;
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }
  @media print {
    body { padding: 0; }
    .no-print { display: none !important; }
  }
`;

export interface CivicReportArgs {
  pillar: DashboardPillar;
  scopeLabel: string;
  yearLabel: string;
  kpis: DashboardKpi[];
  compareData: YearCompareResponse | null;
  overview: OverviewResponse | null;
  roads: RoadsResponse | null;
  transit: TransitResponse | null;
  waste: WasteResponse | null;
  infra: InfrastructureResponse | null;
  hospitals: HospitalsResponse | null;
  parks: ParksResponse | null;
  datasetCount: number;
}

function renderTable(headers: string[], rows: Array<Array<{ text: string; num?: boolean }>>): string {
  if (rows.length === 0) return '';
  const thead = headers
    .map((h) => `<th${h.startsWith('#') ? ' class="num"' : ''}>${escapeHtml(h.replace(/^#/, ''))}</th>`)
    .join('');
  const tbody = rows
    .map(
      (r) =>
        `<tr>${r
          .map((c) => `<td${c.num ? ' class="num"' : ''}>${escapeHtml(c.text)}</td>`)
          .join('')}</tr>`
    )
    .join('');
  return `<table><thead><tr>${thead}</tr></thead><tbody>${tbody}</tbody></table>`;
}

function buildSectionHtml(args: CivicReportArgs): string {
  const parts: string[] = [];

  if (args.compareData) {
    const cmp = args.compareData;
    parts.push(`<h2>Year Comparison: ${cmp.year_a} vs ${cmp.year_b}</h2>`);
    parts.push(
      renderTable(
        ['Metric', `#${cmp.year_a}`, `#${cmp.year_b}`, '#Change', 'Scope'],
        cmp.metrics.map((m) => [
          { text: m.label },
          { text: m.value_a != null ? `${m.value_a.toLocaleString()}${m.unit}` : '—', num: true },
          { text: m.value_b != null ? `${m.value_b.toLocaleString()}${m.unit}` : '—', num: true },
          {
            text:
              m.has_both && m.diff != null
                ? `${m.diff > 0 ? `+${m.diff.toLocaleString()}` : m.diff.toLocaleString()}${m.unit}${
                    m.pct_change != null ? ` (${m.pct_change > 0 ? `+${m.pct_change}%` : `${m.pct_change}%`})` : ''
                  }`
                : '—',
            num: true,
          },
          { text: m.coverage_note },
        ])
      )
    );
  }

  if (args.pillar === 'overview' && args.overview) {
    if (args.overview.signals.length > 0) {
      parts.push('<h2>Key City Highlights</h2><ul class="signal-list">');
      for (const s of args.overview.signals) {
        parts.push(`<li><strong>${escapeHtml(s.title)}:</strong> ${escapeHtml(s.detail)}</li>`);
      }
      parts.push('</ul>');
    }
    const topWards = [...args.overview.ward_scorecard]
      .sort((a, b) => b.requests_311 - a.requests_311)
      .slice(0, 12);
    parts.push('<h2>Ward-by-Ward Comparison (Top 12 by 311 Volume)</h2>');
    parts.push(
      renderTable(
        ['Ward', 'Name', '#Collisions', '#311 Total', '#311 Open', '#Litter Bins', '#Health Sites', '#Green %'],
        topWards.map((w) => [
          { text: `W${w.ward_number}` },
          { text: w.ward_name },
          { text: w.ksi_total.toLocaleString(), num: true },
          { text: w.requests_311.toLocaleString(), num: true },
          { text: w.open_311.toLocaleString(), num: true },
          { text: w.waste_bins.toLocaleString(), num: true },
          { text: w.health_facilities.toLocaleString(), num: true },
          { text: `${w.parkland_pct}%`, num: true },
        ])
      )
    );
  }

  if (args.pillar === 'roads' && args.roads) {
    parts.push('<h2>Top Wards by Serious &amp; Fatal Collisions</h2>');
    parts.push(
      renderTable(
        ['Ward', 'Name', '#Collisions', '#Fatal'],
        args.roads.by_ward.slice(0, 12).map((w) => [
          { text: `W${w.ward_number}` },
          { text: w.ward_name },
          { text: (w.ksi_count ?? 0).toLocaleString(), num: true },
          { text: (w.fatal_count ?? 0).toLocaleString(), num: true },
        ])
      )
    );
    parts.push('<h2>Active Road Closures (Top 12)</h2>');
    parts.push(
      renderTable(
        ['Road / Location', 'Category', 'Impact'],
        args.roads.closures_table.slice(0, 12).map((c) => [
          { text: c.name },
          { text: c.road_class },
          { text: c.impact },
        ])
      )
    );
  }

  if (args.pillar === 'transit' && args.transit) {
    parts.push('<h2>Top TTC Delay Causes</h2>');
    parts.push(
      renderTable(
        ['Cause', 'Mode', '#Incidents', '#Delay Minutes'],
        args.transit.top_causes.slice(0, 10).map((c) => [
          { text: c.cause },
          { text: c.mode },
          { text: c.incidents.toLocaleString(), num: true },
          { text: c.delay_min.toLocaleString(), num: true },
        ])
      )
    );
    parts.push('<h2>Most Delayed Lines &amp; Routes</h2>');
    parts.push(
      renderTable(
        ['Route / Line', 'Mode', '#Incidents', '#Delay Minutes'],
        args.transit.top_routes.slice(0, 10).map((r) => [
          { text: r.route },
          { text: r.mode },
          { text: r.incidents.toLocaleString(), num: true },
          { text: r.delay_min.toLocaleString(), num: true },
        ])
      )
    );
  }

  if (args.pillar === 'waste' && args.waste) {
    parts.push('<h2>Top Solid Waste 311 Request Categories</h2>');
    parts.push(
      renderTable(
        ['Category', '#Requests'],
        args.waste.sw_311_categories.slice(0, 12).map((c) => [
          { text: c.name },
          { text: c.value.toLocaleString(), num: true },
        ])
      )
    );
    parts.push('<h2>10-Year Solid Waste Capital Budget (CAD $M)</h2>');
    parts.push(
      renderTable(
        ['Year', '#Approved (CAD $M)'],
        args.waste.capital_plan.map((y) => [
          { text: String(y.year) },
          { text: `$${y.cad_millions.toFixed(1)}M`, num: true },
        ])
      )
    );
  }

  if (args.pillar === 'infrastructure' && args.infra) {
    parts.push('<h2>Top 10 City Services by 311 Requests</h2>');
    parts.push(
      renderTable(
        ['City Department', '#Total Requests', '#Open Requests'],
        args.infra.by_division.slice(0, 10).map((d) => [
          { text: d.name },
          { text: d.total.toLocaleString(), num: true },
          { text: d.open_cnt.toLocaleString(), num: true },
        ])
      )
    );
    parts.push('<h2>10-Year Capital Budget by Program (CAD $M)</h2>');
    parts.push(
      renderTable(
        ['Program', '#10-Yr Budget (CAD $M)'],
        args.infra.capital_by_program.slice(0, 10).map((p) => [
          { text: p.name },
          { text: `$${p.cad_millions.toLocaleString()}M`, num: true },
        ])
      )
    );
  }

  if (args.pillar === 'hospitals' && args.hospitals) {
    const er = args.hospitals.er_wait_times;
    if (er && er.hospitals_latest.length > 0) {
      parts.push(`<h2>Toronto Emergency Departments (${escapeHtml(er.latest_period ?? 'Latest')})</h2>`);
      parts.push(
        renderTable(
          ['Hospital', 'Ward', '#Avg Doctor Wait', '#90% Seen Within', '#Minor ≤ 4h', '#Urgent ≤ 8h', '#Admitted Avg', '#Visits'],
          er.hospitals_latest.map((h) => [
            { text: h.org_name },
            { text: h.ward_number ? `W${h.ward_number}` : '—' },
            { text: h.pia_mean_hrs != null ? `${h.pia_mean_hrs}h` : '—', num: true },
            { text: h.pia_p90_hrs != null ? `${h.pia_p90_hrs}h` : '—', num: true },
            { text: h.low_pct_target != null ? `${h.low_pct_target}%` : '—', num: true },
            { text: h.nah_pct_target != null ? `${h.nah_pct_target}%` : '—', num: true },
            { text: h.admit_mean_hrs != null ? `${h.admit_mean_hrs}h` : '—', num: true },
            { text: h.pia_cases != null ? h.pia_cases.toLocaleString() : '—', num: true },
          ])
        )
      );
    }
  }

  if (args.pillar === 'parks' && args.parks) {
    parts.push('<h2>Top Park Amenities</h2>');
    parts.push(
      renderTable(
        ['Amenity', '#Locations'],
        args.parks.top_amenities.slice(0, 12).map((a) => [
          { text: a.name },
          { text: a.value.toLocaleString(), num: true },
        ])
      )
    );
    parts.push('<h2>Top Street Tree Species</h2>');
    parts.push(
      renderTable(
        ['Species', '#Trees', '#Avg Trunk Width (cm)'],
        args.parks.top_species.slice(0, 12).map((s) => [
          { text: s.species },
          { text: s.count.toLocaleString(), num: true },
          { text: s.avg_dbh_cm != null ? String(s.avg_dbh_cm) : '—', num: true },
        ])
      )
    );
  }

  return parts.join('\n');
}

export function printCivicDashboardReport(args: CivicReportArgs): void {
  const title = `ASTER Civic: ${PILLAR_TITLES[args.pillar]} Report`;
  const generatedAt = new Date().toISOString().slice(0, 16).replace('T', ' ') + ' UTC';
  const kpiColsClass = args.kpis.length === 4 ? ' cols-4' : '';
  const kpiHtml = args.kpis
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="k">${escapeHtml(k.label)}</div>
        <div class="v">${escapeHtml(k.display_value)}</div>
        <div class="s">${escapeHtml(k.sublabel)}</div>
      </div>`
    )
    .join('');

  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>${escapeHtml(title)}</title>
  <style>${REPORT_STYLES}</style>
</head>
<body>
  <header class="report-header">
    <div>
      <div class="brand-kicker"><span class="brand-pill">ASTER</span> Civic · Toronto Public Data</div>
      <h1>${escapeHtml(title)}</h1>
      <div class="subtitle">Area: ${escapeHtml(args.scopeLabel)} · Period: ${escapeHtml(args.yearLabel)}</div>
    </div>
    <div class="meta-right">
      <div>Generated ${escapeHtml(generatedAt)}</div>
      <div>${args.datasetCount} verified public sources</div>
    </div>
  </header>

  <section class="kpi-row${kpiColsClass}">${kpiHtml}</section>
  ${buildSectionHtml(args)}

  <footer class="footer">
    <span>ASTER Civic · Official City of Toronto &amp; Province of Ontario Public Data (${args.datasetCount} verified sources)</span>
    <span>Save as PDF via your browser print dialog</span>
  </footer>
  <script>window.addEventListener('load', () => { setTimeout(() => { window.print(); }, 200); });</script>
</body>
</html>`;

  const win = window.open('', '_blank', 'width=1024,height=800');
  if (win) {
    win.document.open();
    win.document.write(html);
    win.document.close();
  } else {
    downloadTextFile(`aster-civic-${args.pillar}-report.html`, html, 'text/html;charset=utf-8');
  }
}
