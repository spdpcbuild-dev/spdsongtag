"""Metadata-only adapters. Never retrieve or expose music audio."""
from hashlib import sha256
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import json
import math
import re
import shutil
import subprocess
import threading
import time
from urllib.parse import urlparse
import httpx
from .db import dumps, loads, now
from .filesystem import safe_file
from .events import record_event

UUID = re.compile(r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$",re.I)
class ProviderError(Exception):
    pass


class ProviderDeferred(ProviderError):
    """Transient, provider-wide stop; retry this work no earlier than retry_at."""

    def __init__(self, service, retry_at, reason):
        super().__init__(reason)
        self.service = service
        self.retry_at = retry_at
        self.reason = reason


# Only fixed provider IDs are stored. No user-supplied URL, query, credential,
# request body or fingerprint is written to the cooldown settings.
SERVICES = {"mb", "ac", "caa", "fanart", "commons"}
SERVICE_NAMES = {"mb": "musicbrainz", "ac": "acoustid", "caa": "caa",
                 "fanart": "fanart", "commons": "commons"}
TRANSIENT = {429, *range(500, 600)}


def retry_delay(value, current):
    """Accept RFC Retry-After delay-seconds and HTTP-date. Never cap a valid long delay."""
    if value is None:
        return 0.0
    try:
        seconds = float(value)
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
    except (ValueError, TypeError, OverflowError):
        pass
    try:
        stamp = parsedate_to_datetime(str(value))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return max(0.0, stamp.timestamp() - current)
    except (ValueError, TypeError, OverflowError, OSError):
        return 0.0


def transient_reason(status):
    return "provider_rate_limited" if status == 429 else "provider_http_" + str(status)


class ProviderCooldown:
    """One persisted next-eligible time per service, shared by every album and worker.

    SQLite writes are short transactions; there is never a network request or sleep
    inside one. A restarted container honors the same Retry-After and failure streak.
    A healthy reply resets the streak but never clears a newer outstanding cooldown.
    """

    def __init__(self, db):
        self.db = db

    @staticmethod
    def _key(service):
        if service not in SERVICES:
            raise ValueError("invalid_provider")
        return "provider_cooldown_" + service

    def _read(self, c, service):
        row = c.execute("SELECT value FROM settings WHERE key=?", (self._key(service),)).fetchone()
        if row:
            return {**{"retry_at": 0.0, "next_request": 0.0, "failures": 0,
                        "reason": "provider_unavailable"}, **loads(row[0], {})}
        return {"retry_at": 0.0, "next_request": 0.0, "failures": 0,
                "reason": "provider_unavailable"}

    def _write(self, c, service, state):
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) "
                  "DO UPDATE SET value=excluded.value", (self._key(service), dumps(state)))

    def cooldown_until(self, service):
        with self.db.connect() as c:
            return self._read(c, service)["retry_at"]

    @staticmethod
    def _check(state, service, current):
        if state["retry_at"] > current:
            raise ProviderDeferred(service, state["retry_at"], state["reason"])

    def check_cooldown(self, service):
        with self.db.connect() as c:
            self._check(self._read(c, service), service, now())

    def defer(self, service, reason, retry_after=None):
        if reason not in ("provider_rate_limited", "provider_unavailable") and not re.fullmatch(r"provider_http_5[0-9][0-9]", reason):
            raise ValueError("invalid_provider_reason")
        with self.db.connect(immediate=True) as c:
            state = self._read(c, service)
            current = now()
            failures = min(16, state["failures"] + 1)
            base = 60 if reason == "provider_rate_limited" else 30
            # At most 15 minutes of locally chosen exponential delay; an explicit
            # server value may be arbitrarily longer and is always honored.
            delay = max(min(900, base * 2 ** (failures - 1)), retry_delay(retry_after, current))
            until = max(state["retry_at"], current + delay)
            state.update(retry_at=until, failures=failures, reason=reason)
            self._write(c, service, state)
        raise ProviderDeferred(service, until, reason)

    def clear_cooldown(self, service):
        with self.db.connect(immediate=True) as c:
            state = self._read(c, service)
            if state["retry_at"] <= now() and (state["retry_at"] or state["failures"]):
                state.update(retry_at=0.0, failures=0, reason="provider_unavailable")
                self._write(c, service, state)

    def reserve(self, service, interval):
        """Reserve a paced start slot. Short cadence waits only; long waits defer work."""
        while True:
            with self.db.connect(immediate=True) as c:
                state = self._read(c, service)
                current = now()
                self._check(state, service, current)
                delay = state["next_request"] - current
                if delay <= 0:
                    state["next_request"] = current + interval
                    self._write(c, service, state)
                    return
            # Never keep the single worker occupied on a wall-clock discontinuity.
            if delay > max(5, interval * 2):
                raise ProviderDeferred(service, state["next_request"], "provider_rate_limited")
            time.sleep(delay)


def is_resource_lookup(url, params, service):
    """Only a MusicBrainz UUID resource can legitimately be absent (HTTP 404)."""
    path=urlparse(url).path.rstrip("/").split("/")
    return (service=="mb" and "query" not in params and len(path)>=2 and
            path[-2] in {"release","recording","release-group"} and is_id(path[-1]))


def validate_payload(url, params, service, data):
    """Reject malformed catalog responses rather than caching a false no-match."""
    if not isinstance(data, dict) or not data or data.get("error"):
        raise ProviderError("provider_invalid_response")
    if service == "ac":
        if data.get("status") != "ok":
            raise ProviderError("acoustid_lookup_failed")
        results = data.get("results")
        if not isinstance(results, list) or not all(isinstance(item, dict) and
                is_id(item.get("id")) and isinstance(item.get("score"),(int,float)) and
                not isinstance(item["score"],bool) and math.isfinite(item["score"]) and
                0 <= item["score"] <= 1 and
                isinstance(item.get("recordings",[]),list) and
                all(isinstance(recording,dict) and is_id(recording.get("id"))
                    for recording in item.get("recordings",[])) for item in results):
            raise ProviderError("provider_invalid_response")
        return not results
    path = urlparse(url).path.rstrip("/").split("/")
    endpoint = path[-1]
    if "query" in params:
        field = {"release": "releases", "recording": "recordings", "release-group": "release-groups"}.get(endpoint)
        results = data.get(field) if field else None
        if not isinstance(results, list) or not all(isinstance(item, dict) and is_id(item.get("id")) for item in results):
            raise ProviderError("provider_invalid_response")
        return not results
    # Current MusicBrainz lookups are for an explicit UUID; a wrong/missing
    # identifier never establishes that requested release/recording/group.
    if (len(path) < 2 or path[-2] not in {"release", "recording", "release-group"} or
            not is_id(endpoint) or not is_id(data.get("id")) or data["id"].lower() != endpoint.lower()):
        raise ProviderError("provider_invalid_response")
    inc = str(params.get("inc", "")).split("+")
    required = []
    if path[-2] == "release" and "recordings" in inc:
        required.append("media")
    if path[-2] in {"recording", "release-group"} and "releases" in inc:
        required.append("releases")
    for key in required:
        if not isinstance(data.get(key), list) or not all(isinstance(item, dict) and
                (key != "releases" or is_id(item.get("id"))) for item in data[key]):
            raise ProviderError("provider_invalid_response")
    return False


def is_id(value):
    return isinstance(value,str) and bool(UUID.fullmatch(value))

def term(value):
    # Lucene phrase escape; quote local strings without letting them inject query syntax.
    return '"' + str(value).replace("\\","\\\\").replace('"','\\"')[:240] + '"'

class Providers:
    def __init__(self, db, cfg, client=None):
        self.db=db
        self.cfg=cfg
        self.http=client or httpx.Client(timeout=httpx.Timeout(20.0,connect=8.0),headers={"User-Agent":cfg.user_agent,"Accept":"application/json"})
        self.mb_lock=threading.Lock()
        self.ac_lock=threading.Lock()
        self.caa_lock=threading.Lock()
        self.cooldown=ProviderCooldown(db)

    def close(self):
        self.http.close()

    def check_cooldown(self, service):
        self.cooldown.check_cooldown(service)

    def cooldown_until(self, service):
        return self.cooldown.cooldown_until(service)

    def defer(self, service, reason, retry_after=None):
        self.cooldown.defer(service, reason, retry_after)

    def clear_cooldown(self, service):
        self.cooldown.clear_cooldown(service)

    def _event(self, service, action, state, started, *, detail=None, http_status=None,
               retry_after=None):
        # Never pass params: AcoustID lookups contain a client identifier and fingerprint.
        record_event(self.db, category="provider", action=action, state=state,
                     source=SERVICE_NAMES[service], detail=detail,
                     duration_ms=max(0, round((time.monotonic()-started)*1000)),
                     http_status=http_status, retry_after=retry_after)

    def _cached_json(self, key, url, params, service):
        cached=self.db.one("SELECT payload FROM http_cache WHERE key=? AND expires>?",(key,now()))
        if cached is None:
            return False,None
        try:
            data=loads(cached["payload"])
            if data is None:
                # Older versions cached search/AcoustID 404 as no-match, but
                # these are endpoint errors, not an absent catalog UUID.
                if not is_resource_lookup(url,params,service):
                    raise ProviderError("provider_http_404")
            else:
                validate_payload(url,params,service,data)
        except (ValueError,TypeError,ProviderError):
            # Older versions may have persisted malformed HTTP 200 dictionaries.
            # Remove only this exact invalid payload; never overwrite a newer valid entry.
            with self.db.connect() as c:
                c.execute("DELETE FROM http_cache WHERE key=? AND payload=?",(key,cached["payload"]))
            return False,None
        return True,data

    def _json(self, url, params, *, service="mb", ttl=604800):
        cache_key=sha256(dumps([url,params]).encode()).hexdigest()
        action="search" if "query" in params else "lookup"
        started=time.monotonic()
        hit,cached=self._cached_json(cache_key,url,params,service)
        if hit:
            self._event(service,action,"cache_hit",started)
            return cached
        lock=self.mb_lock if service=="mb" else self.ac_lock
        # The local integration endpoint may deliberately use interval=0 with mocks.
        # The public MusicBrainz service always retains the conservative >=1.1s cadence.
        host=(urlparse(url).hostname or "").lower()
        interval=(max(1.1,self.cfg.mb_interval) if host=="musicbrainz.org" or
                  host.endswith(".musicbrainz.org") else max(0,self.cfg.mb_interval)) if service=="mb" else 1.1
        with lock:
            hit,cached=self._cached_json(cache_key,url,params,service)
            if hit:
                self._event(service,action,"cache_hit",started)
                return cached
            status=None
            try:
                # A 429 or transient server/transport failure defers the whole service;
                # no immediate retries per album, no new album bypassing the cooldown.
                self.cooldown.reserve(service,interval)
                try:
                    r=self.http.get(url,params=params)
                except httpx.HTTPError:
                    self.defer(service,"provider_unavailable")
                status=r.status_code
                if status in TRANSIENT:
                    self.defer(service,transient_reason(status),r.headers.get("Retry-After"))
                if status==404 and is_resource_lookup(url,params,service):
                    self.clear_cooldown(service)
                    with self.db.connect() as c:
                        c.execute("INSERT OR REPLACE INTO http_cache VALUES(?,?,?)",(cache_key,dumps(None),now()+min(ttl,900)))
                    self._event(service,action,"success",started,detail="provider_not_found",http_status=status)
                    return None
                if status!=200:
                    raise ProviderError("provider_http_"+str(status))
                try:
                    if len(r.content)>12_000_000:raise ProviderError("provider_response_too_large")
                    data=r.json()
                    if not isinstance(data,dict):raise ValueError()
                except (ValueError,TypeError):
                    raise ProviderError("provider_invalid_response")
                # Treat confirmed empty searches differently from a catalog error.
                # A temporary error must never become a cached no-match.
                empty=validate_payload(url,params,service,data)
                self.clear_cooldown(service)
                with self.db.connect() as c:
                    c.execute("INSERT OR REPLACE INTO http_cache VALUES(?,?,?)",(cache_key,dumps(data),now()+(min(ttl,900) if empty else ttl)))
                self._event(service,action,"success",started,
                            detail="provider_no_match" if empty else None,http_status=status)
                return data
            except ProviderDeferred as exc:
                self._event(service,action,"deferred",started,detail=exc.reason,
                            http_status=status,retry_after=max(0.0,exc.retry_at-now()))
                raise
            except ProviderError as exc:
                self._event(service,action,"failed",started,detail=str(exc),http_status=status)
                raise

    def mb(self, endpoint, **params):
        return self._json(self.cfg.musicbrainz_url.rstrip("/")+"/"+endpoint,{"fmt":"json",**params})

    def release(self, release_id):
        if not is_id(release_id):return None
        release=self.mb("release/"+release_id,inc="recordings+artist-credits+release-groups+labels+genres")
        if not release:return release
        rg=release.get("release-group") or {}
        if is_id(rg.get("id")) and (not rg.get("first-release-date") or not rg.get("primary-type")):
            # Release-group date is a first-release date, not the current
            # edition date; omit rather than invent unavailable values.
            try:detail=self.mb("release-group/"+rg["id"]) or {}
            except ProviderDeferred:raise
            except ProviderError:detail={}
            if detail:
                release={**release,"release-group":{**rg,**{k:detail[k] for k in ("first-release-date","primary-type","secondary-types") if detail.get(k)}}}
        return release

    def recording(self, recording_id):
        if not is_id(recording_id):return None
        return self.mb("recording/"+recording_id,inc="releases+artist-credits")

    def search_releases(self,title,artist):
        if not title:return []
        q="release:"+term(title)
        if artist:q+=" AND artist:"+term(artist)
        return self.mb("release",query=q,limit=25) or {}

    def search_groups(self,title,artist):
        if not title:return {}
        q="releasegroup:"+term(title)
        if artist:q+=" AND artist:"+term(artist)
        return self.mb("release-group",query=q,limit=10) or {}

    def group_releases(self, group_id):
        if not is_id(group_id):return []
        data=self.mb("release-group/"+group_id,inc="releases") or {}
        return data.get("releases",[])

    def search_recordings(self,title,artist):
        if not title:return {}
        q="recording:"+term(title)
        if artist:q+=" AND artist:"+term(artist)
        return self.mb("recording",query=q,limit=10) or {}

    def fingerprint(self, relative, key):
        if not key or not shutil.which("fpcalc"):return []
        # The inherited descriptor references a validated regular file; no user-supplied path is passed.
        with safe_file(self.cfg.root,relative) as f:
            try:
                raw=subprocess.run(["fpcalc","-json","-length","120",f"/proc/self/fd/{f.fileno()}"],
                                   pass_fds=(f.fileno(),),capture_output=True,timeout=90,check=True)
                payload=json.loads(raw.stdout)
                duration=round(float(payload["duration"]))
                fingerprint=payload["fingerprint"]
            except (subprocess.SubprocessError,ValueError,KeyError,OSError) as exc:
                raise ProviderError("fingerprint_failed") from exc
        # This is lookup only. No submit and no audio upload.
        r=self._json("https://api.acoustid.org/v2/lookup",{"format":"json","client":key,"duration":duration,
            "fingerprint":fingerprint,"meta":"recordings+releasegroups+releases"},service="ac") or {}
        if r.get("status")!="ok":raise ProviderError("acoustid_lookup_failed")
        matches=[]
        for item in r.get("results",[])[:5]:
            if item.get("score",0)<.85:continue
            for rec in item.get("recordings",[])[:5]:
                if is_id(rec.get("id")):matches.append(rec)
        return matches

    def cover(self, release_id):
        """Read a small front image through CAA, cache only locally. No embedded user data."""
        if not is_id(release_id):return None
        folder=self.cfg.data/"covers"
        started=time.monotonic()
        status=None
        with self.caa_lock:
            try:
                folder.mkdir(exist_ok=True,mode=0o700)
                for ext,mime in (("jpg","image/jpeg"),("png","image/png")):
                    path=folder/(release_id+"."+ext)
                    if path.is_file() and path.stat().st_size<=5_000_000:
                        self._event("caa","cover","cache_hit",started)
                        return mime,path.read_bytes()
                url="https://coverartarchive.org/release/"+release_id+"/front-500"
                for _ in range(5):
                    parsed=urlparse(url)
                    host=parsed.hostname or ""
                    if (parsed.scheme!="https" or parsed.username or parsed.password or
                            parsed.port not in (None,443) or not (host=="coverartarchive.org" or
                            host=="archive.org" or host.endswith(".archive.org"))):
                        raise ProviderError("cover_invalid_url")
                    status=None
                    self.cooldown.reserve("caa",1.1)
                    try:
                        with self.http.stream("GET",url,headers={"Accept":"image/jpeg,image/png"},follow_redirects=False) as r:
                            status=r.status_code
                            if status in TRANSIENT:
                                self.defer("caa",transient_reason(status),r.headers.get("Retry-After"))
                            if r.is_redirect:
                                from urllib.parse import urljoin
                                url=urljoin(url,r.headers["Location"])
                                continue
                            if status==404:
                                self.clear_cooldown("caa")
                                self._event("caa","cover","success",started,detail="provider_not_found",http_status=status)
                                return None
                            if status!=200:
                                raise ProviderError("provider_http_"+str(status))
                            mime=r.headers.get("content-type","").split(";")[0]
                            if mime not in ("image/jpeg","image/png"):
                                raise ProviderError("provider_invalid_response")
                            buf=bytearray()
                            for chunk in r.iter_bytes():
                                buf.extend(chunk)
                                if len(buf)>5_000_000:raise ProviderError("provider_response_too_large")
                    except httpx.HTTPError:
                        self.defer("caa","provider_unavailable")
                    data=bytes(buf)
                    if mime=="image/jpeg" and not data.startswith(b"\xff\xd8\xff"):
                        raise ProviderError("provider_invalid_response")
                    if mime=="image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
                        raise ProviderError("provider_invalid_response")
                    self.clear_cooldown("caa")
                    ext="jpg" if mime=="image/jpeg" else "png"
                    tmp=folder/(release_id+".tmp")
                    tmp.write_bytes(data);tmp.replace(folder/(release_id+"."+ext))
                    self._event("caa","cover","success",started,http_status=status)
                    return mime,data
                raise ProviderError("cover_invalid_url")
            except ProviderDeferred as exc:
                self._event("caa","cover","deferred",started,detail=exc.reason,
                            http_status=status,retry_after=max(0.0,exc.retry_at-now()))
                raise
            except (ProviderError,OSError,KeyError,ValueError) as exc:
                # The legacy helper returns None for non-transient errors. Keep that
                # behavior while making the safe failure observable in the audit log.
                self._event("caa","cover","failed",started,
                            detail=str(exc) if isinstance(exc,ProviderError) else "provider_unavailable",
                            http_status=status)
                return None
