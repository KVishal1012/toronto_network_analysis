import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildSiteVerdict,
  describeAppType,
  describeScenarioType,
  describeZoningCode,
  formatCurrencyCAD,
} from '../../src/world/humanize.ts';

test('formatCurrencyCAD formats billions, millions, and thousands cleanly without $0.0M', () => {
  assert.equal(formatCurrencyCAD(null), 'Not reported');
  assert.equal(formatCurrencyCAD(1_450_000_000), '$1.45B');
  assert.equal(formatCurrencyCAD(12_300_000), '$12.3M');
  assert.equal(formatCurrencyCAD(450_000), '$450K');
  assert.equal(formatCurrencyCAD(850), '$850');
});

test('describeAppType, describeZoningCode, and describeScenarioType translate civic codes', () => {
  assert.equal(describeAppType('SA'), 'Site Plan Approval');
  assert.equal(describeAppType('OZ'), 'Official Plan & Rezoning');
  assert.equal(describeZoningCode('CR').label, 'Commercial Residential');
  assert.equal(describeZoningCode('RD').label, 'Residential Detached');
  assert.equal(describeScenarioType('shadow_housing'), 'Shadow & Housing Study');
  assert.equal(describeScenarioType('accessibility_isochrone'), '15-Min / Emergency Access');
});

test('buildSiteVerdict produces a readable plain-English summary', () => {
  const verdict = buildSiteVerdict({
    lon: -79.3984,
    lat: 43.7068,
    matched_address: '2200 Yonge St',
    ward_name: 'Toronto-St. Pauls',
    zoning: {
      zn_zone: 'CR',
      zn_holding: null,
      fsi_total: 4.5,
      density: null,
      units: null,
      height_cap_m: 61,
      height_cap_stories: 20,
      height_label: '61 m',
    },
    building: {
      feature_id: 'citywide:1',
      source_building_id: '1',
      max_height_m: 24,
      estimated_storeys: 8,
      footprint_area_m2: 1200,
      height_source: 'LiDAR',
      building_source: 'Toronto 2025',
    },
    lidar_elevation: {
      lon: -79.3984,
      lat: 43.7068,
      elevation_cgvd2013_m: 162.4,
      vertical_datum: 'CGVD2013',
      source: 'Toronto 2023 LiDAR TIN',
    },
    building_permits_within_50m: 3,
    nearby_applications: [
      {
        application_id: '1',
        application_num: '24 100001',
        application_type: 'OZ',
        status: 'Under Review',
        address: '2200 Yonge St',
        ward_name: 'Toronto-St. Pauls',
        date_submitted: '2024-01-10',
        description: 'Mixed-use tower',
        application_url: null,
        lon: -79.3984,
        lat: 43.7068,
        distance_m: 10,
      },
    ],
    nearby_permits: [],
    nearby_road_restrictions: [],
    nearby_civic_facilities: [],
    energy_benchmark: null,
    dossier_sha256: 'abc',
    markdown: '# Test',
  });
  assert.ok(verdict.includes('Commercial Residential (CR)'));
  assert.ok(verdict.includes('61 m height limit'));
  assert.ok(verdict.includes('37 m of zoning height room'));
  assert.ok(verdict.includes('1 development application (1 under review)'));
});
