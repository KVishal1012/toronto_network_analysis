import assert from 'node:assert/strict';
import test from 'node:test';
import {
  formatArea,
  formatDistance,
  measurePolygonMetrics,
  measurePolylineMeters,
  projectTorontoMetric,
} from '../../src/world/geoMeasure.ts';

test('projectTorontoMetric and measurePolylineMeters match ~1 km displacement', () => {
  const origin = [-79.39, 43.7] ;
  const [ox, oy] = projectTorontoMetric(origin[0], origin[1]);
  assert.equal(ox, 0);
  assert.equal(oy, 0);

  // Move ~0.01 deg north (~1.111 km at Toronto latitude 43.7)
  const resNorth = measurePolylineMeters([
    [-79.39, 43.7],
    [-79.39, 43.71],
  ]);
  assert.ok(resNorth.total_m > 1105 && resNorth.total_m < 1120, `Got ${resNorth.total_m}`);
  assert.equal(formatDistance(resNorth.total_m), `${(resNorth.total_m / 1000).toFixed(2)} km`);
});

test('measurePolygonMetrics computes positive parcel area and perimeter in m2', () => {
  const poly = [
    [-79.39, 43.7],
    [-79.38876, 43.7],
    [-79.38876, 43.7009],
    [-79.39, 43.7009],
  ];
  const m = measurePolygonMetrics(poly);
  // 0.00124 deg lon ~ 100m, 0.0009 deg lat ~ 100m -> ~10,000 m2
  assert.ok(m.area_m2 > 9700 && m.area_m2 < 10300, `Got ${m.area_m2}`);
  assert.ok(m.perimeter_m > 395 && m.perimeter_m < 405, `Got ${m.perimeter_m}`);
  assert.ok(formatArea(m.area_m2).includes('m²'));
});
