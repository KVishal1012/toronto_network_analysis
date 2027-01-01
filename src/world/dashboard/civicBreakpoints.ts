/**
 * Verified City of Toronto & Ontario Boundary, Definition & Service Breakpoints (2016–2026).
 * Highlights structural shifts that affect longitudinal comparisons across official datasets.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { DashboardPillar } from './dashboardTypes';

export type BreakpointCategory = 'boundary' | 'definition' | 'service';

export interface CivicBreakpoint {
  id: string;
  year: number;
  period: string; // YYYY-MM for monthly charts
  shortLabel: string; // concise label for ReferenceLine / pill
  title: string;
  detail: string;
  category: BreakpointCategory;
  pillars: DashboardPillar[];
}

export const TORONTO_CIVIC_BREAKPOINTS: CivicBreakpoint[] = [
  {
    id: 'wards-2018',
    year: 2018,
    period: '2018-12',
    shortLabel: '2018: 44→25 Wards',
    title: 'Municipal Ward Redistricting (44 → 25 Wards)',
    detail:
      'Bill 5 redrew Toronto from 44 to 25 wards in late 2018. Citywide totals are continuous back to 2016, while pre-2018 per-ward 311 counts used legacy ward codes.',
    category: 'boundary',
    pillars: ['overview', 'infrastructure', 'waste', 'roads', 'safety'],
  },
  {
    id: 'nbhd-2022',
    year: 2022,
    period: '2022-04',
    shortLabel: '2022: 140→158 Nbhds',
    title: 'Neighbourhood Boundary Expansion (140 → 158)',
    detail:
      'City of Toronto split 16 high-growth areas in 2022, expanding from 140 to 158 official neighbourhoods. Spatial point records and TPS crime data are aligned to the 158 map.',
    category: 'boundary',
    pillars: ['overview', 'roads', 'safety', 'housing', 'infrastructure', 'waste'],
  },
  {
    id: 'waste-311-tax-2020',
    year: 2020,
    period: '2020-01',
    shortLabel: '2020+: 311 Categories',
    title: '311 Service Category & Portal Updates',
    detail:
      'Periodic City of Toronto 311 taxonomy consolidations and portal updates (2020–2024) can shift counts between individual sub-categories even when total demand is steady.',
    category: 'definition',
    pillars: ['overview', 'waste', 'infrastructure'],
  },
  {
    id: 'ttc-line3-2023',
    year: 2023,
    period: '2023-07',
    shortLabel: '2023-07: Line 3 Closed',
    title: 'TTC Line 3 Scarborough RT Closure (July 2023)',
    detail:
      'Decommissioning of Line 3 SRT shifted Scarborough corridor trips and delay minutes onto replacement bus service.',
    category: 'service',
    pillars: ['overview', 'transit'],
  },
  {
    id: 'shelter-covid-2020',
    year: 2020,
    period: '2020-04',
    shortLabel: '2020-04: Shelter Shift',
    title: 'Pandemic Shelter Capacity & Program Shifts',
    detail:
      'Temporary hotel-shelter expansions (2020–2022) and subsequent refugee-claimant inflows changed shelter system capacity and monthly inflow/outflow baselines.',
    category: 'definition',
    pillars: ['overview', 'housing'],
  },
  {
    id: 'str-bylaw-2021',
    year: 2021,
    period: '2021-01',
    shortLabel: '2021: STR Registry',
    title: 'Short-Term Rental Registration Bylaw Enforcement',
    detail:
      'Mandatory City of Toronto Short-Term Rental registration and principal-residence rules took effect in 2021, reshaping registered operator counts.',
    category: 'definition',
    pillars: ['renters', 'housing'],
  },
  {
    id: 'wildfire-smoke-2023',
    year: 2023,
    period: '2023-06',
    shortLabel: '2023-06: Wildfire Smoke',
    title: 'Canadian Wildfire Smoke Air Quality Episode (June 2023)',
    detail:
      'Record boreal wildfire smoke plumes caused multi-day AQHI spikes across Ontario and Quebec cities in summer 2023.',
    category: 'service',
    pillars: ['overview', 'climate'],
  },
  {
    id: 'july-flood-2024',
    year: 2024,
    period: '2024-07',
    shortLabel: '2024-07: Flash Flood',
    title: 'July 16, 2024 Toronto Extreme Rain Event (97+ mm)',
    detail:
      'A single-day extreme precipitation event overwhelmed storm sewers and drove sharp spikes in 311 basement flooding and watershed river levels.',
    category: 'service',
    pillars: ['overview', 'climate', 'infrastructure'],
  },
  {
    id: 'cwelcc-2022',
    year: 2022,
    period: '2022-03',
    shortLabel: '2022: CWELCC $10/day',
    title: 'Canada-Wide Early Learning & Child Care (CWELCC) Launch',
    detail:
      'Ontario signed CWELCC in March 2022, progressively reducing parent fees toward $10/day for enrolled licensed childcare centres.',
    category: 'service',
    pillars: ['education'],
  },
  {
    id: 'council-term-2022',
    year: 2022,
    period: '2022-11',
    shortLabel: '2022-11: New Term',
    title: '2022–2026 & Strong Mayor Council Term',
    detail:
      'Toronto City Council transitioned to the 2022–2026 term alongside Strong Mayor budget & legislative authorities.',
    category: 'definition',
    pillars: ['governance', 'finances'],
  },
];

export function getBreakpointsForPillar(pillar: DashboardPillar): CivicBreakpoint[] {
  return TORONTO_CIVIC_BREAKPOINTS.filter((bp) => bp.pillars.includes(pillar));
}

export function getBreakpointsForYearSpan(
  pillar: DashboardPillar,
  yearA: number,
  yearB: number
): CivicBreakpoint[] {
  if (yearA === yearB) return [];
  const minY = Math.min(yearA, yearB);
  const maxY = Math.max(yearA, yearB);
  return TORONTO_CIVIC_BREAKPOINTS.filter(
    (bp) => bp.pillars.includes(pillar) && bp.year >= minY && bp.year <= maxY
  );
}

export function resolveBreakpointX(
  bp: CivicBreakpoint,
  xValues: Array<string | number>,
  mode: 'year_num' | 'year_str' | 'ym'
): string | number | null {
  if (!xValues.length) return null;
  if (mode === 'year_num') {
    return xValues.includes(bp.year) ? bp.year : null;
  }
  if (mode === 'year_str') {
    const s = String(bp.year);
    return xValues.includes(s) ? s : null;
  }
  if (xValues.includes(bp.period)) return bp.period;
  const prefix = `${bp.year}-`;
  const match = xValues.find((v) => typeof v === 'string' && v.startsWith(prefix));
  return match ?? null;
}
