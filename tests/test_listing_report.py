"""Tests for globally sorted, bounded lists and verified journal reports; synthetic DB only."""
import pathlib
import tempfile
import unittest
from fastapi.testclient import TestClient
from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import dumps, now

class Offline:
    def __init__(self,*args):pass
    def close(self):pass

class ListingReportTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=pathlib.Path(self.temp.name)
        root=self.path/'music';root.mkdir()
        self.app=create_app(Config(root,self.path/'data',allowed_hosts=('testserver',)),provider_factory=Offline,start_worker=False)
        self.client=TestClient(self.app)
        self.client.post('/api/setup',json={'username':'fixture-admin','password':'fixture-password-123'})
        self.db=self.app.state.db
        with self.db.connect() as c:
            for i in range(1,231):
                folder=f'Album {i:03}'
                c.execute("INSERT INTO albums(id,group_key,folder,title,artist,state,score,updated) VALUES(?,?,?,?,?,'matched',?,?)",(i,folder,folder,f'Title {i:03}',f'Artist {i:03}',i%101,i))
                c.execute("INSERT INTO files(id,path,folder,group_key,tags,hint,format,length,bitrate,size,scanned) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(i,folder+'/a.flac',folder,folder,dumps({'title':f'Track {i:03}','track':str(i),'artist':f'Artist {i:03}','album':folder}),'{}','flac',float(i),400,1000+i,i))
            c.execute("INSERT INTO jobs(id,kind,state,params,created) VALUES(1,'apply','completed','{}',?)",(now(),))
            c.execute("INSERT INTO proposals(id,album_id,file_id,version,source,score,old,new,digest,mtime_ns,size) VALUES(1,1,1,'v1','MusicBrainz',95,?,?, 'fixture',0,1)",(dumps({'title':'Old'}),dumps({'title':'=Formula'})))
            c.execute("INSERT INTO journal(id,job_id,file_id,proposal_id,path,state,before_hash,after_hash,snapshot,fields,created,changed) VALUES('fixture',1,1,1,'Album 001/a.flac','applied','before','after','snapshot',?,?,?)",(dumps({'title':'=Formula'}),now(),now()))
            c.execute("INSERT INTO job_items(job_id,target,state) VALUES(1,'2','completed')")
    def tearDown(self):
        self.client.close()
        self.app.state.covers.close()
        self.temp.cleanup()
    def test_pagination_and_global_order(self):
        for size in (10,25,50,100,200):
            a=self.client.get(f'/api/albums?sort=title&direction=desc&limit={size}').json()
            self.assertEqual(a['total'],230)
            self.assertEqual(a['items'][0]['title'],'Title 230')
            self.assertEqual(len(a['items']),size)
        b=self.client.get('/api/library?kind=tracks&sort=track&direction=desc&page=2&limit=10').json()
        self.assertEqual(b['total'],230)
        self.assertEqual(b['items'][0]['tags']['track'],'220')
        self.assertEqual(self.client.get('/api/library?sort=bad').status_code,400)
        self.assertEqual(self.client.get('/api/albums?limit=201').status_code,422)
        self.assertEqual(self.client.get('/api/albums?sort=title%20DESC;DROP%20TABLE%20files').status_code,400)
    def test_artwork_and_progress_sort_before_pagination(self):
        with self.db.connect() as c:
            c.execute("UPDATE files SET tags=json_set(tags,'$.has_cover',1) WHERE id BETWEEN 210 AND 230")
            c.execute("INSERT INTO jobs(id,kind,state,params,created) VALUES(2,'apply','running','{}',?)",(now(),))
            c.execute("UPDATE jobs SET phase='work' WHERE id IN (1,2)")
            for n in range(10):
                c.execute("INSERT INTO job_items(job_id,target,state) VALUES(2,?,?)",(str(n),'completed' if n<3 else 'queued'))
        r=self.client.get('/api/albums?sort=artwork&direction=desc&page=2&limit=10')
        self.assertEqual(r.status_code,200)
        self.assertEqual([x['id'] for x in r.json()['items']],list(range(220,230)))
        self.assertTrue(all(x['cover']['kind']=='existing' for x in r.json()['items']))
        r=self.client.get('/api/albums?sort=artwork&direction=asc&page=1&limit=10')
        self.assertEqual([x['id'] for x in r.json()['items']],list(range(1,11)))
        r=self.client.get('/api/jobs?sort=progress&direction=asc&limit=1')
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['items'][0]['id'],2)
        r=self.client.get('/api/jobs?sort=progress&direction=desc&limit=1')
        self.assertEqual(r.json()['items'][0]['id'],1)
        self.assertEqual(self.client.get('/api/history?sort=details').status_code,200)

    def test_report_contains_actual_changes_and_safe_exports(self):
        report=self.client.get('/api/history?state=applied').json()['items'][0]
        self.assertEqual(report['state'],'applied')
        self.assertTrue(report['verified_write'])
        self.assertEqual(report['changes'],[{'field':'title','before':'Old','after':'=Formula'}])
        self.assertEqual(report['score'],95)
        self.assertNotIn('snapshot',report)
        skipped=self.client.get('/api/history?state=skipped').json()['items'][0]
        self.assertFalse(skipped['verified_write'])
        self.assertEqual(skipped['changes'],[])
        data=self.client.get('/api/history/export?format=json&state=applied').json()
        self.assertEqual(data[0]['changes'],report['changes'])
        csv=self.client.get('/api/history/export?format=csv').text
        self.assertIn("'=Formula",csv)
        self.assertNotIn('snapshot',csv)
        self.assertEqual(TestClient(self.app).get('/api/history/export').status_code,401)
