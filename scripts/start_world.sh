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

API_PID=""
if curl -fsS http://127.0.0.1:8050/v1/health >/dev/null 2>&1; then
    echo "FastAPI World Engine already active on http://127.0.0.1:8050"
else
    .venv-world/bin/uvicorn world_engine.api.main:app --host 127.0.0.1 --port 8050 --reload --reload-dir world_engine &
    API_PID=$!
    trap '[ -n "$API_PID" ] && kill "$API_PID" 2>/dev/null || true' EXIT INT TERM
    i=0
    until curl -fsS http://127.0.0.1:8050/v1/health >/dev/null 2>&1; do
        i=$((i + 1))
        if [ "$i" -ge 40 ]; then
            echo "Error: FastAPI World Engine did not become ready on :8050" >&2
            exit 1
        fi
        sleep 0.25
    done
fi

echo "Toronto Urban & Subsurface Intelligence UI -> http://127.0.0.1:5180/world.html"
npx vite --config vite.world.config.ts --open /world.html
