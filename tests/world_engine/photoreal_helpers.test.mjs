import assert from 'node:assert/strict';
import test from 'node:test';
import {
  TORONTO_ELLIPSOID_GROUND_M,
  findBuildingAtLonLat,
  pointInRing,
  simSecondsToTorontoIsoDate,
} from '../../src/world/photorealHelpers.ts';

test('TORONTO_ELLIPSOID_GROUND_M reflects Yonge-Eglinton WGS84 height', () => {
  assert.equal(TORONTO_ELLIPSOID_GROUND_M, 132.0);
});

test('simSecondsToTorontoIsoDate converts EDT/EST local seconds to UTC ISO date', () => {
  assert.equal(simSecondsToTorontoIsoDate(8 * 3600 + 15 * 60), '2026-06-21T12:15:00Z');
  assert.equal(simSecondsToTorontoIsoDate(21 * 3600 + 30 * 60), '2026-06-22T01:30:00Z');
  assert.equal(simSecondsToTorontoIsoDate(0), '2026-06-21T04:00:00Z');
  assert.equal(simSecondsToTorontoIsoDate(12 * 3600, '2026-12-21', -5), '2026-12-21T17:00:00Z');
  assert.equal(simSecondsToTorontoIsoDate(12 * 3600, '2026-03-21', -4), '2026-03-21T16:00:00Z');
});

test('pointInRing and findBuildingAtLonLat resolve Polygon and MultiPolygon hits', () => {
  const square = [
    [-79.4, 43.7],
    [-79.399, 43.7],
    [-79.399, 43.701],
    [-79.4, 43.701],
    [-79.4, 43.7],
  ];
  assert.equal(pointInRing(-79.3995, 43.7005, square), true);
  assert.equal(pointInRing(-79.405, 43.7005, square), false);

  const mockBuildings = {
    type: 'FeatureCollection',
    snapshot_id: 'test-snap',
    segment_filter: null,
    returned: 2,
    features: [
      {
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [square] },
        properties: {
          feature_id: 'BLDG-POLY-1',
          max_height_m: 18.0,
          height_source: 'OGL',
          building_source: 'OGL',
          estimated_four_plus_storeys: true,
          height_confidence: 'high',
          in_pir: false,
          in_200m_corridor: true,
        },
      },
      {
        type: 'Feature',
        geometry: {
          type: 'MultiPolygon',
          coordinates: [
            [
              [
                [-79.398, 43.7],
                [-79.397, 43.7],
                [-79.397, 43.701],
                [-79.398, 43.701],
                [-79.398, 43.7],
              ],
            ],
          ],
        },
        properties: {
          feature_id: 'BLDG-MULTI-2',
          max_height_m: 85.0,
          height_source: 'OGL',
          building_source: 'OGL',
          estimated_four_plus_storeys: true,
          height_confidence: 'high',
          in_pir: true,
          in_200m_corridor: true,
        },
      },
    ],
  };

  assert.equal(findBuildingAtLonLat(mockBuildings, -79.3995, 43.7005)?.properties.feature_id, 'BLDG-POLY-1');
  assert.equal(findBuildingAtLonLat(mockBuildings, -79.3975, 43.7005)?.properties.feature_id, 'BLDG-MULTI-2');
  assert.equal(findBuildingAtLonLat(mockBuildings, -79.41, 43.71), null);
});
