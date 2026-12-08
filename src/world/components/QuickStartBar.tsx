/**
 * Map-First Quick Start Strip — surfaces the 4 core civic journeys & data freshness at a glance.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { SiteDossier } from '../types';

interface QuickStartBarProps {
  summaryAsOf: string;
  projectsCount: number;
  siteDossier: SiteDossier | null;
  dossierOpen: boolean;
  onFocusSearch: () => void;
  onExploreNeighbourhoods: () => void;
  onCompareSites: () => void;
  onOpenProjects: () => void;
  onOpenCopilot: () => void;
  onOpenFreshness: () => void;
  onOpenDossier: () => void;
}

export function QuickStartBar({
  summaryAsOf,
  projectsCount,
  siteDossier,
  dossierOpen,
  onFocusSearch,
  onExploreNeighbourhoods,
  onCompareSites,
  onOpenProjects,
  onOpenCopilot,
  onOpenFreshness,
  onOpenDossier,
}: QuickStartBarProps) {
  const siteLabel = siteDossier?.matched_address || 'Yonge & Eglinton';

  return (
    <div className="quickstart-bar" role="region" aria-label="Civic Twin Quick Actions">
      <div className="quickstart-actions">
        <button type="button" className="quickstart-pill quickstart-pill-accent" onClick={onOpenCopilot}>
          Ask Civic Twin
        </button>
        <button type="button" className="quickstart-pill" onClick={onFocusSearch}>
          Look up an address
        </button>
        <button type="button" className="quickstart-pill" onClick={onExploreNeighbourhoods}>
          Explore a neighbourhood
        </button>
        <button type="button" className="quickstart-pill" onClick={onCompareSites}>
          Compare sites
        </button>
        <button type="button" className="quickstart-pill" onClick={onOpenProjects}>
          Projects ({projectsCount})
        </button>
        {siteDossier && !dossierOpen && (
          <button
            type="button"
            className="quickstart-pill quickstart-pill-accent"
            onClick={onOpenDossier}
            title="Open the preloaded Site Dossier panel"
          >
            Inspect {siteLabel}
          </button>
        )}
      </div>

      <button
        type="button"
        className="freshness-pill"
        onClick={onOpenFreshness}
        title="Inspect dataset provenance, update dates, and synthetic vs official labels"
      >
        <span className="freshness-dot" aria-hidden="true" />
        <span>Toronto Open Data · As of {summaryAsOf}</span>
      </button>
    </div>
  );
}
