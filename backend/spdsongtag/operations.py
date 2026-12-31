"""Transactional per-file tag writes with full original snapshots and restart recovery."""
import contextlib
import os
import shutil
import stat
import uuid
from pathlib import Path
from .db import dumps,loads,now
from .events import record_event
from .capabilities import require_write_root, require_writable_directory
from .filesystem import (SafetyError,parent_fd,regular_fd,identity,stored_identity,digest_file,check_entry,safe_file)
from .tags import read_audio,write_audio,artwork_matches
from .organization_identity import initialize_rebase, journal_rebase, refresh_applied_organization_plans

def copy_bytes(src,dst):
    src.seek(0)
    shutil.copyfileobj(src,dst,1024*1024)
    dst.flush()
    os.fsync(dst.fileno())
    src.seek(0)

def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def free_check(parent, data, size):
    sp=os.fstatvfs(parent);free_parent=sp.f_bavail*sp.f_frsize
    free_data=shutil.disk_usage(data).free
    if os.fstat(parent).st_dev==os.stat(data).st_dev:
        if min(free_parent,free_data)<2*size+1024*1024:raise SafetyError("insufficient_space")
    elif free_parent<size+1024*1024 or free_data<size+1024*1024:raise SafetyError("insufficient_space")

def proposed_fields(old,new):
    fields={k:v for k,v in new.items() if not k.startswith("_") and v!=old.get(k)}
    if new.get("_replace_cover") and new.get("_cover_id"):fields["has_cover"]=True
    return fields

def field_result(old,new,params,written,remaining=None):
    differences=proposed_fields(old,new)
    requested=set(params.get("fields") or differences)
    remaining=differences if remaining is None else remaining
    return {"written_fields":len(written),"skipped_fields":len((requested & set(differences))-set(written)),
            "remaining_fields":len(remaining)}

class Operations:
    def __init__(self,db,cfg,providers):
        self.db=db;self.cfg=cfg;self.providers=providers;self.covers=None
        self.snapshots=cfg.data/"undo";self.snapshots.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.snapshots.is_symlink():raise SafetyError("unsafe_snapshot_dir")
        with self.db.connect() as c:
            initialize_rebase(c)
            c.execute("""CREATE TABLE IF NOT EXISTS tag_undo_temps(
                operation_id TEXT PRIMARY KEY REFERENCES journal(id), path TEXT NOT NULL, name TEXT NOT NULL,
                device INTEGER NOT NULL, inode INTEGER NOT NULL, parent_device INTEGER NOT NULL, parent_inode INTEGER NOT NULL)""")

    def _remove_owned_undo_temp(self, row):
        # Only an exact recorded file in its exact recorded parent is ours.
        # An absent file means replace/cleanup already completed; a changed
        # entry is an external conflict, never something to unlink blindly.
        if not __import__("re").fullmatch(r"\.spdsongtag-[a-f0-9]{32}\.tmp",row["name"]):
            raise SafetyError("undo_temp_conflict")
        with parent_fd(self.cfg.root,row["path"]) as (parent,_):
            parent_stat=os.fstat(parent)
            if (parent_stat.st_dev,parent_stat.st_ino)!=(row["parent_device"],row["parent_inode"]):
                raise SafetyError("undo_temp_conflict")
            try:fd=regular_fd(parent,row["name"],write=True)
            except FileNotFoundError:return
            try:
                st=os.fstat(fd)
                if (st.st_dev,st.st_ino)!=(row["device"],row["inode"]):
                    raise SafetyError("undo_temp_conflict")
                check_entry(parent,row["name"],st)
                os.unlink(row["name"],dir_fd=parent)
                os.fsync(parent)
            finally:os.close(fd)

    def _cleanup_undo_temp(self,op_id):
        row=self.db.one("SELECT * FROM tag_undo_temps WHERE operation_id=?",(op_id,))
        if not row:return
        self._remove_owned_undo_temp(row)
        with self.db.connect(immediate=True) as c:
            c.execute("DELETE FROM tag_undo_temps WHERE operation_id=? AND name=? AND device=? AND inode=?",
                      (op_id,row["name"],row["device"],row["inode"]))
            c.execute("UPDATE journal SET error=NULL WHERE id=? AND error='undo_temp_conflict'",(op_id,))

    def snapshot_path(self,name):
        if not isinstance(name,str) or not __import__("re").fullmatch(r"[a-f0-9]{32}\.bin",name):raise SafetyError("unsafe_snapshot")
        return self.snapshots/name

    def _ensure_parent_still_inside(self,relative,fd):
        with parent_fd(self.cfg.root,relative) as (current,_):
            a=os.fstat(current);b=os.fstat(fd)
            if (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino):raise SafetyError("changed_file")

    def _read_update(self,c,file_id,relative):
        with safe_file(self.cfg.root,relative) as f:
            before=os.fstat(f.fileno());h=digest_file(f);info=read_audio(f,path_hint=relative);after=os.fstat(f.fileno())
            if identity(before)!=identity(after):raise SafetyError("changed_file")
        c.execute("UPDATE files SET tags=?,digest=?,size=?,mtime_ns=?,device=?,inode=?,format=?,length=?,bitrate=?,scanned=?,error=NULL WHERE id=?",
                  (dumps(info["tags"]),h,after.st_size,after.st_mtime_ns,after.st_dev,after.st_ino,info["format"],info["length"],info["bitrate"],now(),file_id))
        return h

    def _finish_apply(self,operation):
        with self.db.connect(immediate=True) as c:
            previous=c.execute("SELECT * FROM files WHERE id=?",(operation["file_id"],)).fetchone()
            h=self._read_update(c,operation["file_id"],operation["path"])
            if h!=operation["after_hash"]:raise SafetyError("changed_file")
            current=c.execute("SELECT * FROM files WHERE id=?",(operation["file_id"],)).fetchone()
            refresh_applied_organization_plans(c,operation["id"],"apply",previous,current)
            c.execute("UPDATE journal SET state='applied',changed=?,error=NULL WHERE id=?",(now(),operation["id"]))
            c.execute("UPDATE proposals SET applied=1 WHERE id=?",(operation["proposal_id"],))
            # Retain unselected/protected fields as a fresh proposal against
            # the verified new file. Keep the historical proposal/journal
            # intact by retiring only its version, not its source/old/new.
            prior=c.execute("SELECT * FROM proposals WHERE id=?",(operation["proposal_id"],)).fetchone()
            file=c.execute("SELECT * FROM files WHERE id=?",(operation["file_id"],)).fetchone()
            job=c.execute("SELECT q.params FROM jobs q JOIN journal j ON j.job_id=q.id WHERE j.id=?",(operation["id"],)).fetchone()
            if prior and file and job and not loads(job["params"],{}).get("automation_run"):
                active=c.execute("SELECT version FROM albums WHERE id=?",(prior["album_id"],)).fetchone()
                new=loads(prior["new"],{})
                current=loads(file["tags"],{})
                pending=proposed_fields(current,new)
                if new.get("_replace_cover") and loads(c.execute("SELECT fields FROM journal WHERE id=?",(operation["id"],)).fetchone()[0],{}).get("has_cover"):
                    pending.pop("has_cover",None)
                if pending and active and prior["version"]==active["version"]:
                    if "has_cover" in pending and new.get("_cover_id"):
                        pending["_cover_id"]=new["_cover_id"]
                        if new.get("_replace_cover"):pending["_replace_cover"]=True
                    manual_fields=set(new.get("_manual_fields", [k for k in new if not k.startswith("_") and k!="has_cover"] if prior["source"]=="manual" else []))
                    if manual_fields & set(pending):pending["_manual_fields"]=sorted(manual_fields & set(pending))
                    c.execute("UPDATE proposals SET version=? WHERE id=?",("history-"+uuid.uuid4().hex,prior["id"]))
                    c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",
                              (prior["album_id"],file["id"],active["version"],prior["source"],prior["score"],file["tags"],dumps(pending),file["digest"],file["mtime_ns"],file["size"]))
            record=c.execute("""SELECT j.id,j.job_id,j.file_id,j.path,j.fields,p.old,p.album_id,p.source,
                     json_extract(q.params,'$.automation_run') AS run_id
                     FROM journal j LEFT JOIN proposals p ON p.id=j.proposal_id JOIN jobs q ON q.id=j.job_id
                     WHERE j.id=?""",(operation["id"],)).fetchone()
            if record:
                before=loads(record["old"],{})
                changes=[{"field":key,"before":before.get(key),"after":value} for key,value in loads(record["fields"],{}).items()]
                record_event(self.db,c=c,category="tags",action="apply",state="applied",source=record["source"],
                             detail="verified_write",operation_id=record["id"],job_id=record["job_id"],run_id=record["run_id"],
                             album_id=record["album_id"],file_id=record["file_id"],path=record["path"],changes=changes)
            c.execute("""UPDATE albums SET state=CASE WHEN NOT EXISTS(SELECT 1 FROM proposals p WHERE p.album_id=albums.id AND p.version=albums.version AND p.applied=0) THEN 'applied' ELSE 'partial' END,updated=?
                         WHERE id=(SELECT album_id FROM proposals WHERE id=?)""",(now(),operation["proposal_id"]))

    def apply(self,job_id,proposal_id,params):
        require_write_root(self.cfg)
        if not params.get("confirmed"):raise SafetyError("confirmation_required")
        existing=self.db.one("SELECT * FROM journal WHERE proposal_id=? AND state IN ('prepared','replacing','applied','undoing','undone')",(proposal_id,))
        if existing:
            if existing["state"] in ("applied","undone"):
                if existing["state"]=="undone":raise SafetyError("stale_proposal")
                prior=self.db.one("SELECT old,new FROM proposals WHERE id=?",(proposal_id,))
                current=self.db.one("SELECT tags FROM files WHERE id=?",(existing["file_id"],))
                if not prior or not current:raise SafetyError("stale_proposal")
                old=loads(prior["old"],{});new=loads(prior["new"],{})
                return field_result(old,new,params,loads(existing["fields"],{}),proposed_fields(loads(current["tags"],{}),new))
            raise SafetyError("operation_in_progress")
        proposal=self.db.one("""SELECT p.*, f.path,f.device,f.inode,f.missing,f.digest AS current_digest,f.size AS current_size,f.mtime_ns AS current_mtime,
                 f.tags AS current_tags,a.version AS active_version,a.deferred AS album_deferred FROM proposals p JOIN files f ON f.id=p.file_id JOIN albums a ON a.id=p.album_id WHERE p.id=?""",(proposal_id,))
        if not proposal:raise SafetyError("stale_proposal")
        if proposal["applied"] or proposal["album_deferred"]:raise SafetyError("stale_proposal")
        if proposal["missing"] or proposal["version"]!=proposal["active_version"] or proposal["digest"]!=proposal["current_digest"] or proposal["mtime_ns"]!=proposal["current_mtime"] or proposal["size"]!=proposal["current_size"]:
            raise SafetyError("stale_proposal")
        old=loads(proposal["old"],{});new=loads(proposal["new"],{})
        requested=set(params.get("fields") or new)
        # Only fields individually edited by the administrator can replace
        # existing values without globally arming overwrite. Never interpret
        # an automatic or bulk-confident job as explicit manual consent.
        manual_fields=set(new.get("_manual_fields", [k for k in new if not k.startswith("_") and k!="has_cover"] if proposal["source"]=="manual" else []))
        manual_fields=manual_fields if not params.get("automation_run") and not params.get("all_certain") and (params.get("album_ids") or params.get("proposal_ids")) else set()
        changes={k:v for k,v in proposed_fields(old,new).items() if k in requested and k!="has_cover" and (params.get("overwrite") or not old.get(k) or k in manual_fields)}
        cover=None
        replace_artwork=bool(new.get("_replace_cover") and new.get("_cover_id") and not params.get("automation_run") and not params.get("all_certain") and (params.get("album_ids") or params.get("proposal_ids")))
        if replace_artwork:
            row=self.covers.row(proposal["album_id"],new["_cover_id"]) if self.covers else None
            if not row or row["source"]!="manual":raise SafetyError("cover_unavailable")
        if "has_cover" in requested and new.get("has_cover") and (not old.get("has_cover") or replace_artwork) and params.get("artwork"):
            if self.covers:
                cover=self.covers.write_image(proposal["album_id"],new.get("_cover_id"))
                if not cover:raise SafetyError("cover_not_cached")
            else:
                rel=new.get("release_id") or old.get("release_id")
                cover=self.providers.cover(rel) if rel else None
        if not changes and not cover:
            if params.get('artwork') and 'has_cover' in requested and new.get('has_cover') and not old.get('has_cover'):raise SafetyError('cover_not_cached')
            return field_result(old,new,params,{})
        op_id=uuid.uuid4().hex;tempname=".spdsongtag-"+op_id+".tmp";snapshot=op_id+".bin";snap=self.snapshot_path(snapshot)
        relative=proposal["path"];recorded=False;replacing=False
        try:
            with parent_fd(self.cfg.root,relative) as (parent,name):
                require_writable_directory(parent)
                source_fd=regular_fd(parent,name,write=True)
                with os.fdopen(source_fd,"rb") as src:
                    st=os.fstat(src.fileno())
                    expected=(proposal["device"],proposal["inode"],proposal["size"],proposal["mtime_ns"])
                    if identity(st)!=expected or digest_file(src)!=proposal["digest"]:raise SafetyError("changed_file")
                    free_check(parent,self.snapshots,st.st_size)
                    fd=os.open(snap,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
                    with os.fdopen(fd,"wb") as saved:copy_bytes(src,saved)
                    fsync_dir(self.snapshots)
                    with self.db.connect(immediate=True) as c:
                        c.execute("""INSERT INTO journal(id,job_id,file_id,proposal_id,path,state,before_hash,snapshot,fields,created) VALUES(?,?,?,?,?,'prepared',?,?,?,?)""",
                                  (op_id,job_id,proposal["file_id"],proposal_id,relative,proposal["digest"],snapshot,dumps({**changes,**({"has_cover":"replaced" if replace_artwork else True} if cover else {})}),now()))
                    recorded=True
                    fd=os.open(tempname,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
                    with os.fdopen(fd,"r+b") as output:
                        copy_bytes(src,output)
                        output.seek(0)
                        if cover and replace_artwork:write_audio(output,changes,cover,path_hint=relative,replace_artwork=True)
                        else:write_audio(output,changes,cover,path_hint=relative)
                        output.flush();os.fsync(output.fileno());output.seek(0)
                        readback=read_audio(output,path_hint=relative)["tags"]
                        if any(readback.get(k)!=v for k,v in changes.items()) or (cover and not artwork_matches(output,cover[1],path_hint=relative)):raise SafetyError("readback_failed")
                        # Do not silently lose ownership or special metadata privileges.
                        outstat=os.fstat(output.fileno())
                        if (outstat.st_uid,outstat.st_gid)!=(st.st_uid,st.st_gid):os.fchown(output.fileno(),st.st_uid,st.st_gid)
                        os.fchmod(output.fileno(),stat.S_IMODE(st.st_mode)&0o777)
                        output.flush();os.fsync(output.fileno())
                        after=digest_file(output)
                        replacement_identity=identity(os.fstat(output.fileno()))
                    self._ensure_parent_still_inside(relative,parent)
                    check_entry(parent,name,st);src.seek(0)
                    if digest_file(src)!=proposal["digest"]:raise SafetyError("changed_file")
                    check_entry(parent,name,st)
                    with self.db.connect(immediate=True) as c:
                        c.execute("UPDATE journal SET state='replacing',after_hash=? WHERE id=?",(after,op_id))
                        journal_rebase(c,op_id,"apply",identity(st),replacement_identity)
                    replacing=True
                    os.replace(tempname,name,src_dir_fd=parent,dst_dir_fd=parent);os.fsync(parent)
                    self._finish_apply({"id":op_id,"proposal_id":proposal_id,"file_id":proposal["file_id"],"path":relative,"after_hash":after})
                    written={**changes,**({"has_cover":True} if cover else {})}
                    remaining=proposed_fields(readback,new)
                    if cover and replace_artwork:remaining.pop("has_cover",None)
                    return field_result(old,new,params,written,remaining)
        except Exception as exc:
            # When state reached replacing, preserve data for recovery instead of claiming no write.
            if not replacing:
                if recorded:
                    with self.db.connect() as c:c.execute("UPDATE journal SET state='failed',error=? WHERE id=?",(str(exc)[:160],op_id))
                else:
                    with contextlib.suppress(OSError):snap.unlink()
            raise
        finally:
            with contextlib.suppress(OSError,SafetyError):
                with parent_fd(self.cfg.root,relative) as (fd,_):os.unlink(tempname,dir_fd=fd)

    def undo(self,job_id,op_id,params):
        require_write_root(self.cfg)
        if not params.get("confirmed"):raise SafetyError("confirmation_required")
        op=self.db.one("SELECT * FROM journal WHERE id=?",(op_id,))
        if not op:raise SafetyError("operation_not_found")
        if op["state"]=="undone":return
        if op["state"]!="applied":raise SafetyError("operation_not_applied")
        if self.db.one("SELECT id FROM journal WHERE file_id=? AND created>? AND state IN ('applied','replacing','undoing')",(op["file_id"],op["created"])):
            raise SafetyError("undo_newer_operation")
        # A previous interrupted undo may have left an owned temporary.
        # Refuse a changed/foreign entry instead of replacing its proof.
        self._cleanup_undo_temp(op_id)
        snap=self.snapshot_path(op["snapshot"])
        relative=op["path"];tempname=".spdsongtag-"+uuid.uuid4().hex+".tmp"
        owned_temp=None;registered_temp=False
        try:
            with parent_fd(self.cfg.root,relative) as (parent,name):
                require_writable_directory(parent)
                fd=regular_fd(parent,name,write=True)
                with os.fdopen(fd,"rb") as current:
                    st=os.fstat(current.fileno())
                    if digest_file(current)!=op["after_hash"]:raise SafetyError("undo_conflict")
                    indexed=self.db.one("SELECT * FROM files WHERE id=?",(op["file_id"],))
                    if not indexed or indexed["path"]!=relative or indexed["digest"]!=op["after_hash"] or identity(st)!=stored_identity(indexed):
                        raise SafetyError("undo_conflict")
                    sfd=os.open(snap,os.O_RDONLY|os.O_NOFOLLOW)
                    with os.fdopen(sfd,"rb") as original:
                        if digest_file(original)!=op["before_hash"]:raise SafetyError("snapshot_corrupt")
                        fs=os.fstatvfs(parent)
                        if fs.f_bavail*fs.f_frsize<os.fstat(original.fileno()).st_size+1024*1024:raise SafetyError("insufficient_space")
                        newfd=os.open(tempname,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
                        with os.fdopen(newfd,"r+b") as dst:
                            tmpstat=os.fstat(dst.fileno());parentstat=os.fstat(parent)
                            owned_temp={"path":relative,"name":tempname,"device":tmpstat.st_dev,"inode":tmpstat.st_ino,
                                        "parent_device":parentstat.st_dev,"parent_inode":parentstat.st_ino}
                            # Persist ownership before copying. The journal
                            # remains applied until the complete verified
                            # replacement is ready; startup sweeps these rows
                            # even if a crash happened during the copy.
                            with self.db.connect(immediate=True) as c:
                                c.execute("INSERT INTO tag_undo_temps VALUES(?,?,?,?,?,?,?)",
                                          (op_id,relative,tempname,tmpstat.st_dev,tmpstat.st_ino,parentstat.st_dev,parentstat.st_ino))
                            registered_temp=True
                            copy_bytes(original,dst)
                            s=os.fstat(dst.fileno())
                            if (s.st_uid,s.st_gid)!=(st.st_uid,st.st_gid):os.fchown(dst.fileno(),st.st_uid,st.st_gid)
                            os.fchmod(dst.fileno(),stat.S_IMODE(st.st_mode)&0o777);os.fsync(dst.fileno())
                            if digest_file(dst)!=op["before_hash"]:raise SafetyError("snapshot_corrupt")
                            replacement_identity=identity(os.fstat(dst.fileno()))
                    self._ensure_parent_still_inside(relative,parent);check_entry(parent,name,st)
                    if digest_file(current)!=op["after_hash"]:raise SafetyError("undo_conflict")
                    check_entry(parent,name,st)
                    with self.db.connect(immediate=True) as c:
                        c.execute("UPDATE journal SET state='undoing' WHERE id=?",(op_id,))
                        journal_rebase(c,op_id,"undo",identity(st),replacement_identity)
                    os.replace(tempname,name,src_dir_fd=parent,dst_dir_fd=parent);os.fsync(parent)
                    self._finish_undo(op,job_id)
        finally:
            with contextlib.suppress(OSError,SafetyError):
                if registered_temp:self._cleanup_undo_temp(op_id)
                elif owned_temp is not None:self._remove_owned_undo_temp(owned_temp)

    def _finish_undo(self,op,job_id=None):
        with self.db.connect(immediate=True) as c:
            previous=c.execute("SELECT * FROM files WHERE id=?",(op["file_id"],)).fetchone()
            h=self._read_update(c,op["file_id"],op["path"])
            if h!=op["before_hash"]:raise SafetyError("undo_conflict")
            current=c.execute("SELECT * FROM files WHERE id=?",(op["file_id"],)).fetchone()
            refresh_applied_organization_plans(c,op["id"],"undo",previous,current)
            c.execute("UPDATE journal SET state='undone',changed=?,error=NULL WHERE id=?",(now(),op["id"]))
            proposal=c.execute("SELECT old,album_id,source FROM proposals WHERE id=?",(op["proposal_id"],)).fetchone()
            if job_id is None:
                recovered=c.execute("SELECT q.id FROM jobs q JOIN job_items i ON i.job_id=q.id WHERE q.kind='undo' AND i.target=? ORDER BY q.id DESC LIMIT 1",(op["id"],)).fetchone()
                if recovered:job_id=recovered["id"]
            before=loads(proposal["old"],{}) if proposal else {}
            changes=[{"field":key,"before":value,"after":before.get(key)} for key,value in loads(op["fields"],{}).items()]
            record_event(self.db,c=c,category="tags",action="undo",state="undone",source=proposal["source"] if proposal else None,
                         detail="verified_undo",operation_id=op["id"],job_id=job_id,album_id=proposal["album_id"] if proposal else None,
                         file_id=op["file_id"],path=op["path"],changes=changes)
            # Previous preview is stale. Require a fresh match before applying again.
            c.execute("UPDATE albums SET state='pending',version=NULL,updated=? WHERE id=(SELECT album_id FROM proposals WHERE id=?)",(now(),op["proposal_id"]))

    def recover(self):
        for op in self.db.all("SELECT * FROM journal WHERE state IN ('prepared','replacing','undoing') ORDER BY created"):
            try:
                with safe_file(self.cfg.root,op["path"]) as f:h=digest_file(f)
                if op["state"]=="undoing":
                    if h==op["before_hash"]:self._finish_undo(op)
                    elif h==op["after_hash"]:
                        with self.db.connect() as c:c.execute("UPDATE journal SET state='applied' WHERE id=?",(op["id"],))
                    else:raise SafetyError("undo_conflict")
                elif h==op["after_hash"] and op["after_hash"]:
                    self._finish_apply(op)
                elif h==op["before_hash"]:
                    with self.db.connect() as c:c.execute("UPDATE journal SET state='failed',error='interrupted_before_replace' WHERE id=?",(op["id"],))
                else:raise SafetyError("operation_conflict")
            except Exception:
                with self.db.connect() as c:c.execute("UPDATE journal SET state='conflict',error='recovery_conflict' WHERE id=?",(op["id"],))
            finally:
                # The deterministic apply name is not the undo name. Legacy
                # undo temp names had no durable ownership and must not be
                # guessed or scanned/deleted on restart.
                if op["state"]!="undoing":
                    with contextlib.suppress(OSError,SafetyError):
                        with parent_fd(self.cfg.root,op["path"]) as (fd,_):os.unlink(".spdsongtag-"+op["id"]+".tmp",dir_fd=fd)
        # Reconcile app-owned undo temps independently of journal state. This
        # includes crashes while copying (applied) or after the final commit
        # (undone). Mismatched entries remain protected for operator review.
        for temp in self.db.all("SELECT operation_id FROM tag_undo_temps"):
            op_id=temp["operation_id"]
            try:self._cleanup_undo_temp(op_id)
            except (OSError,SafetyError):
                with self.db.connect(immediate=True) as c:
                    op=c.execute("SELECT id,path,job_id,file_id,error FROM journal WHERE id=?",(op_id,)).fetchone()
                    if op and op["error"]!="undo_temp_conflict":
                        c.execute("UPDATE journal SET error='undo_temp_conflict' WHERE id=?",(op_id,))
                        record_event(self.db,c=c,category="tags",action="recovery",state="conflict",detail="undo_temp_conflict",
                                     operation_id=op_id,job_id=op["job_id"],file_id=op["file_id"],path=op["path"])

