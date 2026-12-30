"""Private opt-in delivery of grouped notifications. No filenames or credentials in messages.

Durable claims prevent replay after an ambiguous send or process restart. Only
explicit transient HTTP responses are retried; unknown outcomes are not replayed.
A private, independent thread never holds a database transaction during HTTP.
"""
import http.client
from email.utils import parsedate_to_datetime
import math
import json
import re
import threading
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request

from .db import dumps, loads, now

CHANNELS=("discord","telegram","ntfy")
FIELDS={"discord":("webhook",),"telegram":("bot_token","chat_id"),"ntfy":("url","token")}
LEVELS={"info":0,"warning":1,"error":2}
CATEGORIES=("scan","match","artwork","tags","organizer","automation","errors","review","provider","other")
SCHEMA="""
CREATE TABLE IF NOT EXISTS notification_channels(
 channel TEXT PRIMARY KEY, config TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
 since REAL NOT NULL DEFAULT 0, last_test REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS notification_outbox(
 channel TEXT NOT NULL, notification_id TEXT NOT NULL, level TEXT NOT NULL,
 revision INTEGER NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt REAL NOT NULL, updated REAL NOT NULL,
 PRIMARY KEY(channel,notification_id,level)
);
CREATE INDEX IF NOT EXISTS notification_outbox_due ON notification_outbox(state,next_attempt);
"""
MAX_ATTEMPTS=3

def default():
    return {"enabled":False,"categories":{k:True for k in CATEGORIES},"minimum_level":"warning","minimum_errors":1,"language":"en","credentials":{}}

def validate_url(value, *,discord=False):
    if not isinstance(value,str) or len(value)>2048 or any(ord(x)<33 or ord(x)>126 for x in value) or "\\" in value:
        raise ValueError()
    p=urlsplit(value);port=p.port
    if not p.hostname or p.username is not None or p.password is not None or p.query or p.fragment or "?" in value or "#" in value:
        raise ValueError()
    if discord:
        if p.scheme!="https" or p.hostname not in ("discord.com","discordapp.com") or port not in (None,443) or not re.fullmatch(r"/api/webhooks/[0-9]{10,30}/[A-Za-z0-9_-]{20,200}",p.path):
            raise ValueError()
    elif p.scheme not in ("http","https") or not p.path or p.path=="/" or not re.fullmatch(r"/[A-Za-z0-9._~%/-]+",p.path) or not re.fullmatch(r"[A-Za-z0-9.:-]+",p.hostname):
        raise ValueError()
    return value

def clean_config(channel, body, old):
    if not isinstance(body,dict) or set(body)-{"enabled","categories","minimum_level","minimum_errors","language","credentials","clear"}:
        raise ValueError()
    cfg={**old,"credentials":dict(old.get("credentials",{}))}
    if "enabled" in body:
        if not isinstance(body["enabled"],bool):raise ValueError()
        cfg["enabled"]=body["enabled"]
    if "categories" in body:
        cats=body["categories"]
        if not isinstance(cats,dict) or set(cats)!=set(CATEGORIES) or any(type(v)!=bool for v in cats.values()):raise ValueError()
        cfg["categories"]=cats
    level=body.get("minimum_level",cfg["minimum_level"])
    if not isinstance(level,str) or level not in LEVELS:raise ValueError()
    cfg["minimum_level"]=level
    n=body.get("minimum_errors",cfg["minimum_errors"])
    if type(n)!=int or not 1<=n<=10000:raise ValueError()
    cfg["minimum_errors"]=n
    clear=body.get("clear",[])
    creds=body.get("credentials",{})
    if not isinstance(clear,list) or any(not isinstance(k,str) or k not in FIELDS[channel] for k in clear) or not isinstance(creds,dict) or set(creds)-set(FIELDS[channel]):
        raise ValueError()
    for k in clear:cfg["credentials"].pop(k,None)
    for k,v in creds.items():
        if not isinstance(v,str) or len(v)>2048:raise ValueError()
        if not v:continue
        if k in clear:raise ValueError()
        if k=="webhook":validate_url(v,discord=True)
        elif k=="url":validate_url(v)
        elif k=="bot_token" and not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,150}",v):raise ValueError()
        elif k=="chat_id" and not re.fullmatch(r"(?:-?\d{1,20}|@[A-Za-z0-9_]{5,64})",v):raise ValueError()
        elif k=="token" and not re.fullmatch(r"[A-Za-z0-9._~-]{1,512}",v):raise ValueError()
        cfg["credentials"][k]=v
    language=body.get("language",cfg.get("language","en"))
    if language not in ("en","pl"):raise ValueError()
    cfg["language"]=language
    if channel=="ntfy" and cfg["credentials"].get("token") and urlsplit(cfg["credentials"].get("url","")).scheme!="https":raise ValueError()
    required={"discord":("webhook",),"telegram":("bot_token","chat_id"),"ntfy":("url",)}[channel]
    if cfg["enabled"] and not all(cfg["credentials"].get(k) for k in required):raise ValueError()
    return cfg

def public(channel,cfg):
    return {k:cfg[k] for k in ("enabled","categories","minimum_level","minimum_errors","language")} | {"configured":{k:bool(cfg["credentials"].get(k)) for k in FIELDS[channel]}}

def transport(url, data, headers):
    """No proxies, redirects, response logging, URL logging, or response bodies."""
    p=urlsplit(url)
    connection=(http.client.HTTPSConnection if p.scheme=="https" else http.client.HTTPConnection)(p.hostname,p.port,timeout=5)
    try:
        connection.request("POST",p.path,body=data,headers=headers)
        response=connection.getresponse()
        return response.status,response.getheader("Retry-After")
    finally:
        connection.close()

def response_status(result):
    return result if isinstance(result,tuple) else (result,None)

def retry_delay(header):
    if not isinstance(header,str):return None
    try:
        if header.isdecimal():
            delay=float(header)
        else:
            stamp=parsedate_to_datetime(header)
            if stamp.tzinfo is None:return None
            delay=max(0,stamp.timestamp()-now())
        return delay if math.isfinite(delay) and delay<=31_536_000 else None
    except (ValueError,TypeError,OverflowError):return None

def send(channel,cfg,message,request=transport):
    c=cfg["credentials"]
    headers={"Content-Type":"application/json"}
    if channel=="discord":
        url=validate_url(c["webhook"],discord=True)
        data=dumps({"content":message,"allowed_mentions":{"parse":[]}}).encode()
    elif channel=="telegram":
        token=c["bot_token"];chat=c["chat_id"]
        url="https://api.telegram.org/bot"+token+"/sendMessage"
        data=dumps({"chat_id":chat,"text":message,"disable_web_page_preview":True}).encode()
    else:
        url=validate_url(c["url"])
        if c.get("token"):headers["Authorization"]="Bearer "+c["token"]
        headers["Content-Type"]="text/plain; charset=utf-8"
        data=message.encode()
    return request(url,data,headers)

def message_for(n,lang="en"):
    # All strings below are fixed vocabulary; never add opaque source or error text.
    kind=n["kind"] if n["kind"] in (*CATEGORIES,"auto_cover","apply","undo","organize","organize_undo") else "job"
    action=n["action"] if n["action"] in ("started","completed","completed_with_errors","completed_with_skips","failed","cancelled","review","errors","provider_issue","artwork_lookup") else "event"
    source=n["source"] if n["source"] in ("musicbrainz","acoustid","caa","fanart","commons") else ""
    ref=f"cycle #{int(n['run_id'])}" if n["run_id"] is not None else f"job #{int(n['job_id'])}" if n["job_id"] is not None else ""
    translations={
        "info":("Information","Informacja"),"warning":("Warning","Ostrzeżenie"),"error":("Error","Błąd"),
        "scan":("Scanning","Skanowanie"),"match":("Matching","Dopasowanie"),"artwork":("Artwork","Okładki"),
        "tags":("Tags","Tagi"),"organizer":("Organization","Organizacja"),"automation":("Automation","Automatyzacja"),
        "provider":("Provider","Dostawca"),"other":("Other job","Inne zadanie"),"job":("Job","Zadanie"),
        "auto_cover":("Artwork search","Wyszukiwanie okładek"),"apply":("Tag writing","Zapis tagów"),
        "undo":("Undo tags","Cofnięcie tagów"),"organize":("Rename","Zmiana nazw"),"organize_undo":("Undo renames","Cofnięcie nazw"),
        "started":("Started","Rozpoczęto"),"completed":("Completed","Zakończono"),
        "completed_with_errors":("Completed with errors","Zakończono z błędami"),"completed_with_skips":("Completed with skips","Zakończono z pominięciami"),"failed":("Failed","Błąd"),
        "cancelled":("Cancelled","Anulowano"),"review":("Needs review","Do weryfikacji"),
        "errors":("Errors","Błędy"),"provider_issue":("Provider issue","Problem z usługą zewnętrzną"),
        "artwork_lookup":("Artwork lookup","Wyszukiwanie okładek"),"event":("Event","Zdarzenie"),
    }
    loc=lambda x:translations.get(x,(x,x))[lang=="pl"]
    if lang=="pl":ref=ref.replace("cycle #","cykl #").replace("job #","zadanie #")
    count=("liczba" if lang=="pl" else "count")+f": {int(n['count'])}"
    return "SPDsongtag · "+" · ".join(x for x in (loc(n["level"]).upper(),loc(kind),loc(action),ref,source,count) if x)

class NotificationDelivery:
    def __init__(self,db,request=transport):
        self.db=db;self.request=request
        self.stop_event=threading.Event();self.thread=None
        with db.connect() as c:
            c.executescript(SCHEMA)
            # A previous process may have delivered but crashed before recording.
            c.execute("UPDATE notification_outbox SET state='uncertain' WHERE state='sending'")

    def get(self,c,channel):
        row=c.execute("SELECT * FROM notification_channels WHERE channel=?",(channel,)).fetchone()
        return (loads(row["config"]),row["revision"],row["since"],row["last_test"]) if row else (default(),0,0,0)

    def preferences(self):
        with self.db.connect() as c:
            return {k:public(k,self.get(c,k)[0]) for k in CHANNELS}

    def configure(self,channel,body):
        with self.db.connect(immediate=True) as c:
            old,revision,since,last=self.get(c,channel);cfg=clean_config(channel,body,old)
            if cfg!=old:
                # Any changed channel configuration begins a new delivery horizon,
                # preventing past notifications from going to a new recipient.
                c.execute("INSERT OR REPLACE INTO notification_channels VALUES(?,?,?,?,?)",(channel,dumps(cfg),revision+1,now(),last))
                c.execute("UPDATE notification_outbox SET state='cancelled' WHERE channel=? AND state='pending'",(channel,))
            return public(channel,cfg)

    def test(self,channel):
        with self.db.connect(immediate=True) as c:
            cfg,rev,since,last=self.get(c,channel)
            if not all(cfg["credentials"].get(k) for k in FIELDS[channel] if not(channel=="ntfy" and k=="token")):
                return {"status":"not_configured"}
            if now()-last<30:return {"status":"rate_limited"}
            c.execute("UPDATE notification_channels SET last_test=? WHERE channel=?",(now(),channel))
        try:
            code,_=response_status(send(channel,cfg,("SPDsongtag · Powiadomienie testowe" if cfg["language"]=="pl" else "SPDsongtag · Test notification"),self.request))
            return {"status":"success" if 200<=code<300 else "failed"}
        except Exception:return {"status":"failed"}

    def queue(self):
        stamp=now()
        with self.db.connect(immediate=True) as c:
            for channel in CHANNELS:
                cfg,rev,since,_=self.get(c,channel)
                if not cfg["enabled"]:continue
                cats=[k for k in CATEGORIES if cfg["categories"].get(k)]
                levels=[k for k,v in LEVELS.items() if v>=LEVELS[cfg["minimum_level"]]]
                if not cats:continue
                # Wait briefly to collect grouped counts or for a terminal job/cycle.
                # A continuous error burst must not suppress the first alert forever.
                # Started/outcome records need no debounce. No historic replay.
                c.execute(f"""INSERT OR IGNORE INTO notification_outbox(channel,notification_id,level,revision,state,next_attempt,updated)
                  SELECT ?,n.id,n.level,?,'pending',?,?
                  FROM notifications n WHERE n.created>=? AND n.category IN ({','.join('?'*len(cats))})
                  AND n.level IN ({','.join('?'*len(levels))})
                  AND (n.category!='errors' OR n.count>=?)
                  AND (n.action NOT IN ('errors','review','provider_issue','artwork_lookup')
                    OR n.created<=?
                    OR (n.job_id IS NOT NULL AND EXISTS (SELECT 1 FROM jobs j WHERE j.id=n.job_id AND j.state IN ('completed','completed_with_errors','completed_with_skips','failed','cancelled')))
                    OR (n.run_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM jobs j WHERE json_extract(j.params,'$.automation_run')=n.run_id AND j.state NOT IN ('completed','completed_with_errors','completed_with_skips','failed','cancelled'))))
                  """,(channel,rev,stamp,stamp,since,*cats,*levels,cfg["minimum_errors"],stamp-30))

    def dispatch_one(self):
        # A durable claim precedes network I/O; no other writer is blocked while
        # awaiting a slow provider. Never send obsolete or disabled configurations.
        with self.db.connect(immediate=True) as c:
            row=c.execute("""SELECT o.*, n.kind,n.action,n.category,n.count,n.job_id,n.run_id,n.source,n.created,
                     n.level AS current_level FROM notification_outbox o JOIN notifications n ON n.id=o.notification_id
                     WHERE o.state='pending' AND o.next_attempt<=? ORDER BY o.next_attempt LIMIT 1""",(now(),)).fetchone()
            if row is None:return False
            item=dict(row);ch=item["channel"];cfg,rev,since,_=self.get(c,ch)
            key=(ch,item["notification_id"],item["level"])
            if not cfg["enabled"] or rev!=item["revision"] or item["current_level"]!=item["level"]:
                c.execute("UPDATE notification_outbox SET state='cancelled' WHERE channel=? AND notification_id=? AND level=?",key)
                return True
            c.execute("UPDATE notification_outbox SET state='sending',attempts=attempts+1,updated=? WHERE channel=? AND notification_id=? AND level=?",(now(),*key))
        delay=60*2**item["attempts"]
        try:
            code,retry_after=response_status(send(ch,cfg,message_for(item,cfg["language"]),self.request))
            if 200<=code<300:state="sent"
            elif code==429 and item["attempts"]+1<MAX_ATTEMPTS and retry_delay(retry_after) is not None:
                delay=max(delay,retry_delay(retry_after));state="pending"
            else:state="failed"
        except Exception:state="uncertain"
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE notification_outbox SET state=?,next_attempt=?,updated=? WHERE channel=? AND notification_id=? AND level=?",(state,now()+delay,now(),*key))
        return True

    def tick(self):
        self.queue()
        for _ in range(10):
            if self.stop_event.is_set() or not self.dispatch_one():break

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stop_event.clear()
        def loop():
            while not self.stop_event.is_set():
                try:self.tick()
                except Exception:pass # Never log credentials, URLs or response contents.
                self.stop_event.wait(5)
        self.thread=threading.Thread(target=loop,name="notification-delivery",daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=12)

def register_channel_routes(app,delivery,logged,mutate):
    @app.get("/api/notifications/channels",dependencies=[Depends(logged)])
    def channels():
        return delivery.preferences()

    @app.post("/api/notifications/channels/{channel}",dependencies=[Depends(mutate)])
    async def configure(channel:str,request:Request):
        if channel not in CHANNELS:raise HTTPException(404,"invalid_notification_channel")
        try:
            body=await request.json()
            return delivery.configure(channel,body)
        except (ValueError,TypeError,KeyError):
            # Do not echo validation input: it can contain a webhook or token.
            raise HTTPException(400,"invalid_notification_channel_settings") from None

    @app.post("/api/notifications/channels/{channel}/test",dependencies=[Depends(mutate)])
    def test(channel:str):
        if channel not in CHANNELS:raise HTTPException(404,"invalid_notification_channel")
        return delivery.test(channel)
