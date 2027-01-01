"""Private notification projection. Optional outbound delivery is separate.

SQLite triggers snapshot meaningful job and cycle transitions in the same transaction
as their source state; error/review bursts update one aggregate record. A read marker
is durable and does not reset merely because the same grouped error count increases.
The API deliberately exposes no file paths, tag data, query parameters, or credentials.
"""
from typing import Literal

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .db import dumps, loads, now

CATEGORIES = ("scan", "match", "artwork", "tags", "organizer", "automation", "errors", "review", "provider", "other")
LEVELS = {"info": 0, "warning": 1, "error": 2}
DEFAULT = {"categories": {key: True for key in CATEGORIES}, "minimum_level": "info", "minimum_errors": 1}
ACTIVE = "('queued','running','paused','waiting_provider','deferred','cancelling')"
TERMINAL = "('completed','completed_with_errors','completed_with_skips','failed','cancelled')"
CLOCK = "(julianday('now')-2440587.5)*86400.0"
RUN = "json_extract(q.params,'$.automation_run')"
GROUP = f"CASE WHEN {RUN} IS NOT NULL THEN 'run:'||{RUN} ELSE 'job:'||q.id END"
KIND = f"CASE WHEN {RUN} IS NOT NULL THEN 'automation' WHEN q.kind='auto_organize' THEN 'organize' WHEN q.kind IN ('scan','match','auto_cover','apply','undo','organize','organize_undo') THEN q.kind ELSE 'other' END"
CATEGORY = f"""CASE WHEN {RUN} IS NOT NULL THEN 'automation'
 WHEN q.kind='scan' THEN 'scan' WHEN q.kind='match' THEN 'match'
 WHEN q.kind='auto_cover' THEN 'artwork' WHEN q.kind IN ('apply','undo') THEN 'tags'
 WHEN q.kind IN ('organize','organize_undo','auto_organize') THEN 'organizer' ELSE 'other' END"""
JOB = f"CASE WHEN {RUN} IS NULL THEN q.id END"
# Use only the fixed provider name list; never persist arbitrary event source values.
SOURCE = """CASE WHEN lower(NEW.source) IN ('musicbrainz','acoustid','caa','fanart','commons')
 THEN lower(NEW.source) ELSE 'provider' END"""
EVENT_GROUP = """CASE WHEN NEW.run_id IS NOT NULL THEN 'run:'||NEW.run_id
 WHEN NEW.job_id IS NOT NULL THEN 'job:'||NEW.job_id
 ELSE 'hour:'||CAST(NEW.created/3600 AS INTEGER) END"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications(
 id TEXT PRIMARY KEY,
 category TEXT NOT NULL,
 kind TEXT NOT NULL,
 action TEXT NOT NULL,
 level TEXT NOT NULL CHECK(level IN ('info','warning','error')),
 created REAL NOT NULL,
 updated REAL NOT NULL,
 count INTEGER NOT NULL DEFAULT 1 CHECK(count>=1),
 job_id INTEGER,
 run_id INTEGER,
 source TEXT,
 read_at REAL
);
CREATE INDEX IF NOT EXISTS notifications_updated ON notifications(updated DESC,id);
CREATE INDEX IF NOT EXISTS notification_created_idx ON notifications(created);
CREATE INDEX IF NOT EXISTS notifications_unread ON notifications(level,category,updated DESC) WHERE read_at IS NULL;
CREATE INDEX IF NOT EXISTS notifications_job_run ON jobs(json_extract(params,'$.automation_run'));
CREATE INDEX IF NOT EXISTS notifications_failed_items ON job_items(job_id) WHERE state='failed';
"""

COLS = "(id,category,kind,action,level,created,updated,count,job_id,run_id,source)"
# Do not reset read markers for repeats. Escalation from warning to error is a genuinely
# different state and may make a previously read group unread once.
AGGREGATE = """ON CONFLICT(id) DO UPDATE SET count=notifications.count+excluded.count,
 updated=MAX(notifications.updated,excluded.updated),
 read_at=CASE WHEN notifications.level!='error' AND excluded.level='error' THEN NULL ELSE notifications.read_at END,
 level=CASE WHEN notifications.level='error' OR excluded.level='error' THEN 'error'
            WHEN notifications.level='warning' OR excluded.level='warning' THEN 'warning' ELSE 'info' END"""


def job_error(where, timestamp=CLOCK):
    return f"""INSERT INTO notifications{COLS}
    SELECT ({GROUP})||':errors','errors',({KIND}),'errors','error',{timestamp},{timestamp},1,({JOB}),{RUN},NULL
    FROM jobs q WHERE {where} {AGGREGATE};"""


def started_sql(where, seed=False):
    # For seed, one row per group; live INSERT OR IGNORE prevents repeated retries
    # or successive phases of an automation run from generating duplicate starts.
    timestamp = "MIN(COALESCE(q.started,q.created))" if seed else "COALESCE(q.started,q.created)"
    group = f" GROUP BY ({GROUP})" if seed else ""
    return f"""INSERT OR IGNORE INTO notifications{COLS}
    SELECT ({GROUP})||':started',({CATEGORY}),({KIND}),'started','info',
           {timestamp},{timestamp},1,({JOB}),{RUN},NULL
    FROM jobs q WHERE {where}{group};"""


def outcome_expr():
    # The group may contain completed earlier stages and then fail in a later stage.
    # Inspect the entire run rather than treating the final job as the whole outcome.
    return f"""CASE WHEN {RUN} IS NULL THEN q.state
      WHEN EXISTS(SELECT 1 FROM jobs z WHERE json_extract(z.params,'$.automation_run')={RUN} AND z.state='cancelled') THEN 'cancelled'
      WHEN EXISTS(SELECT 1 FROM jobs z WHERE json_extract(z.params,'$.automation_run')={RUN} AND z.state='failed') THEN 'failed'
      WHEN EXISTS(SELECT 1 FROM jobs z WHERE json_extract(z.params,'$.automation_run')={RUN} AND z.state='completed_with_errors') THEN 'completed_with_errors'
      WHEN EXISTS(SELECT 1 FROM jobs z WHERE json_extract(z.params,'$.automation_run')={RUN} AND z.state='completed_with_skips') THEN 'completed_with_skips'
      ELSE 'completed' END"""


def outcome_sql(where, seed=False):
    # The scheduler enqueues the next phase atomically before marking the current
    # one terminal. Therefore no completion until all linked jobs are terminal.
    group = f" GROUP BY ({GROUP})" if seed else ""
    timestamp = "MAX(COALESCE(q.ended,q.started,q.created))" if seed else f"COALESCE(q.ended,q.started,{CLOCK})"
    return f"""INSERT OR IGNORE INTO notifications{COLS}
    SELECT key||':'||outcome AS id,category,kind,outcome,
      CASE outcome WHEN 'failed' THEN 'error' WHEN 'completed_with_errors' THEN 'warning' WHEN 'completed_with_skips' THEN 'warning' ELSE 'info' END,
      stamp,stamp,1,job_id,run_id,NULL
    FROM (SELECT ({GROUP}) AS key,({CATEGORY}) AS category,({KIND}) AS kind,({JOB}) AS job_id,
          {RUN} AS run_id,({outcome_expr()}) AS outcome,{timestamp} AS stamp
      FROM jobs q WHERE {where} AND q.state IN {TERMINAL}
      AND ({RUN} IS NULL OR NOT EXISTS(SELECT 1 FROM jobs z
           WHERE json_extract(z.params,'$.automation_run')={RUN} AND z.state NOT IN {TERMINAL})){group});"""


def automation_review():
    return f"""INSERT INTO notifications{COLS}
    VALUES('run:'||NEW.run_id||':review','review','automation','review','warning',{CLOCK},{CLOCK},1,NULL,NEW.run_id,NULL)
    {AGGREGATE};"""


def manual_review():
    return f"""INSERT INTO notifications{COLS}
    SELECT 'job:'||q.id||':review','review','match','review','warning',{CLOCK},{CLOCK},1,q.id,NULL,NULL
    FROM jobs q WHERE q.kind='match' AND q.state='running' AND {RUN} IS NULL
      AND q.current=CAST(NEW.id AS TEXT) ORDER BY q.id DESC LIMIT 1
    {AGGREGATE};"""


def event_notification(category, kind, action, level, condition):
    # An uncorrelated manual lookup is grouped per provider and hour. Every
    # correlated provider incident is grouped per cycle/job and provider.
    return f"""INSERT INTO notifications{COLS}
    SELECT ({EVENT_GROUP})||':{category}:'||({SOURCE}),
           '{category}','{kind}','{action}',{level},NEW.created,NEW.created,
           1,NEW.job_id,NEW.run_id,({SOURCE})
    WHERE {condition} {AGGREGATE};"""


def initialize(c):
    c.executescript(SCHEMA)
    # Predicates changed; retain existing notifications/read markers and replace
    # only the obsolete triggers in databases from older releases.
    for old in ("job_outcome_v1", "job_outcome_v2", "job_started_v1", "job_failure_v1",
                "item_insert_failure_v1", "item_update_failure_v1"):
        c.execute("DROP TRIGGER IF EXISTS notification_" + old)
    # CREATE IF NOT EXISTS in SQLite is safe on restart; these names are versioned
    # to keep initialization deterministic and allow future schema migrations.
    triggers = [
        f"""CREATE TRIGGER IF NOT EXISTS notification_job_started_v2 AFTER UPDATE OF state ON jobs
              WHEN NEW.state='running' AND OLD.state!='running' BEGIN
              {started_sql('q.id=NEW.id')} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_job_outcome_v3 AFTER UPDATE OF state ON jobs
              WHEN NEW.state IN {TERMINAL} AND OLD.state!=NEW.state BEGIN
              {outcome_sql('q.id=NEW.id')} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_job_failure_v2 AFTER UPDATE OF state ON jobs
              WHEN NEW.state='failed' AND OLD.state!='failed' AND NOT EXISTS
                (SELECT 1 FROM job_items WHERE job_id=NEW.id AND state='failed') BEGIN
              {job_error('q.id=NEW.id')} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_item_insert_failure_v2 AFTER INSERT ON job_items
              WHEN NEW.state='failed' BEGIN {job_error('q.id=NEW.job_id')} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_item_update_failure_v2 AFTER UPDATE OF state ON job_items
              WHEN NEW.state='failed' AND OLD.state!='failed' BEGIN {job_error('q.id=NEW.job_id')} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_auto_review_insert_v1 AFTER INSERT ON automation_results
              WHEN NEW.state='review' BEGIN {automation_review()} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_auto_review_update_v1 AFTER UPDATE OF state ON automation_results
              WHEN NEW.state='review' AND OLD.state!='review' BEGIN {automation_review()} END;""",
        f"""CREATE TRIGGER IF NOT EXISTS notification_manual_review_v1 AFTER UPDATE OF state ON albums
              WHEN NEW.state='review' AND OLD.state!='review' BEGIN {manual_review()} END;""",
    ]
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_events'").fetchone():
        triggers += [
            f"""CREATE TRIGGER IF NOT EXISTS notification_provider_event_v1 AFTER INSERT ON audit_events
                  WHEN NEW.category='provider' AND NEW.state IN ('failed','deferred') BEGIN
                  {event_notification('provider','provider','provider_issue',"CASE WHEN NEW.state='deferred' THEN 'warning' ELSE 'error' END","1=1")} END;""",
            f"""CREATE TRIGGER IF NOT EXISTS notification_artwork_event_v1 AFTER INSERT ON audit_events
                  WHEN NEW.category='artwork' AND NEW.job_id IS NULL AND NEW.run_id IS NULL
                  AND NEW.state IN ('success','failed','deferred','no_match','skipped') BEGIN
                  {event_notification('artwork','auto_cover','artwork_lookup',"CASE WHEN NEW.state='failed' THEN 'error' WHEN NEW.state='deferred' THEN 'warning' ELSE 'info' END","1=1")} END;""",
        ]
    c.executescript("\n".join(triggers))
    # One-time historic projection. Previous jobs are preserved; their source state
    # produces just one start/outcome and one grouped error per job or cycle, not
    # separate notifications for all of the library files. Never overwrite read state.
    if not c.execute("SELECT 1 FROM settings WHERE key='notifications_seeded_v1'").fetchone():
        c.execute(started_sql("q.started IS NOT NULL", seed=True))
        c.execute(outcome_sql("1=1", seed=True))
        c.execute(f"""INSERT OR IGNORE INTO notifications{COLS}
          SELECT ({GROUP})||':errors','errors',({KIND}),'errors','error',
            MIN(COALESCE(q.started,q.created)),MAX(COALESCE(q.ended,q.started,q.created)),
            SUM(n),({JOB}),{RUN},NULL
          FROM jobs q JOIN (SELECT job_id,COUNT(*) n FROM job_items WHERE state='failed' GROUP BY job_id
               UNION ALL SELECT id,1 FROM jobs z WHERE z.state='failed'
               AND NOT EXISTS(SELECT 1 FROM job_items WHERE job_id=z.id AND state='failed')) errors ON errors.job_id=q.id
          GROUP BY ({GROUP})""")
        c.execute("""INSERT OR IGNORE INTO notifications(id,category,kind,action,level,created,updated,count,run_id)
          SELECT 'run:'||r.run_id||':review','review','automation','review','warning',
                 a.created,a.created,COUNT(*),r.run_id
          FROM automation_results r JOIN automation_runs a ON r.run_id=a.id
          WHERE r.state='review' GROUP BY r.run_id""")
        c.execute("INSERT OR REPLACE INTO settings VALUES('notifications_seeded_v1','true')")


class PreferenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: dict[str, bool]
    minimum_level: Literal["info", "warning", "error"] = "info"
    minimum_errors: int = Field(default=1, ge=1, le=10000)


class ReadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(default_factory=list, max_length=500)
    all: bool = False


def preferences(db):
    value = db.setting("notification_preferences", {})
    return {
        "categories": {**DEFAULT["categories"], **{k: bool(v) for k,v in value.get("categories", {}).items() if k in CATEGORIES}},
        "minimum_level": value.get("minimum_level", "info") if value.get("minimum_level", "info") in LEVELS else "info",
        "minimum_errors": max(1, min(10000, int(value.get("minimum_errors", 1)))),
    }


def visible(settings):
    categories = [key for key, enabled in settings["categories"].items() if enabled]
    levels = [key for key, rank in LEVELS.items() if rank >= LEVELS[settings["minimum_level"]]]
    sql = "category IN (" + (",".join("?" for _ in categories) or "NULL") + ")"
    sql += " AND level IN (" + ",".join("?" for _ in levels) + ") AND (category!='errors' OR count>=?)"
    return sql, [*categories,*levels,settings["minimum_errors"]]


def unread_count(db):
    sql,args = visible(preferences(db))
    return db.one("SELECT COUNT(*) n FROM notifications WHERE read_at IS NULL AND "+sql,args)["n"]


def register_notifications(app, db, logged, mutate, delivery=None):
    with db.connect() as c:
        initialize(c)
    from .notification_delivery import NotificationDelivery, register_channel_routes
    register_channel_routes(app,delivery or NotificationDelivery(db),logged,mutate)

    @app.get("/api/notifications/settings", dependencies=[Depends(logged)])
    def get_settings():
        return preferences(db)

    @app.post("/api/notifications/settings", dependencies=[Depends(mutate)])
    def save_settings(body: PreferenceBody):
        if set(body.categories) != set(CATEGORIES):
            raise HTTPException(400,"invalid_notification_settings")
        db.set_setting("notification_preferences",body.model_dump())
        return preferences(db)

    @app.get("/api/notifications/count", dependencies=[Depends(logged)])
    def count():
        return {"unread":unread_count(db)}

    @app.get("/api/notifications", dependencies=[Depends(logged)])
    def list_notifications(page: int=Query(1,ge=1,le=100000),limit: int=Query(25,ge=1,le=200),
                           category: str=Query("",max_length=32),
                           level: Literal["","info","warning","error"]="",
                           state: Literal["","read","unread"]=""):
        if category and category not in CATEGORIES:
            raise HTTPException(400,"invalid_notification_filter")
        sql,args=visible(preferences(db))
        if category: sql+=" AND category=?";args.append(category)
        if level: sql+=" AND level=?";args.append(level)
        if state: sql+=" AND read_at IS "+("NULL" if state=="unread" else "NOT NULL")
        with db.connect() as c:
            c.execute("BEGIN")
            total=c.execute("SELECT COUNT(*) FROM notifications WHERE "+sql,args).fetchone()[0]
            items=[dict(row) for row in c.execute("SELECT * FROM notifications WHERE "+sql+
                   " ORDER BY updated DESC,id LIMIT ? OFFSET ?",(*args,limit,(page-1)*limit))]
        return {"items":items,"total":total,"page":page,"limit":limit,"unread":unread_count(db)}

    @app.post("/api/notifications/read", dependencies=[Depends(mutate)])
    def mark_read(body: ReadBody):
        if (body.all and body.ids) or (not body.all and not body.ids) or any(len(x)>180 for x in body.ids):
            raise HTTPException(400,"invalid_notification_selection")
        sql,args=visible(preferences(db))
        if not body.all:
            sql+=" AND id IN ("+",".join("?" for _ in body.ids)+")"
            args.extend(body.ids)
        with db.connect(immediate=True) as c:
            c.execute("UPDATE notifications SET read_at=? WHERE read_at IS NULL AND "+sql,(now(),*args))
        return {"unread":unread_count(db)}
