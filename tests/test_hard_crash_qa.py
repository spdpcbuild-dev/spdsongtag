"""Actual abrupt child-process exits on isolated silent fixtures, no real library."""
import os
import multiprocessing as mp
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import test_organizer as fixture
from spdsongtag.db import dumps, now
from spdsongtag.operations import Operations
from spdsongtag.organizer import Organizer

@unittest.skipUnless("fork" in mp.get_all_start_methods(),"Linux disposable child crash harness")
class HardCrashQA(unittest.TestCase):
    setUp=fixture.OrganizerTest.setUp
    tearDown=fixture.OrganizerTest.tearDown
    settings=fixture.OrganizerTest.settings
    album=fixture.OrganizerTest.album
    preview=fixture.OrganizerTest.preview

    def crash(self, fn):
        # Linux-only disposable child; no signal sent to any external process.
        p=mp.get_context("fork").Process(target=fn)
        p.start();p.join(15)
        if p.is_alive():
            p.terminate();p.join(5)
            self.fail("fixture child did not reach crash boundary")
        self.assertEqual(p.exitcode,79)

    def plan_tags(self, aid, fid):
        f=self.db.one("SELECT * FROM files WHERE id=?",(fid,))
        a=self.db.one("SELECT * FROM albums WHERE id=?",(aid,))
        with self.db.connect() as c:
            jid=c.execute("INSERT INTO jobs(kind,state,params,created) VALUES('apply','running','{}',?)",(now(),)).lastrowid
            pid=c.execute("""INSERT INTO proposals(album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
                VALUES(?,?,?,'musicbrainz',100,?,?,?,?,?)""",
                (aid,fid,a["version"],f["tags"],dumps({"genre":"Fixture"}),f["digest"],f["mtime_ns"],f["size"])).lastrowid
        return jid,pid

    def check_no_temp(self,folder=None):
        self.assertEqual(list((folder or self.root).rglob(".spdsongtag-*.tmp")),[])

    def abort_apply(self, jid,pid,after):
        op=Operations(self.db,self.cfg,SimpleNamespace())
        if after:
            with patch.object(op,"_finish_apply",side_effect=lambda *a,**k:os._exit(79)):
                op.apply(jid,pid,{"confirmed":True})
        else:
            with patch("spdsongtag.operations.os.replace",side_effect=lambda *a,**k:os._exit(79)):
                op.apply(jid,pid,{"confirmed":True})

    def test_apply_crash_before_and_after_atomic_replace(self):
        for after in (False,True):
            with self.subTest(after=after):
                aid,files=self.album(relative=f"albums/Fixture-{after}/Fixture Album")
                fid,path,digest=files[0];jid,pid=self.plan_tags(aid,fid)
                self.crash(lambda:self.abort_apply(jid,pid,after))
                op=Operations(self.db,self.cfg,SimpleNamespace())
                op.recover()
                op.recover()
                row=self.db.one("SELECT * FROM journal WHERE proposal_id=?",(pid,))
                self.assertEqual(row["state"],"applied" if after else "failed")
                if after:
                    self.assertNotEqual(fixture.sha(path),digest)
                    op.undo(jid,row["id"],{"confirmed":True})
                self.assertEqual(fixture.sha(path),digest)
                self.check_no_temp(path.parent)

    def abort_undo(self, jid,oid,after):
        op=Operations(self.db,self.cfg,SimpleNamespace())
        if after:
            with patch.object(op,"_finish_undo",side_effect=lambda *a,**k:os._exit(79)):
                op.undo(jid,oid,{"confirmed":True})
        else:
            with patch("spdsongtag.operations.os.replace",side_effect=lambda *a,**k:os._exit(79)):
                op.undo(jid,oid,{"confirmed":True})

    def test_undo_crash_before_and_after_atomic_replace(self):
        for after in (False,True):
            with self.subTest(after=after):
                aid,files=self.album(relative=f"albums/Undo-{after}/Fixture Album")
                fid,path,digest=files[0];jid,pid=self.plan_tags(aid,fid)
                op=Operations(self.db,self.cfg,SimpleNamespace())
                op.apply(jid,pid,{"confirmed":True})
                row=self.db.one("SELECT * FROM journal WHERE proposal_id=?",(pid,))
                changed=fixture.sha(path)
                self.assertNotEqual(changed,digest)
                self.crash(lambda:self.abort_undo(jid,row["id"],after))
                op=Operations(self.db,self.cfg,SimpleNamespace())
                op.recover();op.recover()
                self.assertEqual(self.db.one("SELECT state FROM journal WHERE id=?",(row["id"],))["state"],"undone" if after else "applied")
                self.assertEqual(fixture.sha(path),digest if after else changed)
                if not after:
                    op.undo(jid,row["id"],{"confirmed":True})
                self.assertEqual(fixture.sha(path),digest)
                self.check_no_temp(path.parent)

    def test_undo_crash_during_copy_and_replaced_temp_is_not_deleted(self):
        for foreign in (False,True):
            with self.subTest(foreign=foreign):
                aid,files=self.album(relative=f"albums/Copy-{foreign}/Fixture Album")
                fid,path,digest=files[0];jid,pid=self.plan_tags(aid,fid)
                op=Operations(self.db,self.cfg,SimpleNamespace())
                op.apply(jid,pid,{"confirmed":True})
                row=self.db.one("SELECT * FROM journal WHERE proposal_id=?",(pid,))
                changed=fixture.sha(path)
                def during_copy():
                    child=Operations(self.db,self.cfg,SimpleNamespace())
                    def partial(src,dst):
                        dst.write(b"synthetic partial temporary")
                        dst.flush();os.fsync(dst.fileno())
                        os._exit(79)
                    with patch("spdsongtag.operations.copy_bytes",side_effect=partial):
                        child.undo(jid,row["id"],{"confirmed":True})
                self.crash(during_copy)
                temp=self.db.one("SELECT * FROM tag_undo_temps WHERE operation_id=?",(row["id"],))
                self.assertIsNotNone(temp)
                path_temp=path.parent/temp["name"]
                self.assertTrue(path_temp.exists())
                if foreign:
                    # Keep original inode alive until replacement is created,
                    # so even an inode-reusing filesystem cannot fake proof.
                    old=path_temp.with_name("fixture-old-temp")
                    os.replace(path_temp,old)
                    path_temp.write_bytes(b"foreign fixture -- must survive")
                op=Operations(self.db,self.cfg,SimpleNamespace())
                op.recover();op.recover()
                self.assertEqual(fixture.sha(path),changed)
                self.assertEqual(self.db.one("SELECT state FROM journal WHERE id=?",(row["id"],))["state"],"applied")
                if foreign:
                    self.assertEqual(path_temp.read_bytes(),b"foreign fixture -- must survive")
                    self.assertIsNotNone(self.db.one("SELECT * FROM tag_undo_temps WHERE operation_id=?",(row["id"],)))
                    self.assertEqual(self.db.one("SELECT error FROM journal WHERE id=?",(row["id"],))["error"],"undo_temp_conflict")
                    with self.assertRaisesRegex(Exception,"undo_temp_conflict"):
                        op.undo(jid,row["id"],{"confirmed":True})
                    # Only the disposable test operator removes the foreign fixture.
                    path_temp.unlink();old.unlink()
                    op.recover()
                else:
                    self.check_no_temp(path.parent)
                self.assertIsNone(self.db.one("SELECT * FROM tag_undo_temps WHERE operation_id=?",(row["id"],)))
                self.assertIsNone(self.db.one("SELECT error FROM journal WHERE id=?",(row["id"],))["error"])
                op.undo(jid,row["id"],{"confirmed":True})
                self.assertEqual(fixture.sha(path),digest)
                self.check_no_temp(path.parent)

    def test_rename_crash_after_move_before_progress(self):
        aid,files=self.album(tracks=[("02.flac",1,1,1,"First",""),("01.flac",1,1,2,"Second","")])
        self.settings(rename_folders=False,file_template="{track}")
        plan=self.preview(aid)
        self.assertEqual(plan["state"],"ready")
        def child():
            org=Organizer(self.db,self.cfg)
            original=org._move
            def move(step):
                original(step)
                os._exit(79)
            with patch.object(org,"_move",side_effect=move):
                org.apply(plan["id"],{"confirmed":True})
        self.crash(child)
        org=Organizer(self.db,self.cfg);org.recover();org.recover()
        self.assertEqual(self.db.one("SELECT state FROM organization_plans WHERE id=?",(plan["id"],))["state"],"failed")
        for _,path,digest in files:self.assertEqual(fixture.sha(path),digest)
        self.assertFalse(any(self.root.rglob(".spdsongtag-*")))

if __name__=="__main__":unittest.main()
