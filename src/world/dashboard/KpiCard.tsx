/**
 * Executive KPI Scorecard with provenance stamp and optional YoY delta pill.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { DashboardKpi } from './dashboardTypes';

interface KpiCardProps {
  kpi: DashboardKpi;
  onClick?: () => void;
}

function formatSyncDate(iso?: string | null): string {
  if (!iso) return '';
  return iso.slice(0, 10);
}

export function KpiCard({ kpi, onClick }: KpiCardProps) {
  let deltaClass = 'neutral';
  if (kpi.delta_pct != null) {
    if (kpi.good_direction === 'down') {
      deltaClass = kpi.delta_pct <= 0 ? 'good' : 'bad';
    } else if (kpi.good_direction === 'up') {
      deltaClass = kpi.delta_pct >= 0 ? 'good' : 'bad';
    }
  }

  return (
    <div
      className={`cd-kpi-card${onClick ? ' clickable' : ''}`}
      data-pillar={kpi.pillar}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onClick();
              }
            }
          : undefined
      }
      title={kpi.provenance ? `${kpi.provenance.source} — ${kpi.provenance.title}` : undefined}
    >
      <div className="cd-kpi-top">
        <span className="cd-kpi-label">{kpi.label}</span>
        {kpi.delta_pct != null && (
          <span className={`cd-delta-pill ${deltaClass}`}>
            {kpi.delta_pct > 0 ? `+${kpi.delta_pct}%` : `${kpi.delta_pct}%`}
          </span>
        )}
      </div>
      <div className="cd-kpi-value">{kpi.display_value}</div>
      <div className="cd-kpi-sub">{kpi.sublabel}</div>
      {kpi.provenance && (
        <div className="cd-kpi-source">
          <span>{kpi.provenance.source}</span>
          <span>
            {kpi.provenance.coverage}
            {kpi.provenance.synced_at ? ` · ${formatSyncDate(kpi.provenance.synced_at)}` : ''}
          </span>
        </div>
      )}
    </div>
  );
}
