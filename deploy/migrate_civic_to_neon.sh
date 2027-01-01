#!/usr/bin/env bash
# Migrate ALL ASTER Civic Dashboard tables (Toronto + GTA + ON/Federal) from local PostGIS to Neon Postgres.
# Excludes heavy 3D Twin tables (gta_addresses, property_parcels, address_points, citywide_building_permits)
# so ASTER Civic fits cleanly inside Neon's 512 MB Free Tier.
# Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
set -euo pipefail

LOCAL_DSN="${LOCAL_WORLD_DATABASE_URL:-postgresql://127.0.0.1:5433/toronto_world}"
TARGET_DSN="${WORLD_DATABASE_URL:-${DATABASE_URL:-${POSTGRES_URL_NON_POOLING:-}}}"
DUMP_PATH="${TMPDIR:-/tmp}/aster_civic_neon_migration.dump"

if [ -z "$TARGET_DSN" ]; then
  echo "Error: Set WORLD_DATABASE_URL (or DATABASE_URL / POSTGRES_URL_NON_POOLING) to your Neon Postgres connection string." >&2
  exit 1
fi

CIVIC_TABLES=(
  -t datasets
  -t open_data_sync_runs
  -t toronto_wards
  -t toronto_neighbourhoods
  -t traffic_cameras
  -t civic_jurisdictions
  -t civic_ksi_collisions
  -t civic_ttc_delays
  -t civic_ttc_ridership
  -t civic_waste_assets
  -t civic_park_waste_assets
  -t civic_waste_schedule_summary
  -t civic_311_monthly_summary
  -t civic_watermain_breaks
  -t civic_bridges
  -t civic_capital_budget
  -t civic_health_facilities
  -t civic_ems_performance
  -t civic_er_wait_times
  -t civic_green_spaces
  -t civic_park_facilities
  -t civic_street_trees_ward_summary
  -t civic_cycling_network
  -t civic_traffic_volumes
  -t civic_safety_monthly
  -t civic_safety_premises
  -t civic_safety_neighbourhood_annual
  -t civic_shelter_flow
  -t civic_affordable_housing_pipeline
  -t civic_social_housing_quarterly
  -t civic_climate_monthly
  -t civic_aqhi_latest
  -t civic_hydrometric_latest
  -t civic_beach_water_quality
  -t civic_rentsafe_buildings
  -t civic_str_ward_summary
  -t civic_dinesafe_ward_summary
  -t civic_dinesafe_types
  -t civic_operating_budget
  -t civic_childcare_centres
  -t civic_schools
  -t civic_library_branches
  -t civic_library_annual
  -t civic_council_member_votes
  -t civic_council_votes_annual
  -t civic_lobbyist_subjects
  -t civic_lobbyist_annual
  -t civic_cmhc_housing_annual
  -t civic_statcan_csi_annual
  -t civic_ontario_fir_annual
  -t civic_ontario_fir_expenses
  -t civic_city_wards
  -t civic_city_parks_ward_summary
  -t civic_city_parks_by_class
  -t civic_city_civic_points
  -t civic_city_cycling_ward_summary
  -t civic_city_cycling_by_type
  -t civic_city_311_ward_summary
  -t civic_city_311_by_type
  -t civic_city_311_monthly
  -t civic_city_transit_summary
  -t civic_city_transit_ward_summary
  -t civic_city_transit_routes
)

echo "1/4 Dumping ASTER Civic tables from local PostGIS to ${DUMP_PATH}..."
pg_dump --format=custom --no-owner --no-acl "${CIVIC_TABLES[@]}" --file="${DUMP_PATH}" "${LOCAL_DSN}"

echo "2/4 Enabling postgis and pg_trgm extensions on Neon target..."
psql "${TARGET_DSN}" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS pg_trgm;"

echo "3/4 Restoring Civic tables & indexes to Neon target..."
pg_restore --no-owner --no-acl --clean --if-exists --dbname="${TARGET_DSN}" "${DUMP_PATH}"

echo "4/4 Verifying restored row counts..."
psql "${TARGET_DSN}" -v ON_ERROR_STOP=1 -c "
  SELECT 'datasets' AS tbl, COUNT(*)::bigint AS rows FROM datasets
  UNION ALL SELECT 'civic_jurisdictions', COUNT(*) FROM civic_jurisdictions
  UNION ALL SELECT 'toronto_wards', COUNT(*) FROM toronto_wards
  UNION ALL SELECT 'civic_city_wards', COUNT(*) FROM civic_city_wards
  UNION ALL SELECT 'civic_city_civic_points', COUNT(*) FROM civic_city_civic_points
  UNION ALL SELECT 'civic_city_transit_routes', COUNT(*) FROM civic_city_transit_routes
  UNION ALL SELECT 'civic_er_wait_times', COUNT(*) FROM civic_er_wait_times
  UNION ALL SELECT 'civic_cmhc_housing_annual', COUNT(*) FROM civic_cmhc_housing_annual
  ORDER BY tbl;
"

echo "Neon migration complete!"
