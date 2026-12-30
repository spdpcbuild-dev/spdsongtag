"""Private notification API / SQLite trigger regression tests, no music access."""
import pathlib
import tempfile
import unittest

from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from spdsongtag.auth import Auth
from spdsongtag.automation import SCHEMA as AUTO_SCHEMA
from spdsongtag.config import Config
from spdsongtag.db import DB, dumps, now
from spdsongtag.notifications import CATEGORIES, register_notifications


class NotificationsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=pathlib.Path(self.temp.name)
        self.root=self.base/"music"; self.root.mkdir()
        self.data=self.base/"data"; self.data.mkdir()
        self.cfg=Config(self.root,self.data,allowed_hosts=("testserver",),mb_interval=0)
        self.db=DB(self.data/"fixture.sqlite")
        with self.db.connect() as c:
            c.executescript(AUTO_SCHEMA)
            # Minimal source table contract used by notification triggers. Test
            # that sensitive path/detail columns never enter the projection.
            c.execute("""CREATE TABLE IF NOT EXISTS audit_events(id INTEGER PRIMARY KEY, created REAL,
              category TEXT, action TEXT, state TEXT, source TEXT,
              job_id INTEGER, run_id INTEGER, path TEXT, detail TEXT)""")
        self.connect_app(setup=True)

    def tearDown(self):
        self.temp.cleanup()

    def connect_app(self,setup=False):
        self.app=FastAPI()
        auth=Auth(self.db,self.cfg)
        def logged(request:Request):
            return auth.session(request)
        def mutate(request:Request):
            return auth.session(request,csrf=True)
        @self.app.post("/setup")
        def setup_session(response:Response):
            return auth.setup("fixture-admin","fixture-password-123",response)
        @self.app.post("/login")
        def login_session(response:Response):
            return auth.login("fixture-admin","fixture-password-123",response)
        register_notifications(self.app,self.db,logged,mutate)
        self.client=TestClient(self.app)
        login=self.client.post("/setup" if setup else "/login")
        self.assertEqual(login.status_code,200,login.text)
        self.headers={"X-CSRF-Token":login.json()["csrf"]}

    def post(self,path,body,code=200):
        result=self.client.post("/api/notifications"+path,json=body,headers=self.headers)
        self.assertEqual(result.status_code,code,result.text)
        return result.json()

    def list(self,**params):
        result=self.client.get("/api/notifications",params=params)
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def job(self,kind="scan",run=None,state="queued",c=None):
        if c is None:
            with self.db.connect() as conn:return self.job(kind,run,state,conn)
        return c.execute("INSERT INTO jobs(kind,state,params,created) VALUES(?,?,?,?)",
                         (kind,state,dumps({"automation_run":run} if run else {}),now())).lastrowid

    def start(self,jid):
        with self.db.connect() as c:c.execute("UPDATE jobs SET state='running',started=? WHERE id=?",(now(),jid))

    def stop(self,jid,state="completed"):
        with self.db.connect() as c:c.execute("UPDATE jobs SET state=?,ended=? WHERE id=?",(state,now(),jid))

    def errors(self,jid,count):
        with self.db.connect() as c:
            c.executemany("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','unsupported_audio')",
                          [(jid,"fixture-private-path-"+str(i)) for i in range(count)])

    def test_group_errors_and_preserve_read_on_restart_and_more_errors(self):
        jid=self.job()
        self.start(jid);self.errors(jid,100)
        rows=self.list(category="errors")
        self.assertEqual(rows["total"],1)
        self.assertEqual(rows["items"][0]["count"],100)
        self.assertEqual(rows["items"][0]["job_id"],jid)
        self.assertNotIn("fixture-private-path",str(rows))
        key=rows["items"][0]["id"]
        self.post("/read",{"ids":[key]})
        self.assertEqual(self.list(category="errors",state="unread")["total"],0)
        self.connect_app()
        self.assertEqual(self.list(category="errors",state="read")["total"],1)
        with self.db.connect() as c:
            c.execute("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','processing_error')",(jid,"new"))
        rows=self.list(category="errors")
        self.assertEqual(rows["items"][0]["count"],101)
        self.assertIsNotNone(rows["items"][0]["read_at"])
        self.stop(jid,"completed_with_errors")
        self.assertEqual(self.list(category="scan")["total"],2)
        self.assertEqual(self.list()["unread"],2)  # start + completion
        self.post("/read",{"all":True})
        self.assertEqual(self.client.get("/api/notifications/count").json()["unread"],0)

    def test_cycle_waits_for_last_stage_and_groups_errors(self):
        with self.db.connect() as c:
            run=c.execute("INSERT INTO automation_runs(created,revision,policy) VALUES(?,'a','{}')",(now(),)).lastrowid
            scan=self.job("scan",run,c=c)
        self.start(scan);self.errors(scan,2)
        with self.db.connect() as c:
            matching=self.job("match",run,c=c)
            c.execute("UPDATE jobs SET state='completed_with_errors',ended=? WHERE id=?",(now(),scan))
        self.assertEqual([x["action"] for x in self.list(category="automation")["items"]],["started"])
        self.start(matching);self.errors(matching,5);self.stop(matching,"completed")
        cycle=self.list(category="automation")
        self.assertEqual(cycle["total"],2)
        self.assertEqual({x["action"] for x in cycle["items"]},{"started","completed_with_errors"})
        errs=self.list(category="errors")
        self.assertEqual(errs["total"],1)
        self.assertEqual(errs["items"][0]["count"],7)
        self.assertEqual(errs["items"][0]["run_id"],run)
        self.assertIsNone(errs["items"][0]["job_id"])

    def test_provider_event_escapes_secrets_and_escalates_once(self):
        jid=self.job("match")
        with self.db.connect() as c:
            for _ in range(3):
                c.execute("""INSERT INTO audit_events(created,category,action,state,source,job_id,path,detail)
                             VALUES(?,'provider','search','deferred','musicbrainz',?,'/music/private','token=secret')""",(now(),jid))
        view=self.list(category="provider")
        self.assertEqual(view["total"],1)
        self.assertEqual(view["items"][0]["count"],3)
        self.assertEqual(view["items"][0]["level"],"warning")
        self.assertNotIn("private",str(view))
        self.assertNotIn("secret",str(view))
        key=view["items"][0]["id"]
        self.post("/read",{"ids":[key]})
        with self.db.connect() as c:
            c.execute("""INSERT INTO audit_events(created,category,action,state,source,job_id)
                         VALUES(?,'provider','search','failed','musicbrainz',?)""",(now(),jid))
        row=self.list(category="provider",state="unread")["items"][0]
        self.assertEqual(row["level"],"error")
        self.assertEqual(row["count"],4)
        self.assertEqual(row["source"],"musicbrainz")

    def test_settings_filter_threshold_auth_and_csrf(self):
        jid=self.job();self.start(jid);self.errors(jid,2)
        default=self.client.get("/api/notifications/settings").json()
        self.assertEqual(set(default["categories"]),set(CATEGORIES))
        self.assertEqual(TestClient(self.app).get("/api/notifications").status_code,401)
        self.assertEqual(TestClient(self.app).get("/api/notifications/count").status_code,401)
        self.assertEqual(self.client.post("/api/notifications/read",json={"all":True}).status_code,403)
        self.assertEqual(self.client.post("/api/notifications/settings",json=default).status_code,403)
        categories={k:True for k in CATEGORIES}
        self.post("/settings",{"categories":categories,"minimum_level":"info","minimum_errors":3})
        self.assertEqual(self.list(category="errors")["total"],0)
        self.assertEqual(self.list()["unread"],1)
        categories["scan"]=False
        self.post("/settings",{"categories":categories,"minimum_level":"info","minimum_errors":1})
        self.assertEqual(self.list()["total"],1)
        self.assertEqual(self.list()["items"][0]["category"],"errors")
        self.post("/settings",{"categories":{}},code=400)
        self.assertEqual(self.client.get("/api/notifications",params={"category":"invalid"}).status_code,400)
        self.assertEqual(self.list(page=1,limit=1)["total"],1)
        self.connect_app()
        self.assertEqual(self.list()["total"],1)

    def test_manual_and_cycle_review_grouped(self):
        with self.db.connect() as c:
            run=c.execute("INSERT INTO automation_runs(created,revision,policy) VALUES(?,'a','{}')",(now(),)).lastrowid
            scan=self.job("scan",run,c=c)
            for i in range(3):
                album=c.execute("INSERT INTO albums(group_key,folder,title,artist,updated) VALUES(?,?,?,?,?)",
                                ("album:"+str(i),"fixture","Fixture album","Fixture artist",now())).lastrowid
                c.execute("INSERT INTO automation_results(run_id,album_id,scan_job,state) VALUES(?,?,?,'planned')",(run,album,scan))
                c.execute("UPDATE automation_results SET state='review' WHERE run_id=? AND album_id=?",(run,album))
            manual=self.job("match",c=c)
        self.start(manual)
        with self.db.connect() as c:
            album=c.execute("INSERT INTO albums(group_key,folder,title,artist,updated) VALUES('manual','private','Fixture album','Fixture artist',?)",(now(),)).lastrowid
            c.execute("UPDATE jobs SET current=? WHERE id=?",(str(album),manual))
            c.execute("UPDATE albums SET state='review' WHERE id=?",(album,))
        rows=self.list(category="review")["items"]
        self.assertEqual(len(rows),2)
        self.assertEqual(next(row["count"] for row in rows if row["run_id"]==run),3)
        self.assertEqual(next(row["count"] for row in rows if row["job_id"]==manual),1)
        self.assertNotIn("Fixture album",str(rows))
        self.assertNotIn("private",str(rows))

    def test_real_app_registration(self):
        # The production FastAPI factory must expose the same authenticated routes.
        # This test is intentionally run only when the integrated branch is assembled.
        from spdsongtag.api import create_app
        fresh=self.base/"production";fresh.mkdir()
        cfg=Config(self.root,fresh,allowed_hosts=("testserver",),mb_interval=0)
        app=create_app(cfg,start_worker=False)
        self.assertIn("/api/notifications",{r.path for r in app.routes})
        client=TestClient(app)
        self.assertEqual(client.get("/api/notifications").status_code,401)
        auth=client.post("/api/setup",json={"username":"fixture-admin","password":"fixture-password-123"})
        self.assertEqual(auth.status_code,200,auth.text)
        self.assertEqual(client.get("/api/notifications").status_code,200)

if __name__=="__main__":
    unittest.main()
