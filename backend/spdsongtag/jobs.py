"""Single durable worker; SQLite is the queue, not an in-memory list."""
import contextlib
import fcntl
import logging
import os
import sqlite3
import threading
import time
import uuid
from .db import dumps,loads,now
from .job_display import describe_target
from .filesystem import (SafetyError,safe_file,discover,scope_prefix,identity,stored_identity,digest_file,directory_fd)
from .tags import EXTENSIONS,read_audio,infer,BASE_FIELDS,HINT_VERSION
from .matching import find_candidates,candidate_changes
from .providers import ProviderError,ProviderDeferred
from .events import record_event,event_context
from .operations import Operations
from .automation import Automation
from .organizer import Organizer
from .organizer_automation import KEY as ORGANIZER_KEY,KIND as AUTO_ORGANIZE,OrganizerAutomation

log=logging.getLogger(__name__)
TERMINAL={"completed","completed_with_errors","completed_with_skips","cancelled","failed"}


def close_cancelled_items(c,jid):
    """Preserve completed/failed evidence; only close work that did not finish."""
    c.execute("UPDATE job_items SET state='cancelled' WHERE job_id=? AND state IN ('queued','running')",(jid,))


def finish_cancel(db,c,jid,detail="manual_cancel"):
    """Called only at an idle boundary or after exclusive worker recovery."""
    row=c.execute("SELECT kind,params,state,worker_active,message FROM jobs WHERE id=?",(jid,)).fetchone()
    if not row or row["worker_active"] or row["state"]!="cancelling":return False
    close_cancelled_items(c,jid)
    c.execute("UPDATE jobs SET state='cancelled',ended=?,current=NULL WHERE id=?",(now(),jid))
    record_event(db,c=c,category="job",action=row["kind"],state="cancelled",detail=row["message"] or detail,
                 job_id=jid,run_id=loads(row["params"],{}).get("automation_run"))
    return True


def request_cancel(db,c,jid,detail="manual_cancel"):
    """Caller holds BEGIN IMMEDIATE; don't publish terminal while worker owns job."""
    row=c.execute("SELECT kind,params,state,worker_active FROM jobs WHERE id=?",(jid,)).fetchone()
    if not row or row["state"] in TERMINAL or row["state"]=="cancelling":return None
    c.execute("UPDATE jobs SET state='cancelling',ended=NULL,message=? WHERE id=?",
              (None if detail=="manual_cancel" else detail,jid))
    # The worker may still be writing a claimed item, or discovering paths.
    # Only queued items are closed here; final checkpoint closes all remaining items.
    c.execute("UPDATE job_items SET state='cancelled' WHERE job_id=? AND state='queued'",(jid,))
    record_event(db,c=c,category="job",action=row["kind"],state="cancelling",detail=detail,
                 job_id=jid,run_id=loads(row["params"],{}).get("automation_run"))
    return "cancelled" if finish_cancel(db,c,jid,detail) else "cancelling"
def error_code(exc):
    if isinstance(exc,(SafetyError,ProviderError)):return str(exc)[:160]
    if isinstance(exc,PermissionError):return "permission_denied"
    if isinstance(exc,FileNotFoundError):return "file_missing"
    if isinstance(exc,OSError):return "filesystem_error"
    if isinstance(exc,ValueError) and str(exc) in ("unsupported_audio","audio_parse_error","audio_format_mismatch","invalid_audio_metadata","invalid_tag"):return str(exc)
    return "processing_error"

def new_job(db,kind,params,targets=None,c=None):
    if c is None:
        with db.connect(immediate=True) as conn:return new_job(db,kind,params,targets,conn)
    jid=c.execute("INSERT INTO jobs(kind,state,phase,params,created) VALUES(?,'queued',?,?,?)",
                  (kind,"prepare" if kind=="scan" else "work",dumps(params),now())).lastrowid
    if targets is not None:c.executemany("INSERT OR IGNORE INTO job_items(job_id,target) VALUES(?,?)",((jid,str(t)) for t in targets))
    return jid

def create_match_job(db,scope="",album_ids=None,force=False,c=None):
    if c is None:
        with db.connect(immediate=True) as conn:return create_match_job(db,scope,album_ids,force,conn)
    jid=new_job(db,"match",{"scope":scope,"force":force},c=c)
    query="SELECT DISTINCT a.id FROM albums a JOIN files f ON f.group_key=a.group_key WHERE f.missing=0 AND f.error IS NULL"
    args=[]
    if scope:query+=" AND (f.path=? OR substr(f.path,1,length(?)+1)=?||'/')";args.extend([scope]*3)
    if album_ids:
        query+=" AND a.id IN ("+",".join("?" for _ in album_ids)+")";args.extend(album_ids)
    query+=" AND a.deferred=0"
    if not force:query+=" AND a.state IN ('pending','unmatched','error')"
    c.execute("INSERT OR IGNORE INTO job_items(job_id,target) SELECT ?,CAST(q.id AS TEXT) FROM ("+query+") q",(jid,*args))
    return jid

def summarize(db,row):
    # Read job state and counters under a single SQLite snapshot. Polling during
    # a retry/cancel must never combine an old terminal state with new active work.
    with db.connect() as c:
        c.execute("BEGIN")
        latest=c.execute("SELECT * FROM jobs WHERE id=?",(row["id"],)).fetchone()
        if latest:row=dict(latest)
        counts=dict(c.execute("""SELECT COUNT(*) AS total,
            COALESCE(SUM(state='completed'),0) AS done,
            COALESCE(SUM(state='failed'),0) AS errors,
            COALESCE(SUM(state='queued'),0) AS queued,
            COALESCE(SUM(state='running'),0) AS running,
            COALESCE(SUM(state='cancelled'),0) AS cancelled_items,
            COALESCE(SUM(json_extract(result,'$.written_fields')),0) AS written_fields,
            COALESCE(SUM(json_extract(result,'$.skipped_fields')),0) AS skipped_fields,
            COALESCE(SUM(json_extract(result,'$.remaining_fields')),0) AS remaining_fields
            FROM job_items WHERE job_id=?""",(row["id"],)).fetchone())
    result={k:v for k,v in row.items() if k!="params"}
    params=loads(row.get("params"),{})
    display=describe_target(db,row["kind"],row.get("current"))
    result["current_path"]=display["path"]
    result["current_album"]=display["album"]
    if row["kind"]=="apply" and params.get("review_next") is True:
        result["review_album_id"]=params.get("review_album_id")
        result["review_album_title"]=params.get("review_album_title")
    result["retry_at"]=params.get("_retry_at")
    result["retry_service"]=params.get("_retry_service")
    result["retry_reason"]=params.get("_retry_reason")
    result.update(counts)
    result["processed"]=counts["done"]+counts["errors"]
    result["percent"]=None if row["phase"]=="prepare" else round(result["processed"]*100/counts["total"]) if counts["total"] else (100 if row["state"] in TERMINAL else 0)
    return result

def save_proposals(c,album,files,candidate,state,source="MusicBrainz"):
    version=uuid.uuid4().hex;by_id={f["id"]:f for f in files}
    for mapping in candidate["mapping"]:
        f=by_id.get(mapping["file_id"])
        if not f or f["error"] or f["missing"]:continue
        old=loads(f["tags"],{})
        new=candidate_changes(candidate,mapping)
        if candidate.get("has_cover") and not old.get("has_cover"):new["has_cover"]=True
        # only values supplied by the source; blank values never delete tags.
        c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",(album["id"],f["id"],version,source,candidate["score"],dumps(old),dumps(new),f["digest"],f["mtime_ns"],f["size"]))
    c.execute("UPDATE albums SET version=?,selected=?,state=?,score=?,updated=? WHERE id=?",
              (version,candidate["id"],state,candidate["score"],now(),album["id"]))
    return version

class Worker:
    def __init__(self,db,cfg,providers):
        self.db=db;self.cfg=cfg;self.providers=providers
        # Direct proposal edits in HTTP handlers share this lock with atomic file writes.
        self.mutation_lock=threading.RLock()
        self.operations=Operations(db,cfg,providers)
        self.organizer=Organizer(db,cfg)
        self.automation=Automation(db,cfg,self)
        self.organizer_automation=OrganizerAutomation(db,cfg,self)
        self.stop_event=threading.Event()
        self.wake=threading.Event()
        self.thread=None
        self.lock_fd=None
        self.heartbeat=now()
        self.fault=None

    def start(self):
        self.lock_fd=os.open(self.cfg.data/"worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:fcntl.flock(self.lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock_fd);self.lock_fd=None
            raise RuntimeError("another worker is active")
        self.operations.recover()
        self.organizer.recover()
        with self.db.connect(immediate=True) as c:
            # The exclusive process lock and recovery above establish that no
            # old worker can still mutate a file. Never resurrect cancelled work.
            c.execute("UPDATE jobs SET worker_active=0")
            for row in c.execute("SELECT id FROM jobs WHERE state='cancelling'").fetchall():
                finish_cancel(self.db,c,row["id"])
            for row in c.execute("SELECT id FROM jobs WHERE state='cancelled'").fetchall():
                close_cancelled_items(c,row["id"])
            c.execute("UPDATE job_items SET state='queued' WHERE state='running' AND job_id IN (SELECT id FROM jobs WHERE state IN ('running','queued','paused'))")
            c.execute("UPDATE jobs SET state='queued',current=NULL WHERE state='running'")
        self.thread=threading.Thread(target=self.loop,name="spdsongtag-worker",daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set();self.wake.set()
        if self.thread:self.thread.join(timeout=20)
        if self.lock_fd is not None and (not self.thread or not self.thread.is_alive()):
            fcntl.flock(self.lock_fd,fcntl.LOCK_UN);os.close(self.lock_fd);self.lock_fd=None

    def notify(self):self.wake.set()

    def loop(self):
        while not self.stop_event.is_set():
            self.heartbeat=now()
            try:
                if not self.run_next():
                    self.wake.wait(0.5);self.wake.clear()
            except Exception as exc:
                # This boundary is reached only when the normal durable job
                # error handling itself failed (e.g. SQLite could not record a
                # result). Retrying another job can hide a stranded 'running'
                # item or an unresolved apply/undo. Fail closed and expose an
                # unhealthy worker instead of refreshing heartbeat forever.
                self.fault="worker_database_error" if isinstance(exc,sqlite3.DatabaseError) else "worker_loop_error"
                log.error(self.fault)
                try:
                    with self.db.connect(immediate=True) as c:
                        from .automation import read_setting,write_setting
                        for key in ("automation",ORGANIZER_KEY):
                            raw=read_setting(c,key,{})
                            if raw:
                                raw["paused"]=True
                                write_setting(c,key,raw)
                        record_event(self.db,c=c,category="job",action="worker",state="failed",detail=self.fault)
                except Exception:
                    # DB may still be unavailable. Never print raw exceptions,
                    # continue writes, or invent a successful recovery.
                    log.warning("worker_fault_history_unavailable")
                return

    def run_next(self):
        self.heartbeat=now()
        with self.db.connect(immediate=True) as c:
            paused=self.automation.tick(c)
            organizer_paused=self.organizer_automation.tick(c)
            # A provider cooldown is persisted in the job itself so a restart or
            # pause/resume cannot bypass Retry-After or turn pending items into failures.
            row=c.execute("SELECT * FROM jobs WHERE state='queued' AND worker_active=0"+
                          (" AND json_extract(params,'$.automation_run') IS NULL" if paused else "")+
                          (" AND kind!='"+AUTO_ORGANIZE+"'" if organizer_paused else "")+
                          " AND COALESCE(json_extract(params,'$._retry_at'),0)<=?"
                          " ORDER BY id LIMIT 1",(now(),)).fetchone()
            if not row:return False
            job=dict(row)
            params=loads(job["params"],{})
            was_deferred=params.pop("_retry_at",None) is not None
            params.pop("_retry_service",None);params.pop("_retry_reason",None)
            job["params"]=dumps(params)
            c.execute("UPDATE jobs SET state='running',worker_active=1,started=COALESCE(started,?),ended=NULL,message=NULL,params=? WHERE id=?",
                      (now(),job["params"],job["id"]))
            record_event(self.db,c=c,category="job",action=job["kind"],state="resumed" if was_deferred else "started",
                         job_id=job["id"],run_id=params.get("automation_run"))
        try:self.run_job(job)
        except Exception as exc:
            with self.db.connect(immediate=True) as c:
                error=error_code(exc)
                changed=c.execute("UPDATE jobs SET state='failed',message=?,ended=? WHERE id=? AND state='running'",(error,now(),job["id"])).rowcount
                if changed:
                    # No stranded item whose worker has exited on a fatal error.
                    c.execute("UPDATE job_items SET state='failed',error=? WHERE job_id=? AND state='running'",(error,job["id"]))
                    record_event(self.db,c=c,category="job",action=job["kind"],state="failed",
                                 job_id=job["id"],run_id=params.get("automation_run"),detail=error)
                elif isinstance(exc,sqlite3.DatabaseError):
                    # An uncertain DB commit while cancelling/paused is not a
                    # safe checkpoint. Fault the worker and leave its durable
                    # ownership until exclusive startup recovery.
                    raise
                else:
                    c.execute("UPDATE job_items SET state='failed',error=? WHERE job_id=? AND state='running'",(error,job["id"]))
        # Reached only if the worker has returned from discovery and any
        # claimed atomic operation and durable accounting has succeeded.
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE jobs SET worker_active=0 WHERE id=?",(job["id"],))
            finish_cancel(self.db,c,job["id"])
        return True

    def state(self,jid):
        row=self.db.one("SELECT state FROM jobs WHERE id=?",(jid,))
        return row["state"] if row else "cancelled"

    def continue_job(self,jid):
        if self.stop_event.is_set():
            with self.db.connect() as c:c.execute("UPDATE jobs SET state='queued' WHERE id=? AND state='running'",(jid,))
            return False
        return self.automation.boundary(jid) and self.organizer_automation.boundary(jid)

    def discover_job(self,job):
        jid=job["id"];params=loads(job["params"],{})
        scope=scope_prefix(params.get("scope",""))
        if params.get("automation_run"):
            # Pin the opened root and scope identities before enumerating. A prior
            # partial scan is never proof of a complete inventory after remount.
            with self.db.connect(immediate=True) as c:
                self.automation.begin_scan(c,jid,scope)
        else:
            with directory_fd(self.cfg.root,scope):pass
        batch=[]
        def flush():
            with self.db.connect(immediate=True) as c:
                c.executemany("INSERT OR IGNORE INTO job_items(job_id,target,state,error) VALUES(?,?,?,?)",batch)
            batch.clear()
        for item in discover(self.cfg.root,scope,EXTENSIONS,params.get("excluded",[])):
            if not self.continue_job(jid):
                if batch:flush()
                return False
            if isinstance(item,tuple):
                batch.append((jid,"!directory:"+item[1],"failed","discovery_error"))
            else:batch.append((jid,item,"queued",None))
            if len(batch)>=128:flush()
        if batch:flush()
        with self.db.connect() as c:c.execute("UPDATE jobs SET phase='work' WHERE id=?",(jid,))
        return True

    def run_job(self,job):
        jid=job["id"];params=loads(job["params"],{})
        if job["kind"]=="scan":
            if params.get("automation_run") and job["phase"]=="work":
                # Jobs from the previous release can already be in the work phase
                # with no pinned scan identity. Discard only their derived queue and
                # seen markers, then enumerate afresh; never trust old partial state.
                with self.db.connect(immediate=True) as c:
                    if not self.automation.has_scan_stamp(c,jid):
                        c.execute("DELETE FROM job_items WHERE job_id=?",(jid,))
                        c.execute("UPDATE files SET seen_job=NULL WHERE seen_job=?",(jid,))
                        c.execute("UPDATE jobs SET phase='prepare' WHERE id=?",(jid,))
                        job["phase"]="prepare"
                    elif not self.automation.scan_stamp_live(c,jid):
                        raise SafetyError("library_empty_or_unavailable")
            if job["phase"]=="prepare" and not self.discover_job(job):return
        while self.continue_job(jid):
            self.heartbeat=now()
            with self.db.connect(immediate=True) as c:
                # Close the race between continue_job() and this transaction:
                # after Cancel/Pause commits, there can be no new item claim.
                state=c.execute("SELECT state FROM jobs WHERE id=?",(jid,)).fetchone()
                if not state or state["state"]!="running":return
                row=c.execute("SELECT * FROM job_items WHERE job_id=? AND state='queued' ORDER BY id LIMIT 1",(jid,)).fetchone()
                if not row:break
                item=dict(row)
                c.execute("UPDATE job_items SET state='running',error=NULL,result=NULL WHERE id=?",(item["id"],))
                c.execute("UPDATE jobs SET current=? WHERE id=?",(item["target"],jid))
            context_token=event_context.set({"job_id":jid,"run_id":params.get("automation_run"),
                    "album_id":int(item["target"]) if job["kind"] in ("match","auto_cover",AUTO_ORGANIZE) and item["target"].isdigit() else None})
            result=None
            try:
                automatic=bool(params.get("automation_run"))
                if job["kind"]=="scan":self.scan(jid,item["target"],params.get("incremental",False))
                elif job["kind"]=="match":
                    if automatic:self.automation.match(int(item["target"]),params)
                    else:self.match(int(item["target"]))
                elif job["kind"]=="auto_cover" and automatic:self.automation.cover(int(item["target"]),params)
                elif job["kind"]=="apply":
                    with self.mutation_lock:
                        if automatic:self.automation.apply(jid,int(item["target"]),params)
                        else:result=self.operations.apply(jid,int(item["target"]),params)
                elif job["kind"]=="undo":
                    with self.mutation_lock:self.operations.undo(jid,item["target"],params)
                elif job["kind"]=="organize":
                    with self.mutation_lock:self.organizer.apply(item["target"],params)
                elif job["kind"]==AUTO_ORGANIZE:self.organizer_automation.process(jid,int(item["target"]),params)
                elif job["kind"]=="organize_undo":
                    with self.mutation_lock:self.organizer.undo(item["target"],params)
                else:raise ValueError("unknown_job")
                status="completed";error=None
            except ProviderDeferred as exc:
                # The network call occurred before any atomic write. Requeue the
                # exact item instead of marking an otherwise healthy album as failed.
                with self.db.connect(immediate=True) as c:
                    c.execute("UPDATE job_items SET state='queued',error=NULL WHERE id=? AND state='running'",(item["id"],))
                    current=c.execute("SELECT state,params FROM jobs WHERE id=?",(jid,)).fetchone()
                    if current and current["state"]=="cancelling":
                        deferred=loads(current["params"],{})
                        deferred.update(_retry_at=max(now()+1,float(exc.retry_at)),_retry_service=exc.service,_retry_reason=str(exc))
                        c.execute("UPDATE jobs SET params=? WHERE id=?",(dumps(deferred),jid))
                    elif current and current["state"] in ("running","paused","queued"):
                        deferred=loads(current["params"],{})
                        deferred.update(_retry_at=max(now()+1,float(exc.retry_at)),_retry_service=exc.service,_retry_reason=str(exc))
                        c.execute("UPDATE jobs SET state=?,params=?,message=?,current=? WHERE id=?",
                                  ("paused" if current["state"]=="paused" else "queued",dumps(deferred),str(exc),item["target"],jid))
                        record_event(self.db,c=c,category="job",action=job["kind"],state="deferred",
                                     job_id=jid,run_id=params.get("automation_run"),source=exc.service,detail=str(exc),
                                     retry_after=max(0,float(exc.retry_at)-now()))
                return
            except sqlite3.DatabaseError:
                # A DB-wide problem is not an unsupported music file; stop this
                # scope instead of advancing an untrustworthy inventory.
                raise
            except Exception as exc:
                status="failed";error=error_code(exc)
                if job["kind"]=="scan":
                    with self.db.connect() as c:
                        c.execute("UPDATE files SET error=?,seen_job=? WHERE path=?",(error,jid,item["target"]))
                if job["kind"]=="match":
                    with self.db.connect() as c:
                        if params.get("automation_run"):
                            self.automation.result(c,params["automation_run"],int(item["target"]),state="review",reason=error)
                            # Do not destroy a manual/newer selection if a remote lookup failed.
                            c.execute("UPDATE albums SET state='error',reason=?,updated=? WHERE id=? AND version IS NULL AND state NOT IN ('selected','applied','partial')",(error,now(),int(item["target"])))
                        elif error!="stale_proposal":c.execute("UPDATE albums SET state='error',reason=?,updated=? WHERE id=? AND version IS NULL AND state NOT IN ('selected','applied','partial')",(error,now(),int(item["target"])))
            finally:
                event_context.reset(context_token)
            with self.db.connect() as c:
                c.execute("UPDATE job_items SET state=?,error=?,result=? WHERE id=?",(status,error,dumps(result) if result is not None else None,item["id"]))
                if status=="failed":
                    record_event(self.db,c=c,category="job",action=job["kind"],state="failed",
                                 job_id=jid,run_id=params.get("automation_run"),
                                 path=item["target"] if job["kind"]=="scan" else None,detail=error)
        if not self.continue_job(jid):return
        with self.db.connect(immediate=True) as c:
            if c.execute("SELECT state FROM jobs WHERE id=?",(jid,)).fetchone()[0]!="running":return
            errors=c.execute("SELECT COUNT(*) FROM job_items WHERE job_id=? AND state='failed'",(jid,)).fetchone()[0]
            if job["kind"]=="scan":
                scope=params.get("scope","")
                if params.get("automation_run"):
                    # A failed mount/root, systemic I/O error, or vanished known
                    # scope invalidate its entire inventory. Other scopes can run.
                    problem=self.automation.finish_scan(c,jid,scope)
                    if not problem and not c.execute("SELECT 1 FROM job_items WHERE job_id=? LIMIT 1",(jid,)).fetchone():
                        query="SELECT 1 FROM files WHERE missing=0";args=[]
                        if scope:
                            query+=" AND (path=? OR substr(path,1,length(?)+1)=?||'/')";args.extend([scope]*3)
                        if c.execute(query+" LIMIT 1",args).fetchone():
                            problem="library_empty_or_unavailable"
                    if problem:
                        self.automation.invalidate_scan(c,jid)
                        c.execute("UPDATE jobs SET state='failed',message=?,ended=?,current=NULL WHERE id=?",
                                  (problem,now(),jid))
                        record_event(self.db,c=c,category="job",action="scan",state="failed",
                                     job_id=jid,run_id=params.get("automation_run"),detail=problem)
                        return
                # Mark missing only on a complete unexcluded scan with zero errors.
                if not errors and not params.get("excluded"):
                    where="seen_job IS NOT ?"
                    args=[jid]
                    if scope:where+=" AND (path=? OR substr(path,1,length(?)+1)=?||'/')";args.extend([scope]*3)
                    for prior in c.execute("SELECT DISTINCT a.group_key FROM albums a JOIN files f ON f.group_key=a.group_key WHERE a.state IN ('selected','applied','partial') AND f.missing=0 AND "+where,args).fetchall():
                        self.automation.protect_before_invalidate(c,prior["group_key"])
                    c.execute("UPDATE albums SET state='pending',version=NULL WHERE group_key IN (SELECT group_key FROM files WHERE missing=0 AND "+where+")",args)
                    c.execute("UPDATE files SET missing=1 WHERE "+where,args)
                if params.get("match_after") and not params.get("automation_run"):
                    create_match_job(self.db,scope,force=False,c=c)
            self.automation.advance(c,job,params,errors)
            skips=c.execute("SELECT COALESCE(SUM(json_extract(result,'$.skipped_fields')),0) FROM job_items WHERE job_id=?",(jid,)).fetchone()[0]
            final_state="completed_with_errors" if errors else "completed_with_skips" if skips else "completed"
            c.execute("UPDATE jobs SET state=?,phase='done',current=NULL,ended=? WHERE id=? AND state='running'",(final_state,now(),jid))
            record_event(self.db,c=c,category="job",action=job["kind"],state=final_state,
                         job_id=jid,run_id=params.get("automation_run"))

    def scan(self,jid,relative,incremental=False):
        cached=None
        with safe_file(self.cfg.root,relative) as f:
            before=os.fstat(f.fileno())
            if incremental:
                old=self.db.one("SELECT * FROM files WHERE path=?",(relative,))
                if old and not old["missing"] and not old["error"] and stored_identity(old)==identity(before):
                    previous_hint=loads(old["hint"],{})
                    if previous_hint.get("version")==HINT_VERSION:
                        # Only use a stat-based shortcut for inventory discovery; Apply always
                        # rechecks content SHA-256 and filesystem identity before changing audio.
                        with self.db.connect(immediate=True) as c:
                            if c.execute("UPDATE files SET seen_job=?,scanned=? WHERE id=? AND digest=? AND device=? AND inode=? AND size=? AND mtime_ns=? AND error IS NULL AND missing=0",
                                         (jid,now(),old["id"],old["digest"],*identity(before))).rowcount:
                                return
                    elif previous_hint.get("version") in (2,3,4):
                        # Existing healthy older metadata came from a verified read.
                        # Re-infer the grouping from it without hashing/re-reading
                        # a potentially huge library when inode/size/mtime/device
                        # are unchanged. Invalid/incomplete old records fall back
                        # to a full read; every write still verifies actual SHA.
                        digest=old.get("digest")
                        try:
                            tags=loads(old["tags"],{})
                            if (isinstance(digest,str) and len(digest)==64 and all(ch in "0123456789abcdef" for ch in digest)
                                    and isinstance(tags,dict) and old.get("format") and old.get("length") is not None):
                                cached={"tags":tags,"format":old["format"],"length":old["length"],"bitrate":old["bitrate"]}
                        except (TypeError,ValueError):
                            cached=None
            if cached is None:
                digest=digest_file(f);info=read_audio(f,relative)
            else:
                info=cached
            after=os.fstat(f.fileno())
            if identity(before)!=identity(after):raise SafetyError("changed_file")
        hint=infer(relative,info["tags"])
        with self.db.connect(immediate=True) as c:
            old=c.execute("SELECT * FROM files WHERE path=?",(relative,)).fetchone()
            former_hint=loads(old["hint"],{}) if old else {}
            stable=bool(old and old["digest"]==digest and stored_identity(dict(old))==identity(after) and not old["missing"] and not old["error"])
            if cached is not None and not stable:
                raise SafetyError("changed_file")
            preserve=False
            if stable and former_hint.get("version") in (2,3,4,HINT_VERSION):
                prior=c.execute("SELECT id,state FROM albums WHERE group_key=?",(old["group_key"],)).fetchone()
                # Never reassign confirmed/manual/undo-protected history merely
                # because the filename parser changed. Ordinary unconfirmed file
                # entries can merge into the corrected physical album grouping.
                preserve=bool(former_hint.get("organized_confirmed") is True or
                              prior and (prior["state"] in ("selected","applied","partial") or self.automation.protected(c,prior["id"])))
                if preserve:
                    hint={**former_hint,"version":HINT_VERSION}
            old_evidence={k:v for k,v in former_hint.items() if k!="version"}
            new_evidence={k:v for k,v in hint.items() if k!="version"}
            changed=(not stable or old["group_key"]!=hint["group_key"] or old_evidence!=new_evidence or
                     not preserve and loads(old["tags"],{})!=info["tags"])
            if changed:
                if old:self.automation.protect_before_invalidate(c,old["group_key"])
                self.automation.protect_before_invalidate(c,hint["group_key"])
            c.execute("""INSERT INTO files(path,folder,group_key,tags,hint,format,length,bitrate,size,mtime_ns,device,inode,digest,seen_job,missing,error,scanned)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,NULL,?)
                         ON CONFLICT(path) DO UPDATE SET folder=excluded.folder,group_key=excluded.group_key,tags=excluded.tags,hint=excluded.hint,format=excluded.format,
                         length=excluded.length,bitrate=excluded.bitrate,size=excluded.size,mtime_ns=excluded.mtime_ns,device=excluded.device,inode=excluded.inode,digest=excluded.digest,
                         seen_job=excluded.seen_job,missing=0,error=NULL,scanned=excluded.scanned""",
                      (relative,hint["folder"],hint["group_key"],dumps(info["tags"]),dumps(hint),info["format"],info["length"],info["bitrate"],after.st_size,after.st_mtime_ns,after.st_dev,after.st_ino,digest,jid,now()))
            if changed:
                if old:c.execute("UPDATE albums SET state='pending',version=NULL,updated=? WHERE group_key=?",(now(),old["group_key"]))
                c.execute("""INSERT INTO albums(group_key,folder,title,artist,updated) VALUES(?,?,?,?,?)
                         ON CONFLICT(group_key) DO UPDATE SET title=excluded.title,artist=excluded.artist,folder=excluded.folder,
                         state='pending',version=NULL,updated=excluded.updated""",(hint["group_key"],hint["album_folder"],hint["album"] or hint["title"],hint["artist"],now()))

    def match(self,album_id):
        album=self.db.one("SELECT * FROM albums WHERE id=?",(album_id,))
        if not album or album["deferred"]:return
        files=self.db.all("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL ORDER BY path LIMIT 351",(album["group_key"],))
        if not files:return
        candidates,state=find_candidates(self.providers,album,files,self.db.setting("acoustid_key",""))
        with self.mutation_lock,self.db.connect(immediate=True) as c:
            current=c.execute("SELECT version,updated,deferred FROM albums WHERE id=?",(album_id,)).fetchone()
            if not current or current["deferred"] or current["version"]!=album["version"] or current["updated"]!=album["updated"]:
                raise SafetyError("stale_proposal")
            c.execute("UPDATE albums SET candidates=?,state=?,score=?,reason=?,selected=NULL,version=NULL,updated=? WHERE id=?",
                      (dumps(candidates),state if candidates else "unmatched",candidates[0]["score"] if candidates else None,state,now(),album_id))
            if candidates and state=="matched":save_proposals(c,album,files,candidates[0],"matched")

    def choose(self,album_id,release_id):
        with self.mutation_lock,self.db.connect(immediate=True) as c:
            album=c.execute("SELECT * FROM albums WHERE id=?",(album_id,)).fetchone()
            if not album:raise SafetyError("album_not_found")
            if album["state"] in ("pending","error"):raise SafetyError("stale_proposal")
            candidate=next((x for x in loads(album["candidates"],[]) if x["id"]==release_id),None)
            if not candidate:raise SafetyError("candidate_not_found")
            files=[dict(r) for r in c.execute("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL",(album["group_key"],))]
            version=save_proposals(c,dict(album),files,candidate,"selected")
            self.automation.protect_selection(c,album_id)
            return version

    def manual(self,album_id,file_id,changes):
        with self.mutation_lock,self.db.connect(immediate=True) as c:
            a=c.execute("SELECT * FROM albums WHERE id=?",(album_id,)).fetchone()
            if not a:raise SafetyError("album_not_found")
            files=[dict(r) for r in c.execute("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL",(a["group_key"],))]
            targets=[f for f in files if file_id is None or f["id"]==file_id]
            if not targets:raise SafetyError("file_missing")
            updates={k:v for k,v in changes.items() if k in BASE_FIELDS and isinstance(v,str) and v.strip()}
            if not updates:raise SafetyError("invalid_tag")
            existing={r["file_id"]:dict(r) for r in c.execute("SELECT * FROM proposals WHERE album_id=? AND version=? AND applied=0",(album_id,a["version"]))}
            version=uuid.uuid4().hex
            for f in targets:
                old=loads(f["tags"],{})
                prior=existing.get(f["id"])
                if prior:
                    if (prior["digest"],prior["mtime_ns"],prior["size"])!=(f["digest"],f["mtime_ns"],f["size"]):
                        raise SafetyError("stale_proposal")
                    previous=loads(prior["new"],{})
                    manual_fields=set(previous.get("_manual_fields", [k for k in previous if k in BASE_FIELDS] if prior["source"]=="manual" else []))
                    new={**previous,**updates,"_manual_fields":sorted(manual_fields|set(updates))}
                    source=prior["source"];score=prior["score"]
                else:
                    new={**updates,"_manual_fields":sorted(updates)}
                    source="manual";score=100
                existing[f["id"]]={"file_id":f["id"],"source":source,"score":score,"old":dumps(old),"new":dumps(new),"digest":f["digest"],"mtime_ns":f["mtime_ns"],"size":f["size"]}
            for row in existing.values():
                c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                          (album_id,row["file_id"],version,row["source"],row["score"],row["old"],row["new"],row["digest"],row["mtime_ns"],row["size"]))
            c.execute("UPDATE albums SET version=?,state='selected',updated=? WHERE id=?",(version,now(),album_id))
            self.automation.protect_selection(c,album_id)
            return version
