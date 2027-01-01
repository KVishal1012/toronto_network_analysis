/**
 * Plain-English City-Aware Context Metadata Helper for ASTER Civic.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  Building2,
  Calendar,
  CloudSun,
  GraduationCap,
  HeartPulse,
  Home,
  KeyRound,
  Landmark,
  LayoutDashboard,
  Map as MapIcon,
  MapPin,
  Route,
  Scale,
  ShieldAlert,
  ShieldCheck,
  TrainFront,
  Trash2,
  Trees,
} from 'lucide-react';
import { CityLandmarkIcon, getCityLandmarkLabel } from './CityLandmarkIcon';
import type { DashboardPillar } from './dashboardTypes';

export interface PillarContextMeta {
  title: string;
  subtitle: string;
  icon: typeof LayoutDashboard;
}

export function getPillarContext(
  pillar: DashboardPillar,
  cityName: string,
  isToronto: boolean,
  hasWards: boolean,
  provinceCode: string,
  isTransitLive = false
): PillarContextMeta {
  switch (pillar) {
    case 'overview':
      return {
        title: `${cityName} Civic Overview`,
        subtitle: isToronto
          ? 'Live city services and multi-year trends across roads, transit, housing, health, and parks.'
          : hasWards
            ? `Ward-level city services combined with provincial and national data across ${cityName}, ${provinceCode}.`
            : `Verified provincial and national public data across ${cityName}, ${provinceCode}.`,
        icon: LayoutDashboard,
      };
    case 'map':
      return {
        title: `${cityName} Civic Map`,
        subtitle: isToronto
          ? 'Interactive map of hospitals, rental buildings, childcare centres, schools, libraries, and affordable housing.'
          : hasWards
            ? `Interactive map of ${cityName} wards and public community facilities.`
            : `Interactive civic facility map for ${cityName}.`,
        icon: MapIcon,
      };
    case 'roads':
      return {
        title: isToronto ? 'Roads & Street Safety' : `${cityName} Cycling & Bikeways`,
        subtitle: isToronto
          ? 'Serious collision trends, active road closures, bikeways, and street traffic volumes.'
          : `Bike lanes, trails, and multi-use paths across ${cityName} wards.`,
        icon: Route,
      };
    case 'transit':
      return {
        title: isToronto ? 'TTC Transit & Bike Share' : `${cityName} Public Transit`,
        subtitle: isToronto
          ? 'Subway, bus, and streetcar delays, monthly ridership, and live Bike Share stations.'
          : isTransitLive
            ? 'Official scheduled routes, stop locations by ward, and service frequency.'
            : `Public transit reliability and ridership tracking for ${cityName} (coming soon).`,
        icon: TrainFront,
      };
    case 'safety':
      return {
        title: isToronto ? 'Public Safety & Crime' : `${cityName} Crime Trends`,
        subtitle: isToronto
          ? 'Major crime trends across neighbourhoods, wards, and property types.'
          : `Annual overall and violent crime index compared across Canadian cities.`,
        icon: ShieldAlert,
      };
    case 'housing':
      return {
        title: isToronto ? 'Housing & Shelters' : `${cityName} Rents & Housing Supply`,
        subtitle: isToronto
          ? 'Affordable housing projects, social housing stock, and shelter capacity.'
          : `Average rents, rental vacancy rates, and new home construction in ${cityName}.`,
        icon: Home,
      };
    case 'climate':
      return {
        title: `${cityName} Weather, Air & Water`,
        subtitle: isToronto
          ? 'Extreme heat and storm days, real-time air quality, river levels, and beach water testing.'
          : `Extreme heat and storm days, real-time air quality, and local river gauges for ${cityName}.`,
        icon: CloudSun,
      };
    case 'renters':
      return {
        title: 'Renters & Main Streets',
        subtitle: isToronto
          ? 'Apartment building inspection scores, short-term rentals, and restaurant food safety.'
          : `Apartment standards and local business inspections for ${cityName} (coming soon).`,
        icon: KeyRound,
      };
    case 'finances':
      return {
        title: isToronto ? `${cityName} City Budget` : `${cityName} Municipal Finances`,
        subtitle: isToronto
          ? `Approved operating spending, revenue sources, and 10-year capital investments.`
          : `Audited municipal revenues, expenses, and per-resident spending in ${cityName}.`,
        icon: Landmark,
      };
    case 'education':
      return {
        title: isToronto ? 'Childcare, Schools & Libraries' : `${cityName} Libraries & Community Facilities`,
        subtitle: isToronto
          ? `Licensed childcare spaces, schools across all boards, and public library usage.`
          : `Public libraries, schools, recreation centres, and emergency stations by ward.`,
        icon: GraduationCap,
      };
    case 'governance':
      return {
        title: `${cityName} Council & Service Equity`,
        subtitle: isToronto
          ? 'City Council voting attendance, registered lobbying activity, and 311 resolution rates.'
          : `Council voting and municipal service accountability for ${cityName} (coming soon).`,
        icon: Scale,
      };
    case 'waste':
      return {
        title: `${cityName} Waste & Recycling`,
        subtitle: isToronto
          ? 'Waste-related 311 requests, public litter bins, pickup schedules, and capital spending.'
          : `Solid waste and diversion tracking for ${cityName} (coming soon).`,
        icon: Trash2,
      };
    case 'infrastructure':
      return {
        title: isToronto ? 'City Infrastructure & 311' : `${cityName} 311 Service Requests`,
        subtitle: isToronto
          ? '311 resident requests by department, capital programs, bridges, and watermain history.'
          : `Current-year 311 resident requests, resolution rates, and ward totals in ${cityName}.`,
        icon: Building2,
      };
    case 'hospitals':
      return {
        title: `${cityName} Hospitals & ER Wait Times`,
        subtitle: isToronto
          ? 'Emergency room wait times versus provincial averages, 911 response speed, and local care.'
          : `Monthly emergency room wait times across ${cityName} hospitals versus Ontario averages.`,
        icon: HeartPulse,
      };
    case 'parks':
      return {
        title: isToronto ? 'Parks & Street Trees' : `${cityName} Parks & Green Space`,
        subtitle: isToronto
          ? 'Parkland coverage by ward and neighbourhood, park amenities, and urban tree canopy.'
          : `Parkland area, park categories, and green space share across ${cityName} wards.`,
        icon: Trees,
      };
  }
}

interface PillarHeroProps {
  pillar: DashboardPillar;
  jurisdictionId?: string;
  cityName?: string;
  provinceCode?: string;
  isToronto?: boolean;
  hasWards?: boolean;
  scopeLabel: string;
  timeLabel: string;
  datasetCount: number;
  onOpenProvenance: () => void;
}

export function PillarHero({
  pillar,
  jurisdictionId = 'ca-on-toronto',
  cityName = 'Toronto',
  provinceCode = 'ON',
  isToronto = true,
  hasWards = true,
  scopeLabel,
  timeLabel,
  datasetCount,
  onOpenProvenance,
}: PillarHeroProps) {
  const info = getPillarContext(pillar, cityName, isToronto, hasWards, provinceCode);
  const landmarkLabel = getCityLandmarkLabel(jurisdictionId);

  return (
    <section className="cd-pillar-hero" data-pillar={pillar} data-testid="pillar-hero">
      <div className="cd-pillar-hero-left">
        <div
          className="cd-pillar-medallion"
          data-pillar={pillar}
          data-city={jurisdictionId}
          title={landmarkLabel}
          aria-label={landmarkLabel}
        >
          <CityLandmarkIcon jurisdictionId={jurisdictionId} size={22} />
        </div>
        <div className="cd-pillar-hero-copy">
          <div className="cd-pillar-title-row">
            <h2 className="cd-pillar-hero-title">{info.title}</h2>
            <span className="cd-hero-scope-inline">
              <MapPin size={11} /> {scopeLabel}
            </span>
            <span className="cd-hero-scope-inline">
              <Calendar size={11} /> {timeLabel}
            </span>
          </div>
          <p className="cd-pillar-hero-sub">{info.subtitle}</p>
        </div>
      </div>

      {datasetCount > 0 && (
        <button
          type="button"
          className="cd-hero-chip cd-hero-chip-btn"
          onClick={onOpenProvenance}
          title="View verified public data sources"
          style={{ display: 'none' }}
        >
          <ShieldCheck size={12} /> {datasetCount} Sources
        </button>
      )}
    </section>
  );
}
