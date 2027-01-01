/**
 * Executive KPI Scorecard with pillar icon badge, provenance stamp, and optional YoY delta pill.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  Activity,
  Building2,
  CloudSun,
  GraduationCap,
  HeartPulse,
  Home,
  KeyRound,
  Landmark,
  Map as MapIcon,
  Route,
  Scale,
  ShieldAlert,
  TrainFront,
  Trash2,
  Trees,
} from 'lucide-react';
import type { DashboardKpi } from './dashboardTypes';

interface KpiCardProps {
  kpi: DashboardKpi;
  pillar?: DashboardKpi['pillar'];
  onClick?: () => void;
}

const PILLAR_ICONS = {
  map: MapIcon,
  roads: Route,
  transit: TrainFront,
  safety: ShieldAlert,
  housing: Home,
  climate: CloudSun,
  renters: KeyRound,
  finances: Landmark,
  education: GraduationCap,
  governance: Scale,
  waste: Trash2,
  infrastructure: Building2,
  hospitals: HeartPulse,
  parks: Trees,
} as const;

function formatSyncDate(iso?: string | null): string {
  if (!iso) return '';
  return iso.slice(0, 10);
}

export function KpiCard({ kpi, pillar, onClick }: KpiCardProps) {
  const effectivePillar = kpi.pillar ?? pillar;
  let deltaClass = 'neutral';
  if (kpi.delta_pct != null) {
    if (kpi.good_direction === 'down') {
      deltaClass = kpi.delta_pct <= 0 ? 'good' : 'bad';
    } else if (kpi.good_direction === 'up') {
      deltaClass = kpi.delta_pct >= 0 ? 'good' : 'bad';
    }
  }

  const PillarIcon =
    effectivePillar && effectivePillar in PILLAR_ICONS
      ? PILLAR_ICONS[effectivePillar as keyof typeof PILLAR_ICONS]
      : Activity;

  return (
    <div
      className={`cd-kpi-card${onClick ? ' clickable' : ''}`}
      data-pillar={effectivePillar}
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
      title={kpi.provenance ? `${kpi.provenance.source}: ${kpi.provenance.title}` : undefined}
    >
      <div className="cd-kpi-top">
        <div className="cd-kpi-label-wrap">
          <span className="cd-kpi-icon" data-pillar={effectivePillar}>
            <PillarIcon size={13} />
          </span>
          <span className="cd-kpi-label">{kpi.label}</span>
        </div>
        {kpi.delta_pct != null && (
          <span className={`cd-delta-pill ${deltaClass}`}>
            {kpi.delta_pct > 0 ? `↗ +${kpi.delta_pct}%` : kpi.delta_pct < 0 ? `↘ ${kpi.delta_pct}%` : '0%'}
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
