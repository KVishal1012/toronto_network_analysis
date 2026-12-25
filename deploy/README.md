# ASTER Civic Twin — Staging Deployment & Data Operations Guide

## 1. Local Docker Staging Stack (Single-Service UI + API + PostGIS)

```bash
docker compose -f docker-compose.staging.yml up --build -d
```

Once healthy, open:
- Civic Twin UI: `http://localhost:8050/world.html`
- API Health: `http://localhost:8050/v1/health`
- Data Freshness JSON: `http://localhost:8050/v1/civic/freshness`
- Weekly Civic Change Digest JSON: `http://localhost:8050/v1/civic/digest`

## 2. Cloud Staging Blueprints (No Local Docker Required)

### Option A — Render (`render.yaml`)
1. Connect this repository (`toronto-3d-intelligence` branch) as a **Render Blueprint**.
2. Render provisions the `aster-civic-twin` Docker web service (`Dockerfile.world`) and the managed PostgreSQL database `aster-civic-postgis`.
3. Enable the `postgis` extension in the managed database (`CREATE EXTENSION IF NOT EXISTS postgis;`) and load `docs/toronto-3d-intelligence/SCHEMA.sql` + Toronto datasets.

### Option B — Google Cloud Run (`cloudbuild.yaml` / `deploy/deploy_cloud_run.sh`)
```bash
export GOOGLE_CLOUD_PROJECT="<your-gcp-project>"
export WORLD_DATABASE_URL="postgresql://user:pass@host:5432/toronto_world"
./deploy/deploy_cloud_run.sh
```
Or trigger automated builds via Cloud Build:
```bash
gcloud builds submit --config cloudbuild.yaml --substitutions=_REGION=northamerica-northeast2
```

### Option C — Vercel (`aster-civic`) + Neon Postgres (512 MB Free Tier)
1. Attach a **Neon Postgres** store in the Vercel Storage tab (provisions `DATABASE_URL` / `POSTGRES_URL_NON_POOLING` automatically).
2. Migrate the 24 Civic-only PostGIS tables (~202 MB, excluding the 850 MB 3D Twin tables):
   ```bash
   export WORLD_DATABASE_URL="<your-neon-non-pooling-connection-string>"
   ./deploy/migrate_civic_to_neon.sh
   ```
3. Vercel builds `dist-world/` via `npm run build:civic` (`VITE_EDITION=planning VITE_SHOW_TWIN_SWITCH=false`) and routes `/v1/*` to `api/index.py`.

## 3. Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `WORLD_DATABASE_URL` | `postgresql://127.0.0.1:5433/toronto_world` | PostGIS connection DSN |
| `WORLD_SERVE_STATIC` | `0` (`1` in Docker/Cloud) | Serves built `dist-world/` assets & `world.html` directly from FastAPI |
| `VITE_EDITION` | `planning` (`enterprise` unlocks utility demo layers) | Controls commercial planning vs utility demo UI |
| `WORLD_ENFORCE_QUOTAS` | `0` (`1` in production SaaS) | Enforces daily Free tier quotas (10 dossiers, 5 Copilot asks) |
| `STRIPE_SECRET_KEY` / `STRIPE_WEBHOOK_SECRET` | unset (Founding Pilot contact mode) | Enables Stripe Checkout & webhook plan activation |
| `RESEND_API_KEY` / `SMTP_HOST` | unset (dry-run mode) | Sends automated weekly project digest emails |
| `WORLD_ADMIN_TOKEN` | unset | Authorizes `POST /v1/admin/orgs/{org_id}/plan` |
| `PORT` | `8050` | HTTP bind port (set automatically by Cloud Run / Render) |
| `WORLD_CORS_ORIGINS` | `http://127.0.0.1:5180,http://localhost:5180` | Comma-separated allowed CORS origins |

### Database Migration & Scheduled Sync (Public Cloud)
1. **Fresh Managed PostGIS Bootstrap** (creates PostGIS + `pg_trgm`, applies `SCHEMA.sql`, ingests all 6 Civic Dashboard pillars + Ontario Health ER Wait Times, and audits health):
   ```bash
   export WORLD_DATABASE_URL="postgresql://user:pass@host:5432/toronto_world"
   ./deploy/bootstrap_dashboard_db.sh
   ```
2. **Or migrate existing local PostGIS snapshot**:
   ```bash
   export WORLD_DATABASE_URL="postgresql://user:pass@host:5432/toronto_world"
   ./deploy/cloud_run_migrate.sh
   ```
3. **Scheduled Data Sync (GitHub Actions + Render Cron)**:
   - Configure repository secret `WORLD_DATABASE_URL` in GitHub Settings → Secrets to enable `.github/workflows/nightly-open-data-sync.yml` (runs daily at `08:00 UTC` via `python -m world_engine.ingest.sync_all_dashboard --mode full --json`).
   - `render.yaml` also provisions `aster-civic-nightly-sync` (Render Cron at `0 8 * * *`).
   - Inspect sync runs live in the UI under **Sources → Scheduled Sync History** or via `GET /v1/dashboard/sync-status`.

## 4. Automated CI (`.github/workflows/civic-twin-ci.yml`)

Runs automatically on every push / PR to `toronto-3d-intelligence`:
- **Frontend**: `npm ci`, `npm run build:world`, and pure-TS unit tests (`node --experimental-strip-types --test tests/world_engine/*.test.mjs`).
- **Backend**: `python -m compileall`, GTFS-RT binary protobuf decoder tests, and PBKDF2-HMAC-SHA256 workspace auth verification.

## 5. Toronto Open Data Audit & Live Sync

Audit local freshness vs. PostGIS:
```bash
.venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-only
```

Check upstream Toronto Open Data CKAN package timestamps (Applications, Permits, Road Restrictions, Cameras):
```bash
.venv-world/bin/python -m world_engine.ingest.refresh_open_data --check-ckan --json
```

Apply an idempotent live sync (`--dataset all | roads | cameras | applications | permits`):
```bash
.venv-world/bin/python -m world_engine.ingest.refresh_open_data --apply --dataset all --json
```
