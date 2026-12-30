"""Synthetic metadata only; no external provider or real library access."""
import unittest
from spdsongtag.db import dumps
from spdsongtag.matching import (candidate_changes,credit_fields,find_candidates,finish)
from spdsongtag.tags import infer

def uid(n):return f"00000000-0000-4000-8000-{n:012d}"
def artist(name,number,join=""):return {"name":name,"artist":{"name":name,"id":uid(number)},"joinphrase":join}
MAIN=artist("Fixture Artist",99)
GUEST=artist("Fixture Guest",100)
def recording(n,title,ac=None,length=120000):
    return {"id":uid(n),"title":title,"artist-credit":ac or [MAIN],"length":length}
def release(n=1,year="2000",title="Fixture Album"):
    credits=[dict(MAIN,joinphrase=" feat. "),GUEST]
    return {"id":uid(n),"title":title,"date":year,"artist-credit":[MAIN],
            "release-group":{"id":uid(200),"first-release-date":"2000","primary-type":"Album","secondary-types":[]},
            "media":[{"position":d,"tracks":[{"position":1,"id":uid(300+d),"recording":recording(400+d,s,credits if d==2 else None),
            "length":120000}]} for d,s in ((1,"Fixture Song"),(2,"Fixture Duo"))]}
def file(n,path,tags=None,length=120):
    tags=tags or {};h=infer(path,tags)
    return dict(id=n,path=path,tags=dumps(tags),hint=dumps(h),length=length)
def album(f):
    from spdsongtag.db import loads
    h=loads(f["hint"])
    return {"title":h["album"] or h["title"],"artist":h["artist"]}
class Mock:
    def __init__(self,releases=(),recordings=(),truncated=False):
        self.releases={r["id"]:r for r in releases};self.recordings={r["id"]:r for r in recordings};self.calls=[];self.truncated=truncated
    def search_releases(self,title,artist):
        self.calls.append(("release",title,artist))
        rows=[{"id":k,"score":100} for k in self.releases]
        return {"releases":rows,"count":len(rows)+(1 if self.truncated else 0)}
    def release(self,rid):return self.releases.get(rid)
    def search_recordings(self,title,artist):
        self.calls.append(("recording",title,artist))
        rows=list(self.recordings.values())
        return {"recordings":rows,"count":len(rows)+(1 if self.truncated else 0)}
    def recording(self,rid):return self.recordings.get(rid)
    def search_groups(self,*a):return {}
    def group_releases(self,*a):return []
    def fingerprint(self,*a):return []
class EvidenceTest(unittest.TestCase):
    def files(self):
        # Deliberately stale title, album, artist and track tags; paths and
        # actual lengths are corroborating evidence.
        return [file(1,"Albums/Fixture Artist - 2000 - Fixture Album/CD1/01 - Fixture Song.flac",
                    {"title":"Wrong","album":"Wrong","artist":"Wrong","track":"7"}),
                file(2,"Albums/Fixture Artist - 2000 - Fixture Album/CD2/FIXTURE ARTIST - CD02-01 - Fixture Duo.flac")]
    def test_explicit_folder_first_multidisc_guest_original_year(self):
        fs=self.files()
        p=Mock([release()])
        cs,state=find_candidates(p,album(fs[0]),fs,threshold=75)
        self.assertEqual(p.calls[0],("release","Fixture Album","Fixture Artist"))
        self.assertEqual(state,"matched",cs)
        self.assertTrue(cs[0]["auto_eligible"])
        changes=candidate_changes(cs[0],cs[0]["mapping"][1])
        self.assertEqual(changes["mainartist"],"Fixture Artist")
        self.assertEqual(changes["guest"],"Fixture Guest")
        self.assertEqual(changes["originaldate"],"2000")
        self.assertEqual(changes["disc"],"2")
    def test_mixed_and_root_files_are_separate_recording_only(self):
        f1=file(1,"Składanki/Rock/Fixture Artist - Fixture Song.flac",{"album":"Rock"})
        f2=file(2,"Składanki/Rock/Other Person - Other Song.flac",{"album":"Rock"})
        self.assertNotEqual(infer(f1["path"],{})["group_key"],infer(f2["path"],{})["group_key"])
        self.assertTrue(infer(f1["path"],{"album":"Rock"})["recording_only"])
        p=Mock(recordings=[recording(1,"Fixture Song")])
        cs,state=find_candidates(p,album(f1),[f1],threshold=75)
        self.assertEqual(p.calls[0],("recording","Fixture Song","Fixture Artist"))
        self.assertEqual(state,"matched")
        changes=candidate_changes(cs[0],cs[0]["mapping"][0])
        self.assertTrue(cs[0]["recording_only"])
        self.assertFalse(cs[0]["has_cover"])
        self.assertNotIn("release_id",changes)
        self.assertNotIn("album",changes)
        self.assertNotIn("track",changes)
        self.assertNotIn("originaldate",changes)
        self.assertTrue(infer("Fixture Artist - Fixture Song.flac",{"album":"Any"})["recording_only"])
    def test_folder_without_tags_and_number(self):
        h=infer("Fixture Artist/Fixture Album/Fixture Song.flac",{})
        self.assertFalse(h["recording_only"])
        self.assertEqual(h["album"],"Fixture Album")
        self.assertEqual(h["artist"],"Fixture Artist")
    def test_ambiguous_release_even_different_recording_ids(self):
        fs=self.files();r=release(2,"2005")
        for m in r["media"]:m["tracks"][0]["recording"]["id"]=uid(800+m["position"])
        cs,state=find_candidates(Mock([release(),r]),album(fs[0]),fs,threshold=75,min_margin=0)
        self.assertEqual(state,"review",cs)
        self.assertTrue(cs[0]["reasons"]["ambiguous_edition"])
    def test_explicit_edition_conflict_blocks(self):
        fs=self.files()
        bad=release(year="2010");bad["release-group"]["first-release-date"]="2010"
        cs,state=find_candidates(Mock([bad]),album(fs[0]),fs,threshold=60)
        self.assertEqual(state,"review")
        self.assertTrue(cs[0]["reasons"]["folder_year_conflict"])
    def test_no_invented_release_from_recording(self):
        f=file(1,"Loose/Fixture Artist - Fixture Song.flac",length=0)
        cs,state=find_candidates(Mock(recordings=[recording(1,"Fixture Song")]),album(f),[f],threshold=75)
        self.assertEqual(cs[0]["score"],75)
        self.assertEqual(state,"review") # exact name without duration/identity
    def test_inclusive_threshold_and_margin_independent_safety(self):
        def c(score,coherent=True,id="one"):
            return dict(id=id,score=score,coverage=1,complete=True,coherent=coherent,id_conflict=False,
                        release_conflict=False,strong_edition=False,mapped=1,signature=[id],reasons={})
        for score in [74,75,76]:
            cs,state=finish([c(score)],75,10,False)
            self.assertEqual(state,"matched" if score>=75 else "review")
        for cs in ([c(99,False)],[c(99),c(98,id="two")],[c(99),c(99,id="two")]):
            self.assertEqual(finish(cs,75,10,False)[1],"review")
        self.assertEqual(finish([c(99)],75,10,True)[1],"review")
    def test_unstructured_collaboration_is_not_guest(self):
        self.assertNotIn("guest",credit_fields([dict(MAIN,joinphrase=" & "),GUEST]))
        self.assertNotIn("guest",credit_fields([artist("Fixture & Friends",99)]))
        self.assertEqual(credit_fields([dict(MAIN,joinphrase=" featuring "),GUEST])["guest"],"Fixture Guest")
    def test_metadata_cache_short_negative_and_not_errors(self):
        import httpx
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from spdsongtag.config import Config
        from spdsongtag.db import DB,now
        from spdsongtag.providers import Providers,ProviderError
        with TemporaryDirectory() as d:
            base=Path(d);cfg=Config(base/"music",base/"data",mb_interval=0)
            db=DB(cfg.data/"db");responses=[(200,{"recordings":[]}), (200,{"error":"unavailable"}), (200,{"recordings":[recording(1,"Fixture Song")]})]
            calls=[]
            def handle(req):
                calls.append(req.url)
                status,body=responses.pop(0)
                return httpx.Response(status,json=body)
            provider=Providers(db,cfg,httpx.Client(transport=httpx.MockTransport(handle)))
            try:
                self.assertEqual(provider.search_recordings("Missing","Nobody")["recordings"],[])
                self.assertEqual(provider.search_recordings("Missing","Nobody")["recordings"],[])
                self.assertEqual(len(calls),1)
                self.assertLessEqual(db.one("SELECT expires FROM http_cache")["expires"]-now(),900)
                with self.assertRaises(ProviderError):provider.search_recordings("Fixture Song","Fixture Artist")
                self.assertTrue(provider.search_recordings("Fixture Song","Fixture Artist")["recordings"])
                self.assertEqual(len(calls),3)
            finally:provider.close()
if __name__=="__main__":unittest.main()
