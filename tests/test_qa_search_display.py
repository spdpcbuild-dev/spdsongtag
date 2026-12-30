"""QA regressions for Unicode literal searching and readable job target labels."""
import pathlib
import tempfile
import unittest

from fastapi.testclient import TestClient

from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import dumps, now
from spdsongtag.events import record_event


class Offline:
    def __init__(self, *args): pass
    def close(self): pass


class QaSearchDisplayTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        path = pathlib.Path(self.temp.name)
        root = path / "music"
        root.mkdir()
        self.app = create_app(Config(root, path/"data", allowed_hosts=("testserver",)),
                              provider_factory=Offline, start_worker=False)
        self.client = TestClient(self.app)
        self.client.post("/api/setup", json={"username":"fixture-admin","password":"fixture-password-123"})
        self.db = self.app.state.db
        with self.db.connect() as c:
            for i, (title, artist, folder) in enumerate((
                ("Łuna_A", "Żółć", "Łuna_A"), ("ŁunaXA", "Żółć", "ŁunaXA"),
                ("Świat", "Inny", "Świat")), 1):
                c.execute("""INSERT INTO albums(id,group_key,folder,title,artist,updated)
                  VALUES(?,?,?,?,?,?)""", (i,folder,folder,title,artist,now()))
                c.execute("""INSERT INTO files(id,path,folder,group_key,tags,hint,format,size,scanned)
                  VALUES(?,?,?,?,?,?,?,?,?)""", (i,folder+"/a.flac",folder,folder,
                  dumps({"title":title,"artist":artist,"album":folder}),"{}","flac",1,now()))
            c.execute("""INSERT INTO proposals(id,album_id,file_id,version,source,score,old,new,digest,mtime_ns,size)
              VALUES(11,1,1,'v1','manual',95,'{}','{}','fixture',0,1)""")
            c.execute("""INSERT INTO organization_plans(id,album_id,state,document,created,updated)
              VALUES('rename-plan',1,'applied','{}',?,?)""",(now(),now()))
            for i,(kind,target) in enumerate((("match","1"),("apply","11"),("organize","rename-plan"),
                    ("organize_undo","rename-plan"),("scan","!directory:Łuna_A")),1):
                c.execute("INSERT INTO jobs(id,kind,state,params,created,current) VALUES(?,?,'failed','{}',?,?)",
                          (i,kind,now(),target))
                c.execute("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','audio_parse_error')",
                          (i,target))
        record_event(self.db,category="job",action="scan",state="failed",path="Łuna_A/a.flac",detail="audio_parse_error")

    def tearDown(self):
        self.client.close()
        self.app.state.covers.close()
        self.temp.cleanup()

    def test_unicode_casefold_and_literal_wildcards(self):
        for endpoint in ("/api/albums", "/api/library?kind=tracks", "/api/library?kind=folders"):
            sep = "&" if "?" in endpoint else "?"
            self.assertEqual(self.client.get(endpoint+sep+"q=łUNA").json()["total"],2)
            self.assertEqual(self.client.get(endpoint+sep+"q=łuna_a").json()["total"],1)
            self.assertEqual(self.client.get(endpoint+sep+"q=%25").json()["total"],0)
        self.assertEqual(self.client.get("/api/library?kind=artists&q=żÓŁĆ").json()["total"],1)
        self.assertEqual(self.client.get("/api/history?category=job&q=łuna_a").json()["total"],1)
        self.assertEqual(len(self.client.get("/api/history/export?format=json&category=job&q=łuna_a").json()),1)

    def test_current_and_error_targets_resolve_without_changing_id(self):
        jobs = {row["kind"]:row for row in self.client.get("/api/jobs").json()["items"]}
        self.assertEqual(jobs["match"]["current"],"1")
        self.assertEqual(jobs["match"]["current_album"],"Łuna_A")
        self.assertEqual(jobs["apply"]["current_path"],"Łuna_A/a.flac")
        self.assertEqual(jobs["organize"]["current_path"],"Łuna_A")
        self.assertEqual(jobs["organize_undo"]["current_album"],"Łuna_A")
        self.assertEqual(jobs["scan"]["current_path"],"Łuna_A")
        errors={row["job_id"]:row for row in self.client.get("/api/errors").json()["items"]}
        self.assertEqual(errors[3]["target"],"rename-plan")
        self.assertEqual(errors[3]["album"],"Łuna_A")
        self.assertEqual(errors[2]["path"],"Łuna_A/a.flac")
        self.assertEqual(self.client.get("/api/jobs/3/errors").json()["items"][0]["path"],"Łuna_A")
