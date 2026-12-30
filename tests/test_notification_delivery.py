"""Outbound delivery uses only a mocked transport: no external network."""
import pathlib
import tempfile
import unittest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from spdsongtag.auth import Auth
from spdsongtag.automation import SCHEMA as AUTO_SCHEMA
from spdsongtag.config import Config
from spdsongtag.db import DB, dumps, now
from spdsongtag.notifications import register_notifications
from spdsongtag.notification_delivery import NotificationDelivery, CHANNELS

DISCORD="https://discord.com/api/webhooks/123456789012345678/fictional_test_token_123456789"
TOKEN="123456789:fictional_telegram_token_abc123"
NTFY="https://127.0.0.1:8080/fictional-topic"

class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        root=pathlib.Path(self.temp.name)
        music=root/"music";music.mkdir()
        data=root/"data";data.mkdir()
        self.db=DB(data/"db.sqlite")
        with self.db.connect() as c:c.executescript(AUTO_SCHEMA)
        self.calls=[];self.code=200
        self.cfg=Config(music,data,allowed_hosts=("testserver",),mb_interval=0)
        self.app=FastAPI();auth=Auth(self.db,self.cfg)
        def logged(request:Request):return auth.session(request)
        def mutate(request:Request):return auth.session(request,csrf=True)
        @self.app.post("/setup")
        def setup(response:Response):return auth.setup("fixture","fixture-test-password",response)
        self.delivery=NotificationDelivery(self.db,self.transport)
        register_notifications(self.app,self.db,logged,mutate,delivery=self.delivery)
        self.client=TestClient(self.app)
        self.headers={"X-CSRF-Token":self.client.post("/setup").json()["csrf"]}

    def tearDown(self):
        self.temp.cleanup()

    def transport(self,url,data,headers):
        self.calls.append((url,data,headers))
        if self.code is None:raise TimeoutError("potentially secret URL "+url)
        return self.code

    def post(self,path,body,code=200):
        r=self.client.post("/api/notifications/channels/"+path,json=body,headers=self.headers)
        self.assertEqual(r.status_code,code,r.text)
        return r.json()

    def job(self,count=100):
        with self.db.connect() as c:
            j=c.execute("INSERT INTO jobs(kind,state,params,created) VALUES('scan','queued','{}',?)",(now(),)).lastrowid
            c.execute("UPDATE jobs SET state='running',started=? WHERE id=?",(now(),j))
            c.executemany("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','private-token')",[(j,"/music/private"+str(i)) for i in range(count)])
            c.execute("UPDATE jobs SET state='completed_with_errors',ended=? WHERE id=?",(now(),j))
        return j

    def test_opt_in_and_dedup_after_restart(self):
        self.job()
        self.delivery.tick()
        self.assertEqual(self.calls,[])
        for ch,creds in (("discord",{"webhook":DISCORD}),("telegram",{"bot_token":TOKEN,"chat_id":"-123456"}),("ntfy",{"url":NTFY,"token":"fictional-private-token"})):
            r=self.post(ch,{"enabled":True,"credentials":creds})
            self.assertTrue(all(r["configured"].values()))
            self.assertNotIn(str(creds),str(r))
        self.job()
        self.delivery.tick()
        self.assertEqual(len(self.calls),6) # two distinct outcome/error groups per channel
        for url,body,headers in self.calls:
            self.assertNotIn(b"/music",body)
            self.assertNotIn(b"private-token",body)
            if "discord" in url:self.assertIn(b'"parse":[]',body)
        self.delivery=NotificationDelivery(self.db,self.transport)
        self.delivery.tick()
        self.assertEqual(len(self.calls),6)

    def test_validation_auth_csrf_empty_and_clear(self):
        anon=TestClient(self.app)
        self.assertEqual(anon.get("/api/notifications/channels").status_code,401)
        self.assertEqual(self.client.post("/api/notifications/channels/discord",json={"enabled":True}).status_code,403)
        for url in ("http://discord.com/api/webhooks/123456789012345678/fictional_test_token_123456789","https://discord.com.evil.example/api/webhooks/123456789012345678/fictional_test_token_123456789","https://discord.com/api/webhooks/123456789012345678/fictional_test_token_123456789?secret=hidden"):
            v=self.post("discord",{"credentials":{"webhook":url}},400)
            self.assertNotIn(url,str(v))
        self.post("ntfy",{"credentials":{"url":"http://user:pass@localhost/topic"}},400)
        self.post("ntfy",{"credentials":{"url":"http://localhost/topic","token":"fake"}},400)
        self.post("discord",{"credentials":{"webhook":DISCORD}})
        r=self.post("discord",{"credentials":{"webhook":""}})
        self.assertTrue(r["configured"]["webhook"])
        r=self.client.get("/api/notifications/channels").text
        self.assertNotIn(DISCORD,r)
        self.assertFalse(self.post("discord",{"clear":["webhook"]})["configured"]["webhook"])
        self.assertEqual(self.post("discord/test",{})["status"],"not_configured")

    def test_manual_test_safe_and_rate_limited(self):
        self.post("telegram",{"language":"pl","credentials":{"bot_token":TOKEN,"chat_id":"-123456"}})
        self.assertEqual(self.post("telegram/test",{})["status"],"success")
        self.assertEqual(self.post("telegram/test",{})["status"],"rate_limited")
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.calls[0][0],"https://api.telegram.org/bot"+TOKEN+"/sendMessage")
        self.assertIn(b'Powiadomienie testowe',self.calls[0][1])
        self.assertEqual(self.client.post("/api/notifications/channels/telegram/test",json={}).status_code,403)

    def test_failure_isolation_and_backoff(self):
        self.post("discord",{"enabled":True,"credentials":{"webhook":DISCORD}})
        self.job();self.code=(429,"3600");self.delivery.tick()
        self.assertEqual(len(self.calls),2)
        self.delivery.tick();self.assertEqual(len(self.calls),2)
        with self.db.connect() as c:
            self.assertGreater(c.execute("SELECT MIN(next_attempt) FROM notification_outbox WHERE state='pending'").fetchone()[0],now()+3590)
            c.execute("UPDATE notification_outbox SET next_attempt=0")
        self.code=200;self.delivery.tick();self.assertEqual(len(self.calls),4)
        self.job();self.code=None;self.delivery.tick();self.assertEqual(len(self.calls),6)
        self.delivery=NotificationDelivery(self.db,self.transport)
        self.delivery.tick();self.assertEqual(len(self.calls),6)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM notification_outbox WHERE state='uncertain'").fetchone()[0],2)

    def test_rate_limit_without_header_fails_conservatively(self):
        from email.utils import formatdate
        from spdsongtag.notification_delivery import retry_delay
        self.assertGreater(retry_delay(formatdate(now()+600,usegmt=True)),590)
        self.assertIsNone(retry_delay("nonsense"))
        self.post("telegram",{"enabled":True,"credentials":{"bot_token":TOKEN,"chat_id":"-123456"}})
        self.job();self.code=429;self.delivery.tick();self.assertEqual(len(self.calls),2)
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM notification_outbox WHERE state='failed'").fetchone()[0],2)

    def test_channel_scope_and_changed_config_no_historic_replay(self):
        cats={k:k=="errors" for k in ("scan","match","artwork","tags","organizer","automation","errors","review","provider","other")}
        self.post("discord",{"enabled":True,"categories":cats,"minimum_errors":100,"credentials":{"webhook":DISCORD}})
        self.job(99);self.delivery.tick();self.assertEqual(len(self.calls),0)
        self.job();self.delivery.tick();self.assertEqual(len(self.calls),1)
        self.post("discord",{"enabled":False})
        self.job();self.delivery.tick();self.assertEqual(len(self.calls),1)
        self.post("discord",{"enabled":True})
        self.delivery.tick();self.assertEqual(len(self.calls),1)
        self.job();self.delivery.tick();self.assertEqual(len(self.calls),2)

if __name__=="__main__":unittest.main()
