/**
 * Plain-English Municipal Translation & Currency Formatting Helpers for Toronto Civic Data.
 * Converts Zoning codes, AIC abbreviations, scenario keys, and raw construction dollar values
 * into clear everyday language for planners, analysts, and residents.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { SiteDossier } from './types';

export function formatCurrencyCAD(dollars: number | null | undefined): string {
  if (dollars === null || dollars === undefined || !Number.isFinite(dollars)) {
    return 'Not reported';
  }
  if (dollars >= 1_000_000_000) {
    return `$${(dollars / 1_000_000_000).toFixed(2)}B`;
  }
  if (dollars >= 1_000_000) {
    return `$${(dollars / 1_000_000).toFixed(1)}M`;
  }
  if (dollars >= 1_000) {
    return `$${Math.round(dollars / 1_000).toLocaleString()}K`;
  }
  return `$${Math.round(dollars).toLocaleString()}`;
}

const APP_TYPE_LABELS: Record<string, string> = {
  OZ: 'Official Plan & Rezoning',
  SA: 'Site Plan Approval',
  OPA: 'Official Plan Amendment',
  ZBA: 'Zoning By-law Amendment',
  ZB: 'Zoning By-law Amendment',
  CD: 'Condominium Approval',
  SB: 'Plan of Subdivision',
  PL: 'Part Lot Control',
  MV: 'Minor Variance',
  CO: 'Consent / Severance',
};

export function describeAppType(code: string | null | undefined): string {
  const clean = (code || '').trim();
  if (!clean) return 'Development Application';
  const upper = clean.toUpperCase();
  if (APP_TYPE_LABELS[upper]) return APP_TYPE_LABELS[upper];
  return clean;
}

const ZONING_MAP: Array<[string, string, string]> = [
  ['CRE', 'Commercial Residential Employment', 'High-density mixed-use commercial, housing & workspaces'],
  ['CR', 'Commercial Residential', 'Mixed-use main streets, mid/high-rise retail & housing'],
  ['CL', 'Commercial Local', 'Neighborhood retail & local commercial services'],
  ['C', 'Commercial', 'Dedicated commercial & employment corridors'],
  ['RAC', 'Residential Apartment Commercial', 'Apartment towers with ground-floor neighbourhood shops'],
  ['RA', 'Residential Apartment', 'Multi-unit apartment housing'],
  ['RD', 'Residential Detached', 'Single-detached houses'],
  ['RS', 'Residential Semi-Detached', 'Semi-detached residential homes'],
  ['RT', 'Residential Townhouse', 'Townhouse & row-housing blocks'],
  ['RM', 'Residential Multiple', 'Low-rise multiplex, duplex & triplex homes'],
  ['R', 'Residential', 'General residential neighbourhood'],
  ['EO', 'Employment Industrial Office', 'Office, R&D and clean employment spaces'],
  ['EH', 'Employment Heavy Industrial', 'Heavy industrial & manufacturing facilities'],
  ['EL', 'Employment Light Industrial', 'Warehousing, light manufacturing & trade'],
  ['E', 'Employment / Industrial', 'Protected employment & commercial business zone'],
  ['ON', 'Open Space Natural', 'Natural ravine, woodlot & conservation parkland'],
  ['OR', 'Open Space Recreation', 'Public parks, playgrounds & sports fields'],
  ['OG', 'Open Space Golf Course', 'Golf & major green-space recreation'],
  ['OC', 'Open Space Cemetery', 'Cemetery & memorial parkland'],
  ['O', 'Open Space / Parkland', 'Protected park, ravine or green space'],
  ['IH', 'Institutional Hospital', 'Hospital & healthcare campus'],
  ['IE', 'Institutional Education', 'University, college or school campus'],
  ['IS', 'Institutional School', 'Elementary & secondary school site'],
  ['IPW', 'Institutional Place of Worship', 'Place of worship & community hall'],
  ['I', 'Institutional', 'School, hospital, civic or community facility'],
  ['UT', 'Utility & Transportation', 'Transit, rail & utility infrastructure corridor'],
];

export function describeZoningCode(code: string | null | undefined): {
  code: string;
  label: string;
  summary: string;
} {
  const clean = (code || '').trim();
  if (!clean) {
    return { code: '—', label: 'Outside Zoning Layer', summary: 'No official Toronto By-law 569-2013 zone recorded' };
  }
  const upper = clean.toUpperCase();
  const alphaPrefix = upper.replace(/[^A-Z].*$/, '');
  for (const [prefix, label, summary] of ZONING_MAP) {
    if (alphaPrefix === prefix || upper.startsWith(prefix)) {
      return { code: clean, label, summary };
    }
  }
  return { code: clean, label: 'Toronto Zoning District', summary: `By-law 569-2013 zone ${clean}` };
}

const SCENARIO_LABELS: Record<string, string> = {
  shadow_housing: 'Shadow & Housing Study',
  accessibility_isochrone: '15-Min / Emergency Access',
  proposed_massing: '3D Tower Massing Check',
  integrity_dig_closure: 'Utility Dig Detour Study',
  road_closure: 'Road Closure Ripple',
  encroachment_diff: '2018 vs 2025 Encroachment Check',
  valve_isolation_pir: 'Pipeline Isolation Safety Check',
};

export function describeScenarioType(scenarioType: string): string {
  const clean = (scenarioType || '').trim();
  if (SCENARIO_LABELS[clean]) return SCENARIO_LABELS[clean];
  return clean
    .split('_')
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

export function buildSiteVerdict(dossier: SiteDossier): string {
  const z = describeZoningCode(dossier.zoning.zn_zone);
  const capM = dossier.zoning.height_cap_m;
  const existingH = dossier.building?.max_height_m ?? null;

  let sentence1 = '';
  if (dossier.zoning.zn_zone) {
    sentence1 = `Zoned ${z.label} (${z.code})`;
    if (capM !== null) {
      const approxCapFloors = Math.max(1, Math.round(capM / 3.1));
      sentence1 += ` with a ${capM} m height limit (~${approxCapFloors} floors)`;
    }
    if (existingH !== null) {
      const floors = dossier.building?.estimated_storeys ?? Math.max(1, Math.round(existingH / 3.1));
      if (capM !== null) {
        const headroom = Math.round(capM - existingH);
        sentence1 +=
          headroom > 0
            ? `. The existing building is ${existingH} m (~${floors} floors), leaving ~${headroom} m of zoning height room.`
            : `. The existing ${existingH} m building (~${floors} floors) already meets or exceeds the zoning cap.`;
      } else {
        sentence1 += `. The existing building is ${existingH} m tall (~${floors} floors).`;
      }
    } else {
      sentence1 += '. No building footprint is currently recorded directly under this point.';
    }
  } else {
    sentence1 = existingH !== null
      ? `Existing ${existingH} m building located outside standard By-law 569-2013 zone polygons.`
      : 'Selected location lies outside standard By-law 569-2013 zone polygons.';
  }

  const appsTotal = dossier.nearby_applications?.length ?? 0;
  const underReview = dossier.nearby_applications?.filter((a) => a.status === 'Under Review').length ?? 0;
  const permitsTotal = dossier.nearby_permits?.length ?? 0;
  const roadsTotal = dossier.nearby_road_restrictions?.length ?? 0;

  const parts: string[] = [];
  if (appsTotal > 0) {
    parts.push(`${appsTotal} development ${appsTotal === 1 ? 'application' : 'applications'} (${underReview} under review)`);
  } else {
    parts.push('no development applications within 350 m');
  }
  if (permitsTotal > 0) {
    parts.push(`${permitsTotal} active building ${permitsTotal === 1 ? 'permit' : 'permits'} within 150 m`);
  }
  parts.push(`${roadsTotal} road ${roadsTotal === 1 ? 'closure' : 'closures'} nearby`);

  return `${sentence1} Nearby activity: ${parts.join(', ')}.`;
}

export function appStatusPillClass(status: string | null): string {
  const s = (status || '').toLowerCase();
  if (s.includes('review') || s.includes('received')) return 'pill pill-blue';
  if (s.includes('appeal')) return 'pill pill-amber';
  if (s.includes('approved') || s.includes('noac') || s.includes('issued')) return 'pill pill-emerald';
  return 'pill pill-slate';
}

export function impactPillClass(impact: string): string {
  const s = impact.toLowerCase();
  if (s === 'high') return 'pill pill-red';
  if (s === 'medium') return 'pill pill-amber';
  return 'pill pill-blue';
}
