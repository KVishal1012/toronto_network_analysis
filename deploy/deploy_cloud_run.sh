#!/usr/bin/env bash
# Deploy ASTER Civic Twin directly from source to Google Cloud Run (Toronto region).
# Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${CLOUD_RUN_REGION:-northamerica-northeast2}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-aster-civic-twin}"

if [ -z "$PROJECT_ID" ]; then
  echo "Error: Set GOOGLE_CLOUD_PROJECT or run 'gcloud config set project <PROJECT_ID>' first." >&2
  exit 1
fi

if [ -z "${WORLD_DATABASE_URL:-}" ]; then
  echo "Error: Set WORLD_DATABASE_URL to your PostGIS connection string (e.g. Cloud SQL / Neon / Supabase)." >&2
  exit 1
fi

CORS_ORIGINS="${WORLD_CORS_ORIGINS:-http://localhost:8080,http://127.0.0.1:5180}"

echo "Deploying ${SERVICE_NAME} to Cloud Run (${REGION}) in project ${PROJECT_ID}..."
gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --dockerfile Dockerfile.world \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --memory 2Gi \
  --cpu 1 \
  --set-env-vars "WORLD_SERVE_STATIC=1,WORLD_DATABASE_URL=${WORLD_DATABASE_URL},WORLD_CORS_ORIGINS=${CORS_ORIGINS}"
