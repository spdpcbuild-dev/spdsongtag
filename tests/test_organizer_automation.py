"""Scheduled renaming of recognized albums: generated silence in a temporary library only."""
import importlib.util
import pathlib
import unittest
from dataclasses import replace
from unittest.mock import patch

from fastapi.testclient import TestClient

import test_organizer
from test_automation import FixtureProvider
from spdsongtag.api import create_app
from spdsongtag.automation import write_setting
from spdsongtag.db import now
from spdsongtag.filesystem import SafetyError
from spdsongtag.jobs import Worker, new_job
from spdsongtag.organizer_automation import KEY

NEW = "albums/Fixture Artist/FIXTURE ARTIST - 2020 - Fixture Album"


class OrganizerAutomationTest(unittest.TestCase):
    setUpBase = test_organizer.OrganizerTest.setUp
    tearDown = test_organizer.OrganizerTest.tearDown
    album = test_organizer.OrganizerTest.album

    def setUp(self):
        self.setUpBase()
        self.start()

    def start(self):
        self.worker = Worker(self.db, self.cfg, FixtureProvider(self.db, self.cfg))
        self.auto = self.worker.organizer_automation

    def save(self, **kwargs):
        return self.auto.save({"scopes": ["albums"], "apply": True, "confirmed": True, **kwargs})

    def drain(self):
        for _ in range(20):
            if not self.worker.run_next():
                return
        self.fail("worker did not become idle")

    def cycle(self):
        self.auto.control("run")
        self.drain()
        return self.auto.report()

    def due(self):
        with self.db.connect() as c:
            runtime = self.auto.runtime(c)
            runtime["next_run"] = now() - 1
            write_setting(c, KEY, runtime)

    def test_defaults_are_off_and_writes_need_confirmation_and_explicit_scope(self):
        status = self.auto.status()
        self.assertEqual((status["settings"]["enabled"], status["settings"]["apply"], status["paused"]), (False, False, True))
        for values, error in (({"enabled": True}, "select_scope"), ({"scopes": ["."]}, "invalid_scope"),
                              ({"scopes": ["albums"], "apply": True}, "confirmation_required"),
                              ({"scopes": ["albums"], "excluded": ["mix"]}, "exclusion_outside_scope"),
                              ({"scopes": ["albums"], "threshold": 74}, "invalid_automation_settings"),
                              ({"start_time": "24:00"}, "invalid_automation_settings"),
                              ({"interval_hours": 0}, "invalid_automation_settings"),
                              ({"unknown": 1}, "invalid_automation_settings"),
                              ({"scopes": ["albums"], "enabled": True, "rename_files": False, "rename_folders": False}, "organization_disabled")):
            with self.subTest(values), self.assertRaisesRegex(SafetyError, error):
                self.auto.save(values)
        self.auto.cfg = replace(self.cfg, write_enabled=False)
        with self.assertRaisesRegex(SafetyError, "write_disabled"):
            self.save()
        with self.assertRaisesRegex(SafetyError, "automation_paused"):
            self.auto.control("run")

    def test_renames_recognized_album_then_keeps_it_without_rehashing(self):
        aid, files = self.album()
        pending, other = self.album("albums/Fixture Artist/Pending")
        outside, far = self.album("mix/Outside")
        with self.db.connect() as c:
            c.execute("UPDATE albums SET state='review' WHERE id=?", (pending,))
        self.save()
        self.auto.control("play")
        report = self.cycle()
        self.assertEqual([report[k] for k in ("changed", "planned", "unchanged", "skipped", "errors")], [1, 0, 0, 0, 0])
        target = self.root / NEW / "FIXTURE ARTIST - 01 - Fixture Track.flac"
        self.assertEqual(test_organizer.sha(target), files[0][2])
        self.assertTrue(other[0][1].exists() and far[0][1].exists())
        self.assertEqual({c["field"] for c in report["items"][0]["changes"]}, {"folder", "file"})
        self.assertEqual(self.db.one("SELECT folder FROM albums WHERE id=?", (aid,))["folder"], NEW)
        with patch.object(self.worker.organizer, "_plan", side_effect=AssertionError("rehash")):
            self.assertEqual(self.cycle()["unchanged"], 1)

    def test_preview_mode_reports_without_touching_files_or_plans(self):
        _, files = self.album()
        self.save(apply=False)
        self.auto.control("play")
        report = self.cycle()
        self.assertEqual(report["planned"], 1)
        item = self.auto.report(category="planned")["items"][0]
        self.assertEqual(item["changes"][0]["after"], NEW)
        self.assertFalse(item["verified_write"])
        self.assertTrue(files[0][1].exists())
        self.assertIsNone(self.db.one("SELECT 1 FROM organization_plans"))

    def test_undo_outside_manual_scope_is_possible_and_is_not_redone(self):
        aid, files = self.album()
        self.save()
        self.auto.control("play")
        self.cycle()
        plan = self.db.one("SELECT id FROM organization_plans WHERE state='applied'")["id"]
        new_job(self.db, "organize_undo", {"confirmed": True}, [plan])
        self.drain()
        self.assertTrue(files[0][1].exists())
        self.assertEqual(self.cycle()["skipped"], 1)
        self.assertEqual(self.auto.report(category="skipped")["items"][0]["reason"], "rename_undo_protected")
        self.assertTrue(files[0][1].exists())

    def test_threshold_deferred_and_collision_are_not_renamed(self):
        low, low_files = self.album("albums/Fixture Artist/Low")
        deferred, deferred_files = self.album("albums/Fixture Artist/Deferred")
        taken, taken_files = self.album("albums/A/Taken")
        (self.root / "albums/A/FIXTURE ARTIST - 2020 - Fixture Album").mkdir()
        with self.db.connect() as c:
            c.execute("UPDATE albums SET score=80 WHERE id=?", (low,))
            c.execute("UPDATE albums SET deferred=1 WHERE id=?", (deferred,))
        self.save(threshold=90)
        self.auto.control("play")
        self.cycle()
        reasons = {i["album_id"]: i["reason"] for i in self.auto.report(category="skipped")["items"]}
        self.assertEqual(reasons, {low: "below_threshold", taken: "name_collision"})
        self.assertTrue(all(f[0][1].exists() for f in (low_files, deferred_files, taken_files)))

    def test_schedule_waits_for_other_work_and_pause_survives_restart(self):
        _, files = self.album()
        self.save(enabled=True, start_time="03:30")
        self.assertGreater(self.auto.status()["next_run"], now())
        self.auto.control("play")
        self.drain()
        self.assertIsNone(self.auto.status()["last_run"])
        self.due()
        scan = new_job(self.db, "scan", {"automation_run": 1, "scope": ""})
        self.assertEqual(self.auto.status()["state"], "waiting_jobs")
        with self.db.connect(immediate=True) as c:
            self.auto.tick(c)
            self.assertIsNone(c.execute("SELECT 1 FROM jobs WHERE kind='auto_organize'").fetchone())
            c.execute("UPDATE jobs SET state='cancelled' WHERE id=?", (scan,))
            self.auto.tick(c)
            self.assertIsNotNone(c.execute("SELECT 1 FROM jobs WHERE kind='auto_organize'").fetchone())
        self.assertGreater(self.auto.status()["next_run"], now())
        self.auto.control("pause")
        self.start()
        self.drain()
        self.assertEqual(self.auto.status()["state"], "paused")
        self.assertTrue(files[0][1].exists())
        # A frozen rename cycle must not hold back scheduled recognition.
        with self.db.connect(immediate=True) as c:
            write_setting(c, "automation", {"settings": {"enabled": True, "scopes": ["albums"]}, "revision": "r",
                                            "paused": False, "next_run": now()-1})
            self.worker.automation.tick(c)
            self.assertIsNotNone(c.execute("SELECT 1 FROM jobs WHERE kind='scan' AND state='queued'").fetchone())
            c.execute("UPDATE jobs SET state='cancelled' WHERE kind='scan'")
            write_setting(c, "automation", {})
        self.auto.control("play")
        self.drain()
        self.assertFalse(files[0][1].exists())

    def test_changed_policy_or_template_cancels_queued_cycle(self):
        _, files = self.album()
        for change in (lambda: self.save(rename_files=False),
                       lambda: self.worker.organizer.save({"folder_template": "{album}"})):
            self.save(rename_files=True)
            self.auto.control("play")
            self.auto.control("run")
            change()
            self.drain()
            self.assertEqual(self.auto.status()["last_run"]["state"], "cancelled")
            self.assertTrue(files[0][1].exists())

    def test_policy_revoked_during_rename_rolls_the_album_back(self):
        _, files = self.album()
        self.save()
        self.auto.control("play")
        move, calls = self.worker.organizer._move, []
        def revoke(step):
            move(step)
            calls.append(step)
            if len(calls) == 1:
                self.auto.save({"apply": False})
        with patch.object(self.worker.organizer, "_move", side_effect=revoke):
            self.cycle()
        self.assertTrue(files[0][1].exists())
        self.assertEqual(self.db.one("SELECT state FROM organization_plans")["state"], "failed")
        self.assertEqual(self.auto.status()["last_run"]["state"], "cancelled")

    def test_api_settings_report_retry_and_notification(self):
        _, files = self.album()
        app = create_app(replace(self.cfg, allowed_hosts=("testserver",)), provider_factory=FixtureProvider, start_worker=False)
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/organizer/automation").status_code, 401)
            self.assertEqual(client.get("/api/organizer/automation/report").status_code, 401)
            setup = client.post("/api/setup", json={"username": "fixture-admin", "password": "fixture-password-123"})
            headers = {"X-CSRF-Token": setup.json()["csrf"]}
            body = {"scopes": ["albums"], "apply": True, "confirmed": True}
            self.assertEqual(client.post("/api/organizer/automation", json=body).status_code, 403)
            saved = client.post("/api/organizer/automation", headers=headers, json=body)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertIn("folder_template", saved.json()["templates"])
            client.post("/api/organizer/automation/play", headers=headers, json={})
            started = client.post("/api/organizer/automation/run", headers=headers, json={}).json()
            busy = client.post("/api/organizer/automation/run", headers=headers, json={})
            self.assertEqual(busy.json()["detail"], "automation_busy")
            files[0][1].write_bytes(files[0][1].read_bytes() + b"changed outside")
            self.drain()
            jid = started["active_jobs"][0]["id"]
            report = client.get(f"/api/organizer/automation/report?run_id={jid}&category=skipped").json()
            self.assertEqual(report["items"][0]["reason"], "changed_file")
            self.assertEqual(client.get("/api/jobs?sort=current").json()["items"][0]["kind"], "auto_organize")
            with self.db.connect() as c:
                c.execute("UPDATE jobs SET state='failed' WHERE id=?", (jid,))
            retry = client.post(f"/api/jobs/{jid}/retry", headers=headers, json={})
            self.assertEqual(retry.json()["detail"], "automation_retry_requires_run")
            self.assertEqual(client.get("/api/organizer/automation/report?category=errors").json()["total"], 1)
            kinds = {(r["category"], r["kind"]) for r in self.db.all("SELECT category,kind FROM notifications")}
            self.assertIn(("organizer", "organize"), kinds)
            self.assertNotIn(("other", "other"), kinds)

    def test_upgrade_helper_pauses_both_automations_and_cancels_the_cycle(self):
        path = pathlib.Path(__file__).parents[1] / "docs/drain-existing-beta.py"
        spec = importlib.util.spec_from_file_location("drain_existing_beta", path)
        drain = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(drain)
        with self.db.connect() as c:
            write_setting(c, "password_hash", "fixture")
            c.execute("DELETE FROM settings WHERE key=?", (KEY,))
        drain.cancel_pending(self.db)
        with self.db.connect() as c:  # 0.7.7 databases have no second automation: nothing is invented
            self.assertIsNone(c.execute("SELECT 1 FROM settings WHERE key=?", (KEY,)).fetchone())
            self.assertTrue(drain.snapshot(c)[2])
        self.album()
        self.save(enabled=True)
        self.auto.control("play")
        with self.db.connect() as c:
            self.assertFalse(drain.snapshot(c)[2])
        self.auto.control("run")
        targets = drain.cancel_pending(self.db)
        self.assertEqual(len(targets), 1)
        with self.db.connect() as c:
            jobs, _, paused = drain.snapshot(c)
            self.assertTrue(paused)
            self.assertLessEqual(set(jobs.values()), {"cancelling"})
        self.drain()
        with self.db.connect() as c:
            jobs, counts, _ = drain.snapshot(c)
        self.assertEqual((jobs, any(counts)), ({}, False))


if __name__ == "__main__":
    unittest.main()
