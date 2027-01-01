#!/usr/bin/env python3
"""Cancel SPDsongtag jobs using the installed application's durable cancellation API.
Run inside the existing container only, after validating and pulling the replacement.
No process killing, audio-file mutation, or manual journal repair.
"""
import json
import os
import time
import urllib.request
from pathlib import Path

from spdsongtag import __version__
from spdsongtag.automation import read_setting, write_setting
from spdsongtag.config import Config
from spdsongtag.db import DB
from spdsongtag.jobs import request_cancel

VERSIONS = {"0.7.8-beta.1", "0.7.7-beta.1", "0.7.6-beta.1", "0.7.6-dev"}
PENDING = "'queued','running','paused','waiting_provider','deferred','cancelling'"

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def snapshot(c):
    jobs = {row["id"]: row["state"] for row in c.execute(f"SELECT id,state FROM jobs WHERE state IN ({PENDING})")}
    counts = (
        c.execute("SELECT COUNT(*) FROM jobs WHERE worker_active=1").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM job_items WHERE state='running'").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM journal WHERE state IN ('prepared','replacing','undoing')").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM organization_plans WHERE state IN ('applying','undoing','rollback_apply','rollback_undo')").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM tag_undo_temps").fetchone()[0],
    )
    # The second automation exists since 0.7.8; an absent setting means it never ran.
    paused = all(read_setting(c, key, {}).get("paused", True) is True
                 for key in ("automation", "organizer_automation"))
    return jobs, counts, paused

def cancel_pending(db):
    with db.connect(immediate=True) as c:
        require(c.execute("PRAGMA user_version").fetchone()[0] == 1, "Unsupported database schema")
        require(bool(c.execute("SELECT 1 FROM settings WHERE key='password_hash'").fetchone()), "Application is not configured")
        jobs, _, _ = snapshot(c)  # validate all schema assumptions before changing anything
        settings = read_setting(c, "automation", {})
        settings["paused"] = True
        write_setting(c, "automation", settings)
        organizer = read_setting(c, "organizer_automation", {})
        if organizer:
            organizer["paused"] = True
            write_setting(c, "organizer_automation", organizer)
        for jid in jobs:
            request_cancel(db, c, jid)
        return set(jobs)

def health():
    cfg = Config.from_env()
    host = "127.0.0.1" if cfg.host_allowed("127.0.0.1") else cfg.allowed_hosts[0]
    port = int(os.environ.get("SPDTAG_PORT", "8080"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"Host": host})
    with opener.open(req, timeout=3) as response:
        payload = json.load(response)
    require(payload.get("ok") is True and payload.get("version") == __version__ and not payload.get("worker_fault"),
            "Worker unhealthy or version mismatch")
    age = payload.get("worker_age_seconds")
    require(type(age) in (float, int) and 0 <= age < 600, "Worker heartbeat unavailable")
    return age

def wait_idle(db, targets, after, *, health_check=health, seconds=240):
    deadline = time.monotonic() + seconds
    stable = 0
    while time.monotonic() < deadline:
        with db.connect(immediate=True) as c:
            jobs, counts, paused = snapshot(c)
        require(paused, "Automation was resumed; do not restart")
        require(set(jobs) <= targets and all(state == "cancelling" for state in jobs.values()),
                "New or resumed work appeared; do not restart")
        age = health_check()
        if not jobs and not any(counts) and age < 1.5 and time.time() - age > after + .2:
            stable += 1
            if stable >= 2:
                return
        else:
            stable = 0
        time.sleep(1)
    raise RuntimeError("Safe checkpoint timed out; leave automation paused, wait and retry")

def main():
    require(__version__ in VERSIONS, "Unsupported installed version; no restart")
    path = Path(os.environ.get("SPDTAG_DATA_DIR", "/data")) / "spdsongtag.sqlite3"
    require(path.is_file(), "Existing database not found")
    health()
    # Do not initialize/migrate or create another worker in a running container.
    db = DB.__new__(DB)
    db.path = path
    targets = cancel_pending(db)
    print(f"Automation paused; cancellation requested for {len(targets)} job(s). Waiting for safe checkpoint.", flush=True)
    wait_idle(db, targets, time.time())
    print("Safe idle confirmed. Upgrade may proceed; automation remains paused.", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Only known, static guard messages reach the console. Do not print DB or HTTP details.
        message = str(exc) if type(exc) is RuntimeError else "Health/database check failed"
        print("SPDsongtag drain stopped: " + message, flush=True)
        raise SystemExit(2)
