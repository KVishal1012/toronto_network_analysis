"""Private Vercel Schedule Worker for ASTER Civic Data Sync.

Triggered daily via Vercel Schedules (`schedule/v1beta`) with no public URL/rewrite.
Refreshes Ontario Health ER wait times & City of Toronto Traffic Cameras in Neon Postgres.

Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from world_engine.core.serverless_sync import run_serverless_civic_sync

app = FastAPI(title="ASTER Civic Private Schedule Worker", version="1.0.0")


@app.post("/")
@app.post("/{full_path:path}")
def handle_schedule_sync(request: Request, full_path: str = "") -> JSONResponse:
    del full_path
    execution_id = (
        request.headers.get("x-vercel-schedule-execution-id")
        or request.headers.get("ce-id")
        or None
    )
    outcome: dict[str, Any] = run_serverless_civic_sync(execution_id=execution_id)
    code = 500 if outcome.get("status") == "error" else 200
    return JSONResponse(status_code=code, content=outcome)
