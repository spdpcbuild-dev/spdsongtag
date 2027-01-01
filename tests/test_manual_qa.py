"""QA regressions: explicit manual tag edits, protected provider fields and bulk Undo.
Only disposable generated silence; never a mounted real library.
"""
import unittest
import test_core as core
from spdsongtag.tags import read_audio,write_audio,infer

class ManualTagQA(unittest.TestCase):
    setUp=core.CoreTest.setUp
    tearDown=core.CoreTest.tearDown
    post=core.CoreTest.post
    drain=core.CoreTest.drain
    make_files=core.CoreTest.make_files

    def album(self,aid):
        return self.client.get(f"/api/albums/{aid}").json()

    def test_explicit_manual_edit_preserves_provider_proposals_and_partial_fields(self):
        files=self.make_files()
        with files[0].open("r+b") as f:write_audio(f,{"title":"Existing protected title"})
        originals=[core.sha(p) for p in files]
        self.post("/jobs/scan",{"match_after":True});self.drain()
        aid=self.client.get("/api/albums").json()["items"][0]["id"]
        a=self.album(aid)
        if a["state"]!="matched":
            self.post(f"/albums/{aid}/choose",{"release_id":core.RID})
            a=self.album(aid)
        fid=a["files"][0]["id"]
        prior=next(p for p in a["proposals"] if p["file_id"]==fid)
        self.assertEqual(prior["new"]["title"],"Fixture Track 1")
        self.post(f"/albums/{aid}/manual",{"file_id":fid,"changes":{"genre":"QA Genre"}})
        p=next(p for p in self.album(aid)["proposals"] if p["file_id"]==fid)
        self.assertEqual(p["new"]["_manual_fields"],["genre"])
        self.assertEqual(p["new"]["release_id"],core.RID)
        self.assertEqual(p["new"]["title"],"Fixture Track 1")
        jid=self.post("/jobs/apply",{"confirmed":True,"proposal_ids":[p["id"]],"fields":["title","genre"]})["job_id"]
        self.drain()
        summary=next(j for j in self.client.get("/api/jobs").json()["items"] if j["id"]==jid)
        self.assertEqual((summary["written_fields"],summary["skipped_fields"],summary["state"]),(1,1,"completed_with_skips"))
        self.assertGreater(summary["remaining_fields"],0)
        with files[0].open("rb") as f:tags=read_audio(f)["tags"]
        self.assertEqual(tags["title"],"Existing protected title")
        self.assertEqual(tags["genre"],"QA Genre")
        a=self.album(aid);self.assertEqual(a["state"],"partial")
        p=next(p for p in a["proposals"] if p["file_id"]==fid)
        self.assertFalse(p["applied"])
        self.assertEqual(p["new"]["title"],"Fixture Track 1")
        self.assertEqual(p["old"]["genre"],"QA Genre")
        # No write at all: protected title alone must stay selectable and
        # report zero actual fields, rather than a false successful write.
        jid=self.post("/jobs/apply",{"confirmed":True,"proposal_ids":[p["id"]],"fields":["title"]})["job_id"]
        self.drain()
        summary=next(j for j in self.client.get("/api/jobs").json()["items"] if j["id"]==jid)
        self.assertEqual((summary["written_fields"],summary["skipped_fields"],summary["state"]),(0,1,"completed_with_skips"))
        self.assertFalse(next(p for p in self.album(aid)["proposals"] if p["file_id"]==fid)["applied"])
        self.post(f"/albums/{aid}/manual",{"file_id":fid,"changes":{"title":"Explicit corrected title"}})
        p=next(p for p in self.album(aid)["proposals"] if p["file_id"]==fid)
        self.assertEqual(p["new"]["_manual_fields"],["title"])
        self.post("/jobs/apply",{"confirmed":True,"proposal_ids":[p["id"]],"fields":["title"]})
        self.drain()
        with files[0].open("rb") as f:tags=read_audio(f)["tags"]
        self.assertEqual(tags["title"],"Explicit corrected title")
        hist=self.client.get("/api/history?category=tags&state=applied").json()["items"]
        self.assertEqual(len(hist),2,hist)
        self.post("/jobs/undo",{"confirmed":True,"operation_ids":[h["id"] for h in hist]});self.drain()
        self.assertEqual([core.sha(p) for p in files],originals)

    def test_invalid_calendar_dates_are_rejected_without_preview_mutation(self):
        self.make_files();self.post("/jobs/scan",{"match_after":False});self.drain()
        aid=self.client.get("/api/albums").json()["items"][0]["id"];a=self.album(aid);fid=a["files"][0]["id"]
        for value in ("99-99-xx","2023-02-29","2020-13","0000","2020-1"):
            r=self.client.post(f"/api/albums/{aid}/manual",headers=self.headers,json={"file_id":fid,"changes":{"date":value}})
            self.assertEqual(r.status_code,400,r.text);self.assertEqual(r.json()["detail"],"invalid_date")
        self.assertEqual(self.album(aid)["version"],a["version"])
        for value in ("2020","2020-02","2020-02-29"):
            self.post(f"/albums/{aid}/manual",{"file_id":fid,"changes":{"date":value}})
        self.assertEqual(self.album(aid)["proposals"][0]["new"]["date"],"2020-02-29")

    def test_album_artist_not_implicit_parent_for_tagged_album(self):
        hint=infer("QA-Zakres/Fixture Compilation/01 - Track.flac",{
            "album":"Fixture Compilation","albumartist":"Various Artists","artist":"Track Artist"})
        self.assertEqual(hint["artist"],"Various Artists")
        self.assertEqual(hint["group_key"],"album:QA-Zakres/Fixture Compilation")

    def test_dated_compilation_folder_keeps_various_artists(self):
        tags={"album":"Składanka","albumartist":"Various Artists","artist":"Track Artist"}
        for folder in ("2001 - Składanka","Składanka (2001)","[2001] Składanka","Składanka - 2001"):
            hint=infer(f"QA-Zakres/{folder}/01 - Track.flac",tags)
            self.assertEqual((hint["artist"],hint["album"],hint["folder_year"]),("Various Artists","Składanka","2001"),folder)
        # A regular artist in tags still does not override an explicit artist/year hierarchy,
        # and a marker belonging to a different album is not evidence for this folder.
        self.assertEqual(infer("Parent/2001 - Album/01 - T.flac",{"album":"Album","albumartist":"Other"})["artist"],"Parent")
        self.assertEqual(infer("Parent/2001 - Album/01 - T.flac",{**tags,"album":"Else"})["artist"],"Parent")
