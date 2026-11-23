#!/usr/bin/env sh
# Proprietary Commercial Launcher — Toronto Urban & Subsurface Intelligence
# Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
#
# Starts PostGIS (port 5433), FastAPI World Engine (port 8050), and Vite 3D+2D Client (port 5180).

set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT_DIR"

sh scripts/world_db.sh start
node scripts/prepare-cesium.mjs

.venv-world/bin/uvicorn world_engine.api.main:app --host 127.0.0.1 --port 8050 &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM

echo "Toronto Urban & Subsurface Intelligence UI -> http://127.0.0.1:5180/world.html"
npx vite --config vite.world.config.ts --open /world.html
