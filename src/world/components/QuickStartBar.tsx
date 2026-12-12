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
          Search Address
        </button>
        <button type="button" className="quickstart-pill" onClick={onExploreNeighbourhoods}>
          Neighbourhoods
        </button>
        <button type="button" className="quickstart-pill" onClick={onCompareSites}>
          Compare
        </button>
        <button type="button" className="quickstart-pill" onClick={onOpenProjects}>
          Projects ({projectsCount})
        </button>
        {siteDossier && !dossierOpen && (
          <button
            type="button"
            className="quickstart-pill quickstart-pill-accent"
            onClick={onOpenDossier}
            title="Open Site Dossier"
          >
            Inspect {siteLabel}
          </button>
        )}
      </div>

      <button
        type="button"
        className="freshness-pill"
        onClick={onOpenFreshness}
        title="Dataset provenance & freshness audit"
      >
        <span className="freshness-dot" aria-hidden="true" />
        <span>Data: {summaryAsOf}</span>
      </button>
    </div>
  );
}
