"""Private Weekly Vercel Schedule Worker for ASTER Civic Core & Phase 2 Datasets.

Triggered weekly on Sundays at 05:00 America/Toronto via Vercel Schedules (`schedule/v1beta`).
No public rewrite or route URL. Refreshes TPS Major Crime Indicators, Toronto Housing &
Shelter Flow, and CKAN core dataset metadata freshness.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from world_engine.core.serverless_sync import run_weekly_civic_sync

app = FastAPI(title="ASTER Civic Private Weekly Schedule Worker", version="1.0.0")


@app.post("/")
@app.post("/{full_path:path}")
def handle_weekly_schedule_sync(request: Request, full_path: str = "") -> JSONResponse:
    del full_path
    execution_id = (
        request.headers.get("x-vercel-schedule-execution-id")
        or request.headers.get("ce-id")
        or None
    )
    outcome: dict[str, Any] = run_weekly_civic_sync(execution_id=execution_id)
    code = 500 if outcome.get("status") == "error" else 200
    return JSONResponse(status_code=code, content=outcome)
