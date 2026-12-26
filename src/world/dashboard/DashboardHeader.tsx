/**
 * ASTER Civic — Dark Ops Command Header with Parent/Sub-Brand Lockup,
 * Optional Suite Switcher (ASTER Civic ↔ ASTER Twin), Export Report, Theme Toggle & Data Sources.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { BarChart3, Box, Check, FileText, Moon, Share2, ShieldCheck, Sun } from 'lucide-react';
import { TWIN_COMING_SOON } from '../edition';
import type { DashboardTheme, LiveOpsSnapshot } from './dashboardTypes';

interface DashboardHeaderProps {
  theme: DashboardTheme;
  onToggleTheme: () => void;
  onSwitchToTwin: () => void;
  onOpenProvenance: () => void;
  onExportReport: () => void;
  onShareLink: () => void;
  shareCopied: boolean;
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
  onExportReport,
  onShareLink,
  shareCopied,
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
            <h1 className="cd-brand-title">
              <span className="cd-brand-parent">ASTER</span>{' '}
              <span className="cd-brand-subproduct">Civic</span>
            </h1>
            <div className="cd-brand-sub">
              Toronto Public Data · 25 Wards · 158 Neighbourhoods
            </div>
          </div>
        </div>

        <div className="cd-header-actions">
          <div className="cd-app-switcher" role="group" aria-label="ASTER suite switcher">
            <button type="button" className="cd-switch-btn active">
              <BarChart3 size={13} /> ASTER Civic
            </button>
            <button
              type="button"
              className="cd-switch-btn"
              data-testid="twin-switch-btn"
              onClick={onSwitchToTwin}
              title={
                TWIN_COMING_SOON
                  ? 'ASTER Twin 3D explorer is coming soon'
                  : 'Open interactive 3D Toronto Digital Twin'
              }
            >
              <Box size={13} /> ASTER Twin
              {TWIN_COMING_SOON && <span className="cd-soon-pill">Coming Soon</span>}
            </button>
          </div>

          <button
            type="button"
            className={`cd-hdr-icon-btn${shareCopied ? ' copied' : ''}`}
            data-testid="share-link-btn"
            onClick={onShareLink}
            aria-label="Copy shareable link to current view"
            title="Copy deep link preserving current pillar, area filter, and years"
          >
            {shareCopied ? <Check size={13} /> : <Share2 size={13} />}
            {shareCopied ? 'Link Copied!' : 'Share Link'}
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onExportReport}
            aria-label="Export ASTER Civic PDF report"
            title="Open a printable ASTER Civic summary report (Save as PDF)"
          >
            <FileText size={13} /> Export Report
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onOpenProvenance}
            title="View official data sources and update history"
          >
            <ShieldCheck size={13} /> Data Sources ({datasetCount})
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
          <div className="cd-tele-pill">
            <span className={statusDotClass(liveOps?.road_restrictions?.status)} />
            <span className="cd-tele-label">Road Closures</span>
            <strong>{liveOps?.road_restrictions?.active_total?.toLocaleString() ?? '—'}</strong>
            <span className="cd-tele-meta">{liveOps?.road_restrictions?.high_impact ?? 0} high impact</span>
          </div>
          <div className="cd-tele-pill">
            <span className={statusDotClass(liveOps?.ttc?.status)} />
            <span className="cd-tele-label">TTC Live</span>
            <strong>{liveOps?.ttc?.active_vehicles?.toLocaleString() ?? '—'}</strong>
            <span className="cd-tele-meta">vehicles · {liveOps?.ttc?.active_alerts ?? 0} alerts</span>
          </div>
          <div className="cd-tele-pill">
            <span className={statusDotClass(liveOps?.bikeshare?.status)} />
            <span className="cd-tele-label">Bike Share</span>
            <strong>{liveOps?.bikeshare?.bikes_available?.toLocaleString() ?? '—'}</strong>
            <span className="cd-tele-meta">
              bikes ({liveOps?.bikeshare?.ebikes_available ?? 0} e-bikes) ·{' '}
              {liveOps?.bikeshare?.stations_total ?? 0} stations
            </span>
          </div>
          <div className="cd-tele-pill">
            <span className={statusDotClass(liveOps?.traffic_cameras?.status)} />
            <span className="cd-tele-label">Traffic Cameras</span>
            <strong>{liveOps?.traffic_cameras?.total?.toLocaleString() ?? '—'}</strong>
            <span className="cd-tele-meta">live</span>
          </div>
        </div>
      </div>
    </header>
  );
}
