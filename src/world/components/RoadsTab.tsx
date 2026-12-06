/**
 * Roads & Mobility Tab:
 *   - Closures (normalized City of Toronto Road Restrictions)
 *   - Traffic Cams (live Toronto RESCU intersection snapshots)
 *   - Live TTC (official Bustime GTFS-RT vehicles & service alerts)
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useState } from 'react';
import { worldApi } from '../api';
import { exportRowsToCsv } from '../csvExport';
import { impactPillClass } from '../humanize';
import type {
  CivicRoadRestrictionRow,
  CivicRoadRestrictionsResponse,
  CivicSummary,
  LiveTtcFeedResponse,
  LiveTtcVehicleRow,
  SelectedEntity,
  TrafficCameraRow,
  TrafficCamerasResponse,
} from '../types';

export type RoadsSubTab = 'closures' | 'cameras' | 'ttc';

interface RoadsTabProps {
  civicSummary: CivicSummary | null;
  roadsData: CivicRoadRestrictionsResponse | null;
  roadsSubTab: RoadsSubTab;
  roadQuery: string;
  roadImpact: string;
  roadSource: string;
  roadMapBoundsOnly: boolean;
  trafficCamerasData: TrafficCamerasResponse | null;
  camQuery: string;
  liveTtcData: LiveTtcFeedResponse | null;
  ttcRouteFilter: string;
  selectedEntity: SelectedEntity | null;
  onChangeSubTab: (sub: RoadsSubTab) => void;
  onChangeQuery: (value: string) => void;
  onChangeImpact: (value: string) => void;
  onChangeSource: (value: string) => void;
  onChangeBoundsOnly: (value: boolean) => void;
  onChangeCamQuery: (value: string) => void;
  onChangeTtcRoute: (value: string) => void;
  onRefreshLiveTtc: () => void;
  onClickRow: (row: CivicRoadRestrictionRow) => void;
  onClickCamera: (cam: TrafficCameraRow) => void;
  onClickVehicle: (veh: LiveTtcVehicleRow) => void;
}

export function RoadsTab({
  civicSummary,
  roadsData,
  roadsSubTab,
  roadQuery,
  roadImpact,
  roadSource,
  roadMapBoundsOnly,
  trafficCamerasData,
  camQuery,
  liveTtcData,
  ttcRouteFilter,
  selectedEntity,
  onChangeSubTab,
  onChangeQuery,
  onChangeImpact,
  onChangeSource,
  onChangeBoundsOnly,
  onChangeCamQuery,
  onChangeTtcRoute,
  onRefreshLiveTtc,
  onClickRow,
  onClickCamera,
  onClickVehicle,
}: RoadsTabProps) {
  const sourceCategories = civicSummary?.facets.road_source_categories ?? [];
  const [selectedCam, setSelectedCam] = useState<TrafficCameraRow | null>(null);
  const [camCacheBust, setCamCacheBust] = useState<number>(() => Date.now());
  const [camImageFailed, setCamImageFailed] = useState(false);

  const activeCamera = selectedCam ?? trafficCamerasData?.rows[0] ?? null;

  return (
    <>
      <div className="tab-intro-banner">
        Track active street closures, official Toronto RESCU intersection cameras, and live TTC buses &amp; service
        alerts.
      </div>

      <div className="wb-filter-bar">
        <div className="segmented-group subtab-seg-3 full-width-seg" role="tablist" aria-label="Mobility views">
          <button
            type="button"
            className={roadsSubTab === 'closures' ? 'seg-btn active' : 'seg-btn'}
            onClick={() => onChangeSubTab('closures')}
          >
            Closures ({roadsData?.total_matching ?? civicSummary?.counts.road_restrictions_citywide ?? 2489})
          </button>
          <button
            type="button"
            className={roadsSubTab === 'cameras' ? 'seg-btn active' : 'seg-btn'}
            onClick={() => onChangeSubTab('cameras')}
          >
            Traffic Cams ({trafficCamerasData?.total ?? civicSummary?.counts.traffic_cameras ?? 15})
          </button>
          <button
            type="button"
            className={roadsSubTab === 'ttc' ? 'seg-btn active' : 'seg-btn'}
            onClick={() => onChangeSubTab('ttc')}
          >
            Live TTC ({liveTtcData?.total_vehicles ?? 0})
          </button>
        </div>

        {roadsSubTab === 'closures' && (
          <>
            <div className="wb-header-row">
              <span className="wb-count-copy">
                <strong>{roadsData?.total_matching.toLocaleString() ?? '—'}</strong> restrictions (
                {roadsData?.impact_counts.High ?? 0} High)
              </span>
              <button
                type="button"
                className="mini-btn"
                disabled={!roadsData?.rows.length}
                onClick={() =>
                  roadsData &&
                  exportRowsToCsv(
                    'toronto-road-restrictions.csv',
                    [
                      { key: 'road', header: 'Road' },
                      { key: 'name', header: 'Location' },
                      { key: 'max_impact', header: 'Impact' },
                      { key: 'source_category', header: 'Category' },
                      { key: 'source', header: 'Agency / Source' },
                      { key: 'contractor', header: 'Contractor' },
                      { key: 'schedule', header: 'Schedule' },
                      { key: 'directions_affected', header: 'Directions' },
                      { key: 'description', header: 'Description' },
                    ],
                    roadsData.rows
                  )
                }
              >
                Export CSV
              </button>
            </div>
            <input
              type="search"
              className="civic-input"
              placeholder="Filter by street, intersection, or contractor…"
              value={roadQuery}
              onChange={(e) => onChangeQuery(e.target.value)}
            />
            <div className="filter-grid-2">
              <select className="civic-select" value={roadImpact} onChange={(e) => onChangeImpact(e.target.value)}>
                <option value="">All Impacts ({civicSummary?.counts.road_restrictions_citywide ?? 2489})</option>
                <option value="High">High Impact Only</option>
                <option value="Medium">Medium Impact Only</option>
                <option value="Low">Low Impact Only</option>
              </select>
              <select className="civic-select" value={roadSource} onChange={(e) => onChangeSource(e.target.value)}>
                <option value="">All Categories</option>
                {sourceCategories.map((cat) => (
                  <option key={cat.value} value={cat.value}>
                    {cat.value} ({cat.count})
                  </option>
                ))}
              </select>
            </div>
            <label className="checkbox-inline">
              <input
                type="checkbox"
                checked={roadMapBoundsOnly}
                onChange={(e) => onChangeBoundsOnly(e.target.checked)}
              />
              <span>Current map area</span>
            </label>
          </>
        )}

        {roadsSubTab === 'cameras' && (
          <>
            <div className="wb-header-row">
              <span className="wb-count-copy">
                <strong>{trafficCamerasData?.returned ?? 0}</strong> of {trafficCamerasData?.total ?? 0} RESCU cameras
              </span>
              {activeCamera && (
                <button
                  type="button"
                  className="mini-btn"
                  onClick={() => {
                    setCamImageFailed(false);
                    setCamCacheBust(Date.now());
                  }}
                >
                  Refresh Snapshot
                </button>
              )}
            </div>
            <input
              type="search"
              className="civic-input"
              placeholder="Search intersection (e.g. Yonge, Eglinton, King)…"
              value={camQuery}
              onChange={(e) => onChangeCamQuery(e.target.value)}
            />
          </>
        )}

        {roadsSubTab === 'ttc' && (
          <>
            <div className="wb-header-row">
              <span
                className={
                  liveTtcData?.live_status === 'live'
                    ? 'live-status-pill is-live'
                    : 'live-status-pill is-fallback'
                }
              >
                {liveTtcData?.live_status === 'live' ? 'LIVE GTFS-RT' : 'UPSTREAM OFFLINE'}
              </span>
              <button type="button" className="mini-btn" onClick={onRefreshLiveTtc}>
                Refresh Now
              </button>
            </div>
            <p className="record-desc" style={{ margin: 0 }}>
              {liveTtcData?.status_message || 'Connecting to official TTC Bustime GTFS-RT feeds…'}
            </p>
            <select
              aria-label="Filter live TTC route"
              className="civic-select"
              value={ttcRouteFilter}
              onChange={(e) => onChangeTtcRoute(e.target.value)}
            >
              <option value="">All Active Routes ({liveTtcData?.total_vehicles ?? 0} vehicles)</option>
              {liveTtcData?.top_routes.map((rt) => (
                <option key={rt.route_id} value={rt.route_id}>
                  Route {rt.route_id} ({rt.count} vehicles)
                </option>
              ))}
            </select>
          </>
        )}
      </div>

      <div className="wb-scroll-list">
        {roadsSubTab === 'closures' &&
          roadsData?.rows.map((rr) => (
            <button
              key={rr.id}
              type="button"
              className={
                selectedEntity?.kind === 'restriction' && selectedEntity.data.id === rr.id
                  ? 'record-card selected'
                  : 'record-card'
              }
              onClick={() => onClickRow(rr)}
            >
              <div className="record-card-top">
                <span className="record-title">{rr.road}</span>
                <span className={impactPillClass(rr.max_impact)}>{rr.max_impact}</span>
              </div>
              <div className="record-meta">
                <span>{rr.name}</span>
              </div>
              <div className="record-meta">
                <span>{rr.source_category || rr.source}</span>
                <span>&middot; {rr.schedule}</span>
              </div>
            </button>
          ))}

        {roadsSubTab === 'cameras' && (
          <>
            {activeCamera && (
              <div className="camera-preview-box">
                <div className="wb-header-row">
                  <strong>{activeCamera.name}</strong>
                  <span className="pill pill-blue">Cam #{activeCamera.number}</span>
                </div>
                {camImageFailed ? (
                  <div className="camera-fallback-note">
                    Live JPEG feed temporarily unreachable from opendata.toronto.ca — coordinates &amp; camera ID verified
                    in PostGIS.
                  </div>
                ) : (
                  <img
                    className="camera-snapshot-img"
                    src={worldApi.getTrafficCameraSnapshotUrl(activeCamera.camera_id, camCacheBust)}
                    alt={`Live Toronto RESCU traffic camera at ${activeCamera.name}`}
                    onError={() => setCamImageFailed(true)}
                  />
                )}
                <div className="inline-actions">
                  <button
                    type="button"
                    className="mini-btn active"
                    onClick={() => onClickCamera(activeCamera)}
                  >
                    Fly to Intersection
                  </button>
                  <button
                    type="button"
                    className="mini-btn"
                    onClick={() => {
                      setCamImageFailed(false);
                      setCamCacheBust(Date.now());
                    }}
                  >
                    Reload Image
                  </button>
                </div>
              </div>
            )}

            {trafficCamerasData?.rows.map((cam) => (
              <button
                key={cam.camera_id}
                type="button"
                className={activeCamera?.camera_id === cam.camera_id ? 'record-card selected' : 'record-card'}
                onClick={() => {
                  setSelectedCam(cam);
                  setCamImageFailed(false);
                  setCamCacheBust(Date.now());
                  onClickCamera(cam);
                }}
              >
                <div className="record-card-top">
                  <span className="record-title">{cam.name}</span>
                  <span className="pill pill-slate">#{cam.number}</span>
                </div>
                <div className="record-meta">
                  <span>{cam.district || 'City of Toronto'}</span>
                </div>
              </button>
            ))}
          </>
        )}

        {roadsSubTab === 'ttc' && (
          <>
            {liveTtcData && liveTtcData.alerts.length > 0 && (
              <div className="ttc-alerts-stack">
                <strong style={{ fontSize: 12.5 }}>
                  Active TTC Service Alerts ({liveTtcData.total_alerts})
                </strong>
                {liveTtcData.alerts.slice(0, 6).map((al) => (
                  <div key={al.alert_id} className="ttc-alert-card">
                    <div className="record-card-top">
                      <strong>{al.effect}</strong>
                      {al.routes.length > 0 && (
                        <span className="pill pill-amber">{al.routes.slice(0, 3).join(', ')}</span>
                      )}
                    </div>
                    <p className="record-desc" style={{ margin: '4px 0 0' }}>
                      {al.header}
                    </p>
                  </div>
                ))}
              </div>
            )}

            {liveTtcData?.vehicles.map((veh) => (
              <button
                key={veh.vehicle_id}
                type="button"
                className="record-card"
                onClick={() => onClickVehicle(veh)}
              >
                <div className="record-card-top">
                  <span className="record-title">
                    Route {veh.route_id} · Vehicle {veh.label}
                  </span>
                  <span className="pill pill-emerald">{veh.status}</span>
                </div>
                <div className="record-meta">
                  <span>
                    {veh.speed_kmh !== null ? `${veh.speed_kmh} km/h` : 'Live GPS'} · {veh.lat.toFixed(4)},{' '}
                    {veh.lon.toFixed(4)}
                  </span>
                </div>
              </button>
            ))}
          </>
        )}
      </div>
    </>
  );
}
