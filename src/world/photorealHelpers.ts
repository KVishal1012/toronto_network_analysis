/**
 * Proprietary Commercial Geodetic & Solar Helpers — Toronto Urban & Subsurface Intelligence
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { BuildingFeature, BuildingsCollection } from './types';

/**
 * WGS84 ellipsoidal ground elevation at Yonge-Eglinton, Toronto (~167 m CGVD2013
 * orthometric height minus ~35 m geoid undulation). Used to anchor point/label/3D
 * extrusions to Google Photorealistic 3D Tiles without caching tileset geometry.
 */
export const TORONTO_ELLIPSOID_GROUND_M = 132.0;

/**
 * Ray-casting point-in-polygon check for 2D lon/lat rings.
 */
export function pointInRing(lon: number, lat: number, ring: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const yi = ring[i][1];
    const xj = ring[j][0];
    const yj = ring[j][1];

    const intersects = yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi;
    if (intersects) {
      inside = !inside;
    }
  }
  return inside;
}

function ringContainsPoint(lon: number, lat: number, ring: number[][]): boolean {
  if (ring.length < 3) return false;
  let minLon = Infinity;
  let maxLon = -Infinity;
  let minLat = Infinity;
  let maxLat = -Infinity;
  for (let i = 0; i < ring.length; i++) {
    const x = ring[i][0];
    const y = ring[i][1];
    if (x < minLon) minLon = x;
    if (x > maxLon) maxLon = x;
    if (y < minLat) minLat = y;
    if (y > maxLat) maxLat = y;
  }
  if (lon < minLon || lon > maxLon || lat < minLat || lat > maxLat) {
    return false;
  }
  return pointInRing(lon, lat, ring);
}

/**
 * Finds the PostGIS building footprint containing the clicked (lon, lat) point.
 * Prefers the tallest matching feature if footprints slightly overlap.
 */
export function findBuildingAtLonLat(
  buildings: BuildingsCollection | null,
  lon: number,
  lat: number
): BuildingFeature | null {
  if (!buildings) return null;
  let best: BuildingFeature | null = null;
  let bestHeight = -1;

  for (const feat of buildings.features) {
    const geom = feat.geometry;
    let matched = false;
    if (geom.type === 'Polygon') {
      matched = ringContainsPoint(lon, lat, geom.coordinates[0]);
    } else if (geom.type === 'MultiPolygon') {
      for (const poly of geom.coordinates) {
        if (ringContainsPoint(lon, lat, poly[0])) {
          matched = true;
          break;
        }
      }
    }

    if (matched) {
      const h = feat.properties.max_height_m ?? 0;
      if (!best || h > bestHeight) {
        best = feat;
        bestHeight = h;
      }
    }
  }
  return best;
}

/**
 * Maps local Toronto EDT seconds [0, 86400) on 2026-06-21 (UTC-4) to a UTC ISO-8601
 * string (wrapping past midnight into 2026-06-22T...Z) for Cesium solar lighting.
 */
export function simSecondsToTorontoIsoDate(simSeconds: number): string {
  const normalizedLocal = ((Math.floor(simSeconds) % 86400) + 86400) % 86400;
  const totalUtcSeconds = normalizedLocal + 4 * 3600;
  const dayOffset = Math.floor(totalUtcSeconds / 86400);
  const utcDaySeconds = totalUtcSeconds % 86400;

  const day = 21 + dayOffset;
  const hh = Math.floor(utcDaySeconds / 3600)
    .toString()
    .padStart(2, '0');
  const mm = Math.floor((utcDaySeconds % 3600) / 60)
    .toString()
    .padStart(2, '0');
  const ss = (utcDaySeconds % 60).toString().padStart(2, '0');

  return `2026-06-${day.toString().padStart(2, '0')}T${hh}:${mm}:${ss}Z`;
}
