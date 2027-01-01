/**
 * Sticky Pillar Tabs, Geographic Filters, Individual Year Selector & Compare Years Bar.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import {
  ArrowLeftRight,
  Award,
  Building2,
  ChevronDown,
  ChevronUp,
  CloudSun,
  GraduationCap,
  HeartPulse,
  Home,
  KeyRound,
  Landmark,
  LayoutDashboard,
  Map as MapIcon,
  RefreshCw,
  Route,
  Scale,
  ShieldAlert,
  SlidersHorizontal,
  TrainFront,
  Trash2,
  Trees,
  X,
} from 'lucide-react';
import { useState } from 'react';
import { FindMyAreaControl } from './FindMyAreaControl';
import type {
  DashboardPillar,
  LocateAreaResponse,
  NeighbourhoodItem,
  PillarCoverageState,
  WardFeatureProps,
} from './dashboardTypes';

const PILLAR_TABS: Array<{ id: DashboardPillar; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'map', label: 'Civic Map', icon: MapIcon },
  { id: 'roads', label: 'Roads', icon: Route },
  { id: 'transit', label: 'Transit', icon: TrainFront },
  { id: 'safety', label: 'Safety', icon: ShieldAlert },
  { id: 'housing', label: 'Housing', icon: Home },
  { id: 'climate', label: 'Climate', icon: CloudSun },
  { id: 'renters', label: 'Renters & Main St', icon: KeyRound },
  { id: 'finances', label: 'Finances', icon: Landmark },
  { id: 'education', label: 'Childcare & Libraries', icon: GraduationCap },
  { id: 'governance', label: 'Governance', icon: Scale },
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
  availableYears: number[];
  selectedWard: number | null;
  onSelectWard: (ward: number | null) => void;
  selectedNeighbourhood: string | null;
  onSelectNeighbourhood: (neighbourhood: string | null) => void;
  selectedYear: number | null;
  compareYear: number | null;
  onYearChange: (year: number | null) => void;
  onCompareYearsChange: (yearA: number | null, yearB: number | null) => void;
  compareArea: string | null;
  onCompareAreaChange: (area: string | null) => void;
  onOpenReportCard: () => void;
  onLocateMessage?: (msg: string) => void;
  onLocatedQuery?: (query: string) => void;
  onLocatedResult?: (res: LocateAreaResponse, query: string) => void;
  onRefresh: () => void;
  loading: boolean;
  hasAnnualData?: boolean;
  isToronto?: boolean;
  hasWards?: boolean;
  pillarCoverage?: Partial<Record<DashboardPillar, PillarCoverageState>>;
  jurisdictionId?: string;
  activeJurisdictionName?: string;
}

const FALLBACK_YEARS = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016];

export function DashboardFilterBar({
  activePillar,
  onSelectPillar,
  wards,
  neighbourhoods,
  availableYears,
  selectedWard,
  onSelectWard,
  selectedNeighbourhood,
  onSelectNeighbourhood,
  selectedYear,
  compareYear,
  onYearChange,
  onCompareYearsChange,
  compareArea,
  onCompareAreaChange,
  onOpenReportCard,
  onLocateMessage,
  onLocatedQuery,
  onLocatedResult,
  onRefresh,
  loading,
  hasAnnualData = true,
  isToronto = true,
  hasWards = false,
  pillarCoverage,
  jurisdictionId = 'ca-on-toronto',
  activeJurisdictionName,
}: DashboardFilterBarProps) {
  const showWardControls = isToronto || (hasWards && wards.length > 0);
  const cityLabel = activeJurisdictionName?.split(',')[0]?.trim() || 'Toronto';
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);
  const activeWardObj = wards.find((w) => w.ward_number === selectedWard);
  const yearsList = availableYears.length > 0 ? availableYears : FALLBACK_YEARS;
  const isComparing = selectedYear != null && compareYear != null;

  const mobileSummaryParts: string[] = [];
  if (selectedNeighbourhood) mobileSummaryParts.push(selectedNeighbourhood);
  else if (selectedWard != null) mobileSummaryParts.push(`Ward ${selectedWard}`);
  if (selectedYear != null && compareYear != null) mobileSummaryParts.push(`${selectedYear} vs ${compareYear}`);
  else if (selectedYear != null) mobileSummaryParts.push(String(selectedYear));
  const mobileSummary = mobileSummaryParts.join(' · ');

  const startCompare = () => {
    if (selectedYear != null) {
      const prevYear = yearsList.includes(selectedYear - 1)
        ? selectedYear - 1
        : (yearsList.find((y) => y !== selectedYear) ?? selectedYear - 1);
      onCompareYearsChange(selectedYear, prevYear);
      return;
    }
    const defaultA = yearsList.includes(2025) ? 2025 : yearsList[0];
    const defaultB = yearsList.includes(2024)
      ? 2024
      : (yearsList.find((y) => y !== defaultA) ?? defaultA - 1);
    onCompareYearsChange(defaultA, defaultB);
  };

  return (
    <div className="cd-filter-bar">
      <div className="cd-filter-inner">
        <nav className="cd-pillar-tabs" aria-label="Dashboard categories">
          {PILLAR_TABS.map(({ id, label, icon: Icon }) => {
            const covState = !isToronto && id !== 'overview' && id !== 'map' ? pillarCoverage?.[id] : undefined;
            const isPlanned = covState === 'planned';
            return (
              <button
                key={id}
                type="button"
                className={`cd-tab-btn${activePillar === id ? ' active' : ''}${isPlanned ? ' planned' : ''}`}
                title={isPlanned ? `Coming soon for ${cityLabel}` : label}
                onClick={() => onSelectPillar(id)}
              >
                <Icon size={14} /> {label}
              </button>
            );
          })}
        </nav>

        <div className="cd-mobile-filter-row">
          <button
            type="button"
            className="cd-btn cd-mobile-filters-toggle"
            data-testid="mobile-filters-toggle"
            aria-expanded={mobileFiltersOpen}
            onClick={() => setMobileFiltersOpen((v) => !v)}
          >
            <SlidersHorizontal size={13} />
            <span>Filters{mobileSummary ? ` · ${mobileSummary}` : ''}</span>
            {mobileFiltersOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          </button>
        </div>

        <div className={`cd-controls${mobileFiltersOpen ? ' open' : ''}`}>
          {!isToronto && activeJurisdictionName && (
            <span className="cd-filter-chip" data-testid="active-jur-chip">
              City: {activeJurisdictionName}
            </span>
          )}

          {isToronto && selectedNeighbourhood && (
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

          {showWardControls && !selectedNeighbourhood && selectedWard != null && (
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

          {showWardControls && (
            <>
              <select
                className="cd-select"
                aria-label={`Filter by ${cityLabel} Ward`}
                value={selectedWard ?? ''}
                onChange={(e) => onSelectWard(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">All {cityLabel} ({wards.length} Wards)</option>
                {wards.map((w) => (
                  <option key={w.ward_number} value={w.ward_number}>
                    Ward {w.ward_number}: {w.ward_name}
                  </option>
                ))}
              </select>

              {isToronto && (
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
              )}

              <FindMyAreaControl
                jurisdiction={jurisdictionId}
                cityName={cityLabel}
                onSelectWard={onSelectWard}
                onSelectNeighbourhood={onSelectNeighbourhood}
                onResolvedMessage={onLocateMessage}
                onLocatedQuery={onLocatedQuery}
                onLocatedResult={onLocatedResult}
              />

              {isToronto && (
                <button
                  type="button"
                  className="cd-btn cd-btn-accent"
                  data-testid="report-card-btn"
                  onClick={onOpenReportCard}
                  title="View ranked 13-domain Civic Report Card & Address Dossier"
                >
                  <Award size={13} /> Report Card
                </button>
              )}

              {isToronto && (compareArea == null ? (
                <button
                  type="button"
                  className="cd-btn"
                  data-testid="compare-areas-btn"
                  onClick={() => {
                    if (selectedNeighbourhood) {
                      const alt = neighbourhoods.find((n) => n.area_name !== selectedNeighbourhood)?.area_name || 'Annex';
                      onCompareAreaChange(alt);
                    } else {
                      if (selectedWard == null) onSelectWard(10);
                      onCompareAreaChange(selectedWard === 14 ? '10' : '14');
                    }
                  }}
                  title="Compare any two Wards or Neighbourhoods side by side"
                >
                  <ArrowLeftRight size={13} /> Compare Areas
                </button>
              ) : (
                <div className="cd-year-group cd-year-group-active">
                  <span className="cd-vs-label">vs</span>
                  {selectedNeighbourhood ? (
                    <select
                      className="cd-select"
                      aria-label="Select second comparison neighbourhood"
                      value={compareArea}
                      onChange={(e) => onCompareAreaChange(e.target.value)}
                    >
                      {neighbourhoods.map((n) => (
                        <option key={n.area_code} value={n.area_name}>
                          {n.area_name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <select
                      className="cd-select"
                      aria-label="Select second comparison ward"
                      value={compareArea}
                      onChange={(e) => onCompareAreaChange(e.target.value)}
                    >
                      {wards.map((w) => (
                        <option key={w.ward_number} value={String(w.ward_number)}>
                          Ward {w.ward_number}: {w.ward_name}
                        </option>
                      ))}
                    </select>
                  )}
                  <button
                    type="button"
                    className="cd-btn cd-btn-sm"
                    aria-label="Close area comparison"
                    onClick={() => onCompareAreaChange(null)}
                  >
                    <X size={13} />
                  </button>
                </div>
              ))}
            </>
          )}

          {activePillar === 'parks' || !hasAnnualData ? (
            <span
              className="cd-filter-chip"
              title="This view displays the current City of Toronto spatial inventory"
            >
              Current Inventory
            </span>
          ) : !isComparing ? (
            <div className="cd-year-group">
              <select
                className="cd-select cd-select-year"
                aria-label="Select year"
                value={selectedYear ?? ''}
                onChange={(e) => onYearChange(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">All Years</option>
                {yearsList.map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>

              {isToronto && (
                <button
                  type="button"
                  className="cd-btn cd-btn-accent"
                  aria-label="Compare two years"
                  onClick={startCompare}
                  title="Compare metrics between any two years side by side"
                >
                  <ArrowLeftRight size={13} /> Compare Years
                </button>
              )}
            </div>
          ) : (
            <div className="cd-year-group cd-year-group-active">
              <select
                className="cd-select cd-select-year"
                aria-label="Select primary comparison year"
                value={selectedYear ?? ''}
                onChange={(e) =>
                  onCompareYearsChange(Number(e.target.value), compareYear)
                }
              >
                {yearsList.map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
              <span className="cd-vs-label">vs</span>
              <select
                className="cd-select cd-select-year"
                aria-label="Select second comparison year"
                value={compareYear ?? ''}
                onChange={(e) =>
                  onCompareYearsChange(selectedYear, Number(e.target.value))
                }
              >
                {yearsList.map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                aria-label="Close year comparison"
                title="Exit year comparison"
                onClick={() => onCompareYearsChange(selectedYear, null)}
              >
                <X size={13} />
              </button>
            </div>
          )}

          <button
            type="button"
            className="cd-btn"
            onClick={onRefresh}
            disabled={loading}
            title="Refresh live data"
          >
            <RefreshCw size={13} className={loading ? 'cd-spin-icon' : ''} /> Refresh
          </button>
        </div>
      </div>
    </div>
  );
}
