/**
 * Toronto Civic Operations Dashboard — Main Orchestrator
 * Combines Overview + 6 Official-Data Pillars, Theme Toggle, Cross-Filtering & URL Sync.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useCallback, useEffect, useState } from 'react';
import { dashboardApi } from './dashboardApi';
import { DashboardFilterBar } from './DashboardFilterBar';
import { DashboardHeader } from './DashboardHeader';
import type {
  DashboardMeta,
  DashboardPillar,
  DashboardTheme,
  GeoLevel,
  HospitalsResponse,
  InfrastructureResponse,
  OverviewResponse,
  ParksResponse,
  RoadsResponse,
  TransitResponse,
  WasteResponse,
} from './dashboardTypes';
import { HospitalsView } from './HospitalsView';
import { InfrastructureView } from './InfrastructureView';
import { OverviewView } from './OverviewView';
import { ParksView } from './ParksView';
import { ProvenanceModal } from './ProvenanceModal';
import { RoadsView } from './RoadsView';
import { TransitView } from './TransitView';
import { WasteView } from './WasteView';

const VALID_PILLARS = new Set<DashboardPillar>([
  'overview',
  'roads',
  'transit',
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
  return {
    pillar: p && VALID_PILLARS.has(p) ? p : ('overview' as DashboardPillar),
    ward: !nbhdRaw && wardNum && wardNum >= 1 && wardNum <= 25 ? wardNum : null,
    neighbourhood: nbhdRaw ? nbhdRaw.trim() : null,
    geoLevel: (geoRaw === 'neighbourhood' || nbhdRaw ? 'neighbourhood' : 'ward') as GeoLevel,
    theme: themeRaw === 'dark' ? ('dark' as DashboardTheme) : ('light' as DashboardTheme),
  };
}

interface CivicDashboardProps {
  onSwitchToTwin: () => void;
}

export function CivicDashboard({ onSwitchToTwin }: CivicDashboardProps) {
  const init = readInitialUrl();
  const [theme, setTheme] = useState<DashboardTheme>(init.theme);
  const [pillar, setPillar] = useState<DashboardPillar>(init.pillar);
  const [geoLevel, setGeoLevel] = useState<GeoLevel>(init.geoLevel);
  const [selectedWard, setSelectedWard] = useState<number | null>(init.ward);
  const [selectedNeighbourhood, setSelectedNeighbourhood] = useState<string | null>(init.neighbourhood);
  const [yearFrom, setYearFrom] = useState<number | null>(null);
  const [yearTo, setYearTo] = useState<number | null>(null);
  const [provenanceOpen, setProvenanceOpen] = useState(false);

  const [meta, setMeta] = useState<DashboardMeta | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [roads, setRoads] = useState<RoadsResponse | null>(null);
  const [transit, setTransit] = useState<TransitResponse | null>(null);
  const [waste, setWaste] = useState<WasteResponse | null>(null);
  const [infra, setInfra] = useState<InfrastructureResponse | null>(null);
  const [hospitals, setHospitals] = useState<HospitalsResponse | null>(null);
  const [parks, setParks] = useState<ParksResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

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
    window.history.replaceState(null, '', url.toString());
  }, [pillar, selectedWard, selectedNeighbourhood, geoLevel, theme]);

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
      yearFrom,
      yearTo,
    };

    const run = async () => {
      try {
        if (pillar === 'overview') {
          setOverview(await dashboardApi.getOverview(filters, ctrl.signal));
        } else if (pillar === 'roads') {
          setRoads(await dashboardApi.getRoads(filters, ctrl.signal));
        } else if (pillar === 'transit') {
          setTransit(await dashboardApi.getTransit(filters, ctrl.signal));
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
  }, [pillar, selectedWard, selectedNeighbourhood, yearFrom, yearTo, refreshTick]);

  const handleSelectWard = useCallback((w: number | null) => {
    setSelectedNeighbourhood(null);
    setSelectedWard(w);
    if (w != null) setGeoLevel('ward');
  }, []);

  const handleSelectNeighbourhood = useCallback((n: string | null) => {
    setSelectedWard(null);
    setSelectedNeighbourhood(n);
    if (n) setGeoLevel('neighbourhood');
  }, []);

  const handleSelectPillar = useCallback((next: DashboardPillar) => {
    setPillar(next);
    window.scrollTo(0, 0);
  }, []);

  const handleRefresh = useCallback(() => setRefreshTick((t) => t + 1), []);
  const handleToggleTheme = useCallback(() => setTheme((t) => (t === 'light' ? 'dark' : 'light')), []);

  const liveOps = overview?.live_ops || meta?.live_ops || null;
  const activeScopeNote =
    pillar === 'overview'
      ? overview?.scope.note
      : pillar === 'roads'
        ? roads?.scope.note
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
        onSwitchToTwin={onSwitchToTwin}
        onOpenProvenance={() => setProvenanceOpen(true)}
        liveOps={liveOps}
        datasetCount={meta?.datasets.length ?? 0}
      />

      <DashboardFilterBar
        activePillar={pillar}
        onSelectPillar={handleSelectPillar}
        wards={meta?.wards ?? []}
        neighbourhoods={meta?.neighbourhood_items ?? []}
        selectedWard={selectedWard}
        onSelectWard={handleSelectWard}
        selectedNeighbourhood={selectedNeighbourhood}
        onSelectNeighbourhood={handleSelectNeighbourhood}
        yearFrom={yearFrom}
        yearTo={yearTo}
        onYearChange={(f, t) => {
          setYearFrom(f);
          setYearTo(t);
        }}
        onRefresh={handleRefresh}
        loading={loading}
      />

      <main className="cd-main">
        {error && <div className="cd-error-banner">{error}</div>}
        {activeScopeNote && (
          <div className="cd-note-banner" data-testid="scope-note-banner">
            ℹ️ {activeScopeNote}
          </div>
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

      <ProvenanceModal
        open={provenanceOpen}
        datasets={meta?.datasets ?? []}
        onClose={() => setProvenanceOpen(false)}
      />
    </div>
  );
}
