"""Persisted, opt-in schedule for renaming folders and files of recognized albums.

It owns no rename logic: every album is planned and written by Organizer, with the same
preflight, no-clobber renames, journal and Undo as a manually confirmed plan. A cycle is one
durable ``auto_organize`` job on the existing single worker; its items are album IDs, so each
album is planned from the live index immediately before it is renamed, never from a stale list.
"""
import hashlib
import re
import uuid

from .automation import inside, next_scheduled, normalized_scope, read_setting, schedule_zone, write_setting
from .capabilities import write_status
from .db import dumps, loads, now
from .events import record_event
from .filesystem import SafetyError, directory_fd
from .organizer import OrganizationReason, scope_allows, valid_exclusions

KEY = "organizer_automation"
KIND = "auto_organize"
DEFAULT = {
    "enabled": False, "scopes": [], "excluded": [], "interval_hours": 24, "start_time": "",
    "rename_folders": True, "rename_files": True, "apply": False, "threshold": 75,
}
BOOL_KEYS = {k for k, v in DEFAULT.items() if isinstance(v, bool)}
ACTIVE = "('queued','running','paused','cancelling')"
# Organizer itself never accepts a release below 75%; the policy can only be stricter.
MIN_THRESHOLD = 75
KEEP_RUNS = 100
SCHEMA = """
CREATE TABLE IF NOT EXISTS organizer_automation_results(
 job_id INTEGER NOT NULL REFERENCES jobs(id), album_id INTEGER NOT NULL REFERENCES albums(id),
 state TEXT NOT NULL, reason TEXT, detail TEXT, folder TEXT NOT NULL, changes TEXT NOT NULL DEFAULT '[]',
 plan_id TEXT, created REAL NOT NULL, PRIMARY KEY(job_id,album_id)
);
CREATE TABLE IF NOT EXISTS organizer_automation_verified(
 album_id INTEGER PRIMARY KEY REFERENCES albums(id), fingerprint TEXT NOT NULL
);
"""
CATEGORIES = {"changed": "r.state='renamed'", "planned": "r.state='planned'", "unchanged": "r.state='unchanged'",
              "skipped": "r.state='skipped'"}


def is_paused(c):
    return read_setting(c, KEY, {}).get("paused", True)


class OrganizerAutomation:
    def __init__(self, db, cfg, worker):
        self.db = db
        self.cfg = cfg
        self.worker = worker
        self.organizer = worker.organizer
        # Undo of an automatic rename stays possible inside the automatic scope even if
        # that folder was never added to the manual organizer.
        self.organizer.automatic_settings = self.naming
        with db.connect() as c:
            c.executescript(SCHEMA)

    def runtime(self, c):
        raw = read_setting(c, KEY, {})
        return {"settings": {**DEFAULT, **raw.get("settings", {})}, "revision": raw.get("revision", ""),
                "paused": raw.get("paused", True), "next_run": raw.get("next_run")}

    def naming(self, settings=None):
        """Automatic scope and switches combined with the organizer's shared name templates."""
        if settings is None:
            with self.db.connect() as c:
                settings = self.runtime(c)["settings"]
        manual = self.organizer._settings()
        return {**manual, "roots": settings["scopes"], "excluded": settings["excluded"],
                "rename_folders": settings["rename_folders"], "rename_files": settings["rename_files"]}

    def normalize(self, values, previous):
        if not isinstance(values, dict) or set(values) - (set(DEFAULT) | {"confirmed"}):
            raise SafetyError("invalid_automation_settings")
        settings = {**previous, **{k: v for k, v in values.items() if k != "confirmed"}}
        if any(not isinstance(settings[k], bool) for k in BOOL_KEYS):
            raise SafetyError("invalid_automation_settings")
        for key, lower, upper in (("interval_hours", 1, 720), ("threshold", MIN_THRESHOLD, 100)):
            if type(settings[key]) is not int or not lower <= settings[key] <= upper:
                raise SafetyError("invalid_automation_settings")
        start = settings["start_time"]
        if not isinstance(start, str) or (start and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start)):
            raise SafetyError("invalid_automation_settings")
        for key, limit in (("scopes", 32), ("excluded", 100)):
            if not isinstance(settings[key], list) or len(settings[key]) > limit:
                raise SafetyError("invalid_scope")
            # As in the manual organizer, the whole library is never an implicit rename scope.
            settings[key] = list(dict.fromkeys(normalized_scope(s) for s in settings[key]))
        scopes = settings["scopes"]
        if any(inside(a, b) for a in scopes for b in scopes if a != b):
            raise SafetyError("overlapping_scopes")
        if not valid_exclusions({"roots": scopes, "excluded": settings["excluded"]}):
            raise SafetyError("exclusion_outside_scope")
        if (settings["enabled"] or settings["apply"]) and not scopes:
            raise SafetyError("select_scope")
        if (settings["enabled"] or settings["apply"]) and not (settings["rename_folders"] or settings["rename_files"]):
            raise SafetyError("organization_disabled")
        if settings["apply"]:
            capability = write_status(self.cfg)
            if not capability["write_enabled"]:
                raise SafetyError(capability["write_capability"]["reason"])
            if values.get("confirmed") is not True:
                raise SafetyError("confirmation_required")
        for scope in scopes:
            try:
                with directory_fd(self.cfg.root, scope):
                    pass
            except OSError as exc:
                raise SafetyError("folder_unavailable") from exc
        return settings

    def save(self, values):
        from .jobs import request_cancel
        with self.db.connect(immediate=True) as c:
            runtime = self.runtime(c)
            previous = runtime["settings"]
            settings = self.normalize(values, previous)
            if settings != previous:
                runtime["settings"] = settings
                runtime["revision"] = uuid.uuid4().hex
                timing_changed = any(settings[k] != previous[k] for k in ("enabled", "interval_hours", "start_time"))
                if not settings["start_time"] or timing_changed or runtime["next_run"] is None:
                    runtime["next_run"] = next_scheduled(settings, now())
                # A changed scope or write policy never authorizes an already queued cycle.
                for job in c.execute(f"SELECT id FROM jobs WHERE kind=? AND state IN {ACTIVE}", (KIND,)).fetchall():
                    request_cancel(self.db, c, job["id"], "automation_policy_changed")
                write_setting(c, KEY, runtime)
        self.worker.notify()
        return self.status()

    def control(self, action):
        with self.db.connect(immediate=True) as c:
            runtime = self.runtime(c)
            if action == "pause":
                runtime["paused"] = True
            elif action == "play":
                if not runtime["settings"]["scopes"]:
                    raise SafetyError("select_scope")
                runtime["paused"] = False
                if runtime["settings"]["enabled"] and runtime["next_run"] is None:
                    runtime["next_run"] = next_scheduled(runtime["settings"], now())
            elif action == "run":
                if runtime["paused"]:
                    raise SafetyError("automation_paused")
                self.enqueue(c, runtime)
            else:
                raise SafetyError("invalid_automation_action")
            write_setting(c, KEY, runtime)
        self.worker.notify()
        return self.status()

    def enqueue(self, c, runtime):
        from .jobs import new_job
        settings = runtime["settings"]
        if not settings["scopes"] or not runtime["revision"]:
            raise SafetyError("select_scope")
        if not (settings["rename_folders"] or settings["rename_files"]):
            raise SafetyError("organization_disabled")
        if c.execute(f"SELECT 1 FROM jobs WHERE kind=? AND state IN {ACTIVE} LIMIT 1", (KIND,)).fetchone():
            raise SafetyError("automation_busy")
        naming = self.naming(settings)
        albums = [r["id"] for r in c.execute(
            """SELECT a.id,a.folder FROM albums a WHERE a.deferred=0 AND a.selected IS NOT NULL AND a.version IS NOT NULL
               AND a.state IN ('matched','selected','partial','applied') AND a.group_key LIKE 'album:%'
               AND EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0)
               ORDER BY a.folder,a.id""") if scope_allows(naming, r["folder"])]
        jid = new_job(self.db, KIND, {"revision": runtime["revision"], "naming": naming}, albums, c=c)
        timestamp = now()
        # A manual cycle before the next fixed slot must not move that slot.
        runtime["next_run"] = next_scheduled(settings, timestamp,
                                             runtime["next_run"] if settings["start_time"] else timestamp)
        c.execute("""DELETE FROM organizer_automation_results WHERE job_id NOT IN
                     (SELECT id FROM jobs WHERE kind=? ORDER BY id DESC LIMIT ?)""", (KIND, KEEP_RUNS))
        return jid

    @staticmethod
    def _busy(c):
        # Never interleave with a scan, recognition or write. A paused recognition cycle
        # still holds a path inventory, so renaming waits until it is finished or cancelled.
        return c.execute("""SELECT 1 FROM jobs WHERE state IN ('queued','running','cancelling') OR worker_active=1
                            OR state='paused' AND (kind=? OR json_extract(params,'$.automation_run') IS NOT NULL)
                            LIMIT 1""", (KIND,)).fetchone() is not None

    def tick(self, c):
        runtime = self.runtime(c)
        settings = runtime["settings"]
        if settings["enabled"] and settings["start_time"] and runtime["next_run"] is None:
            runtime["next_run"] = next_scheduled(settings, now())
            write_setting(c, KEY, runtime)
        if (not runtime["paused"] and settings["enabled"] and
                (runtime["next_run"] is None or runtime["next_run"] <= now()) and not self._busy(c)):
            try:
                self.enqueue(c, runtime)
            except SafetyError as exc:
                # Damaged shared templates must not stop the worker; report and wait for the next slot.
                runtime["next_run"] = next_scheduled(settings, now(), now())
                record_event(self.db, c=c, category="automation", action=KIND, state="failed", detail=str(exc))
            write_setting(c, KEY, runtime)
        return runtime["paused"]

    def _authorized(self, params):
        """Current naming settings, only while they equal those of the started cycle."""
        with self.db.connect() as c:
            runtime = self.runtime(c)
        naming = self.naming(runtime["settings"])
        if runtime["revision"] != params.get("revision") or naming != params.get("naming"):
            raise SafetyError("automation_policy_changed")
        return naming

    def boundary(self, jid):
        """Between albums: keep the queue on Pause, cancel it when the policy or templates changed."""
        row = self.db.one("SELECT kind,params FROM jobs WHERE id=?", (jid,))
        if not row or row["kind"] != KIND:
            return True
        try:
            self._authorized(loads(row["params"], {}))
            reason = None
        except SafetyError as exc:
            reason = str(exc)
        with self.db.connect(immediate=True) as c:
            if reason:
                from .jobs import request_cancel
                request_cancel(self.db, c, jid, reason)
                return False
            if is_paused(c):
                c.execute("UPDATE jobs SET state='queued',current=NULL,ended=NULL,message=NULL WHERE id=? AND state='running'", (jid,))
                return False
        return True

    def _fingerprint(self, album_id, naming):
        """Index evidence that an album was verified; avoids hashing unchanged audio every cycle."""
        album = self.db.one("SELECT * FROM albums WHERE id=?", (album_id,))
        rows = self.db.all("SELECT id,path,digest,mtime_ns,size,error FROM files WHERE group_key=? AND missing=0 ORDER BY id",
                           (album["group_key"],))
        rules = {k: naming[k] for k in ("rename_folders", "rename_files", "folder_template", "file_template")}
        evidence = [rules, album["folder"], album["version"], album["selected"], rows]
        return hashlib.sha256(dumps(evidence).encode()).hexdigest()

    def _verified(self, album_id, naming):
        with self.db.connect() as c:
            c.execute("INSERT OR REPLACE INTO organizer_automation_verified VALUES(?,?)",
                      (album_id, self._fingerprint(album_id, naming)))

    def _result(self, jid, album, state, *, reason=None, detail=None, document=None, plan_id=None):
        changes = []
        if document:
            if document["folder_before"] != document["folder_after"]:
                changes.append({"field": "folder", "before": document["folder_before"], "after": document["folder_after"]})
            changes += [{"field": "file", "before": f["before"], "after": f["after"]}
                        for f in document["files"] if f["before"] != f["after"]]
        with self.db.connect() as c:
            c.execute("INSERT OR REPLACE INTO organizer_automation_results VALUES(?,?,?,?,?,?,?,?,?)",
                      (jid, album["id"], state, reason, dumps(detail) if detail else None, album["folder"],
                       dumps(changes), plan_id, now()))

    def process(self, jid, album_id, params):
        naming = self._authorized(params)
        with self.db.connect() as c:
            settings = self.runtime(c)["settings"]
        album = self.db.one("SELECT * FROM albums WHERE id=?", (album_id,))
        if not album:
            raise SafetyError("album_not_found")
        last = self.db.one("""SELECT id,state,document FROM organization_plans WHERE album_id=? AND state IN ('applied','undone')
                              ORDER BY updated DESC LIMIT 1""", (album_id,))
        document = loads(last["document"]) if last else {}
        if last and last["state"] == "applied" and document.get("automatic_job") == jid:
            # Renamed before a crash that prevented this item from being accounted.
            self._result(jid, {**album, "folder": document["folder_before"]}, "renamed", document=document, plan_id=last["id"])
            return
        if last and last["state"] == "undone":
            # The owner reversed this album's names; only a new manual rename lifts that.
            self._result(jid, album, "skipped", reason="rename_undo_protected")
            return
        if (album["score"] or 0) < settings["threshold"]:
            self._result(jid, album, "skipped", reason="below_threshold")
            return
        seen = self.db.one("SELECT fingerprint FROM organizer_automation_verified WHERE album_id=?", (album_id,))
        if seen and seen["fingerprint"] == self._fingerprint(album_id, naming):
            self._result(jid, album, "unchanged")
            return
        plan_id = uuid.uuid4().hex
        try:
            document = self.organizer._plan(album, naming, plan_id, "matched")
        except SafetyError as exc:
            self._result(jid, album, "skipped", reason=str(exc)[:160],
                         detail=exc.detail if isinstance(exc, OrganizationReason) else None)
            return
        if not document["steps"]:
            self._verified(album_id, naming)
            self._result(jid, album, "unchanged")
            return
        if not settings["apply"]:
            self._result(jid, album, "planned", document=document)
            return
        document.update(source="matched", automatic=True, automatic_job=jid, recording_only=False,
                        indexed_files=len(document["files"]), matched_at=album["updated"])
        timestamp = now()
        with self.worker.mutation_lock:
            with self.db.connect(immediate=True) as c:
                c.execute("INSERT INTO organization_plans(id,album_id,state,document,created,updated) VALUES(?,?,'ready',?,?,?)",
                          (plan_id, album_id, dumps(document), timestamp, timestamp))
            # Re-verifies index, hashes and permissions; any policy change rolls the album back.
            self.organizer._execute(plan_id, {"confirmed": True}, False, lambda: self._authorized(params))
        self._verified(album_id, naming)
        self._result(jid, album, "renamed", document=document, plan_id=plan_id)

    def _run_info(self, row):
        return row and {"id": row["id"], "created": row["created"], "started": row["started"],
                        "ended": row["ended"], "state": row["state"]}

    def report(self, run_id=None, page=1, limit=30, sort="created", direction="desc", category="changed"):
        orders = {"created": "created", "path": "path COLLATE NOCASE", "state": "state", "details": "COALESCE(reason,'') COLLATE NOCASE"}
        if (sort not in orders or direction not in ("asc", "desc") or category not in (*CATEGORIES, "errors")
                or page < 1 or not 1 <= limit <= 200):
            raise SafetyError("invalid_report")
        with self.db.connect() as c:
            if run_id is None:
                last = c.execute("SELECT MAX(id) AS id FROM jobs WHERE kind=?", (KIND,)).fetchone()
                run_id = last["id"] or -1
            counts = c.execute("SELECT " + ",".join(f"COALESCE(SUM({where}),0) AS {key}" for key, where in CATEGORIES.items())
                               + " FROM organizer_automation_results r WHERE r.job_id=?", (run_id,)).fetchone()
            failed = """ FROM (SELECT i.id,a.folder AS path,'failed' AS state,i.error AS reason,NULL AS detail,'[]' AS changes,
                          a.id AS album_id,a.title,a.artist,COALESCE(j.ended,j.started,j.created) AS created,j.id AS job_id
                          FROM job_items i JOIN jobs j ON j.id=i.job_id LEFT JOIN albums a ON a.id=CAST(i.target AS INTEGER)
                          WHERE j.id=? AND j.kind='auto_organize' AND i.state='failed'
                          UNION ALL SELECT 0,NULL,'failed',j.message,NULL,'[]',NULL,NULL,NULL,COALESCE(j.ended,j.created),j.id
                          FROM jobs j WHERE j.id=? AND j.kind='auto_organize' AND j.state='failed')"""
            errors = c.execute("SELECT COUNT(*) AS n" + failed, (run_id, run_id)).fetchone()["n"]
            if category == "errors":
                query, args, total = failed, (run_id, run_id), errors
            else:
                query = """ FROM (SELECT r.album_id AS id,r.folder AS path,r.state,r.reason,r.detail,r.changes,r.album_id,
                            a.title,a.artist,r.created,r.job_id FROM organizer_automation_results r JOIN albums a ON a.id=r.album_id
                            WHERE r.job_id=? AND """ + CATEGORIES[category] + ")"
                args, total = (run_id,), counts[category]
            rows = c.execute("SELECT *" + query + f" ORDER BY {orders[sort]} {direction.upper()},id LIMIT ? OFFSET ?",
                             (*args, limit, (page-1)*limit)).fetchall()
        items = [{**dict(r), "changes": loads(r["changes"], []), "detail": None, "error_detail": loads(r["detail"]),
                  "verified_write": r["state"] == "renamed"} for r in rows]
        return {**dict(counts), "errors": errors, "items": items, "total": total, "category": category,
                "page": page, "limit": limit, "run_id": run_id if run_id >= 0 else None}

    def status(self):
        from .jobs import summarize
        with self.db.connect() as c:
            runtime = self.runtime(c)
            last = c.execute("SELECT * FROM jobs WHERE kind=? ORDER BY id DESC LIMIT 1", (KIND,)).fetchone()
            active = [dict(r) for r in c.execute(f"SELECT * FROM jobs WHERE kind=? AND state IN {ACTIVE} ORDER BY id", (KIND,))]
            due = runtime["settings"]["enabled"] and runtime["next_run"] is not None and runtime["next_run"] <= now()
            waiting = not active and due and self._busy(c)
        running = any(x["state"] == "running" or x["worker_active"] for x in active)
        if any(x["state"] == "cancelling" for x in active):
            state = "cancelling"
        elif runtime["paused"]:
            state = "pausing" if running else "paused"
        elif active:
            state = "running"
        else:
            state = "waiting_jobs" if waiting else "idle" if runtime["settings"]["enabled"] else "disabled"
        try:
            naming = self.organizer.settings()
            templates = {k: naming[k] for k in ("folder_template", "file_template", "examples")}
        except SafetyError:
            templates = None
        return {"settings": runtime["settings"], "paused": runtime["paused"], "state": state,
                "next_run": runtime["next_run"], "last_run": self._run_info(last), "templates": templates,
                "schedule_timezone": schedule_zone().key,
                "active_jobs": [summarize(self.db, r) for r in active], **write_status(self.cfg)}


def register_organizer_automation(app, worker, logged, mutate):
    from typing import Literal
    from fastapi import Depends, Query
    automation = worker.organizer_automation

    @app.get("/api/organizer/automation", dependencies=[Depends(logged)])
    def organizer_automation_status():
        return automation.status()

    @app.post("/api/organizer/automation", dependencies=[Depends(mutate)])
    def organizer_automation_save(body: dict):
        return automation.save(body)

    @app.post("/api/organizer/automation/{action}", dependencies=[Depends(mutate)])
    def organizer_automation_control(action: Literal["play", "pause", "run"]):
        return automation.control(action)

    @app.get("/api/organizer/automation/report", dependencies=[Depends(logged)])
    def organizer_automation_report(run_id: int | None = Query(None, ge=1), page: int = Query(1, ge=1, le=100000),
                                    limit: int = Query(30, ge=1, le=200),
                                    sort: Literal["created", "state", "path", "details"] = "created",
                                    direction: Literal["asc", "desc"] = "desc",
                                    category: Literal["changed", "planned", "unchanged", "skipped", "errors"] = "changed"):
        return automation.report(run_id, page, limit, sort, direction, category)
