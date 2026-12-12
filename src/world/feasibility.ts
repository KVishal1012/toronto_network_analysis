/**
 * City of Toronto Zoning By-law 569-2013 Feasibility Screening & Memo Builder
 * (Pure TypeScript — zero DOM/React imports for direct Node testing).
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { describeZoningCode } from './humanize.ts';
import type { ShadowHousingResult, SiteDossier } from './types';

export type CompliancePathway =
  | 'as_of_right'
  | 'minor_variance'
  | 'rezoning_required'
  | 'review_required';

export interface BylawFeasibilityInput {
  zoningCode: string | null;
  znHolding: string | null;
  heightCapM: number | null;
  fsiCap: number | null;
  proposedHeightM: number;
  proposedLotAreaM2: number;
  floorplateCoverageRatio?: number;
  floorToFloorM?: number;
  shadedOpenSpaceM2?: number;
  znString?: string | null;
  exceptionNumber?: number | null;
  isHeritage?: boolean;
  inMtsa?: boolean;
}

export interface BylawFeasibilityResult {
  pathway: CompliancePathway;
  pathwayLabel: string;
  zoningLabel: string;
  proposedStoreys: number;
  estimatedGfaM2: number;
  impliedFsi: number;
  heightDeltaM: number | null;
  heightOverPct: number | null;
  fsiDelta: number | null;
  fsiOverPct: number | null;
  hasHoldingSymbol: boolean;
  flags: string[];
  summary: string;
  nextSteps: string[];
}

export function evaluateBylawCompliance(input: BylawFeasibilityInput): BylawFeasibilityResult {
  const floorToFloor = Math.max(2.6, Math.min(5.0, input.floorToFloorM ?? 3.1));
  const coverage = Math.max(0.25, Math.min(0.85, input.floorplateCoverageRatio ?? 0.55));
  const lotArea = Math.max(100, input.proposedLotAreaM2 || 1200);
  const propHeight = Math.max(3, input.proposedHeightM || 12);

  const proposedStoreys = Math.max(1, Math.round(propHeight / floorToFloor));
  const floorplateAreaM2 = lotArea * coverage;
  const estimatedGfaM2 = Math.round(floorplateAreaM2 * proposedStoreys);
  const impliedFsi = Number((estimatedGfaM2 / lotArea).toFixed(2));

  const heightDeltaM =
    input.heightCapM !== null && input.heightCapM > 0
      ? Number((propHeight - input.heightCapM).toFixed(1))
      : null;
  const heightOverPct =
    heightDeltaM !== null && heightDeltaM > 0 && input.heightCapM
      ? Number(((heightDeltaM / input.heightCapM) * 100).toFixed(1))
      : heightDeltaM !== null
        ? 0
        : null;

  const fsiDelta =
    input.fsiCap !== null && input.fsiCap > 0
      ? Number((impliedFsi - input.fsiCap).toFixed(2))
      : null;
  const fsiOverPct =
    fsiDelta !== null && fsiDelta > 0 && input.fsiCap
      ? Number(((fsiDelta / input.fsiCap) * 100).toFixed(1))
      : fsiDelta !== null
        ? 0
        : null;

  const zDesc = describeZoningCode(input.zoningCode);
  const hasHoldingSymbol = Boolean(
    input.znHolding &&
      input.znHolding.trim() !== '' &&
      input.znHolding.trim().toLowerCase() !== 'n' &&
      input.znHolding.trim().toLowerCase() !== 'no'
  );

  const flags: string[] = [];
  if (input.exceptionNumber) {
    flags.push(
      `Site-specific By-law Exception (x${input.exceptionNumber}) applies (${input.znString || zDesc.code}) — Chapter 900 exception clauses may alter height, setback, or parking rules.`
    );
  }
  if (input.isHeritage) {
    flags.push('Listed or Designated on the City of Toronto Heritage Register — Heritage Impact Assessment (HIA) likely required.');
  }
  if (input.inMtsa) {
    flags.push('Located inside a Minister-Approved Major Transit Station Area (MTSA) — high-density intensification policy area.');
  }
  if (hasHoldingSymbol) {
    flags.push(`Holding symbol (${input.znHolding}) detected — Lifting of (H) By-law required prior to permits.`);
  }
  if (heightDeltaM !== null) {
    if (heightDeltaM > 0) {
      flags.push(`Exceeds ${input.heightCapM} m height limit by +${heightDeltaM} m (+${heightOverPct}%).`);
    } else {
      flags.push(`Within ${input.heightCapM} m height limit (${Math.abs(heightDeltaM)} m headroom remaining).`);
    }
  } else {
    flags.push('No fixed parcel height overlay recorded — verify underlying zone height provisions.');
  }

  if (fsiDelta !== null) {
    if (fsiDelta > 0) {
      flags.push(`Implied ${impliedFsi}× FSI exceeds ${input.fsiCap}× zoning cap by +${fsiDelta}× (+${fsiOverPct}%).`);
    } else {
      flags.push(`Implied ${impliedFsi}× FSI fits within ${input.fsiCap}× zoning cap.`);
    }
  }

  if ((input.shadedOpenSpaceM2 ?? 0) > 0) {
    flags.push(
      `Cast shadow impacts ${Math.round(input.shadedOpenSpaceM2 ?? 0).toLocaleString()} m² of Open Space / Parks — Official Plan sun-access test triggered.`
    );
  }

  let pathway: CompliancePathway = 'as_of_right';
  let pathwayLabel = 'As-of-Right (Compliant)';
  let summary = '';
  const nextSteps: string[] = [];

  if (!input.zoningCode) {
    pathway = 'review_required';
    pathwayLabel = 'Planning Review Required';
    summary = 'Parcel lies outside standard By-law 569-2013 polygons; confirm site-specific Area By-law.';
    nextSteps.push('Pull site-specific Official Plan & Area Zoning By-law exceptions from Toronto City Planning.');
  } else if ((heightOverPct ?? 0) === 0 && (fsiOverPct ?? 0) === 0) {
    pathway = 'as_of_right';
    pathwayLabel = 'As-of-Right (Compliant)';
    summary = `Proposed ${propHeight} m (~${proposedStoreys}-storey) envelope satisfies recorded ${zDesc.code} height and density caps.`;
    nextSteps.push('Proceed toward Site Plan Control (if applicable) and Building Permit review.');
  } else if ((heightOverPct ?? 0) <= 20 && (fsiOverPct ?? 0) <= 15) {
    pathway = 'minor_variance';
    pathwayLabel = 'Minor Variance (Committee of Adjustment)';
    summary = `Modest height/density exceedance fits typical Committee of Adjustment Minor Variance screening (<20% height / <15% FSI).`;
    nextSteps.push('Prepare Four Tests planning rationale for Committee of Adjustment (Minor Variance).');
    nextSteps.push('Verify angular plane and shadow impacts on adjacent Neighbourhoods (R/RD/RS) lots.');
  } else {
    pathway = 'rezoning_required';
    pathwayLabel = 'Rezoning Required (ZBA)';
    summary = `Substantial height or density exceedance above ${zDesc.code} limits requires a Zoning By-law Amendment (and possibly OPA).`;
    nextSteps.push('Book a Mandatory Pre-Application Consultation (PAC) with City of Toronto Community Planning.');
    nextSteps.push('Commission Sun/Shadow Study, Transportation Impact Study (TIS), and Servicing Brief.');
  }

  if (hasHoldingSymbol) {
    nextSteps.push('Include Holding Provision (H) removal conditions (servicing/transit capacity) in submission.');
  }
  if (input.exceptionNumber) {
    nextSteps.push(`Review By-law 569-2013 Chapter 900 Exception (x${input.exceptionNumber}) site-specific provisions before finalizing massing.`);
  }
  if (input.isHeritage) {
    nextSteps.push('Engage Heritage Planning / retain qualified heritage consultant early for Heritage Impact Assessment (HIA).');
  }

  return {
    pathway,
    pathwayLabel,
    zoningLabel: `${zDesc.code} · ${zDesc.label}`,
    proposedStoreys,
    estimatedGfaM2,
    impliedFsi,
    heightDeltaM,
    heightOverPct,
    fsiDelta,
    fsiOverPct,
    hasHoldingSymbol,
    flags,
    summary,
    nextSteps,
  };
}

export function buildScreeningMemoMarkdown(
  dossier: SiteDossier,
  result: BylawFeasibilityResult,
  proposed: { heightM: number; storeys: number; lotAreaM2: number; gfaM2: number },
  shadowHousing?: ShadowHousingResult | null,
  branding?: { firmName?: string | null; preparedBy?: string | null } | null
): string {
  const title = dossier.matched_address || `Toronto Parcel (${dossier.lat.toFixed(5)}, ${dossier.lon.toFixed(5)})`;
  const lines = [
    `# Pre-Application By-law 569-2013 Screening Memo — ${title}`,
    '',
    ...(branding?.firmName || branding?.preparedBy
      ? [`- **Prepared By:** ${[branding.preparedBy, branding.firmName].filter(Boolean).join(' · ')}`]
      : []),
    `- **Approval Pathway:** ${result.pathwayLabel}`,
    `- **Location:** ${dossier.neighbourhood_name ? `${dossier.neighbourhood_name} · ` : ''}${dossier.ward_name || 'City of Toronto'} (\`${dossier.lat.toFixed(5)}, ${dossier.lon.toFixed(5)}\`)`,
    `- **Official Zoning:** ${result.zoningLabel}${dossier.zoning.zn_string ? ` (\`${dossier.zoning.zn_string}\`)` : ''}`,
    `- **Parcel LiDAR Elevation:** ${dossier.lidar_elevation.elevation_cgvd2013_m !== null ? `${dossier.lidar_elevation.elevation_cgvd2013_m.toFixed(1)} m CGVD2013` : 'Not surveyed'}`,
    '',
    '## Proposed Massing vs. Zoning Envelope',
    '',
    '| Metric | Proposed Envelope | Zoning Standard | Delta |',
    '|---|---|---|---|',
    `| Height | ${proposed.heightM} m (~${proposed.storeys} fl) | ${dossier.zoning.height_cap_m !== null ? `${dossier.zoning.height_cap_m} m` : 'No fixed cap'} | ${result.heightDeltaM !== null ? `${result.heightDeltaM > 0 ? '+' : ''}${result.heightDeltaM} m` : '—'} |`,
    `| Lot Area / GFA | ${proposed.lotAreaM2.toLocaleString()} m² lot / ${proposed.gfaM2.toLocaleString()} m² GFA | — | Implied ${result.impliedFsi}× FSI |`,
    `| Density (FSI) | ${result.impliedFsi}× | ${dossier.zoning.fsi_total !== null ? `${dossier.zoning.fsi_total}×` : 'Not specified'} | ${result.fsiDelta !== null ? `${result.fsiDelta > 0 ? '+' : ''}${result.fsiDelta}×` : '—'} |`,
    '',
    '## Screening Findings & Flags',
    '',
    ...result.flags.map((f) => `- ${f}`),
  ];

  if (shadowHousing) {
    lines.push(
      '',
      '## 3D Shadow & Housing Simulation Context',
      '',
      `- **Estimated Dwelling Units:** ${shadowHousing.housing_yield.estimated_total_units} units (~${shadowHousing.housing_yield.estimated_residents} residents)`,
      `- **Buildings Shaded (Selected Hour / Sweep):** ${shadowHousing.shaded_buildings_at_selected_hour} / ${shadowHousing.shaded_buildings_in_sweep}`,
      `- **Park / Open Space Shadow Sweep:** ${Math.round(shadowHousing.shaded_open_space_m2_sweep).toLocaleString()} m²`
    );
  }

  lines.push(
    '',
    '## Recommended Next Steps',
    '',
    ...result.nextSteps.map((s, idx) => `${idx + 1}. ${s}`),
    '',
    '---',
    '_Preliminary informational screening generated from City of Toronto Open Data (OGL-Toronto). Does not constitute legal advice or a Registered Professional Planner (RPP) planning opinion; verify site-specific exceptions prior to submission._',
    ''
  );

  return lines.join('\n');
}
