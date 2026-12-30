"""Isolated API→worker tests. All audio is synthetic silence inside a temporary library."""
import hashlib
import io
import pathlib
import subprocess
import tempfile
import unittest
import os
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
import httpx
from PIL import Image

from fastapi.testclient import TestClient

from spdsongtag.api import create_app
from spdsongtag.automation import Automation, DEFAULT, next_scheduled, write_setting
from spdsongtag.config import Config
from spdsongtag.tags import read_audio, write_audio

RID = "00000000-0000-4000-8000-000000000001"
ARTIST = "00000000-0000-4000-8000-000000000002"
RG = "00000000-0000-4000-8000-000000000003"


def ident(n):
    return f"00000000-0000-4000-8000-{n:012d}"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class FixtureProvider:
    def __init__(self, db, cfg):
        self.searches = 0

    def close(self):
        pass

    def search_releases(self, *_):
        self.searches += 1
        return {"count": 1, "releases": [{"id": RID, "score": 100}]}

    def release(self, rid):
        credits = [{"name": "Fixture Artist", "artist": {"id": ARTIST, "name": "Fixture Artist"}}]
        tracks = [{"id": ident(100+i), "title": f"Fixture Track {i}", "position": i, "length": 1000,
                   "artist-credit": credits, "recording": {"id": ident(200+i), "title": f"Fixture Track {i}",
                                                          "length": 1000}} for i in range(1, 3)]
        return {"id": RID, "title": "Fixture Album", "artist-credit": credits, "date": "2021-01-02",
                "release-group": {"id": RG, "first-release-date": "2021", "primary-type": "Album"},
                "media": [{"position": 1, "format": "Digital Media", "tracks": tracks}]}

    def search_groups(self, *_): return {}
    def search_recordings(self, *_): return {}
    def group_releases(self, *_): return []
    def fingerprint(self, *_): return []
    def cover(self, *_): return None


class AutomationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.temp.name)
        self.root = self.base / "music"
        self.root.mkdir()
        self.cfg = Config(self.root, self.base / "data", write_enabled=True, allowed_hosts=("testserver",), mb_interval=0)
        self.app = create_app(self.cfg, provider_factory=FixtureProvider, start_worker=False)
        self.client = TestClient(self.app)
        self.worker = self.app.state.worker
        self.db = self.app.state.db
        auth = self.client.post("/api/setup", json={"username": "fixture-admin", "password": "fixture-password-123"})
        self.assertEqual(auth.status_code, 200, auth.text)
        self.headers = {"X-CSRF-Token": auth.json()["csrf"]}

    def tearDown(self):
        self.temp.cleanup()

    def make_files(self, scope="Albums"):
        album = self.root / scope / "Fixture Artist" / "Fixture Album"
        album.mkdir(parents=True)
        files = []
        for i in range(1, 3):
            p = album / f"{i:02} - Fixture Track {i}.flac"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                            "-t", "1", "-c:a", "flac", str(p)], check=True)
            with p.open("r+b") as f:
                write_audio(f, {"title": f"Fixture Track {i}", "artist": "Fixture Artist", "album": "Fixture Album",
                                "track": str(i)})
            files.append(p)
        return files

    def post(self, path, body=None, code=200):
        r = self.client.post("/api/automation" + path, json=body or {}, headers=self.headers)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def config(self, **kw):
        return {**DEFAULT, "scopes": ["Albums"], "covers_enabled": False,
                "apply_tags": True, "fields": ["release_id", "albumartist"], "confirmed": True, **kw}

    def drain(self):
        for _ in range(30):
            if not self.worker.run_next():
                return
        self.fail("automatic queue did not drain")

    def get_tags(self, path):
        with path.open("rb") as f:
            return read_audio(f)["tags"]

    def test_scoped_preview_opt_in_report_and_no_self_write_loop(self):
        selected = self.make_files()
        excluded = self.make_files("Albums/Skip")
        outside = self.make_files("Other")
        untouched = {p: sha(p) for p in excluded + outside}
        baseline = {p: sha(p) for p in selected}
        status = self.client.get("/api/automation").json()
        self.assertTrue(status["paused"])
        self.assertFalse(status["settings"]["apply_tags"])
        self.assertEqual(TestClient(self.app).get("/api/automation").status_code, 401)
        self.assertEqual(self.client.post("/api/automation", json=self.config()).status_code, 403)
        self.post("", self.config(confirmed=False), code=409)
        self.post("", self.config(apply_tags=False, excluded=["Albums/Skip"]))
        self.post("/play")
        self.post("/run")
        self.drain()
        self.assertEqual(baseline, {p: sha(p) for p in selected})
        preview = self.client.get("/api/automation").json()
        self.assertEqual(preview["report"]["matched"], 1, preview)
        self.assertEqual(preview["report"]["changed"], 0)
        self.post("", self.config(excluded=["Albums/Skip"]))
        self.post("/run")
        self.drain()
        report = self.client.get("/api/automation/report?sort=path&direction=asc").json()
        self.assertEqual(report["changed"], 2, report)
        self.assertTrue(all(x["verified_write"] for x in report["items"]))
        self.assertTrue(all(x["new"].get("release_id") == RID and not x["old"].get("release_id")
                            for x in report["items"]))
        self.assertEqual(untouched, {p: sha(p) for p in excluded + outside})
        self.assertTrue(all(self.get_tags(p)["release_id"] == RID for p in selected))
        after = {p: sha(p) for p in selected}
        searches = self.app.state.providers.searches
        self.post("/run")
        self.drain()
        self.assertEqual(after, {p: sha(p) for p in selected})
        self.assertEqual(searches, self.app.state.providers.searches)
        self.assertEqual(self.client.get("/api/automation/report").json()["changed"], 0)

    def test_pause_resume_and_policy_revocation(self):
        selected = self.make_files()
        baseline = [sha(p) for p in selected]
        self.post("", self.config())
        self.post("/play")
        self.post("/run")
        paused = self.post("/pause")
        self.assertTrue(paused["paused"])
        self.assertFalse(self.worker.run_next())
        restarted = create_app(self.cfg, provider_factory=FixtureProvider, start_worker=False)
        self.assertTrue(restarted.state.worker.automation.status()["paused"])
        self.assertEqual(baseline, [sha(p) for p in selected])
        self.post("", self.config(apply_tags=False))
        self.assertEqual(self.client.get("/api/automation").json()["last_run"]["state"], "cancelled")
        self.post("/play")
        self.post("/run")
        self.drain()
        self.assertEqual(baseline, [sha(p) for p in selected])

    def test_scheduled_cycle_and_safe_pause_boundary(self):
        selected = self.make_files()
        baseline = [sha(p) for p in selected]
        self.post("", self.config(enabled=True))
        self.post("/play")
        self.assertTrue(self.worker.run_next())   # scan, queues match
        self.assertEqual(baseline, [sha(p) for p in selected])
        self.post("/pause")
        self.assertFalse(self.worker.run_next())
        self.post("/play")
        self.drain()
        status = self.client.get("/api/automation").json()
        self.assertEqual(status["report"]["changed"], 2, status)
        self.assertIsNotNone(status["next_run"])
        self.assertFalse(self.worker.run_next())
        first = status["last_run"]["id"]
        with self.db.connect(immediate=True) as c:
            runtime = self.worker.automation.runtime(c)
            runtime["next_run"] = 0
            write_setting(c, "automation", runtime)
        self.drain()
        later = self.client.get("/api/automation").json()
        self.assertGreater(later["last_run"]["id"], first)
        self.assertEqual(later["report"]["changed"], 0)

    def test_fixed_clock_schedule_persists_manual_run_and_pause(self):
        self.make_files()
        zone = ZoneInfo("Europe/Warsaw")
        stamp = lambda day, hour, minute=0: datetime(2026, 12, day, hour, minute, tzinfo=zone).timestamp()
        with patch.dict(os.environ, {"TZ": "Europe/Warsaw"}), patch("spdsongtag.automation.now", return_value=stamp(29, 1)):
            config = self.config(enabled=True, start_time="03:30", apply_tags=False)
            for bad in ("25:00", "3:30", "03:60", None, 330):
                self.post("", {**config, "start_time": bad}, code=409)
            status = self.post("", config)
            self.assertEqual(status["next_run"], stamp(29, 3, 30))
            self.assertEqual(status["schedule_timezone"], "Europe/Warsaw")
            self.post("/play")
            self.assertFalse(self.worker.run_next())
            self.post("/run")
            self.drain()
            self.assertEqual(self.worker.automation.status()["next_run"], stamp(29, 3, 30))
            self.post("/pause")
            restarted = create_app(self.cfg, provider_factory=FixtureProvider, start_worker=False)
            self.assertEqual(restarted.state.worker.automation.status()["settings"]["start_time"], "03:30")
            self.assertTrue(restarted.state.worker.automation.status()["paused"])
        with patch.dict(os.environ, {"TZ": "Europe/Warsaw"}), patch("spdsongtag.automation.now", return_value=stamp(29, 4)):
            self.assertFalse(self.worker.run_next())
            self.post("/play")
            self.drain()
            self.assertEqual(self.worker.automation.status()["next_run"], stamp(30, 3, 30))
            self.post("", {**config, "tag_threshold": 80})
            self.assertEqual(self.worker.automation.status()["next_run"], stamp(30, 3, 30))
            self.post("", {**config, "enabled": False})
            self.assertIsNone(self.worker.automation.status()["next_run"])

    def test_clock_schedule_dst_and_missed_intervals(self):
        zone = ZoneInfo("Europe/Warsaw")
        def stamp(month, day, hour, minute=0, fold=0):
            return datetime(2026, month, day, hour, minute, tzinfo=zone, fold=fold).timestamp()
        with patch.dict(os.environ, {"TZ": "Europe/Warsaw"}):
            policy = {**DEFAULT, "enabled": True, "start_time": "02:30"}
            spring = next_scheduled(policy, stamp(3, 28, 4), stamp(3, 28, 2, 30))
            self.assertEqual(spring, stamp(3, 29, 3, 30))
            self.assertEqual(next_scheduled(policy, spring, spring), stamp(3, 30, 2, 30))
            fall = next_scheduled(policy, stamp(10, 24, 4), stamp(10, 24, 2, 30))
            self.assertEqual(fall, stamp(10, 25, 2, 30))
            self.assertEqual(next_scheduled(policy, stamp(10, 25, 2, 30, fold=1), fall), stamp(10, 26, 2, 30))
            self.assertEqual(next_scheduled({**policy, "interval_hours": 48}, stamp(12, 30, 4), stamp(12, 26, 2, 30)), datetime(2027, 1, 1, 2, 30, tzinfo=zone).timestamp())
            self.assertEqual(next_scheduled({**policy, "interval_hours": 6}, stamp(12, 29, 14), stamp(12, 29, 2, 30)), stamp(12, 29, 14, 30))

    def manual_match(self):
        r = self.client.post("/api/jobs/scan", json={"match_after": True}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        self.drain()
        album = self.db.one("SELECT * FROM albums ORDER BY id LIMIT 1")
        self.assertEqual(album["state"], "matched", album)
        return album

    def fake_cover(self):
        manager = self.app.state.covers
        buf = io.BytesIO()
        Image.new("RGB", (500, 500), "green").save(buf, format="JPEG")
        data = buf.getvalue()
        calls = []
        def response(request):
            self.assertEqual(request.url.host, "coverartarchive.org")
            self.assertIn(RID, request.url.path)
            calls.append(str(request.url))
            return httpx.Response(200, content=data)
        manager.http.close()
        manager.http = httpx.Client(transport=httpx.MockTransport(response))
        manager.save({**manager.settings(),"enabled":["caa"]})
        return calls

    def test_independent_cover_preview_then_opt_in_only_cover(self):
        files = self.make_files()
        album = self.manual_match()
        baseline = [sha(p) for p in files]
        searches = self.app.state.providers.searches
        calls = self.fake_cover()
        self.post("", self.config(match_enabled=False, apply_tags=False, covers_enabled=True))
        self.post("/play")
        self.post("/run")
        self.drain()
        report = self.client.get("/api/automation/report").json()
        self.assertEqual(report["cover_only"], 1, report)
        self.assertEqual(report["cover_selected"], 1, report)
        self.assertEqual(report["changed"], 0)
        self.assertEqual([sha(p) for p in files], baseline)
        self.assertTrue(calls)
        self.assertEqual(self.app.state.providers.searches, searches)
        self.post("", self.config(match_enabled=False, apply_tags=False, covers_enabled=True, apply_covers=True))
        self.post("/run")
        self.drain()
        report = self.client.get("/api/automation/report").json()
        self.assertEqual(report["changed"], 2, report)
        self.assertTrue(all(x["new"] == {"has_cover": True} for x in report["items"]), report)
        self.assertTrue(all(self.get_tags(p).get("has_cover") for p in files))
        self.assertTrue(all(not self.get_tags(p).get("release_id") for p in files))
        self.assertEqual(self.app.state.providers.searches, searches)
        self.assertEqual(self.db.one("SELECT selected FROM albums WHERE id=?", (album["id"],))["selected"], RID)

    def test_protected_manual_album_can_cache_art_but_never_auto_write(self):
        files = self.make_files()
        album = self.manual_match()
        f = self.db.one("SELECT id FROM files WHERE group_key=? ORDER BY id LIMIT 1", (album["group_key"],))
        r = self.client.post(f"/api/albums/{album['id']}/manual", json={"file_id": f["id"], "changes": {"title": "Owner correction"}}, headers=self.headers)
        self.assertEqual(r.status_code, 200, r.text)
        active = self.db.one("SELECT version FROM albums WHERE id=?", (album["id"],))["version"]
        baseline = [sha(p) for p in files]
        calls = self.fake_cover()
        self.post("", self.config(match_enabled=False, apply_tags=False, covers_enabled=True, apply_covers=True))
        self.post("/play")
        self.post("/run")
        self.drain()
        report = self.client.get("/api/automation/report").json()
        self.assertEqual(report["cover_review"], 1, report)
        self.assertEqual(report["changed"], 0)
        self.assertEqual([sha(p) for p in files], baseline)
        self.assertTrue(calls)
        self.assertEqual(self.db.one("SELECT version FROM albums WHERE id=?", (album["id"],))["version"], active)
        self.assertGreater(self.db.one("SELECT COUNT(*) AS n FROM cover_candidates")["n"],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM cover_candidates WHERE chosen=1")["n"],0)

    def test_threshold_75_inclusive_and_margin(self):
        candidate = {"id": "test", "score": 75, "coherent": True, "coverage": 1,
                     "complete": True, "auto_eligible": True}
        self.assertTrue(Automation.qualifies([candidate], DEFAULT))
        self.assertFalse(Automation.qualifies([{**candidate, "score": 74}], DEFAULT))
        self.assertTrue(Automation.qualifies([{**candidate, "score": 76}], DEFAULT))
        self.assertFalse(Automation.qualifies([candidate, {**candidate, "id": "other", "score": 74}], DEFAULT))
        self.assertFalse(Automation.qualifies([candidate, {**candidate, "id": "other"}], {**DEFAULT, "margin": 0}))
        self.assertFalse(Automation.qualifies([{**candidate, "matching_truncated": True}], DEFAULT))
        self.assertFalse(Automation.qualifies([{**candidate, "release_conflict": True}], DEFAULT))

    def test_read_only_and_invalid_scope(self):
        self.make_files()
        self.post("", self.config(scopes=[]), code=409)
        self.post("", self.config(scopes=["", "Albums"]), code=409)
        self.post("", self.config(scopes=["../Albums"]), code=409)
        self.post("", self.config(scopes=[".", "Albums"]), code=409)
        self.post("", self.config(excluded=["Albums"]), code=409)
        ro = create_app(Config(self.root, self.base / "rodata", write_enabled=False, allowed_hosts=("testserver",)),
                        provider_factory=FixtureProvider, start_worker=False)
        with self.assertRaisesRegex(Exception, "write_disabled"):
            ro.state.worker.automation.save(self.config())


if __name__ == "__main__":
    unittest.main()
