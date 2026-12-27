/**
 * Toronto Civic Operations Dashboard — Main Orchestrator
 * Combines Overview + 6 Public-Data Categories, Individual Year Selection, Year Comparison & URL Sync.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { TWIN_COMING_SOON } from '../edition';
import { AreaComparePanel } from './AreaComparePanel';
import { AskCivicBar } from './AskCivicBar';
import { dashboardApi } from './dashboardApi';
import { DashboardFilterBar } from './DashboardFilterBar';
import { DashboardHeader } from './DashboardHeader';
import { printCivicDashboardReport } from './dashboardReport';
import { ReportCardPanel } from './ReportCardPanel';
import { TwinComingSoonModal } from './TwinComingSoonModal';
import type {
  AreaCompareResponse,
  AreaReportCardResponse,
  AskCivicNavigation,
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  GeoLevel,
  HospitalsResponse,
  HousingResponse,
  InfrastructureResponse,
  OverviewResponse,
  ParksResponse,
  RoadsResponse,
  SafetyResponse,
  TransitResponse,
  WasteResponse,
  YearCompareResponse,
} from './dashboardTypes';
import { HospitalsView } from './HospitalsView';
import { HousingView } from './HousingView';
import { InfrastructureView } from './InfrastructureView';
import { OverviewView } from './OverviewView';
import { ParksView } from './ParksView';
import { PillarHero } from './PillarHero';
import { ProvenanceModal } from './ProvenanceModal';
import { RoadsView } from './RoadsView';
import { SafetyView } from './SafetyView';
import { TransitView } from './TransitView';
import { WasteView } from './WasteView';
import { YearComparePanel } from './YearComparePanel';

const VALID_PILLARS = new Set<DashboardPillar>([
  'overview',
  'roads',
  'transit',
  'safety',
  'housing',
  'waste',
  'infrastructure',
  'hospitals',
  'parks',
]);

function readInitialUrl() {
  const params = new URLSearchParams(window.location.search);
  const p = params.get('pillar') as DashboardPillar | null;
  const wardRaw = params.get('ward');
  const wardNum = wardRaw ? Number(wardRaw) : null;
  const nbhdRaw = params.get('neighbourhood');
  const themeRaw = params.get('theme');
  const geoRaw = params.get('geo');
  const yearRaw = params.get('year') ?? params.get('year_from');
  const yearNum = yearRaw ? Number(yearRaw) : null;
  const compareRaw = params.get('compareYear');
  const compareNum = compareRaw ? Number(compareRaw) : null;
  const compareAreaRaw = params.get('compareArea');

  const validYear = yearNum && yearNum >= 1990 && yearNum <= 2035 ? yearNum : null;
  const validCompare = validYear != null && compareNum && compareNum >= 1990 && compareNum <= 2035 ? compareNum : null;

  return {
    pillar: p && VALID_PILLARS.has(p) ? p : ('overview' as DashboardPillar),
    ward: !nbhdRaw && wardNum && wardNum >= 1 && wardNum <= 25 ? wardNum : null,
    neighbourhood: nbhdRaw ? nbhdRaw.trim() : null,
    geoLevel: (geoRaw === 'neighbourhood' || nbhdRaw ? 'neighbourhood' : 'ward') as GeoLevel,
    theme: themeRaw === 'light' ? ('light' as DashboardTheme) : ('dark' as DashboardTheme),
    selectedYear: validYear,
    compareYear: validCompare,
    compareArea: compareAreaRaw ? compareAreaRaw.trim() : null,
  };
}

interface CivicDashboardProps {
  onSwitchToTwin: () => void;
  initialShowTwinSoon?: boolean;
}

export function CivicDashboard({ onSwitchToTwin, initialShowTwinSoon = false }: CivicDashboardProps) {
  const init = readInitialUrl();
  const [theme, setTheme] = useState<DashboardTheme>(init.theme);
  const [pillar, setPillar] = useState<DashboardPillar>(init.pillar);
  const [geoLevel, setGeoLevel] = useState<GeoLevel>(init.geoLevel);
  const [selectedWard, setSelectedWard] = useState<number | null>(init.ward);
  const [selectedNeighbourhood, setSelectedNeighbourhood] = useState<string | null>(init.neighbourhood);
  const [selectedYear, setSelectedYear] = useState<number | null>(init.selectedYear);
  const [compareYear, setCompareYear] = useState<number | null>(init.compareYear);
  const [compareArea, setCompareArea] = useState<string | null>(init.compareArea);
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [twinSoonOpen, setTwinSoonOpen] = useState(initialShowTwinSoon);
  const [reportCardOpen, setReportCardOpen] = useState(false);
  const [reportCardData, setReportCardData] = useState<AreaReportCardResponse | null>(null);
  const [reportCardLoading, setReportCardLoading] = useState(false);
  const [areaCompareData, setAreaCompareData] = useState<AreaCompareResponse | null>(null);
  const [areaCompareLoading, setAreaCompareLoading] = useState(false);
  const [locateMessage, setLocateMessage] = useState<string | null>(null);

  const [meta, setMeta] = useState<DashboardMeta | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [roads, setRoads] = useState<RoadsResponse | null>(null);
  const [transit, setTransit] = useState<TransitResponse | null>(null);
  const [safety, setSafety] = useState<SafetyResponse | null>(null);
  const [housing, setHousing] = useState<HousingResponse | null>(null);
  const [waste, setWaste] = useState<WasteResponse | null>(null);
  const [infra, setInfra] = useState<InfrastructureResponse | null>(null);
  const [hospitals, setHospitals] = useState<HospitalsResponse | null>(null);
  const [parks, setParks] = useState<ParksResponse | null>(null);
  const [compareData, setCompareData] = useState<YearCompareResponse | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const [shareCopied, setShareCopied] = useState(false);
  const shareTimerRef = useRef<number | null>(null);

  // Sync URL state cleanly
  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.set('app', 'dashboard');
    url.searchParams.set('pillar', pillar);
    url.searchParams.set('theme', theme);
    url.searchParams.set('geo', geoLevel);
    if (selectedNeighbourhood) {
      url.searchParams.set('neighbourhood', selectedNeighbourhood);
      url.searchParams.delete('ward');
    } else if (selectedWard != null) {
      url.searchParams.set('ward', String(selectedWard));
      url.searchParams.delete('neighbourhood');
    } else {
      url.searchParams.delete('ward');
      url.searchParams.delete('neighbourhood');
    }
    if (selectedYear != null) {
      url.searchParams.set('year', String(selectedYear));
      if (compareYear != null) url.searchParams.set('compareYear', String(compareYear));
      else url.searchParams.delete('compareYear');
    } else {
      url.searchParams.delete('year');
      url.searchParams.delete('compareYear');
    }
    if (compareArea) url.searchParams.set('compareArea', compareArea);
    else url.searchParams.delete('compareArea');
    window.history.replaceState(null, '', url.toString());
  }, [pillar, selectedWard, selectedNeighbourhood, geoLevel, theme, selectedYear, compareYear, compareArea]);

  // Load metadata once (plus on manual refresh)
  useEffect(() => {
    const ctrl = new AbortController();
    dashboardApi
      .getMeta(ctrl.signal)
      .then((res) => setMeta(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') setError(`Failed to load dashboard metadata: ${err.message}`);
      });
    return () => ctrl.abort();
  }, [refreshTick]);

  // Load active pillar data on filter/pillar change
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    const filters = {
      ward: selectedNeighbourhood ? null : selectedWard,
      neighbourhood: selectedNeighbourhood,
      yearFrom: selectedYear,
      yearTo: selectedYear,
    };

    const run = async () => {
      try {
        if (pillar === 'overview') {
          setOverview(await dashboardApi.getOverview(filters, ctrl.signal));
        } else if (pillar === 'roads') {
          setRoads(await dashboardApi.getRoads(filters, ctrl.signal));
        } else if (pillar === 'transit') {
          setTransit(await dashboardApi.getTransit(filters, ctrl.signal));
        } else if (pillar === 'safety') {
          setSafety(await dashboardApi.getSafety(filters, ctrl.signal));
        } else if (pillar === 'housing') {
          setHousing(await dashboardApi.getHousing(filters, ctrl.signal));
        } else if (pillar === 'waste') {
          setWaste(await dashboardApi.getWaste(filters, ctrl.signal));
        } else if (pillar === 'infrastructure') {
          setInfra(await dashboardApi.getInfrastructure(filters, ctrl.signal));
        } else if (pillar === 'hospitals') {
          setHospitals(await dashboardApi.getHospitals(filters, ctrl.signal));
        } else if (pillar === 'parks') {
          setParks(await dashboardApi.getParks(filters, ctrl.signal));
        }
      } catch (err) {
        const e = err as { name?: string; message?: string };
        if (e?.name !== 'AbortError') {
          setError(`Failed to load ${pillar} data: ${e?.message || String(err)}`);
        }
      } finally {
        if (!ctrl.signal.aborted) setLoading(false);
      }
    };
    run();
    return () => ctrl.abort();
  }, [pillar, selectedWard, selectedNeighbourhood, selectedYear, refreshTick]);

  // Load side-by-side comparison data when compare mode is active
  useEffect(() => {
    if (selectedYear == null || compareYear == null) {
      setCompareData(null);
      return;
    }
    const ctrl = new AbortController();
    setCompareLoading(true);
    dashboardApi
      .compareYears(
        selectedYear,
        compareYear,
        { ward: selectedNeighbourhood ? null : selectedWard, neighbourhood: selectedNeighbourhood },
        ctrl.signal
      )
      .then((res) => setCompareData(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') setError(`Failed to compare years: ${err.message}`);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setCompareLoading(false);
      });
    return () => ctrl.abort();
  }, [selectedYear, compareYear, selectedWard, selectedNeighbourhood, refreshTick]);

  // Load Civic Report Card when modal is open
  useEffect(() => {
    if (!reportCardOpen) return;
    const ctrl = new AbortController();
    setReportCardLoading(true);
    dashboardApi
      .getReportCard(
        {
          ward: selectedNeighbourhood ? null : (selectedWard ?? 10),
          neighbourhood: selectedNeighbourhood,
        },
        ctrl.signal
      )
      .then((res) => setReportCardData(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') setError(`Failed to load report card: ${err.message}`);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setReportCardLoading(false);
      });
    return () => ctrl.abort();
  }, [reportCardOpen, selectedWard, selectedNeighbourhood, refreshTick]);

  // Load Side-by-Side Area Comparison when active
  useEffect(() => {
    if (!compareArea) {
      setAreaCompareData(null);
      return;
    }
    const ctrl = new AbortController();
    const isNbhd = Boolean(selectedNeighbourhood);
    const primary = isNbhd
      ? selectedNeighbourhood!
      : String(selectedWard ?? 10);
    setAreaCompareLoading(true);
    dashboardApi
      .compareAreas(isNbhd ? 'neighbourhood' : 'ward', primary, compareArea, ctrl.signal)
      .then((res) => setAreaCompareData(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') setError(`Failed to compare areas: ${err.message}`);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setAreaCompareLoading(false);
      });
    return () => ctrl.abort();
  }, [compareArea, selectedWard, selectedNeighbourhood, refreshTick]);

  const handleSelectWard = useCallback((w: number | null) => {
    setSelectedNeighbourhood(null);
    setSelectedWard(w);
    if (w != null) setGeoLevel('ward');
    else setCompareArea(null);
  }, []);

  const handleSelectNeighbourhood = useCallback((n: string | null) => {
    setSelectedWard(null);
    setSelectedNeighbourhood(n);
    if (n) setGeoLevel('neighbourhood');
    else setCompareArea(null);
  }, []);

  const handleSelectPillar = useCallback((next: DashboardPillar) => {
    setPillar(next);
    window.scrollTo(0, 0);
  }, []);

  const handleYearChange = useCallback((yr: number | null) => {
    setSelectedYear(yr);
    if (yr == null) setCompareYear(null);
  }, []);

  const handleCompareYearsChange = useCallback((yrA: number | null, yrB: number | null) => {
    setSelectedYear(yrA);
    setCompareYear(yrB);
  }, []);

  const handleRefresh = useCallback(() => setRefreshTick((t) => t + 1), []);
  const handleToggleTheme = useCallback(() => setTheme((t) => (t === 'light' ? 'dark' : 'light')), []);

  const handleShareLink = useCallback(() => {
    const shareUrl = window.location.href;
    const markCopied = () => {
      setShareCopied(true);
      if (shareTimerRef.current) window.clearTimeout(shareTimerRef.current);
      shareTimerRef.current = window.setTimeout(() => setShareCopied(false), 2200);
    };
    if (navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(shareUrl).then(markCopied).catch(() => {
        try {
          const ta = document.createElement('textarea');
          ta.value = shareUrl;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          document.execCommand('copy');
          document.body.removeChild(ta);
          markCopied();
        } catch {
          markCopied();
        }
      });
    } else {
      markCopied();
    }
  }, []);

  useEffect(() => {
    return () => {
      if (shareTimerRef.current) window.clearTimeout(shareTimerRef.current);
    };
  }, []);

  const handleAskNavigate = useCallback((nav: AskCivicNavigation) => {
    setPillar(nav.pillar);
    if (nav.neighbourhood) {
      setSelectedWard(null);
      setSelectedNeighbourhood(nav.neighbourhood);
      setGeoLevel('neighbourhood');
    } else if (nav.ward != null) {
      setSelectedNeighbourhood(null);
      setSelectedWard(nav.ward);
      setGeoLevel('ward');
    } else {
      setSelectedNeighbourhood(null);
      setSelectedWard(null);
    }
    setSelectedYear(nav.year ?? null);
    setCompareYear(nav.compare_year ?? null);
    window.scrollTo(0, 0);
  }, []);

  const handleExportReport = useCallback(() => {
    const activeKpis =
      pillar === 'overview'
        ? (overview?.kpis ?? [])
        : pillar === 'roads'
          ? (roads?.kpis ?? [])
          : pillar === 'transit'
            ? (transit?.kpis ?? [])
            : pillar === 'safety'
              ? (safety?.kpis ?? [])
              : pillar === 'housing'
                ? (housing?.kpis ?? [])
                : pillar === 'waste'
                  ? (waste?.kpis ?? [])
                  : pillar === 'infrastructure'
                    ? (infra?.kpis ?? [])
                    : pillar === 'hospitals'
                      ? (hospitals?.kpis ?? [])
                      : (parks?.kpis ?? []);
    const wardObj = meta?.wards.find((w) => w.ward_number === selectedWard);
    const scopeLabel = selectedNeighbourhood
      ? selectedNeighbourhood
      : selectedWard != null
        ? `Ward ${selectedWard}${wardObj ? ` — ${wardObj.ward_name}` : ''}`
        : 'All Toronto (25 Wards)';
    const yearLabel =
      selectedYear != null && compareYear != null
        ? `${selectedYear} vs ${compareYear}`
        : selectedYear != null
          ? String(selectedYear)
          : 'All Available Years';

    printCivicDashboardReport({
      pillar,
      scopeLabel,
      yearLabel,
      kpis: activeKpis,
      compareData,
      overview,
      roads,
      transit,
      waste,
      infra,
      hospitals,
      parks,
      datasetCount: meta?.datasets.length ?? 0,
    });
  }, [
    pillar,
    overview,
    roads,
    transit,
    safety,
    housing,
    waste,
    infra,
    hospitals,
    parks,
    meta,
    selectedWard,
    selectedNeighbourhood,
    selectedYear,
    compareYear,
    compareData,
  ]);

  const pillarYearChoices = useMemo(() => {
    if (meta?.pillar_years && pillar in meta.pillar_years) {
      return meta.pillar_years[pillar] ?? [];
    }
    return meta?.available_years ?? [];
  }, [meta, pillar]);

  // If the user switches to a pillar whose dataset starts later (or ends earlier),
  // automatically fall back to the nearest boundary year where data starts/ends.
  useEffect(() => {
    if (!meta) return;
    if (pillarYearChoices.length === 0) {
      if (compareYear != null) setCompareYear(null);
      return;
    }
    if (selectedYear != null && !pillarYearChoices.includes(selectedYear)) {
      const minYr = Math.min(...pillarYearChoices);
      const maxYr = Math.max(...pillarYearChoices);
      const fallback = selectedYear < minYr ? minYr : selectedYear > maxYr ? maxYr : minYr;
      setSelectedYear(fallback);
    }
  }, [meta, pillar, pillarYearChoices, selectedYear, compareYear]);

  const liveOps = overview?.live_ops || meta?.live_ops || null;
  const activeWardMeta = meta?.wards.find((w) => w.ward_number === selectedWard);
  const heroScopeLabel = selectedNeighbourhood
    ? selectedNeighbourhood
    : selectedWard != null
      ? `Ward ${selectedWard}${activeWardMeta ? ` — ${activeWardMeta.ward_name}` : ''}`
      : 'All Toronto (25 Wards)';
  const heroTimeLabel =
    pillar === 'parks' || pillarYearChoices.length === 0
      ? 'Current Inventory'
      : selectedYear != null && compareYear != null
        ? `${selectedYear} vs ${compareYear}`
        : selectedYear != null
          ? `Year ${selectedYear}`
          : `${Math.min(...pillarYearChoices)}–${Math.max(...pillarYearChoices)}`;
  const activeScopeNote =
    pillar === 'overview'
      ? overview?.scope.note
      : pillar === 'roads'
        ? roads?.scope.note
        : pillar === 'safety'
          ? safety?.scope.note
          : pillar === 'housing'
            ? housing?.scope.note
            : pillar === 'waste'
              ? waste?.scope.note
              : pillar === 'infrastructure'
                ? infra?.scope.note
                : pillar === 'hospitals'
                  ? hospitals?.scope.note
                  : pillar === 'parks'
                    ? parks?.scope.note
                    : undefined;

  return (
    <div className="cd-root" data-theme={theme}>
      <DashboardHeader
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onSwitchToTwin={() => {
          if (TWIN_COMING_SOON) setTwinSoonOpen(true);
          else onSwitchToTwin();
        }}
        onOpenProvenance={() => setProvenanceOpen(true)}
        onExportReport={handleExportReport}
        onShareLink={handleShareLink}
        shareCopied={shareCopied}
        liveOps={liveOps}
        datasetCount={meta?.datasets.length ?? 0}
      />

      <DashboardFilterBar
        activePillar={pillar}
        onSelectPillar={handleSelectPillar}
        wards={meta?.wards ?? []}
        neighbourhoods={meta?.neighbourhood_items ?? []}
        availableYears={pillarYearChoices}
        selectedWard={selectedWard}
        onSelectWard={handleSelectWard}
        selectedNeighbourhood={selectedNeighbourhood}
        onSelectNeighbourhood={handleSelectNeighbourhood}
        selectedYear={selectedYear}
        compareYear={compareYear}
        onYearChange={handleYearChange}
        onCompareYearsChange={handleCompareYearsChange}
        compareArea={compareArea}
        onCompareAreaChange={setCompareArea}
        onOpenReportCard={() => setReportCardOpen(true)}
        onLocateMessage={(msg) => setLocateMessage(msg)}
        onRefresh={handleRefresh}
        loading={loading || compareLoading}
        hasAnnualData={pillarYearChoices.length > 0 || !meta}
      />

      <main className="cd-main">
        <PillarHero
          pillar={pillar}
          scopeLabel={heroScopeLabel}
          timeLabel={heroTimeLabel}
          datasetCount={meta?.datasets.length ?? 60}
          onOpenProvenance={() => setProvenanceOpen(true)}
        />

        <AskCivicBar
          activePillar={pillar}
          selectedWard={selectedWard}
          selectedNeighbourhood={selectedNeighbourhood}
          selectedYear={selectedYear}
          onNavigate={handleAskNavigate}
        />

        {error && <div className="cd-error-banner">{error}</div>}
        {locateMessage && (
          <div className="cd-note-banner" data-testid="locate-banner">
            <span>📍 {locateMessage}</span>
            <button
              type="button"
              className="cd-btn cd-btn-sm"
              style={{ marginLeft: 'auto' }}
              onClick={() => setLocateMessage(null)}
            >
              Dismiss
            </button>
          </div>
        )}
        {activeScopeNote && (
          <div className="cd-note-banner" data-testid="scope-note-banner">
            ℹ️ {activeScopeNote}
          </div>
        )}

        {compareArea && (
          <AreaComparePanel
            data={areaCompareData}
            loading={areaCompareLoading}
            theme={theme}
            onSwapAreas={() => {
              if (selectedNeighbourhood) {
                const prev = selectedNeighbourhood;
                setSelectedNeighbourhood(compareArea);
                setCompareArea(prev);
              } else {
                const prev = String(selectedWard ?? 10);
                setSelectedWard(Number(compareArea) || 10);
                setCompareArea(prev);
              }
            }}
            onClose={() => setCompareArea(null)}
          />
        )}

        {selectedYear != null && compareYear != null && (
          <YearComparePanel
            activePillar={pillar}
            data={compareData}
            loading={compareLoading}
            theme={theme}
            yearA={selectedYear}
            yearB={compareYear}
            onSwapYears={() => {
              setSelectedYear(compareYear);
              setCompareYear(selectedYear);
            }}
            onClose={() => setCompareYear(null)}
          />
        )}

        {loading && !meta && (
          <div className="cd-skeleton-grid">
            <div className="cd-skeleton" />
            <div className="cd-skeleton" />
            <div className="cd-skeleton" />
            <div className="cd-skeleton" />
          </div>
        )}

        {meta && pillar === 'overview' && overview && (
          <OverviewView
            data={overview}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
            onSelectPillar={handleSelectPillar}
            onOpenTwinSoon={() => {
              if (TWIN_COMING_SOON) setTwinSoonOpen(true);
              else onSwitchToTwin();
            }}
          />
        )}

        {meta && pillar === 'roads' && roads && (
          <RoadsView
            data={roads}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {pillar === 'transit' && transit && <TransitView data={transit} theme={theme} />}

        {meta && pillar === 'safety' && safety && (
          <SafetyView
            data={safety}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {meta && pillar === 'housing' && housing && (
          <HousingView
            data={housing}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {meta && pillar === 'waste' && waste && (
          <WasteView
            data={waste}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {meta && pillar === 'infrastructure' && infra && (
          <InfrastructureView
            data={infra}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {meta && pillar === 'hospitals' && hospitals && (
          <HospitalsView
            data={hospitals}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}

        {meta && pillar === 'parks' && parks && (
          <ParksView
            data={parks}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
          />
        )}
      </main>

      <footer className="cd-footer">
        <div className="cd-footer-inner">
          <span>
            <strong>ASTER Civic</strong> · Open Government Licence – Toronto &amp; Ontario Health Public Reporting
          </span>
          <button
            type="button"
            className="cd-btn cd-btn-sm"
            onClick={() => setProvenanceOpen(true)}
          >
            Verified across {meta?.datasets.length ?? 60} official datasets
          </button>
        </div>
      </footer>

      <ProvenanceModal
        open={provenanceOpen}
        datasets={meta?.datasets ?? []}
        onClose={() => setProvenanceOpen(false)}
      />

      <ReportCardPanel
        open={reportCardOpen}
        data={reportCardData}
        loading={reportCardLoading}
        theme={theme}
        onClose={() => setReportCardOpen(false)}
      />

      {twinSoonOpen && <TwinComingSoonModal onClose={() => setTwinSoonOpen(false)} />}
    </div>
  );
}
