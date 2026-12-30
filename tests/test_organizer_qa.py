"""Independent QA regressions; only generated silent FLAC fixtures."""
import os
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import unittest

from spdsongtag.db import dumps, loads, now
from spdsongtag.filesystem import SafetyError
from spdsongtag.operations import Operations
from spdsongtag.organizer import Organizer, album_values
import test_organizer as fixture
sha=fixture.sha


class RenameQA(unittest.TestCase):
    setUp=fixture.OrganizerTest.setUp
    tearDown=fixture.OrganizerTest.tearDown
    settings=fixture.OrganizerTest.settings
    album=fixture.OrganizerTest.album
    preview=fixture.OrganizerTest.preview

    def apply_tags(self, aid, fid, *, interrupted=False):
        file=self.db.one("SELECT * FROM files WHERE id=?", (fid,))
        album=self.db.one("SELECT * FROM albums WHERE id=?", (aid,))
        with self.db.connect() as c:
            jid=c.execute("INSERT INTO jobs(kind,state,params,created) VALUES('apply','running','{}',?)",(now(),)).lastrowid
            proposal=c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
                VALUES(?,?,?,'musicbrainz',100,?,?,?,?,?)""",
                (aid,fid,album["version"],file["tags"],dumps({"genre":"Fixture"}),file["digest"],file["mtime_ns"],file["size"])).lastrowid
        op=Operations(self.db,self.cfg,SimpleNamespace())
        if interrupted:
            with patch.object(op,"_finish_apply",side_effect=RuntimeError("simulated stop after replacement")):
                with self.assertRaises(RuntimeError):
                    op.apply(jid,proposal,{"confirmed":True})
            op=Operations(self.db,self.cfg,SimpleNamespace())
            op.recover()
        else:
            op.apply(jid,proposal,{"confirmed":True})
        row=self.db.one("SELECT id,state FROM journal WHERE proposal_id=?",(proposal,))
        self.assertEqual(row["state"],"applied")
        return op,jid,row["id"]

    def test_rename_tag_undo_then_rename_undo_and_recovery(self):
        aid,files=self.album()
        fid,path,digest=files[0]
        self.settings()
        plan=self.preview(aid)
        self.org.apply(plan["id"],{"confirmed":True})
        renamed=self.root/plan["files"][0]["after"]
        op,jid,oid=self.apply_tags(aid,fid,interrupted=True)
        self.assertNotEqual(sha(renamed),digest)
        op.undo(jid,oid,{"confirmed":True})
        self.assertEqual(sha(renamed),digest)
        Organizer(self.db,self.cfg).undo(plan["id"],{"confirmed":True})
        self.assertEqual(sha(path),digest)
        self.assertFalse(renamed.exists())

    def test_tag_rename_undo_tag_then_rename_undo(self):
        aid,files=self.album()
        fid,path,digest=files[0]
        self.settings()
        op,jid,oid=self.apply_tags(aid,fid)
        plan=self.preview(aid)
        self.assertEqual(plan["state"],"ready",plan)
        self.org.apply(plan["id"],{"confirmed":True})
        op.undo(jid,oid,{"confirmed":True})
        Organizer(self.db,self.cfg).undo(plan["id"],{"confirmed":True})
        self.assertEqual(sha(path),digest)

    def test_legitimate_tag_write_does_not_refresh_ready_preview_and_external_replacement_blocks_undo(self):
        aid,files=self.album()
        fid,path,digest=files[0]
        self.settings()
        plan=self.preview(aid)
        op,jid,oid=self.apply_tags(aid,fid)
        with self.assertRaisesRegex(SafetyError,"stale_plan"):
            self.org.apply(plan["id"],{"confirmed":True})
        plan=self.preview(aid)
        self.org.apply(plan["id"],{"confirmed":True})
        renamed=self.root/plan["files"][0]["after"]
        replacement=renamed.with_suffix(".tmp")
        replacement.write_bytes(renamed.read_bytes())
        os.replace(replacement,renamed)
        with self.assertRaisesRegex(SafetyError,"undo_conflict"):
            op.undo(jid,oid,{"confirmed":True})
        with self.assertRaisesRegex(SafetyError,"changed_file"):
            self.org.undo(plan["id"],{"confirmed":True})
        self.assertTrue(renamed.exists())

    def swap_fixture(self):
        return self.album(tracks=[("02.flac",1,1,1,"First",""),("01.flac",1,1,2,"Second","")])

    def test_swap_and_undo_preserve_index_bytes_and_thumbs(self):
        aid,files=self.swap_fixture()
        sidecar=files[0][1].parent/"Thumbs.db"
        sidecar.write_bytes(b"fixture thumbnails")
        self.settings(rename_folders=False,file_template="{track}")
        plan=self.preview(aid)
        self.assertEqual(plan["state"],"ready",plan)
        self.org.apply(plan["id"],{"confirmed":True})
        for fid,original,digest in files:
            dest=self.root/self.db.one("SELECT path FROM files WHERE id=?",(fid,))["path"]
            self.assertNotEqual(original,dest)
            self.assertEqual(sha(dest),digest)
        self.assertEqual(sidecar.read_bytes(),b"fixture thumbnails")
        self.assertEqual(self.org.history(state="applied")["total"],1)
        self.preview(aid)
        self.assertEqual(self.org.history(state="applied")["total"],1)
        self.org.undo(plan["id"],{"confirmed":True})
        for _,original,digest in files:
            self.assertEqual(sha(original),digest)
        self.assertEqual(self.org.history(state="undone")["total"],1)
        self.assertFalse(any(sidecar.parent.glob(".spdsongtag-*")))

    def test_swap_recovery_at_every_hop(self):
        for stop in (1,2,3,4):
            with self.subTest(stop=stop):
                relative=f"albums/Swap-{stop}/Fixture Artist/Fixture Album"
                aid,files=self.album(relative=relative,tracks=[("02.flac",1,1,1,"First",""),("01.flac",1,1,2,"Second","")])
                self.settings(rename_folders=False,file_template="{track}")
                plan=self.preview(aid)
                doc=loads(self.db.one("SELECT document FROM organization_plans WHERE id=?",(plan["id"],))["document"])
                self.assertEqual(len(doc["steps"]),4)
                self.org._state(plan["id"],"applying",progress=0)
                for i,step in enumerate(doc["steps"][:stop],1):
                    self.org._move(step)
                    if i!=stop:self.org._progress(plan["id"],i)
                Organizer(self.db,self.cfg).recover()
                self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?",(plan["id"],))["state"],"failed")
                for _,original,digest in files:self.assertEqual(sha(original),digest)
                self.assertFalse(any(files[0][1].parent.glob(".spdsongtag-*")))

    def test_unknown_file_named_and_missing_original_year_fallback(self):
        aid,files=self.album()
        self.settings()
        odd=files[0][1].parent/"unknown.bin"
        odd.write_bytes(b"not a known sidecar")
        plan=self.preview(aid)
        self.assertEqual(plan["error"],"unsupported_album_entry")
        self.assertEqual(plan["error_detail"],{"reason":"entry_name","field":"unknown.bin"})
        odd.unlink()
        self.assertEqual(album_values({"artist":"Fixture","title":"Album","date":"2004"})["year"],"2004")
