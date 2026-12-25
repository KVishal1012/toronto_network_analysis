/**
 * Sticky Pillar Tabs & Global Ward / Year Range Cross-Filter Bar.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  Building2,
  HeartPulse,
  LayoutDashboard,
  RefreshCw,
  Route,
  TrainFront,
  Trash2,
  Trees,
} from 'lucide-react';
import type { DashboardPillar, NeighbourhoodItem, WardFeatureProps } from './dashboardTypes';

const PILLAR_TABS: Array<{ id: DashboardPillar; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'roads', label: 'Roads', icon: Route },
  { id: 'transit', label: 'Transit', icon: TrainFront },
  { id: 'waste', label: 'Waste', icon: Trash2 },
  { id: 'infrastructure', label: 'Infrastructure', icon: Building2 },
  { id: 'hospitals', label: 'Hospitals', icon: HeartPulse },
  { id: 'parks', label: 'Parks', icon: Trees },
];

interface DashboardFilterBarProps {
  activePillar: DashboardPillar;
  onSelectPillar: (pillar: DashboardPillar) => void;
  wards: WardFeatureProps[];
  neighbourhoods: NeighbourhoodItem[];
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (neighbourhood: string | null) => void;
  yearFrom: number | null;
  yearTo: number | null;
  onYearChange: (from: number | null, to: number | null) => void;
  onRefresh: () => void;
  loading: boolean;
}

const YEAR_OPTIONS = [
  { label: 'All Years', from: null, to: null },
  { label: '2024–2026', from: 2024, to: 2026 },
  { label: '2023–2026', from: 2023, to: 2026 },
  { label: '2020–2026', from: 2020, to: 2026 },
  { label: '2014–2025', from: 2014, to: 2025 },
  { label: '2025 Only', from: 2025, to: 2025 },
  { label: '2024 Only', from: 2024, to: 2024 },
];

export function DashboardFilterBar({
  activePillar,
  onSelectPillar,
  wards,
  neighbourhoods,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
  yearFrom,
  yearTo,
  onYearChange,
  onRefresh,
  loading,
}: DashboardFilterBarProps) {
  const activeWardObj = wards.find((w) => w.ward_number === selectedWard);
  const currentYearKey = `${yearFrom ?? ''}-${yearTo ?? ''}`;

  return (
    <div className="cd-filter-bar">
      <div className="cd-filter-inner">
        <nav className="cd-pillar-tabs" aria-label="Civic pillars">
          {PILLAR_TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={`cd-tab-btn${activePillar === id ? ' active' : ''}`}
              onClick={() => onSelectPillar(id)}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </nav>

        <div className="cd-controls">
          {selectedNeighbourhood && (
            <span className="cd-filter-chip" data-testid="active-nbhd-chip">
              Neighbourhood: {selectedNeighbourhood}
              <button
                type="button"
                aria-label="Clear neighbourhood filter"
                onClick={() => onSelectNeighbourhood(null)}
              >
                ×
              </button>
            </span>
          )}

          {!selectedNeighbourhood && selectedWard != null && (
            <span className="cd-filter-chip" data-testid="active-ward-chip">
              Ward {selectedWard}
              {activeWardObj ? `: ${activeWardObj.ward_name}` : ''}
              <button
                type="button"
                aria-label="Clear ward filter"
                onClick={() => onSelectWard(null)}
              >
                ×
              </button>
            </span>
          )}

          <select
            className="cd-select"
            aria-label="Filter by Toronto Ward"
            value={selectedWard ?? ''}
            onChange={(e) => onSelectWard(e.target.value ? Number(e.target.value) : null)}
          >
            <option value="">All Toronto (25 Wards)</option>
            {wards.map((w) => (
              <option key={w.ward_number} value={w.ward_number}>
                Ward {w.ward_number} — {w.ward_name}
              </option>
            ))}
          </select>

          <select
            className="cd-select"
            aria-label="Filter by Toronto Neighbourhood"
            value={selectedNeighbourhood ?? ''}
            onChange={(e) => onSelectNeighbourhood(e.target.value || null)}
          >
            <option value="">All 158 Neighbourhoods</option>
            {neighbourhoods.map((n) => (
              <option key={n.area_code} value={n.area_name}>
                {n.area_name}
                {n.ward_number ? ` (W${n.ward_number})` : ''}
              </option>
            ))}
          </select>

          <select
            className="cd-select"
            aria-label="Filter by year range"
            value={currentYearKey}
            onChange={(e) => {
              const found = YEAR_OPTIONS.find((o) => `${o.from ?? ''}-${o.to ?? ''}` === e.target.value);
              onYearChange(found ? found.from : null, found ? found.to : null);
            }}
          >
            {YEAR_OPTIONS.map((opt) => (
              <option key={opt.label} value={`${opt.from ?? ''}-${opt.to ?? ''}`}>
                {opt.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            className="cd-btn"
            onClick={onRefresh}
            disabled={loading}
            title="Refresh active pillar and live telemetry"
          >
            <RefreshCw size={13} className={loading ? 'cd-spin-icon' : ''} /> Refresh
          </button>
        </div>
      </div>
    </div>
  );
}
