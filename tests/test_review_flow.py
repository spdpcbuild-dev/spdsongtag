"""Deferred queue and owner-provided metadata/artwork on synthetic silence."""
import base64, io, shutil, unittest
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

    def test_review_next_queues_exact_album_without_waiting_for_worker(self):
        files=self.make_files()
        shutil.copytree(files[0].parent,files[0].parent.with_name("Fixture Album B"))
        self.post("/jobs/scan",{"match_after":False});self.drain()
        albums=self.client.get("/api/albums").json()["items"]
        self.assertEqual(len(albums),2)
        proposals=[]
        for a in albums:
            self.post(f"/albums/{a['id']}/manual-album",{"changes":{"genre":"Queued QA"}})
            proposals.append([p["id"] for p in self.client.get(f"/api/albums/{a['id']}").json()["proposals"]])
        def body(ids):return {"proposal_ids":ids,"review_next":True,"confirmed":True,"overwrite":True,"fields":["genre"]}
        db=self.app.state.db
        for ids,status in [(proposals[0]+[99999999],409),([proposals[0][0],proposals[1][0]],400)]:
            r=self.client.post("/api/jobs/apply",headers=self.headers,json=body(ids));self.assertEqual(r.status_code,status,r.text)
        self.assertFalse(db.all("SELECT id FROM jobs WHERE kind='apply'"))
        a=self.post("/jobs/apply",body(proposals[0][:1]))["job_id"]
        # A second submission for the same album is rejected, even when it
        # targets different proposals. Another album can queue independently.
        r=self.client.post("/api/jobs/apply",headers=self.headers,json=body(proposals[0][1:]));self.assertEqual(r.status_code,409,r.text)
        b=self.post("/jobs/apply",body(proposals[1]))["job_id"]
        self.assertEqual([(j["id"],j["state"]) for j in db.all("SELECT id,state FROM jobs WHERE kind='apply' ORDER BY id")],[(a,"queued"),(b,"queued")])
        self.assertFalse(db.all("SELECT id FROM journal"))
        self.drain()
        for jid,n in ((a,1),(b,len(proposals[1]))):
            j=self.client.get(f"/api/jobs/{jid}/status").json()
            self.assertEqual(j["state"],"completed",j);self.assertEqual(j["written_fields"],n,j)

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
