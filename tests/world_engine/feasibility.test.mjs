import assert from 'node:assert/strict';
import test from 'node:test';
import { buildScreeningMemoMarkdown, evaluateBylawCompliance } from '../../src/world/feasibility.ts';

test('evaluateBylawCompliance distinguishes as-of-right, minor variance, rezoning, and review_required', () => {
  const compliant = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 60,
    fsiCap: 10.0,
    proposedHeightM: 54,
    proposedLotAreaM2: 2000,
  });
  assert.equal(compliant.pathway, 'as_of_right');

  const minorVar = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 50,
    fsiCap: 10.0,
    proposedHeightM: 58, // +16%
    proposedLotAreaM2: 2000,
  });
  assert.equal(minorVar.pathway, 'minor_variance');

  const zba = evaluateBylawCompliance({
    zoningCode: 'RM',
    znHolding: '(H)',
    heightCapM: 24,
    fsiCap: 2.0,
    proposedHeightM: 90,
    proposedLotAreaM2: 1800,
    shadedOpenSpaceM2: 450,
  });
  assert.equal(zba.pathway, 'rezoning_required');
  assert.equal(zba.hasHoldingSymbol, true);
  assert.ok(zba.flags.some((f) => f.includes('Holding')));
  assert.ok(zba.flags.some((f) => f.includes('Open Space')));

  const outside = evaluateBylawCompliance({
    zoningCode: null,
    znHolding: null,
    heightCapM: null,
    fsiCap: null,
    proposedHeightM: 36,
    proposedLotAreaM2: 1200,
  });
  assert.equal(outside.pathway, 'review_required');
});

test('buildScreeningMemoMarkdown emits structured table and pathway heading', () => {
  const res = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 61,
    fsiCap: 4.5,
    proposedHeightM: 120,
    proposedLotAreaM2: 1500,
  });
  const md = buildScreeningMemoMarkdown(
    {
      lon: -79.3984,
      lat: 43.7068,
      matched_address: '2200 Yonge St',
      ward_name: 'Toronto-St. Pauls',
      neighbourhood_name: 'Yonge-Eglinton',
      zoning: {
        zn_zone: 'CR',
        zn_holding: null,
        fsi_total: 4.5,
        density: null,
        units: null,
        height_cap_m: 61,
        height_cap_stories: 20,
        height_label: 'HT 61.0',
      },
      building: null,
      lidar_elevation: {
        lon: -79.3984,
        lat: 43.7068,
        elevation_cgvd2013_m: 162.4,
        source: '2023 LiDAR',
        within_pilot_bounds: true,
        tool_version: '0.1.0',
      },
      building_permits_within_50m: 2,
      nearby_applications: [],
      nearby_permits: [],
      nearby_road_restrictions: [],
      nearby_civic_facilities: [],
      energy_benchmark: null,
      dossier_sha256: 'abc1234567890def',
      markdown: '',
    },
    res,
    {
      heightM: 120,
      storeys: res.proposedStoreys,
      lotAreaM2: 1500,
      gfaM2: res.estimatedGfaM2,
    }
  );
  assert.ok(md.includes('Pre-Application By-law 569-2013 Screening Memo'));
  assert.ok(md.includes('2200 Yonge St'));
  assert.ok(md.includes('Rezoning Required (ZBA)'));
});

test('evaluateBylawCompliance and Markdown memo support exceptions, Heritage/MTSA flags & white-label branding', () => {
  const res = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 60,
    fsiCap: 5.0,
    proposedHeightM: 50,
    proposedLotAreaM2: 1400,
    znString: 'CR 5.0 (c2.0; r3.0) SS2 (x412)',
    exceptionNumber: 412,
    isHeritage: true,
    inMtsa: true,
  });
  assert.ok(res.flags.some((f) => f.includes('(x412)')));
  assert.ok(res.flags.some((f) => f.includes('Heritage')));
  assert.ok(res.flags.some((f) => f.includes('MTSA')));

  const md = buildScreeningMemoMarkdown(
    {
      lon: -79.3839,
      lat: 43.6534,
      matched_address: '100 Queen St W',
      ward_name: 'Spadina-Fort York',
      zoning: {
        zn_zone: 'CR',
        zn_holding: null,
        fsi_total: 5.0,
        density: null,
        units: null,
        height_cap_m: 60,
        height_cap_stories: 19,
        height_label: 'HT 60',
        zn_string: 'CR 5.0 (c2.0; r3.0) SS2 (x412)',
      },
      building: null,
      lidar_elevation: {
        lon: -79.3839,
        lat: 43.6534,
        elevation_cgvd2013_m: 89.2,
        source: '2023 LiDAR',
        within_pilot_bounds: false,
        tool_version: '0.1.0',
      },
      building_permits_within_50m: 0,
      nearby_applications: [],
      nearby_road_restrictions: [],
      nearby_civic_facilities: [],
      energy_benchmark: null,
      dossier_sha256: 'deadbeef12345678',
      markdown: '',
    },
    res,
    { heightM: 50, storeys: 16, lotAreaM2: 1400, gfaM2: 12320 },
    null,
    { firmName: 'Skyline Urban Strategies', preparedBy: 'Alex Chen' }
  );
  assert.ok(md.includes('Skyline Urban Strategies'));
  assert.ok(md.includes('Alex Chen'));
  assert.ok(md.includes('Does not constitute legal advice or a Registered Professional Planner'));
});

test('evaluateBylawCompliance detects coverage exceedance, HCD/Ravine/SASP/SecondaryPlan overlays & CoA precedents', () => {
  const res = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 25,
    fsiCap: 5.0,
    proposedHeightM: 20,
    proposedLotAreaM2: 6311.25,
    floorplateCoverageRatio: 0.55,
    coverageCapPct: 45,
    policyArea: 'PA2',
    inHcd: true,
    hcdNames: ['Midtown West HCD'],
    inSecondaryPlan: true,
    secondaryPlanNames: ['Yonge-Eglinton'],
    inSasp: true,
    saspCodes: ['SASP 723'],
    inRavine: true,
    inEsa: false,
  });
  assert.equal(res.pathway, 'minor_variance');
  assert.equal(res.proposedCoveragePct, 55);
  assert.equal(res.coverageDeltaPct, 10);
  assert.ok(res.flags.some((f) => f.includes('lot coverage cap')));
  assert.ok(res.flags.some((f) => f.includes('Heritage Conservation District')));
  assert.ok(res.flags.some((f) => f.includes('Secondary Plan')));
  assert.ok(res.flags.some((f) => f.includes('Ravine')));
  assert.ok(res.flags.some((f) => f.includes('Policy Area PA2')));

  const md = buildScreeningMemoMarkdown(
    {
      lon: -79.3984,
      lat: 43.7068,
      matched_address: '2180 Yonge St',
      ward_name: 'Toronto-St. Pauls',
      parcel: {
        parcel_id: 'pb-10578853',
        feature_type: 'COMMON',
        lot_area_m2: 6311.25,
        perimeter_m: 340,
        est_frontage_m: 62.1,
        est_depth_m: 101.6,
        stated_area_raw: null,
        geometry_4326: null,
      },
      zoning: {
        zn_zone: 'CR',
        zn_holding: null,
        fsi_total: 5.0,
        density: null,
        units: null,
        height_cap_m: 25,
        height_cap_stories: 8,
        height_label: 'HT 25',
        coverage_pct: 45,
        policy_area: 'PA2',
      },
      coa_precedent_stats: {
        radius_m: 500,
        total_500m: 90,
        approved_500m: 64,
        refused_500m: 10,
        other_500m: 16,
        approval_rate_pct: 86.5,
        recent_24m_count: 14,
      },
      building: null,
      lidar_elevation: {
        lon: -79.3984,
        lat: 43.7068,
        elevation_cgvd2013_m: 160.7,
        source: '2023 LiDAR',
        within_pilot_bounds: true,
        tool_version: '0.1.0',
      },
      building_permits_within_50m: 0,
      nearby_applications: [],
      nearby_road_restrictions: [],
      nearby_civic_facilities: [],
      energy_benchmark: null,
      dossier_sha256: 'cafe1234567890ab',
      markdown: '',
    },
    res,
    { heightM: 20, storeys: 6, lotAreaM2: 6311.25, gfaM2: 20827 }
  );
  assert.ok(md.includes('Cadastral Property Parcel (`pb-10578853`)'));
  assert.ok(md.includes('Lot Coverage | 55% | 45% | +10%'));
  assert.ok(md.includes('Committee of Adjustment Local Precedents (within 500 m)'));
  assert.ok(md.includes('86.5%'));
});

test('buildScreeningMemoMarkdown includes Multi-Parcel Land Assembly table when assembled', () => {
  const res = evaluateBylawCompliance({
    zoningCode: 'CR',
    znHolding: null,
    heightCapM: 60,
    fsiCap: 5.0,
    proposedHeightM: 54,
    proposedLotAreaM2: 3250,
  });
  const md = buildScreeningMemoMarkdown(
    {
      lon: -79.3984,
      lat: 43.7068,
      matched_address: '2180 Yonge St',
      ward_name: 'Toronto-St. Pauls',
      zoning: {
        zn_zone: 'CR',
        zn_holding: null,
        fsi_total: 5.0,
        density: null,
        units: null,
        height_cap_m: 60,
        height_cap_stories: 19,
        height_label: 'HT 60',
      },
      building: null,
      lidar_elevation: {
        lon: -79.3984,
        lat: 43.7068,
        elevation_cgvd2013_m: 160.2,
        source: '2023 LiDAR',
        within_pilot_bounds: true,
        tool_version: '0.1.0',
      },
      building_permits_within_50m: 0,
      nearby_applications: [],
      nearby_road_restrictions: [],
      nearby_civic_facilities: [],
      energy_benchmark: null,
      dossier_sha256: 'abc123',
      markdown: '',
    },
    res,
    { heightM: 54, storeys: 17, lotAreaM2: 3250, gfaM2: 14000 },
    null,
    { firmName: 'Northline Urban', preparedBy: 'Jordan', shareId: 'sh-test123' },
    {
      parcel_count: 2,
      parcels: [
        {
          parcel_id: 'pb-101',
          feature_type: 'COMMON',
          area_m2: 1800,
          est_frontage_m: 30,
          est_depth_m: 60,
          lon: -79.3984,
          lat: 43.7068,
          address: '2180 Yonge St',
        },
        {
          parcel_id: 'pb-102',
          feature_type: 'COMMON',
          area_m2: 1450,
          est_frontage_m: 25,
          est_depth_m: 58,
          lon: -79.3981,
          lat: 43.7068,
          address: '2184 Yonge St',
        },
      ],
      combined_area_m2: 3250,
      combined_area_sqft: 34982.7,
      combined_perimeter_m: 230,
      est_frontage_m: 55,
      est_depth_m: 59,
      is_contiguous: true,
      centroid_lon: -79.3982,
      centroid_lat: 43.7068,
      zoning_codes: ['CR'],
      min_fsi_cap: 5,
      max_fsi_cap: 5,
      min_height_cap_m: 60,
      max_height_cap_m: 60,
      overlay_flags: {
        is_heritage: false,
        in_hcd: false,
        in_mtsa: true,
        in_secondary_plan: false,
        in_sasp: false,
        in_ravine: false,
        in_esa: false,
      },
      merged_geometry_4326: null,
      assembly_sha256: 'deadbeefassemblyhash',
    }
  );
  assert.ok(md.includes('## Multi-Parcel Land Assembly'));
  assert.ok(md.includes('pb-101'));
  assert.ok(md.includes('Contiguous Union'));
});
