"""Organizer tests use generated audio only, isolated from any real library."""
import hashlib
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from dataclasses import replace
from types import SimpleNamespace
from fastapi.testclient import TestClient

from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import DB, dumps, loads, now
from spdsongtag.filesystem import SafetyError
from spdsongtag.organizer import DEFAULT_FILE, DEFAULT_FOLDER, Organizer
from spdsongtag.tags import infer, read_audio, write_audio

RID = "00000000-0000-4000-8000-000000000001"
ARTIST = "00000000-0000-4000-8000-000000000002"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class OrganizerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.temp.name)
        self.root = self.base / "library"
        self.root.mkdir()
        (self.root / "albums").mkdir()
        (self.root / "mix").mkdir()
        self.cfg = Config(self.root, self.base / "data", write_enabled=True)
        self.db = DB(self.cfg.data / "spdsongtag.sqlite3")
        self.org = Organizer(self.db, self.cfg)

    def tearDown(self):
        self.temp.cleanup()

    def settings(self, **kwargs):
        return self.org.save({"roots": ["albums"], "excluded": [], "rename_files": True, "rename_folders": True, **kwargs})

    def album(self, relative="albums/Fixture Artist/Fixture Album", tracks=None, types=None):
        folder = self.root / relative
        folder.mkdir(parents=True)
        tracks = tracks or [("01 - old.flac", 1, 1, 1, "Fixture Track", "")]
        files, mappings = [], []
        group = None
        for seq, (name, disc, total, track, title, guest) in enumerate(tracks, 1):
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            codec = "flac" if p.suffix.lower() == ".flac" else "libmp3lame"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                            "-t", "0.12", "-c:a", codec, str(p)], check=True)
            tags = {"artist": "Fixture Artist", "albumartist": "Fixture Artist", "album": "Fixture Album",
                    "title": title, "disc": str(disc), "disctotal": str(total), "track": str(track)}
            with p.open("r+b") as f:
                write_audio(f, tags)
            with p.open("rb") as f:
                info = read_audio(f)
            relative_file = str(p.relative_to(self.root))
            hint = infer(relative_file, info["tags"])
            group = group or hint["group_key"]
            # Folder-confirmed release fixture. Simulate an existing complete matched group.
            hint["group_key"] = group
            st = p.stat()
            digest = sha(p)
            with self.db.connect() as c:
                fid = c.execute("""INSERT INTO files(path,folder,group_key,tags,hint,format,length,bitrate,size,mtime_ns,device,inode,digest,missing,scanned)
                                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                                (relative_file, hint["folder"], group, dumps(info["tags"]), dumps(hint), info["format"], info["length"],
                                 info["bitrate"], st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino, digest, now())).lastrowid
            artist = "Fixture Artist" + (" feat. " + guest if guest else "")
            mappings.append({"file_id": fid, "quality": 1.0,
                             "track": {"artist": artist, "mainartist": "Fixture Artist", "guest": guest, "title": title,
                                       "disc": disc, "disctotal": total, "track": track,
                                       "recording_id": f"recording-{seq}"}})
            files.append((fid, p, digest))
        candidate = {"id": RID, "artist": "Fixture Artist", "albumartist_id": ARTIST,
                     "title": "Fixture Album", "originaldate": "2020", "date": "2024-01-02",
                     "release_group_types": types if types is not None else ["Album"],
                     "coverage": 1, "complete": True, "score": 100, "id_conflict": False, "mapping": mappings}
        with self.db.connect() as c:
            aid = c.execute("""INSERT INTO albums(group_key,folder,title,artist,state,score,candidates,selected,version,updated)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (group, relative, "Fixture Album", "Fixture Artist", "matched", 100, dumps([candidate]), RID, "fixture-version", now())).lastrowid
        return aid, files

    def preview(self, aid):
        return self.org.preview([aid])["items"][0]

    def test_recent_confirmed_album_filter_and_global_preview_sorts(self):
        older, _ = self.album("albums/Fixture Artist/Alpha")
        latest, _ = self.album("albums/Fixture Artist/Zulu",
            tracks=[("01.flac",1,1,1,"First",""),("02.flac",1,1,2,"Second","")])
        pending, _ = self.album("albums/Fixture Artist/Middle")
        self.settings()
        with self.db.connect() as c:
            c.execute("UPDATE albums SET state='applied',updated=200 WHERE id=?", (latest,))
            c.execute("UPDATE albums SET updated=100 WHERE id=?", (older,))
            c.execute("UPDATE albums SET state='pending',selected=NULL,version=NULL,updated=300 WHERE id=?", (pending,))
        recent = self.org.preview(sort="recent",direction="desc",matched_only=True,limit=1)
        self.assertEqual(recent["total"], 2)
        self.assertEqual(recent["items"][0]["album_id"], latest)
        self.assertEqual(recent["items"][0]["matched_at"], 200)
        self.assertEqual(self.org.preview(sort="recent",direction="desc",matched_only=True,limit=1,page=2)["items"][0]["album_id"],older)
        self.assertEqual(self.org.preview(sort="folder",direction="asc",matched_only=True,limit=1)["items"][0]["album_id"],older)
        self.assertEqual(self.org.preview(sort="indexed_files",direction="desc",matched_only=True,limit=1)["items"][0]["album_id"],latest)
        self.assertEqual(self.org.preview(sort="file_changes",direction="desc",matched_only=True,limit=1)["items"][0]["album_id"],latest)
        self.assertEqual(self.org.preview(sort="file_changes",direction="asc",matched_only=True,limit=1)["items"][0]["album_id"],older)
        unfiltered=self.org.preview(sort="state",direction="asc",limit=1,page=3)
        self.assertEqual(unfiltered["total"],3)
        self.assertEqual(unfiltered["items"][0]["album_id"],pending)
        self.assertEqual(unfiltered["items"][0]["state"],"skipped")

    def test_background_outcome_sort_is_global_and_cached(self):
        import time
        older, _ = self.album("albums/Fixture Artist/Alpha")
        latest, _ = self.album("albums/Fixture Artist/Zulu",
            tracks=[("01.flac",1,1,1,"First",""),("02.flac",1,1,2,"Second","")])
        self.settings()
        with patch.object(self.org,"_plan",wraps=self.org._plan) as spy:
            for _ in range(100):
                first=self.org.preview(sort="file_changes",direction="desc",matched_only=True,limit=1,background_sort=True)
                if not first.get("sorting"):
                    break
                time.sleep(.05)
            self.assertFalse(first.get("sorting"))
            self.assertEqual(first["items"][0]["album_id"],latest)
            before=spy.call_count
            second=self.org.preview(sort="file_changes",direction="desc",matched_only=True,limit=1,page=2,background_sort=True)
            self.assertEqual(second["items"][0]["album_id"],older)
            self.assertEqual(spy.call_count-before,1,"only the displayed page is replanned")
            self.org.cancel_preview_sort()

    def test_deferred_album_never_renamed_by_existing_plan(self):
        aid, files = self.album()
        _, path, digest = files[0]
        self.settings()
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready")
        with self.db.connect() as c:
            c.execute("UPDATE albums SET deferred=1 WHERE id=?", (aid,))
        self.assertEqual(self.org.preview(sort="recent",direction="desc",matched_only=True)["total"],0)
        self.assertEqual(self.preview(aid)["error"],"album_deferred")
        with self.assertRaisesRegex(SafetyError,"album_deferred"):
            self.org.apply(plan["id"],{"confirmed":True})
        self.assertEqual(sha(path),digest)
        with self.db.connect() as c:
            c.execute("UPDATE albums SET deferred=0 WHERE id=?", (aid,))
        self.assertEqual(self.preview(aid)["state"],"ready")

    def test_recent_twenty_applied_albums_precede_pending(self):
        ids=[]
        for n in range(20):
            aid,_=self.album(f"albums/Fixture Artist/Album-{n:02}")
            ids.append(aid)
        pending,_=self.album("albums/Fixture Artist/Unrecognized")
        self.settings()
        with self.db.connect() as c:
            for n,aid in enumerate(ids):
                c.execute("UPDATE albums SET state='applied',updated=? WHERE id=?", (n+1,aid))
            c.execute("UPDATE albums SET state='pending',version=NULL,selected=NULL,updated=999 WHERE id=?",(pending,))
        result=self.org.preview(sort="recent",direction="desc",matched_only=True,limit=20)
        self.assertEqual(result["total"],20)
        self.assertEqual([x["album_id"] for x in result["items"]],list(reversed(ids)))
        self.assertTrue(all(x["state"]=="ready" for x in result["items"]))

    def test_single_rename_and_undo_preserve_bytes_index_and_active_tag_journal(self):
        aid, files = self.album()
        fid, path, digest = files[0]
        self.settings()
        with self.db.connect() as c:
            jid = c.execute("INSERT INTO jobs(kind,state,params,created) VALUES('apply','completed','{}',?)", (now(),)).lastrowid
            c.execute("""INSERT INTO journal(id,job_id,file_id,path,state,before_hash,after_hash,snapshot,fields,created)
                         VALUES('fixture-op',?,?,?,'applied',?,?,'fixture.bin','{}',?)""",
                      (jid, fid, str(path.relative_to(self.root)), digest, digest, now()))
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready", plan)
        expected = "albums/Fixture Artist/FIXTURE ARTIST - 2020 - Fixture Album/FIXTURE ARTIST - 01 - Fixture Track.flac"
        self.assertEqual(plan["files"][0]["after"], expected)
        self.assertEqual(sha(path), digest)  # preview never writes
        with self.assertRaisesRegex(SafetyError, "confirmation_required"):
            self.org.apply(plan["id"], {"confirmed": False})
        self.org.apply(plan["id"], {"confirmed": True})
        self.assertFalse(path.exists())
        self.assertEqual(sha(self.root / expected), digest)
        file = self.db.one("SELECT * FROM files WHERE id=?", (fid,))
        self.assertEqual(file["path"], expected)
        self.assertEqual(file["group_key"], self.db.one("SELECT group_key FROM albums WHERE id=?", (aid,))["group_key"])
        self.assertEqual(self.db.one("SELECT path FROM journal WHERE id='fixture-op'")["path"], expected)
        event = self.db.one("SELECT * FROM audit_events WHERE category='organizer' AND action='rename' AND operation_id=?", (plan["id"],))
        self.assertEqual(event["state"], "applied")
        self.assertIn({"field": "file", "before": str(path.relative_to(self.root)), "after": expected}, loads(event["changes"]))
        # Repeated job execution cannot rename again.
        self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual(self.preview(aid)["state"], "unchanged")
        restart = Organizer(self.db, self.cfg)
        restart.recover()
        restart.undo(plan["id"], {"confirmed": True})
        self.assertEqual(sha(path), digest)
        self.assertFalse((self.root / expected).exists())
        self.assertEqual(self.db.one("SELECT path FROM files WHERE id=?", (fid,))["path"], str(path.relative_to(self.root)))
        self.assertEqual(self.db.one("SELECT path FROM journal WHERE id='fixture-op'")["path"], str(path.relative_to(self.root)))
        self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?", (plan["id"],))["state"], "undone")
        undo_event = self.db.one("SELECT * FROM audit_events WHERE category='organizer' AND action='undo' AND operation_id=?", (plan["id"],))
        self.assertEqual(undo_event["state"], "undone")
        self.assertIn({"field": "file", "before": expected, "after": str(path.relative_to(self.root))}, loads(undo_event["changes"]))
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM audit_events WHERE category='organizer' AND operation_id=?", (plan["id"],))["n"], 2)

    def test_multidisc_feature_sidecar_and_custom_templates(self):
        aid, files = self.album(tracks=[("CD01/1.mp3", 1, 2, 1, "Track One", ""),
                                         ("CD02/3.FLAC", 2, 2, 3, "Track Three (feat. Guest Artist)", "Guest Artist")])
        sidecar = self.root / "albums/Fixture Artist/Fixture Album/cover.jpg"
        sidecar.write_bytes(b"fixture cover bytes")
        self.settings(folder_template="{album_artist_upper} - {release_year} - {album}")
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready", plan)
        self.assertEqual(plan["folder_after"], "albums/Fixture Artist/FIXTURE ARTIST - 2024 - Fixture Album")
        names = [pathlib.PurePosixPath(row["after"]).name for row in plan["files"]]
        self.assertEqual(names, ["FIXTURE ARTIST - CD01-01 - Track One.mp3",
                                 "FIXTURE ARTIST - CD02-03 - Track Three (Feat GUEST ARTIST).FLAC"])
        self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual((self.root / plan["folder_after"] / "cover.jpg").read_bytes(), b"fixture cover bytes")
        self.assertFalse(sidecar.exists())
        for row, (_, _, digest) in zip(plan["files"], files):
            self.assertEqual(sha(self.root / row["after"]), digest)
        self.org.undo(plan["id"], {"confirmed": True})
        self.assertTrue(sidecar.exists())
        for _, path, digest in files:
            self.assertEqual(sha(path), digest)

    def test_empty_roots_excluded_compilation_and_missing_release_type(self):
        aid, files = self.album()
        self.assertEqual(self.org.settings()["roots"], [])
        self.assertEqual(self.org.preview()["total"], 0)
        self.assertEqual(self.preview(aid)["error"], "organization_disabled")
        self.settings(excluded=["albums/Fixture Artist"])
        self.assertEqual(self.preview(aid)["error"], "outside_scope")
        self.settings()
        album = self.db.one("SELECT * FROM albums WHERE id=?", (aid,))
        candidate = loads(album["candidates"])[0]
        candidate["release_group_types"] = ["Album", "Compilation"]
        with self.db.connect() as c:
            c.execute("UPDATE albums SET candidates=? WHERE id=?", (dumps([candidate]), aid))
        self.assertEqual(self.preview(aid)["error"], "compilation_excluded")
        candidate["release_group_types"] = []
        with self.db.connect() as c:
            c.execute("UPDATE albums SET candidates=? WHERE id=?", (dumps([candidate]), aid))
        self.assertEqual(self.preview(aid)["error"], "release_type_unverified")
        self.assertEqual(sha(files[0][1]), files[0][2])

    def test_scope_and_template_validation_and_ro(self):
        aid, files = self.album(relative="mix/Fixture Artist/Fixture Album")
        self.settings()
        self.assertEqual(self.preview(aid)["error"], "outside_scope")
        for root in ("", ".", "../other", "/tmp"):
            with self.assertRaises(SafetyError):
                self.org.save({"roots": [root]})
        for template in ("../../{title}", "{unknown}", "{title.__class__}", "{title!r}", "{title:>10}"):
            with self.assertRaises(SafetyError):
                self.org.save({"file_template": template})
        link = self.root / "albums" / "link"
        link.symlink_to(self.root / "mix", target_is_directory=True)
        self.assertNotIn("link", [x["name"] for x in self.org.folders("albums")["items"]])
        with self.assertRaises(SafetyError):
            self.org.save({"roots": ["albums/link"]})
        self.settings(roots=["mix"])
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready", plan)
        ro = Organizer(self.db, Config(self.root, self.cfg.data, write_enabled=False))
        with self.assertRaisesRegex(SafetyError, "write_disabled"):
            ro.apply(plan["id"], {"confirmed": True})
        self.assertEqual(sha(files[0][1]), files[0][2])

    def test_collision_inserted_after_preview_rolls_back_no_clobber(self):
        aid, files = self.album()
        self.settings()
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready")
        conflict = self.root / plan["folder_after"]
        conflict.mkdir()
        occupant = conflict / "untouched.txt"
        occupant.write_text("external occupant")
        with self.assertRaisesRegex(SafetyError, "name_collision"):
            self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual(occupant.read_text(), "external occupant")
        self.assertEqual(sha(files[0][1]), files[0][2])
        row = self.db.one("SELECT state FROM organization_plans WHERE id=?", (plan["id"],))
        self.assertEqual(row["state"], "failed")
        self.assertEqual(self.preview(aid)["error"], "name_collision")

    def test_stale_file_and_hardlink_and_unindexed_audio(self):
        aid, files = self.album()
        _, path, digest = files[0]
        self.settings()
        plan = self.preview(aid)
        path.write_bytes(b"external change")
        with self.assertRaisesRegex(SafetyError, "changed_file"):
            self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual(path.read_bytes(), b"external change")
        linked = path.parent / "hardlink.flac"
        os.link(path, linked)
        self.assertEqual(self.preview(aid)["error"], "unsafe_file")
        linked.unlink()
        another = path.parent / "extra.flac"
        another.write_bytes(b"not in index")
        self.assertEqual(self.preview(aid)["error"], "mixed_or_unindexed_album")
        another.unlink()
        symlink = path.parent / "link.jpg"
        symlink.symlink_to(path)
        self.assertEqual(self.preview(aid)["error"], "unsafe_file")

    def test_crash_recovery_before_progress_update_and_after_final_folder_move(self):
        aid, files = self.album()
        self.settings()
        for full in (False, True):
            plan = self.preview(aid)
            self.assertEqual(plan["state"], "ready", plan)
            row = self.db.one("SELECT * FROM organization_plans WHERE id=?", (plan["id"],))
            doc = loads(row["document"])
            self.org._state(plan["id"], "applying", progress=0)
            for i, step in enumerate(doc["steps"] if full else doc["steps"][:1], 1):
                self.org._move(step)
                if full:
                    self.org._progress(plan["id"], i)
            # Simulated abrupt exit: no claim of success or DB index update.
            restart = Organizer(self.db, self.cfg)
            restart.recover()
            self.assertEqual(sha(files[0][1]), files[0][2])
            self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?", (plan["id"],))["state"], "failed")

    def test_case_only_rename_and_companion_file_hash(self):
        aid, files = self.album(relative="albums/Fixture Artist/fixture artist - 2020 - Fixture Album",
                                tracks=[("fixture artist - 01 - Fixture Track.flac", 1, 1, 1, "Fixture Track", "")])
        self.settings()
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready", plan)
        self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual(sha(self.root / plan["files"][0]["after"]), files[0][2])
        self.assertFalse(files[0][1].exists())
        self.org.undo(plan["id"], {"confirmed": True})
        self.assertEqual(sha(files[0][1]), files[0][2])
        self.assertFalse(list(self.root.rglob(".spdsongtag-*")))

    def test_custom_layout_keeps_confirmed_index_on_full_scan_but_not_external_edit(self):
        aid, files = self.album(relative="albums/Fixture Album")
        self.settings(file_template="Catalogue {track}", folder_template="Set {year}")
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready", plan)
        self.org.apply(plan["id"], {"confirmed": True})
        current = self.root / plan["files"][0]["after"]
        self.assertEqual(current.relative_to(self.root).as_posix(), "albums/Set 2020/Catalogue 01.flac")
        row = self.db.one("SELECT * FROM files WHERE id=?", (files[0][0],))
        self.assertEqual(loads(row["hint"])["organized_confirmed"], True)
        app = create_app(self.cfg, provider_factory=lambda *_: SimpleNamespace(close=lambda: None), start_worker=False)
        from spdsongtag.jobs import new_job
        jid = new_job(self.db, "scan", {"scope": "albums", "match_after": False})
        self.assertTrue(app.state.worker.run_next())
        self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?", (jid,))["state"], "completed")
        after = self.db.one("SELECT * FROM files WHERE id=?", (files[0][0],))
        self.assertEqual(after["group_key"], row["group_key"])
        self.assertEqual(after["hint"], row["hint"])
        self.assertEqual(self.db.one("SELECT version FROM albums WHERE id=?", (aid,))["version"], "fixture-version")
        # A changed file no longer receives the organizer's preserved hint.
        with current.open("r+b") as f:
            write_audio(f, {"title": "External Title"})
        jid = new_job(self.db, "scan", {"scope": "albums", "match_after": False})
        self.assertTrue(app.state.worker.run_next())
        self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?", (jid,))["state"], "completed")
        after = self.db.one("SELECT * FROM files WHERE id=?", (files[0][0],))
        self.assertNotIn("organized_confirmed", loads(after["hint"]))
        self.assertEqual(self.db.one("SELECT state FROM albums WHERE id=?", (aid,))["state"], "pending")
        app.state.covers.close()

    def test_effective_readonly_mount_blocks_enqueue_and_runtime_write(self):
        aid, files = self.album()
        self.settings()
        plan = self.preview(aid)
        self.assertEqual(plan["state"], "ready")
        app = create_app(replace(self.cfg, allowed_hosts=("testserver",)),
                         provider_factory=lambda *_: SimpleNamespace(close=lambda: None), start_worker=False)
        with TestClient(app) as client:
            setup = client.post("/api/setup", json={"username": "fixture-admin", "password": "fixture-password-123"})
            self.assertEqual(setup.status_code, 200, setup.text)
            headers = {"X-CSRF-Token": setup.json()["csrf"]}
            before = self.db.one("SELECT COUNT(*) n FROM jobs")["n"]
            with patch("spdsongtag.capabilities.os.statvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
                response = client.get("/api/organizer/settings").json()
                self.assertFalse(response["write_enabled"])
                self.assertTrue(response["write_policy_enabled"])
                self.assertEqual(response["write_capability"]["reason"],"library_read_only")
                result = client.post("/api/organizer/apply", headers=headers,
                                     json={"confirmed": True, "plan_ids": [plan["id"]]})
                self.assertEqual(result.status_code, 409, result.text)
                self.assertEqual(result.json()["detail"], "library_read_only")
                with self.assertRaisesRegex(SafetyError,"library_read_only"):
                    self.org.apply(plan["id"], {"confirmed": True})
            self.assertEqual(self.db.one("SELECT COUNT(*) n FROM jobs")["n"], before)
            self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?", (plan["id"],))["state"], "ready")
            self.assertEqual(sha(files[0][1]),files[0][2])
            self.assertEqual(self.db.one("SELECT COUNT(*) n FROM audit_events WHERE category='organizer'")["n"],0)
        # Mount may be writable while a child directory is not. Fail before
        # any filesystem mutation; still preserve plan/journal history.
        with patch("spdsongtag.organizer.require_writable_directory", side_effect=SafetyError("library_permission_denied")):
            with self.assertRaisesRegex(SafetyError,"library_permission_denied"):
                self.org.apply(plan["id"], {"confirmed": True})
        self.assertEqual(sha(files[0][1]), files[0][2])
        self.assertFalse((self.root/plan["files"][0]["after"]).exists())

    def test_authenticated_api_queued_apply_and_undo(self):
        aid, files = self.album()
        app = create_app(replace(self.cfg, allowed_hosts=("testserver",)),
                         provider_factory=lambda *_: SimpleNamespace(close=lambda: None), start_worker=False)
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/organizer/settings").status_code, 401)
            setup = client.post("/api/setup", json={"username": "fixture-admin", "password": "fixture-password-123"})
            self.assertEqual(setup.status_code, 200, setup.text)
            headers = {"X-CSRF-Token": setup.json()["csrf"]}
            self.assertEqual(client.get("/api/organizer/folders?scope=..").status_code, 409)
            settings = client.post("/api/organizer/settings", headers=headers,
                                   json={"roots": ["albums"], "rename_files": True, "rename_folders": True})
            self.assertEqual(settings.status_code, 200, settings.text)
            result = client.post("/api/organizer/preview", headers=headers, json={"album_ids": [aid]})
            self.assertEqual(result.status_code, 200, result.text)
            plan = result.json()["items"][0]
            self.assertEqual(plan["state"], "ready", plan)
            payload = {"confirmed": True, "plan_ids": [plan["id"]]}
            self.assertEqual(client.post("/api/organizer/apply", json=payload).status_code, 403)
            self.assertEqual(client.post("/api/organizer/apply", headers=headers, json={**payload, "confirmed": False}).status_code, 400)
            result = client.post("/api/organizer/apply", headers=headers, json=payload)
            self.assertEqual(result.status_code, 200, result.text)
            jid = result.json()["job_id"]
            self.assertTrue(app.state.worker.run_next())
            self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?", (jid,))["state"], "completed")
            self.assertEqual(client.get("/api/organizer/history?sort=state&direction=asc").json()["items"][0]["state"], "applied")
            self.assertEqual(sha(self.root / plan["files"][0]["after"]), files[0][2])
            result = client.post("/api/organizer/undo", headers=headers, json=payload)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertTrue(app.state.worker.run_next())
            self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?", (result.json()["job_id"],))["state"], "completed")
            self.assertEqual(sha(files[0][1]), files[0][2])
            self.assertEqual(client.get("/api/organizer/history").json()["items"][0]["state"], "undone")

    def test_undo_detects_external_edit_and_settings_changes_block_apply(self):
        aid, files = self.album()
        self.settings()
        plan = self.preview(aid)
        self.settings(file_template="{artist_upper} - {title}")
        with self.assertRaisesRegex(SafetyError, "scope_changed"):
            self.org.apply(plan["id"], {"confirmed": True})
        self.settings(file_template=DEFAULT_FILE, folder_template=DEFAULT_FOLDER)
        self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?", (plan["id"],))["state"], "failed")
        plan = self.preview(aid)
        self.org.apply(plan["id"], {"confirmed": True})
        current = self.root / plan["files"][0]["after"]
        current.write_bytes(b"external edit")
        with self.assertRaisesRegex(SafetyError, "changed_file"):
            self.org.undo(plan["id"], {"confirmed": True})
        self.assertEqual(current.read_bytes(), b"external edit")
        self.assertFalse(files[0][1].exists())


if __name__ == "__main__":
    unittest.main()
