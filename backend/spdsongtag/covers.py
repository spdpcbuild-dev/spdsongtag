"""Artwork-only, bounded, authenticated cover discovery and local cache."""
import hashlib
import html
import io
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import PurePosixPath
from urllib.parse import urlparse, urljoin
from base64 import b64decode
import httpx
import mutagen
from mutagen.flac import Picture, FLAC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from PIL import Image, UnidentifiedImageError
from .db import dumps, loads, now
from .filesystem import safe_file, directory_fd, SafetyError
from .providers import is_id, ProviderError, ProviderDeferred, ProviderCooldown
from .events import record_event, event_context

SOURCES=("embedded","local","caa","caa_group","fanart","commons")
DEFAULT={"sources":list(SOURCES),"enabled":["embedded","local","caa"],"min_size":300,
         "cache_mb":256,"missing_only":True,"embed_default":False}
EXACT={"embedded","local","caa"}
MAX_IMAGE=10*1024*1024
MAX_PIXELS=25_000_000
ID=re.compile(r"[a-f0-9]{64}")
SIDECAR=re.compile(r"(front|cover|folder|album(?:[ _-]?art)?|albumart|artwork)\.(jpg|jpeg|png)", re.I)
LOCAL={"embedded","local"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS cover_candidates(
 id TEXT PRIMARY KEY, album_id INTEGER NOT NULL, release_key TEXT NOT NULL, source TEXT NOT NULL,
 label TEXT NOT NULL, credit TEXT NOT NULL, mime TEXT NOT NULL, width INTEGER NOT NULL,
 height INTEGER NOT NULL, size INTEGER NOT NULL, touched REAL NOT NULL, chosen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cover_album ON cover_candidates(album_id,release_key,source);
CREATE TABLE IF NOT EXISTS cover_attempts(
 album_id INTEGER NOT NULL, release_key TEXT NOT NULL, source TEXT NOT NULL,
 expires REAL NOT NULL, PRIMARY KEY(album_id,release_key,source)
);
"""

def image_info(data,minimum):
    if not data or len(data)>MAX_IMAGE:return None
    try:
        with Image.open(io.BytesIO(data)) as im:
            w,h=im.size
            if im.format not in ("JPEG","PNG") or min(w,h)<minimum or w*h>MAX_PIXELS:return None
            mime="image/jpeg" if im.format=="JPEG" else "image/png"
            im.verify()
            return mime,w,h
    except (OSError,ValueError,Image.DecompressionBombError,UnidentifiedImageError):return None

def plain(value):
    return html.unescape(re.sub(r"<[^>]*>","",str(value or "")))[:350]

class CoverManager:
    def __init__(self,db,cfg,providers,client=None):
        self.db=db;self.cfg=cfg;self.providers=providers
        self.http=client or getattr(providers,"http",None) or httpx.Client(timeout=12,headers={"User-Agent":cfg.user_agent})
        self.own_http=client is None and not hasattr(providers,"http")
        self.folder=cfg.data/"cover-cache";self.folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.folder.is_symlink():raise SafetyError("unsafe_cover_cache")
        self.lock=threading.RLock();self.cooldown=ProviderCooldown(db);self.thumbnails=OrderedDict();self.thumbnail_lock=threading.Lock()
        with db.connect() as c:
            c.executescript(SCHEMA)
            if not c.execute("SELECT 1 FROM settings WHERE key='cover_attempt_truthful_v2'").fetchone():
                # Old versions cached failed requests as empty attempts. They
                # cannot be distinguished from actual misses; keep real cached
                # images but make old ambiguous negative attempts eligible again.
                c.execute("""DELETE FROM cover_attempts WHERE NOT EXISTS(SELECT 1 FROM cover_candidates r
                           WHERE r.album_id=cover_attempts.album_id AND r.release_key=cover_attempts.release_key AND r.source=cover_attempts.source)""")
                c.execute("INSERT INTO settings VALUES('cover_attempt_truthful_v2','true')")

    def close(self):
        if self.own_http:self.http.close()

    def settings(self):
        return {**DEFAULT,**(self.db.setting("cover_settings",{}) or {})}

    def public_settings(self):
        return {**self.settings(),"fanart_project_configured":bool(self.db.setting("cover_fanart_project")),
                "fanart_personal_configured":bool(self.db.setting("cover_fanart_personal")),"cache":self.stats()}

    def save(self,values):
        settings={k:values[k] for k in DEFAULT}
        if set(settings["sources"])!=set(SOURCES) or len(settings["sources"])!=len(SOURCES):
            raise SafetyError("invalid_cover_settings")
        if not set(settings["enabled"])<=set(SOURCES) or len(settings["enabled"])!=len(set(settings["enabled"])):
            raise SafetyError("invalid_cover_settings")
        with self.lock:
            self.db.set_setting("cover_settings",settings)
            for name in ("project","personal"):
                value=values.get("fanart_"+name+"_key")
                if value is not None:self.db.set_setting("cover_fanart_"+name,value.strip())
            with self.db.connect() as c:c.execute("DELETE FROM cover_attempts")
            self.trim(settings["cache_mb"]*1024*1024)
        return self.public_settings()

    def stats(self):
        return self.db.one("SELECT COUNT(*) AS images,COALESCE(SUM(size),0) AS bytes,COALESCE(SUM(chosen),0) AS selected FROM cover_candidates")

    def remove(self,row,c):
        if ID.fullmatch(row["id"]):(self.folder/(row["id"]+".img")).unlink(missing_ok=True)
        c.execute("DELETE FROM cover_attempts WHERE (album_id,release_key,source) IN (SELECT album_id,release_key,source FROM cover_candidates WHERE id=?)",(row["id"],))
        c.execute("DELETE FROM cover_candidates WHERE id=?",(row["id"],))

    def trim(self,limit):
        with self.db.connect(immediate=True) as c:
            size=c.execute("SELECT COALESCE(SUM(size),0) FROM cover_candidates").fetchone()[0]
            if size>limit:
                for row in c.execute("SELECT id,size FROM cover_candidates WHERE chosen=0 ORDER BY touched").fetchall():
                    self.remove(row,c);size-=row["size"]
                    if size<=limit:break
            return size<=limit

    def clear(self):
        # Never invalidate a selected image which may be referenced by a pending proposal.
        with self.lock,self.db.connect(immediate=True) as c:
            for row in c.execute("SELECT id FROM cover_candidates WHERE chosen=0").fetchall():self.remove(row,c)
            c.execute("DELETE FROM cover_attempts")
        return self.stats()

    def album(self,album_id):
        a=self.db.one("SELECT * FROM albums WHERE id=?",(album_id,))
        if not a:raise SafetyError("album_not_found")
        a["release_key"]=a["selected"] if is_id(a["selected"]) else ""
        a["release"]=next((r for r in loads(a["candidates"],[]) if r.get("id")==a["release_key"]),{})
        return a

    def row(self,album_id,candidate_id):
        if not ID.fullmatch(candidate_id):return None
        a=self.album(album_id)
        return self.db.one("SELECT * FROM cover_candidates WHERE id=? AND album_id=? AND release_key=?",
                           (candidate_id,album_id,a["release_key"]))

    def image(self,row):
        if not row or not ID.fullmatch(row["id"]):return None
        try:
            fd=os.open(self.folder/(row["id"]+".img"),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,"rb") as f:data=f.read(MAX_IMAGE+1)
            if len(data)!=row["size"] or not image_info(data,1):return None
            return row["mime"],data
        except OSError:return None

    def put(self,a,source,data,label,credit,settings):
        info=image_info(data,settings["min_size"])
        if not info:return None
        mime,w,h=info
        ident=hashlib.sha256(dumps([a["id"],a["release_key"],source]).encode()+data).hexdigest()
        row=self.db.one("SELECT * FROM cover_candidates WHERE id=?",(ident,))
        if row and self.image(row):return row
        if not self.trim(settings["cache_mb"]*1024*1024-len(data)):return None
        tmp=self.folder/(ident+"."+os.urandom(8).hex()+".tmp")
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,"wb") as f:f.write(data)
            os.replace(tmp,self.folder/(ident+".img"))
        finally:tmp.unlink(missing_ok=True)
        with self.db.connect() as c:
            c.execute("""INSERT OR REPLACE INTO cover_candidates(id,album_id,release_key,source,label,credit,mime,width,height,size,touched,chosen)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,COALESCE((SELECT chosen FROM cover_candidates WHERE id=?),0))""",
                (ident,a["id"],a["release_key"],source,plain(label),plain(credit),mime,w,h,len(data),now(),ident))
        return self.db.one("SELECT * FROM cover_candidates WHERE id=?",(ident,))

    def get_bytes(self,url,hosts,service,*,headers=None,params=None,max_bytes=MAX_IMAGE):
        # Fixed HTTPS host allowlist; never forward API secrets on redirects.
        action="lookup" if (headers or {}).get("Accept")=="application/json" else "download"
        for _ in range(5):
            p=urlparse(url);host=p.hostname or ""
            if p.scheme not in ("http","https") or p.username or p.password or p.port not in (None,80,443) or not any(host==x or host.endswith("."+x) for x in hosts):
                record_event(self.db,category="artwork",action=action,state="failed",source=service,detail="cover_invalid_url")
                raise ProviderError("cover_invalid_url")
            if p.scheme=="http":url="https://"+url.split("://",1)[1]
            # Persist cooldown/pacing through process restarts and share the
            # MusicBrainz-linked provider state with all other request paths.
            started=time.monotonic();status=None
            def audit(state,detail,retry_after=None):
                record_event(self.db,category="artwork",action=action,state=state,source=service,detail=detail,
                             http_status=status,duration_ms=(time.monotonic()-started)*1000,retry_after=retry_after)
            try:
                self.cooldown.reserve(service,1.1)
                with self.http.stream("GET",url,params=params,headers={"Accept":"*/*",**(headers or {})},follow_redirects=False) as r:
                    status=r.status_code
                    if r.is_redirect:
                        audit("redirected","provider_redirect")
                        location=r.headers.get("Location")
                        if not location:raise ProviderError("cover_invalid_url")
                        url=urljoin(url,location);params=None;headers=None;continue
                    if status==404:
                        self.cooldown.clear_cooldown(service)
                        audit("no_match","provider_not_found");return None
                    if status==429 or 500<=status<=599:
                        reason="provider_rate_limited" if status==429 else "provider_http_"+str(status)
                        self.cooldown.defer(service,reason,r.headers.get("Retry-After"))
                    if status in (401,403):raise ProviderError("cover_auth_failed")
                    if status!=200:raise ProviderError("provider_http_"+str(status))
                    out=bytearray()
                    for chunk in r.iter_bytes():
                        out.extend(chunk)
                        if len(out)>max_bytes:raise ProviderError("provider_response_too_large")
                    self.cooldown.clear_cooldown(service)
                    audit("success","provider_response_received")
                    return bytes(out)
            except ProviderDeferred as e:
                audit("deferred",e.reason,max(0,e.retry_at-now()))
                raise
            except httpx.HTTPError:
                try:self.cooldown.defer(service,"provider_unavailable")
                except ProviderDeferred as e:
                    audit("deferred",e.reason,max(0,e.retry_at-now()))
                    raise
            except ProviderError as e:
                audit("failed",str(e));raise
        raise ProviderError("cover_invalid_url")

    def json(self,url,hosts,service,**kw):
        kw["headers"]={"Accept":"application/json",**(kw.get("headers") or {})}
        raw=self.get_bytes(url,hosts,service,max_bytes=3*1024*1024,**kw)
        if raw is None:return {}
        try:
            data=loads(raw)
            if isinstance(data,dict):return data
        except (ValueError,TypeError):pass
        raise ProviderError("provider_invalid_response")

    def fanart_headers(self):
        project=self.db.setting("cover_fanart_project")
        personal=self.db.setting("cover_fanart_personal")
        if not (project or personal):raise ProviderError("cover_key_required")
        return {**({"api-key":project} if project else {}),**({"client-key":personal} if personal else {})}

    def embedded(self,a):
        rows=self.db.all("""SELECT path FROM files WHERE group_key=? AND missing=0 AND error IS NULL
            ORDER BY COALESCE(json_extract(tags,'$.has_cover'),0) DESC,path LIMIT 6""",(a["group_key"],))
        for row in rows:
            try:
                with safe_file(self.cfg.root,row["path"]) as f:
                    audio=mutagen.File(f)
                    if audio is None:continue
                    t=audio.tags or {}
                    if isinstance(audio,MP3):pics=[x.data for x in t.getall("APIC") if x.type==3] if hasattr(t,"getall") else []
                    elif isinstance(audio,MP4):pics=t.get("covr",[])
                    elif isinstance(audio,FLAC):pics=[x.data for x in audio.pictures if x.type==3]
                    else:pics=[pic.data for raw in t.get("metadata_block_picture",[])[:4] if len(raw)<MAX_IMAGE*2 for pic in [Picture(b64decode(raw))] if pic.type==3]
                    for pic in pics[:2]:
                        yield bytes(pic),"Embedded front cover","Local audio"
            except (OSError,ValueError,TypeError,mutagen.MutagenError,SafetyError):continue

    def local(self,a):
        # Album root (including multi-disc groups) plus member folders;
        # never take a generic cover from a folder shared by unrelated groups.
        folders=[a["folder"]]
        folders.extend(row["folder"] for row in self.db.all(
            "SELECT DISTINCT folder FROM files WHERE group_key=? AND missing=0 AND error IS NULL ORDER BY folder LIMIT 8",
            (a["group_key"],)))
        for rel in dict.fromkeys(folders):
            if rel in ("","."):
                condition="1=1"; params=()
            else:
                condition="(folder=? OR (folder>=? AND folder<?))"
                params=(rel,rel+"/",rel+"0")
            if self.db.one("SELECT COUNT(DISTINCT group_key) AS n FROM files WHERE "+condition+
                           " AND missing=0 AND error IS NULL",params)["n"]!=1:continue
            try:
                with directory_fd(self.cfg.root,rel) as fd:
                    priority={"front":0,"cover":1,"folder":2}
                    names=sorted((n for n in os.listdir(fd) if SIDECAR.fullmatch(n)),
                                 key=lambda n:(priority.get(PurePosixPath(n).stem.lower(),3),n.casefold(),n))[:6]
                for name in names:
                    try:
                        with safe_file(self.cfg.root,(rel+"/" if rel not in ("",".") else "")+name) as f:
                            yield f.read(MAX_IMAGE+1),name,"Local folder"
                    except (OSError,SafetyError):continue
            except (OSError,SafetyError):continue

    def rank(self,a,row,settings):
        """Artwork identity evidence is distinct from image resolution and track score."""
        row=dict(row)
        source=row["source"]
        release=a["release"]
        reasons=release.get("reasons") or {}
        # An artwork source identifies a release, a release group, or just a local file.
        evidence=["existing_embedded" if source=="embedded" else "existing_folder" if source=="local" else
                  "exact_release_front" if source=="caa" else "release_group_only" if source in ("caa_group","fanart") else "linked_artwork"]
        score={"embedded":80,"local":74,"caa":82,"caa_group":51,"fanart":47,"commons":32,"manual":100}[source]
        if source=="local" and PurePosixPath(row["label"]).stem.lower() in ("front","cover","folder"):
            evidence.append("named_front");score+=3
        if source=="embedded":evidence.append("embedded_front")
        identity=(is_id(a["release_key"]) and release.get("id")==a["release_key"] and not release.get("id_conflict")
                  and release.get("complete") and release.get("coverage",0)>=1 and
                  reasons.get("album_similarity",0)>=75 and reasons.get("artist_similarity",0)>=75)
        # Match metadata may corroborate identity; size alone never establishes it.
        if identity:
            score+=5;evidence.extend(["album_identity","artist_identity"])
        if release.get("strong_edition") and identity:
            score+=3;evidence.append("edition_evidence")
        if min(row["width"],row["height"])>=1000:
            score+=3;evidence.append("high_resolution")
        elif min(row["width"],row["height"])>=500:
            score+=1;evidence.append("standard_resolution")
        if source not in LOCAL and source not in ("caa","manual"):score=min(score,74)
        if source=="caa" and not identity:
            score=min(score,74);evidence.append("edition_needs_review")
        # A local front is displayable, but without proof of exact edition it is not
        # safe to propagate automatically to other files. Competing local art is reviewed.
        auto_safe=bool(identity and (source=="caa" or (source in LOCAL and release.get("strong_edition")))
                       and min(row["width"],row["height"])>=settings["min_size"])
        row.update(score=min(100,score),evidence=evidence,auto_safe=auto_safe)
        return row

    def ranked(self,a,rows,settings):
        order={name:i for i,name in enumerate(settings["sources"])}
        return sorted((self.rank(a,row,settings) for row in rows),
                      key=lambda row:(row["source"] not in LOCAL,-row["score"],order.get(row["source"],99),row["id"]))

    def remote(self,a,source,settings):
        rel=a["release_key"];group=a["release"].get("release_group_id");artist=a["release"].get("albumartist_id")
        if source in ("caa","caa_group"):
            ident=rel if source=="caa" else group
            if not is_id(ident):return
            endpoint="release" if source=="caa" else "release-group"
            thumb="front-500" if settings["min_size"]<=500 else "front-1200"
            url=f"https://coverartarchive.org/{endpoint}/{ident}/"
            data=self.get_bytes(url+thumb,("coverartarchive.org","archive.org"),"caa")
            if data is None or not image_info(data,settings["min_size"]):
                data=self.get_bytes(url+"front",("coverartarchive.org","archive.org"),"caa")
            if data:yield data,"Cover Art Archive", "Release front cover" if source=="caa" else "Release group — verify edition"
        elif source=="fanart":
            if not is_id(group) or not is_id(artist):return
            d=self.json("https://webservice.fanart.tv/v3.2/music/"+artist,("fanart.tv",),"fanart",headers=self.fanart_headers())
            albums=d.get("albums",[])
            if isinstance(albums,dict):albums=[{**v,"release_group_id":k} for k,v in albums.items() if isinstance(v,dict)]
            for album in albums:
                if album.get("release_group_id")!=group:continue
                for pic in album.get("albumcover",[])[:4]:
                    url=pic.get("url","")
                    if url:
                        data=self.get_bytes(url,("fanart.tv",),"fanart")
                        if data:yield data,"Fanart.tv", "Release group — verify edition"
        elif source=="commons":
            if not is_id(group):return
            # Only a MusicBrainz-linked Wikidata entity, never a fuzzy image search.
            d=self.providers.mb("release-group/"+group,inc="url-rels") or {}
            ids=[]
            for reln in d.get("relations",[]):
                u=(reln.get("url") or {}).get("resource","")
                match=re.fullmatch(r"https?://(?:www\.)?wikidata\.org/wiki/(Q[0-9]+)",u)
                if match:ids.append(match[1])
            for qid in ids[:2]:
                d=self.json("https://www.wikidata.org/w/api.php",("wikidata.org",),"commons",params={"action":"wbgetentities","ids":qid,"props":"claims","format":"json"})
                claims=d.get("entities",{}).get(qid,{}).get("claims",{}).get("P18",[])
                for claim in claims[:2]:
                    name=claim.get("mainsnak",{}).get("datavalue",{}).get("value")
                    if not isinstance(name,str):continue
                    d=self.json("https://commons.wikimedia.org/w/api.php",("wikimedia.org",),"commons",params={"action":"query","titles":"File:"+name,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":1200,"format":"json"})
                    for page in d.get("query",{}).get("pages",{}).values():
                        for inf in page.get("imageinfo",[])[:1]:
                            ext=inf.get("extmetadata",{});lic=plain(ext.get("LicenseShortName",{}).get("value"))
                            if not re.match(r"^(CC BY(?:-SA)?\b|CC0\b|Public domain\b)",lic,re.I) or "NC" in lic or "ND" in lic:continue
                            url=inf.get("thumburl") or inf.get("url")
                            if not url:continue
                            data=self.get_bytes(url,("wikimedia.org",),"commons")
                            if data:yield data,"Wikimedia Commons — verify artwork", plain(ext.get("Artist",{}).get("value"))+" | "+lic+" | "+str(inf.get("descriptionurl",""))

    def collect(self,a,source,settings,refresh=False):
        cached=self.db.all("SELECT * FROM cover_candidates WHERE album_id=? AND release_key=? AND source=? ORDER BY touched DESC",
                           (a["id"],a["release_key"],source))
        cached=[r for r in cached if min(r["width"],r["height"])>=settings["min_size"] and (self.folder/(r["id"]+".img")).is_file()]
        attempt=self.db.one("SELECT expires FROM cover_attempts WHERE album_id=? AND release_key=? AND source=?",(a["id"],a["release_key"],source))
        if source not in LOCAL and not refresh and (cached or (attempt and attempt["expires"]>now())):
            record_event(self.db,category="artwork",action="search",state="cache_hit",source=source,album_id=a["id"],
                         detail="cached_artwork" if cached else "cached_no_match")
            return cached
        if source not in LOCAL:
            release=a["release"]
            usable=(is_id(a["release_key"]) if source=="caa" else is_id(release.get("release_group_id")))
            if source=="fanart":usable=usable and is_id(release.get("albumartist_id"))
            if not usable:
                record_event(self.db,category="artwork",action="search",state="skipped",source=source,album_id=a["id"],detail="cover_release_unavailable")
                return cached
        found=[];failure=None
        try:
            stream=self.embedded(a) if source=="embedded" else self.local(a) if source=="local" else self.remote(a,source,settings)
            for data,label,credit in stream:
                row=self.put(a,source,data,label,credit,settings)
                if row and row["id"] not in [r["id"] for r in found]:found.append(row)
                if len(found)>=4:break
        except ProviderDeferred:
            # A request cooldown is temporary, not evidence that there is no cover.
            # Let the caller defer the work rather than storing a negative attempt.
            raise
        except (ProviderError,httpx.HTTPError,OSError,ValueError,KeyError,TypeError) as e:
            failure=str(e) if isinstance(e,ProviderError) else "provider_unavailable"
        if failure:
            record_event(self.db,category="artwork",action="search",state="failed",source=source,album_id=a["id"],detail=failure)
            # Do not record a provider failure as an absent artwork match.
            if not found and not cached:raise ProviderError(failure)
        else:
            with self.db.connect() as c:
                c.execute("INSERT OR REPLACE INTO cover_attempts VALUES(?,?,?,?)",(a["id"],a["release_key"],source,now()+(900 if not found else 86400)))
            record_event(self.db,category="artwork",action="search",state="success" if found else "no_match",source=source,
                         album_id=a["id"],detail="artwork_candidate_cached" if found else "artwork_not_found")
        return found if source in LOCAL else found or cached

    def candidates(self,album_id,refresh=False):
        # A manual lookup also supplies album correlation for provider events;
        # automated lookup keeps the enclosing job/run context intact.
        token=event_context.set({**event_context.get(),"album_id":album_id})
        try:
            with self.lock:
                a=self.album(album_id);settings=self.settings();rows=self.db.all("SELECT * FROM cover_candidates WHERE album_id=? AND release_key=? AND source='manual'",(album_id,a["release_key"]));errors={};deferred=[]
                for source in settings["sources"]:
                    if source not in settings["enabled"]:continue
                    try:rows.extend(self.collect(a,source,settings,refresh))
                    except ProviderDeferred as e:
                        errors[source]=e.reason
                        deferred.append({"service":e.service,"reason":e.reason,"retry_at":e.retry_at})
                    except ProviderError as e:errors[source]=str(e)
                selected=self.db.one("SELECT id FROM cover_candidates WHERE album_id=? AND release_key=? AND chosen=1 ORDER BY touched DESC LIMIT 1",(album_id,a["release_key"]))
                ranked=self.ranked(a,rows,settings)
                selected_id=selected["id"] if selected and any(r["id"]==selected["id"] for r in ranked) else None
                return {"items":ranked,"errors":errors,"deferred":deferred,"selected_id":selected_id,"best_id":selected_id or (ranked[0]["id"] if ranked else None)}
        finally:event_context.reset(token)

    def display(self,album_id,thumbnail=False):
        result=self._display(album_id)
        if not result or not thumbnail:return result
        # Memory-only bounded thumbnail cache; no database/cache directory writes
        # on GET. Content hash naturally invalidates changed artwork.
        key=hashlib.sha256(result[1]).hexdigest()
        with self.thumbnail_lock:
            if key in self.thumbnails:
                self.thumbnails.move_to_end(key);return self.thumbnails[key]
            try:
                with Image.open(io.BytesIO(result[1])) as art:
                    art.thumbnail((200,200),Image.Resampling.LANCZOS)
                    buf=io.BytesIO()
                    art.convert("RGB").save(buf,format="JPEG",quality=82,optimize=True)
                preview=("image/jpeg",buf.getvalue())
            except (OSError,ValueError,Image.DecompressionBombError):return None
            self.thumbnails[key]=preview
            while len(self.thumbnails)>128:self.thumbnails.popitem(last=False)
            return preview

    def _display(self,album_id):
        return self._display_with_info(album_id)[0]

    def display_info(self,album_id):
        # Detail-only: actual current artwork provenance, no external requests/writes.
        return self._display_with_info(album_id)[1]

    def _display_with_info(self,album_id):
        # GET never contacts a provider or writes cache/database/music.
        a=self.album(album_id);settings=self.settings()
        def info(row):
            ranked=self.rank(a,row,settings)
            return {"kind":"existing" if row["source"] in LOCAL else "suggested",
                    "source":row["source"],"score":ranked["score"],"evidence":ranked["evidence"],
                    "width":row["width"],"height":row["height"],"id":row["id"]}
        for source in ("embedded","local"):
            if source not in settings["enabled"]:continue
            try:
                for data,label,credit in (self.embedded(a) if source=="embedded" else self.local(a)):
                    dimensions=image_info(data,1)
                    if dimensions:
                        return (dimensions[0],data),{"kind":"existing","source":source,"width":dimensions[1],"height":dimensions[2]}
            except (OSError,ValueError,TypeError,SafetyError):continue
        chosen=self.db.one("SELECT * FROM cover_candidates WHERE album_id=? AND release_key=? AND chosen=1 ORDER BY touched DESC LIMIT 1",(album_id,a["release_key"]))
        if chosen and chosen["source"] in (*settings["enabled"],"manual"):
            img=self.image(chosen)
            if img:return img,info(chosen)
        rows=self.ranked(a,self.db.all("SELECT * FROM cover_candidates WHERE album_id=? AND release_key=?",
                                      (album_id,a["release_key"])),settings)
        for row in rows:
            if row["source"] not in settings["enabled"] or row["source"] in LOCAL or row["score"]<75:continue
            img=self.image(row)
            if img:return img,info(row)
        return None,{"kind":"unavailable"}

    def list_metadata(self,items):
        # One bounded SQL read for the page; no reading hundreds of full artwork files.
        ids=[int(item["id"]) for item in items]
        if not ids:return {}
        ph=",".join("?" for _ in ids)
        settings=self.settings()
        enabled=set(settings["enabled"])|{"manual"}
        rows=self.db.all("SELECT a.id AS album_id, EXISTS(SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0 AND f.error IS NULL AND json_extract(f.tags,'$.has_cover')=1) AS embedded FROM albums a WHERE a.id IN ("+ph+")",ids)
        summaries={row["album_id"]:{"kind":"existing","source":"embedded"} for row in rows if row["embedded"] and "embedded" in enabled}
        candidates=self.db.all("SELECT c.* FROM cover_candidates c JOIN albums a ON a.id=c.album_id WHERE c.album_id IN ("+ph+") AND c.release_key=COALESCE(a.selected,'') AND c.chosen=1 ORDER BY c.touched DESC",ids)
        seen=set()
        for row in candidates:
            aid=row["album_id"]
            if aid in seen or aid in summaries or row["source"] not in enabled or row["source"] in LOCAL or not (self.folder/(row["id"]+".img")).is_file():continue
            seen.add(aid)
            summaries[aid]={"kind":"existing" if row["source"] in LOCAL else "suggested","source":row["source"],
                            "width":row["width"],"height":row["height"],"id":row["id"]}
        # Unknown means there may be an unindexed local cover: the thumbnail endpoint reads it.
        return summaries

    def automatic_candidate(self,album_id,threshold=75,*,refresh=False,ranked_result=None):
        """Find a safe exact-release candidate for missing artwork; do not write tags."""
        if not isinstance(threshold,(int,float)) or not 0<=threshold<=100:raise SafetyError("invalid_cover_settings")
        with self.lock:
            a=self.album(album_id)
            if not a["release_key"] or self.db.one("SELECT id FROM cover_candidates WHERE album_id=? AND release_key=? AND chosen=1",
                                                    (album_id,a["release_key"])):
                return None
            missing=self.db.one("SELECT COUNT(*) AS n FROM files WHERE group_key=? AND missing=0 AND error IS NULL "
                                "AND COALESCE(json_extract(tags,'$.has_cover'),0)=0",(a["group_key"],))["n"]
            if not missing:return None
            result=ranked_result if ranked_result is not None else self.candidates(album_id,refresh)
            # If present local artwork conflicts, no automatic propagation.
            local=[r for r in result["items"] if r["source"] in LOCAL]
            if local:
                # A local image can be propagated only when the exact edition is
                # corroborated, and all existing local candidates agree. Differently
                # encoded versions conservatively count as divergent.
                content={hashlib.sha256(img[1]).hexdigest() for r in local if (img:=self.image(r))}
                if len(content)!=1:return None
            eligible=[r for r in (local or result["items"]) if r["auto_safe"] and r["score"]>=threshold]
            if local and eligible:return eligible[0]
            if not eligible:
                if result.get("deferred"):
                    wait=max(result["deferred"],key=lambda item:item["retry_at"])
                    raise ProviderDeferred(wait["service"],wait["retry_at"],wait["reason"])
                return None
            if len(eligible)>1 and eligible[0]["score"]-eligible[1]["score"]<10:return None
            return eligible[0]

    def write_image(self,album_id,ident=None):
        # Apply never performs a new remote lookup. A manual selection is pinned to proposal version.
        settings=self.settings();a=self.album(album_id)
        if ident:
            row=self.row(album_id,ident)
            if not row or not row["chosen"] or row["source"] not in (*settings["enabled"],"manual"):return None
            return self.image(row)
        # Only stored exact-release front can be an implicit proposal. Local and group
        # images are visible but require explicit selection before applying.
        rows=self.ranked(a,self.db.all("SELECT * FROM cover_candidates WHERE album_id=? AND release_key=? AND source='caa'",
                                      (album_id,a["release_key"])),settings)
        for row in rows:
            if row["source"] not in settings["enabled"] or not row["auto_safe"]:continue
            img=self.image(row)
            if img:return img
        return None

    def upload(self,album_id,data,replace=False):
        with self.lock:
            a=self.album(album_id)
            row=self.put(a,"manual",data,"Manual upload","Owner supplied",self.settings())
            if not row:raise SafetyError("cover_unavailable")
            return self.choose(album_id,row["id"],replace_manual=replace)

    def choose(self,album_id,ident,*,expected_version=None,expected_selected=None,automatic=False,replace_manual=False):
        import uuid
        with self.lock:
            a=self.album(album_id);row=self.row(album_id,ident)
            if not row or row["source"] not in (*self.settings()["enabled"],"manual") or not self.image(row):raise SafetyError("cover_unavailable")
            if replace_manual and (automatic or row["source"]!="manual"):raise SafetyError("cover_unavailable")
            if automatic and not self.rank(a,row,self.settings())["auto_safe"]:raise SafetyError("cover_needs_review")
            # Atomically create a new proposal version; preserve valid outstanding tag proposals.
            with self.db.connect(immediate=True) as c:
                current=c.execute("SELECT * FROM albums WHERE id=?",(album_id,)).fetchone()
                if not current or current["version"]!=a["version"] or current["selected"]!=a["selected"]:raise SafetyError("stale_proposal")
                if automatic:
                    if current["version"]!=expected_version or current["selected"]!=expected_selected:
                        raise SafetyError("stale_proposal")
                    if c.execute("SELECT id FROM cover_candidates WHERE album_id=? AND release_key=? AND chosen=1",
                                 (album_id,a["release_key"])).fetchone():raise SafetyError("stale_proposal")
                prev={x["file_id"]:dict(x) for x in c.execute("SELECT * FROM proposals WHERE album_id=? AND version=? AND applied=0",(album_id,a["version"]))}
                version=uuid.uuid4().hex;count=0;missing_count=0
                for f in c.execute("SELECT * FROM files WHERE group_key=? AND missing=0 AND error IS NULL",(a["group_key"],)).fetchall():
                    old=loads(f["tags"],{});p=prev.get(f["id"])
                    if p and p["digest"]!=f["digest"]:raise SafetyError("stale_proposal")
                    new=loads(p["new"],{}) if p else {}
                    new.pop("_cover_id",None);new.pop("_replace_cover",None)
                    if not old.get("has_cover") or replace_manual:
                        new["has_cover"]=True;new["_cover_id"]=ident;missing_count+=1
                        if old.get("has_cover") and replace_manual:new["_replace_cover"]=True
                    else:new.pop("has_cover",None)
                    if not new:continue
                    c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",(album_id,f["id"],version,p["source"] if p else "Cover",p["score"] if p else 100,dumps(old),dumps(new),f["digest"],f["mtime_ns"],f["size"]))
                    count+=1
                c.execute("UPDATE cover_candidates SET chosen=1 WHERE id=?",(ident,))
                # Keep previously chosen candidates pinned for already queued proposals; newest chosen displays first.
                c.execute("UPDATE cover_candidates SET touched=? WHERE id=?",(now(),ident))
                if count:c.execute("UPDATE albums SET version=?,state='selected',updated=? WHERE id=?",(version,now(),album_id))
                record_event(self.db,c=c,category="artwork",action="select",state="success",source=row["source"],album_id=album_id,
                             detail="artwork_selected_automatically" if automatic else "artwork_selected_manually")
            return {"planned":missing_count,"version":version if count else a["version"]}

    def report(self,page,limit,sort="artist",direction="asc"):
        base=""" FROM albums a JOIN files f ON f.group_key=a.group_key WHERE f.missing=0 AND f.error IS NULL
            GROUP BY a.id HAVING SUM(COALESCE(json_extract(f.tags,'$.has_cover'),0)=0)>0"""
        total=self.db.one("SELECT COUNT(*) AS n FROM (SELECT a.id"+base+")")["n"]
        column={"artist":"a.artist COLLATE NOCASE","title":"a.title COLLATE NOCASE","files":"files",
                "missing":"missing","cached":"cached","id":"a.id"}.get(sort)
        if not column or direction not in ("asc","desc"):raise SafetyError("invalid_cover_settings")
        items=self.db.all("""SELECT a.id,a.artist,a.title,COUNT(*) AS files,
                    SUM(COALESCE(json_extract(f.tags,'$.has_cover'),0)=0) AS missing,
                    (SELECT COUNT(*) FROM cover_candidates cc WHERE cc.album_id=a.id AND cc.release_key=COALESCE(a.selected,'')) AS cached"""
                    +base+" ORDER BY "+column+" "+direction.upper()+",a.id LIMIT ? OFFSET ?",(limit,(page-1)*limit))
        return {"items":items,"total":total,"page":page,"limit":limit}

    def test(self,source):
        with self.lock:
            try:
                if source in ("embedded","local"):
                    with directory_fd(self.cfg.root):pass
                elif source in ("caa","caa_group"):
                    self.json("https://coverartarchive.org/release/76df3287-6cda-33eb-8e9a-044b5e15ffdd/",("coverartarchive.org","archive.org"),"caa")
                elif source=="fanart":
                    self.json("https://webservice.fanart.tv/v3.2/music/f4a31f0a-51dd-4fa7-986d-3095c40c5ed9",("fanart.tv",),"fanart",headers=self.fanart_headers())
                elif source=="commons":
                    self.json("https://commons.wikimedia.org/w/api.php",("wikimedia.org",),"commons",params={"action":"query","meta":"siteinfo","siprop":"general","format":"json"})
                else:raise ProviderError("invalid_cover_settings")
                return {"ok":True,"status":"cover_connection_ok"}
            except (ProviderError,httpx.HTTPError,OSError,SafetyError,ValueError,TypeError) as e:
                return {"ok":False,"status":str(e) if isinstance(e,ProviderError) else "provider_unavailable"}
