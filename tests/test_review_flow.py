"""Deferred queue and owner-provided metadata/artwork on synthetic silence."""
import base64, io, unittest
from PIL import Image
import test_core as core
from spdsongtag.tags import read_audio

class ReviewFlowQA(unittest.TestCase):
    setUp=core.CoreTest.setUp
    tearDown=core.CoreTest.tearDown
    post=core.CoreTest.post
    drain=core.CoreTest.drain
    make_files=core.CoreTest.make_files

    def test_deferred_filter_bulk_edit_and_upload(self):
        files=self.make_files()
        originals=[core.sha(p) for p in files]
        self.post("/jobs/scan",{"match_after":False});self.drain()
        aid=self.client.get("/api/albums").json()["items"][0]["id"]
        self.post(f"/albums/{aid}/manual-album",{"changes":{"album":"Fixture revised","genre":"QA"}})
        a=self.client.get(f"/api/albums/{aid}").json()
        self.assertEqual(len(a["proposals"]),len(files))
        self.post(f"/albums/{aid}/defer",{"deferred":True})
        self.assertEqual(self.client.get("/api/albums?state=deferred").json()["total"],1)
        self.assertEqual(self.client.get("/api/albums?state=selected").json()["total"],0)
        after=self.client.get(f"/api/albums/{aid}").json()
        self.assertEqual(a["proposals"],after["proposals"])
        self.assertEqual(a["version"],after["version"])
        r=self.client.post("/api/jobs/apply",headers=self.headers,json={"confirmed":True,"album_ids":[aid]})
        self.assertEqual(r.status_code,400,r.text)
        self.post(f"/albums/{aid}/defer",{"deferred":False})
        self.assertEqual(self.client.get("/api/albums?state=deferred").json()["total"],0)
        self.assertEqual(self.client.get("/api/albums?state=selected").json()["total"],1)
        image=io.BytesIO()
        Image.new("RGB",(400,400),(0,128,64)).save(image,"PNG")
        result=self.post(f"/albums/{aid}/covers/upload",{"data":base64.b64encode(image.getvalue()).decode()})
        self.assertEqual(result["planned"],len(files))
        a=self.client.get(f"/api/albums/{aid}").json()
        self.assertTrue(all(p["new"]["album"]=="Fixture revised" and p["new"]["has_cover"] for p in a["proposals"]))
        jid=self.post("/jobs/apply",{"confirmed":True,"album_ids":[aid],"artwork":True})["job_id"]
        self.drain()
        j=self.client.get(f"/api/jobs/{jid}/status").json()
        self.assertEqual(j["state"],"completed",j)
        for f in files:
            with f.open("rb") as stream:tags=read_audio(stream)["tags"]
            self.assertEqual(tags["album"],"Fixture revised")
            self.assertTrue(tags["has_cover"])
        hist=self.client.get("/api/history?category=tags&state=applied").json()["items"]
        self.post("/jobs/undo",{"confirmed":True,"operation_ids":[h["id"] for h in hist]});self.drain()
        self.assertEqual([core.sha(p) for p in files],originals)

    def test_explicit_replacement_preserves_old_artwork_until_apply_and_undo(self):
        files=self.make_files()
        self.post("/jobs/scan",{"match_after":False});self.drain()
        aid=self.client.get("/api/albums").json()["items"][0]["id"]
        def upload(color,replace):
            image=io.BytesIO()
            Image.new("RGB",(400,400),color).save(image,"PNG")
            return self.post(f"/albums/{aid}/covers/upload",{"data":base64.b64encode(image.getvalue()).decode(),"replace":replace})
        upload("green",False)
        self.post("/jobs/apply",{"confirmed":True,"album_ids":[aid],"artwork":True});self.drain()
        before=[core.sha(p) for p in files]
        self.assertEqual(upload("red",False)["planned"],0)
        self.assertEqual([core.sha(p) for p in files],before)
        self.assertEqual(upload("blue",True)["planned"],len(files))
        self.assertEqual([core.sha(p) for p in files],before)
        a=self.client.get(f"/api/albums/{aid}").json()
        self.assertTrue(all(p["new"].get("_replace_cover") for p in a["proposals"]))
        jid=self.post("/jobs/apply",{"confirmed":True,"album_ids":[aid],"artwork":True})["job_id"];self.drain()
        j=self.client.get(f"/api/jobs/{jid}/status").json()
        self.assertEqual(j["state"],"completed",j)
        after=self.client.get(f"/api/albums/{aid}").json()
        self.assertEqual(after["state"],"applied",after)
        self.assertNotEqual([core.sha(p) for p in files],before)
        history=self.client.get("/api/history?category=tags&state=applied").json()["items"]
        ids=[h["id"] for h in history if h["job_id"]==jid]
        self.assertEqual(len(ids),len(files))
        self.post("/jobs/undo",{"confirmed":True,"operation_ids":ids});self.drain()
        self.assertEqual([core.sha(p) for p in files],before)
