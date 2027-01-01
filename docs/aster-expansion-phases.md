# ASTER Civic — Toronto-First Completion & Multi-City Expansion Roadmap

**Deployment Policy:** All phases are developed and verified strictly against local PostgreSQL 14 + PostGIS (`127.0.0.1:5433`) before any Neon migration or Vercel production deployment.

---

## Phases 1–4 — Complete Toronto Flagship (Completed Locally)

Toronto now has **14 live civic pillars** backed by **77+ verified official datasets** with SHA-256 provenance receipts:
1. **Overview** (25-Ward & 158-Neighbourhood Scorecards, Live Ops Telemetry, Signals)
2. **Roads & Vision Zero** (KSI Collisions, Live Road Restrictions, Cycling Network, Traffic Volumes, Cameras)
3. **Transit & Mobility** (TTC Subway/Bus/Streetcar/LRT Delays, Ridership, Live GTFS-RT, Bike Share)
4. **Public Safety** (TPS Major Crime Indicators across 158 Neighbourhoods & Premises Types)
5. **Housing & Shelter** (Shelter System Flow, Affordable Housing Pipeline, Social Housing Stock)
6. **Climate, Flood & Air Quality** (ECCC Weather Extremes, Live AQHI, Don/Humber River Gauges, Toronto Beaches Water Quality, 311 Storm Demand)
7. **Renters, Buildings & Main Street** (RentSafeTO Building Evaluations, Short-Term Rental Registry, DineSafe Food Inspections)
8. **City Finances** (Approved Operating Budget 2019–2026 Expenses & Revenue Offsets + 10-Year Capital Plan)
9. **Childcare, Schools & Public Libraries** (Licensed Childcare & CWELCC \$10/day Participation, All Schools, TPL Branches, Visits & Circulation)
10. **Governance & Service Equity** (City Council Roll-Call Voting & Attendance, Lobbyist Registry Subjects & Communications, 25-Ward 311 Closure Equity)
11. **Waste & Diversion** · **12. Infrastructure & 311** · **13. Hospitals, ERs & Paramedics** · **14. Parks & Urban Canopy**
12. **Upgraded Cross-Pillar Report Card & Area Comparison** (13-domain Ward / 11-domain Neighbourhood percentiles + grounded `Ask ASTER Civic` Q&A)

---

## Phase 5 — Multi-City Rollout (GTA → Ontario → Canada) & Production Gate (Next)

1. **Multi-City Jurisdiction Switcher & Ontario FIR:**
   - Enable the `?multicity=1` switcher as default across **GTA (Mississauga, Brampton, Vaughan, Markham, Richmond Hill, Oakville, Burlington, Oshawa)**, **Ontario (Ottawa, Hamilton, Kitchener-Waterloo, London)**, and **Canada (Vancouver, Calgary, Edmonton, Montréal, Halifax)**.
   - Ingest Ontario **Financial Information Return (FIR)** covering all **444 Ontario municipalities** in one standardized schema + Ontario Licensed Child Care & Education provincial datasets.
   - Connect municipal open-data adapters for Mississauga, Brampton, York Region, and Ottawa.
2. **Production Launch Gate (Only After Owner Approval):**
   - Full `pytest` + Playwright E2E regression, `audit_data_health` verification, Neon Postgres sync (`deploy/migrate_civic_to_neon.sh`), and explicit owner approval before `vercel --prod`.
