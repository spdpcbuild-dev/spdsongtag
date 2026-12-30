"""Bounded local operational history, independent from reversible journals.

Only structured status codes and relative library labels are persisted. Provider
callers must never include the request URL, query parameters, headers or keys.
"""
import logging
from contextvars import ContextVar
import math
import re
from pathlib import PurePosixPath
from .db import dumps, now

log = logging.getLogger(__name__)
event_context = ContextVar("audit_event_context", default={})
CATEGORIES = ("provider", "artwork", "tags", "organizer", "job", "automation")
DEFAULT_RETENTION_DAYS = 90
# Actual file mutations are deliberately not pruned: the journals remain the
# source of rollback truth and audit events record the separate apply/undo dates.
TRANSIENT = ("provider", "artwork", "job", "automation")
MAX_TRANSIENT = 100_000
SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events(
 id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, category TEXT NOT NULL,
 action TEXT NOT NULL, state TEXT NOT NULL, source TEXT, detail TEXT, path TEXT,
 job_id INTEGER, run_id INTEGER, album_id INTEGER, file_id INTEGER,
 operation_id TEXT, changes TEXT NOT NULL DEFAULT '[]',
 duration_ms REAL, http_status INTEGER, retry_after REAL
);
CREATE INDEX IF NOT EXISTS audit_events_recent ON audit_events(created DESC,id DESC);
CREATE INDEX IF NOT EXISTS audit_events_category ON audit_events(category,created DESC,id DESC);
CREATE INDEX IF NOT EXISTS audit_events_job ON audit_events(job_id,id);
CREATE INDEX IF NOT EXISTS audit_events_run ON audit_events(run_id,category,id);
CREATE INDEX IF NOT EXISTS audit_events_job_state ON audit_events(job_id,category,state);
CREATE UNIQUE INDEX IF NOT EXISTS audit_events_operation ON audit_events(category,action,operation_id) WHERE operation_id IS NOT NULL;
"""


def code(value, default=None):
    if value is None:return default
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",value):return default
    return value.lower()


def path_label(value):
    if not isinstance(value,str) or not value:return None
    if len(value)>4096 or value.startswith(('/', '\\')) or any(x in value for x in ('\x00','\n','\r','://')):return None
    try:
        if '..' in PurePosixPath(value).parts:return None
    except (ValueError,TypeError):return None
    return value


def optional_id(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and 0<value<=2**63-1 else None


def finite_number(value):
    if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or value<0:return None
    return float(value)


def event_changes(category,changes):
    if category not in ('tags','organizer') or not isinstance(changes,list):return []
    # Organizer plans are bounded to 350 indexed tracks; the folder plus every
    # changed track is retained. Tag writes retain only caller-selected fields.
    values=[]
    for item in changes[:limit_changes(category)]:
        if not isinstance(item,dict) or not code(item.get('field')):continue
        field=code(item['field'])
        before=item.get('before');after=item.get('after')
        if category=='organizer':
            if field not in ('file','folder'):continue
            before=path_label(before);after=path_label(after)
            if not before or not after:continue
        elif field not in ('title','artist','album','albumartist','date','genre','track','tracktotal','disc','disctotal','composer','originaldate','release_id','release_group_id','recording_id','track_id','artist_id','albumartist_id','barcode','catalog','mainartist','guest','has_cover'):
            continue
        # These are values from verified local metadata writes, not provider payloads.
        if not all(v is None or isinstance(v,(str,bool,int,float)) for v in (before,after)):continue
        if isinstance(before,str):before=before[:8192]
        if isinstance(after,str):after=after[:8192]
        if before!=after:values.append({'field':field,'before':before,'after':after})
    return values


def limit_changes(category):return 400 if category=='organizer' else 32


def retention_days(c):
    row=c.execute("SELECT value FROM settings WHERE key='history_retention_days'").fetchone()
    if row:
        try:
            value=int(row[0]);return min(365,max(7,value))
        except (ValueError,TypeError):pass
    return DEFAULT_RETENTION_DAYS


def prune(c):
    ph=','.join('?'*len(TRANSIENT))
    c.execute('DELETE FROM audit_events WHERE category IN ('+ph+') AND created < ?',(*TRANSIENT,now()-retention_days(c)*86400))
    # Limit only transient technical telemetry. Actual verified writes remain.
    c.execute('DELETE FROM audit_events WHERE id IN (SELECT id FROM audit_events WHERE category IN ('+ph+') ORDER BY created DESC,id DESC LIMIT -1 OFFSET ?)',(*TRANSIENT,MAX_TRANSIENT))


def record_event(db, *, category, action, state, source=None, detail=None, path=None,
                 job_id=None,run_id=None,album_id=None,file_id=None,operation_id=None,
                 changes=None,duration_ms=None,http_status=None,retry_after=None,c=None):
    """Record one genuine event; a caller with a transaction may reuse it.

    This is auxiliary history, not the transaction journal. Technical logging
    may fail without aborting unrelated jobs; existing write/undo journals still
    remain recoverable in that case. No caller-supplied exception text is logged.
    """
    if category not in CATEGORIES:raise ValueError('invalid_audit_category')
    action=code(action,'unknown');state=code(state,'unknown')
    source=code(source);detail=code(detail)
    if category=='provider':path=None # Never store a remote URL or request data.
    else:path=path_label(path)
    operation_id=code(operation_id)
    if category=='provider':operation_id=None
    if category in ('provider','artwork') and source not in ('musicbrainz','mb','acoustid','ac','caa','caa_group','fanart','commons','local','embedded'):
        source=None
    if not isinstance(http_status,int) or isinstance(http_status,bool) or not 100<=http_status<=599:http_status=None
    context=event_context.get()
    job_id=job_id if job_id is not None else context.get("job_id")
    run_id=run_id if run_id is not None else context.get("run_id")
    album_id=album_id if album_id is not None else context.get("album_id")
    file_id=file_id if file_id is not None else context.get("file_id")
    args=(now(),category,action,state,source,detail,path,optional_id(job_id),optional_id(run_id),optional_id(album_id),optional_id(file_id),operation_id,
          dumps(event_changes(category,changes)),finite_number(duration_ms),http_status,finite_number(retry_after))
    def insert(conn):
        cur=conn.execute('''INSERT OR IGNORE INTO audit_events(created,category,action,state,source,detail,path,job_id,run_id,album_id,file_id,operation_id,changes,duration_ms,http_status,retry_after)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',args)
        if cur.rowcount and cur.lastrowid%256==0:prune(conn)
        return cur.rowcount>0
    if c is not None:
        return insert(c)
    try:
        with db.connect() as conn:return insert(conn)
    except Exception:
        # Never put database errors (possibly containing private data) in logs.
        log.warning('operational_history_write_failed')
        return False
