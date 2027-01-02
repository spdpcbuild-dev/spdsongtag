import contextlib
import datetime
import re
import csv
import io
import json
import os
import time
from pathlib import Path
from typing import Literal
from fastapi import FastAPI,HTTPException,Request,Response,Depends,Query
from fastapi.responses import FileResponse,JSONResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from .config import Config
from .capabilities import write_status, require_write_root
from .db import DB,loads,dumps,now
from .events import CATEGORIES, code, event_changes, record_event, retention_days, prune
from .auth import Auth
from .covers import CoverManager, SOURCES
from .filesystem import SafetyError,scope_prefix,directory_fd
from .providers import Providers,is_id
from .jobs import Worker,new_job,create_match_job,summarize,TERMINAL,request_cancel,save_proposals
from .matching import candidate_changes
from .job_display import describe_target
from .tags import BASE_FIELDS
from . import __version__

def order_by(sort, direction, allowed, default, default_direction='asc', tie='id'):
    # Never interpolate a client-provided SQL identifier.
    if sort not in allowed: raise HTTPException(400,'invalid_sort')
    column = allowed[sort]
    order = direction or (default_direction if sort == default else 'asc')
    return f'{column} {order.upper()}, {tie} ASC'

def target_order(kind,target):
    # Both parameters are internal SQL expressions, never request text.
    # JobTarget renders album title first, then path; use that same primary label.
    return f"""COALESCE(CASE
      WHEN {kind}='scan' THEN CASE WHEN {target} LIKE '!directory:%' THEN substr({target},12) ELSE {target} END
      WHEN {kind} IN ('match','auto_cover','auto_organize') THEN (SELECT COALESCE(NULLIF(a.title,''),a.folder) FROM albums a WHERE a.id={target})
      WHEN {kind}='apply' THEN (SELECT COALESCE(NULLIF(a.title,''),f.path) FROM proposals p JOIN albums a ON a.id=p.album_id JOIN files f ON f.id=p.file_id WHERE p.id={target})
      WHEN {kind}='undo' THEN (SELECT COALESCE(NULLIF(a.title,''),f.path,jr.path) FROM journal jr LEFT JOIN files f ON f.id=jr.file_id LEFT JOIN albums a ON a.group_key=f.group_key WHERE jr.id={target})
      WHEN {kind} IN ('organize','organize_undo') THEN (SELECT COALESCE(NULLIF(a.title,''),a.folder) FROM organization_plans o JOIN albums a ON a.id=o.album_id WHERE o.id={target})
      END,{target},'') COLLATE NOCASE"""

def paginated(db, select, count, args, order, page, limit):
    items=db.all(select+' ORDER BY '+order+' LIMIT ? OFFSET ?',(*args,limit,(page-1)*limit))
    return {'items':items,'total':db.one(count,args)['n'],'page':page,'limit':limit}

def actual_changes(row):
    fields=loads(row.pop('fields',None),{}) or {}
    old=loads(row.pop('old',None),{}) or {}
    explicit=loads(row.pop('changes_json',None),None)
    if explicit is None:
        changes=[{'field':key,'before':old.get(key),'after':value} for key,value in fields.items()]
        if row.get('action')=='undo':
            changes=[{'field':c['field'],'before':c['after'],'after':c['before']} for c in changes]
    else:changes=explicit
    row['changes']=event_changes(row.get('category'),changes)
    row['fields']={c['field']:c['after'] for c in row['changes']} if row.get('category')=='tags' else {}
    # Never expose legacy raw exceptions (they can contain local paths or URLs).
    row['error']=code(row.get('error'),'processing_error') if row.get('error') else None
    row['detail']=code(row.get('detail')) or row['error']
    row['verified_write']=bool(row.get('verified_write'))
    row['undo_available']=bool(row.get('undo_available'))
    return row

def csv_safe(value):
    if value is None:return ''
    if isinstance(value,(dict,list,bool)):value=json.dumps(value,ensure_ascii=False)
    value=str(value)
    return chr(39)+value if value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value


def review_candidate(album, candidates):
    """An unconfirmed recommendation is read-only until explicit acceptance."""
    if album["state"]!="review" or album["deferred"]:return None
    best=max(candidates,key=lambda x:x["score"],default=None)
    return best if best and best.get("mapping") else None

def review_summary(candidate,updated):
    if not candidate:return None
    return {**{k:candidate.get(k) for k in ("id","title","artist","date","country","format","score","complete","mapped","count")},"updated":updated}

class Login(BaseModel):
    username: str=Field(max_length=64)
    password: str=Field(max_length=256)
class Scan(BaseModel):
    scope: str=Field(default="",max_length=4096)
    match_after: bool=True
    excluded: list[str]=Field(default_factory=list,max_length=100)
class Match(BaseModel):
    scope: str=""
    album_ids: list[int]=Field(default_factory=list,max_length=1000)
    force: bool=False
class Choose(BaseModel):
    release_id: str=Field(max_length=40)
class Manual(BaseModel):
    file_id: int
    changes: dict[str,str]=Field(max_length=30)
class ManualAlbum(BaseModel):
    changes: dict[str,str]=Field(min_length=1,max_length=30)
class DeferAlbum(BaseModel):
    deferred: bool
class Apply(BaseModel):
    confirmed: bool
    album_ids: list[int]=Field(default_factory=list,max_length=1000)
    proposal_ids: list[int]=Field(default_factory=list,max_length=5000)
    all_certain: bool=False
    fields: list[str]=Field(default_factory=list,max_length=30)
    overwrite: bool=False
    artwork: bool=False
    review_next: bool=False
class ReviewSelection(BaseModel):
    album_id: int
    release_id: str=Field(max_length=40)
    updated: float
    file_ids: list[int]|None=Field(default=None,min_length=1,max_length=351)
class ReviewApply(BaseModel):
    confirmed: bool
    albums: list[ReviewSelection]=Field(min_length=1,max_length=200)
    fields: list[str]=Field(min_length=1,max_length=30)
    overwrite: bool=False
class Undo(BaseModel):
    confirmed: bool
    operation_ids: list[str]=Field(min_length=1,max_length=5000)
class Settings(BaseModel):
    acoustid_key: str|None=Field(default=None,max_length=120)
class CoverSettings(BaseModel):
    sources: list[str]=Field(max_length=6)
    enabled: list[str]=Field(max_length=6)
    min_size: int=Field(ge=64,le=2000)
    cache_mb: int=Field(ge=16,le=2048)
    missing_only: bool
    embed_default: bool
    fanart_project_key: str|None=Field(default=None,max_length=200)
    fanart_personal_key: str|None=Field(default=None,max_length=200)
class HistorySettings(BaseModel):
    retention_days: int=Field(ge=7,le=365)

class CoverChoose(BaseModel):
    candidate_id: str=Field(min_length=64,max_length=64)
class CoverSearch(BaseModel):
    refresh: bool=False
class CoverTest(BaseModel):
    source: str=Field(max_length=32)

def create_app(cfg=None,*,provider_factory=None,start_worker=True,static_dir=None):
    cfg=cfg or Config.from_env()
    # Restrict data directory to local configuration; never put writes inside the music tree.
    cfg.data.mkdir(parents=True,exist_ok=True)
    if cfg.data.is_symlink() or cfg.root.is_symlink():raise RuntimeError("symlink root/data prohibited")
    if cfg.data.resolve()==cfg.root.resolve() or cfg.data.resolve().is_relative_to(cfg.root.resolve()):raise RuntimeError("data must be outside music root")
    os.chmod(cfg.data,0o700)
    db=DB(cfg.data/"spdsongtag.sqlite3");os.chmod(db.path,0o600)
    providers=provider_factory(db,cfg) if provider_factory else Providers(db,cfg)
    auth=Auth(db,cfg);worker=Worker(db,cfg,providers)
    covers=CoverManager(db,cfg,providers);worker.operations.covers=covers
    from .notification_delivery import NotificationDelivery
    delivery=NotificationDelivery(db)
    @contextlib.asynccontextmanager
    async def lifespan(app):
        if start_worker:worker.start()
        try:
            if start_worker:delivery.start()
            yield
        finally:
            if start_worker:
                try:delivery.stop()
                finally:worker.stop()
            covers.close()
            providers.close()
    app=FastAPI(title="SPDsongtag",version=__version__,docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.state.db=db;app.state.worker=worker;app.state.providers=providers
    app.state.cfg=cfg;app.state.covers=covers
    @app.middleware("http")
    async def headers(request,call_next):
        host=request.headers.get("host","").lower()
        if not cfg.host_allowed(host):
            return JSONResponse({"detail":"host_not_allowed"},status_code=400)
        origin=request.headers.get("origin")
        if request.method not in ("GET","HEAD","OPTIONS") and origin is not None and not cfg.origin_allowed(origin,host):
            return JSONResponse({"detail":"origin_not_allowed"},status_code=403)
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
        if request.url.path.startswith("/api"):response.headers["Cache-Control"]="no-store"
        return response
    @app.exception_handler(SafetyError)
    async def unsafe_handler(request,exc):
        return JSONResponse({"detail":str(exc)},status_code=409)
    def logged(request:Request):
        return auth.session(request)
    def mutate(request:Request):
        return auth.session(request,csrf=True)

    @app.get("/health")
    def health(response:Response):
        try:db.one("SELECT 1")
        except Exception:response.status_code=503;return {"ok":False}
        age=max(0,now()-worker.heartbeat)
        # Allow lengthy bounded artwork/metadata calls and large single-file reads, but surface a stuck worker.
        alive=not start_worker or bool(worker.thread and worker.thread.is_alive() and age<600 and not worker.fault)
        if not alive:response.status_code=503
        return {"ok":alive,"version":__version__,"worker_age_seconds":round(age,1),"worker_fault":worker.fault}

    @app.get("/api/session")
    def session(request:Request):
        s=auth.session(request,required=False)
        return {"authenticated":bool(s),"setup_required":not bool(db.setting("password_hash")),"csrf":s["csrf"] if s else None,
                "version":__version__}
    @app.post("/api/setup")
    def setup(body:Login,request:Request,response:Response):
        # JSON-only, same-origin when called by a browser; no setup token or default password.
        if db.setting("password_hash"):raise HTTPException(409,"setup_complete")
        auth.throttle(request.client.host if request.client else "local")
        return auth.setup(body.username,body.password,response)

    @app.post("/api/login")
    def login(body:Login,request:Request,response:Response):
        auth.throttle(request.client.host if request.client else "local")
        return auth.login(body.username,body.password,response)
    @app.post("/api/logout",dependencies=[Depends(mutate)])
    def logout(request:Request,response:Response):
        auth.logout(request,response);return {"ok":True}

    @app.get("/api/dashboard",dependencies=[Depends(logged)])
    def dashboard():
        files=db.one("SELECT COUNT(*) AS files,COALESCE(SUM(size),0) AS bytes,COUNT(DISTINCT format) AS formats FROM files WHERE missing=0 AND error IS NULL")
        stats=db.one("""SELECT COUNT(*) AS albums,COUNT(DISTINCT artist) AS artists,
          COALESCE(SUM(state IN ('matched','selected','applied','partial')),0) AS matched,
          COALESCE(SUM(state='review' AND deferred=0),0) AS review,
          COALESCE(SUM(state='error'),0) AS errors,
          COALESCE(SUM(state IN ('pending','unmatched')),0) AS pending
          FROM albums a WHERE EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL)""")
        jobs=[summarize(db,r) for r in db.all("SELECT * FROM jobs ORDER BY id DESC LIMIT 10")]
        recent=db.all("""SELECT a.id,a.title,a.artist,a.state,a.deferred,a.score,a.selected,
         (SELECT COUNT(*) FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) AS files,
         (SELECT group_concat(DISTINCT format) FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) AS formats
         FROM albums a WHERE EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) ORDER BY a.updated DESC LIMIT 7""")
        metadata=covers.list_metadata(recent)
        for item in recent:item["cover"]=metadata.get(item["id"])
        return {**files,**stats,"job_errors":db.one("SELECT COUNT(*) AS n FROM job_items WHERE state='failed'")["n"],"jobs":jobs,"recent":recent,
                **write_status(cfg),"music_available":cfg.root.is_dir(),"musicbrainz":True,"acoustid_configured":bool(db.setting("acoustid_key")),"cover_embed_default":covers.settings()["embed_default"]}

    @app.get("/api/albums",dependencies=[Depends(logged)])
    def albums(q:str=Query("",max_length=250),state:str="",page:int=Query(1,ge=1,le=100000),limit:int=Query(25,ge=1,le=200),
               sort:str="recent",direction:Literal["asc","desc"]|None=None):
        where=["EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL)"];args=[]
        if q:where.append("(instr(search_casefold(a.title),search_casefold(?))>0 OR instr(search_casefold(a.artist),search_casefold(?))>0 OR instr(search_casefold(a.folder),search_casefold(?))>0)");args.extend([q]*3)
        if state=="deferred":where.append("a.deferred=1")
        elif state=="matched_all":where.append("a.deferred=0 AND a.state IN ('matched','selected','applied','partial')")
        elif state:where.append("a.deferred=0 AND a.state=?");args.append(state)
        order=order_by(sort if sort!="artwork" else "recent",direction,{"recent":"a.updated","title":"a.title COLLATE NOCASE","artist":"a.artist COLLATE NOCASE","score":"a.score","state":"CASE WHEN a.deferred=1 THEN 'deferred' ELSE a.state END","folder":"a.folder COLLATE NOCASE","files":"files","formats":"formats COLLATE NOCASE"},"recent","desc","a.id")
        w=" AND ".join(where)
        select_sql="""SELECT a.id,a.title,a.artist,a.folder,a.state,a.deferred,a.score,a.selected,a.updated,CASE WHEN a.state='review' AND a.deferred=0 THEN a.candidates ELSE NULL END AS review_candidates,
             (SELECT COUNT(*) FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) AS files,
             (SELECT group_concat(DISTINCT format) FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) AS formats
             FROM albums a WHERE """+w
        if sort=="artwork":
            # Use the same indexed summary as the rendered list, not just the current page.
            # Unindexed artwork remains unknown and is not fetched from the network.
            ids=db.all("SELECT a.id FROM albums a WHERE "+w,args)
            ranked=[]
            for offset in range(0,len(ids),200):
                chunk=ids[offset:offset+200]
                indexed=covers.list_metadata(chunk)
                ranked.extend((row["id"],{"existing":2,"suggested":1}.get(indexed.get(row["id"],{}).get("kind"),0)) for row in chunk)
            ranked.sort(key=lambda item:((-1 if direction=="desc" else 1)*item[1],item[0]))
            page_ids=[item[0] for item in ranked[(page-1)*limit:page*limit]]
            rows=db.all(select_sql+" AND a.id IN ("+",".join("?" for _ in page_ids)+")",(*args,*page_ids)) if page_ids else []
            by_id={row["id"]:row for row in rows}
            result={"items":[by_id[i] for i in page_ids if i in by_id],"total":len(ids),"page":page,"limit":limit}
        else:
            result=paginated(db,select_sql,"SELECT COUNT(*) AS n FROM albums a WHERE "+w,args,order,page,limit)
        metadata=covers.list_metadata(result["items"])
        for item in result["items"]:
            item["cover"]=metadata.get(item["id"])
            item["review_best"]=review_summary(review_candidate(item,loads(item.pop("review_candidates"),[]) or []),item["updated"])
        return result

    @app.get("/api/library",dependencies=[Depends(logged)])
    def library(kind:Literal["folders","artists","tracks"]="tracks",q:str=Query("",max_length=250),page:int=Query(1,ge=1,le=100000),
                limit:int=Query(25,ge=1,le=200),sort:str|None=None,direction:Literal["asc","desc"]|None=None):
        if kind=="tracks":
            order=order_by(sort or "path",direction,{"path":"f.path COLLATE NOCASE","title":"json_extract(f.tags,'$.title') COLLATE NOCASE",
                "artist":"json_extract(f.tags,'$.artist') COLLATE NOCASE","album":"json_extract(f.tags,'$.album') COLLATE NOCASE",
                "track":"CAST(json_extract(f.tags,'$.track') AS INTEGER)","format":"f.format","length":"f.length","bitrate":"f.bitrate","size":"f.size"},"path","asc","f.id")
            where=" FROM files f JOIN albums a ON a.group_key=f.group_key WHERE f.missing=0 AND f.error IS NULL AND (instr(search_casefold(f.path),search_casefold(?))>0 OR instr(search_casefold(f.tags),search_casefold(?))>0)"
            args=(q,q)
            result=paginated(db,"SELECT f.id,f.path,f.tags,f.format,f.length,f.bitrate,f.size,a.id AS album_id"+where,"SELECT COUNT(*) AS n"+where,args,order,page,limit)
            for r in result["items"]:r["tags"]=loads(r["tags"],{})
            return result
        field="a.folder" if kind=="folders" else "a.artist"
        base=f" FROM albums a WHERE instr(search_casefold({field}),search_casefold(?))>0 AND EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL) GROUP BY {field}"
        order=order_by(sort or "name",direction,{"name":"name COLLATE NOCASE","albums":"albums"},"name","asc","name")
        return paginated(db,f"SELECT {field} AS name,COUNT(*) AS albums"+base,"SELECT COUNT(*) AS n FROM (SELECT 1"+base+")",(q,),order,page,limit)

    @app.get("/api/albums/{album_id}",dependencies=[Depends(logged)])
    def album(album_id:int):
        a=db.one("SELECT * FROM albums WHERE id=?",(album_id,))
        if not a:raise HTTPException(404,"album_not_found")
        files=db.all("SELECT id,path,tags,hint,format,length,bitrate,size,error FROM files WHERE group_key=? AND missing=0 ORDER BY path LIMIT 351",(a["group_key"],))
        for f in files:f["tags"]=loads(f["tags"],{});f["hint"]=loads(f["hint"],{})
        props=db.all("SELECT id,file_id,source,score,old,new,applied FROM proposals WHERE album_id=? AND version=? ORDER BY file_id",(album_id,a["version"]))
        for p in props:p["old"]=loads(p["old"],{});p["new"]=loads(p["new"],{})
        candidates=loads(a.pop("candidates"),[])
        selected=next((x for x in candidates if x["id"]==a["selected"]),None)
        best=review_candidate(a,candidates)
        if best and not props:
            by_id={f["id"]:f for f in files if not f["error"]}
            props=[{"id":-f["id"],"file_id":f["id"],"source":"MusicBrainz","score":best["score"],"old":f["tags"],
                    "new":candidate_changes(best,m),"applied":0}
                   for m in best["mapping"] if (f:=by_id.get(m["file_id"]))]
        else:best=None
        for c in candidates:c.pop("mapping",None);c.pop("signature",None)
        return {**a,"files":files,"proposals":props,"candidates":candidates,"selected_release":selected,"review_best":review_summary(best,a["updated"]),"cover":covers.display_info(album_id)}

    @app.get("/api/albums/{album_id}/cover",dependencies=[Depends(logged)])
    def cover(album_id:int,cached_only:bool=False):
        result=covers.display(album_id,thumbnail=cached_only)
        if not result:raise HTTPException(404,"cover_unavailable")
        return Response(content=result[1],media_type=result[0],headers={"Cache-Control":"no-store"})

    @app.post("/api/albums/{album_id}/covers/search",dependencies=[Depends(mutate)])
    def cover_search(album_id:int,body:CoverSearch):
        return covers.candidates(album_id,body.refresh)

    @app.get("/api/albums/{album_id}/covers/{candidate_id}",dependencies=[Depends(logged)])
    def cover_image(album_id:int,candidate_id:str):
        result=covers.image(covers.row(album_id,candidate_id))
        if not result:raise HTTPException(404,"cover_unavailable")
        return Response(content=result[1],media_type=result[0],headers={"Cache-Control":"private,max-age=3600"})

    @app.post("/api/albums/{album_id}/covers/choose",dependencies=[Depends(mutate)])
    def cover_choose(album_id:int,body:CoverChoose):
        with worker.mutation_lock:
            return covers.choose(album_id,body.candidate_id)

    @app.post("/api/albums/{album_id}/choose",dependencies=[Depends(mutate)])
    def choose(album_id:int,body:Choose):
        return {"version":worker.choose(album_id,body.release_id)}
    def validate_manual(body):
        if not body.changes or any(k not in BASE_FIELDS or len(v)>1000 or not v.strip() for k,v in body.changes.items()):raise HTTPException(400,"invalid_tag")
        for k in ("track","tracktotal","disc","disctotal"):
            if k in body.changes and (not body.changes[k].isdigit() or not 1<=int(body.changes[k])<=65535):raise HTTPException(400,"invalid_tag")
        for k in ("date","originaldate"):
            if k not in body.changes:continue
            val=body.changes[k]
            if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?",val):raise HTTPException(400,"invalid_date")
            try:
                parts=[int(x) for x in val.split("-")]
                datetime.date(parts[0],parts[1] if len(parts)>1 else 1,parts[2] if len(parts)>2 else 1)
            except ValueError:raise HTTPException(400,"invalid_date")
    @app.post("/api/albums/{album_id}/manual",dependencies=[Depends(mutate)])
    def manual(album_id:int,body:Manual):
        validate_manual(body)
        return {"version":worker.manual(album_id,body.file_id,body.changes)}
    @app.post("/api/albums/{album_id}/manual-album",dependencies=[Depends(mutate)])
    def manual_album(album_id:int,body:ManualAlbum):
        validate_manual(body)
        if set(body.changes) & {"title","track","track_id","recording_id"}:
            raise HTTPException(400,"invalid_tag")
        return {"version":worker.manual(album_id,None,body.changes)}
    @app.post("/api/albums/{album_id}/defer",dependencies=[Depends(mutate)])
    def defer_album(album_id:int,body:DeferAlbum):
        with worker.mutation_lock,db.connect(immediate=True) as c:
            if not c.execute("SELECT id FROM albums WHERE id=?",(album_id,)).fetchone():
                raise HTTPException(404,"album_not_found")
            if c.execute("""SELECT 1 FROM job_items i JOIN jobs j ON i.job_id=j.id JOIN proposals p ON CAST(p.id AS TEXT)=i.target
                WHERE j.kind='apply' AND p.album_id=? AND i.state IN ('queued','running') AND j.state NOT IN ('completed','completed_with_errors','completed_with_skips','failed','cancelled')""",(album_id,)).fetchone():
                raise HTTPException(409,"operation_in_progress")
            c.execute("UPDATE albums SET deferred=? WHERE id=?",(int(body.deferred),album_id))
        return {"deferred":body.deferred}
    @app.get("/api/jobs/{job_id}/status",dependencies=[Depends(logged)])
    def job_status(job_id:int):
        row=db.one("SELECT * FROM jobs WHERE id=?",(job_id,))
        if not row:raise HTTPException(404,"job_not_found")
        return summarize(db,row)
    @app.post("/api/albums/{album_id}/covers/upload",dependencies=[Depends(mutate)])
    async def upload_cover(album_id:int,request:Request):
        from .covers import MAX_IMAGE
        from base64 import b64decode
        body=bytearray()
        async for part in request.stream():
            body.extend(part)
            if len(body)>MAX_IMAGE*4//3+128:raise HTTPException(413,"cover_unavailable")
        try:
            content=json.loads(body)
            data=b64decode(content["data"],validate=True)
        except (ValueError,TypeError,KeyError):raise HTTPException(400,"cover_unavailable")
        with worker.mutation_lock:
            return covers.upload(album_id,data,replace=content.get("replace") is True)


    @app.post("/api/jobs/scan",dependencies=[Depends(mutate)])
    def scan(body:Scan):
        scope=scope_prefix(body.scope)
        try:
            with directory_fd(cfg.root,scope):pass
        except OSError:raise HTTPException(400,"folder_unavailable")
        for e in body.excluded:scope_prefix(e)
        jid=new_job(db,"scan",{"scope":scope,"match_after":body.match_after,"excluded":body.excluded});worker.notify()
        return {"job_id":jid}
    @app.post("/api/jobs/match",dependencies=[Depends(mutate)])
    def match(body:Match):
        jid=create_match_job(db,scope_prefix(body.scope),body.album_ids,body.force);worker.notify();return {"job_id":jid}
    @app.post("/api/jobs/apply",dependencies=[Depends(mutate)])
    def apply(body:Apply):
        require_write_root(cfg)
        if not body.confirmed:raise HTTPException(400,"confirmation_required")
        if body.all_certain and (body.album_ids or body.proposal_ids) or not (body.all_certain or body.album_ids or body.proposal_ids):
            raise HTTPException(400,"select_scope")
        if any(k not in (*BASE_FIELDS,"has_cover") for k in body.fields):raise HTTPException(400,"invalid_tag")
        if body.review_next and (not body.proposal_ids or body.album_ids or body.all_certain):raise HTTPException(400,"select_scope")
        conditions=["p.version=a.version","p.applied=0","f.missing=0","a.deferred=0","NOT EXISTS(SELECT 1 FROM job_items i JOIN jobs j ON i.job_id=j.id WHERE j.kind='apply' AND CAST(p.id AS TEXT)=i.target AND i.state IN ('queued','running') AND j.state IN ('queued','running','paused','cancelling'))","a.state IN ('matched','selected','partial')"];args=[]
        if body.all_certain:conditions.append("a.state='matched'")
        if body.album_ids:conditions.append("a.id IN ("+",".join("?" for _ in body.album_ids)+")");args.extend(body.album_ids)
        if body.proposal_ids:conditions.append("p.id IN ("+",".join("?" for _ in body.proposal_ids)+")");args.extend(body.proposal_ids)
        with db.connect(immediate=True) as c:
            jid=new_job(db,"apply",body.model_dump(),c=c)
            c.execute("""INSERT OR IGNORE INTO job_items(job_id,target) SELECT ?,CAST(p.id AS TEXT) FROM proposals p JOIN albums a ON a.id=p.album_id JOIN files f ON f.id=p.file_id WHERE """+" AND ".join(conditions),(jid,*args))
            if not c.execute("SELECT 1 FROM job_items WHERE job_id=? LIMIT 1",(jid,)).fetchone():raise HTTPException(400,"no_changes")
            if body.review_next:
                # The UI advances as soon as this transaction commits. Accept
                # exactly the requested proposal set for a single album or roll
                # the entire job back; never silently queue only a subset.
                accepted=c.execute("""SELECT COUNT(*) AS n,COUNT(DISTINCT p.album_id) AS albums,MIN(p.album_id) AS album_id FROM job_items i
                    JOIN proposals p ON CAST(p.id AS TEXT)=i.target WHERE i.job_id=?""",(jid,)).fetchone()
                if accepted["n"]!=len(set(body.proposal_ids)):raise HTTPException(409,"stale_proposal")
                if accepted["albums"]!=1:raise HTTPException(400,"select_scope")
                active=c.execute("""SELECT 1 FROM job_items i JOIN jobs j ON j.id=i.job_id JOIN proposals p ON CAST(p.id AS TEXT)=i.target
                    WHERE j.kind='apply' AND j.id<>? AND j.state IN ('queued','running','paused','cancelling')
                    AND i.state IN ('queued','running') AND p.album_id IN (SELECT p2.album_id FROM job_items i2
                    JOIN proposals p2 ON CAST(p2.id AS TEXT)=i2.target WHERE i2.job_id=?) LIMIT 1""",(jid,jid)).fetchone()
                if active:raise HTTPException(409,"operation_in_progress")
                # Preserve the reviewed album's identity with the durable job, not
                # merely in its transient current-item field or browser state.
                album=c.execute("SELECT title,folder FROM albums WHERE id=?",(accepted["album_id"],)).fetchone()
                c.execute("UPDATE jobs SET params=json_set(params,'$.review_album_id',?,'$.review_album_title',?) WHERE id=?",
                          (accepted["album_id"],album["title"] or album["folder"],jid))
        worker.notify();return {"job_id":jid}

    @app.post("/api/jobs/review-apply",dependencies=[Depends(mutate)])
    def review_apply(body:ReviewApply):
        require_write_root(cfg)
        if not body.confirmed:raise HTTPException(400,"confirmation_required")
        if any(k not in BASE_FIELDS for k in body.fields):raise HTTPException(400,"invalid_tag")
        if len({a.album_id for a in body.albums})!=len(body.albums):raise HTTPException(400,"select_scope")
        jobs=[]
        # Review acceptance creates immutable proposals and durable jobs together.
        # No file I/O or waiting for the worker's per-file write lock here.
        with db.connect(immediate=True) as c:
            for selection in body.albums:
                a=c.execute("SELECT * FROM albums WHERE id=?",(selection.album_id,)).fetchone()
                if not a or a["updated"]!=selection.updated:raise HTTPException(409,"stale_proposal")
                best=review_candidate(a,loads(a["candidates"],[]))
                if not best or best["id"]!=selection.release_id:raise HTTPException(409,"stale_proposal")
                active=c.execute("""SELECT 1 FROM job_items i JOIN jobs j ON i.job_id=j.id JOIN proposals p ON CAST(p.id AS TEXT)=i.target
                    WHERE p.album_id=? AND j.kind='apply' AND j.state IN ('queued','running','paused','cancelling') AND i.state IN ('queued','running') LIMIT 1""",(a["id"],)).fetchone()
                if active:raise HTTPException(409,"operation_in_progress")
                files=[dict(f) for f in c.execute("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL",(a["group_key"],))]
                mapped={m["file_id"] for m in best["mapping"]}
                valid=mapped & {f["id"] for f in files}
                targets=set(selection.file_ids) if selection.file_ids is not None else mapped
                if not targets or not targets<=valid:raise HTTPException(409,"stale_proposal")
                # Tags only: never request uncached artwork during batch review.
                version=save_proposals(c,dict(a),files,{**best,"has_cover":False},"selected")
                worker.automation.protect_selection(c,a["id"])
                ids=[p["id"] for p in c.execute("SELECT id,file_id FROM proposals WHERE album_id=? AND version=?",(a["id"],version)) if p["file_id"] in targets]
                if len(ids)!=len(targets):raise HTTPException(409,"stale_proposal")
                params={"confirmed":True,"proposal_ids":ids,"fields":body.fields,"overwrite":body.overwrite,"artwork":False,
                        "review_next":True,"review_album_id":a["id"],"review_album_title":a["title"] or a["folder"]}
                jid=new_job(db,"apply",params,ids,c=c)
                jobs.append({"job_id":jid,"album_id":a["id"],"version":version})
        worker.notify()
        return {"job_id":jobs[0]["job_id"],"jobs":jobs}

    @app.post("/api/jobs/undo",dependencies=[Depends(mutate)])
    def undo(body:Undo):
        require_write_root(cfg)
        if not body.confirmed:raise HTTPException(400,"confirmation_required")
        ids=list(dict.fromkeys(body.operation_ids))
        rows=db.all("SELECT id FROM journal WHERE state='applied' AND id IN ("+",".join("?" for _ in ids)+") ORDER BY created DESC",ids)
        if len(rows)!=len(ids):raise HTTPException(409,"operation_not_applied")
        jid=new_job(db,"undo",{"confirmed":True},[r["id"] for r in rows]);worker.notify();return {"job_id":jid}
    @app.get("/api/jobs",dependencies=[Depends(logged)])
    def jobs(page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=200),sort:str="id",direction:Literal["asc","desc"]|None=None):
        allowed={k:"j."+k for k in ("id","kind","state","created","started","ended","current")}
        allowed["current"]=target_order("j.kind","j.current")
        allowed["progress"]="CASE WHEN j.phase='prepare' THEN NULL WHEN (SELECT COUNT(*) FROM job_items i WHERE i.job_id=j.id)>0 THEN ROUND(100.0*(SELECT COUNT(*) FROM job_items i WHERE i.job_id=j.id AND i.state IN ('completed','failed'))/(SELECT COUNT(*) FROM job_items i WHERE i.job_id=j.id)) ELSE CASE WHEN j.state IN ('completed','completed_with_errors','completed_with_skips','failed','cancelled') THEN 100 ELSE 0 END END"
        order=order_by(sort,direction,allowed,"id","desc","j.id")
        result=paginated(db,"SELECT j.* FROM jobs j","SELECT COUNT(*) AS n FROM jobs",(),order,page,limit)
        result["items"]=[summarize(db,r) for r in result["items"]]
        return result
    @app.get("/api/jobs/{job_id}/errors",dependencies=[Depends(logged)])
    def errors(job_id:int,page:int=Query(1,ge=1),limit:int=Query(50,ge=1,le=200),sort:str="target",direction:Literal["asc","desc"]|None=None):
        order=order_by(sort,direction,{"target":target_order("(SELECT j.kind FROM jobs j WHERE j.id=job_items.job_id)","job_items.target"),"error":"error COLLATE NOCASE","job_id":"job_id"},"target","asc","id")
        where=" FROM job_items WHERE job_id=? AND state='failed'"
        result=paginated(db,"SELECT job_id,target,error"+where,"SELECT COUNT(*) AS n"+where,(job_id,),order,page,limit)
        job=db.one("SELECT kind FROM jobs WHERE id=?",(job_id,))
        for item in result["items"]:item.update(describe_target(db,job["kind"] if job else "",item["target"]))
        return result
    @app.get("/api/errors",dependencies=[Depends(logged)])
    def all_errors(page:int=Query(1,ge=1),limit:int=Query(50,ge=1,le=200),sort:str="job_id",direction:Literal["asc","desc"]|None=None):
        order=order_by(sort,direction,{"job_id":"job_id","target":target_order("(SELECT j.kind FROM jobs j WHERE j.id=job_items.job_id)","job_items.target"),"error":"error COLLATE NOCASE"},"job_id","desc","id")
        where=" FROM job_items WHERE state='failed'"
        result=paginated(db,"SELECT job_id,target,error"+where,"SELECT COUNT(*) AS n"+where,(),order,page,limit)
        kinds={}
        for item in result["items"]:
            if item["job_id"] not in kinds:
                job=db.one("SELECT kind FROM jobs WHERE id=?",(item["job_id"],))
                kinds[item["job_id"]]=job["kind"] if job else ""
            item.update(describe_target(db,kinds[item["job_id"]],item["target"]))
        return result
    @app.post("/api/jobs/{job_id}/{action}",dependencies=[Depends(mutate)])
    def control(job_id:int,action:Literal["pause","resume","cancel","retry"]):
        with db.connect(immediate=True) as c:
            r=c.execute("SELECT state,kind,phase,params,worker_active FROM jobs WHERE id=?",(job_id,)).fetchone()
            if not r:raise HTTPException(404,"job_not_found")
            state=r["state"]
            if action=="cancel":
                if state=="cancelling":new="cancelling" # Idempotent repeated request
                else:
                    new=request_cancel(db,c,job_id)
                    if new is None:raise HTTPException(409,"invalid_job_action")
            else:
                if action=="pause" and state in ("queued","running"):new="paused"
                elif action=="resume" and state=="paused":new="queued"
                elif action=="retry" and state in ("failed","completed_with_errors","cancelled") and not r["worker_active"]:
                    if r["kind"]=="auto_organize" or loads(r["params"],{}).get("automation_run"):raise HTTPException(409,"automation_retry_requires_run")
                    c.execute("UPDATE job_items SET state='queued',error=NULL,result=NULL WHERE job_id=? AND state IN ('failed','cancelled') AND target NOT LIKE '!directory:%'",(job_id,))
                    if r["kind"]=="scan" and c.execute("SELECT 1 FROM job_items WHERE job_id=? AND target LIKE '!directory:%'",(job_id,)).fetchone():
                        c.execute("DELETE FROM job_items WHERE job_id=? AND target LIKE '!directory:%'",(job_id,))
                        c.execute("UPDATE jobs SET phase='prepare' WHERE id=?",(job_id,))
                    new="queued"
                else:raise HTTPException(409,"invalid_job_action")
                c.execute("UPDATE jobs SET state=?,ended=NULL WHERE id=?",(new,job_id))
                record_event(db,c=c,category="job",action=r["kind"],state=new,detail="manual_"+action,job_id=job_id,
                             run_id=loads(r["params"],{}).get("automation_run"))
        worker.notify();return {"state":new}
    # New structured events are combined with legacy operational data. Real
    # mutation events suppress only the matching old journal record, so a later
    # undo does not erase the earlier verified write. Old caches cannot recover
    # historic request timestamps, HTTP statuses or provider failures: do not
    # manufacture events for them.
    history_cte="""WITH history_rows AS (
        SELECT CASE WHEN e.category='tags' AND e.action='apply' AND e.operation_id IS NOT NULL THEN e.operation_id ELSE 'event-'||e.id END AS id,
          e.job_id,e.run_id,e.file_id,e.path,e.state,NULL AS fields,e.created,
          CASE WHEN e.category IN ('tags','organizer') AND e.state IN ('applied','undone') THEN e.created ELSE NULL END AS changed,
          CASE WHEN e.state IN ('failed','skipped','conflict','deferred','completed_with_errors') THEN e.detail END AS error,
          NULL AS old,COALESCE(p.source,e.source) AS source,p.score,e.album_id,a.title AS album,a.artist,
          e.category,e.action,e.detail,e.changes AS changes_json,e.duration_ms,e.http_status,e.retry_after,e.operation_id,
          CASE WHEN e.category IN ('tags','organizer') AND e.state IN ('applied','undone') THEN 1 ELSE 0 END AS verified_write,
          CASE WHEN e.category='tags' AND e.action='apply' AND j.state='applied' THEN 1 ELSE 0 END AS undo_available
        FROM audit_events e LEFT JOIN journal j ON e.category='tags' AND j.id=e.operation_id
          LEFT JOIN proposals p ON p.id=j.proposal_id LEFT JOIN albums a ON a.id=e.album_id
        UNION ALL
        SELECT j.id,j.job_id,json_extract(q.params,'$.automation_run'),j.file_id,j.path,j.state,j.fields,j.created,j.changed,j.error,
          p.old,p.source,p.score,p.album_id,a.title,a.artist,'tags',CASE WHEN j.state='undone' THEN 'undo' ELSE 'apply' END,NULL,NULL AS changes_json,
          NULL,NULL,NULL,j.id,CASE WHEN j.state IN ('applied','undone') THEN 1 ELSE 0 END,CASE WHEN j.state='applied' THEN 1 ELSE 0 END
        FROM journal j LEFT JOIN jobs q ON q.id=j.job_id LEFT JOIN proposals p ON p.id=j.proposal_id LEFT JOIN albums a ON a.id=p.album_id
        WHERE NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.category='tags' AND e.operation_id=j.id AND
             e.action=CASE WHEN j.state='undone' THEN 'undo' ELSE 'apply' END)
        UNION ALL
        SELECT 'item-'||i.id,i.job_id,json_extract(j.params,'$.automation_run'),p.file_id,COALESCE(f.path,i.target),
          CASE WHEN i.state='completed' THEN 'skipped' ELSE 'failed' END,'{}',COALESCE(j.ended,j.created),NULL,COALESCE(i.error,'no_changes'),
          p.old,p.source,p.score,p.album_id,a.title,a.artist,'tags','apply',NULL,NULL,NULL,NULL,NULL,NULL,0,0
        FROM job_items i JOIN jobs j ON j.id=i.job_id LEFT JOIN proposals p ON p.id=CAST(i.target AS INTEGER) AND CAST(p.id AS TEXT)=i.target
          LEFT JOIN albums a ON a.id=p.album_id LEFT JOIN files f ON f.id=p.file_id
        WHERE j.kind='apply' AND i.state IN ('completed','failed')
          AND NOT EXISTS(SELECT 1 FROM journal h WHERE h.job_id=i.job_id AND h.proposal_id=p.id)
        UNION ALL
        SELECT 'organize-'||o.id,NULL,NULL,NULL,json_extract(o.document,'$.folder_before'),o.state,NULL,o.created,o.updated,o.error,NULL,
          'organizer',NULL,o.album_id,a.title,a.artist,'organizer',CASE WHEN o.state='undone' THEN 'undo' ELSE 'rename' END,NULL,
          (SELECT json_group_array(json_object('field',field,'before',CASE WHEN o.state='undone' THEN after ELSE before END,
                                                         'after',CASE WHEN o.state='undone' THEN before ELSE after END)) FROM (
            SELECT 'folder' AS field,json_extract(o.document,'$.folder_before') AS before,json_extract(o.document,'$.folder_after') AS after
            UNION ALL SELECT 'file',json_extract(value,'$.before'),json_extract(value,'$.after') FROM json_each(o.document,'$.files')
          ) WHERE before<>after),NULL,NULL,NULL,o.id,CASE WHEN o.state IN ('applied','undone') THEN 1 ELSE 0 END,0
        FROM organization_plans o LEFT JOIN albums a ON a.id=o.album_id
        WHERE NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.category='organizer' AND e.operation_id=o.id AND
             e.action=CASE WHEN o.state='undone' THEN 'undo' ELSE 'rename' END)
        UNION ALL
        SELECT 'job-'||j.id,j.id,json_extract(j.params,'$.automation_run'),NULL,NULL,j.state,NULL,COALESCE(j.ended,j.started,j.created),NULL,
          j.message,NULL,NULL,NULL,NULL,NULL,NULL,'job',j.kind,NULL,NULL,NULL,NULL,NULL,NULL,0,0
        FROM jobs j WHERE NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.category='job' AND e.job_id=j.id AND
            (e.state=j.state OR (j.state='running' AND e.state IN ('started','resumed'))))
        UNION ALL
        SELECT 'run-'||r.id,NULL,r.id,NULL,NULL,'started',NULL,r.created,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,
          'automation','cycle',NULL,NULL,NULL,NULL,NULL,NULL,0,0
        FROM automation_runs r WHERE NOT EXISTS(SELECT 1 FROM audit_events e WHERE e.category='automation' AND e.run_id=r.id AND e.action='cycle' AND e.state='started')
      ) """

    def history_query(q,state,job_id,sort,direction,category,source,run_id,since,until):
        where=["1=1"];args=[]
        if q:
            where.append("("+" OR ".join(f"instr(search_casefold({column}),search_casefold(?))>0" for column in ("path","album","artist","detail","error","source","action","category","changes_json"))+")")
            args.extend([q]*9)
        if state:where.append("state=?");args.append(state)
        if job_id is not None:where.append("job_id=?");args.append(job_id)
        if category:where.append("category=?");args.append(category)
        if source:where.append("source COLLATE NOCASE=?");args.append(source)
        if run_id is not None:where.append("run_id=?");args.append(run_id)
        if since is not None:where.append("created>=?");args.append(since)
        if until is not None:where.append("created<=?");args.append(until)
        if since is not None and until is not None and since>until:raise HTTPException(400,"invalid_history_range")
        base=" FROM history_rows WHERE "+" AND ".join(where)
        order=order_by(sort,direction,{"created":"created","changed":"changed","path":"COALESCE(NULLIF(path,''),NULLIF(album,''),target) COLLATE NOCASE","state":"state","job_id":"job_id",
          "score":"score","album":"album COLLATE NOCASE","artist":"artist COLLATE NOCASE","category":"category","action":"action","source":"source COLLATE NOCASE","details":"COALESCE(changes_json,error,detail,'') COLLATE NOCASE"},"created","desc","id")
        return history_cte+"SELECT *"+base,history_cte+"SELECT COUNT(*) AS n"+base,args,order

    # Facets are advisory, shared for all history filters and much cheaper to
    # refresh once per ten seconds than for every poll (the page/count always
    # use a fresh, consistent snapshot). Publish a single immutable tuple.
    facet_cache=(0.0,(),())
    @app.get("/api/history",dependencies=[Depends(logged)])
    def history(page:int=Query(1,ge=1),limit:int=Query(25,ge=1,le=200),q:str=Query("",max_length=250),state:str=Query("",max_length=64),
                job_id:int|None=Query(None,ge=1),sort:str="created",direction:Literal["asc","desc"]|None=None,
                category:Literal["provider","artwork","tags","organizer","job","automation"]|None=None,source:str=Query("",max_length=100),
                run_id:int|None=Query(None,ge=1),since:float|None=Query(None,ge=0),until:float|None=Query(None,ge=0)):
        nonlocal facet_cache
        select,count,args,order=history_query(q,state,job_id,sort,direction,category,source,run_id,since,until)
        # An explicit read transaction makes the page and its count coherent
        # while the background worker continues to append events.
        with db.connect() as c:
            c.execute("BEGIN")
            offset=(page-1)*limit
            # The default recent timeline can cap the audit branch before its
            # album/journal joins. Top N from one union branch always suffices
            # for the global top N, using exactly the global sort including ties.
            # Filters and alternative sorts keep the full, exact query.
            page_select,page_args=select,args
            if not args and sort=="created" and direction in (None,"desc"):
                page_select=select.replace("FROM audit_events e LEFT JOIN journal",
                    "FROM (SELECT * FROM audit_events ORDER BY created DESC, "
                    "CASE WHEN category='tags' AND action='apply' AND operation_id IS NOT NULL "
                    "THEN operation_id ELSE 'event-'||id END ASC LIMIT ?) e LEFT JOIN journal",1)
                page_args=[offset+limit]
            items=[actual_changes(dict(row)) for row in c.execute(page_select+" ORDER BY "+order+" LIMIT ? OFFSET ?",(*page_args,limit,offset))]
            total=c.execute(count,args).fetchone()[0]
            cached=facet_cache
            if time.monotonic()>=cached[0]:
                facets=list(c.execute(history_cte+"SELECT DISTINCT source,state FROM history_rows LIMIT 1000"))
                cached=(time.monotonic()+10,
                        tuple(sorted({r['source'] for r in facets if r['source']})),
                        tuple(sorted({r['state'] for r in facets if r['state']})))
                facet_cache=cached
        return {"items":items,"total":total,"page":page,"limit":limit,"facets":{"categories":list(CATEGORIES),
                "sources":cached[1],"states":cached[2]},
                "latest":items[0]["created"] if items and sort in ('created','changed') and direction in (None,'desc') and page==1 else None}

    @app.get("/api/history/settings",dependencies=[Depends(logged)])
    def history_settings():
        with db.connect() as c:return {"retention_days":retention_days(c)}

    @app.post("/api/history/settings",dependencies=[Depends(mutate)])
    def history_settings_save(body:HistorySettings):
        with db.connect(immediate=True) as c:
            c.execute("INSERT INTO settings(key,value) VALUES('history_retention_days',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(body.retention_days),))
            prune(c)
        return {"retention_days":body.retention_days}

    @app.get("/api/history/export",dependencies=[Depends(logged)])
    def history_export(format:Literal["csv","json"]="csv",q:str=Query("",max_length=250),state:str=Query("",max_length=64),
                       job_id:int|None=Query(None,ge=1),sort:str="created",direction:Literal["asc","desc"]|None=None,
                       category:Literal["provider","artwork","tags","organizer","job","automation"]|None=None,source:str=Query("",max_length=100),
                       run_id:int|None=Query(None,ge=1),since:float|None=Query(None,ge=0),until:float|None=Query(None,ge=0)):
        select,_,args,order=history_query(q,state,job_id,sort,direction,category,source,run_id,since,until)
        # Read a consistent SQLite snapshot in batches; never leak undo files or secrets.
        def rows():
            with db.connect() as c:
                cursor=c.execute(select+" ORDER BY "+order,args)
                while batch:=cursor.fetchmany(200):
                    for row in batch:yield actual_changes(dict(row))
        def body():
            if format=="json":
                yield "[";first=True
                for row in rows():
                    if not first:yield ","
                    first=False;yield json.dumps(row,ensure_ascii=False)
                yield "]";return
            cols=["id","category","action","job_id","run_id","album_id","file_id","path","state","verified_write","album","artist","field","before","after","source","score","created","changed","error","detail","duration_ms","http_status","retry_after"]
            buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=cols,extrasaction="ignore")
            writer.writeheader();yield buffer.getvalue();buffer.seek(0);buffer.truncate(0)
            for row in rows():
                for change in row["changes"] or [{}]:
                    writer.writerow({k:csv_safe(({**row,**change}).get(k)) for k in cols})
                    yield buffer.getvalue();buffer.seek(0);buffer.truncate(0)
        return StreamingResponse(body(),media_type="application/json" if format=="json" else "text/csv; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="spdsongtag-history.{format}"'})
    @app.get("/api/settings",dependencies=[Depends(logged)])
    def settings():
        import shutil
        return {**write_status(cfg),"root":str(cfg.root),"available":cfg.root.is_dir(),"acoustid_configured":bool(db.setting("acoustid_key")),
                "fpcalc_available":bool(shutil.which("fpcalc")),"version":__version__}
    @app.post("/api/settings",dependencies=[Depends(mutate)])
    def save_settings(body:Settings):
        if body.acoustid_key is not None:db.set_setting("acoustid_key",body.acoustid_key.strip())
        return {"ok":True}

    @app.get("/api/covers/settings",dependencies=[Depends(logged)])
    def cover_settings():return covers.public_settings()
    @app.post("/api/covers/settings",dependencies=[Depends(mutate)])
    def cover_settings_save(body:CoverSettings):return covers.save(body.model_dump())
    @app.post("/api/covers/test",dependencies=[Depends(mutate)])
    def cover_test(body:CoverTest):return covers.test(body.source)
    @app.post("/api/covers/cache/clear",dependencies=[Depends(mutate)])
    def cover_cache_clear():return covers.clear()
    @app.get("/api/covers/report",dependencies=[Depends(logged)])
    def cover_report(page:int=Query(1,ge=1,le=100000),limit:int=Query(20,ge=1,le=200),sort:Literal["artist","title","files","missing","cached","id"]="artist",direction:Literal["asc","desc"]="asc"):
        return covers.report(page,limit,sort=sort,direction=direction)

    from .organization_routes import register_organization_routes
    from .automation_routes import register_automation
    register_organization_routes(app,db,worker,logged,mutate)
    register_automation(app,worker,logged,mutate)
    from .organizer_automation import register_organizer_automation
    register_organizer_automation(app,worker,logged,mutate)
    from .notifications import register_notifications
    register_notifications(app,db,logged,mutate,delivery=delivery)

    static=Path(static_dir or os.environ.get("SPDTAG_STATIC_DIR",str(Path(__file__).resolve().parents[2]/"frontend/dist")))
    if (static/"index.html").is_file():
        if (static/"assets").is_dir():app.mount("/assets",StaticFiles(directory=static/"assets"),name="assets")
        @app.get("/")
        def index():return FileResponse(static/"index.html",headers={"Cache-Control":"no-cache"})
        # The app uses hash routing; only expose explicitly built public assets.
        @app.get("/favicon.svg")
        def favicon():return FileResponse(static/"favicon.svg",media_type="image/svg+xml")
        if (static/"spdpc.png").is_file():
            @app.get("/spdpc.png")
            def brand_icon():return FileResponse(static/"spdpc.png",media_type="image/png")
    else:
        @app.get("/")
        def no_frontend():raise HTTPException(503,"frontend_not_built")
    return app

