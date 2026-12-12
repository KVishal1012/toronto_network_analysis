#!/usr/bin/env bash
# Migrate local PostGIS toronto_world database to a remote managed PostGIS host (Cloud SQL / Neon / Render).
# Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
set -euo pipefail

LOCAL_DSN="${LOCAL_WORLD_DATABASE_URL:-postgresql://127.0.0.1:5433/toronto_world}"
TARGET_DSN="${WORLD_DATABASE_URL:-}"
DUMP_PATH="${TMPDIR:-/tmp}/toronto_world_migration.dump"

if [ -z "$TARGET_DSN" ]; then
  echo "Error: Set WORLD_DATABASE_URL to your target Cloud SQL / Neon / Render PostGIS connection string." >&2
  exit 1
fi

echo "1/3 Creating compressed custom-format PostGIS dump at ${DUMP_PATH}..."
pg_dump --format=custom --no-owner --no-acl --file="${DUMP_PATH}" "${LOCAL_DSN}"

echo "2/3 Ensuring PostGIS extension exists on target..."
psql "${TARGET_DSN}" -c "CREATE EXTENSION IF NOT EXISTS postgis;"

echo "3/3 Restoring schema + data to target database..."
pg_restore --no-owner --no-acl --clean --if-exists --dbname="${TARGET_DSN}" "${DUMP_PATH}"

echo "Migration complete! Verify with: curl -sf https://<your-domain>/v1/civic/freshness"
