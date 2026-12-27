/**
 * Data Continuity & Boundary/Definition Change Strip for 2016–2026 Trends.
 * Surfaces verified municipal redistricting, taxonomy, and service shifts inline.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { ChevronDown, ChevronUp, GitCommitHorizontal } from 'lucide-react';
import { useState } from 'react';
import type { CivicBreakpoint } from './civicBreakpoints';

interface ContinuityNotesStripProps {
  breakpoints: CivicBreakpoint[];
  title?: string;
  compact?: boolean;
  testId?: string;
  defaultExpanded?: boolean;
}

const CATEGORY_LABELS: Record<CivicBreakpoint['category'], string> = {
  boundary: 'Boundary',
  definition: 'Definition',
  service: 'Service',
};

export function ContinuityNotesStrip({
  breakpoints,
  title = 'Boundary & Definition Changes (2016–2026)',
  compact = false,
  testId = 'continuity-notes-strip',
  defaultExpanded = false,
}: ContinuityNotesStripProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);

  if (!breakpoints.length) return null;

  return (
    <div
      className={`cd-continuity-strip${compact ? ' is-compact' : ''}`}
      data-testid={testId}
      role="region"
      aria-label={title}
    >
      <div className="cd-continuity-head">
        <div className="cd-continuity-title-wrap">
          <GitCommitHorizontal size={14} className="cd-continuity-icon" />
          <span className="cd-continuity-title">{title}</span>
        </div>
        <div className="cd-continuity-pills">
          {breakpoints.map((bp) => (
            <button
              key={bp.id}
              type="button"
              className={`cd-bp-pill ${bp.category}`}
              title={bp.detail}
              onClick={() => setExpanded(true)}
            >
              {bp.shortLabel}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="cd-btn cd-btn-sm cd-continuity-toggle"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
        >
          {expanded ? (
            <>
              Hide <ChevronUp size={12} />
            </>
          ) : (
            <>
              Details <ChevronDown size={12} />
            </>
          )}
        </button>
      </div>

      {expanded && (
        <div className="cd-continuity-list">
          {breakpoints.map((bp) => (
            <div key={bp.id} className="cd-continuity-item">
              <div className="cd-continuity-item-meta">
                <span className={`cd-bp-tag ${bp.category}`}>{CATEGORY_LABELS[bp.category]}</span>
                <span className="cd-continuity-item-yr">{bp.period}</span>
              </div>
              <div className="cd-continuity-item-body">
                <strong>{bp.title}</strong>
                <p>{bp.detail}</p>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
