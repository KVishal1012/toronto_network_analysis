/**
 * Proprietary Commercial 3D Viewport — Toronto Urban & Subsurface Intelligence
 * Batched 60 FPS CesiumJS 3D Massing + Rewind & Replay Diffs + 3D What-If Hypothetical
 * Tower Extrusion + Metric PIR/Corridor Zones + Subsurface X-Ray Mode.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useEffect, useRef, useState } from 'react';
import type { Viewer, Primitive, CustomDataSource, PointPrimitiveCollection } from 'cesium';
import type { Geometry, Polygon, MultiPolygon } from 'geojson';
import 'cesium/Build/Cesium/Widgets/widgets.css';
import type {
  ActiveVehiclePoint,
  BuildingsCollection,
  CascadeStepFrame,
  FlowPulsePoint,
  PermitsCollection,
  PipelinesPayload,
  ProposedMassingResult,
  RewindDiffResponse,
  RoadRestrictionsCollection,
  RoadsCollection,
  SelectedEntity,
} from './types';

interface WorldScene3DProps {
  buildings: BuildingsCollection | null;
  roads: RoadsCollection | null;
  pipelines: PipelinesPayload | null;
  permits: PermitsCollection | null;
  roadRestrictions: RoadRestrictionsCollection | null;
  rewindDiff: RewindDiffResponse | null;
  proposedMassing: ProposedMassingResult | null;
  activeCascadeFrame: CascadeStepFrame | null;
  dependentBuildingIds: string[];
  placementMode: boolean;
  matrixMode: boolean;
  thermalBand: number;
  activeVehicles: ActiveVehiclePoint[];
  flowPulses: FlowPulsePoint[];
  selectedSegmentId: string | null;
  disabledEdgeIds: number[];
  subsurfaceXray: boolean;
  showPermits: boolean;
  showRoadRestrictions: boolean;
  selectedEntity: SelectedEntity | null;
  onSelectEntity: (entity: SelectedEntity) => void;
  onPickCoordinate: (lon: number, lat: number) => void;
}

const HOME_CAMERA = {
  lon: -79.3985,
  lat: 43.6982,
  height: 780,
  headingDeg: 0,
  pitchDeg: -38,
};

function extractRings(geometry: Geometry): number[][][] {
  if (geometry.type === 'Polygon') {
    return [(geometry as Polygon).coordinates[0]];
  }
  if (geometry.type === 'MultiPolygon') {
    return (geometry as MultiPolygon).coordinates.map((poly) => poly[0]);
  }
  return [];
}

export function WorldScene3D({
  buildings,
  roads,
  pipelines,
  permits,
  roadRestrictions,
  rewindDiff,
  proposedMassing,
  activeCascadeFrame,
  dependentBuildingIds,
  placementMode,
  matrixMode,
  thermalBand,
  activeVehicles,
  flowPulses,
  selectedSegmentId,
  disabledEdgeIds,
  subsurfaceXray,
  showPermits,
  showRoadRestrictions,
  selectedEntity,
  onSelectEntity,
  onPickCoordinate,
}: WorldScene3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const bldgPrimitiveRef = useRef<Primitive | null>(null);
  const overlayRef = useRef<CustomDataSource | null>(null);
  const livePointsRef = useRef<PointPrimitiveCollection | null>(null);
  const cesiumRef = useRef<typeof import('cesium') | null>(null);
  const [ready, setReady] = useState(false);

  const dataRefs = useRef({
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    placementMode,
    onSelectEntity,
    onPickCoordinate,
  });
  dataRefs.current = {
    buildings,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    placementMode,
    onSelectEntity,
    onPickCoordinate,
  };

  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;

    void (async () => {
      const C = await import('cesium');
      if (disposed || !containerRef.current) return;

      const viewer = new C.Viewer(containerRef.current, {
        baseLayer: false,
        baseLayerPicker: false,
        geocoder: false,
        timeline: false,
        animation: false,
        homeButton: false,
        sceneModePicker: false,
        navigationHelpButton: false,
        fullscreenButton: false,
        selectionIndicator: false,
        infoBox: false,
        skyBox: false,
        skyAtmosphere: false,
        requestRenderMode: true,
        maximumRenderTimeChange: Infinity,
      });

      viewer.scene.backgroundColor = C.Color.fromCssColorString('#060b16');
      viewer.scene.globe.baseColor = C.Color.fromCssColorString('#0b1324');
      viewer.scene.globe.depthTestAgainstTerrain = false;
      viewer.scene.screenSpaceCameraController.enableCollisionDetection = false;

      viewer.camera.setView({
        destination: C.Cartesian3.fromDegrees(HOME_CAMERA.lon, HOME_CAMERA.lat, HOME_CAMERA.height),
        orientation: {
          heading: C.Math.toRadians(HOME_CAMERA.headingDeg),
          pitch: C.Math.toRadians(HOME_CAMERA.pitchDeg),
          roll: 0,
        },
      });

      cesiumRef.current = C;
      const ds = new C.CustomDataSource('world-overlays');
      await viewer.dataSources.add(ds);
      overlayRef.current = ds;

      const ptsCol = new C.PointPrimitiveCollection();
      viewer.scene.primitives.add(ptsCol);
      livePointsRef.current = ptsCol;

      viewer.screenSpaceEventHandler.setInputAction((movement: { position: import('cesium').Cartesian2 }) => {
        const {
          buildings: bCol,
          roads: rCol,
          pipelines: pCol,
          permits: pmCol,
          roadRestrictions: rrCol,
          placementMode: isPlacing,
          onSelectEntity: select,
          onPickCoordinate: pickCoord,
        } = dataRefs.current;

        if (isPlacing) {
          const ray = viewer.camera.getPickRay(movement.position);
          if (ray) {
            const cartesian = viewer.scene.globe.pick(ray, viewer.scene);
            if (cartesian) {
              const carto = C.Cartographic.fromCartesian(cartesian);
              pickCoord(
                Number(C.Math.toDegrees(carto.longitude).toFixed(6)),
                Number(C.Math.toDegrees(carto.latitude).toFixed(6))
              );
              return;
            }
          }
        }

        const picked = viewer.scene.pick(movement.position);
        if (!picked || !picked.id) return;

        if (typeof picked.id === 'string' && picked.id.startsWith('bldg-pick:')) {
          const fid = picked.id.slice('bldg-pick:'.length);
          const found = bCol?.features.find((f) => f.properties.feature_id === fid);
          if (found) select({ kind: 'building', data: found.properties });
          return;
        }

        const entId = typeof picked.id?.id === 'string' ? (picked.id.id as string) : '';
        if (entId.startsWith('pipe:')) {
          const sid = entId.slice('pipe:'.length);
          const seg = pCol?.features.find((f) => f.properties.segment_id === sid);
          if (seg) select({ kind: 'pipeline', data: seg.properties });
        } else if (entId.startsWith('anom:')) {
          const aid = entId.slice('anom:'.length);
          const anom = pCol?.anomalies.find((a) => a.anomaly_id === aid);
          if (anom) select({ kind: 'anomaly', data: anom });
        } else if (entId.startsWith('road:')) {
          const eid = Number(entId.slice('road:'.length));
          const road = rCol?.features.find((f) => f.properties.edge_id === eid);
          if (road) select({ kind: 'road', data: road.properties });
        } else if (entId.startsWith('permit:')) {
          const pid = entId.slice('permit:'.length);
          const perm = pmCol?.features.find((f) => f.properties.permit_id === pid);
          if (perm) select({ kind: 'permit', data: perm.properties });
        } else if (entId.startsWith('restriction:')) {
          const rid = entId.slice('restriction:'.length);
          const rr = rrCol?.features.find((f) => f.properties.id === rid);
          if (rr) select({ kind: 'restriction', data: rr.properties });
        }
      }, C.ScreenSpaceEventType.LEFT_CLICK);

      viewerRef.current = viewer;
      setReady(true);
      viewer.scene.requestRender();
    })();

    return () => {
      disposed = true;
      setReady(false);
      bldgPrimitiveRef.current = null;
      overlayRef.current = null;
      livePointsRef.current = null;
      cesiumRef.current = null;
      if (viewerRef.current && !viewerRef.current.isDestroyed()) {
        viewerRef.current.destroy();
      }
      viewerRef.current = null;
    };
  }, []);

  // Rebuild batched 3D buildings primitive only on structural/band changes (never every tick)
  useEffect(() => {
    if (!ready || !viewerRef.current || !buildings) return;
    let cancelled = false;

    void (async () => {
      const C = await import('cesium');
      const viewer = viewerRef.current;
      if (cancelled || !viewer || viewer.isDestroyed()) return;

      if (bldgPrimitiveRef.current) {
        viewer.scene.primitives.remove(bldgPrimitiveRef.current);
        bldgPrimitiveRef.current = null;
      }

      if (matrixMode) {
        viewer.scene.backgroundColor = C.Color.fromCssColorString('#02060c');
        viewer.scene.globe.baseColor = C.Color.fromCssColorString('#030b14');
      } else {
        viewer.scene.backgroundColor = C.Color.fromCssColorString('#060b16');
        viewer.scene.globe.baseColor = C.Color.fromCssColorString(subsurfaceXray ? '#070f1e' : '#0c1526');
      }

      const selectedBldgId = selectedEntity?.kind === 'building' ? selectedEntity.data.feature_id : null;
      const changedIds = new Set(rewindDiff?.changed_features_4326.map((f) => f.properties.feature_id) ?? []);
      const dependentSet = new Set(dependentBuildingIds);
      const alphaScale = subsurfaceXray ? 0.34 : matrixMode ? 0.88 : 1.0;
      const matrixNonPirHex =
        thermalBand >= 5 ? '#f59e0b' : thermalBand >= 3 ? '#10b981' : '#065f46';
      const instances: import('cesium').GeometryInstance[] = [];

      for (const feat of buildings.features) {
        const p = feat.properties;
        const height = p.max_height_m !== null && p.max_height_m > 0 ? p.max_height_m : 3.5;
        const rings = extractRings(feat.geometry);

        let color: import('cesium').Color;
        if (p.feature_id === selectedBldgId) {
          color = C.Color.fromCssColorString('#22d3ee').withAlpha(0.96);
        } else if (changedIds.has(p.feature_id)) {
          color = C.Color.fromCssColorString('#10b981').withAlpha(subsurfaceXray ? 0.78 : 0.94);
        } else if (p.in_pir) {
          color = C.Color.fromCssColorString('#ef4444').withAlpha(subsurfaceXray ? 0.68 : 0.9);
        } else if (dependentSet.has(p.feature_id)) {
          color = C.Color.fromCssColorString('#d946ef').withAlpha(subsurfaceXray ? 0.72 : 0.9);
        } else if (matrixMode) {
          if (p.in_200m_corridor && p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString(matrixNonPirHex).withAlpha(0.82 * (subsurfaceXray ? 0.45 : 1.0));
          } else if (p.estimated_four_plus_storeys) {
            color = C.Color.fromCssColorString('#064e3b').withAlpha(0.64 * (subsurfaceXray ? 0.45 : 1.0));
          } else {
            color = C.Color.fromCssColorString('#0f172a').withAlpha(0.45 * (subsurfaceXray ? 0.45 : 1.0));
          }
        } else if (p.in_200m_corridor && p.estimated_four_plus_storeys) {
          color = C.Color.fromCssColorString('#f59e0b').withAlpha(0.84 * alphaScale);
        } else if (p.in_200m_corridor) {
          color = C.Color.fromCssColorString('#38bdf8').withAlpha(0.62 * alphaScale);
        } else if (p.estimated_four_plus_storeys) {
          color = C.Color.fromCssColorString('#64748b').withAlpha(0.55 * alphaScale);
        } else {
          color = C.Color.fromCssColorString('#334155').withAlpha(0.42 * alphaScale);
        }

        for (const ring of rings) {
          if (ring.length < 4) continue;
          const flat: number[] = [];
          for (const pt of ring) {
            flat.push(pt[0], pt[1]);
          }
          instances.push(
            new C.GeometryInstance({
              id: `bldg-pick:${p.feature_id}`,
              geometry: new C.PolygonGeometry({
                polygonHierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat)),
                height: 0,
                extrudedHeight: height,
                vertexFormat: C.PerInstanceColorAppearance.VERTEX_FORMAT,
              }),
              attributes: {
                color: C.ColorGeometryInstanceAttribute.fromColor(color),
              },
            })
          );
        }
      }

      if (instances.length > 0 && !viewer.isDestroyed()) {
        const primitive = new C.Primitive({
          geometryInstances: instances,
          appearance: new C.PerInstanceColorAppearance({
            translucent: true,
            closed: true,
          }),
          asynchronous: true,
        });
        viewer.scene.primitives.add(primitive);
        bldgPrimitiveRef.current = primitive;
      }
      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
    };
  }, [ready, buildings, rewindDiff, dependentBuildingIds, subsurfaceXray, matrixMode, thermalBand, selectedEntity]);

  // High-frequency 60 FPS update of live TTC GTFS vehicles & subsurface gas flow pulses
  useEffect(() => {
    const C = cesiumRef.current;
    const viewer = viewerRef.current;
    const ptsCol = livePointsRef.current;
    if (!ready || !C || !viewer || viewer.isDestroyed() || !ptsCol) return;

    ptsCol.removeAll();
    if (matrixMode) {
      const subwayColor = C.Color.fromCssColorString('#facc15');
      const busColor = C.Color.fromCssColorString('#22d3ee');
      const outlineDark = C.Color.fromCssColorString('#02060c');
      for (const v of activeVehicles) {
        const isSubway = v.mode === 'subway';
        ptsCol.add({
          position: C.Cartesian3.fromDegrees(v.lon, v.lat, isSubway ? 12.0 : 9.0),
          pixelSize: isSubway ? 10 : 8,
          color: isSubway ? subwayColor : busColor,
          outlineColor: outlineDark,
          outlineWidth: 1.5,
        });
      }

      const flowActiveColor = C.Color.fromCssColorString('#34d399');
      const flowHaltedColor = C.Color.fromCssColorString('#ef4444');
      const pipeZ = subsurfaceXray ? 6.5 : 2.8;
      for (const p of flowPulses) {
        ptsCol.add({
          position: C.Cartesian3.fromDegrees(p.lon, p.lat, pipeZ),
          pixelSize: 7,
          color: p.halted ? flowHaltedColor : flowActiveColor,
          outlineColor: outlineDark,
          outlineWidth: 1,
        });
      }
    }
    viewer.scene.requestRender();
  }, [ready, matrixMode, activeVehicles, flowPulses, subsurfaceXray]);

  // Render roads, PIR/corridor buffers, pipelines, valves, anomalies, permits, and HYPOTHETICAL 3D tower
  useEffect(() => {
    if (!ready || !viewerRef.current || !overlayRef.current) return;
    let cancelled = false;

    void (async () => {
      const C = await import('cesium');
      const viewer = viewerRef.current;
      const ds = overlayRef.current;
      if (cancelled || !viewer || viewer.isDestroyed() || !ds) return;

      ds.entities.removeAll();
      const disabledSet = new Set(disabledEdgeIds);

      // 1. Metric 200m Corridor & PIR Buffer Zones
      const activeSeg = pipelines?.features.find((f) => f.properties.segment_id === selectedSegmentId);
      if (activeSeg) {
        for (const ring of extractRings(activeSeg.zones.corridor_200m_4326)) {
          ds.entities.add({
            polygon: {
              hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(ring.flatMap((pt) => [pt[0], pt[1]]))),
              height: 0.4,
              material: C.Color.fromCssColorString('#f59e0b').withAlpha(0.08),
              outline: true,
              outlineColor: C.Color.fromCssColorString('#f59e0b').withAlpha(0.65),
            },
          });
        }
        for (const ring of extractRings(activeSeg.zones.pir_buffer_4326)) {
          ds.entities.add({
            polygon: {
              hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(ring.flatMap((pt) => [pt[0], pt[1]]))),
              height: 0.8,
              material: C.Color.fromCssColorString('#ef4444').withAlpha(0.18),
              outline: true,
              outlineColor: C.Color.fromCssColorString('#ef4444').withAlpha(0.95),
            },
          });
        }
      }

      // 2. Surface Road Network
      if (roads) {
        for (const road of roads.features) {
          const eid = road.properties.edge_id;
          const isClosed = disabledSet.has(eid);
          const isSelectedRoad = selectedEntity?.kind === 'road' && selectedEntity.data.edge_id === eid;
          const z = isClosed ? 3.0 : 0.8;
          const flat = road.geometry.coordinates.flatMap((c) => [c[0], c[1], z]);
          ds.entities.add({
            id: `road:${eid}`,
            polyline: {
              positions: C.Cartesian3.fromDegreesArrayHeights(flat),
              width: isClosed ? 9 : isSelectedRoad ? 6 : 1.5,
              material: isClosed
                ? C.Color.fromCssColorString('#ec4899')
                : isSelectedRoad
                  ? C.Color.fromCssColorString('#22d3ee')
                  : C.Color.fromCssColorString('#475569').withAlpha(0.48),
            },
          });
        }
      }

      // 3. Subsurface Pipeline Segments, Valves & Anomalies
      if (pipelines) {
        const pipeZ = subsurfaceXray ? 6.0 : 2.2;
        for (const seg of pipelines.features) {
          const sid = seg.properties.segment_id;
          const isSelected = sid === selectedSegmentId;
          const flat = seg.geometry.coordinates.flatMap((c) => [c[0], c[1], pipeZ]);
          ds.entities.add({
            id: `pipe:${sid}`,
            polyline: {
              positions: C.Cartesian3.fromDegreesArrayHeights(flat),
              width: isSelected ? 8 : 5,
              material: isSelected
                ? C.Color.fromCssColorString('#22d3ee')
                : C.Color.fromCssColorString('#0ea5e9').withAlpha(0.85),
            },
          });
        }

        for (const comp of pipelines.components) {
          const [lon, lat] = comp.geometry_4326.coordinates;
          ds.entities.add({
            position: C.Cartesian3.fromDegrees(lon, lat, pipeZ + 1.5),
            point: {
              pixelSize: 9,
              color: C.Color.fromCssColorString('#fde047'),
              outlineColor: C.Color.fromCssColorString('#0f172a'),
              outlineWidth: 2,
            },
          });
        }

        for (const anom of pipelines.anomalies) {
          const [lon, lat] = anom.geometry_4326.coordinates;
          const isCrit = anom.requires_integrity_dig;
          ds.entities.add({
            polyline: {
              positions: C.Cartesian3.fromDegreesArrayHeights([lon, lat, 0, lon, lat, 32]),
              width: 2.5,
              material: C.Color.fromCssColorString(isCrit ? '#ef4444' : '#f59e0b'),
            },
          });
          ds.entities.add({
            id: `anom:${anom.anomaly_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, 32),
            point: {
              pixelSize: isCrit ? 15 : 11,
              color: C.Color.fromCssColorString(isCrit ? '#ef4444' : '#f59e0b'),
              outlineColor: C.Color.WHITE,
              outlineWidth: 2,
            },
            label: {
              text: `${anom.anomaly_id}${isCrit ? ' (DIG REQ)' : ''}`,
              font: '600 12px ui-monospace, SFMono-Regular, Menlo, monospace',
              fillColor: C.Color.WHITE,
              outlineColor: C.Color.BLACK,
              outlineWidth: 3,
              style: C.LabelStyle.FILL_AND_OUTLINE,
              pixelOffset: new C.Cartesian2(0, -20),
            },
          });
        }
      }

      // 4. Active Ground-Disturbance Permits
      if (showPermits && permits) {
        for (const perm of permits.features.slice(0, 250)) {
          const [lon, lat] = perm.geometry.coordinates;
          const isCrit30m = perm.properties.within_30m_critical;
          if (!isCrit30m && (perm.properties.distance_to_segment_m ?? 999) > 200) continue;
          ds.entities.add({
            id: `permit:${perm.properties.permit_id}`,
            position: C.Cartesian3.fromDegrees(lon, lat, isCrit30m ? 14 : 6),
            point: {
              pixelSize: isCrit30m ? 9 : 6,
              color: C.Color.fromCssColorString(isCrit30m ? '#fb7185' : '#a855f7'),
              outlineColor: C.Color.fromCssColorString('#0f172a'),
              outlineWidth: 1.5,
            },
          });
        }
      }

      // 5. Time-Stepped Cascade Congestion Spillover Layer
      if (activeCascadeFrame) {
        for (const edge of activeCascadeFrame.spilled_edges) {
          const flat = edge.geometry_4326.coordinates.flatMap((c) => [c[0], c[1], 2.6]);
          const hex =
            edge.severity === 'gridlock' ? '#dc2626' : edge.severity === 'congested' ? '#f97316' : '#facc15';
          const width = edge.severity === 'gridlock' ? 9 : edge.severity === 'congested' ? 7 : 4.5;
          ds.entities.add({
            polyline: {
              positions: C.Cartesian3.fromDegreesArrayHeights(flat),
              width,
              material: C.Color.fromCssColorString(hex),
            },
          });
        }
      }

      // 6. Live / Archived Toronto Road Restrictions Layer
      if (showRoadRestrictions && roadRestrictions) {
        for (const rr of roadRestrictions.features) {
          const rid = rr.properties.id;
          const colorHex = rr.properties.max_impact === 'High' ? '#f97316' : '#fbbf24';
          if (rr.geometry.type === 'LineString') {
            const flat = rr.geometry.coordinates.flatMap((c) => [c[0], c[1], 3.4]);
            ds.entities.add({
              id: `restriction:${rid}`,
              polyline: {
                positions: C.Cartesian3.fromDegreesArrayHeights(flat),
                width: 6,
                material: C.Color.fromCssColorString(colorHex),
              },
            });
          } else {
            const [lon, lat] = rr.geometry.coordinates;
            ds.entities.add({
              id: `restriction:${rid}`,
              position: C.Cartesian3.fromDegrees(lon, lat, 16),
              point: {
                pixelSize: 10,
                color: C.Color.fromCssColorString(colorHex),
                outlineColor: C.Color.BLACK,
                outlineWidth: 2,
              },
            });
          }
        }
      }

      // 7. 3D What-If HYPOTHETICAL Proposed Massing Volume
      if (proposedMassing) {
        const ring = proposedMassing.proposed_feature_4326.geometry.coordinates[0];
        const flat = ring.flatMap((pt) => [pt[0], pt[1]]);
        ds.entities.add({
          polygon: {
            hierarchy: new C.PolygonHierarchy(C.Cartesian3.fromDegreesArray(flat)),
            height: 0,
            extrudedHeight: proposedMassing.height_m,
            material: C.Color.fromCssColorString('#a855f7').withAlpha(0.84),
            outline: true,
            outlineColor: C.Color.WHITE,
          },
        });
        ds.entities.add({
          position: C.Cartesian3.fromDegrees(
            proposedMassing.lon,
            proposedMassing.lat,
            proposedMassing.height_m + 14
          ),
          label: {
            text: `HYPOTHETICAL · ${proposedMassing.height_m}m`,
            font: '700 12px ui-monospace, SFMono-Regular, Menlo, monospace',
            fillColor: C.Color.fromCssColorString('#f3e8ff'),
            outlineColor: C.Color.BLACK,
            outlineWidth: 3,
            style: C.LabelStyle.FILL_AND_OUTLINE,
          },
        });
      }

      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
    };
  }, [
    ready,
    roads,
    pipelines,
    permits,
    roadRestrictions,
    activeCascadeFrame,
    proposedMassing,
    selectedSegmentId,
    disabledEdgeIds,
    subsurfaceXray,
    showPermits,
    showRoadRestrictions,
    selectedEntity,
  ]);

  async function resetCamera() {
    if (!viewerRef.current) return;
    const C = await import('cesium');
    viewerRef.current.camera.flyTo({
      destination: C.Cartesian3.fromDegrees(HOME_CAMERA.lon, HOME_CAMERA.lat, HOME_CAMERA.height),
      orientation: {
        heading: C.Math.toRadians(HOME_CAMERA.headingDeg),
        pitch: C.Math.toRadians(HOME_CAMERA.pitchDeg),
        roll: 0,
      },
      duration: 1.1,
    });
  }

  async function focusIntersection() {
    if (!viewerRef.current) return;
    const C = await import('cesium');
    viewerRef.current.camera.flyTo({
      destination: C.Cartesian3.fromDegrees(-79.3984, 43.7022, 460),
      orientation: {
        heading: C.Math.toRadians(0),
        pitch: C.Math.toRadians(-35),
        roll: 0,
      },
      duration: 1.1,
    });
  }

  return (
    <div className="viewport-card">
      <div className="viewport-overlay-bar">
        <span className="viewport-label">
          {placementMode
            ? 'CLICK ANY SITE IN 3D OR 2D TO PLACE HYPOTHETICAL TOWER'
            : '3D WORLD SCENE · CESIUMJS (EXTRUDED MASSING + SUBSURFACE)'}
        </span>
        <div className="viewport-btn-group">
          <button type="button" className="mini-btn" onClick={() => void focusIntersection()}>
            Focus Yonge &amp; Eglinton
          </button>
          <button type="button" className="mini-btn" onClick={() => void resetCamera()}>
            Corridor Overview
          </button>
        </div>
      </div>
      <div ref={containerRef} className={placementMode ? 'viewport-canvas placing-cursor' : 'viewport-canvas'} />
      <div className="viewport-legend">
        <span><i className="swatch swatch-pir" /> PIR Hazard</span>
        <span><i className="swatch swatch-class4" /> 200m Class 4</span>
        <span><i className="swatch swatch-added" /> Post-2018 Growth</span>
        <span><i className="swatch swatch-hypo" /> Hypothetical Tower</span>
        {matrixMode && (
          <>
            <span><i className="swatch swatch-subway" /> TTC Subway</span>
            <span><i className="swatch swatch-bus" /> TTC Bus/LRT</span>
            <span><i className="swatch swatch-flow" /> Gas Flow</span>
          </>
        )}
      </div>
    </div>
  );
}
