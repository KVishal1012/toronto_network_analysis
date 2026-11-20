# Toronto Urban & Subsurface Intelligence — 3D Spatial World Model & Pipeline Integrity Digital Twin

> **Commercial Product & Architecture Specification | November 18, 2026**  
> **Working product name:** Toronto Urban & Subsurface Intelligence Simulator  
> **Branch:** `toronto-3d-intelligence`  
> **Tagline:** Investigate the connected city. Audit subsurface risk. Simulate surface–subsurface ripple effects. Export verifiable evidence.

---

## 1. Vision & Commercial Strategy

Build an interactive **3D spatial and subsurface intelligence platform for Toronto** that connects buildings, roads, public services, terrain, active construction permits, and buried linear infrastructure (energy pipelines and utilities) across time.

Rather than selling a generic "3D map viewer," the product is structured as **One Shared 3D Spatial World Engine** serving **Two High-ROI Commercial Workflows**:

1. **Public Surface Twin (Pre-Built Subscription Base):** A continuously maintained, versioned 2D/3D state of Toronto built from verified open datasets (3D Massing snapshots, Centreline road networks, Active Building Permits, Waterbodies/Flood context, and Public Facilities).
2. **Enterprise Vertical Modules ("Bring Your Own Asset Layer"):**
   - **Vertical A — Energy Pipeline & Subsurface Integrity:** Automated **CSA Z662 / PHMSA Class Location (Class 1–4)** and **High Consequence Area (HCA)** audits using 3D building heights/storeys, **Potential Impact Radius ($PIR$)** hazard footprint exposure, temporal urban encroachment tracking, third-party excavation permit alerts, and coupled surface–subsurface "Integrity Dig" closure simulations.
   - **Vertical B — Urban Development & Infrastructure Due Diligence:** 15-minute multimodal/pedestrian reachability, historical vs. proposed massing density evolution, construction road-closure impact, and automated planning rationale evidence packets.

**One-sentence pitch:** A verifiable 3D surface-and-subsurface digital twin that lets utilities, engineering consultancies, and urban planners test *what-if* scenarios, audit regulatory pipeline and infrastructure risk against city growth, and export audit-ready evidence briefs.

### The essential difference

| System | What it provides | What it cannot do by itself |
|---|---|---|
| 2D GIS viewer | Locations, boundaries, attributes, flat spatial queries | Verify 3D storey counts (e.g., CSA Z662 Class 4 buildings) or reason across coupled scenarios |
| 3D city model | Building height, massing, terrain, visual context | Calculate trustworthy consequences or regulatory metrics simply by looking 3D |
| Traditional Pipeline Integrity (ILI) tool | Internal pipe-wall corrosion, crack anomalies, metallurgical calculations | Track rapid 3D urban densification, active third-party excavation permits, or surface traffic ripple effects above the pipe |
| **Proposed Product** | **Versioned 2D/3D city state + subsurface asset overlay + deterministic scenario engine + constrained evidence agent** | **Does not replace physical finite-element metallurgy, hydraulic flood modeling, or microsimulation without validated models** |

**Product principle:** The **3D view shows the surface and subsurface world**. The **spatial engine calculates deterministic topological and regulatory relationships**. The **simulation engine tests baseline vs. changed assumptions**. The **AI assistant compiles audit-ready, cited evidence reports**.

---

## 2. Core User Experiences (Surface + Subsurface Unified)

### A. Investigate — Understand Toronto & Its Subsurface Corridors as a Connected System

A user selects a building, street, neighborhood, or buried pipeline segment. The system displays:

- **Surface Context:** 3D building form, verified height/estimated storey classification, connected road segments, walking routes, and nearby public assembly facilities (schools, hospitals, transit stations, parks).
- **Subsurface & Pipeline Integrity Context (Vertical A):**
  - Buried pipeline geometry (`LineStringZ` with depth-of-cover where available), diameter ($d$), Maximum Allowable Operating Pressure ($p$ / MAOP), material, and isolation valves.
  - **Automated CSA Z662 Class Location & HCA Audit:** Deterministic count of buildings, 4+ storey buildings (Class 4 trigger), and identified public assembly sites within the standard 200 m class assessment corridor.
  - **Hazard Footprint:** Deterministic **Potential Impact Radius** ($PIR = 0.69 \cdot d \cdot \sqrt{p}$, per ASME B31.8S / CSA Z662) intersecting 3D buildings and critical facilities.
  - **Geohazard Crossings:** Identification of watercourse/ravine crossings and flood-plain overlaps where scour or bank erosion threatens depth of cover.
- **Provenance Guarantee:** Source dataset, snapshot timestamp, CRS, confidence level, and explicit data limitations for every metric.

### B. City Ripple — Simulate How One Surface or Subsurface Change Spreads

A user triggers a scenario change—such as a street closure, a new high-rise building, a pipeline valve isolation, or an **Integrity Dig** (excavating a street to repair an inline inspection anomaly).

```text
Subsurface Anomaly / Integrity Dig OR Surface Change
                        |
                        v
     Identify coupled subsurface & surface edges
                        |
                        v
  Recalculate corridor exposure (PIR / 200m Class zone)
  AND recalculate surface road / pedestrian network graph
                        |
                        v
            Compare BASELINE vs SCENARIO
                        |
                        v
     Render impacted buildings, valves, and detours
                    in 2D & 3D
                        |
                        v
   Export Audit-Ready Engineering & Municipal Impact Brief
```

**Three high-value deterministic scenarios:**
1. **Road Closure / Accessibility Ripple:** Disable one road segment and measure the resulting change in network reachability to selected public services.
2. **Coupled "Integrity Dig" Ripple:** Select a buried pipeline anomaly requiring excavation. The engine automatically disables the surface road segment(s) directly above the dig site, calculates the valve isolation section, and measures the surface detour and emergency access impact on surrounding buildings.
3. **Hazard / Valve Isolation Exposure:** Simulate an isolation or release between Valve A and Valve B, rendering the 3D $PIR$ exposure zone, listing affected high-occupancy structures, and computing emergency responder routing around the cordon.

### C. Rewind & Replay — Urban Encroachment & Skyline Evolution Across Time

A user moves a timeline across historical data snapshots (and active permit layers):

- **Skyline & Massing Evolution:** Compare 3D building massing at two recorded dates (leveraging City of Toronto historical 3D Massing releases), highlighting added, removed, or modified structures within dataset coverage.
- **Pipeline Encroachment & Class Location Upgrade Detection:** Automatically compute where new multi-storey buildings erected between Snapshot $T_1$ and Snapshot $T_2$ within 200 m of a pipeline corridor push a segment across a regulatory threshold (e.g., CSA Z662 Class 2/3 $\rightarrow$ Class 4).
- **Third-Party Excavation Threat Screening:** Intersect **Active Building Permits** with a configurable right-of-way buffer (e.g., 30 m / 200 m) to flag potential third-party excavation activity near high-pressure mains.
- **Epistemic Hygiene:** Strictly distinguish **observed historical state**, **active permit administrative record** (*a permit does not prove physical excavation has started*), **synthetic demo assets**, and **hypothetical scenarios**.

---

## 3. Coherent System Architecture

```mermaid
flowchart TB
    A["Toronto Open Data (3D Massing, TCL, Permits, Water)"] --> B["Ingestion + Provenance + CRS/Topology QA"]
    P["Enterprise / Synthetic Subsurface Layer (Pipelines, Valves, ILI Anomalies)"] --> B
    B --> C["Spatial World State: PostGIS / GeoParquet"]
    C --> D["Deterministic Spatial & Regulatory Engine: Network Graph, PIR Buffer, CSA Z662 Class Counts"]
    C --> E["3D Scene Pipeline: 3D Tiles (Surface Massing + Subsurface Cutaway)"]
    D --> F["Scenario Engine: Baseline vs Changed State (Road Closure / Integrity Dig / Encroachment)"]
    F --> G["Impact Metrics + Traceable Evidence Records"]
    D --> G
    G --> H["Constrained Explanation & Audit-Brief Agent"]
    E --> I["Web Client: Linked 2D MapLibre + 3D CesiumJS"]
    G --> I
    H --> I
    J["Temporal Snapshots"] --> C
    J --> F
```

### Architectural Layers

| Layer | Role | Candidate Technologies |
|---|---|---|
| **Data Acquisition** | Ingest public municipal datasets + tenant/synthetic pipeline layers | Python, CKAN APIs, GeoPandas, OGR/GDAL |
| **Spatial World State** | Store versioned 2D/3D surface features, graphs, and subsurface linear assets | PostgreSQL + PostGIS, GeoParquet, DuckDB |
| **Deterministic Analysis** | Network routing, linear referencing (`ST_LineInterpolatePoint`), $PIR$ buffers, Class Location counts | PostGIS, pgRouting / NetworkX, Shapely |
| **3D Processing** | Convert building massing, terrain, and subsurface utility corridors for web streaming | OGC 3D Tiles, glTF, py3dtiles / GDAL |
| **Web Client** | Linked 2D/3D viewport with underground cutaway mode and timeline slider | CesiumJS (3D) + MapLibre GL (linked 2D) |
| **API Layer** | Typed endpoints for snapshots, scenarios, integrity audits, and evidence export | FastAPI, Pydantic |
| **Constrained AI Agent** | Translate questions into tool calls and generate cited regulatory/planning briefs | Tool-calling LLM with strict zero-invented-numbers guardrails |
| **Verification & QA** | Validate CRS units, topology connectivity, linear referencing, and scenario reversibility | pytest, PostGIS SQL assertions, synthetic fixtures |

---

## 4. The Surface + Subsurface Spatial World Model

The world model is a **structured, versioned relational and graph representation** of Toronto's surface and subsurface corridors.

```mermaid
flowchart LR
    N["Neighbourhood"] -->|contains| B["Building (2D + 3D Massing)"]
    N -->|contains| R["Road Segment"]
    B -->|has active| PM["Building / Excavation Permit"]
    B -->|within 200m / PIR of| PS["Pipeline Segment"]
    PS -->|buried beneath| R
    PS -->|bounded by| V["Isolation Valve"]
    PS -->|hosts| IA["Integrity Anomaly (Linear Ref)"]
    S["Scenario (Dig / Closure / Massing)"] -->|modifies| R
    S -->|modifies| PS
    S -->|produces| O["Audit & Impact Evidence Record"]
    T["Snapshot"] -->|versions| B
    T -->|versions| PS
```

### Core Data Objects

1. `datasets` & `snapshots`: Provider, license, retrieval date, effective date, source CRS, vertical datum, and QA notes.
2. `features` & `buildings_3d`: Stable feature ID, footprint geometry, 3D geometry/tile reference, verified roof/eave height, derived storey band (with explicit confidence flag).
3. `network_nodes` & `network_edges`: Surface road/pedestrian connectivity, traversal cost, and vertical coupling to underlying utility segments.
4. `building_permits`: Permit number, status, permit type (e.g., new building, demolition, plumbing/drain/excavation proxy), issue date, parcel/point geometry.
5. `pipeline_segments`: Segment ID, 3D centerline (`LineStringZ`), nominal diameter ($d$), MAOP ($p$), material, installation year, calculated Potential Impact Radius ($PIR$), current CSA Z662 Class Location (1–4), and `data_classification` (`synthetic_demo`, `public_macro_corridor`, or `customer_confidential`).
6. `pipeline_components`: Isolation valves, regulator stations, cathodic protection test stations, and watercourse crossing markers.
7. `integrity_anomalies`: Linearly referenced anomaly records (`measure_m` along segment), anomaly category (`metal_loss`, `dent`, `geohazard_scour`), Estimated Repair Factor ($ERF$), and inspection timestamp.
8. `scenarios`, `scenario_changes`, & `scenario_results`: Reproducible input definitions, modified edges/segments, and deterministic output metrics with SHA-256 input hashes.

---

## 5. Data Strategy: Public Surface Data + "Bring Your Own Network" (BYON)

| Need | Source / Strategy | Commercial & Licensing Role |
|---|---|---|
| **3D Buildings & Historical Snapshots** | [Toronto 3D Massing](https://open.toronto.ca/dataset/3d-massing/) (including Q2 2026 historical releases) | Surface baseline, height/storey calculation for Class 4 audits, and Rewind & Replay encroachment |
| **Road Network & Right-of-Way** | [Toronto Centreline (TCL)](https://open.toronto.ca/dataset/toronto-centreline-tcl/) | Routable surface network and standard municipal right-of-way alignment |
| **2D Footprint Cross-Check** | [Topographic Mapping — Building Outlines](https://open.toronto.ca/dataset/topographic-mapping-building-outlines/) | Footprint QA against 3D massing |
| **Excavation & Encroachment Proxy** | [Building Permits — Active Permits](https://open.toronto.ca/dataset/building-permits-active-permits/) | Flag active construction permits near pipeline corridors |
| **Geographic Units** | [Toronto Neighbourhoods](https://open.toronto.ca/dataset/neighbourhoods/) | Area aggregation and reporting |
| **Watercourses & Geohazards** | [Topographic Mapping — Waterbodies / Rivers](https://open.toronto.ca/dataset/topographic-mapping-waterbodies-rivers/) & [TRCA Flood Plain Viewer](https://trca.ca/conservation/flood-risk-management/flood-plain-map-viewer/) | Identify pipeline watercourse crossings; verify TRCA licensing before any data extraction |
| **Pipeline & Subsurface Assets** | **MVP Demo:** Explicitly labeled synthetic high-pressure urban main under Yonge–Eglinton + public macro utility corridor alignments.<br>**Enterprise Product:** Customer-uploaded confidential GIS layer (BYON). | Solves critical-infrastructure confidentiality while demonstrating real 3D surface–subsurface analytics |

---

## 6. Four Flagship Demonstration Workflows (Yonge–Eglinton Pilot)

### Demo 1 — The "Surface–Subsurface Cascade" (Integrity Dig & Road Closure Ripple)
- **Trigger:** An inline inspection anomaly on synthetic Pipeline Segment `#YE-104` beneath Eglinton Ave requires a 2-week excavation (Integrity Dig).
- **Computation:**
  1. Identify the isolation valve section bounding `#YE-104`.
  2. Disable the coupled surface road edge(s) on the Toronto Centreline graph directly above the excavation footprint.
  3. Recompute pedestrian/vehicular network reachability to nearby public services and transit entrances.
- **Output:** Linked 2D/3D view showing the subsurface anomaly, the excavated street closure, baseline vs. scenario travel distance deltas, and disconnected origins.

### Demo 2 — Automated CSA Z662 Class Location & Hazard Exposure Audit
- **Trigger:** User selects a pipeline corridor segment and runs **Compliance & Consequence Audit**.
- **Computation:**
  1. Compute the 200 m Class Location assessment corridor and the deterministic Potential Impact Radius ($PIR$).
  2. Spatially join all 3D buildings within the corridor; classify buildings with verified height $\ge 12\text{ m}$ (proxy for 4+ storeys, flagged as height-derived) and public assembly sites.
- **Output:** Recommended Class Location (Class 1–4), list of high-occupancy buildings inside the $PIR$, watercourse crossings, and an exportable audit evidence table.

### Demo 3 — Rewind & Replay: Urban Encroachment & Third-Party Excavation Alert
- **Trigger:** User compares two historical 3D Massing snapshots along the Yonge–Eglinton corridor and overlays current Active Building Permits.
- **Computation:**
  1. Diff building footprints and heights between Snapshot $T_1$ and Snapshot $T_2$ within 200 m of the subsurface corridor.
  2. Spatial join active building permits within 30 m (critical excavation zone) and 200 m (encroachment zone) of the centerline.
- **Output:** Highlighted new towers that change the segment's risk profile, active permit alert markers, and clear caveats distinguishing genuine new construction from dataset boundary edits.

### Demo 4 — 3D What-If: Proposed Building Massing near Infrastructure
- **Trigger:** A planner or developer places a hypothetical 35-storey tower massing at a candidate test parcel.
- **Computation:** Evaluate proximity to nearby roads, transit, and subsurface utility buffers; recalculate corridor building density and relative height context.
- **Output:** Before/after 3D visualization clearly badged as **HYPOTHETICAL**, with deterministic geometry metrics.

---

## 7. Phased Build Plan (Disciplined Execution)

### Phase 0 — Data Audit, PostGIS Schema & Yonge–Eglinton Vertical Slice
- Bound a clean Yonge–Eglinton study polygon.
- Ingest Toronto 3D Massing, Toronto Centreline, Neighbourhoods, Active Building Permits, and Waterbodies.
- Seed the clearly labeled synthetic subsurface pipeline network (`pipeline_segments`, `pipeline_components`, `integrity_anomalies`) coupled to Centreline road segments.
- **Exit Criterion:** Repeatable import script with CRS verification (EPSG:2952 / NAD83(CSRS) MTM zone 10 for metric calculations, EPSG:4326/4979 for 3D rendering) and automated topology QA report.

### Phase 1 — 3D Surface + Subsurface Investigate MVP
- Render the Yonge–Eglinton 3D Massing and translucent subsurface pipeline corridor in CesiumJS + linked 2D MapLibre view.
- Click any building, road, or pipeline segment to inspect attributes, data provenance, nearby permits, and deterministic $PIR$ / 200 m buffer counts.
- **Exit Criterion:** Consistent feature IDs, metric units, and provenance tags across 2D, 3D, and FastAPI endpoints.

### Phase 2 — City Ripple Scenario Engine (Surface & Coupled Integrity Dig)
- Build routable graph from Toronto Centreline with connected-component tests.
- Support both standalone road closures and coupled **Integrity Dig** closures (selecting a pipeline anomaly disables the overlying road segment and computes valve-to-valve isolation metrics).
- **Exit Criterion:** Reproducible baseline vs. scenario comparisons; reopening the dig/road restores exact baseline metrics; unreachable nodes return explicit `UNREACHABLE` status.

### Phase 3 — Rewind & Replay (Skyline Evolution & Encroachment Audit)
- Load two historical 3D Massing snapshots for Yonge–Eglinton.
- Reconcile building identities across snapshots and compute corridor densification changes (new 4+ storey buildings within 200 m of subsurface corridors).
- **Exit Criterion:** UI clearly separates observed physical building additions from dataset schema/coverage artifacts.

### Phase 4 — Constrained Audit-Brief Agent & Export Engine
- Expose strictly typed analytical tools (`get_corridor_class_audit`, `run_integrity_dig_ripple`, `compare_corridor_snapshots`, `check_active_permit_encroachment`).
- Generate downloadable, citation-backed **Engineering & Planning Evidence Briefs** (Markdown / PDF / JSON receipt) where every number links to a PostGIS query hash and dataset timestamp.
- **Exit Criterion:** Zero hallucinated numbers across evaluation test suite; automatic abstention when asked for unsupported physical predictions (e.g., metallurgical burst failure time or dynamic traffic queue length).

---

## 8. Epistemic Boundaries & Guardrails

1. **Synthetic vs. Confidential Asset Transparency:** Every subsurface asset in the demo must carry an unremovable UI badge (`SYNTHETIC DEMO CORRIDOR` vs. `CUSTOMER ASSET LAYER`). Never imply public open data contains confidential utility blueprints.
2. **Height-to-Storey Proxy Disclosure:** Toronto 3D Massing provides roof/eave elevation metrics, not verified interior floor counts. When evaluating CSA Z662 Class 4 (4+ storeys), explicitly state the height threshold assumption (e.g., $\ge 12\text{ m}$) and flag it as a geometric proxy requiring field verification.
3. **Permits Are Not Excavations:** Active Building Permits indicate administrative approval, not confirmed ground disturbance or Ontario One Call locate status.
4. **Deterministic Scope:** Do not claim finite-element pipe stress modeling, hydraulic flood depth simulation, or dynamic traffic congestion microsimulation in the MVP.
