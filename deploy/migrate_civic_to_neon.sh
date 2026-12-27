#!/usr/bin/env bash
# Migrate ONLY the 24 ASTER Civic Dashboard tables (~202 MB) from local PostGIS to Neon Postgres.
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
  -t civic_ksi_collisions
  -t civic_ase_cameras
  -t civic_ttc_delays
  -t civic_waste_assets
  -t civic_waste_schedule_summary
  -t civic_311_monthly_summary
  -t civic_watermain_breaks
  -t civic_bridges
  -t civic_capital_budget
  -t civic_health_facilities
  -t civic_ems_performance
  -t civic_green_spaces
  -t civic_park_facilities
  -t civic_street_trees_ward_summary
  -t civic_er_wait_times
  -t civic_cycling_network
  -t civic_traffic_volumes
  -t civic_ttc_ridership
  -t civic_park_waste_assets
  -t civic_safety_monthly
  -t civic_safety_premises
  -t civic_safety_neighbourhood_annual
  -t civic_shelter_flow
  -t civic_affordable_housing_pipeline
  -t civic_social_housing_quarterly
)

echo "1/4 Dumping 24 ASTER Civic tables from local PostGIS to ${DUMP_PATH}..."
pg_dump --format=custom --no-owner --no-acl "${CIVIC_TABLES[@]}" --file="${DUMP_PATH}" "${LOCAL_DSN}"

echo "2/4 Enabling postgis and pg_trgm extensions on Neon target..."
psql "${TARGET_DSN}" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS pg_trgm;"

echo "3/4 Restoring Civic tables & indexes to Neon target..."
pg_restore --no-owner --no-acl --clean --if-exists --dbname="${TARGET_DSN}" "${DUMP_PATH}"

echo "4/4 Verifying restored row counts..."
psql "${TARGET_DSN}" -v ON_ERROR_STOP=1 -c "
  SELECT 'datasets' AS tbl, COUNT(*)::bigint AS rows FROM datasets
  UNION ALL SELECT 'toronto_wards', COUNT(*) FROM toronto_wards
  UNION ALL SELECT 'toronto_neighbourhoods', COUNT(*) FROM toronto_neighbourhoods
  UNION ALL SELECT 'civic_ksi_collisions', COUNT(*) FROM civic_ksi_collisions
  UNION ALL SELECT 'civic_cycling_network', COUNT(*) FROM civic_cycling_network
  UNION ALL SELECT 'civic_traffic_volumes', COUNT(*) FROM civic_traffic_volumes
  UNION ALL SELECT 'civic_ttc_delays', COUNT(*) FROM civic_ttc_delays
  UNION ALL SELECT 'civic_ttc_ridership', COUNT(*) FROM civic_ttc_ridership
  UNION ALL SELECT 'civic_park_waste_assets', COUNT(*) FROM civic_park_waste_assets
  UNION ALL SELECT 'civic_er_wait_times', COUNT(*) FROM civic_er_wait_times
  ORDER BY tbl;
"

echo "Neon migration complete!"
