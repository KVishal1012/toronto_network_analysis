# Yonge–Eglinton Pilot Study Area Specification

> **Study Area ID:** `yonge-eglinton-pilot-v1`  
> **Metric Analytical CRS:** `EPSG:2952` — NAD83(CSRS) / MTM zone 10 (units: metres)  
> **Web Display CRS:** `EPSG:4326` — WGS 84 (longitude, latitude)

## 1. Explicit Study Bounds

A bounded ~2.1 km × 2.1 km corridor centered on the Yonge St & Eglinton Ave intersection (Midtown Toronto), capturing dense high-rise intensification, Eglinton Crosstown transit infrastructure, low-rise residential transitions, parks/ravine edges, and active redevelopment:

- **WGS 84 (`EPSG:4326`) Bounding Box:**
  - `west`: `-79.4120` (approx. Avenue Rd)
  - `south`: `43.6970` (approx. Davisville / Merton St)
  - `east`: `-79.3850` (approx. Mount Pleasant / Bayview approach)
  - `north`: `43.7160` (approx. Lytton Blvd / Blythwood Rd)

## 2. Deterministic Regulatory & Integrity Parameters

| Parameter | Value | Basis & Disclosure |
|---|---|---|
| **CSA Z662 Class Location Corridor Half-Width** | `200.0 m` | Standard 200 m assessment area on either side of the pipeline centerline (CSA Z662 Clause 4.3.2). |
| **Class 4 Building Height Proxy** | `>= 12.0 m` | CSA Z662 Class 4 references prevalence of buildings with 4+ storeys. Because Toronto 3D Massing provides roof elevation (`AVG_HEIGHT`) rather than verified interior floor counts, `>= 12.0 m` (~3 m/storey) is used as a disclosed geometric proxy requiring field verification. |
| **Potential Impact Radius ($PIR$)** | $0.00315 \cdot d_{\text{mm}} \cdot \sqrt{p_{\text{kPa}}}$ | Metric conversion of ASME B31.8S / CSA Z662 $PIR_{\text{ft}} = 0.69 \cdot d_{\text{in}} \cdot \sqrt{p_{\text{psi}}}$ (for natural gas). |
| **Active Permit Critical Excavation Buffer** | `30.0 m` | High-priority third-party ground-disturbance screening zone around pipeline right-of-way (Canada Energy Regulator / Ontario One Call prescribed area benchmark). |
| **Active Permit Encroachment Buffer** | `200.0 m` | Corridor-wide development and encroachment monitoring zone aligned with Class Location width. |

## 3. Phase 0 QA Acceptance Gates

1. Zero silent geometry repairs: invalid or empty geometries are quarantined and counted in `data/world-source/qa-report.json`.
2. Every feature carries a valid `dataset_id` linked to an archived SHA-256 checksum and publisher licence record.
3. Missing building heights remain `NULL` (never defaulted to `0.0 m`).
4. Road network QA explicitly reports total edges, total nodes, connected component count, and largest connected component share.
5. Every synthetic pipeline segment carries `data_classification = 'synthetic_demo'` and `tenant_id = 'public_demo'`.
