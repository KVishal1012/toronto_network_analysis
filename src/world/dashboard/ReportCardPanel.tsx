/**
 * Ward / Neighbourhood Civic Report Card & Unified Address Dossier Modal.
 * Displays Nearby Services Briefing (Hospital ER wait, Library, Childcare/CWELCC,
 * Schools, RentSafeTO buildings) + 13-Domain Ward / 11-Domain Neighbourhood Scorecard.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { Award, BookOpen, Box, Building2, GraduationCap, HeartPulse, Loader2, Map as MapIcon, MapPin, Printer, Search, Users, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { TWIN_COMING_SOON, TWIN_EXTERNAL_URL } from '../edition';
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { FUTURISTIC_COLORS, getTooltipStyle } from './chartFormat';
import { dashboardApi } from './dashboardApi';
import type {
  AddressDossierResponse,
  AreaReportCardResponse,
  DashboardTheme,
} from './dashboardTypes';

interface ReportCardPanelProps {
  open: boolean;
  data: AreaReportCardResponse | null;
  loading: boolean;
  theme: DashboardTheme;
  initialDossierQuery?: string;
  onViewOnMap?: (target: { lon: number; lat: number; label: string; ward?: number | null }) => void;
  onExploreIn3D?: (target: { lon: number; lat: number; label: string; layout: '3d' }) => void;
  onClose: () => void;
}

export function ReportCardPanel({
  open,
  data,
  loading,
  theme,
  initialDossierQuery,
  onViewOnMap,
  onExploreIn3D,
  onClose,
}: ReportCardPanelProps) {
  const [dossierInput, setDossierInput] = useState(initialDossierQuery || 'Ward 10');
  const [dossierData, setDossierData] = useState<AddressDossierResponse | null>(null);
  const [dossierLoading, setDossierLoading] = useState(false);
  const [dossierError, setDossierError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const seed = (initialDossierQuery || data?.area_label || 'Ward 10').trim();
    setDossierInput(seed);
    const ctrl = new AbortController();
    setDossierLoading(true);
    setDossierError(null);
    dashboardApi
      .getAddressDossier(seed, ctrl.signal)
      .then((res) => setDossierData(res))
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setDossierError(err?.message || 'Unable to load nearby services dossier.');
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setDossierLoading(false);
      });
    return () => ctrl.abort();
  }, [open, initialDossierQuery, data?.area_label]);

  const runDossierLookup = async () => {
    const q = dossierInput.trim();
    if (!q || dossierLoading) return;
    setDossierLoading(true);
    setDossierError(null);
    try {
      const res = await dashboardApi.getAddressDossier(q);
      setDossierData(res);
    } catch (err) {
      const e = err as { message?: string };
      setDossierError(e?.message || 'Unable to look up address dossier.');
    } finally {
      setDossierLoading(false);
    }
  };

  if (!open) return null;
  const tooltipStyle = getTooltipStyle(theme);
  const activeCard = (dossierData?.matched && dossierData.report_card) ? dossierData.report_card : data;

  const radarData =
    activeCard?.metrics
      .filter((m) => m.higher_is_better !== null)
      .map((m) => ({
        subject: m.label.split('(')[0].trim().slice(0, 18),
        score: m.percentile,
        baseline: 50,
      })) ?? [];

  const handlePrint = () => {
    window.print();
  };

  const nearby = dossierData?.matched ? dossierData.nearby : null;
  const anchorLabel =
    nearby?.anchor_source === 'address'
      ? 'Exact address coordinates'
      : nearby?.anchor_source === 'neighbourhood_centroid'
        ? 'Neighbourhood centre'
        : nearby?.anchor_source === 'ward_centroid'
          ? 'Ward centre'
          : null;

  return (
    <div className="cd-modal-backdrop" role="dialog" aria-modal="true" onClick={onClose}>
      <div
        className="cd-modal cd-report-card-modal"
        data-testid="report-card-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cd-modal-header">
          <div>
            <h2>
              <Award size={18} style={{ verticalAlign: '-3px', marginRight: 7, color: FUTURISTIC_COLORS.cyan }} />
              {activeCard
                ? `Civic Report Card & Address Dossier: ${activeCard.area_label}`
                : 'Loading Civic Report Card…'}
            </h2>
            {activeCard && (
              <div style={{ fontSize: 12, color: 'var(--cd-text-subtle)', marginTop: 2 }}>
                {activeCard.metrics.length}-Domain Scorecard · Compared against all {activeCard.total_areas}{' '}
                {activeCard.level === 'neighbourhood' ? 'Toronto Neighbourhoods' : 'Toronto Wards'} · Area{' '}
                {activeCard.area_km2} km²
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="cd-btn cd-btn-accent" onClick={handlePrint}>
              <Printer size={13} /> Print / PDF
            </button>
            <button type="button" className="cd-btn" onClick={onClose}>
              <X size={13} /> Close
            </button>
          </div>
        </div>

        <div className="cd-modal-body">
          {/* Unified Toronto Address Dossier Bar */}
          <form
            className="cd-dossier-search"
            onSubmit={(e) => {
              e.preventDefault();
              runDossierLookup();
            }}
          >
            <MapPin size={15} style={{ color: FUTURISTIC_COLORS.cyan, flexShrink: 0 }} />
            <input
              type="text"
              className="cd-dossier-input"
              data-testid="dossier-query-input"
              aria-label="Enter any Toronto address, postal code, intersection, or neighbourhood for a full nearby dossier"
              placeholder="Enter Toronto address (100 Queen St W), postal (M5V), or neighbourhood…"
              value={dossierInput}
              onChange={(e) => setDossierInput(e.target.value)}
            />
            <button
              type="submit"
              className="cd-btn cd-btn-accent"
              data-testid="dossier-submit-btn"
              disabled={dossierLoading || !dossierInput.trim()}
            >
              {dossierLoading ? <Loader2 size={13} className="cd-spin-icon" /> : <Search size={13} />}
              Lookup Address Dossier
            </button>
          </form>

          {dossierError && <div className="cd-error-banner">{dossierError}</div>}
          {dossierData && !dossierData.matched && (
            <div className="cd-note-banner">{dossierData.message}</div>
          )}

          {nearby && (
            <section className="cd-dossier-section" data-testid="address-dossier-briefing">
              <div className="cd-dossier-section-head">
                <div>
                  <h3>
                    Nearby Services &amp; Building Briefing:{' '}
                    <span>{dossierData?.location.resolved_label || dossierData?.query}</span>
                  </h3>
                  <p>
                    {dossierData?.location.neighbourhood_name
                      ? `Neighbourhood: ${dossierData.location.neighbourhood_name}`
                      : ''}
                    {dossierData?.location.ward_number != null
                      ? ` · Ward ${dossierData.location.ward_number}${dossierData.location.ward_name ? ` (${dossierData.location.ward_name})` : ''}`
                      : ''}
                    {anchorLabel ? ` · Measured from ${anchorLabel.toLowerCase()}` : ''}
                  </p>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  {anchorLabel && <span className="cd-badge info">{anchorLabel}</span>}
                  {onViewOnMap && (
                    <button
                      type="button"
                      className="cd-btn cd-btn-accent cd-btn-sm"
                      data-testid="dossier-view-map-btn"
                      onClick={() =>
                        onViewOnMap({
                          lon: nearby.anchor_lon,
                          lat: nearby.anchor_lat,
                          label: dossierData?.location.resolved_label || dossierData?.query || 'Toronto Site',
                          ward: dossierData?.location.ward_number ?? null,
                        })
                      }
                    >
                      <MapIcon size={12} /> View on Civic Map
                    </button>
                  )}
                  {onExploreIn3D && (!TWIN_COMING_SOON || Boolean(TWIN_EXTERNAL_URL)) && (
                    <button
                      type="button"
                      className="cd-btn cd-btn-sm"
                      data-testid="dossier-explore-3d-btn"
                      onClick={() =>
                        onExploreIn3D({
                          lon: nearby.anchor_lon,
                          lat: nearby.anchor_lat,
                          label: dossierData?.location.resolved_label || dossierData?.query || 'Toronto Site',
                          layout: '3d',
                        })
                      }
                    >
                      <Box size={12} /> Explore in 3D
                    </button>
                  )}
                </div>
              </div>

              <div className="cd-dossier-grid">
                <div className="cd-dossier-card">
                  <div className="cd-dossier-card-head">
                    <HeartPulse size={14} style={{ color: '#f43f5e' }} />
                    <span>Nearest Hospital &amp; ER Wait</span>
                  </div>
                  {nearby.nearest_er ? (
                    <>
                      <div className="cd-dossier-card-title">{nearby.nearest_er.name}</div>
                      <div className="cd-dossier-card-stat">
                        {nearby.nearest_er.distance_km} km away ·{' '}
                        {nearby.nearest_er.pia_mean_hrs != null
                          ? `${nearby.nearest_er.pia_mean_hrs} hrs doctor wait`
                          : 'Wait time pending'}
                      </div>
                      <div className="cd-dossier-card-sub">
                        {nearby.nearest_er.admit_mean_hrs != null
                          ? `Admitted stay avg: ${nearby.nearest_er.admit_mean_hrs} hrs`
                          : 'Provincial reporting ED'}
                        {nearby.nearest_er.latest_period ? ` (${nearby.nearest_er.latest_period})` : ''}
                        {nearby.nearest_hospital &&
                        nearby.nearest_hospital.name !== nearby.nearest_er.name
                          ? ` · Closest hospital site: ${nearby.nearest_hospital.name} (${nearby.nearest_hospital.distance_km} km)`
                          : ''}
                      </div>
                    </>
                  ) : (
                    <div className="cd-dossier-card-sub">No hospital ER match found near this location.</div>
                  )}
                </div>

                <div className="cd-dossier-card">
                  <div className="cd-dossier-card-head">
                    <BookOpen size={14} style={{ color: FUTURISTIC_COLORS.cyan }} />
                    <span>Nearest Public Library</span>
                  </div>
                  {nearby.nearest_library ? (
                    <>
                      <div className="cd-dossier-card-title">{nearby.nearest_library.branch_name}</div>
                      <div className="cd-dossier-card-stat">
                        {nearby.nearest_library.distance_km} km away · {nearby.nearest_library.tier}
                      </div>
                      <div className="cd-dossier-card-sub">
                        {nearby.nearest_library.address}
                        {nearby.libraries_top3.length > 1
                          ? ` · Also nearby: ${nearby.libraries_top3
                              .slice(1, 3)
                              .map((b) => `${b.branch_name} (${b.distance_km} km)`)
                              .join(', ')}`
                          : ''}
                      </div>
                    </>
                  ) : (
                    <div className="cd-dossier-card-sub">No Toronto Public Library branch data available.</div>
                  )}
                </div>

                <div className="cd-dossier-card">
                  <div className="cd-dossier-card-head">
                    <Users size={14} style={{ color: '#10b981' }} />
                    <span>Childcare within 1.5 km</span>
                  </div>
                  <div className="cd-dossier-card-title">
                    {nearby.childcare_1500m.centres_count.toLocaleString()} centres ·{' '}
                    {nearby.childcare_1500m.total_spaces.toLocaleString()} spaces
                  </div>
                  <div className="cd-dossier-card-stat">
                    {nearby.childcare_1500m.cwelcc_centres} centres in $10/day CWELCC ({nearby.childcare_1500m.cwelcc_spaces.toLocaleString()} spaces)
                  </div>
                  <div className="cd-dossier-card-sub">
                    {nearby.childcare_1500m.closest.length > 0
                      ? `Closest: ${nearby.childcare_1500m.closest
                          .slice(0, 2)
                          .map((c) => `${c.name} (${c.distance_km} km)`)
                          .join(' · ')}`
                      : 'No licensed childcare centres inside 1.5 km radius.'}
                  </div>
                </div>

                <div className="cd-dossier-card">
                  <div className="cd-dossier-card-head">
                    <GraduationCap size={14} style={{ color: '#a855f7' }} />
                    <span>Schools within 1.5 km</span>
                  </div>
                  <div className="cd-dossier-card-title">
                    {nearby.schools_1500m.count.toLocaleString()} schools nearby
                  </div>
                  <div className="cd-dossier-card-stat">
                    {Object.entries(nearby.schools_1500m.by_level).length > 0
                      ? Object.entries(nearby.schools_1500m.by_level)
                          .slice(0, 3)
                          .map(([lvl, cnt]) => `${cnt} ${lvl}`)
                          .join(' · ')
                      : 'No schools recorded inside 1.5 km'}
                  </div>
                  <div className="cd-dossier-card-sub">
                    {nearby.schools_1500m.closest.length > 0
                      ? `Closest: ${nearby.schools_1500m.closest
                          .slice(0, 2)
                          .map((s) => `${s.name} (${s.distance_km} km)`)
                          .join(' · ')}`
                      : 'Public, Catholic & private school directory.'}
                  </div>
                </div>

                <div className="cd-dossier-card">
                  <div className="cd-dossier-card-head">
                    <Building2 size={14} style={{ color: '#fbbf24' }} />
                    <span>RentSafeTO Buildings (500 m)</span>
                  </div>
                  {nearby.rentsafe_500m.exact_building ? (
                    <>
                      <div className="cd-dossier-card-title">
                        Matched: {nearby.rentsafe_500m.exact_building.site_address}
                      </div>
                      <div className="cd-dossier-card-stat">
                        Score: {nearby.rentsafe_500m.exact_building.current_score ?? '—'}% ·{' '}
                        {nearby.rentsafe_500m.exact_building.confirmed_units ?? '—'} units
                      </div>
                      <div className="cd-dossier-card-sub">
                        {nearby.rentsafe_500m.count} evaluated buildings within 500 m (avg{' '}
                        {nearby.rentsafe_500m.avg_score ?? '—'}%)
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="cd-dossier-card-title">
                        {nearby.rentsafe_500m.count.toLocaleString()} evaluated buildings
                      </div>
                      <div className="cd-dossier-card-stat">
                        Avg score: {nearby.rentsafe_500m.avg_score != null ? `${nearby.rentsafe_500m.avg_score}%` : '—'} ·{' '}
                        {nearby.rentsafe_500m.below_65_count} below 65%
                      </div>
                      <div className="cd-dossier-card-sub">
                        {nearby.rentsafe_500m.closest.length > 0
                          ? `Closest: ${nearby.rentsafe_500m.closest
                              .slice(0, 2)
                              .map((b) => `${b.site_address} (${b.current_score ?? '—'}%)`)
                              .join(' · ')}`
                          : 'No RentSafeTO apartment evaluations within 500 m.'}
                      </div>
                    </>
                  )}
                </div>
              </div>
            </section>
          )}

          {loading && !activeCard ? (
            <div style={{ padding: 24, color: 'var(--cd-text-muted)' }}>
              Calculating cross-pillar ranks and percentiles…
            </div>
          ) : activeCard ? (
            <div className="cd-rc-layout">
              <div className="cd-rc-top">
                <div className="cd-rc-score-box">
                  <div className="cd-rc-score-label">COMPOSITE CIVIC PERCENTILE</div>
                  <div className="cd-rc-score-num">{activeCard.overall_score}<span>/100</span></div>
                  <p className="cd-rc-score-sub">
                    Average relative percentile across {activeCard.metrics.length} scored safety, mobility,
                    housing, renters, childcare, library, healthcare, and green-space metrics (higher = stronger relative performance).
                  </p>
                  {activeCard.strengths.length > 0 && (
                    <div className="cd-rc-tags">
                      <span className="cd-rc-tag-head">Top Strengths:</span>
                      {activeCard.strengths.map((s) => (
                        <span key={s} className="cd-badge low">{s}</span>
                      ))}
                    </div>
                  )}
                  {activeCard.watch_areas.length > 0 && (
                    <div className="cd-rc-tags">
                      <span className="cd-rc-tag-head">Priority Watch:</span>
                      {activeCard.watch_areas.map((w) => (
                        <span key={w} className="cd-badge medium">{w}</span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="cd-rc-radar">
                  <ResponsiveContainer width="100%" height={250}>
                    <RadarChart data={radarData} cx="50%" cy="50%" outerRadius="72%">
                      <PolarGrid stroke="var(--cd-border-strong)" />
                      <PolarAngleAxis
                        dataKey="subject"
                        tick={{ fill: 'var(--cd-text-muted)', fontSize: 10 }}
                      />
                      <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                      <Radar
                        name="Toronto Median (50th)"
                        dataKey="baseline"
                        stroke="#64748b"
                        strokeDasharray="4 4"
                        fill="transparent"
                      />
                      <Radar
                        name={activeCard.area_label}
                        dataKey="score"
                        stroke={FUTURISTIC_COLORS.cyan}
                        strokeWidth={2.2}
                        fill={FUTURISTIC_COLORS.cyan}
                        fillOpacity={0.28}
                      />
                      <Tooltip {...tooltipStyle} />
                    </RadarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="cd-rc-grid">
                {activeCard.metrics.map((m) => (
                  <div key={m.id} className="cd-rc-metric-card">
                    <div className="cd-rc-metric-head">
                      <span className="cd-rc-metric-label">{m.label}</span>
                      <span className="cd-rc-rank-pill">
                        #{m.rank} / {m.total_areas}
                      </span>
                    </div>
                    <div className="cd-rc-metric-val">{m.display_value}</div>
                    <div className="cd-rc-bar-track">
                      <div
                        className="cd-rc-bar-fill"
                        style={{ width: `${Math.max(6, m.percentile)}%` }}
                      />
                    </div>
                    <div className="cd-rc-metric-foot">
                      <span>Toronto Avg: {m.display_avg}</span>
                      <span>{m.note}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div style={{ padding: 24, color: 'var(--cd-text-muted)' }}>
              No report card data available for the selected area.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
