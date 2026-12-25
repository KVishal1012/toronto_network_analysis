/**
 * Dark Ops Command Header with App Mode Switcher (Dashboard ↔ 3D Twin),
 * Live Telemetry Ticker Strip, Theme Toggle, and Provenance Modal trigger.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { BarChart3, Box, Moon, ShieldCheck, Sun } from 'lucide-react';
import type { DashboardTheme, LiveOpsSnapshot } from './dashboardTypes';

interface DashboardHeaderProps {
  theme: DashboardTheme;
  onToggleTheme: () => void;
  onSwitchToTwin: () => void;
  onOpenProvenance: () => void;
  liveOps?: LiveOpsSnapshot | null;
  datasetCount: number;
}

function statusDotClass(status?: string): string {
  if (!status) return 'cd-dot';
  if (status === 'live') return 'cd-dot live';
  if (status === 'cached' || status === 'ok') return 'cd-dot cached';
  return 'cd-dot unavailable';
}

export function DashboardHeader({
  theme,
  onToggleTheme,
  onSwitchToTwin,
  onOpenProvenance,
  liveOps,
  datasetCount,
}: DashboardHeaderProps) {
  return (
    <header className="cd-header">
      <div className="cd-header-top">
        <div className="cd-brand">
          <div className="cd-brand-mark">
            <BarChart3 size={18} />
          </div>
          <div>
            <h1>Toronto Civic Operations</h1>
            <div className="cd-brand-sub">
              Official Open Data Command Dashboard · 25 Wards · 158 Neighbourhoods
            </div>
          </div>
        </div>

        <div className="cd-header-actions">
          <div className="cd-app-switcher" role="group" aria-label="Workspace mode switcher">
            <button type="button" className="cd-switch-btn active">
              <BarChart3 size={13} /> Civic Dashboard
            </button>
            <button type="button" className="cd-switch-btn" onClick={onSwitchToTwin}>
              <Box size={13} /> 3D Twin
            </button>
          </div>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onOpenProvenance}
            title="Inspect official dataset sources and SHA-256 sync receipts"
          >
            <ShieldCheck size={13} /> Sources ({datasetCount})
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onToggleTheme}
            aria-label="Toggle dark or light theme"
            title={theme === 'light' ? 'Switch to dark ops theme' : 'Switch to light editorial theme'}
          >
            {theme === 'light' ? <Moon size={13} /> : <Sun size={13} />}
            {theme === 'light' ? 'Dark' : 'Light'}
          </button>
        </div>
      </div>

      <div className="cd-telemetry-strip">
        <div className="cd-telemetry-inner">
          <div className="cd-tele-item">
            <span className={statusDotClass(liveOps?.road_restrictions.status)} />
            <span>Road Restrictions:</span>
            <strong>{liveOps ? liveOps.road_restrictions.active_total.toLocaleString() : '—'}</strong>
            <span>({liveOps?.road_restrictions.high_impact ?? 0} high impact)</span>
          </div>
          <div className="cd-tele-item">
            <span className={statusDotClass(liveOps?.ttc.status)} />
            <span>TTC Live Fleet:</span>
            <strong>{liveOps ? liveOps.ttc.active_vehicles.toLocaleString() : '—'}</strong>
            <span>vehicles · {liveOps?.ttc.active_alerts ?? 0} alerts</span>
          </div>
          <div className="cd-tele-item">
            <span className={statusDotClass(liveOps?.bikeshare.status)} />
            <span>Bike Share Toronto:</span>
            <strong>{liveOps ? liveOps.bikeshare.bikes_available.toLocaleString() : '—'}</strong>
            <span>
              bikes ({liveOps?.bikeshare.ebikes_available ?? 0} e-bikes) ·{' '}
              {liveOps?.bikeshare.stations_total ?? 0} stations
            </span>
          </div>
          <div className="cd-tele-item">
            <span className={statusDotClass(liveOps?.traffic_cameras.status)} />
            <span>Traffic Cams:</span>
            <strong>{liveOps ? liveOps.traffic_cameras.total.toLocaleString() : '—'}</strong>
            <span>RESCU</span>
          </div>
        </div>
      </div>
    </header>
  );
}
