import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import defaultdict,deque
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError,InvalidHashError
from fastapi import HTTPException,Request
from .db import dumps,now

COOKIE="spdsongtag_session"
def hashed(token):return hashlib.sha256(token.encode()).hexdigest()

class Auth:
    def __init__(self,db,cfg):
        self.db=db;self.cfg=cfg
        self.ph=PasswordHasher(time_cost=2,memory_cost=32768,parallelism=2)
        self.attempts=defaultdict(deque);self.lock=threading.Lock()
        # Migrate password-only accounts, preserving their hash and sessions.
        with self.db.connect(immediate=True) as c:
            if c.execute("SELECT 1 FROM settings WHERE key='password_hash'").fetchone():
                c.execute("INSERT OR IGNORE INTO settings VALUES('admin_username',?)",(dumps("admin"),))
        # Remove obsolete first-run credential from previous development builds.
        (cfg.data/"bootstrap-token").unlink(missing_ok=True)

    def throttle(self,key):
        with self.lock:
            nowmon=time.monotonic()
            # Bound memory even when source addresses vary.
            if len(self.attempts)>5000:
                for k,v in list(self.attempts.items()):
                    if not v or v[-1]<nowmon-120:del self.attempts[k]
            for k,limit in (("global",30),(key,6)):
                q=self.attempts[k]
                while q and q[0]<nowmon-60:q.popleft()
                if len(q)>=limit:raise HTTPException(429,"login_rate_limited")
                q.append(nowmon)

    def issue(self,response):
        token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
        with self.db.connect(immediate=True) as c:
            c.execute("DELETE FROM sessions WHERE expires<?",(now(),))
            c.execute("INSERT INTO sessions VALUES(?,?,?)",(hashed(token),csrf,now()+86400*7))
        response.set_cookie(COOKIE,token,max_age=86400*7,httponly=True,secure=self.cfg.secure_cookie,samesite="strict",path="/")
        return {"authenticated":True,"setup_required":False,"csrf":csrf}

    def setup(self,username,password,response):
        if self.db.setting("password_hash"):raise HTTPException(409,"setup_complete")
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,64}",username):raise HTTPException(400,"username_format")
        if not 12<=len(password)<=256:raise HTTPException(400,"password_length")
        ph=self.ph.hash(password)
        with self.db.connect(immediate=True) as c:
            if c.execute("SELECT 1 FROM settings WHERE key='password_hash'").fetchone():raise HTTPException(409,"setup_complete")
            c.execute("INSERT INTO settings VALUES('admin_username',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(dumps(username),))
            c.execute("INSERT INTO settings VALUES('password_hash',?)",(dumps(ph),))
        return self.issue(response)

    def login(self,username,password,response):
        ph=self.db.setting("password_hash")
        if not ph or len(password)>256:raise HTTPException(401,"invalid_credentials")
        try:self.ph.verify(ph,password)
        except (VerifyMismatchError,InvalidHashError):raise HTTPException(401,"invalid_credentials")
        if self.db.setting("admin_username","admin").casefold()!=username.casefold():
            raise HTTPException(401,"invalid_credentials")
        return self.issue(response)

    def session(self,request:Request,required=True,csrf=False):
        token=request.cookies.get(COOKIE,"")
        row=self.db.one("SELECT csrf,expires FROM sessions WHERE token_hash=? AND expires>?",(hashed(token),now())) if token else None
        if not row:
            if required:raise HTTPException(401,"login_required")
            return None
        if csrf and not hmac.compare_digest(request.headers.get("X-CSRF-Token",""),row["csrf"]):
            raise HTTPException(403,"csrf_invalid")
        return row

    def logout(self,request,response):
        self.session(request,csrf=True)
        with self.db.connect() as c:c.execute("DELETE FROM sessions WHERE token_hash=?",(hashed(request.cookies.get(COOKIE,"")),))
        response.delete_cookie(COOKIE,path="/",secure=self.cfg.secure_cookie,httponly=True,samesite="strict")
