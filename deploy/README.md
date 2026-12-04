# ASTER Civic Twin — Staging Deployment & Data Operations Guide

## 1. Build & Run Staging Stack (Single-Service UI + API + PostGIS)

```bash
docker compose -f docker-compose.staging.yml up --build -d
```

Once healthy, open:
- Civic Twin UI: `http://localhost:8050/world.html`
- API Health: `http://localhost:8050/v1/health`
- Data Freshness JSON: `http://localhost:8050/v1/civic/freshness`

## 2. Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `WORLD_DATABASE_URL` | `postgresql://127.0.0.1:5433/toronto_world` | PostGIS connection DSN |
| `WORLD_SERVE_STATIC` | `0` (`1` in Docker) | Serves built `dist-world/` assets & `world.html` directly from FastAPI |
| `WORLD_CORS_ORIGINS` | `http://127.0.0.1:5180,http://localhost:5180` | Comma-separated allowed CORS origins |

## 3. Audit City of Toronto Open Data Freshness

Run locally against the active database:

```bash
.venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only
```

Check upstream Toronto Open Data CKAN package timestamps:

```bash
.venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-ckan --json
```
