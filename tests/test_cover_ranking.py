"""Artwork selection is local/metadata-only and does not change library files."""
import hashlib
import io
import pathlib
import subprocess
import tempfile
import unittest

import httpx
from PIL import Image

from spdsongtag.config import Config
from spdsongtag.covers import CoverManager
from spdsongtag.db import DB, dumps, now
from spdsongtag.filesystem import SafetyError
from spdsongtag.tags import write_audio

RID="00000000-0000-4000-8000-000000000001"
RID2="00000000-0000-4000-8000-000000000002"
RG="00000000-0000-4000-8000-000000000003"

def picture(color,size=500):
    buf=io.BytesIO()
    Image.new("RGB",(size,size),color).save(buf,format="PNG")
    return buf.getvalue()

def release(ident=RID,*,complete=True,strong=False):
    return {"id":ident,"complete":complete,"coverage":1,"strong_edition":strong,
            "release_group_id":RG,"reasons":{"album_similarity":100,"artist_similarity":100}}

class CoverRanking(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=pathlib.Path(self.temp.name)
        self.root=path/"music"; self.root.mkdir()
        self.album_folder=self.root/"Artist"/"Album"
        self.album_folder.mkdir(parents=True)
        self.disc=self.album_folder/"CD01";self.disc.mkdir()
        self.db=DB(path/"data"/"index.db")
        self.cfg=Config(self.root,path/"data")
        self.calls=[]
        self.png=picture("green")
        self.png2=picture("blue")
        self.http=httpx.Client(transport=httpx.MockTransport(self.response))
        self.manager=CoverManager(self.db,self.cfg,object(),self.http)
        # Tests exercise persistent data and actual artwork reading, without audio
        # download or copying any music. Dummy file is deliberately unparseable.
        self.dummy=self.disc/"01.mp3"
        self.dummy.write_bytes(b"fixture")
        with self.db.connect() as c:
            c.execute("INSERT INTO albums(id,group_key,folder,title,artist,candidates,selected,version,state,updated) VALUES(1,?,?,?,?,?,?,?,?,?)",
                      ("album:Artist/Album","Artist/Album","Album","Artist",dumps([release(),release(RID2)]),RID,"v1","matched",now()))
            c.execute("INSERT INTO files(path,folder,group_key,tags,hint,format,scanned,digest,mtime_ns,size) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("Artist/Album/CD01/01.mp3","Artist/Album/CD01","album:Artist/Album",dumps({}),dumps({}),"mp3",now(),hashlib.sha256(b"fixture").hexdigest(),1,7))
        self.db.set_setting("cover_settings",{**self.manager.settings(),"enabled":["local","caa","caa_group"]})

    def tearDown(self):
        self.http.close();self.temp.cleanup()

    def response(self,request):
        self.calls.append(str(request.url))
        if RID2 in request.url.path:return httpx.Response(200,content=self.png2)
        return httpx.Response(200,content=self.png)

    def test_view_local_front_without_network_or_cache_writes(self):
        (self.album_folder/"folder.png").write_bytes(self.png2)
        (self.album_folder/"front.png").write_bytes(self.png)
        self.assertEqual(self.manager.display(1),("image/png",self.png))
        self.assertEqual(self.calls,[])
        self.assertEqual(self.manager.stats()["images"],0)
        preview=self.manager.display(1,thumbnail=True)
        self.assertEqual(preview[0],"image/jpeg")
        with Image.open(io.BytesIO(preview[1])) as art:self.assertEqual(art.size,(200,200))
        self.assertEqual(self.manager.display(1,thumbnail=True),preview)
        self.assertEqual(self.manager.stats()["images"],0)
        self.assertEqual(self.dummy.read_bytes(),b"fixture")
        result=self.manager.candidates(1)
        self.assertEqual(result["items"][0]["source"],"local")
        self.assertTrue(any("exact_release_front" in r["evidence"] for r in result["items"]))
        # Local copies differ, so never automatically copy either.
        self.assertIsNone(self.manager.automatic_candidate(1))

    def test_embedded_front_from_actual_silent_fixture_takes_priority(self):
        subprocess.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-t","1","-c:a","libmp3lame",str(self.dummy)],check=True)
        with self.dummy.open("r+b") as f:write_audio(f,{},("image/png",self.png))
        (self.album_folder/"front.png").write_bytes(self.png2)
        original=self.dummy.read_bytes()
        self.db.set_setting("cover_settings",{**self.manager.settings(),"enabled":["embedded","local","caa"]})
        # Deliberately stale index: cover was added after the scan.
        self.assertEqual(self.manager.display(1),("image/png",self.png))
        self.assertEqual(self.dummy.read_bytes(),original)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.manager.stats()["images"],0)

    def test_remote_candidates_cached_ranked_exact_and_release_switch(self):
        self.assertIsNone(self.manager.display(1))
        self.assertEqual(self.calls,[])
        result=self.manager.candidates(1)
        self.assertEqual(result["items"][0]["source"],"caa")
        self.assertGreater(result["items"][0]["score"],result["items"][1]["score"])
        self.assertTrue(result["items"][0]["auto_safe"])
        self.assertFalse(result["items"][1]["auto_safe"])
        self.assertEqual(result["best_id"],result["items"][0]["id"])
        calls=len(self.calls)
        result2=self.manager.candidates(1)
        self.assertEqual(result2["best_id"],result["best_id"])
        self.assertEqual(len(self.calls),calls)
        self.assertEqual(self.manager.display(1)[1],self.png)
        self.assertEqual(len(self.calls),calls)
        candidate=self.manager.automatic_candidate(1,75)
        self.assertEqual(candidate["id"],result["best_id"])
        self.assertIsNone(self.manager.automatic_candidate(1,candidate["score"]+1))
        self.assertEqual(self.manager.automatic_candidate(1,candidate["score"])["id"],candidate["id"])
        with self.db.connect() as c:
            c.execute("UPDATE albums SET selected=?,version='v2' WHERE id=1",(RID2,))
        self.assertIsNone(self.manager.display(1))
        self.assertIsNone(self.manager.row(1,candidate["id"]))
        self.manager.candidates(1)
        self.assertEqual(self.manager.display(1)[1],self.png2)

    def test_stale_auto_choice_never_mutates_proposal(self):
        chosen=self.manager.automatic_candidate(1)
        self.assertIsNotNone(chosen)
        with self.db.connect() as c:
            c.execute("UPDATE albums SET version='manual' WHERE id=1")
        with self.assertRaisesRegex(SafetyError,"stale_proposal"):
            self.manager.choose(1,chosen["id"],expected_version="v1",expected_selected=RID,automatic=True)
        self.assertEqual(self.db.one("SELECT version FROM albums WHERE id=1")["version"],"manual")
        self.assertEqual(self.db.one("SELECT COUNT(*) AS n FROM proposals")["n"],0)
        result=self.manager.choose(1,chosen["id"],expected_version="manual",expected_selected=RID,automatic=True)
        self.assertEqual(result["planned"],1)
        self.assertIsNotNone(result["version"])
        self.assertIsNone(self.manager.automatic_candidate(1))
        self.assertEqual(self.dummy.read_bytes(),b"fixture")

    def test_unproven_release_holds_artwork_for_review(self):
        with self.db.connect() as c:
            c.execute("UPDATE albums SET candidates=? WHERE id=1",(dumps([release(complete=False)]),))
        result=self.manager.candidates(1)
        self.assertTrue(result["items"])
        self.assertTrue(all(not r["auto_safe"] for r in result["items"]))
        self.assertIsNone(self.manager.automatic_candidate(1,1))
        self.assertIsNone(self.manager.write_image(1))
        self.assertIsNone(self.manager.display(1))

    def test_shared_folder_and_path_escape(self):
        (self.album_folder/"front.png").write_bytes(self.png)
        with self.db.connect() as c:
            c.execute("INSERT INTO files(path,folder,group_key,tags,hint,format,scanned) VALUES(?,?,?,?,?,?,?)",
                      ("Artist/Album/CD01/02.mp3","Artist/Album/CD01","other",dumps({}),dumps({}),"mp3",now()))
        self.assertIsNone(self.manager.display(1))
        self.assertEqual(self.calls,[])
        # Unsafe symlink must not read artwork outside the music root.
        outside=self.root.parent/"outside.png";outside.write_bytes(self.png)
        (self.album_folder/"front.png").unlink()
        (self.album_folder/"front.png").symlink_to(outside)
        with self.db.connect() as c:c.execute("DELETE FROM files WHERE group_key='other'")
        self.assertIsNone(self.manager.display(1))

if __name__=="__main__":
    unittest.main()
