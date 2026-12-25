#!/usr/bin/env bash
# Fresh Managed PostGIS Bootstrap for Public Cloud Deployment (Render / Cloud SQL / Neon)
# Ensures PostGIS + pg_trgm extensions, applies schema, ingests all 6 civic pillars + ER wait times, and audits health.
set -euo pipefail

TARGET_DSN="${WORLD_DATABASE_URL:-}"
if [ -z "$TARGET_DSN" ]; then
  echo "Error: Set WORLD_DATABASE_URL to your target PostGIS connection string first." >&2
  exit 1
fi

PY_BIN="${PYTHON_BIN:-python3}"
if [ -x ".venv-world/bin/python" ]; then
  PY_BIN=".venv-world/bin/python"
fi

echo "1/4 Enabling PostGIS & pg_trgm extensions..."
psql "${TARGET_DSN}" -c "CREATE EXTENSION IF NOT EXISTS postgis;"
psql "${TARGET_DSN}" -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"

echo "2/4 Applying schema docs/toronto-3d-intelligence/SCHEMA.sql..."
psql "${TARGET_DSN}" -f docs/toronto-3d-intelligence/SCHEMA.sql

echo "3/4 Running full Civic Dashboard + Ontario Health ER wait-time ingestion..."
WORLD_DATABASE_URL="${TARGET_DSN}" "${PY_BIN}" -m world_engine.ingest.load_civic_dashboard --pillars all
WORLD_DATABASE_URL="${TARGET_DSN}" "${PY_BIN}" -m world_engine.ingest.sync_all_dashboard --mode fast --json

echo "4/4 Running strict data health & geometry audit..."
WORLD_DATABASE_URL="${TARGET_DSN}" "${PY_BIN}" -m world_engine.ingest.audit_data_health
