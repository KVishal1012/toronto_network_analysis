/**
 * Proprietary Simulation Interpolators — Toronto Urban & Subsurface Intelligence
 * Deterministic client-side kinematic interpolation over verified GTFS stop-times
 * and subsurface pipeline polyline coordinates.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type {
  ActiveVehiclePoint,
  FlowPulsePoint,
  GtfsTrajectory,
  PipelinesPayload,
} from './types';

export function formatClock(simSeconds: number): string {
  const s = ((Math.floor(simSeconds) % 86400) + 86400) % 86400;
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = s % 60;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
}

export function interpolateActiveVehicles(
  trajectories: GtfsTrajectory[],
  simSeconds: number
): ActiveVehiclePoint[] {
  const sec = ((simSeconds % 86400) + 86400) % 86400;
  const active: ActiveVehiclePoint[] = [];

  for (let i = 0; i < trajectories.length; i++) {
    const tr = trajectories[i];
    if (tr.t0 > sec) break; // trajectories are sorted ascending by t0
    if (sec > tr.t1) continue;

    const pts = tr.pts;
    if (pts.length === 0) continue;

    if (sec <= pts[0][0]) {
      active.push({
        trip_id: tr.trip_id,
        route: tr.route,
        mode: tr.mode,
        lon: pts[0][1],
        lat: pts[0][2],
      });
      continue;
    }

    const last = pts[pts.length - 1];
    if (sec >= last[0]) {
      active.push({
        trip_id: tr.trip_id,
        route: tr.route,
        mode: tr.mode,
        lon: last[1],
        lat: last[2],
      });
      continue;
    }

    for (let j = 0; j < pts.length - 1; j++) {
      const a = pts[j];
      const b = pts[j + 1];
      if (sec >= a[0] && sec <= b[0]) {
        const span = b[0] - a[0];
        const frac = span > 0 ? (sec - a[0]) / span : 0;
        active.push({
          trip_id: tr.trip_id,
          route: tr.route,
          mode: tr.mode,
          lon: a[1] + (b[1] - a[1]) * frac,
          lat: a[2] + (b[2] - a[2]) * frac,
        });
        break;
      }
    }
  }

  return active;
}

function samplePolylineAtFraction(coords: number[][], frac: number): [number, number] {
  if (coords.length === 0) return [0, 0];
  if (coords.length === 1 || frac <= 0) return [coords[0][0], coords[0][1]];
  if (frac >= 1) return [coords[coords.length - 1][0], coords[coords.length - 1][1]];

  let total = 0;
  const segLens: number[] = [];
  for (let i = 0; i < coords.length - 1; i++) {
    const dx = coords[i + 1][0] - coords[i][0];
    const dy = coords[i + 1][1] - coords[i][1];
    const len = Math.hypot(dx, dy);
    segLens.push(len);
    total += len;
  }
  if (total <= 0) return [coords[0][0], coords[0][1]];

  const target = frac * total;
  let accum = 0;
  for (let i = 0; i < segLens.length; i++) {
    const segLen = segLens[i];
    if (accum + segLen >= target) {
      const localFrac = segLen > 0 ? (target - accum) / segLen : 0;
      return [
        coords[i][0] + (coords[i + 1][0] - coords[i][0]) * localFrac,
        coords[i][1] + (coords[i + 1][1] - coords[i][1]) * localFrac,
      ];
    }
    accum += segLen;
  }
  return [coords[coords.length - 1][0], coords[coords.length - 1][1]];
}

export function interpolatePipelineFlowPulses(
  pipelines: PipelinesPayload | null,
  simSeconds: number,
  isolatedSegmentId: string | null
): FlowPulsePoint[] {
  if (!pipelines) return [];
  const pulses: FlowPulsePoint[] = [];
  const particlesPerSeg = 4;

  for (const seg of pipelines.features) {
    const sid = seg.properties.segment_id;
    const isHalted = isolatedSegmentId === sid;
    const coords = seg.geometry.coordinates;
    if (!coords || coords.length < 2) continue;

    for (let k = 0; k < particlesPerSeg; k++) {
      const offset = k / particlesPerSeg;
      // When isolated, flow particles freeze cleanly at fixed positions along the cut pipe
      const phase = isHalted ? offset + 0.12 : ((simSeconds * 0.08 + offset) % 1 + 1) % 1;
      const [lon, lat] = samplePolylineAtFraction(coords, phase);
      pulses.push({
        segment_id: sid,
        lon,
        lat,
        halted: isHalted,
      });
    }
  }

  return pulses;
}
