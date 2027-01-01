/**
 * ASTER Civic — Unified Command Header combining Brand + City Switcher + Actions + Active View Context & Live Status.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { BarChart3, Box, Calendar, Check, FileText, Globe2, MapPin, Moon, Share2, ShieldCheck, Sun } from 'lucide-react';
import { TWIN_COMING_SOON } from '../edition';
import { CityLandmarkIcon, getCityLandmarkLabel } from './CityLandmarkIcon';
import { getPillarContext } from './PillarHero';
import type { DashboardPillar, DashboardTheme, JurisdictionSummary, LiveOpsSnapshot } from './dashboardTypes';

interface DashboardHeaderProps {
  theme: DashboardTheme;
  onToggleTheme: () => void;
  onSwitchToTwin?: () => void;
  isExternalTwin?: boolean;
  onOpenProvenance: () => void;
  onExportReport: () => void;
  onShareLink: () => void;
  shareCopied: boolean;
  liveOps?: LiveOpsSnapshot | null;
  datasetCount: number;
  activeJurisdiction?: JurisdictionSummary | null;
  jurisdictions?: JurisdictionSummary[];
  onSelectJurisdiction?: (jurisdictionId: string) => void;
  pillar: DashboardPillar;
  scopeLabel: string;
  timeLabel: string;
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
  isExternalTwin = false,
  onOpenProvenance,
  onExportReport,
  onShareLink,
  shareCopied,
  liveOps,
  datasetCount,
  activeJurisdiction,
  jurisdictions = [],
  onSelectJurisdiction,
  pillar,
  scopeLabel,
  timeLabel,
}: DashboardHeaderProps) {
  const isToronto = !activeJurisdiction || activeJurisdiction.jurisdiction_id === 'ca-on-toronto';
  const isOntarioCity = Boolean(activeJurisdiction && activeJurisdiction.province_code === 'ON');
  const hasMunicipalWards = Boolean(!isToronto && activeJurisdiction?.has_wards);
  const publicJurisdictions = jurisdictions.filter((j) => j.public_visible !== false);
  const showCitySwitcher = publicJurisdictions.length > 0 && Boolean(onSelectJurisdiction);
  const cityName = activeJurisdiction?.name ?? 'Toronto';
  const provinceCode = activeJurisdiction?.province_code ?? 'ON';
  const jurisdictionId = activeJurisdiction?.jurisdiction_id ?? 'ca-on-toronto';
  const landmarkLabel = getCityLandmarkLabel(jurisdictionId);

  const isTransitLive = activeJurisdiction?.pillar_coverage?.transit === 'live';

  const contextInfo = getPillarContext(
    pillar,
    cityName,
    isToronto,
    hasMunicipalWards,
    provinceCode,
    isTransitLive
  );

  const groupedJurisdictions = ['Toronto', 'GTA', 'Ontario', 'Canada']
    .map((grp) => ({
      group: grp,
      items: publicJurisdictions.filter((j) => j.region_group === grp),
    }))
    .filter((g) => g.items.length > 0);

  return (
    <header className="cd-header">
      <div className="cd-header-top">
        <div className="cd-brand">
          <div className="cd-brand-mark">
            <BarChart3 size={17} />
          </div>
          <h1 className="cd-brand-title">
            <span className="cd-brand-parent">ASTER</span>{' '}
            <span className="cd-brand-subproduct">Civic</span>
          </h1>

          {showCitySwitcher && jurisdictions.length > 0 && onSelectJurisdiction && (
            <label className="cd-jur-wrap" title="Switch Canadian city or municipality">
              <Globe2 size={13} />
              <select
                className="cd-jur-select"
                data-testid="jurisdiction-select"
                aria-label="Select Canadian city or municipality"
                value={activeJurisdiction?.jurisdiction_id ?? 'ca-on-toronto'}
                onChange={(e) => onSelectJurisdiction(e.target.value)}
              >
                {groupedJurisdictions.map((grp) => (
                  <optgroup key={grp.group} label={grp.group}>
                    {grp.items.map((j) => (
                      <option key={j.jurisdiction_id} value={j.jurisdiction_id}>
                        {j.name}, {j.province_code}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
          )}
        </div>

        <div className="cd-header-actions">
          {onSwitchToTwin && (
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
                  isExternalTwin
                    ? 'Open standalone ASTER Twin 3D Explorer in a new tab'
                    : TWIN_COMING_SOON
                      ? 'ASTER Twin 3D explorer is coming soon'
                      : 'Open interactive 3D Toronto Digital Twin'
                }
              >
                <Box size={13} /> {isExternalTwin ? 'ASTER Twin ↗' : 'ASTER Twin'}
                {TWIN_COMING_SOON && !isExternalTwin && (
                  <span className="cd-soon-pill">Coming Soon</span>
                )}
              </button>
            </div>
          )}

          <button
            type="button"
            className={`cd-hdr-icon-btn${shareCopied ? ' copied' : ''}`}
            data-testid="share-link-btn"
            onClick={onShareLink}
            aria-label="Copy shareable link to current view"
            title="Copy shareable link preserving active filters and years"
          >
            {shareCopied ? <Check size={13} /> : <Share2 size={13} />}
            {shareCopied ? 'Link Copied!' : 'Share Link'}
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onExportReport}
            aria-label="Export ASTER Civic PDF report"
            title="Open a printable summary report (Save as PDF)"
          >
            <FileText size={13} /> Export Report
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onOpenProvenance}
            title="View verified official data sources and sync history"
          >
            <ShieldCheck size={13} /> Data Sources ({datasetCount})
          </button>

          <button
            type="button"
            className="cd-hdr-icon-btn"
            onClick={onToggleTheme}
            aria-label="Toggle dark or light theme"
            title={theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
          >
            {theme === 'light' ? <Moon size={13} /> : <Sun size={13} />}
            {theme === 'light' ? 'Dark' : 'Light'}
          </button>
        </div>
      </div>

      <div className="cd-header-context">
        <div className="cd-header-context-inner">
          <div className="cd-pillar-hero" data-pillar={pillar} data-testid="pillar-hero">
            <div
              className="cd-pillar-medallion"
              data-pillar={pillar}
              data-city={jurisdictionId}
              data-testid="city-landmark-medallion"
              title={landmarkLabel}
              aria-label={landmarkLabel}
            >
              <CityLandmarkIcon jurisdictionId={jurisdictionId} size={22} />
            </div>
            <div className="cd-pillar-hero-copy">
              <div className="cd-pillar-title-row">
                <h2 className="cd-pillar-hero-title">{contextInfo.title}</h2>
                <span className="cd-hero-scope-inline">
                  <MapPin size={11} /> {scopeLabel}
                </span>
                <span className="cd-hero-scope-inline">
                  <Calendar size={11} /> {timeLabel}
                </span>
              </div>
              <p className="cd-pillar-hero-sub">{contextInfo.subtitle}</p>
            </div>
          </div>

          <div className="cd-header-live">
            {isToronto ? (
              <>
                <div
                  className="cd-tele-pill"
                  title={`${liveOps?.road_restrictions?.active_total ?? 0} active closures (${liveOps?.road_restrictions?.high_impact ?? 0} high impact)`}
                >
                  <span className={statusDotClass(liveOps?.road_restrictions?.status)} />
                  <span className="cd-tele-label">Closures</span>
                  <strong>{liveOps?.road_restrictions?.active_total?.toLocaleString() ?? '—'}</strong>
                </div>
                <div
                  className="cd-tele-pill"
                  title={`${liveOps?.ttc?.active_vehicles ?? 0} active transit vehicles · ${liveOps?.ttc?.active_alerts ?? 0} service alerts`}
                >
                  <span className={statusDotClass(liveOps?.ttc?.status)} />
                  <span className="cd-tele-label">Transit</span>
                  <strong>{liveOps?.ttc?.active_vehicles?.toLocaleString() ?? '—'}</strong>
                </div>
                <div
                  className="cd-tele-pill"
                  title={`${liveOps?.bikeshare?.bikes_available ?? 0} available bikes (${liveOps?.bikeshare?.ebikes_available ?? 0} e-bikes) across ${liveOps?.bikeshare?.stations_total ?? 0} stations`}
                >
                  <span className={statusDotClass(liveOps?.bikeshare?.status)} />
                  <span className="cd-tele-label">Bikes</span>
                  <strong>{liveOps?.bikeshare?.bikes_available?.toLocaleString() ?? '—'}</strong>
                </div>
                <div
                  className="cd-tele-pill"
                  title={`${liveOps?.traffic_cameras?.total ?? 0} live city traffic cameras`}
                >
                  <span className={statusDotClass(liveOps?.traffic_cameras?.status)} />
                  <span className="cd-tele-label">Cameras</span>
                  <strong>{liveOps?.traffic_cameras?.total?.toLocaleString() ?? '—'}</strong>
                </div>
              </>
            ) : (
              <>
                {hasMunicipalWards && (
                  <div className="cd-tele-pill">
                    <span className="cd-dot live" />
                    <span className="cd-tele-label">Local Wards &amp; Maps</span>
                    <strong>Live</strong>
                  </div>
                )}
                <div className="cd-tele-pill">
                  <span className="cd-dot live" />
                  <span className="cd-tele-label">
                    {isOntarioCity ? 'Provincial & Federal Data' : 'Federal Data'}
                  </span>
                  <strong>{cityName}, {provinceCode}</strong>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
