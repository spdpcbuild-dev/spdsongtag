"""Existing-tag organizer; synthetic silence, no remote provider or music downloads."""
import unittest
from dataclasses import replace
from types import SimpleNamespace
import pathlib
from unittest.mock import patch
from fastapi.testclient import TestClient
from mutagen.flac import FLAC
from spdsongtag.api import create_app
from spdsongtag.db import now
from spdsongtag.jobs import new_job
from spdsongtag.tags import write_audio
from spdsongtag.filesystem import SafetyError
import test_organizer as fixture
sha=fixture.sha


class LocalOrganizerTest(unittest.TestCase):
    setUp=fixture.OrganizerTest.setUp
    tearDown=fixture.OrganizerTest.tearDown
    settings=fixture.OrganizerTest.settings
    album=fixture.OrganizerTest.album

    def local_album(self,tracks=None,changes=None,compile_flag=False,relative="albums/Fixture Artist/Fixture Album"):
        aid,files=self.album(relative=relative,tracks=tracks)
        for i,(fid,path,_) in enumerate(files):
            values={"date":"2024-01-02","originaldate":"2020",**((changes or {}).get(i,{}))}
            with path.open("r+b") as f:write_audio(f,values)
            if compile_flag and i==0:
                audio=FLAC(path);audio["compilation"]="1";audio.save()
        # Real scanner re-reads current files, not a fake local match.
        app=create_app(replace(self.cfg,allowed_hosts=("testserver",)),
                       provider_factory=lambda *_: SimpleNamespace(close=lambda:None),start_worker=False)
        jid=new_job(self.db,"scan",{"scope":"albums","match_after":False})
        self.assertTrue(app.state.worker.run_next())
        self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?",(jid,))["state"],"completed")
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE albums SET state='pending',version=NULL,selected=NULL,candidates='[]',score=NULL WHERE id=?",(aid,))
        app.state.covers.close()
        return aid,[(fid,p,sha(p)) for fid,p,_ in files],app

    def preview(self,aid,source="tags"):
        return self.org.preview([aid],source=source)["items"][0]

    def test_api_unmatched_album_rename_and_undo_without_network(self):
        aid,files,app=self.local_album(tracks=[("01 - old.flac",1,1,1,"First Track",""),("02 - old.flac",1,1,2,"Second Track (feat. Guest Artist)","")],
                                       changes={1:{"artist":"Fixture Artist feat. Guest Artist","mainartist":"Fixture Artist","guest":"Guest Artist"}})
        self.settings()
        with TestClient(app) as client:
            auth=client.post("/api/setup",json={"username":"fixture-admin","password":"fixture-password-123"})
            self.assertEqual(auth.status_code,200)
            headers={"X-CSRF-Token":auth.json()["csrf"]}
            previous=client.post("/api/organizer/preview",headers=headers,json={"album_ids":[aid]})
            self.assertEqual(previous.json()["items"][0]["error"],"release_not_confirmed")
            result=client.post("/api/organizer/preview",headers=headers,json={"source":"tags","album_ids":[aid]})
            self.assertEqual(result.status_code,200,result.text)
            plan=result.json()["items"][0]
            self.assertEqual(plan["source"],"tags");self.assertEqual(plan["state"],"ready",plan)
            self.assertTrue(all(sha(p)==digest for _,p,digest in files))
            self.assertEqual(pathlib.PurePosixPath(plan["folder_after"]).name,"FIXTURE ARTIST - 2020 - Fixture Album")
            self.assertEqual([pathlib.PurePosixPath(r["after"]).name for r in plan["files"]],
                             ["FIXTURE ARTIST - 01 - First Track.flac","FIXTURE ARTIST - 02 - Second Track (Feat GUEST ARTIST).flac"])
            payload={"confirmed":True,"plan_ids":[plan["id"]]}
            self.assertEqual(client.post("/api/organizer/apply",headers=headers,json={**payload,"confirmed":False}).status_code,400)
            queued=client.post("/api/organizer/apply",headers=headers,json=payload)
            self.assertEqual(queued.status_code,200,queued.text)
            self.assertTrue(app.state.worker.run_next())
            self.assertEqual(self.db.one("SELECT state FROM jobs WHERE id=?",(queued.json()["job_id"],))["state"],"completed")
            for row,(_,p,digest) in zip(plan["files"],files):
                self.assertFalse(p.exists());self.assertEqual(sha(self.root/row["after"]),digest)
            album=self.db.one("SELECT state,version,selected,candidates FROM albums WHERE id=?",(aid,))
            self.assertEqual(album,{"state":"pending","version":None,"selected":None,"candidates":"[]"})
            self.assertEqual(self.db.one("SELECT COUNT(*) n FROM proposals")["n"],0)
            self.assertEqual(client.get("/api/organizer/history").json()["items"][0]["source"],"tags")
            queued=client.post("/api/organizer/undo",headers=headers,json=payload)
            self.assertEqual(queued.status_code,200,queued.text)
            self.assertTrue(app.state.worker.run_next())
            self.assertTrue(all(sha(p)==digest for _,p,digest in files))

    def test_multidisc_and_release_year_fallback(self):
        aid,files,_=self.local_album(tracks=[("CD01/1.mp3",1,2,1,"First",""),("CD02/1.flac",2,2,1,"Second","")],
                                      changes={0:{"originaldate":"2024"},1:{"originaldate":"2024"}})
        self.settings()
        plan=self.preview(aid)
        self.assertEqual(plan["state"],"ready",plan)
        self.assertEqual([pathlib.PurePosixPath(r["after"]).name for r in plan["files"]],
                         ["FIXTURE ARTIST - CD01-01 - First.mp3","FIXTURE ARTIST - CD02-01 - Second.flac"])
        self.assertEqual(pathlib.PurePosixPath(plan["folder_after"]).name,"FIXTURE ARTIST - 2024 - Fixture Album")

    def test_compilation_marker_and_various_artists_rejected(self):
        aid,files,_=self.local_album(compile_flag=True)
        self.settings()
        self.assertEqual(self.preview(aid)["error"],"compilation_excluded")
        self.assertEqual(sha(files[0][1]),files[0][2])

    def test_mixed_artist_incomplete_numbering_conflicting_years(self):
        for case,changes,tracks in [
            ("mixed",{1:{"artist":"Other Artist"}},[("1.flac",1,1,1,"First",""),("2.flac",1,1,2,"Second","")]),
            ("gap",{},[("1.flac",1,1,1,"First",""),("3.flac",1,1,3,"Third","")]),
            ("years",{1:{"originaldate":"2021"}},[("1.flac",1,1,1,"First",""),("2.flac",1,1,2,"Second","")]),
        ]:
            with self.subTest(case=case):
                # Each path has its own hierarchy but the embedded title is unchanged;
                # use a literal artist/album leaf to preserve real scanner grouping.
                aid,files,_=self.local_album(relative=f"albums/Case-{case}/Fixture Artist/Fixture Album",tracks=tracks,changes=changes)
                self.settings()
                plan=self.preview(aid)
                self.assertIn(plan["error"],{"compilation_excluded","local_metadata_conflict"},plan)
                self.assertEqual(plan["state"],"skipped")
                self.assertTrue(all(sha(p)==digest for _,p,digest in files))

    def test_local_metadata_year_fallback_and_ambiguous_feature(self):
        from spdsongtag.organizer import local_candidate,album_values
        rows=[{"id":1,"path":"Albums/Artist/Album/one.flac"}]
        tags={1:{"album":"Album","artist":"Artist","title":"Title","date":"2007","track":"01"}}
        album,tracks=local_candidate(rows,tags)
        self.assertEqual(album_values(album)["year"],"2007")
        self.assertEqual(album_values(album)["original_year"],"")
        self.assertEqual((tracks[1]["disc"],tracks[1]["disctotal"]),(1,1))
        tags[1].update(artist="Artist feat. Guest",guest="Different")
        with self.assertRaisesRegex(SafetyError,"ambiguous_guest"):
            local_candidate(rows,tags)

    def test_plan_rejects_stale_file_and_outside_scope(self):
        aid,files,_=self.local_album()
        self.settings()
        plan=self.preview(aid);self.assertEqual(plan["state"],"ready",plan)
        path=files[0][1];path.write_bytes(b"synthetic external edit")
        with self.assertRaisesRegex(SafetyError,"changed_file"):
            self.org.apply(plan["id"],{"confirmed":True})
        self.assertEqual(path.read_bytes(),b"synthetic external edit")
        self.settings(excluded=["albums/Fixture Artist"])
        self.assertEqual(self.preview(aid)["error"],"outside_scope")
