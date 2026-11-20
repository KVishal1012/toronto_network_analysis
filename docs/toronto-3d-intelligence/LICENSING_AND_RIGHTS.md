# Licensing, Commercial IP Boundaries & Data Rights Governance

> **Product:** Toronto Urban & Subsurface Intelligence Simulator  
> **Branch:** `toronto-3d-intelligence`  
> **Effective:** November 19, 2026  
> **Disclaimer:** This document is an engineering and product rights register, not formal legal counsel. Review with commercial IP counsel prior to enterprise customer contracts.

---

## 1. Software Intellectual Property Boundary

This branch (`toronto-3d-intelligence`) evolved from the finished ASTER competition repository (`codex/aster-toronto-explorer`, commit `c18171d`), which was released under the MIT License for the Toronto Open Data Awards.

To protect the commercial venture cleanly:
- **Proprietary Code (All Rights Reserved):** All new backend, ingestion, pipeline-integrity, scenario, API, and 3D client modules under `world_engine/`, `src/world/`, `docs/toronto-3d-intelligence/`, `tests/world_engine/`, and `scripts/world_db.sh` are **All Rights Reserved** proprietary software owned by Koushik Annamalai.
- **Legacy Competition Code:** Original ASTER modules (`src/planning/`, `server/`, `docs/award-submission-draft.md`) remain isolated and unmodified on `codex/aster-toronto-explorer`.
- **No Copyleft Contagion:** Proprietary modules must never statically link GPL code or embed restricted third-party basemap/tile data into the analytical store.

---

## 2. Dataset Commercial Rights Register

Every dataset ingested by `world_engine/ingest/` MUST pass a machine-verifiable rights check and store its immutable SHA-256 hash, CKAN metadata JSON, and publisher licence webpage HTML under `data/world-source/`.

| Dataset | Publisher | Licence | Commercial SaaS Permitted? | Mandatory Attribution & Restrictions |
|---|---|---|---|---|
| **3D Massing (2025 + Historical)** | City of Toronto / City Planning | Open Government Licence – Toronto (OGL-Toronto) | **Yes** | *"Contains information licensed under the Open Government Licence – Toronto."* Archive portal HTML because CKAN API reports `notspecified`. Preserve City Planning illustrative-use notice (not survey-grade; roof heights are not verified floor counts). |
| **Toronto Centreline (TCL v2)** | City of Toronto | OGL-Toronto | **Yes** | Mandatory OGL-Toronto attribution. Linear geometry only; does not assert real-time passability or turn restrictions. |
| **Neighbourhoods** | City of Toronto | OGL-Toronto | **Yes** | Mandatory OGL-Toronto attribution. |
| **Active Building Permits** | City of Toronto | OGL-Toronto | **Yes** | Mandatory OGL-Toronto attribution. Administrative permit record only; does **not** prove physical excavation or Ontario One Call locate status. |
| **Topographic Mapping — Waterbodies / Rivers** | City of Toronto | OGL-Toronto | **Yes** | Mandatory OGL-Toronto attribution. Surface water reference only; not a calibrated hydraulic flood model. |
| **Ontario EWRB / Municipal Energy** | Government of Ontario / City of Toronto | OGL-Ontario / OGL-Toronto | **Yes** | Mandatory OGL-Ontario & OGL-Toronto attributions; field-limited derivatives only. |
| **TRCA Flood Plain Data** | Toronto and Region Conservation Authority | Proprietary / Restricted | **NO (without executed licence)** | **EXCLUDED from ingestion.** External viewer reference link only until a commercial TRCA data-sharing agreement is signed. |
| **Synthetic Subsurface Pipeline Corridor** | Proprietary (Owner) | All Rights Reserved | **Yes** | Must carry `data_classification = 'synthetic_demo'` in DB, API responses, and UI badges. Never represent as real utility infrastructure. |
| **Customer Subsurface Assets (BYON)** | Enterprise Customer | Customer Confidential | **Yes (Tenant-Isolated)** | Strict `tenant_id` logical/schema isolation. Never exported to public builds, shared caches, or cross-tenant analytics. |

---

## 3. Basemap & 3D Tile Commercial Guardrails

| Provider | Commercial SaaS Rule | Action in This Product |
|---|---|---|
| **OpenStreetMap (`tile.openstreetmap.org`)** | **PROHIBITED** for commercial SaaS production under OSMF Tile Usage Policy. | Never hardcode OSM public tiles in commercial deployments. Use self-hosted Protomaps PMTiles (ODbL attribution) or commercial MapTiler / Mapbox key. |
| **Esri World Imagery** | Requires commercial ArcGIS Platform subscription. | Optional pluggable basemap only with customer/commercial API key. |
| **Google Maps Photorealistic 3D Tiles** | Commercial billing required; **strictly prohibits caching or deriving analytical data**. | Display-only optional layer if credentialed; **zero** tile geometry enters PostGIS or analytical calculations. |

---

## 4. Open-Source Software Dependency Audit

| Dependency | Version / Runtime | Licence | Commercial SaaS Compatibility |
|---|---|---|---|
| **PostgreSQL** | 14.x / 15.x | PostgreSQL License (MIT/BSD-like) | Fully compatible |
| **PostGIS** | 3.5.x | GPL-2.0+ | **Compatible for SaaS / service architecture:** Runs as an independent database server process accessed over wire protocol (`psycopg`); does not trigger copyleft obligations on proprietary API/client code. |
| **FastAPI / Pydantic / Uvicorn** | Python | MIT / BSD-3 | Fully compatible |
| **psycopg (v3)** | Python | LGPL-3.0 | **Compatible:** Dynamically imported standard Python package; unmodified library. |
| **NetworkX / Shapely / PyProj / NumPy** | Python | BSD-3 / MIT | Fully compatible |
| **DuckDB** | Python | MIT | Fully compatible |
| **GDAL / PROJ / GEOS** | System | MIT / X11 / LGPL-2.1 | Compatible (system CLI / shared libs) |
| **CesiumJS** | 1.145.0 | Apache-2.0 | Fully compatible (retain NOTICE/LICENSE) |
| **MapLibre GL** | 6.9.0 | BSD-3 | Fully compatible (retain LICENSE) |
| **React / Vite / Lucide** | Node | MIT / ISC | Fully compatible |
