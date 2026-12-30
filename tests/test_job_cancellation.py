"""Deterministic cancellation checkpoints against the real API and single worker.
All media generated from silence in a disposable library; never a real mount.
"""
import hashlib
import json
import os
import subprocess
import sys
import pathlib
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import DB
from spdsongtag.jobs import new_job
from spdsongtag import jobs, operations
import test_automation
import test_organizer
import test_deploy_guard


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class JobCancellationTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=pathlib.Path(self.temp.name)
        self.root=self.base/"music"
        self.root.mkdir()
        self.cfg=Config(self.root,self.base/"data",write_enabled=True,allowed_hosts=("testserver",),mb_interval=0)
        self.app=create_app(self.cfg,provider_factory=test_automation.FixtureProvider,start_worker=False)
        self.client=TestClient(self.app)
        self.worker=self.app.state.worker
        self.db=self.app.state.db
        auth=self.client.post("/api/setup",json={"username":"fixture-admin","password":"fixture-password-123"})
        self.assertEqual(auth.status_code,200,auth.text)
        self.headers={"X-CSRF-Token":auth.json()["csrf"]}

    def tearDown(self):
        if self.worker.thread:self.worker.stop()
        self.client.close()
        self.temp.cleanup()

    def post(self,path,body=None,code=200):
        r=self.client.post("/api"+path,json=body or {},headers=self.headers)
        self.assertEqual(r.status_code,code,r.text)
        return r.json()

    def job(self,jid):
        return next(x for x in self.client.get("/api/jobs?limit=100").json()["items"] if x["id"]==jid)

    def start_next(self):
        errors=[]
        def run():
            try:self.worker.run_next()
            except BaseException as e:errors.append(e)
        thread=threading.Thread(target=run,daemon=True)
        thread.start()
        return thread,errors

    def join_next(self,thread,errors):
        thread.join(10)
        self.assertFalse(thread.is_alive(),"worker did not return")
        self.assertFalse(errors,errors)

    def assert_cancelling(self,jid,running):
        row=self.job(jid)
        self.assertEqual(row["state"],"cancelling",row)
        self.assertIsNone(row["ended"])
        self.assertEqual(row["worker_active"],1)
        self.assertEqual(row["running"],running)
        self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelling")
        self.post(f"/jobs/{jid}/retry",code=409)
        self.post(f"/jobs/{jid}/resume",code=409)
        self.assertFalse(self.db.one("SELECT 1 FROM audit_events WHERE job_id=? AND state='cancelled'",(jid,)))
        self.assertFalse(self.db.one("SELECT 1 FROM notifications WHERE job_id=? AND action='cancelled'",(jid,)))

    def assert_cancelled(self,jid,done,cancelled):
        row=self.job(jid)
        self.assertEqual(row["state"],"cancelled",row)
        self.assertIsNotNone(row["ended"])
        self.assertEqual(row["worker_active"],0)
        self.assertEqual(row["running"],0)
        self.assertEqual(row["queued"],0)
        self.assertEqual(row["done"],done)
        self.assertEqual(row["cancelled_items"],cancelled)
        self.assertIsNone(row["current"])
        self.assertTrue(self.db.one("SELECT 1 FROM notifications WHERE job_id=? AND action='cancelled'",(jid,)))
        self.assertEqual([x["state"] for x in self.db.all("SELECT state FROM audit_events WHERE job_id=? AND state IN ('cancelling','cancelled') ORDER BY id",(jid,))],["cancelling","cancelled"])

    def test_running_tag_write_cancels_only_after_atomic_checkpoint_and_retry(self):
        files=test_automation.AutomationTest.make_files(self)
        before={p:digest(p) for p in files}
        self.post("/jobs/scan",{"scope":"Albums","match_after":False})
        self.assertTrue(self.worker.run_next())
        aid=self.db.one("SELECT id FROM albums")["id"]
        for f in self.db.all("SELECT id FROM files ORDER BY id"):
            self.post(f"/albums/{aid}/manual",{"file_id":f["id"],"changes":{"genre":"Fixture Genre"}})
        jid=self.post("/jobs/apply",{"album_ids":[aid],"fields":["genre"],"confirmed":True})["job_id"]
        # Real write_audio has modified the temporary file but the atomic write
        # and journal reconciliation are still inside the worker's operation.
        entered=threading.Event();release=threading.Event();original=operations.write_audio
        def delayed(*args,**kwargs):
            result=original(*args,**kwargs)
            entered.set()
            if not release.wait(10):raise AssertionError("checkpoint not released")
            return result
        with patch.object(operations,"write_audio",side_effect=delayed):
            t,errors=self.start_next()
            try:
                self.assertTrue(entered.wait(10))
                # Pause then Cancel is especially important: paused must not
                # trick the API into considering this active write complete.
                self.assertEqual(self.post(f"/jobs/{jid}/pause")["state"],"paused")
                self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelling")
                self.assert_cancelling(jid,1)
                self.assertEqual({p:digest(p) for p in files},before)
            finally:release.set()
            self.join_next(t,errors)
        self.assert_cancelled(jid,1,1)
        self.assertEqual(sum(digest(p)!=before[p] for p in files),1)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM journal WHERE job_id=? AND state='applied'",(jid,))["n"],1)
        self.post(f"/jobs/{jid}/retry")
        self.assertTrue(self.worker.run_next())
        self.assertEqual(self.job(jid)["state"],"completed")
        self.assertEqual(self.job(jid)["done"],2)
        self.assertTrue(all(digest(p)!=before[p] for p in files))

    def test_cancel_between_boundary_and_claim_never_starts_rename(self):
        aid,fixture=test_organizer.OrganizerTest.album(self,"albums/Fixture Artist/Fixture Album")
        _,path,original_hash=fixture[0]
        self.post("/organizer/settings",{"roots":["albums"],"rename_files":True,"rename_folders":True})
        plan=self.post("/organizer/preview",{"album_ids":[aid]})["items"][0]
        self.assertEqual(plan["state"],"ready",plan)
        jid=self.post("/organizer/apply",{"confirmed":True,"plan_ids":[plan["id"]]})["job_id"]
        entered=threading.Event();release=threading.Event();original=self.worker.continue_job
        def delayed(job_id):
            allowed=original(job_id)
            if allowed and job_id==jid:
                entered.set()
                if not release.wait(10):raise AssertionError("claim boundary not released")
            return allowed
        with patch.object(self.worker,"continue_job",side_effect=delayed),patch.object(self.worker.organizer,"apply",wraps=self.worker.organizer.apply) as apply:
            t,errors=self.start_next()
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelling")
                self.assert_cancelling(jid,0)
            finally:release.set()
            self.join_next(t,errors)
            apply.assert_not_called()
        self.assert_cancelled(jid,0,1)
        self.assertEqual(digest(path),original_hash)
        self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?",(plan["id"],))["state"],"ready")

    def test_claimed_rename_finishes_one_plan_only(self):
        a,b=[test_organizer.OrganizerTest.album(self,"albums/Fixture Artist/Fixture Album "+suffix) for suffix in ("A","B")]
        self.post("/organizer/settings",{"roots":["albums"],"rename_files":True,"rename_folders":False})
        plan_rows=self.post("/organizer/preview",{"album_ids":[a[0],b[0]]})["items"]
        self.assertEqual(len(plan_rows),2)
        self.assertTrue(all(p["state"]=="ready" for p in plan_rows),plan_rows)
        jid=self.post("/organizer/apply",{"confirmed":True,"plan_ids":[p["id"] for p in plan_rows]})["job_id"]
        entered=threading.Event();release=threading.Event();original=self.worker.organizer.apply
        def delayed(*args,**kwargs):
            result=original(*args,**kwargs)
            # Actual plan completed, but worker accounting hasn't yet finished.
            entered.set()
            if not release.wait(10):raise AssertionError("rename checkpoint not released")
            return result
        with patch.object(self.worker.organizer,"apply",side_effect=delayed) as apply:
            t,errors=self.start_next()
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelling")
                self.assert_cancelling(jid,1)
            finally:release.set()
            self.join_next(t,errors)
            self.assertEqual(apply.call_count,1)
        self.assert_cancelled(jid,1,1)
        states=[self.db.one("SELECT state FROM organization_plans WHERE id=?",(p["id"],))["state"] for p in plan_rows]
        self.assertCountEqual(states,["applied","ready"])

    def test_discovery_cancels_before_indexing_or_marking_missing(self):
        test_automation.AutomationTest.make_files(self)
        initial=self.post("/jobs/scan",{"scope":"Albums","match_after":False})["job_id"]
        self.worker.run_next()
        self.assertEqual(self.job(initial)["state"],"completed")
        old=self.db.all("SELECT path,seen_job,missing FROM files ORDER BY path")
        jid=self.post("/jobs/scan",{"scope":"Albums","match_after":False})["job_id"]
        entered=threading.Event();release=threading.Event();original=jobs.discover
        def delayed(*args,**kwargs):
            for target in original(*args,**kwargs):
                entered.set()
                if not release.wait(10):raise AssertionError("discover checkpoint not released")
                yield target
        with patch.object(jobs,"discover",side_effect=delayed):
            t,errors=self.start_next()
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelling")
                self.assert_cancelling(jid,0)
            finally:release.set()
            self.join_next(t,errors)
        row=self.job(jid)
        self.assertEqual(row["state"],"cancelled",row)
        self.assertEqual(row["running"]+row["queued"],0)
        self.assertEqual(self.db.all("SELECT path,seen_job,missing FROM files ORDER BY path"),old)

    def test_unclaimed_cancel_is_immediate_and_retryable(self):
        jid=new_job(self.db,"match",{},[1,2])
        self.assertEqual(self.post(f"/jobs/{jid}/cancel")["state"],"cancelled")
        self.assert_cancelled(jid,0,2)
        self.assertFalse(self.worker.run_next())
        self.post(f"/jobs/{jid}/retry")
        self.assertEqual(self.job(jid)["queued"],2)

    def test_restart_recovers_cancelling_and_legacy_cancelled_without_resuming(self):
        pending=new_job(self.db,"match",{},[11,12])
        legacy=new_job(self.db,"match",{},[21,22])
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE jobs SET state='cancelling',worker_active=1 WHERE id=?",(pending,))
            c.execute("UPDATE jobs SET state='cancelled' WHERE id=?",(legacy,))
            for jid in (pending,legacy):
                c.execute("UPDATE job_items SET state='running' WHERE id=(SELECT MIN(id) FROM job_items WHERE job_id=?)",(jid,))
        with patch.object(self.worker,"match") as match:
            self.worker.start()
            self.worker.stop()
            match.assert_not_called()
        for jid in (pending,legacy):
            row=self.job(jid)
            self.assertEqual(row["state"],"cancelled")
            self.assertEqual(row["worker_active"],0)
            self.assertEqual(row["running"]+row["queued"],0)
            self.assertEqual(row["cancelled_items"],2)

    def test_legacy_additive_schema_migration(self):
        path=self.base/"legacy.sqlite3"
        db=DB(path)
        with db.connect(immediate=True) as c:
            c.execute("ALTER TABLE jobs DROP COLUMN worker_active")
            c.execute("ALTER TABLE job_items DROP COLUMN result")
            c.execute("INSERT INTO jobs(kind,params,created) VALUES('scan','{}',1)")
        migrated=DB(path)
        self.assertEqual(migrated.one("SELECT worker_active FROM jobs")["worker_active"],0)
        with migrated.connect() as c:
            self.assertIn("result",{r["name"] for r in c.execute("PRAGMA table_info(job_items)")})

    def test_updater_refuses_cancelling_and_hidden_active_job(self):
        jid=new_job(self.db,"match",{},[1])
        def probe():
            return json.loads(subprocess.check_output([sys.executable,"-c",test_deploy_guard.guard.STATE_PROBE],
                         env={**os.environ,"SPDTAG_DATA_DIR":str(self.cfg.data)},text=True))
        for state,owner in (("cancelling",1),("paused",1),("cancelled",0)):
            with self.db.connect(immediate=True) as c:
                c.execute("UPDATE jobs SET state=?,worker_active=? WHERE id=?",(state,owner,jid))
                # Legacy false-cancel: running item under terminal state.
                c.execute("UPDATE job_items SET state=? WHERE job_id=?",("running" if state=="cancelled" else "cancelled",jid))
            with self.assertRaises(test_deploy_guard.guard.DeploymentError):
                test_deploy_guard.guard.assert_idle(probe())
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE job_items SET state='cancelled' WHERE job_id=?",(jid,))
        test_deploy_guard.guard.assert_idle(probe())

    def test_apply_result_counts_and_skipped_outcome_are_durable(self):
        jid=new_job(self.db,"apply",{},[1,2])
        values=[{"written_fields":1,"skipped_fields":1,"remaining_fields":2},
                {"written_fields":0,"skipped_fields":2,"remaining_fields":2}]
        with patch.object(self.worker.operations,"apply",side_effect=values):
            self.assertTrue(self.worker.run_next())
        row=self.job(jid)
        self.assertEqual(row["state"],"completed_with_skips")
        self.assertEqual((row["written_fields"],row["skipped_fields"],row["remaining_fields"]),(1,3,4))
        self.assertEqual(row["done"],2)
        self.assertEqual(row["errors"],0)
        self.assertEqual(row["worker_active"],0)
        self.assertEqual([json.loads(r["result"]) for r in self.db.all("SELECT result FROM job_items WHERE job_id=? ORDER BY id",(jid,))],values)
        self.assertEqual(self.db.one("SELECT level FROM notifications WHERE job_id=? AND action='completed_with_skips'",(jid,))["level"],"warning")
