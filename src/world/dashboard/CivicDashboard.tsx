/**
 * Toronto Civic Operations Dashboard — Main Orchestrator
 * Combines Overview + 6 Public-Data Categories, Individual Year Selection, Year Comparison & URL Sync.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { TwinLaunchTarget } from '../AppShell';
import { SHOW_TWIN_SWITCH, TWIN_COMING_SOON, TWIN_EXTERNAL_URL } from '../edition';
import { AreaComparePanel } from './AreaComparePanel';
import { AskCivicBar } from './AskCivicBar';
import { CivicMapView } from './CivicMapView';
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
  CivicMapFocusTarget,
  ClimateResponse,
  CoverageNotice,
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  EducationResponse,
  FinancesResponse,
  GeoLevel,
  GovernanceResponse,
  HospitalsResponse,
  HousingResponse,
  InfrastructureResponse,
  OverviewResponse,
  ParksResponse,
  RentersResponse,
  RoadsResponse,
  SafetyResponse,
  TransitResponse,
  WasteResponse,
  YearCompareResponse,
} from './dashboardTypes';
import { ClimateView } from './ClimateView';
import { EducationView } from './EducationView';
import { FinancesView } from './FinancesView';
import { GovernanceView } from './GovernanceView';
import { HospitalsView } from './HospitalsView';
import { HousingView } from './HousingView';
import { InfrastructureView } from './InfrastructureView';
import { JurisdictionCoverageNotice } from './JurisdictionCoverageNotice';
import { KpiCard } from './KpiCard';
import {
  CmhcHousingMultiCityView,
  MunicipalEducationLibrariesView,
  MunicipalInfra311View,
  MunicipalOverviewPanel,
  MunicipalParksWardView,
  MunicipalRoadsCyclingView,
  MunicipalTransitView,
  OntarioFinancesMultiCityView,
  OntarioHospitalsMultiCityView,
  StatcanSafetyMultiCityView,
} from './MultiCityPillarPanels';
import { OverviewView } from './OverviewView';
import { ParksView } from './ParksView';
import { ProvenanceModal } from './ProvenanceModal';
import { RentersView } from './RentersView';
import { RoadsView } from './RoadsView';
import { SafetyView } from './SafetyView';
import { TransitView } from './TransitView';
import { WasteView } from './WasteView';
import { YearComparePanel } from './YearComparePanel';

const VALID_PILLARS = new Set<DashboardPillar>([
  'overview',
  'map',
  'roads',
  'transit',
  'safety',
  'housing',
  'climate',
  'renters',
  'finances',
  'education',
  'governance',
  'waste',
  'infrastructure',
  'hospitals',
  'parks',
]);

function readInitialUrl() {
  const params = new URLSearchParams(window.location.search);
  const p = params.get('pillar') as DashboardPillar | null;
  const jurRaw = params.get('jurisdiction');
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
    jurisdiction: jurRaw && jurRaw.trim() ? jurRaw.trim().toLowerCase() : 'ca-on-toronto',
    pillar: p && VALID_PILLARS.has(p) ? p : ('overview' as DashboardPillar),
    ward: !nbhdRaw && wardNum && wardNum >= 1 && wardNum <= 25 ? wardNum : null,
    neighbourhood: nbhdRaw ? nbhdRaw.trim() : null,
    geoLevel: (geoRaw === 'neighbourhood' || nbhdRaw ? 'neighbourhood' : 'ward') as GeoLevel,
    theme: themeRaw === 'light' ? ('light' as DashboardTheme) : ('dark' as DashboardTheme),
    selectedYear: validYear,
    compareYear: validCompare,
    compareArea: compareAreaRaw ? compareAreaRaw.trim() : null,
    reportCardOpen: params.get('reportCard') === '1',
  };
}

const PILLAR_TWIN_PRESETS: Partial<
  Record<DashboardPillar, Pick<TwinLaunchTarget, 'civicLayers' | 'wardOverlay' | 'enableLiveTtc'>>
> = {
  renters: { civicLayers: ['rentsafe'], wardOverlay: 'rentsafe_avg_score' },
  hospitals: { civicLayers: ['hospitals_er'] },
  education: { civicLayers: ['childcare', 'schools', 'libraries'], wardOverlay: 'childcare_spaces' },
  housing: { civicLayers: ['affordable_housing'] },
  safety: { wardOverlay: 'crime_total' },
  transit: { enableLiveTtc: true },
  roads: { wardOverlay: 'collisions' },
  parks: { wardOverlay: 'parkland_pct' },
  infrastructure: { wardOverlay: 'requests_311' },
  governance: { wardOverlay: 'requests_311' },
};

interface CivicDashboardProps {
  onSwitchToTwin?: (target?: TwinLaunchTarget) => void;
  initialShowTwinSoon?: boolean;
  theme?: DashboardTheme;
  onToggleTheme?: () => void;
}

export function CivicDashboard({
  onSwitchToTwin,
  initialShowTwinSoon = false,
  theme: controlledTheme,
  onToggleTheme: controlledToggleTheme,
}: CivicDashboardProps) {
  const init = readInitialUrl();
  const [selectedJurisdiction, setSelectedJurisdiction] = useState<string>(init.jurisdiction);
  const [internalTheme, setInternalTheme] = useState<DashboardTheme>(init.theme);
  const theme = controlledTheme ?? internalTheme;
  const [pillar, setPillar] = useState<DashboardPillar>(init.pillar);
  const [geoLevel, setGeoLevel] = useState<GeoLevel>(init.geoLevel);
  const [selectedWard, setSelectedWard] = useState<number | null>(init.ward);
  const [selectedNeighbourhood, setSelectedNeighbourhood] = useState<string | null>(init.neighbourhood);
  const [selectedYear, setSelectedYear] = useState<number | null>(init.selectedYear);
  const [compareYear, setCompareYear] = useState<number | null>(init.compareYear);
  const [compareArea, setCompareArea] = useState<string | null>(init.compareArea);
  const [provenanceOpen, setProvenanceOpen] = useState(false);
  const [twinSoonOpen, setTwinSoonOpen] = useState(initialShowTwinSoon);
  const [reportCardOpen, setReportCardOpen] = useState(init.reportCardOpen);
  const [reportCardData, setReportCardData] = useState<AreaReportCardResponse | null>(null);
  const [reportCardLoading, setReportCardLoading] = useState(false);
  const [areaCompareData, setAreaCompareData] = useState<AreaCompareResponse | null>(null);
  const [areaCompareLoading, setAreaCompareLoading] = useState(false);
  const [locateMessage, setLocateMessage] = useState<string | null>(null);
  const [dossierQuery, setDossierQuery] = useState<string | null>(null);
  const [lastLocatedCoords, setLastLocatedCoords] = useState<{ lon: number; lat: number; label: string } | null>(null);
  const [mapFocusTarget, setMapFocusTarget] = useState<CivicMapFocusTarget | null>(null);

  const twinSwitchEnabled = Boolean(onSwitchToTwin) && (SHOW_TWIN_SWITCH || Boolean(TWIN_EXTERNAL_URL));
  const isExternalTwin = Boolean(TWIN_EXTERNAL_URL) && Boolean(onSwitchToTwin);
  const twinActionAvailable = twinSwitchEnabled && (!TWIN_COMING_SOON || Boolean(TWIN_EXTERNAL_URL));

  const [meta, setMeta] = useState<DashboardMeta | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [roads, setRoads] = useState<RoadsResponse | null>(null);
  const [transit, setTransit] = useState<TransitResponse | null>(null);
  const [safety, setSafety] = useState<SafetyResponse | null>(null);
  const [housing, setHousing] = useState<HousingResponse | null>(null);
  const [climate, setClimate] = useState<ClimateResponse | null>(null);
  const [renters, setRenters] = useState<RentersResponse | null>(null);
  const [finances, setFinances] = useState<FinancesResponse | null>(null);
  const [education, setEducation] = useState<EducationResponse | null>(null);
  const [governance, setGovernance] = useState<GovernanceResponse | null>(null);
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
    if (selectedJurisdiction && selectedJurisdiction !== 'ca-on-toronto') {
      url.searchParams.set('jurisdiction', selectedJurisdiction);
    } else {
      url.searchParams.delete('jurisdiction');
    }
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
    url.searchParams.delete('reportCard');
    window.history.replaceState(null, '', url.toString());
  }, [selectedJurisdiction, pillar, selectedWard, selectedNeighbourhood, geoLevel, theme, selectedYear, compareYear, compareArea]);

  // Load metadata on jurisdiction change or manual refresh
  useEffect(() => {
    const ctrl = new AbortController();
    dashboardApi
      .getMeta(selectedJurisdiction, ctrl.signal)
      .then((res) => setMeta(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') setError(`Failed to load dashboard metadata: ${err.message}`);
      });
    return () => ctrl.abort();
  }, [selectedJurisdiction, refreshTick]);

  // Load active pillar data on filter/pillar/jurisdiction change
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    const isTor = selectedJurisdiction === 'ca-on-toronto';
    const filters = {
      jurisdiction: selectedJurisdiction,
      ward: !selectedNeighbourhood ? selectedWard : null,
      neighbourhood: isTor ? selectedNeighbourhood : null,
      yearFrom: selectedYear,
      yearTo: selectedYear,
    };

    const run = async () => {
      try {
        if (pillar === 'map') {
          return;
        } else if (pillar === 'overview') {
          setOverview(await dashboardApi.getOverview(filters, ctrl.signal));
        } else if (pillar === 'roads') {
          setRoads(await dashboardApi.getRoads(filters, ctrl.signal));
        } else if (pillar === 'transit') {
          setTransit(await dashboardApi.getTransit(filters, ctrl.signal));
        } else if (pillar === 'safety') {
          setSafety(await dashboardApi.getSafety(filters, ctrl.signal));
        } else if (pillar === 'housing') {
          setHousing(await dashboardApi.getHousing(filters, ctrl.signal));
        } else if (pillar === 'climate') {
          setClimate(await dashboardApi.getClimate(filters, ctrl.signal));
        } else if (pillar === 'renters') {
          setRenters(await dashboardApi.getRenters(filters, ctrl.signal));
        } else if (pillar === 'finances') {
          setFinances(await dashboardApi.getFinances(filters, ctrl.signal));
        } else if (pillar === 'education') {
          setEducation(await dashboardApi.getEducation(filters, ctrl.signal));
        } else if (pillar === 'governance') {
          setGovernance(await dashboardApi.getGovernance(filters, ctrl.signal));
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
  }, [selectedJurisdiction, pillar, selectedWard, selectedNeighbourhood, selectedYear, refreshTick]);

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
    setDossierQuery(null);
    setLastLocatedCoords(null);
    if (w != null) setGeoLevel('ward');
    else setCompareArea(null);
  }, []);

  const handleSelectNeighbourhood = useCallback((n: string | null) => {
    setSelectedWard(null);
    setSelectedNeighbourhood(n);
    setDossierQuery(null);
    setLastLocatedCoords(null);
    if (n) setGeoLevel('neighbourhood');
    else setCompareArea(null);
  }, []);

  const handleSelectPillar = useCallback((next: DashboardPillar) => {
    setPillar(next);
    window.scrollTo(0, 0);
  }, []);

  const handleInspectOnMap = useCallback((target: CivicMapFocusTarget) => {
    setMapFocusTarget(target);
    setReportCardOpen(false);
    setPillar('map');
    window.scrollTo(0, 0);
  }, []);

  const handleSelectJurisdiction = useCallback((nextId: string) => {
    setSelectedJurisdiction(nextId || 'ca-on-toronto');
    setSelectedWard(null);
    setSelectedNeighbourhood(null);
    setCompareArea(null);
    setCompareYear(null);
    setLocateMessage(null);
    setOverview(null);
    setRoads(null);
    setTransit(null);
    setSafety(null);
    setHousing(null);
    setClimate(null);
    setRenters(null);
    setFinances(null);
    setEducation(null);
    setGovernance(null);
    setWaste(null);
    setInfra(null);
    setHospitals(null);
    setParks(null);
  }, []);

  const handleYearChange = useCallback((yr: number | null) => {
    setSelectedYear(yr);
    if (yr == null) setCompareYear(null);
  }, []);

  const handleCompareYearsChange = useCallback((yrA: number | null, yrB: number | null) => {
    setSelectedYear(yrA);
    setCompareYear(yrB);
  }, []);

  const resolveCurrentAreaTwinTarget = useCallback(
    (override?: TwinLaunchTarget): TwinLaunchTarget => {
      const preset = PILLAR_TWIN_PRESETS[pillar] ?? {};
      const base: TwinLaunchTarget = {
        layout: '3d',
        fromPillar: pillar,
        ...preset,
      };
      if (override && override.lon != null && override.lat != null) {
        return { ...base, ...override };
      }
      if (lastLocatedCoords) {
        return {
          ...base,
          lon: lastLocatedCoords.lon,
          lat: lastLocatedCoords.lat,
          label: lastLocatedCoords.label,
          ...override,
        };
      }
      if (selectedNeighbourhood) {
        const feat = meta?.neighbourhoods_geojson?.features.find(
          (f) => f.properties.area_name.toLowerCase() === selectedNeighbourhood.toLowerCase()
        );
        if (feat?.properties) {
          return {
            ...base,
            lon: feat.properties.centroid_lon,
            lat: feat.properties.centroid_lat,
            label: feat.properties.area_name,
            ward: feat.properties.ward_number ?? undefined,
            ...override,
          };
        }
      }
      if (selectedWard != null) {
        const wObj = meta?.wards.find((w) => w.ward_number === selectedWard);
        if (wObj) {
          return {
            ...base,
            lon: wObj.centroid_lon,
            lat: wObj.centroid_lat,
            label: `Ward ${wObj.ward_number}: ${wObj.ward_name}`,
            ward: wObj.ward_number,
            ...override,
          };
        }
      }
      return { ...base, ...override };
    },
    [pillar, lastLocatedCoords, selectedNeighbourhood, selectedWard, meta]
  );

  const launchTwin = useCallback(
    (override?: TwinLaunchTarget) => {
      if (!onSwitchToTwin) return;
      if (TWIN_COMING_SOON && !TWIN_EXTERNAL_URL) {
        setTwinSoonOpen(true);
        return;
      }
      onSwitchToTwin(resolveCurrentAreaTwinTarget(override));
    },
    [onSwitchToTwin, resolveCurrentAreaTwinTarget]
  );

  const handleRefresh = useCallback(() => setRefreshTick((t) => t + 1), []);
  const handleToggleTheme = useCallback(() => {
    if (controlledToggleTheme) {
      controlledToggleTheme();
    } else {
      setInternalTheme((t) => (t === 'light' ? 'dark' : 'light'));
    }
  }, [controlledToggleTheme]);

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
                : pillar === 'climate'
                  ? (climate?.kpis ?? [])
                  : pillar === 'renters'
                    ? (renters?.kpis ?? [])
                    : pillar === 'finances'
                      ? (finances?.kpis ?? [])
                      : pillar === 'education'
                        ? (education?.kpis ?? [])
                        : pillar === 'governance'
                          ? (governance?.kpis ?? [])
                          : pillar === 'waste'
                            ? (waste?.kpis ?? [])
                      : pillar === 'infrastructure'
                        ? (infra?.kpis ?? [])
                        : pillar === 'hospitals'
                          ? (hospitals?.kpis ?? [])
                          : (parks?.kpis ?? []);
    const wardObj = meta?.wards.find((w) => w.ward_number === selectedWard);
    const jurObj =
      meta?.active_jurisdiction ??
      meta?.jurisdictions?.find((j) => j.jurisdiction_id === selectedJurisdiction);
    const scopeLabel =
      selectedJurisdiction !== 'ca-on-toronto'
        ? `${jurObj?.name ?? selectedJurisdiction}${jurObj?.province_code ? `, ${jurObj.province_code}` : ''}`
        : selectedNeighbourhood
          ? selectedNeighbourhood
          : selectedWard != null
            ? `Ward ${selectedWard}${wardObj ? `: ${wardObj.ward_name}` : ''}`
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
    selectedJurisdiction,
    overview,
    roads,
    transit,
    safety,
    housing,
    climate,
    renters,
    finances,
    education,
    governance,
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

  // Guard non-public cities from the public UI unless explicitly loaded
  const publicJurisdictions = useMemo(
    () => (meta?.jurisdictions ?? []).filter((j) => j.public_visible !== false),
    [meta?.jurisdictions]
  );
  const publicJurisdictionIds = useMemo(
    () => new Set(publicJurisdictions.map((j) => j.jurisdiction_id)),
    [publicJurisdictions]
  );

  useEffect(() => {
    if (!meta || publicJurisdictionIds.size === 0) return;
    if (!publicJurisdictionIds.has(selectedJurisdiction)) {
      setSelectedJurisdiction('ca-on-toronto');
    }
  }, [meta, publicJurisdictionIds, selectedJurisdiction]);

  const isToronto = selectedJurisdiction === 'ca-on-toronto';
  const activeJurisdiction =
    publicJurisdictions.find((j) => j.jurisdiction_id === selectedJurisdiction) ??
    meta?.jurisdictions?.find((j) => j.jurisdiction_id === selectedJurisdiction) ??
    (meta?.active_jurisdiction?.jurisdiction_id === selectedJurisdiction
      ? meta.active_jurisdiction
      : null);

  const liveOps = overview?.live_ops || meta?.live_ops || null;
  const activeWardMeta = meta?.wards.find((w) => w.ward_number === selectedWard);
  const heroScopeLabel = !isToronto
    ? `${activeJurisdiction?.name ?? selectedJurisdiction}${activeJurisdiction?.province_code ? `, ${activeJurisdiction.province_code}` : ''}`
    : selectedNeighbourhood
      ? selectedNeighbourhood
      : selectedWard != null
        ? `Ward ${selectedWard}${activeWardMeta ? `: ${activeWardMeta.ward_name}` : ''}`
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
            : pillar === 'climate'
              ? climate?.scope.note
              : pillar === 'renters'
                ? renters?.scope.note
                : pillar === 'finances'
                  ? finances?.scope.note
                  : pillar === 'education'
                    ? education?.scope.note
                    : pillar === 'governance'
                      ? governance?.scope.note
                      : pillar === 'waste'
                        ? waste?.scope.note
                  : pillar === 'infrastructure'
                    ? infra?.scope.note
                    : pillar === 'hospitals'
                      ? hospitals?.scope.note
                      : pillar === 'parks'
                        ? parks?.scope.note
                        : undefined;

  const activePillarPayload: { coverage_status?: string; coverage_notice?: CoverageNotice } | null =
    pillar === 'roads'
      ? (roads as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
      : pillar === 'transit'
        ? (transit as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
        : pillar === 'safety'
          ? (safety as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
          : pillar === 'housing'
            ? (housing as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
            : pillar === 'finances'
              ? (finances as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
              : pillar === 'education'
                ? (education as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
                : pillar === 'governance'
                  ? (governance as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
                  : pillar === 'waste'
                    ? (waste as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
              : pillar === 'infrastructure'
                ? (infra as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
                : pillar === 'hospitals'
                  ? (hospitals as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
                  : pillar === 'parks'
                    ? (parks as unknown as { coverage_status?: string; coverage_notice?: CoverageNotice } | null)
                    : null;

  return (
    <div className="cd-root" data-theme={theme}>
      <DashboardHeader
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onSwitchToTwin={twinSwitchEnabled ? () => launchTwin() : undefined}
        isExternalTwin={isExternalTwin}
        onOpenProvenance={() => setProvenanceOpen(true)}
        onExportReport={handleExportReport}
        onShareLink={handleShareLink}
        shareCopied={shareCopied}
        liveOps={liveOps}
        datasetCount={meta?.datasets.length ?? 0}
        activeJurisdiction={activeJurisdiction}
        jurisdictions={publicJurisdictions}
        onSelectJurisdiction={handleSelectJurisdiction}
        pillar={pillar}
        scopeLabel={heroScopeLabel}
        timeLabel={heroTimeLabel}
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
        onLocatedQuery={(q) => setDossierQuery(q)}
        onLocatedResult={(res, q) => {
          if (res.lon != null && res.lat != null) {
            setLastLocatedCoords({ lon: res.lon, lat: res.lat, label: res.resolved_label || q });
          } else {
            setLastLocatedCoords(null);
          }
        }}
        onRefresh={handleRefresh}
        loading={loading || compareLoading}
        hasAnnualData={pillarYearChoices.length > 0 || !meta}
        isToronto={isToronto}
        hasWards={Boolean(activeJurisdiction?.has_wards)}
        pillarCoverage={activeJurisdiction?.pillar_coverage}
        jurisdictionId={selectedJurisdiction}
        activeJurisdictionName={activeJurisdiction ? `${activeJurisdiction.name}, ${activeJurisdiction.province_code}` : undefined}
      />

      <main className="cd-main">
        <AskCivicBar
          activePillar={pillar}
          selectedJurisdiction={selectedJurisdiction}
          cityName={activeJurisdiction?.name}
          selectedWard={selectedWard}
          selectedNeighbourhood={selectedNeighbourhood}
          selectedYear={selectedYear}
          onNavigate={handleAskNavigate}
        />

        {error && <div className="cd-error-banner">{error}</div>}
        {locateMessage && (
          <div className="cd-note-banner" data-testid="locate-banner">
            <span>📍 {locateMessage}</span>
            <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              {isToronto && (
                <>
                  <button
                    type="button"
                    className="cd-btn cd-btn-accent cd-btn-sm"
                    data-testid="open-dossier-btn"
                    onClick={() => setReportCardOpen(true)}
                  >
                    Open Address Dossier
                  </button>
                  <button
                    type="button"
                    className="cd-btn cd-btn-sm"
                    data-testid="locate-view-map-btn"
                    onClick={() => {
                      if (lastLocatedCoords) {
                        handleInspectOnMap({
                          lon: lastLocatedCoords.lon,
                          lat: lastLocatedCoords.lat,
                          label: lastLocatedCoords.label,
                          ward: selectedWard,
                        });
                      } else {
                        handleSelectPillar('map');
                      }
                    }}
                  >
                    View on Civic Map
                  </button>
                  {twinActionAvailable && (
                    <button
                      type="button"
                      className="cd-btn cd-btn-sm"
                      data-testid="locate-view-3d-btn"
                      onClick={() => launchTwin()}
                    >
                      Explore in 3D
                    </button>
                  )}
                </>
              )}
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                onClick={() => setLocateMessage(null)}
              >
                Dismiss
              </button>
            </div>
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

        {meta && pillar === 'overview' && overview && !isToronto && activeJurisdiction && (
          overview.gta_ward_scorecard && overview.gta_ward_scorecard.length > 0 ? (
            <MunicipalOverviewPanel
              data={overview}
              meta={meta}
              theme={theme}
              selectedWard={selectedWard}
              onSelectWard={handleSelectWard}
              onSelectPillar={handleSelectPillar}
            />
          ) : (
            <>
              <div className="cd-kpi-grid-4">
                {overview.kpis.map((kpi) => (
                  <KpiCard key={kpi.id} kpi={kpi} pillar={kpi.pillar ?? 'climate'} onClick={() => handleSelectPillar(kpi.pillar ?? 'climate')} />
                ))}
              </div>
              <JurisdictionCoverageNotice
                pillar="overview"
                jurisdiction={activeJurisdiction}
                notice={overview.coverage_notice}
                onSelectPillar={handleSelectPillar}
                onSwitchToToronto={() => handleSelectJurisdiction('ca-on-toronto')}
              />
            </>
          )
        )}

        {meta && pillar === 'overview' && overview && isToronto && (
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
            onOpenCivicMap={() => handleSelectPillar('map')}
            onOpenTwinSoon={twinSwitchEnabled ? () => launchTwin() : undefined}
          />
        )}

        {meta && pillar === 'map' && (
          <CivicMapView
            meta={meta}
            theme={theme}
            isToronto={isToronto}
            hasWards={Boolean(activeJurisdiction?.has_wards)}
            jurisdictionId={selectedJurisdiction}
            activeJurisdictionName={
              activeJurisdiction ? `${activeJurisdiction.name}, ${activeJurisdiction.province_code}` : undefined
            }
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            focusTarget={mapFocusTarget}
            onClearFocus={() => setMapFocusTarget(null)}
            onOpenDossier={(q) => {
              setDossierQuery(q);
              setReportCardOpen(true);
            }}
            onSwitchToToronto={() => handleSelectJurisdiction('ca-on-toronto')}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}

        {meta && !isToronto && activeJurisdiction && activePillarPayload?.coverage_status === 'planned' && (
          <JurisdictionCoverageNotice
            pillar={pillar}
            jurisdiction={activeJurisdiction}
            notice={activePillarPayload.coverage_notice}
            onSelectPillar={handleSelectPillar}
            onSwitchToToronto={() => handleSelectJurisdiction('ca-on-toronto')}
          />
        )}

        {meta && isToronto && pillar === 'roads' && roads && !roads.jurisdiction && roads.annual_trend && (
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
            onInspectOnMap={handleInspectOnMap}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}
        {meta && !isToronto && pillar === 'roads' && roads && roads.coverage_status === 'live' && (
          <MunicipalRoadsCyclingView
            data={roads}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
          />
        )}

        {isToronto && pillar === 'transit' && transit && !transit.jurisdiction && <TransitView data={transit} theme={theme} />}
        {meta && !isToronto && pillar === 'transit' && transit && transit.coverage_status === 'live' && (
          <MunicipalTransitView
            data={transit}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
          />
        )}

        {meta && isToronto && pillar === 'safety' && safety && safety.coverage_status !== 'federal_provincial' && safety.by_ward && (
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
        {meta && !isToronto && pillar === 'safety' && safety && safety.coverage_status === 'federal_provincial' && (
          <StatcanSafetyMultiCityView
            data={safety}
            theme={theme}
            allowedJurisdictions={publicJurisdictionIds}
            onSelectJurisdiction={handleSelectJurisdiction}
          />
        )}

        {meta && isToronto && pillar === 'housing' && housing && housing.coverage_status !== 'federal_provincial' && housing.pipeline_by_ward && (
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
            onInspectOnMap={handleInspectOnMap}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}
        {meta && !isToronto && pillar === 'housing' && housing && housing.coverage_status === 'federal_provincial' && (
          <CmhcHousingMultiCityView
            data={housing}
            theme={theme}
            allowedJurisdictions={publicJurisdictionIds}
            onSelectJurisdiction={handleSelectJurisdiction}
          />
        )}

        {pillar === 'climate' && climate && (
          <ClimateView
            data={climate}
            theme={theme}
            allowedJurisdictions={publicJurisdictionIds}
            onSelectJurisdiction={handleSelectJurisdiction}
          />
        )}

        {meta && pillar === 'renters' && renters && (
          <RentersView
            data={renters}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            onSelectPillar={handleSelectPillar}
            onSwitchToToronto={() => handleSelectJurisdiction('ca-on-toronto')}
            onInspectOnMap={handleInspectOnMap}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}

        {meta && isToronto && pillar === 'finances' && finances && finances.coverage_status === 'live' && (
          <FinancesView data={finances} theme={theme} />
        )}
        {meta && !isToronto && pillar === 'finances' && finances && finances.coverage_status === 'federal_provincial' && (
          <OntarioFinancesMultiCityView
            data={finances}
            theme={theme}
            allowedJurisdictions={publicJurisdictionIds}
            onSelectJurisdiction={handleSelectJurisdiction}
          />
        )}

        {meta && isToronto && pillar === 'education' && education && education.centres_table && (
          <EducationView
            data={education}
            meta={meta}
            theme={theme}
            geoLevel={geoLevel}
            onGeoLevelChange={setGeoLevel}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
            selectedNeighbourhood={selectedNeighbourhood}
            onSelectNeighbourhood={handleSelectNeighbourhood}
            onInspectOnMap={handleInspectOnMap}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}
        {meta && !isToronto && pillar === 'education' && education && education.coverage_status === 'live' && (
          <MunicipalEducationLibrariesView
            data={education}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
          />
        )}

        {meta && isToronto && pillar === 'governance' && governance && (
          <GovernanceView
            data={governance}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
          />
        )}

        {meta && isToronto && pillar === 'waste' && waste && (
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

        {meta && isToronto && pillar === 'infrastructure' && infra && infra.capital_by_program && (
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
        {meta && !isToronto && pillar === 'infrastructure' && infra && infra.coverage_status === 'live' && (
          <MunicipalInfra311View
            data={infra}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
          />
        )}

        {meta && isToronto && pillar === 'hospitals' && hospitals && hospitals.coverage_status !== 'federal_provincial' && hospitals.by_ward && (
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
            onInspectOnMap={handleInspectOnMap}
            onInspectIn3D={twinActionAvailable ? (t) => launchTwin({ ...t, layout: '3d' }) : undefined}
          />
        )}
        {meta && !isToronto && pillar === 'hospitals' && hospitals && hospitals.coverage_status === 'federal_provincial' && (
          <OntarioHospitalsMultiCityView
            data={hospitals}
            theme={theme}
            allowedJurisdictions={publicJurisdictionIds}
            onSelectJurisdiction={handleSelectJurisdiction}
          />
        )}

        {meta && isToronto && pillar === 'parks' && parks && parks.top_species && (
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
        {meta && !isToronto && pillar === 'parks' && parks && parks.coverage_status === 'live' && (
          <MunicipalParksWardView
            data={parks}
            meta={meta}
            theme={theme}
            selectedWard={selectedWard}
            onSelectWard={handleSelectWard}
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
        initialDossierQuery={
          dossierQuery ??
          selectedNeighbourhood ??
          (selectedWard != null ? `Ward ${selectedWard}` : 'Ward 10')
        }
        onViewOnMap={(target) => handleInspectOnMap(target)}
        onExploreIn3D={
          twinActionAvailable
            ? (target) => {
                setReportCardOpen(false);
                launchTwin(target);
              }
            : undefined
        }
        onClose={() => setReportCardOpen(false)}
      />

      {twinSoonOpen && <TwinComingSoonModal onClose={() => setTwinSoonOpen(false)} />}
    </div>
  );
}
