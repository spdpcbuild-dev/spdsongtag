"""Persisted, opt-in orchestration of the existing single worker. Never renames or deletes audio."""
import uuid
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .db import dumps, loads, now
from .filesystem import SafetyError, directory_fd, discover, scope_prefix, within_scope
from .tags import BASE_FIELDS, EXTENSIONS
from .providers import is_id, ProviderDeferred
from .events import record_event
from .capabilities import write_status

DEFAULT = {
    "enabled": False, "scopes": [], "excluded": [], "interval_hours": 24, "start_time": "",
    "match_enabled": True, "tag_threshold": 75, "margin": 10,
    "covers_enabled": True, "cover_threshold": 75,
    "apply_tags": False, "apply_covers": False, "overwrite": False, "fields": [],
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS automation_runs(
 id INTEGER PRIMARY KEY, created REAL NOT NULL, revision TEXT NOT NULL, policy TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS automation_results(
 run_id INTEGER NOT NULL REFERENCES automation_runs(id), album_id INTEGER NOT NULL REFERENCES albums(id),
 scan_job INTEGER NOT NULL REFERENCES jobs(id), state TEXT NOT NULL, reason TEXT,
 score INTEGER, version TEXT, cover_id TEXT, cover_score INTEGER,
 PRIMARY KEY(run_id,album_id)
);
CREATE INDEX IF NOT EXISTS automation_results_album ON automation_results(album_id,version);
CREATE INDEX IF NOT EXISTS journal_proposal_state ON journal(proposal_id,state);
CREATE TABLE IF NOT EXISTS automation_owner_selections(
 album_id INTEGER NOT NULL REFERENCES albums(id), file_id INTEGER NOT NULL REFERENCES files(id),
 PRIMARY KEY(album_id,file_id)
);
CREATE INDEX IF NOT EXISTS automation_owner_selection_file ON automation_owner_selections(file_id);
CREATE TABLE IF NOT EXISTS automation_scan_stamps(
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id), scope TEXT NOT NULL,
 identity TEXT NOT NULL, validated INTEGER NOT NULL DEFAULT 0
);
"""
ACTIVE = ("queued", "running", "paused", "cancelling")
AUTO_SQL = "json_extract(params,'$.automation_run')"
BOOL_KEYS = {k for k, v in DEFAULT.items() if isinstance(v, bool)}


def schedule_zone():
    """Use the container's TZ, not the browser's clock; UTC is the fallback."""
    try:
        return ZoneInfo(os.environ.get("TZ") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def next_scheduled(policy, timestamp, previous=None):
    """Fixed local start; day-based intervals retain wall time across DST.
    Other intervals repeat in elapsed hours. Skip missed slots, not the clock phase.
    An empty start time retains the legacy interval-from-start behavior.
    """
    if not policy["enabled"]:
        return None
    hours = policy["interval_hours"]
    start = policy.get("start_time", "")
    if not start:
        return timestamp + hours * 3600 if previous is not None else timestamp
    zone = schedule_zone()
    hour, minute = map(int, start.split(":"))
    local = datetime.fromtimestamp(timestamp, zone)
    def slot(day):
        # fold=0: first occurrence in autumn; a nonexistent spring time
        # normalizes forward by the DST gap. Only one slot per local date.
        return datetime(day.year, day.month, day.day, hour, minute,
                        tzinfo=zone, fold=0).timestamp()
    if previous is None:
        candidate = slot(local.date())
        return candidate if candidate > timestamp else slot(local.date() + timedelta(days=1))
    if previous > timestamp:
        return previous
    if hours % 24:
        seconds = hours * 3600
        return previous + (int((timestamp - previous) // seconds) + 1) * seconds
    day = datetime.fromtimestamp(previous, zone).date()
    days = hours // 24
    jumps = max(1, (local.date() - day).days // days)
    candidate = slot(day + timedelta(days=jumps * days))
    while candidate <= timestamp:
        jumps += 1
        candidate = slot(day + timedelta(days=jumps * days))
    return candidate


def read_setting(c, key, fallback):
    r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return loads(r[0], fallback) if r else fallback


def write_setting(c, key, value):
    c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
              (key, dumps(value)))


def normalized_scope(value, *, root=False):
    # A whole-library opt-in is the literal UI value ".", never an empty accidental path.
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise SafetyError("invalid_scope")
    scope = scope_prefix(value)
    if not scope and not (root and value == "."):
        raise SafetyError("invalid_scope")
    return scope or "."


def inside(path, scope):
    return within_scope(path, "" if scope == "." else scope)


class Automation:
    def __init__(self, db, cfg, worker):
        self.db = db
        self.cfg = cfg
        self.worker = worker
        with db.connect() as c:
            c.executescript(SCHEMA)
            # Backfill explicit legacy selections. A normal manual search produces
            # state=matched, not selected. Already invalidated legacy pending
            # selections cannot be distinguished from pending old manual search
            # proposals, so protect those ambiguous ones conservatively.
            if read_setting(c,"automation_owner_selection_version",0)!=1:
                c.execute("""WITH legacy AS (
                             SELECT a.id,a.group_key,a.version FROM albums a
                             WHERE (a.state IN ('selected','applied','partial') AND a.version IS NOT NULL AND
                                      EXISTS(SELECT 1 FROM proposals p WHERE p.album_id=a.id AND p.version=a.version AND p.source NOT LIKE '%(auto)') AND
                                      NOT EXISTS(SELECT 1 FROM automation_results r WHERE r.album_id=a.id AND r.version=a.version))
                                OR (a.state='pending' AND a.version IS NULL AND a.selected IS NOT NULL AND
                                      EXISTS(SELECT 1 FROM proposals p WHERE p.album_id=a.id AND p.source NOT LIKE '%(auto)' AND
                                        NOT EXISTS(SELECT 1 FROM automation_results r WHERE r.album_id=a.id AND r.version=p.version))))
                             INSERT OR IGNORE INTO automation_owner_selections(album_id,file_id)
                             SELECT l.id,f.id FROM legacy l JOIN files f ON f.group_key=l.group_key
                             UNION SELECT l.id,p.file_id FROM legacy l JOIN proposals p ON p.album_id=l.id
                             WHERE (l.version IS NULL OR p.version=l.version) AND p.source NOT LIKE '%(auto)'""")
                write_setting(c,"automation_owner_selection_version",1)
            # One-time upgrade from pre-stamp automation. Preserve all user
            # settings, results, jobs and write journals; old derived work has no
            # verified inventory and cannot be resumed as a write authorization.
            if read_setting(c,"automation_scan_safety_version",0)!=1:
                raw=read_setting(c,"automation",{})
                if raw:
                    raw["paused"]=True
                    stale=list(c.execute(f"""SELECT id,kind,phase,params,{AUTO_SQL} AS run_id
                                  FROM jobs WHERE {AUTO_SQL} IS NOT NULL AND state IN ('queued','running','paused','cancelling')"""))
                    invalid_runs={j["run_id"] for j in stale if j["kind"]!="scan" or j["phase"]!="prepare" or
                                  c.execute("SELECT 1 FROM job_items WHERE job_id=? LIMIT 1",(j["id"],)).fetchone()}
                    # Preserve new, untouched scan tasks in wholly unstarted
                    # runs; cancel unsafe downstream/partial scan tasks in a
                    # revalidation-required run as retained history (never delete).
                    for j in stale:
                        if j["run_id"] not in invalid_runs:
                            continue
                        c.execute("""UPDATE jobs SET state='cancelled',message='automation_scan_revalidation_required',ended=?,current=NULL
                                     WHERE id=?""",(now(),j["id"]))
                        c.execute("UPDATE job_items SET state='cancelled' WHERE job_id=? AND state IN ('queued','running')",(j["id"],))
                        record_event(db,c=c,category="job",action=j["kind"],state="cancelled",job_id=j["id"],
                                     run_id=j["run_id"],detail="automation_scan_revalidation_required")
                    active=c.execute(f"SELECT 1 FROM jobs WHERE {AUTO_SQL} IS NOT NULL AND state IN ('queued','running','paused','cancelling') LIMIT 1").fetchone()
                    if raw.get("settings",{}).get("enabled") and not active:
                        raw["next_run"]=now()
                    write_setting(c,"automation",raw)
                write_setting(c,"automation_scan_safety_version",1)

    def runtime(self, c):
        raw = read_setting(c, "automation", {})
        return {"settings": {**DEFAULT, **raw.get("settings", {})},
                "revision": raw.get("revision", ""), "paused": raw.get("paused", True),
                "next_run": raw.get("next_run")}

    def normalize(self, values, previous):
        if not isinstance(values, dict) or set(values) - (set(DEFAULT) | {"confirmed"}):
            raise SafetyError("invalid_automation_settings")
        settings = {**previous, **{k: v for k, v in values.items() if k != "confirmed"}}
        if any(not isinstance(settings[k], bool) for k in BOOL_KEYS):
            raise SafetyError("invalid_automation_settings")
        for key, lower, upper in (("interval_hours", 1, 720), ("tag_threshold", 0, 100),
                                  ("cover_threshold", 0, 100), ("margin", 0, 100)):
            n = settings[key]
            if type(n) is not int or not lower <= n <= upper:
                raise SafetyError("invalid_automation_settings")
        start = settings["start_time"]
        if not isinstance(start, str) or (start and not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start)):
            raise SafetyError("invalid_automation_settings")
        if not isinstance(settings["scopes"], list) or len(settings["scopes"]) > 32:
            raise SafetyError("invalid_scope")
        if not isinstance(settings["excluded"], list) or len(settings["excluded"]) > 100:
            raise SafetyError("invalid_scope")
        scopes = list(dict.fromkeys(normalized_scope(s, root=True) for s in settings["scopes"]))
        if any(inside(a, b) for a in scopes for b in scopes if a != b):
            raise SafetyError("overlapping_scopes")
        excluded = list(dict.fromkeys(normalized_scope(s) for s in settings["excluded"]))
        if any(inside(s, e) for s in scopes for e in excluded):
            raise SafetyError("excluded_scope")
        settings.update(scopes=scopes, excluded=excluded)
        fields = settings["fields"]
        if not isinstance(fields, list) or len(fields)>30 or any(not isinstance(k, str) or k not in BASE_FIELDS for k in fields):
            raise SafetyError("invalid_tag")
        settings["fields"] = list(dict.fromkeys(fields))
        if settings["apply_tags"] and not settings["match_enabled"]:
            raise SafetyError("match_required")
        if settings["apply_covers"] and not settings["covers_enabled"]:
            raise SafetyError("covers_required")
        writes = settings["apply_tags"] or settings["apply_covers"]
        if (settings["enabled"] or writes) and not scopes:
            raise SafetyError("select_scope")
        if writes:
            capability=write_status(self.cfg)
            if not capability["write_enabled"]:
                raise SafetyError(capability["write_capability"]["reason"])
            if values.get("confirmed") is not True:
                raise SafetyError("confirmation_required")
        # Save only library-relative roots that can currently be opened without symlink traversal.
        for scope in scopes:
            try:
                with directory_fd(self.cfg.root, "" if scope == "." else scope):
                    pass
            except OSError as exc:
                raise SafetyError("folder_unavailable") from exc
        return settings

    def save(self, values):
        with self.db.connect(immediate=True) as c:
            runtime = self.runtime(c)
            settings = self.normalize(values, runtime["settings"])
            if settings != runtime["settings"]:
                previous = runtime["settings"]
                runtime["settings"] = settings
                runtime["revision"] = uuid.uuid4().hex
                # Preserve a configured clock schedule when editing unrelated rules.
                timing_changed = any(settings[k] != previous[k] for k in ("enabled", "interval_hours", "start_time"))
                if not settings["start_time"] or timing_changed or runtime["next_run"] is None:
                    runtime["next_run"] = next_scheduled(settings, now())
                # A changed scope or write policy cannot silently authorize an old queued action.
                from .jobs import request_cancel
                for job in c.execute(f"SELECT id FROM jobs WHERE {AUTO_SQL} IS NOT NULL AND state IN ('queued','paused','running')").fetchall():
                    request_cancel(self.db,c,job["id"],"automation_policy_changed")
                write_setting(c, "automation", runtime)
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
            write_setting(c, "automation", runtime)
        self.worker.notify()
        return self.status()

    def enqueue(self, c, runtime):
        from .jobs import new_job
        policy = runtime["settings"]
        if not policy["scopes"]:
            raise SafetyError("select_scope")
        if c.execute(f"SELECT 1 FROM jobs WHERE {AUTO_SQL} IS NOT NULL "
                     "AND state IN ('queued','running','paused','cancelling') LIMIT 1").fetchone():
            raise SafetyError("automation_busy")
        if not runtime["revision"]:
            raise SafetyError("select_scope")
        run_id = c.execute("INSERT INTO automation_runs(created,revision,policy) VALUES(?,?,?)",
                           (now(), runtime["revision"], dumps(policy))).lastrowid
        for scope in policy["scopes"]:
            exclusions = [e for e in policy["excluded"] if inside(e, scope)]
            new_job(self.db, "scan", {"automation_run": run_id, "scope": "" if scope == "." else scope,
                                      "excluded": exclusions, "incremental": True, "match_after": False}, c=c)
        timestamp = now()
        previous = runtime["next_run"]
        # A manual cycle before the next fixed slot must not move that slot.
        if policy.get("start_time"):
            runtime["next_run"] = next_scheduled(policy, timestamp, previous)
        else:
            runtime["next_run"] = next_scheduled(policy, timestamp, timestamp)
        return run_id

    def tick(self, c):
        runtime = self.runtime(c)
        settings = runtime["settings"]
        if settings["enabled"] and settings.get("start_time") and runtime["next_run"] is None:
            runtime["next_run"] = next_scheduled(settings, now())
            write_setting(c, "automation", runtime)
        # A frozen rename cycle does not run, so it must not hold back recognition forever.
        frozen = " AND NOT (state='queued' AND kind='auto_organize')" if read_setting(c, "organizer_automation", {}).get("paused", True) else ""
        # Never interleave new automatic runs with existing queued/running work. Paused manual
        # tasks do not mutate files, but a paused automated run still prevents overlap.
        if (not runtime["paused"] and settings["enabled"] and settings["scopes"] and
                (runtime["next_run"] is None or runtime["next_run"] <= now()) and
                not c.execute("SELECT 1 FROM jobs WHERE (state IN ('queued','running','cancelling') OR worker_active=1)" + frozen + " LIMIT 1").fetchone() and
                not c.execute(f"SELECT 1 FROM jobs WHERE {AUTO_SQL} IS NOT NULL AND state='paused' LIMIT 1").fetchone()):
            self.enqueue(c, runtime)
            write_setting(c, "automation", runtime)
        return runtime["paused"]

    def policy(self, c, params, *, allow_paused=False):
        run_id = params.get("automation_run")
        run = c.execute("SELECT * FROM automation_runs WHERE id=?", (run_id,)).fetchone()
        runtime = self.runtime(c)
        if not run or run["revision"] != runtime["revision"] or (runtime["paused"] and not allow_paused):
            raise SafetyError("automation_paused" if runtime["paused"] else "automation_policy_changed")
        policy = loads(run["policy"], {})
        # Accept pre-update policy snapshots only with the legacy empty start time.
        policy.setdefault("start_time", "")
        if policy != runtime["settings"]:
            raise SafetyError("automation_policy_changed")
        return policy

    def boundary(self, jid):
        with self.db.connect(immediate=True) as c:
            row = c.execute("SELECT state,params FROM jobs WHERE id=?", (jid,)).fetchone()
            if not row or row["state"] != "running":
                return False
            params = loads(row["params"], {})
            if not params.get("automation_run"):
                return True
            try:
                self.policy(c, params)
            except SafetyError as exc:
                # The current item, if any, has finished its atomic operation. Leave the durable
                # queue intact on Pause; a revoked policy cannot be resumed.
                paused = str(exc) == "automation_paused"
                if paused:
                    c.execute("UPDATE jobs SET state='queued',current=NULL,ended=NULL,message=NULL WHERE id=? AND state='running'",(jid,))
                else:
                    from .jobs import request_cancel
                    request_cancel(self.db,c,jid,str(exc))
                return False
            return True

    def result(self, c, run_id, album_id, **values):
        # Column names only internal constants supplied by the worker.
        allowed = {"state", "reason", "score", "version", "cover_id", "cover_score"}
        if not values or set(values) - allowed:
            raise ValueError("invalid result")
        c.execute("UPDATE automation_results SET " + ",".join(k + "=?" for k in values) +
                  " WHERE run_id=? AND album_id=?", (*values.values(), run_id, album_id))

    def protect_selection(self, c, album_id):
        # Durable ownership follows BOTH the album identity and participating
        # files, including future regrouping; stale proposal versions remain
        # invalidated and must be reviewed manually before a fresh write.
        c.execute("""INSERT OR IGNORE INTO automation_owner_selections(album_id,file_id)
                     SELECT a.id,f.id FROM albums a JOIN files f ON f.group_key=a.group_key
                     WHERE a.id=?""",(album_id,))

    def protect_before_invalidate(self,c,group_key):
        # Manual artwork selection and legacy selected/applied state can exist
        # without an explicit release-choice marker. Pin them before invalidating.
        selected=c.execute("""SELECT a.id FROM albums a WHERE group_key=? AND a.state IN ('selected','applied','partial')
                         AND EXISTS(SELECT 1 FROM proposals p WHERE p.album_id=a.id AND p.version=a.version AND p.source NOT LIKE '%(auto)')
                         AND NOT EXISTS(SELECT 1 FROM automation_results r WHERE r.album_id=a.id AND r.version=a.version)""",(group_key,)).fetchone()
        if selected:
            self.protect_selection(c,selected["id"])

    def protected(self, c, album_id):
        # Preserve manual edits and explicit Undo. Do not autonomously redo what the owner
        # reversed or use stale state after journal recovery conflicts.
        if c.execute("SELECT 1 FROM albums WHERE id=? AND deferred=1",(album_id,)).fetchone():return True
        return bool(c.execute(
            """SELECT 1 FROM automation_owner_selections s WHERE s.album_id=?
              UNION ALL SELECT 1 FROM albums a JOIN files f ON f.group_key=a.group_key
              JOIN automation_owner_selections s ON s.file_id=f.id WHERE a.id=?
              UNION ALL SELECT 1 FROM proposals p WHERE p.album_id=? AND p.source='manual'
              UNION ALL SELECT 1 FROM albums a JOIN files f ON f.group_key=a.group_key
              JOIN proposals p ON p.file_id=f.id WHERE a.id=? AND p.source='manual'
              UNION ALL SELECT 1 FROM proposals p JOIN journal j ON j.proposal_id=p.id
              WHERE p.album_id=? AND j.state IN ('undone','conflict')
              UNION ALL SELECT 1 FROM albums a JOIN files f ON f.group_key=a.group_key
              JOIN journal j ON j.file_id=f.id WHERE a.id=? AND j.state IN ('undone','conflict')
              LIMIT 1""", (album_id, album_id, album_id, album_id, album_id, album_id)
        ).fetchone())

    def scope_identity(self, scope):
        # A same-path remount or replacement is not the scope we inventoried.
        with directory_fd(self.cfg.root) as root_fd, directory_fd(self.cfg.root, scope) as scope_fd:
            r,s=os.fstat(root_fd),os.fstat(scope_fd)
            return dumps([r.st_dev,r.st_ino,s.st_dev,s.st_ino])

    def has_scan_stamp(self, c, job_id):
        return bool(c.execute("SELECT 1 FROM automation_scan_stamps WHERE job_id=?",(job_id,)).fetchone())

    def scan_stamp_live(self, c, job_id, *, validated=False):
        stamp=c.execute("SELECT * FROM automation_scan_stamps WHERE job_id=?",(job_id,)).fetchone()
        if not stamp or validated and not stamp["validated"]:
            return False
        try:
            return self.scope_identity(stamp["scope"])==stamp["identity"]
        except (OSError,SafetyError):
            return False

    def begin_scan(self, c, job_id, scope):
        if self.has_scan_stamp(c,job_id):
            if not self.scan_stamp_live(c,job_id):
                raise SafetyError("library_empty_or_unavailable")
            # An interrupted/retried discovery is not yet a complete inventory.
            self.invalidate_scan(c,job_id)
        else:
            c.execute("INSERT INTO automation_scan_stamps(job_id,scope,identity) VALUES(?,?,?)",
                      (job_id,scope,self.scope_identity(scope)))

    def invalidate_scan(self,c,job_id):
        c.execute("UPDATE automation_scan_stamps SET validated=0 WHERE job_id=?",(job_id,))

    def finish_scan(self,c,job_id,scope):
        if not self.scan_stamp_live(c,job_id):
            return "library_empty_or_unavailable"
        # A storage I/O failure or inability to discover the scope root invalidates
        # the entire inventory. A damaged/unsupported file, inaccessible child
        # directory, or changed individual file is local to the album/subtree.
        if c.execute("""SELECT 1 FROM job_items WHERE job_id=? AND state='failed'
                       AND (error='filesystem_error' OR target=?) LIMIT 1""",
                     (job_id,"!directory:"+scope)).fetchone():
            return "scan_scope_unavailable"
        c.execute("UPDATE automation_scan_stamps SET validated=1 WHERE job_id=?",(job_id,))
        return None

    def seen_reason(self,c,album_id,scan_job,*,live=True):
        stamp=c.execute("SELECT validated FROM automation_scan_stamps WHERE job_id=?",(scan_job,)).fetchone()
        if not stamp or not stamp["validated"] or live and not self.scan_stamp_live(c,scan_job,validated=True):
            return "library_empty_or_unavailable"
        album=c.execute("SELECT group_key,folder FROM albums WHERE id=?",(album_id,)).fetchone()
        if not album:
            return "scope_conflict"
        group=album["group_key"]
        if not c.execute("""SELECT 1 FROM files WHERE group_key=? AND missing=0 AND error IS NULL AND seen_job=?
                            LIMIT 1""",(group,scan_job)).fetchone():
            return "scope_conflict"
        if c.execute("""SELECT 1 FROM files WHERE group_key=? AND missing=0 AND error IS NOT NULL LIMIT 1""",(group,)).fetchone():
            return "scan_album_incomplete"
        if c.execute("""SELECT 1 FROM files WHERE group_key=? AND missing=0 AND seen_job IS NOT ? LIMIT 1""",(group,scan_job)).fetchone():
            return "scope_conflict"

        # Newly encountered unreadable files have no files row or group_key. Use
        # the durable discovery/job paths too, not just previously indexed audio.
        # For an album including CD subdirectories any failed descendant is
        # relevant. For an individual recording in a loose compilation directory,
        # only that file or an uncertain discovery ancestor is relevant.
        is_album=group.startswith("album:")
        if is_album:
            target=album["folder"]
            if not target:
                return "scope_conflict"
        else:
            row=c.execute("SELECT path FROM files WHERE group_key=? AND missing=0 LIMIT 1",(group,)).fetchone()
            if not row:
                return "scope_conflict"
            target=row["path"]
        # Job items may contain hundreds or thousands of historic failures at
        # library scale. Index exact paths and literal descendant ranges instead
        # of enumerating all failed items for each album (O(albums * failures)).
        # The slash/0 boundaries are adjacent in SQLite BINARY order; unlike
        # LIKE, underscores, percent signs, Unicode and case remain literal.
        def failed_exact(path):
            return c.execute("SELECT 1 FROM job_items WHERE job_id=? AND state='failed' AND target=? LIMIT 1",
                             (scan_job,path)).fetchone()
        def failed_below(path):
            return c.execute("SELECT 1 FROM job_items WHERE job_id=? AND state='failed' AND target>=? AND target<? LIMIT 1",
                             (scan_job,path+"/",path+"0")).fetchone()
        ancestors=["!directory:"]
        parts=target.split("/")
        ancestors.extend("!directory:"+"/".join(parts[:i]) for i in range(1,len(parts)+1))
        if (failed_exact(target) or any(failed_exact(path) for path in ancestors)
                or is_album and (failed_below(target) or failed_below("!directory:"+target))):
            return "scan_album_incomplete"

        if live and is_album:
            # Matching can be deferred for a long time. Do not write to a release
            # whose physical album membership changed since its inventory, even
            # if every previously indexed file still exists. Unindexed or mixed
            # audio in that album directory requires review.
            expected={r["path"] for r in c.execute("SELECT path FROM files WHERE group_key=? AND missing=0",(group,))}
            actual=set()
            for item in discover(self.cfg.root,target,EXTENSIONS):
                if isinstance(item,tuple) or item not in expected:
                    return "scan_album_incomplete"
                actual.add(item)
            if actual!=expected:
                return "scan_album_incomplete"
        return None

    def seen(self,c,album_id,scan_job,*,live=True):
        return self.seen_reason(c,album_id,scan_job,live=live) is None

    @staticmethod
    def qualifies(candidates, policy, selected=None):
        if not candidates:
            return False
        top = candidates[0]
        if selected is not None and top.get("id") != selected:
            return False
        if not top.get("auto_eligible") or top.get("score", -1) < policy["tag_threshold"]:
            return False
        if (top.get("id_conflict") or top.get("release_conflict") or not top.get("coherent") or
                top.get("coverage") != 1 or not top.get("complete") or
                top.get("matching_truncated") and not top.get("strong_edition")):
            return False
        # The matching engine already rejects ambiguous tied editions and weak evidence.
        # Apply the persisted margin too, including a policy raised since a prior match.
        if len(candidates) > 1:
            margin = top["score"] - candidates[1].get("score", 0)
            if margin <= 0 or margin < policy["margin"]:
                return False
        return True

    def reusable(self, c, album, policy):
        if not album["version"] or not album["selected"]:
            return None
        if not self.qualifies(loads(album["candidates"], []), policy, album["selected"]):
            return None
        # Reuse an auto-generated version only. Never adopt a manual candidate/version
        # or regenerate a prior explicit selection just because the scan sees it.
        return c.execute(
            "SELECT * FROM automation_results WHERE album_id=? AND version=? AND state='matched' ORDER BY run_id DESC LIMIT 1",
            (album["id"], album["version"])
        ).fetchone()

    def known_release(self, album):
        if not album["version"] or not is_id(album["selected"]):
            return False
        return any(candidate.get("id") == album["selected"] and not candidate.get("recording_only")
                   for candidate in loads(album["candidates"], []))

    def cover_plan(self, c, run_id, album, policy, *, protected=False):
        if not policy["covers_enabled"] or not self.known_release(album):
            return False
        qualified = not protected and self.qualifies(loads(album["candidates"], []), policy, album["selected"])
        # A previous cover-only preview is reusable for the exact same version. It is
        # never upgraded into permission to write tags from a manually selected album.
        former = c.execute("SELECT cover_id,cover_score FROM automation_results WHERE album_id=? AND version=? "
                           "AND state IN ('matched','cover_only') AND cover_id IS NOT NULL ORDER BY run_id DESC LIMIT 1",
                           (album["id"],album["version"])).fetchone()
        self.result(c, run_id, album["id"], state="cover_only" if qualified else "cover_review",
                    reason=None if qualified else "cover_review_only", score=album["score"],version=album["version"],
                    cover_id=former["cover_id"] if qualified and former else None,
                    cover_score=former["cover_score"] if qualified and former else None)
        return True

    def advance(self, c, job, params, errors):
        from .jobs import new_job
        run_id = params.get("automation_run")
        if not run_id:
            return
        try:
            policy = self.policy(c, params, allow_paused=True)
        except SafetyError:
            return
        kind = job["kind"]
        jid = job["id"]
        scan_job = params.get("scan_job", jid)
        common = {"automation_run": run_id, "scan_job": scan_job}
        if kind == "scan":
            # The worker separately validates the root/scope identity and systemic
            # errors. An isolated invalid file must not block other complete albums.
            if not self.scan_stamp_live(c,jid,validated=True):
                return
            c.execute("""INSERT OR IGNORE INTO automation_results(run_id,album_id,scan_job,state)
                         SELECT ?,a.id,?,'planned' FROM albums a
                         WHERE EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND
                             f.seen_job=? AND f.missing=0 AND f.error IS NULL)""", (run_id, jid, jid))
            cursor = c.execute("SELECT a.* FROM albums a JOIN automation_results r ON r.album_id=a.id "
                               "WHERE r.run_id=? AND r.scan_job=? ORDER BY a.id", (run_id, jid))
            for album in cursor:
                aid = album["id"]
                protected = self.protected(c, aid)
                issue=self.seen_reason(c,aid,jid,live=False)
                if issue:
                    self.result(c, run_id, aid, state="review" if issue=="scan_album_incomplete" else "skipped", reason=issue)
                elif protected:
                    if not self.cover_plan(c, run_id, album, policy, protected=True):
                        self.result(c, run_id, aid, state="skipped", reason="manual_or_undo_protected")
                elif not policy["match_enabled"]:
                    if not self.cover_plan(c, run_id, album, policy):
                        self.result(c, run_id, aid, state="skipped", reason="matching_disabled")
                elif (former := self.reusable(c, album, policy)) is not None:
                    self.result(c, run_id, aid, state="matched", score=album["score"], version=album["version"],
                                cover_id=former["cover_id"], cover_score=former["cover_score"])
                elif album["state"] in ("selected", "applied", "partial"):
                    if not self.cover_plan(c, run_id, album, policy):
                        self.result(c, run_id, aid, state="skipped", reason="manual_or_applied_selection")
            mid = new_job(self.db, "match", common, c=c)
            c.execute("""INSERT OR IGNORE INTO job_items(job_id,target)
                         SELECT ?,CAST(album_id AS TEXT) FROM automation_results
                         WHERE run_id=? AND scan_job=? AND state='planned'""", (mid, run_id, jid))
        elif kind == "match":
            if policy["covers_enabled"]:
                cid = new_job(self.db, "auto_cover", common, c=c)
                c.execute("""INSERT OR IGNORE INTO job_items(job_id,target)
                             SELECT ?,CAST(album_id AS TEXT) FROM automation_results
                             WHERE run_id=? AND scan_job=? AND state IN ('matched','cover_only','cover_review')""", (cid, run_id, scan_job))
            else:
                self.queue_apply(c, common, policy)
        elif kind == "auto_cover":
            self.queue_apply(c, common, policy)

    def queue_apply(self, c, params, policy):
        from .jobs import new_job
        if not (policy["apply_tags"] or policy["apply_covers"]):
            return
        capability=write_status(self.cfg)
        if not capability["write_enabled"]:
            c.execute("""UPDATE automation_results SET reason=COALESCE(reason,?) WHERE run_id=? AND scan_job=?
                         AND state IN ('matched','cover_only')""",
                      (capability["write_capability"]["reason"],params["automation_run"],params["scan_job"]))
            return
        aid = new_job(self.db, "apply", params, c=c)
        c.execute("""INSERT OR IGNORE INTO job_items(job_id,target)
                     SELECT ?,CAST(p.id AS TEXT) FROM proposals p JOIN albums a ON a.id=p.album_id
                     JOIN files f ON f.id=p.file_id JOIN automation_results r ON r.album_id=a.id
                     WHERE r.run_id=? AND r.scan_job=? AND r.state IN ('matched','cover_only') AND r.version=a.version AND
                       p.version=a.version AND p.applied=0 AND f.missing=0 AND f.error IS NULL AND f.seen_job=?
                       AND ((r.state='matched' AND ? AND p.source LIKE '%(auto)') OR
                            (? AND r.cover_id IS NOT NULL AND json_extract(p.new,'$._cover_id')=r.cover_id AND p.source<>'manual'))""",
                  (aid, params["automation_run"], params["scan_job"], params["scan_job"], policy["apply_tags"], policy["apply_covers"]))

    def match(self, album_id, params):
        from .jobs import save_proposals
        from .matching import find_candidates
        run_id, scan_job = params["automation_run"], params["scan_job"]
        with self.db.connect(immediate=True) as c:
            policy = self.policy(c, params, allow_paused=True)
            album = c.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
            record = c.execute("SELECT * FROM automation_results WHERE run_id=? AND album_id=?",
                               (run_id, album_id)).fetchone()
            if not album or not record:
                raise SafetyError("stale_proposal")
            # A crash after the matched version was persisted but before the work item completed
            # can retry without redoing the remote lookup.
            if record["state"] == "matched" and record["version"] == album["version"]:
                return
            if record["state"] != "planned" or self.protected(c,album_id) or album["state"] in ("selected","applied","partial"):
                self.result(c,run_id,album_id,state="skipped",reason="stale_or_protected")
                return
            issue=self.seen_reason(c,album_id,scan_job)
            if issue:
                self.result(c,run_id,album_id,state="review" if issue=="scan_album_incomplete" else "skipped",reason=issue)
                return
            album = dict(album)
            files = [dict(f) for f in c.execute("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL ORDER BY path LIMIT 351",
                                                (album["group_key"],))]
        if not files:
            raise SafetyError("file_missing")
        candidates, state = find_candidates(self.worker.providers, album, files, self.db.setting("acoustid_key", ""),
                                            threshold=policy["tag_threshold"], min_margin=policy["margin"])
        qualified = state == "matched" and self.qualifies(candidates, policy)
        with self.db.connect(immediate=True) as c:
            self.policy(c, params, allow_paused=True)
            current = c.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
            if (not current or current["version"] != album["version"] or current["updated"] != album["updated"] or
                    self.protected(c, album_id)):
                self.result(c, run_id, album_id, state="skipped", reason="stale_or_protected")
                return
            issue=self.seen_reason(c,album_id,scan_job)
            if issue:
                self.result(c,run_id,album_id,state="review" if issue=="scan_album_incomplete" else "skipped",reason=issue)
                return
            score = candidates[0]["score"] if candidates else None
            c.execute("UPDATE albums SET candidates=?,state=?,score=?,reason=?,selected=NULL,version=NULL,updated=? WHERE id=?",
                      (dumps(candidates), "matched" if qualified else "review" if candidates else "unmatched",
                       score, state, now(), album_id))
            if qualified:
                origin = "MusicBrainz recording (auto)" if candidates[0].get("recording_only") else "MusicBrainz (auto)"
                version = save_proposals(c, album, files, candidates[0], "matched", source=origin)
                self.result(c, run_id, album_id, state="matched", score=score, version=version)
            else:
                self.result(c, run_id, album_id, state="review", reason=state, score=score)

    def cover(self, album_id, params):
        run_id, scan_job = params["automation_run"], params["scan_job"]
        manager = self.worker.operations.covers
        if manager is None:
            raise SafetyError("cover_unavailable")
        with self.db.connect(immediate=True) as c:
            policy = self.policy(c, params, allow_paused=True)
            a = c.execute("SELECT * FROM albums WHERE id=?", (album_id,)).fetchone()
            r = c.execute("SELECT * FROM automation_results WHERE run_id=? AND album_id=?",
                          (run_id, album_id)).fetchone()
            if not a or not r or r["state"] not in ("matched","cover_only","cover_review") or a["version"]!=r["version"]:
                self.result(c,run_id,album_id,state="skipped",reason="stale_or_protected")
                return
            issue=self.seen_reason(c,album_id,scan_job)
            if issue:
                self.result(c,run_id,album_id,state="review" if issue=="scan_album_incomplete" else "skipped",reason=issue)
                return
            if r["cover_id"]:
                # A previous preview-only run pinned this exact image and version. Keep its
                # evidence; a new write opt-in can now apply it without selecting a duplicate.
                return
            if not self.known_release(a):
                return
            selected = loads(a["candidates"], [])
            review_only = (r["state"] == "cover_review" or self.protected(c, album_id) or
                           not self.qualifies(selected, policy, a["selected"]))
            a = dict(a)
            if not c.execute("SELECT 1 FROM files WHERE group_key=? AND missing=0 AND error IS NULL "
                             "AND COALESCE(json_extract(tags,'$.has_cover'),0)=0 LIMIT 1", (a["group_key"],)).fetchone():
                return
        # Fetch candidates once explicitly so provider failures are reported rather than
        # misrepresented as "no matching cover". The manager's next lookup reuses remote cache.
        ranked = manager.candidates(album_id)
        if ranked.get("deferred"):
            # Incomplete provider evidence is not a negative search result.
            # Park the same album until all temporarily unavailable providers
            # can be queried again or their positive cache is populated.
            pending=max(ranked["deferred"],key=lambda d:d["retry_at"])
            raise ProviderDeferred(pending["service"],pending["retry_at"],pending["reason"])
        if ranked.get("errors"):
            if not ranked.get("items"):
                raise SafetyError("cover_lookup_failed")
            with self.db.connect(immediate=True) as c:
                self.result(c, run_id, album_id, reason="cover_lookup_partial")
        if review_only:
            # Cache ranked artwork candidates but do not reset the manually selected album,
            # overwrite its proposal version, or apply any fields without explicit evidence.
            return
        cover = manager.automatic_candidate(album_id, policy["cover_threshold"],ranked_result=ranked)
        if not cover:
            if ranked.get("items") and not ranked.get("errors"):
                with self.db.connect(immediate=True) as c:
                    self.result(c, run_id, album_id, reason="cover_needs_review")
            return
        if not cover.get("auto_safe") or cover.get("score", -1) < policy["cover_threshold"]:
            return
        # The cover manager atomically checks the same proposal version and selected release,
        # and refuses a newly pinned/manual cover before creating an immutable cover version.
        with self.worker.mutation_lock:
            with self.db.connect() as c:
                self.policy(c, params, allow_paused=True)
                if self.protected(c,album_id):
                    raise SafetyError("manual_or_undo_protected")
                issue=self.seen_reason(c,album_id,scan_job)
                if issue:
                    self.result(c,run_id,album_id,state="review" if issue=="scan_album_incomplete" else "skipped",reason=issue)
                    return
            result = manager.choose(album_id, cover["id"], expected_version=a["version"],
                                    expected_selected=a["selected"], automatic=True)
            if not result.get("planned"):
                return
            with self.db.connect(immediate=True) as c:
                self.result(c, run_id, album_id, version=result["version"], cover_id=cover["id"], cover_score=cover["score"])

    def apply(self, job_id, proposal_id, params):
        capability=write_status(self.cfg)
        if not capability["write_enabled"]:
            raise SafetyError(capability["write_capability"]["reason"])
        run_id, scan_job = params["automation_run"], params["scan_job"]
        with self.db.connect(immediate=True) as c:
            policy = self.policy(c, params, allow_paused=True)
            p = c.execute("""SELECT p.*,a.version AS active_version,a.selected,a.candidates,f.path,f.seen_job,f.missing,
                            f.error AS file_error,r.version AS allowed_version,r.state AS auto_state,r.cover_id,r.cover_score
                            FROM proposals p JOIN albums a ON a.id=p.album_id JOIN files f ON f.id=p.file_id
                            JOIN automation_results r ON r.run_id=? AND r.album_id=a.id AND r.scan_job=? WHERE p.id=?""",
                          (run_id, scan_job, proposal_id)).fetchone()
            if not p:
                raise SafetyError("stale_proposal")
            if p["applied"]:
                return
            if (p["version"] != p["active_version"] or p["version"] != p["allowed_version"] or
                    p["auto_state"] not in ("matched","cover_only") or p["missing"] or p["file_error"] or p["seen_job"] != scan_job or
                    self.protected(c, p["album_id"]) or
                    not self.qualifies(loads(p["candidates"], []), policy, p["selected"]) or
                    not any(inside(p["path"], scope) for scope in policy["scopes"]) or
                    any(inside(p["path"], scope) for scope in policy["excluded"])):
                raise SafetyError("stale_proposal")
            issue=self.seen_reason(c,p["album_id"],scan_job)
            if issue:
                raise SafetyError(issue)
            new = loads(p["new"], {})
            fields = list(policy["fields"] or BASE_FIELDS) if (policy["apply_tags"] and p["auto_state"]=="matched"
                                                               and p["source"].endswith("(auto)")) else []
            artwork = bool(policy["apply_covers"] and p["cover_id"] and p["cover_id"] == new.get("_cover_id") and
                           p["cover_score"] >= policy["cover_threshold"] and p["source"]!="manual")
            if artwork:
                fields.append("has_cover")
            if not fields:
                return
        # Reuses the existing hash, no-follow, hardlink, snapshot, read-back and Undo guards.
        self.worker.operations.apply(job_id, proposal_id, {"confirmed": True, "fields": fields,
                                                           "overwrite": policy["overwrite"], "artwork": artwork})

    def run_info(self, c, run):
        if not run:
            return None
        states = [dict(x) for x in c.execute(
            f"SELECT state,started,ended,params FROM jobs WHERE {AUTO_SQL}=? ORDER BY id", (run["id"],))]
        values = {x["state"] for x in states}
        if "cancelling" in values:
            state = "cancelling"
        elif "running" in values:
            state = "running"
        elif "queued" in values:
            queued=[x for x in states if x["state"]=="queued"]
            state = "waiting_provider" if queued and all(loads(x["params"],{}).get("_retry_at",0)>now() for x in queued) else "queued"
        elif "paused" in values:
            state = "paused"
        elif "cancelled" in values:
            state = "cancelled"
        elif values & {"failed", "completed_with_errors"}:
            state = "completed_with_errors"
        else:
            state = "completed"
        starts = [x["started"] for x in states if x["started"] is not None]
        ends = [x["ended"] for x in states if x["ended"] is not None]
        return {"id": run["id"], "created": run["created"], "started": min(starts, default=None),
                "ended": max(ends, default=None) if not values.intersection(ACTIVE) else None, "state": state}

    def category_rows(self,c,run_id,category,page,limit,sort,direction):
        """One bounded page of genuine records corresponding to the chosen counter."""
        # For grouped album results the scan is always known. Prefer the actual
        # match/cover job item when present (e.g. reused matches only have a scan).
        source_expr="(SELECT p.source FROM proposals p WHERE p.album_id=r.album_id AND p.version=r.version ORDER BY p.id LIMIT 1)"
        if category=="cover_selected":
            source_expr="COALESCE((SELECT cc.source FROM cover_candidates cc WHERE cc.id=r.cover_id),"+source_expr+")"
        kinds="'match'" if category=="matched" else "'auto_cover'" if category=="cover_selected" else "'match','auto_cover'"
        album_rows="""SELECT 'album:'||r.album_id AS id,
                     CASE WHEN a.group_key LIKE 'file:%' THEN substr(a.group_key,6) ELSE a.folder END AS path,
                     r.state,r.reason,NULL AS error,
                     COALESCE((SELECT j.id FROM jobs j JOIN job_items i ON i.job_id=j.id
                               WHERE json_extract(j.params,'$.automation_run')=r.run_id
                               AND json_extract(j.params,'$.scan_job')=r.scan_job
                               AND j.kind IN ({{kinds}}) AND i.target=CAST(r.album_id AS TEXT)
                               ORDER BY j.id DESC LIMIT 1),r.scan_job) AS job_id,
                     r.album_id,a.title,a.artist,
                     {{source_expr}} AS source,
                     r.score,COALESCE(s.ended,s.created) AS created,r.cover_id,r.cover_score
                     FROM automation_results r JOIN albums a ON a.id=r.album_id JOIN jobs s ON s.id=r.scan_job
                     WHERE r.run_id=?""".replace("{{kinds}}",kinds).replace("{{source_expr}}",source_expr)
        args=[run_id]
        if category=="matched":
            query=album_rows+" AND r.state='matched'"
        elif category=="review":
            query=album_rows+" AND (r.state IN ('review','cover_review') OR r.reason='cover_needs_review')"
        elif category=="cover_selected":
            query=album_rows+" AND r.cover_id IS NOT NULL"
        elif category=="skipped":
            query=album_rows+" AND r.state='skipped' UNION ALL "
            query+="""SELECT 'skip:'||i.id,COALESCE(f.path,i.target),'skipped','no_changes',NULL,
                      q.id,p.album_id,a.title,a.artist,p.source,p.score,COALESCE(q.ended,q.started,q.created),NULL,NULL
                      FROM job_items i JOIN jobs q ON q.id=i.job_id
                      LEFT JOIN proposals p ON p.id=CAST(i.target AS INTEGER)
                      LEFT JOIN albums a ON a.id=p.album_id LEFT JOIN files f ON f.id=p.file_id
                      WHERE json_extract(q.params,'$.automation_run')=? AND q.kind='apply' AND i.state='completed'
                        AND NOT EXISTS(SELECT 1 FROM journal j WHERE j.job_id=q.id AND j.proposal_id=CAST(i.target AS INTEGER))"""
            args.append(run_id)
        elif category=="errors":
            query="""SELECT 'item:'||i.id AS id,
                      CASE WHEN j.kind IN ('match','auto_cover') THEN COALESCE(
                             CASE WHEN a.group_key LIKE 'file:%' THEN substr(a.group_key,6) ELSE a.folder END,i.target)
                           WHEN j.kind='apply' THEN COALESCE(f.path,i.target) ELSE i.target END AS path,
                      'failed' AS state,i.error AS reason,i.error AS error,j.id AS job_id,a.id AS album_id,
                      a.title,a.artist,j.kind AS source,NULL AS score,COALESCE(j.ended,j.started,j.created) AS created,
                      NULL AS cover_id,NULL AS cover_score
                      FROM job_items i JOIN jobs j ON j.id=i.job_id
                      LEFT JOIN proposals p ON j.kind='apply' AND p.id=CAST(i.target AS INTEGER)
                      LEFT JOIN albums a ON a.id=CASE WHEN j.kind='apply' THEN p.album_id
                                                     WHEN j.kind IN ('match','auto_cover') THEN CAST(i.target AS INTEGER) END
                      LEFT JOIN files f ON f.id=p.file_id
                      WHERE json_extract(j.params,'$.automation_run')=? AND i.state='failed'
                      UNION ALL
                      SELECT 'job:'||j.id,COALESCE(json_extract(j.params,'$.scope'),j.current),
                      'failed',j.message,j.message,j.id,NULL,NULL,NULL,j.kind,NULL,COALESCE(j.ended,j.started,j.created),NULL,NULL
                      FROM jobs j WHERE json_extract(j.params,'$.automation_run')=? AND j.state='failed'
                      UNION ALL """+album_rows+" AND r.reason='cover_lookup_partial'"
            args.extend((run_id,run_id))
        else:
            raise SafetyError("invalid_report_category")

        order={"created":"created","path":"path COLLATE NOCASE","state":"state","details":"COALESCE(reason,error,source,'') COLLATE NOCASE"}[sort]
        count=c.execute("SELECT COUNT(*) AS n FROM ("+query+")",args).fetchone()["n"]
        rows=c.execute("SELECT * FROM ("+query+") ORDER BY "+order+" "+direction.upper()+",id LIMIT ? OFFSET ?",
                       (*args,limit,(page-1)*limit))
        return count,[dict(r) for r in rows]

    def report(self, run_id=None, page=1, limit=30, sort="created", direction="desc",category=None):
        order = {"created": "j.created", "state": "j.state", "path": "j.path COLLATE NOCASE", "details": "COALESCE(j.fields,j.error,p.source,'') COLLATE NOCASE"}
        if (sort not in order or direction not in ("asc","desc") or page<1 or not 1<=limit<=200 or
                category not in (None,"matched","review","cover_selected","changed","skipped","errors")):
            raise SafetyError("invalid_report")
        with self.db.connect() as c:
            if run_id is None:
                last = c.execute("SELECT id FROM automation_runs ORDER BY id DESC LIMIT 1").fetchone()
                run_id = last["id"] if last else -1
            r = c.execute("""SELECT COALESCE(SUM(state='matched'),0) AS matched,COALESCE(SUM(state IN ('review','cover_review') OR reason='cover_needs_review'),0) AS review,
                             COALESCE(SUM(cover_id IS NOT NULL),0) AS cover_selected,COALESCE(SUM(state='skipped'),0) AS skipped,
                             COALESCE(SUM(state='cover_only'),0) AS cover_only,
                             COALESCE(SUM(state='cover_review' OR reason='cover_needs_review'),0) AS cover_review,
                             COALESCE(SUM(reason='cover_lookup_partial'),0) AS cover_partial_errors
                             FROM automation_results WHERE run_id=?""", (run_id,)).fetchone()
            jobs_errors = c.execute(f"""SELECT COUNT(*) FROM job_items i JOIN jobs j ON j.id=i.job_id
                                        WHERE {AUTO_SQL.replace("params","j.params")}=? AND i.state='failed'""", (run_id,)).fetchone()[0]
            job_failed = c.execute(f"SELECT COUNT(*) FROM jobs WHERE {AUTO_SQL}=? AND state='failed'", (run_id,)).fetchone()[0]
            no_changes = c.execute("""SELECT COUNT(*) FROM job_items i JOIN jobs q ON q.id=i.job_id
                                        WHERE json_extract(q.params,'$.automation_run')=? AND q.kind='apply' AND i.state='completed'
                                          AND NOT EXISTS(SELECT 1 FROM journal j WHERE j.job_id=q.id AND j.proposal_id=CAST(i.target AS INTEGER))""",
                                   (run_id,)).fetchone()[0]
            common = (" FROM journal j JOIN jobs q ON q.id=j.job_id LEFT JOIN proposals p ON p.id=j.proposal_id "
                      "LEFT JOIN albums a ON a.id=p.album_id WHERE json_extract(q.params,'$.automation_run')=?")
            counts = c.execute("SELECT COUNT(*) AS total,COALESCE(SUM(j.state IN ('applied','undone')),0) AS changed"+common,
                               (run_id,)).fetchone()
            if category and category!="changed":
                total,items=self.category_rows(c,run_id,category,page,limit,sort,direction)
            else:
                total=counts["changed"] if category=="changed" else counts["total"]
                where=common+(" AND j.state IN ('applied','undone')" if category=="changed" else "")
                rows = c.execute("""SELECT j.id,j.path,j.state,j.created,j.changed,j.error,j.fields,p.old,p.source,p.score,
                                     j.job_id,p.album_id,a.title,a.artist"""+
                                 where + f" ORDER BY {order[sort]} {direction.upper()},j.id LIMIT ? OFFSET ?",
                                 (run_id, limit, (page-1)*limit))
                items = []
                for row in rows:
                    item = dict(row)
                    proposed = loads(item["fields"], {})
                    before = loads(item.get("old"), {})
                    item["old"] = {key: before.get(key) for key in proposed}
                    # A prepared/failed row is not a successful before→after change.
                    item["verified_write"] = item["state"] in ("applied", "undone")
                    item["new"] = proposed if item["verified_write"] else {}
                    item["fields"] = proposed
                    items.append(item)
            return {**dict(r), "skipped": r["skipped"] + no_changes, "no_changes": no_changes,
                    "errors": jobs_errors + job_failed + r["cover_partial_errors"], "changed":counts["changed"],
                    "total":total,"items":items,"category":category,
                    "page": page, "limit": limit, "run_id": run_id if run_id >= 0 else None}

    def status(self):
        from .jobs import summarize
        with self.db.connect() as c:
            runtime = self.runtime(c)
            run = c.execute("SELECT * FROM automation_runs ORDER BY id DESC LIMIT 1").fetchone()
            last = self.run_info(c, run)
            active = [dict(row) for row in c.execute(
                f"SELECT * FROM jobs WHERE {AUTO_SQL} IS NOT NULL AND state IN ('queued','running','paused','cancelling') ORDER BY id LIMIT 100")]
        running=any(x["state"]=="running" or x["worker_active"] for x in active)
        waiting=bool(active and not running and all(x["state"]=="queued" and
                     loads(x["params"],{}).get("_retry_at",0)>now() for x in active))
        cancelling=any(x["state"]=="cancelling" for x in active)
        state="cancelling" if cancelling else ("pausing" if running else "paused") if runtime["paused"] else (
            "waiting_provider" if waiting else "running" if active else "idle" if runtime["settings"]["enabled"] else "disabled")
        return {"settings": runtime["settings"], "paused": runtime["paused"], "state": state,
                "next_run": runtime["next_run"], "last_run": last,
                "schedule_timezone": schedule_zone().key,
                "active_jobs": [summarize(self.db, r) for r in active],
                "report": self.report(last["id"] if last else None), **write_status(self.cfg)}
