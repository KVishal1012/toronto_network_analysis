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
 * Maps local Toronto seconds [0, 86400) on any benchmark date (default 2026-06-21 EDT, UTC-4)
 * to a UTC ISO-8601 string for Cesium solar lighting and shadows.
 */
export function simSecondsToTorontoIsoDate(
  simSeconds: number,
  dateIso = '2026-06-21',
  utcOffsetHours = -4
): string {
  const [yStr, mStr, dStr] = dateIso.split('-');
  const year = Number(yStr) || 2026;
  const month = Number(mStr) || 6;
  const day = Number(dStr) || 21;
  const normalizedLocal = ((Math.floor(simSeconds) % 86400) + 86400) % 86400;
  const utcMs = Date.UTC(year, month - 1, day, 0, 0, 0) + (normalizedLocal - utcOffsetHours * 3600) * 1000;
  return new Date(utcMs).toISOString().replace('.000Z', 'Z');
}
