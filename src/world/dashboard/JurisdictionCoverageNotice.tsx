/**
 * Multi-City Coverage Notice & Pillar Matrix Card for non-Toronto jurisdictions.
 * Shows honest Phase 4–5 roadmap status and 1-click jump to live Climate/AQHI data.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { CloudSun, ExternalLink, Layers } from 'lucide-react';
import type {
  CoverageNotice,
  DashboardPillar,
  JurisdictionSummary,
  PillarCoverageState,
} from './dashboardTypes';

interface JurisdictionCoverageNoticeProps {
  pillar: DashboardPillar;
  jurisdiction: JurisdictionSummary;
  notice?: CoverageNotice;
  onSelectPillar: (pillar: DashboardPillar) => void;
  onSwitchToToronto?: () => void;
}

const PILLAR_LABELS: Array<{ id: DashboardPillar; label: string }> = [
  { id: 'overview', label: 'City Overview' },
  { id: 'climate', label: 'Climate & Air Quality' },
  { id: 'hospitals', label: 'Hospitals & ERs' },
  { id: 'housing', label: 'Housing & Rent' },
  { id: 'safety', label: 'Public Safety' },
  { id: 'finances', label: 'City Finances' },
  { id: 'map', label: 'Civic Map' },
  { id: 'roads', label: 'Roads & Vision Zero' },
  { id: 'transit', label: 'Transit' },
  { id: 'renters', label: 'Renters & Main St' },
  { id: 'education', label: 'Childcare & Libraries' },
  { id: 'governance', label: 'Governance & Equity' },
  { id: 'waste', label: 'Waste' },
  { id: 'infrastructure', label: 'Infrastructure & 311' },
  { id: 'parks', label: 'Parks & Canopy' },
];

function stateLabel(state: PillarCoverageState | undefined): string {
  if (state === 'live') return 'Live City Data';
  if (state === 'federal_provincial') return 'Live Prov / Nat';
  return 'Coming Soon';
}

function stateBadgeClass(state: PillarCoverageState | undefined): string {
  if (state === 'live') return 'cd-badge good';
  if (state === 'federal_provincial') return 'cd-badge info';
  return 'cd-badge';
}

export function JurisdictionCoverageNotice({
  pillar,
  jurisdiction,
  notice,
  onSelectPillar,
  onSwitchToToronto,
}: JurisdictionCoverageNoticeProps) {
  return (
    <section className="cd-card cd-coverage-card" data-testid="jurisdiction-coverage-notice">
      <div className="cd-coverage-top">
        <div>
          <div className="cd-coverage-kicker">
            <Layers size={14} />
            <span>
              {jurisdiction.name}, {jurisdiction.province_code} · Toronto &amp; GTA Public Data
            </span>
          </div>
          <h2 className="cd-coverage-title">
            {PILLAR_LABELS.find((p) => p.id === pillar)?.label ?? pillar} is coming soon
          </h2>
          <p className="cd-coverage-msg">
            {notice?.message ||
              `${jurisdiction.name} municipal ${pillar} datasets have not yet been ingested locally. ASTER never displays placeholder or synthetic municipal metrics.`}
          </p>
        </div>
        <div className="cd-coverage-actions">
          <button
            type="button"
            className="cd-btn cd-btn-accent"
            onClick={() => onSelectPillar('climate')}
          >
            <CloudSun size={14} /> Open Live Climate &amp; Air Quality for {jurisdiction.name}
          </button>
          <a
            className="cd-btn"
            href={jurisdiction.official_portal_url}
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={13} /> Official Open Data Portal
          </a>
          {onSwitchToToronto && (
            <button type="button" className="cd-btn" onClick={onSwitchToToronto}>
              Switch back to Toronto
            </button>
          )}
        </div>
      </div>

      <div className="cd-coverage-grid">
        {PILLAR_LABELS.map(({ id, label }) => {
          const st = jurisdiction.pillar_coverage?.[id] ?? 'planned';
          const clickable = st === 'live' || st === 'federal_provincial';
          return (
            <button
              key={id}
              type="button"
              className={`cd-coverage-cell${clickable ? ' clickable' : ''}`}
              onClick={() => {
                if (clickable) onSelectPillar(id);
              }}
              disabled={!clickable}
            >
              <span className="cd-coverage-cell-name">{label}</span>
              <span className={stateBadgeClass(st)}>{stateLabel(st)}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
