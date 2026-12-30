import io
import hashlib
from PIL import Image
import httpx
import pathlib
import subprocess
import tempfile
import unittest
from fastapi.testclient import TestClient
from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.tags import write_audio,read_audio
from spdsongtag.filesystem import safe_file,SafetyError

RID="00000000-0000-4000-8000-000000000001"
ARTIST="00000000-0000-4000-8000-000000000002"
RG="00000000-0000-4000-8000-000000000003"

def ident(n):return f"00000000-0000-4000-8000-{n:012d}"
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def release():
    ac=[{"name":"Fixture Artist","artist":{"id":ARTIST,"name":"Fixture Artist"}}]
    tracks=[{"id":ident(100+i),"title":f"Fixture Track {i}","position":i,"length":2000,
             "artist-credit":ac,"recording":{"id":ident(200+i),"title":f"Fixture Track {i}","length":2000}} for i in range(1,6)]
    return {"id":RID,"title":"Fixture Album","artist-credit":ac,"date":"2020-01-02","release-group":{"id":RG,"first-release-date":"2020"},
            "media":[{"position":1,"format":"Digital Media","tracks":tracks}]}

class FixtureProvider:
    def __init__(self,db,cfg):pass
    def close(self):pass
    def search_releases(self,*a):return {"count":1,"releases":[{"id":RID,"score":100}]}
    def release(self,rid):return release()
    def cover(self,*a):return None
    def search_groups(self,*a):return {}
    def search_recordings(self,*a):return {}
    def group_releases(self,*a):return []
    def fingerprint(self,*a):return []

class CoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.p=pathlib.Path(self.temp.name);self.root=self.p/"music";self.root.mkdir()
        self.app=create_app(Config(self.root,self.p/"data",write_enabled=True,allowed_hosts=("testserver",),mb_interval=0),provider_factory=FixtureProvider,start_worker=False)
        self.client=TestClient(self.app)
        self.worker=self.app.state.worker
        self.assertEqual(self.client.get("/api/dashboard").status_code,401)
        self.assertTrue(self.client.get("/api/session").json()["setup_required"])
        s=self.client.post("/api/setup",json={"username":"fixture-admin","password":"fixture-password-123"})
        self.assertEqual(s.status_code,200,s.text);self.headers={"X-CSRF-Token":s.json()["csrf"]}
    def tearDown(self):
        self.temp.cleanup()
    def post(self,path,body):
        r=self.client.post("/api"+path,json=body,headers=self.headers)
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def drain(self):
        for i in range(20):
            if not self.worker.run_next():return
        self.fail("queue did not drain")
    def make_files(self):
        album=self.root/"Fixture Artist"/"Fixture Album";album.mkdir(parents=True)
        files=[]
        for i,(ext,codec) in enumerate([("mp3","libmp3lame"),("flac","flac"),("m4a","aac"),("ogg","libvorbis"),("opus","libopus")],1):
            p=album/f"{i:02} - Fixture Track {i}.{ext}"
            subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-t","2","-c:a",codec,str(p)],check=True)
            with p.open("r+b") as f:write_audio(f,{"title":f"Fixture Track {i}","artist":"Fixture Artist","album":"Fixture Album","track":str(i)})
            files.append(p)
        return files
    def test_public_brand_asset_explicit_allowlist(self):
        static=self.p/"static";static.mkdir()
        (static/"index.html").write_text("<html>fixture</html>")
        image=io.BytesIO();Image.new("RGB",(64,64),"green").save(image,format="PNG")
        (static/"spdpc.png").write_bytes(image.getvalue())
        (static/"private.png").write_bytes(image.getvalue())
        app=create_app(Config(self.root,self.p/"static-data",allowed_hosts=("testserver",)),
                       provider_factory=FixtureProvider,start_worker=False,static_dir=static)
        with TestClient(app) as client:
            response=client.get("/spdpc.png")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers["content-type"],"image/png")
            self.assertEqual(response.content,image.getvalue())
            with Image.open(io.BytesIO(response.content)) as art:
                art.load();self.assertEqual(art.size,(64,64))
            self.assertEqual(client.get("/private.png").status_code,404)
            self.assertEqual(client.get("/api/dashboard").status_code,401)

    def test_full_roundtrip(self):
        files=self.make_files();hashes=[sha(p) for p in files]
        pcm=lambda p: hashlib.sha256(subprocess.check_output(["ffmpeg","-v","error","-i",str(p),"-map","0:a:0","-f","s16le","-acodec","pcm_s16le","-"])).hexdigest()
        audio=[pcm(p) for p in files]
        scan=self.post("/jobs/scan",{"match_after":True});self.drain()
        self.assertEqual(hashes,[sha(p) for p in files])
        albums=self.client.get("/api/albums").json()["items"];self.assertEqual(len(albums),1,albums)
        a=albums[0];self.assertEqual(a["state"],"matched",a)
        details=self.client.get(f"/api/albums/{a['id']}").json();self.assertEqual(len(details["proposals"]),5)
        self.assertEqual(self.client.post("/api/jobs/apply",json={"confirmed":True,"all_certain":True}).status_code,403)
        jid=self.post("/jobs/apply",{"confirmed":True,"all_certain":True})["job_id"];self.drain()
        row=self.app.state.db.one("SELECT state FROM jobs WHERE id=?",(jid,))
        self.assertEqual(row["state"],"completed",self.app.state.db.all("SELECT target,error FROM job_items WHERE job_id=?",(jid,)))
        for p in files:
            with p.open("rb") as f:
                tags=read_audio(f)["tags"];self.assertEqual(tags.get("release_id"),RID,(p,tags));self.assertEqual(tags.get("albumartist"),"Fixture Artist")
        self.assertEqual(audio,[pcm(p) for p in files])
        hist=self.client.get("/api/history?state=applied").json()["items"];self.assertEqual(len(hist),5);self.assertTrue(all(x["state"]=="applied" for x in hist))
        self.post("/jobs/undo",{"confirmed":True,"operation_ids":[h["id"] for h in hist]});self.drain()
        self.assertEqual(hashes,[sha(p) for p in files])
    def test_cover_settings_and_local_roundtrip(self):
        files=self.make_files()
        image=io.BytesIO();Image.new("RGB",(400,400),"red").save(image,format="PNG")
        with files[0].open("r+b") as f:write_audio(f,{},("image/png",image.getvalue()))
        Image.new("RGB",(400,400),"blue").save(files[0].parent/"cover.jpg")
        hashes=[sha(p) for p in files]
        self.post("/jobs/scan",{"match_after":True});self.drain()
        row=self.client.get("/api/albums").json()["items"][0]
        aid=row["id"]
        self.assertEqual(row["cover"]["kind"],"existing")
        self.assertEqual(self.client.get(f"/api/albums/{aid}").json()["cover"]["source"],"embedded")
        thumb=self.client.get(f"/api/albums/{aid}/cover?cached_only=true")
        self.assertEqual(thumb.status_code,200)
        with Image.open(io.BytesIO(thumb.content)) as art:self.assertLessEqual(max(art.size),200)
        s=self.client.get("/api/covers/settings").json()
        payload={k:s[k] for k in ("sources","enabled","min_size","cache_mb","missing_only","embed_default")}
        payload.update(enabled=["local"],fanart_project_key="fixture-private-key")
        result=self.post("/covers/settings",payload)
        self.assertTrue(result["fanart_project_configured"])
        self.assertNotIn("fixture-private-key",str(result))
        self.assertEqual(self.client.post("/api/covers/settings",json=payload).status_code,403)
        self.assertEqual(self.client.get("/api/covers/report").json()["items"][0]["missing"],4)
        r=self.post(f"/albums/{aid}/covers/search",{"refresh":False})
        self.assertEqual(len(r["items"]),1,r)
        row=r["items"][0];self.assertEqual(row["source"],"local");self.assertEqual(row["width"],400)
        ident=row["id"]
        self.assertEqual(self.client.get(f"/api/albums/{aid}/covers/{ident}").headers["content-type"],"image/jpeg")
        self.assertEqual(self.post(f"/albums/{aid}/covers/choose",{"candidate_id":ident})["planned"],4)
        self.assertEqual(self.post("/covers/cache/clear",{})["selected"],1)
        self.assertEqual(hashes,[sha(p) for p in files])
        jid=self.post("/jobs/apply",{"confirmed":True,"album_ids":[aid],"fields":["has_cover"],"artwork":True})["job_id"]
        self.drain()
        self.assertEqual(self.app.state.db.one("SELECT state FROM jobs WHERE id=?",(jid,))["state"],"completed",self.app.state.db.all("SELECT target,error FROM job_items WHERE job_id=?",(jid,)))
        for p in files:
            with p.open("rb") as f:self.assertTrue(read_audio(f)["tags"].get("has_cover"),p)
        self.assertEqual(sha(files[0]),hashes[0])
        self.assertEqual(self.client.get("/api/covers/report").json()["total"],0)
        hist=self.client.get("/api/history?state=applied").json()["items"];self.assertEqual(len(hist),4)
        self.post("/jobs/undo",{"confirmed":True,"operation_ids":[h["id"] for h in hist]});self.drain()
        self.assertEqual(hashes,[sha(p) for p in files])
    def test_cover_remote_lookup_and_cache(self):
        self.make_files();self.post("/jobs/scan",{"match_after":True});self.drain()
        aid=self.client.get("/api/albums").json()["items"][0]["id"]
        image=io.BytesIO();Image.new("RGB",(500,500),"green").save(image,format="JPEG")
        data=image.getvalue();calls=[]
        def handle(req):
            calls.append(str(req.url))
            if req.url.host=="coverartarchive.org":
                self.assertIn(RID,req.url.path)
                return httpx.Response(200,content=data)
            if req.url.host=="webservice.fanart.tv":
                self.assertEqual(req.headers.get("api-key"),"fixture-key")
                return httpx.Response(200,json={"albums":{RG:{"albumcover":[{"url":"https://assets.fanart.tv/fixture.jpg"}]}}})
            if req.url.host=="assets.fanart.tv":
                self.assertNotIn("api-key",req.headers)
                return httpx.Response(200,content=data)
            self.fail(str(req.url))
        manager=self.app.state.covers
        manager.http.close()
        manager.http=httpx.Client(transport=httpx.MockTransport(handle))
        s=manager.settings()
        self.post("/covers/settings",{**s,"enabled":["caa","fanart"],"fanart_project_key":"fixture-key"})
        result=self.post(f"/albums/{aid}/covers/search",{})
        self.assertEqual({r["source"] for r in result["items"]},{"caa","fanart"},result)
        n=len(calls)
        self.post(f"/albums/{aid}/covers/search",{})
        self.assertEqual(len(calls),n)
        self.assertEqual(manager.write_image(aid)[1],data)
        self.post("/covers/settings",{**s,"enabled":["fanart"]})
        self.assertIsNone(manager.write_image(aid))
        manager.http.close()
    def test_setup_one_time_and_persistence(self):
        self.assertFalse((self.p/"data"/"bootstrap-token").exists())
        app=create_app(Config(self.root,self.p/"data",allowed_hosts=("testserver",)),provider_factory=FixtureProvider,start_worker=False)
        client=TestClient(app)
        self.assertFalse(client.get("/api/session").json()["setup_required"])
        self.assertEqual(client.post("/api/setup",json={"username":"new-owner","password":"different-password-123"}).status_code,409)
        self.assertEqual(client.post("/api/login",json={"username":"new-owner","password":"fixture-password-123"}).status_code,401)
        self.assertEqual(client.post("/api/login",json={"username":"fixture-admin","password":"fixture-password-123"}).status_code,200)
    def test_fresh_setup_validation(self):
        app=create_app(Config(self.root,self.p/"empty",allowed_hosts=("testserver",)),provider_factory=FixtureProvider,start_worker=False)
        client=TestClient(app)
        self.assertEqual(client.get("/health").status_code,200)
        self.assertTrue(client.get("/api/session").json()["setup_required"])
        self.assertEqual(client.get("/api/dashboard").status_code,401)
        self.assertEqual(client.post("/api/login",json={"username":"admin","password":"fixture-password-123"}).status_code,401)
        self.assertEqual(client.post("/api/setup",json={"username":"a","password":"fixture-password-123"}).status_code,400)
        self.assertEqual(client.post("/api/setup",json={"username":"admin","password":"short"}).status_code,400)
        self.assertEqual(client.post("/api/setup",json={"username":"admin","password":"fixture-password-123"},headers={"Origin":"http://other.example"}).status_code,403)
        self.assertEqual(client.post("/api/setup",json={"username":"admin","password":"fixture-password-123"},headers={"Origin":"http://testserver"}).status_code,200)
        self.assertFalse(client.get("/api/session").json()["setup_required"])
    def test_legacy_password_migrates(self):
        with self.app.state.db.connect() as c:c.execute("DELETE FROM settings WHERE key='admin_username'")
        app=create_app(Config(self.root,self.p/"data",allowed_hosts=("testserver",)),provider_factory=FixtureProvider,start_worker=False)
        client=TestClient(app)
        self.assertFalse(client.get("/api/session").json()["setup_required"])
        self.assertEqual(client.post("/api/login",json={"username":"admin","password":"fixture-password-123"}).status_code,200)
    def test_path_guard(self):
        outside=self.p/"outside.mp3";outside.write_bytes(b"fixture")
        (self.root/"link.mp3").symlink_to(outside)
        for path in ("../outside.mp3","/etc/passwd","link.mp3"):
            with self.assertRaises((SafetyError,OSError)):
                with safe_file(self.root,path):pass
        self.assertEqual(self.client.post("/api/jobs/scan",json={"scope":"../"},headers=self.headers).status_code,409)

if __name__=="__main__":unittest.main()

