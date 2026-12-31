"""Authenticated, explicit organizer API; writes share the ordinary worker queue."""
from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .jobs import new_job
from .capabilities import require_write_root


class OrganizationSettings(BaseModel):
    roots: list[str] | None = Field(default=None, max_length=100)
    excluded: list[str] | None = Field(default=None, max_length=100)
    rename_folders: bool | None = None
    rename_files: bool | None = None
    folder_template: str | None = Field(default=None, max_length=400)
    file_template: str | None = Field(default=None, max_length=400)


class OrganizationPreview(BaseModel):
    source: Literal["matched","tags"] = "matched"
    album_ids: list[int] = Field(default_factory=list, max_length=1000)
    scope: str = Field(default="", max_length=4096)
    page: int = Field(default=1, ge=1, le=100000)
    limit: int = Field(default=50, ge=1, le=200)
    sort: Literal["folder", "album_id", "recent", "indexed_files", "state", "file_changes", "title", "artist"] = "folder"
    matched_only: bool = False
    background_sort: bool = True
    direction: Literal["asc", "desc"] = "asc"


class OrganizationOperation(BaseModel):
    confirmed: bool
    plan_ids: list[str] = Field(min_length=1, max_length=1000)


def register_organization_routes(app, db, worker, logged, mutate):
    organizer = worker.organizer

    @app.get("/api/organizer/settings", dependencies=[Depends(logged)])
    def organization_settings():
        return organizer.settings()

    @app.post("/api/organizer/settings", dependencies=[Depends(mutate)])
    def organization_save(body: OrganizationSettings):
        return organizer.save(body.model_dump(exclude_unset=True))

    @app.get("/api/organizer/folders", dependencies=[Depends(logged)])
    def organization_folders(scope: str = Query("", max_length=4096), page: int = Query(1, ge=1, le=100000),
                             limit: int = Query(100, ge=1, le=200),
                             sort: Literal["name", "path"] = "name", direction: Literal["asc", "desc"] = "asc"):
        return organizer.folders(scope, page, limit, sort, direction)

    @app.post("/api/organizer/preview", dependencies=[Depends(mutate)])
    def organization_preview(body: OrganizationPreview):
        return organizer.preview(body.album_ids, body.scope, body.page, body.limit, body.sort, body.direction, body.source, body.matched_only, body.background_sort)

    @app.post("/api/organizer/preview/cancel-sort", dependencies=[Depends(mutate)])
    def organization_cancel_sort():
        organizer.cancel_preview_sort()
        return {"cancelled": True}

    def enqueue(body, undo):
        require_write_root(organizer.cfg)
        if not body.confirmed:
            raise HTTPException(400, "confirmation_required")
        ids = list(dict.fromkeys(body.plan_ids))
        if any(len(value) != 32 for value in ids):
            raise HTTPException(400, "invalid_plan_id")
        state = "applied" if undo else "ready"
        kind = "organize_undo" if undo else "organize"
        with db.connect(immediate=True) as c:
            placeholders = ",".join("?" for _ in ids)
            rows = c.execute("SELECT p.id,p.album_id,p.state,a.deferred FROM organization_plans p JOIN albums a ON a.id=p.album_id WHERE p.id IN (" + placeholders + ") ORDER BY p.created DESC,p.id DESC", ids).fetchall()
            if len(rows) != len(ids) or any(row["state"] != state for row in rows):
                raise HTTPException(409, "plan_not_ready")
            if not undo and any(row["deferred"] for row in rows):
                raise HTTPException(409, "album_deferred")
            if not undo and len({row["album_id"] for row in rows}) != len(rows):
                raise HTTPException(409, "multiple_album_plans")
            job_id = new_job(db, kind, {"confirmed": True}, [row["id"] for row in rows], c=c)
        worker.notify()
        return {"job_id": job_id}

    @app.post("/api/organizer/apply", dependencies=[Depends(mutate)])
    def organization_apply(body: OrganizationOperation):
        return enqueue(body, False)

    @app.post("/api/organizer/undo", dependencies=[Depends(mutate)])
    def organization_undo(body: OrganizationOperation):
        return enqueue(body, True)

    @app.get("/api/organizer/history", dependencies=[Depends(logged)])
    def organization_history(page: int = Query(1, ge=1, le=100000), limit: int = Query(30, ge=1, le=200),
                             sort: Literal["created", "updated", "state", "folder", "album_id", "indexed_files", "file_changes", "title", "artist"] = "created",
                             direction: Literal["asc", "desc"] = "desc",
                             state: Literal["all","applied","undone","ready","skipped","unchanged","failed","conflict"] = "all"):
        return organizer.history(page, limit, sort, direction, state)
