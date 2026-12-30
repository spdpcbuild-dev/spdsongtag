"""API/worker regressions for damaged-file isolation, durable backoff and safe upgrade.

Only synthetic silence, temporary paths, and mocked provider responses are used.
"""
import errno
import shutil
import time
import unittest
from unittest.mock import patch

import test_automation as fixture
from spdsongtag.api import create_app
from spdsongtag.db import dumps, loads, now
from spdsongtag.providers import ProviderDeferred
from spdsongtag.tags import HINT_VERSION


class AutomationResilienceTest(unittest.TestCase):
    # Reuse the fixture through bound methods rather than inheriting the older
    # test methods (which would register and execute those tests twice).
    setUp = fixture.AutomationTest.setUp
    tearDown = fixture.AutomationTest.tearDown
    make_files = fixture.AutomationTest.make_files
    config = fixture.AutomationTest.config
    get_tags = fixture.AutomationTest.get_tags
    post = fixture.AutomationTest.post
    drain = fixture.AutomationTest.drain
    manual_match = fixture.AutomationTest.manual_match
    fake_cover = fixture.AutomationTest.fake_cover

    def start_cycle(self, **kw):
        self.post("",self.config(**kw))
        self.post("/play")
        return self.post("/run")["last_run"]["id"]

    def report(self,category=None,run=None,limit=25,page=1):
        params={"limit":limit,"page":page}
        if category:params["category"]=category
        if run:params["run_id"]=run
        result=self.client.get("/api/automation/report",params=params)
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def test_isolated_invalid_file_does_not_block_healthy_album(self):
        files=self.make_files()
        broken=self.root/"Albums"/"Damaged"/"bad.mp3"
        broken.parent.mkdir(parents=True)
        broken.write_bytes(b"synthetic unreadable audio bytes")
        run=self.start_cycle()
        self.drain()
        report=self.report(run=run)
        self.assertEqual(report["matched"],1,report)
        self.assertEqual(report["changed"],2,report)
        self.assertGreaterEqual(report["errors"],1,report)
        self.assertTrue(all(self.get_tags(p)["release_id"]==fixture.RID for p in files))
        self.assertEqual(broken.read_bytes(),b"synthetic unreadable audio bytes")
        for cat in ("matched","review","cover_selected","changed","skipped","errors"):
            detail=self.report(cat,run=run,limit=1)
            self.assertEqual(detail["total"],report[cat],(cat,detail))
            self.assertLessEqual(len(detail["items"]),1)
        error=self.report("errors",run=run)["items"][0]
        self.assertEqual(error["path"],str(broken.relative_to(self.root)))
        self.assertIn(error["error"],("unsupported_audio","audio_parse_error","audio_format_mismatch"))
        self.assertIsInstance(error["job_id"],int)
        second=self.report("changed",run=run,limit=1,page=2)
        self.assertEqual(second["total"],2)
        self.assertTrue(second["items"][0]["verified_write"])
        self.assertNotEqual(second["items"][0]["id"],self.report("changed",run=run,limit=1)["items"][0]["id"])

    def test_invalid_unindexed_track_inside_album_blocks_only_its_writes(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        broken=files[0].parent/"03 - corrupt.flac"
        broken.write_bytes(b"synthetic invalid FLAC")
        run=self.start_cycle()
        self.drain()
        report=self.report(run=run)
        self.assertEqual(report["matched"],0,report)
        self.assertEqual(report["review"],1,report)
        self.assertEqual(report["changed"],0,report)
        self.assertEqual([fixture.sha(p) for p in files],hashes)
        self.assertEqual(self.app.state.providers.searches,0)
        row=self.report("review",run=run)["items"][0]
        self.assertEqual(row["reason"],"scan_album_incomplete")
        self.assertIsInstance(row["album_id"],int)

    def test_storage_io_failure_invalidates_entire_scan_scope(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        original=self.worker.scan

        def failing(jid,relative,incremental=False):
            if relative.endswith(files[0].name):
                raise OSError(errno.EIO,"fixture I/O failure")
            return original(jid,relative,incremental)

        run=self.start_cycle()
        with patch.object(self.worker,"scan",side_effect=failing):
            self.drain()
        report=self.report(run=run)
        self.assertEqual(report["matched"],0,report)
        self.assertEqual(report["changed"],0,report)
        self.assertEqual([fixture.sha(p) for p in files],hashes)
        errors=self.report("errors",run=run)
        self.assertEqual(errors["total"],report["errors"])
        self.assertIn("scan_scope_unavailable",{r["reason"] for r in errors["items"]})
        self.assertIn("filesystem_error",{r["reason"] for r in errors["items"]})

    def test_replaced_scope_after_match_prevents_any_apply(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        run=self.start_cycle()
        self.assertTrue(self.worker.run_next())  # scan
        self.assertTrue(self.worker.run_next())  # match queues apply
        former=self.base/"detached"
        self.root.rename(former)
        self.root.mkdir()
        (self.root/"Albums").mkdir()
        self.drain()
        report=self.report(run=run)
        self.assertEqual(report["matched"],1,report)
        self.assertEqual(report["changed"],0,report)
        self.assertGreater(report["errors"],0,report)
        self.assertEqual([fixture.sha(former/p.relative_to(self.root)) for p in files],hashes)

    def test_added_album_track_before_apply_prevents_stale_write(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        run=self.start_cycle()
        self.assertTrue(self.worker.run_next())
        self.assertTrue(self.worker.run_next())
        (files[0].parent/"late-added.flac").write_bytes(b"synthetic unknown late addition")
        self.drain()
        report=self.report(run=run)
        self.assertEqual(report["changed"],0,report)
        self.assertEqual([fixture.sha(p) for p in files],hashes)
        self.assertIn("scan_album_incomplete",{r["reason"] for r in self.report("errors",run=run)["items"]})

    def test_provider_backoff_requeues_exact_item_and_survives_restart(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        run=self.start_cycle()
        self.assertTrue(self.worker.run_next())
        fake=self.app.state.providers
        with patch.object(fake,"search_releases",side_effect=ProviderDeferred("mb",now()+90,"provider_rate_limited")) as lookup:
            self.assertTrue(self.worker.run_next())
            self.assertEqual(lookup.call_count,1)
            for _ in range(3):self.assertFalse(self.worker.run_next())
            self.assertEqual(lookup.call_count,1)
        state=self.client.get("/api/automation").json()
        self.assertEqual(state["state"],"waiting_provider")
        self.assertEqual(state["last_run"]["state"],"waiting_provider")
        self.assertEqual(state["report"]["errors"],0)
        self.assertEqual([fixture.sha(p) for p in files],hashes)
        deferred=state["active_jobs"][0]
        self.assertGreater(deferred["retry_at"],now())
        self.assertEqual(deferred["retry_service"],"mb")
        self.assertEqual(deferred["message"],"provider_rate_limited")
        self.assertEqual(deferred["queued"],1)
        retry_job=deferred["id"]

        restarted=create_app(self.cfg,provider_factory=fixture.FixtureProvider,start_worker=False)
        new_worker=restarted.state.worker
        self.assertFalse(new_worker.run_next())
        with self.db.connect(immediate=True) as c:
            params=loads(c.execute("SELECT params FROM jobs WHERE id=?",(retry_job,)).fetchone()[0],{})
            params["_retry_at"]=now()-1
            c.execute("UPDATE jobs SET params=? WHERE id=?",(dumps(params),retry_job))
        for _ in range(20):
            if not new_worker.run_next():break
        else:self.fail("resumed queue did not drain")
        final=self.report(run=run)
        self.assertEqual(final["changed"],2,final)
        self.assertEqual(final["errors"],0,final)
        self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?",(retry_job,))["state"],"completed")
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM automation_runs")["n"],1)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM job_items WHERE job_id=?",(retry_job,))["n"],1)

    def test_skipped_noop_category_and_cover_selection(self):
        files=self.make_files()
        run=self.start_cycle(fields=["title"])
        self.drain()
        report=self.report(run=run)
        self.assertEqual(report["changed"],0)
        self.assertEqual(report["no_changes"],2)
        skipped=self.report("skipped",run=run)
        self.assertEqual(skipped["total"],report["skipped"])
        self.assertEqual({r["reason"] for r in skipped["items"]},{"no_changes"})
        calls=self.fake_cover()
        self.post("",self.config(apply_tags=False,covers_enabled=True))
        cover_run=self.post("/run")["last_run"]["id"]
        self.drain()
        cover=self.report("cover_selected",run=cover_run)
        self.assertEqual(cover["total"],1,cover)
        self.assertEqual(cover["total"],cover["cover_selected"])
        self.assertEqual(cover["items"][0]["source"],"caa")
        self.assertTrue(calls)

    def test_legacy_activation_pauses_and_retires_stale_apply_once(self):
        files=self.make_files()
        hashes=[fixture.sha(p) for p in files]
        run=self.start_cycle()
        self.assertTrue(self.worker.run_next())
        self.assertTrue(self.worker.run_next())
        stale=self.db.one("SELECT id FROM jobs WHERE kind='apply' AND state='queued'")["id"]
        with self.db.connect(immediate=True) as c:
            c.execute("DELETE FROM automation_scan_stamps")
            c.execute("DELETE FROM settings WHERE key='automation_scan_safety_version'")
        restarted=create_app(self.cfg,provider_factory=fixture.FixtureProvider,start_worker=False)
        new_worker=restarted.state.worker
        state=new_worker.automation.status()
        self.assertTrue(state["paused"])
        self.assertFalse(new_worker.run_next())
        self.assertEqual(self.db.one("SELECT state,message FROM jobs WHERE id=?",(stale,)),
                         {"state":"cancelled","message":"automation_scan_revalidation_required"})
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM job_items WHERE job_id=?",(stale,))["n"],2)
        self.assertEqual([fixture.sha(p) for p in files],hashes)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM automation_runs")["n"],1)
        self.assertEqual(new_worker.automation.report(run)["matched"],1)
        new_worker.automation.control("play")
        run2=new_worker.automation.control("run")["last_run"]["id"]
        # A later restart cannot force the owner's deliberate resumed state to Pause.
        again=create_app(self.cfg,provider_factory=fixture.FixtureProvider,start_worker=False).state.worker
        self.assertFalse(again.automation.status()["paused"])
        for _ in range(20):
            if not again.run_next():break
        else:self.fail("fresh validated queue did not drain")
        self.assertEqual(again.automation.report(run2)["changed"],2)

    def test_legacy_untouched_scan_is_preserved_but_paused(self):
        self.make_files()
        self.start_cycle(apply_tags=False)
        jid=self.db.one("SELECT id FROM jobs WHERE kind='scan' AND state='queued'")["id"]
        with self.db.connect() as c:c.execute("DELETE FROM settings WHERE key='automation_scan_safety_version'")
        restarted=create_app(self.cfg,provider_factory=fixture.FixtureProvider,start_worker=False)
        w=restarted.state.worker
        self.assertTrue(w.automation.status()["paused"])
        self.assertFalse(w.run_next())
        self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?",(jid,))["state"],"queued")
        w.automation.control("play")
        for _ in range(20):
            if not w.run_next():break
        else:self.fail("preserved scan did not drain")
        self.assertEqual(w.automation.report()["matched"],1)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM automation_runs")["n"],1)

    def test_stat_matching_v2_rows_regroup_without_rereading_healthy_audio(self):
        files=self.make_files()
        self.client.post("/api/jobs/scan",json={"match_after":False},headers=self.headers).raise_for_status()
        self.drain()
        with self.db.connect(immediate=True) as c:
            indexed=[dict(r) for r in c.execute("SELECT * FROM files")]
            for f in indexed:
                key="file:"+f["path"]
                old=loads(f["hint"],{})
                old.update(version=2,group_key=key)
                c.execute("INSERT INTO albums(group_key,folder,title,artist,updated) VALUES(?,?,?,?,?)",
                          (key,f["folder"],"old fixture track","fixture",now()))
                c.execute("UPDATE files SET group_key=?,hint=? WHERE id=?",(key,dumps(old),f["id"]))
        run=self.start_cycle(apply_tags=False)
        with patch("spdsongtag.jobs.digest_file",side_effect=AssertionError("unexpected full hash")), \
             patch("spdsongtag.jobs.read_audio",side_effect=AssertionError("unexpected parse")):
            self.assertTrue(self.worker.run_next())
        self.drain()
        self.assertEqual(self.report(run=run)["matched"],1)
        indexed=self.db.all("SELECT group_key,hint FROM files")
        self.assertEqual(len({x["group_key"] for x in indexed}),1,indexed)
        self.assertTrue(all(loads(x["hint"],{})["version"]==HINT_VERSION for x in indexed))
        dashboard=self.client.get("/api/dashboard").json()
        self.assertEqual(dashboard["albums"],1,dashboard)
        self.assertEqual(dashboard["files"],2)

    def check_explicit_release_survives_new_album_member(self,legacy=False):
        first,second=self.make_files()
        parked=self.base/"parked.flac"
        shutil.move(second,parked)
        self.client.post("/api/jobs/scan",json={"match_after":True},headers=self.headers).raise_for_status()
        self.drain()
        album=self.db.one("SELECT * FROM albums ORDER BY id LIMIT 1")
        self.assertIn(fixture.RID,[x["id"] for x in loads(album["candidates"],[])])
        self.client.post(f"/api/albums/{album['id']}/choose",json={"release_id":fixture.RID},headers=self.headers).raise_for_status()
        active=self.db.one("SELECT version FROM albums WHERE id=?",(album["id"],))["version"]
        if legacy:
            # Simulate the original database: user chose a release (source
            # MusicBrainz, state selected) before ownership markers existed.
            with self.db.connect(immediate=True) as c:
                c.execute("DELETE FROM automation_owner_selections")
                c.execute("DELETE FROM settings WHERE key='automation_owner_selection_version'")
            self.app=create_app(self.cfg,provider_factory=fixture.FixtureProvider,start_worker=False)
            cookies=self.client.cookies
            self.client=fixture.TestClient(self.app)
            self.client.cookies.update(cookies)
            self.worker=self.app.state.worker
            self.db=self.app.state.db
        with self.db.connect() as c:
            self.assertTrue(self.worker.automation.protected(c,album["id"]))
        before=fixture.sha(first)
        shutil.move(parked,second)
        second_before=fixture.sha(second)
        run=self.start_cycle()
        self.drain()
        self.assertEqual(self.report(run=run)["changed"],0)
        self.assertEqual(self.report(run=run)["matched"],0)
        self.assertEqual(fixture.sha(first),before)
        self.assertEqual(fixture.sha(second),second_before)
        current=self.db.one("SELECT state,version,selected FROM albums WHERE id=?",(album["id"],))
        self.assertEqual(current,{"state":"pending","version":None,"selected":fixture.RID})
        self.assertIsNotNone(self.db.one("SELECT id FROM proposals WHERE version=?",(active,)))
        with self.db.connect() as c:
            self.assertTrue(self.worker.automation.protected(c,album["id"]))

    def test_explicit_release_selection_survives_new_album_member(self):
        self.check_explicit_release_survives_new_album_member()

    def test_legacy_explicit_release_selection_survives_new_album_member(self):
        self.check_explicit_release_survives_new_album_member(legacy=True)

    def test_v2_manual_selection_and_proposal_version_are_preserved(self):
        self.make_files()
        album=self.manual_match()
        f=self.db.one("SELECT * FROM files WHERE group_key=? ORDER BY id LIMIT 1",(album["group_key"],))
        self.client.post(f"/api/albums/{album['id']}/manual",json={"file_id":f["id"],"changes":{"title":"Owner choice"}},
                         headers=self.headers).raise_for_status()
        version=self.db.one("SELECT version FROM albums WHERE id=?",(album["id"],))["version"]
        with self.db.connect(immediate=True) as c:
            for row in c.execute("SELECT id,hint FROM files"):
                h=loads(row["hint"],{});h["version"]=2
                c.execute("UPDATE files SET hint=? WHERE id=?",(dumps(h),row["id"]))
        run=self.start_cycle()
        self.drain()
        self.assertEqual(self.report(run=run)["changed"],0)
        self.assertEqual(self.db.one("SELECT version,state FROM albums WHERE id=?",(album["id"],)),
                         {"version":version,"state":"selected"})


if __name__=="__main__":
    unittest.main()
