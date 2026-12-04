/**
 * Pure WGS84 Metric Geodesic Measurement Utilities (Toronto Local Frame ~EPSG:2952 accuracy).
 * Zero DOM dependencies — unit-testable directly in Node.js.
 *
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

const DEG_TO_RAD = Math.PI / 180.0;
const TORONTO_REF_LAT_RAD = 43.7 * DEG_TO_RAD;
const TORONTO_REF_LON = -79.39;

// Exact WGS84 ellipsoid local meridional & prime-vertical metre scales at lat=43.70 deg
const WGS84_A = 6378137.0;
const WGS84_E2 = 0.0066943799901413165;
const SIN_LAT = Math.sin(TORONTO_REF_LAT_RAD);
const COS_LAT = Math.cos(TORONTO_REF_LAT_RAD);
const DENOM = Math.sqrt(1.0 - WGS84_E2 * SIN_LAT * SIN_LAT);
const METRES_PER_DEG_LON = ((WGS84_A * COS_LAT) / DENOM) * DEG_TO_RAD;
const METRES_PER_DEG_LAT = ((WGS84_A * (1.0 - WGS84_E2)) / (DENOM * DENOM * DENOM)) * DEG_TO_RAD;

export function projectTorontoMetric(lon: number, lat: number): [number, number] {
  return [
    (lon - TORONTO_REF_LON) * METRES_PER_DEG_LON,
    (lat - 43.7) * METRES_PER_DEG_LAT,
  ];
}

export function measurePolylineMeters(coords: [number, number][]): {
  total_m: number;
  segments_m: number[];
} {
  if (coords.length < 2) {
    return { total_m: 0, segments_m: [] };
  }
  const pts = coords.map(([lon, lat]) => projectTorontoMetric(lon, lat));
  const segments_m: number[] = [];
  let total_m = 0;
  for (let i = 1; i < pts.length; i++) {
    const seg = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    segments_m.push(seg);
    total_m += seg;
  }
  return { total_m, segments_m };
}

export function measurePolygonMetrics(coords: [number, number][]): {
  area_m2: number;
  area_ha: number;
  area_sqft: number;
  perimeter_m: number;
} {
  if (coords.length < 3) {
    const { total_m } = measurePolylineMeters(coords);
    return { area_m2: 0, area_ha: 0, area_sqft: 0, perimeter_m: total_m };
  }
  const pts = coords.map(([lon, lat]) => projectTorontoMetric(lon, lat));
  let areaSum = 0;
  let perimeter_m = 0;
  for (let i = 0; i < pts.length; i++) {
    const j = (i + 1) % pts.length;
    areaSum += pts[i][0] * pts[j][1] - pts[j][0] * pts[i][1];
    perimeter_m += Math.hypot(pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]);
  }
  const area_m2 = Math.abs(areaSum) * 0.5;
  return {
    area_m2,
    area_ha: area_m2 / 10000.0,
    area_sqft: area_m2 * 10.7639104167,
    perimeter_m,
  };
}

export function formatDistance(meters: number): string {
  if (meters >= 1000) return `${(meters / 1000).toFixed(2)} km`;
  return `${meters.toFixed(1)} m`;
}

export function formatArea(areaM2: number): string {
  if (areaM2 >= 10000) return `${(areaM2 / 10000).toFixed(2)} ha (${Math.round(areaM2).toLocaleString()} m²)`;
  return `${Math.round(areaM2).toLocaleString()} m² (${Math.round(areaM2 * 10.76391).toLocaleString()} sq ft)`;
}
