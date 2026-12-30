"""Operational audit with only synthetic labels, files and provider data."""
import csv
import io
import pathlib
import tempfile
import unittest
from fastapi.testclient import TestClient
from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import dumps, now
from spdsongtag.events import event_context, record_event, prune


class Offline:
    def __init__(self,*args):pass
    def close(self):pass


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=pathlib.Path(self.temp.name)
        library=self.path/'music';library.mkdir()
        self.app=create_app(Config(library,self.path/'data',allowed_hosts=('testserver',)),provider_factory=Offline,start_worker=False)
        self.client=TestClient(self.app)
        self.client.post('/api/setup',json={'username':'fixture-admin','password':'fixture-password-123'})
        self.csrf=self.client.get('/api/session').json()['csrf']
        self.db=self.app.state.db
        with self.db.connect() as c:
            c.execute("INSERT INTO albums(id,group_key,folder,title,artist,updated) VALUES(1,'fixture','Example','Album','Artist',?)",(now(),))
            c.execute("INSERT INTO files(id,path,folder,group_key,tags,hint,format,scanned) VALUES(1,'Example/track.flac','Example','fixture','{}','{}','flac',?)",(now(),))
            c.execute("INSERT INTO jobs(id,kind,state,params,created) VALUES(1,'apply','completed',?,?)",(dumps({'automation_run':5}),now()))
            c.execute("INSERT INTO proposals(id,album_id,file_id,version,source,score,old,new,digest,mtime_ns,size) VALUES(1,1,1,'v1','MusicBrainz',95,?,?, 'fixture',0,1)",(dumps({'title':'Old'}),dumps({'title':'=Formula'})))
            c.execute("INSERT INTO journal(id,job_id,file_id,proposal_id,path,state,before_hash,after_hash,snapshot,fields,created,changed) VALUES('fixture',1,1,1,'Example/track.flac','applied','before','after','private.bin',?,?,?)",(dumps({'title':'=Formula'}),now(),now()))

    def tearDown(self):
        self.client.close();self.app.state.covers.close();self.temp.cleanup()

    def test_operational_filter_export_context_and_no_secrets(self):
        t=event_context.set({'job_id':1,'run_id':5,'album_id':1})
        try:
            record_event(self.db,category='provider',action='lookup',state='deferred',source='musicbrainz',detail='provider_rate_limited',http_status=429,duration_ms=11.2,retry_after=60)
            record_event(self.db,category='provider',action='lookup',state='failed',source='musicbrainz',detail='https://invalid/?key=FIXTURE_SECRET',path='https://invalid/?key=FIXTURE_SECRET')
            record_event(self.db,category='artwork',action='download',state='success',source='caa',detail='provider_response_received',http_status=200)
        finally:event_context.reset(t)
        response=self.client.get('/api/history?category=provider&run_id=5&source=musicbrainz&state=deferred')
        self.assertEqual(response.status_code,200)
        data=response.json();self.assertEqual(data['total'],1)
        row=data['items'][0];self.assertEqual((row['job_id'],row['run_id'],row['album_id']),(1,5,1))
        self.assertEqual((row['http_status'],row['retry_after']),(429,60));self.assertFalse(row['verified_write'])
        self.assertIn('provider',data['facets']['categories'])
        self.assertEqual(self.client.get('/api/history/export?format=json&category=provider&state=deferred').json()[0],row)
        self.assertNotIn('FIXTURE_SECRET',self.client.get('/api/history/export?format=json').text)
        self.assertNotIn('private.bin',self.client.get('/api/history/export?format=json').text)
        self.assertEqual(self.client.get('/api/history?category=not-a-category').status_code,422)
        self.assertEqual(self.client.get('/api/history?since=99999999999&until=1').status_code,400)
        self.assertEqual(TestClient(self.app).get('/api/history').status_code,401)
        self.assertEqual(TestClient(self.app).get('/api/history/export').status_code,401)

    def test_verified_apply_and_undo_preserve_two_distinct_events(self):
        self.assertEqual(self.client.get('/api/history?category=tags').json()['total'],1)
        first=[{'field':'title','before':'Old','after':'=Formula'}]
        second=[{'field':'title','before':'=Formula','after':'Old'}]
        for _ in range(2):record_event(self.db,category='tags',action='apply',state='applied',operation_id='fixture',job_id=1,file_id=1,album_id=1,path='Example/track.flac',changes=first)
        apply=self.client.get('/api/history?category=tags').json()
        self.assertEqual(apply['total'],1);self.assertEqual(apply['items'][0]['id'],'fixture')
        self.assertTrue(apply['items'][0]['undo_available'])
        with self.db.connect() as c:
            c.execute("UPDATE journal SET state='undone',changed=? WHERE id='fixture'",(now(),))
            record_event(self.db,c=c,category='tags',action='undo',state='undone',operation_id='fixture',job_id=1,album_id=1,file_id=1,path='Example/track.flac',changes=second)
        rows=self.client.get('/api/history?category=tags').json()['items']
        self.assertEqual(len(rows),2);self.assertEqual(len({r['id'] for r in rows}),2)
        self.assertEqual(rows[0]['changes'],second);self.assertEqual(rows[1]['changes'],first)
        self.assertTrue(all(r['verified_write'] and not r['undo_available'] for r in rows))
        export=self.client.get('/api/history/export?format=csv&category=tags').text
        self.assertIn("'=Formula",export)
        self.assertNotIn('private.bin',export)
        # Routine telemetry cleanup never touches rollback journals or audit writes.
        record_event(self.db,category='provider',action='lookup',state='success',source='musicbrainz')
        with self.db.connect() as c:
            c.execute('UPDATE audit_events SET created=?',(now()-366*86400,));prune(c)
        self.assertEqual(self.client.get('/api/history?category=provider').json()['total'],0)
        self.assertEqual(self.client.get('/api/history?category=tags').json()['total'],2)
        self.assertEqual(self.db.one('SELECT COUNT(*) AS n FROM journal')['n'],1)

    def test_legacy_organization_is_filtered_and_not_a_duplicate(self):
        document={'folder_before':'Example','folder_after':'New example','files':[{'before':'Example/track.flac','after':'New example/track.flac','tags':{'title':'hidden'},'digest':'hidden-digest'}], 'before_inventory':{'hidden':'data'}}
        with self.db.connect() as c:c.execute("INSERT INTO organization_plans(id,album_id,state,document,created,updated) VALUES('legacy',1,'applied',?,?,?)",(dumps(document),now(),now()))
        report=self.client.get('/api/history?category=organizer').json()
        self.assertEqual(report['total'],1);item=report['items'][0]
        self.assertEqual(item['changes'],[{'field':'folder','before':'Example','after':'New example'},{'field':'file','before':'Example/track.flac','after':'New example/track.flac'}])
        self.assertTrue(item['verified_write']);self.assertNotIn('hidden',str(item))
        record_event(self.db,category='organizer',action='rename',state='applied',operation_id='legacy',album_id=1,path='Example',changes=item['changes'])
        self.assertEqual(self.client.get('/api/history?category=organizer').json()['total'],1)

    def test_retention_settings_and_automatic_retry_safety(self):
        headers={'X-CSRF-Token':self.csrf}
        self.assertEqual(self.client.post('/api/history/settings',json={'retention_days':14},headers=headers).json(),{'retention_days':14})
        self.assertEqual(self.client.get('/api/history/settings').json(),{'retention_days':14})
        self.assertEqual(self.client.post('/api/history/settings',json={'retention_days':2},headers=headers).status_code,422)
        self.assertEqual(self.client.post('/api/history/settings',json={'retention_days':14}).status_code,403)
        with self.db.connect() as c:c.execute("UPDATE jobs SET state='completed_with_errors' WHERE id=1")
        self.assertEqual(self.client.post('/api/jobs/1/retry',headers=headers).status_code,409)

    def test_large_history_page_and_legacy_items_are_not_duplicated(self):
        stamp=now()
        with self.db.connect() as c:
            c.executemany("INSERT INTO audit_events(created,category,action,state,source,detail,job_id,run_id,album_id,file_id,changes) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ((stamp+i/1000,'provider' if i%2 else 'artwork','lookup','deferred' if i%5==0 else 'success',
                  'musicbrainz' if i%2 else 'caa','provider_rate_limited' if i%5==0 else 'provider_response_received',
                  1,5,1,1,'[]') for i in range(20000)))
            # The journal already verifies proposal 1, so that completed item
            # must not appear as a second, falsely skipped mutation.
            c.execute("INSERT INTO job_items(job_id,target,state) VALUES(1,'1','completed')")
        params='category=provider&state=deferred&job_id=1&run_id=5&limit=25'
        first=self.client.get('/api/history?'+params).json()
        second=self.client.get('/api/history?'+params+'&page=2').json()
        self.assertEqual(first['total'],2000)
        self.assertEqual(second['total'],2000)
        self.assertEqual(len(first['items']),25)
        self.assertFalse({r['id'] for r in first['items']} & {r['id'] for r in second['items']})
        self.assertEqual(self.client.get('/api/history?category=tags').json()['total'],1)
        recent=self.client.get('/api/history?limit=25').json()['items']
        reference=self.client.get('/api/history?limit=25&q=lookup').json()['items']
        self.assertEqual([r['id'] for r in recent],[r['id'] for r in reference])
        record_event(self.db,category='provider',action='lookup',state='deferred',source='musicbrainz',
                     detail='provider_rate_limited',job_id=1,run_id=5)
        fresh=self.client.get('/api/history?'+params).json()
        self.assertEqual(fresh['total'],2001)  # advisory facet cache never caches real events/count
