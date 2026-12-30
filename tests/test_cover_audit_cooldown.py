"""Artwork audit and provider cooldown regression, no external traffic."""
import io
import pathlib
import tempfile
import unittest
import httpx
from PIL import Image
from spdsongtag.config import Config
from spdsongtag.covers import CoverManager
from spdsongtag.db import DB,dumps,now
from spdsongtag.providers import ProviderCooldown

RID='00000000-0000-4000-8000-000000000001'

class CoverAudit(unittest.TestCase):
    def test_rate_limit_is_not_a_cached_negative_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t);music=root/'music';music.mkdir();cfg=Config(music,root/'data')
            db=DB(cfg.data/'fixture.sqlite3')
            with db.connect() as c:
                for i in (1,2):
                    c.execute("INSERT INTO albums(id,group_key,folder,title,artist,selected,candidates,updated) VALUES(?,?,?,?,?,?,?,?)",(i,str(i),str(i),'Album','Artist',RID,dumps([{'id':RID}]),now()))
            calls=[];rate_limited=True
            image=io.BytesIO();Image.new('RGB',(500,500),'green').save(image,format='PNG')
            def handle(request):
                calls.append(request.url.host)
                return httpx.Response(429,headers={'Retry-After':'120'}) if rate_limited else httpx.Response(200,content=image.getvalue())
            with httpx.Client(transport=httpx.MockTransport(handle)) as http:
                old=CoverManager(db,cfg,object(),http)
                db.set_setting('cover_settings',{**old.settings(),'enabled':['caa']})
                result=old.candidates(1)
                self.assertEqual(len(result['deferred']),1)
                self.assertEqual(result['deferred'][0]['reason'],'provider_rate_limited')
                self.assertGreater(result['deferred'][0]['retry_at'],now()+100)
                self.assertEqual(len(calls),1)
                self.assertEqual(db.one('SELECT COUNT(*) AS n FROM cover_attempts')['n'],0)
                # Restart: same SQLite DB, newly created manager. Other albums
                # must defer without another provider request.
                restarted_db=DB(cfg.data/'fixture.sqlite3')
                restarted=CoverManager(restarted_db,cfg,object(),http)
                other=restarted.candidates(2)
                self.assertEqual(other['deferred'][0]['reason'],'provider_rate_limited')
                self.assertEqual(len(calls),1)
                self.assertEqual(restarted_db.one('SELECT COUNT(*) AS n FROM cover_attempts')['n'],0)
                logs=restarted_db.all("SELECT category,action,state,http_status,album_id,source FROM audit_events ORDER BY id")
                self.assertEqual([(r['state'],r['http_status'],r['album_id']) for r in logs],[('deferred',429,1),('deferred',None,2)])
                # Model expiry by setting the persisted clock fields to the past.
                cooldown=ProviderCooldown(restarted_db)
                with restarted_db.connect(immediate=True) as c:
                    state=cooldown._read(c,'caa');state.update(retry_at=0,next_request=0);cooldown._write(c,'caa',state)
                rate_limited=False
                good=restarted.candidates(2)
                self.assertEqual(len(good['items']),1);self.assertEqual(good['deferred'],[]);self.assertEqual(len(calls),2)
                cached=restarted.candidates(2)
                self.assertEqual(cached['items'][0]['id'],good['items'][0]['id']);self.assertEqual(len(calls),2)
                self.assertEqual(restarted_db.one("SELECT COUNT(*) AS n FROM audit_events WHERE state='cache_hit'")['n'],1)
                previous=restarted_db.one('SELECT COUNT(*) AS n FROM audit_events')['n']
                restarted.display(2)
                self.assertEqual(restarted_db.one('SELECT COUNT(*) AS n FROM audit_events')['n'],previous)
