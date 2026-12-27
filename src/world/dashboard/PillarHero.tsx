/**
 * Active Pillar Executive Summary Strip with Pillar Icon Medallion, Scope & Time Pills.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  Building2,
  Calendar,
  HeartPulse,
  Home,
  LayoutDashboard,
  MapPin,
  Route,
  ShieldAlert,
  ShieldCheck,
  TrainFront,
  Trash2,
  Trees,
} from 'lucide-react';
import type { DashboardPillar } from './dashboardTypes';

interface PillarHeroMeta {
  title: string;
  subtitle: string;
  icon: typeof LayoutDashboard;
}

const PILLAR_HERO_META: Record<DashboardPillar, PillarHeroMeta> = {
  overview: {
    title: 'Toronto Civic Pulse',
    subtitle:
      'Live city operations and 11-year civic trends across roads, transit, waste, infrastructure, hospitals, and parks.',
    icon: LayoutDashboard,
  },
  roads: {
    title: 'Roads & Vision Zero Safety',
    subtitle:
      'Serious collision trends, active road closures, cycling infrastructure, and corridor traffic volumes.',
    icon: Route,
  },
  transit: {
    title: 'TTC Transit Reliability & Ridership',
    subtitle:
      'Subway, bus, streetcar, and LRT delay patterns alongside monthly ridership targets and live Bike Share capacity.',
    icon: TrainFront,
  },
  safety: {
    title: 'Public Safety & Crime Indicators',
    subtitle:
      'Toronto Police Service major crime indicator trends across 158 neighbourhoods, 25 wards, and premises types.',
    icon: ShieldAlert,
  },
  housing: {
    title: 'Housing Pipeline & Shelter System',
    subtitle:
      'Affordable rental housing pipeline projects, active social housing stock, and monthly shelter system transitions.',
    icon: Home,
  },
  waste: {
    title: 'Solid Waste & Diversion',
    subtitle:
      '311 solid waste requests, public litter and park recycling bins, curbside pickup schedules, and 10-year capital spend.',
    icon: Trash2,
  },
  infrastructure: {
    title: 'City Infrastructure & 311 Services',
    subtitle:
      'Resident 311 service demand across city departments, 10-year capital programs, bridges, and historical watermain breaks.',
    icon: Building2,
  },
  hospitals: {
    title: 'Hospitals, ER Wait Times & Paramedics',
    subtitle:
      'Monthly emergency room wait times versus Ontario benchmarks, 911 ambulance response compliance, and healthcare access.',
    icon: HeartPulse,
  },
  parks: {
    title: 'Parks, Green Space & Urban Canopy',
    subtitle:
      'Parkland coverage across wards and neighbourhoods, recreation amenities, and 663,000+ street trees.',
    icon: Trees,
  },
};

interface PillarHeroProps {
  pillar: DashboardPillar;
  scopeLabel: string;
  timeLabel: string;
  datasetCount: number;
  onOpenProvenance: () => void;
}

export function PillarHero({
  pillar,
  scopeLabel,
  timeLabel,
  datasetCount,
  onOpenProvenance,
}: PillarHeroProps) {
  const info = PILLAR_HERO_META[pillar];
  const Icon = info.icon;

  return (
    <section className="cd-pillar-hero" data-pillar={pillar} data-testid="pillar-hero">
      <div className="cd-pillar-hero-left">
        <div className="cd-pillar-medallion" data-pillar={pillar}>
          <Icon size={21} />
        </div>
        <div className="cd-pillar-hero-copy">
          <h2 className="cd-pillar-hero-title">{info.title}</h2>
          <p className="cd-pillar-hero-sub">{info.subtitle}</p>
        </div>
      </div>

      <div className="cd-pillar-hero-chips">
        <span className="cd-hero-chip">
          <MapPin size={12} /> {scopeLabel}
        </span>
        <span className="cd-hero-chip">
          <Calendar size={12} /> {timeLabel}
        </span>
        <button
          type="button"
          className="cd-hero-chip cd-hero-chip-btn"
          onClick={onOpenProvenance}
          title="View verified public data sources"
        >
          <ShieldCheck size={12} /> {datasetCount || 60} Official Datasets
        </button>
      </div>
    </section>
  );
}
