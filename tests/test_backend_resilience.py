"""Large synthetic inventory and fail-closed worker boundary regressions, no network/media."""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from spdsongtag.api import create_app
from spdsongtag.config import Config
from spdsongtag.db import DB,dumps,now
from spdsongtag.automation import DEFAULT,write_setting
from spdsongtag.jobs import Worker,new_job
from test_automation import FixtureProvider


class BackendResilienceTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.root=self.base/'music'
        self.root.mkdir()
        (self.root/'Albums').mkdir()
        self.cfg=Config(self.root,self.base/'data',allowed_hosts=('testserver',))

    def tearDown(self):
        self.temp.cleanup()

    def test_large_inventory_failure_classification_remains_local(self):
        db=DB(self.cfg.data/'db')
        worker=Worker(db,self.cfg,None)
        policy={**DEFAULT,'scopes':['Albums'],'enabled':True}
        n=13390;total=30995
        with db.connect(immediate=True) as c:
            write_setting(c,'automation',{'settings':policy,'revision':'fixture','paused':False,'next_run':now()+86400})
            rid=c.execute("INSERT INTO automation_runs(created,revision,policy) VALUES(?,?,?)",(now(),'fixture',dumps(policy))).lastrowid
            jid=new_job(db,'scan',{'automation_run':rid,'scope':'Albums'},c=c)
            worker.automation.begin_scan(c,jid,'Albums')
            c.executemany("INSERT INTO albums(id,group_key,folder,title,artist,updated) VALUES(?,?,?,?,?,?)",((i+1,f'album:Albums/{i:05}',f'Albums/{i:05}','Fixture','Fixture',now()) for i in range(n)))
            c.executemany("INSERT INTO files(path,folder,group_key,tags,hint,format,seen_job,scanned) VALUES(?,?,?,?,?,?,?,?)",((f'Albums/{i%n:05}/{i//n:02}.flac',f'Albums/{i%n:05}',f'album:Albums/{i%n:05}','{}','{}','FLAC',jid,now()) for i in range(total)))
            c.executemany("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','audio_parse_error')",((jid,f'Albums/{i:05}/broken.flac') for i in range(339)))
            c.execute("UPDATE automation_scan_stamps SET validated=1 WHERE job_id=?",(jid,))
            worker.automation.advance(c,{'id':jid,'kind':'scan'},{'automation_run':rid},339)
            counts=dict(c.execute("SELECT state,COUNT(*) FROM automation_results GROUP BY state"))
            self.assertEqual(counts,{'planned':13051,'review':339})
            self.assertEqual(c.execute("SELECT COUNT(*) FROM job_items WHERE job_id<>?",(jid,)).fetchone()[0],13051)
            indices={r[1] for r in c.execute("PRAGMA index_list(job_items)")}
            self.assertIn('items_failed_target',indices)

    def test_failure_scope_literal_paths_and_directory_ancestors(self):
        db=DB(self.cfg.data/'db')
        worker=Worker(db,self.cfg,None)
        with db.connect(immediate=True) as c:
            jid=new_job(db,'scan',{'scope':'Albums'},c=c)
            worker.automation.begin_scan(c,jid,'Albums')
            c.execute("UPDATE automation_scan_stamps SET validated=1 WHERE job_id=?",(jid,))
            names=['Albums/A%_é','Albums/Axxé','Albums/A%_é-other','Albums/child/Album','Albums/Loose/one.mp3','Albums/Loose/two.mp3']
            for i,path in enumerate(names,1):
                group=('album:' if i<=4 else 'file:')+path
                target=path+'/good.flac' if i<=4 else path
                folder=path if i<=4 else 'Albums/Loose'
                c.execute("INSERT INTO albums(id,group_key,folder,title,artist,updated) VALUES(?,?,?,?,?,?)",(i,group,folder,'Fixture','Fixture',now()))
                c.execute("INSERT INTO files(path,folder,group_key,tags,hint,format,seen_job,scanned) VALUES(?,?,?,?,?,?,?,?)",(target,folder,group,'{}','{}','FLAC',jid,now()))
            for failed in ['Albums/A%_é/CD02/bad.flac','!directory:Albums/child','Albums/Loose/one.mp3']:
                c.execute("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','audio_parse_error')",(jid,failed))
            self.assertEqual([worker.automation.seen_reason(c,i,jid,live=False) for i in range(1,7)],
                             ['scan_album_incomplete',None,None,'scan_album_incomplete','scan_album_incomplete',None])
            c.execute("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','discovery_error')",(jid,'!directory:'))
            self.assertTrue(all(worker.automation.seen_reason(c,i,jid,live=False)=='scan_album_incomplete' for i in range(1,7)))

    def test_fatal_queue_error_exposes_unhealthy_worker_and_preserves_pause(self):
        app=create_app(self.cfg,provider_factory=FixtureProvider,start_worker=True)
        worker=app.state.worker
        app.state.db.set_setting('automation',{'settings':{**DEFAULT,'enabled':True,'scopes':['Albums']},'paused':False})
        with patch.object(worker,'run_next',side_effect=sqlite3.OperationalError('private fixture error')) as run:
            with TestClient(app) as client:
                limit=time.monotonic()+3
                while worker.thread.is_alive() and time.monotonic()<limit:
                    time.sleep(.01)
                r=client.get('/health')
                self.assertEqual(r.status_code,503,r.text)
                self.assertEqual(r.json().get('worker_fault'),'worker_database_error')
                self.assertEqual(run.call_count,1)
                self.assertTrue(app.state.db.setting('automation')['paused'])
                self.assertEqual(app.state.db.one("SELECT detail FROM audit_events WHERE action='worker'")['detail'],'worker_database_error')
