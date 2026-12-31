"""Authenticated endpoints for the durable automation policy and scheduler."""
from typing import Literal

from fastapi import Depends, Query


def register_automation(app, worker, logged, mutate):
    automation = worker.automation

    @app.get("/api/automation", dependencies=[Depends(logged)])
    def status():
        return automation.status()

    @app.post("/api/automation", dependencies=[Depends(mutate)])
    def save(body: dict):
        return automation.save(body)

    @app.post("/api/automation/{action}", dependencies=[Depends(mutate)])
    def control(action: Literal["play", "pause", "run"]):
        return automation.control(action)

    @app.get("/api/automation/report", dependencies=[Depends(logged)])
    def report(run_id: int | None = Query(None, ge=1), page: int = Query(1, ge=1, le=100000),
               limit: int = Query(30, ge=1, le=200), sort: Literal["created", "state", "path", "details"] = "created",
               direction: Literal["asc", "desc"] = "desc",
               category: Literal["matched","review","cover_selected","changed","skipped","errors"] | None = None):
        return automation.report(run_id, page, limit, sort, direction,category)
