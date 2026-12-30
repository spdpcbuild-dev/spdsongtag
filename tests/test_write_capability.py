"""Read-only mount checks must never create a journal/undo backup on failure."""
import hashlib
import os
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient
from spdsongtag.api import create_app
from spdsongtag.capabilities import write_capability
from spdsongtag.config import Config
from spdsongtag.db import dumps,now
from spdsongtag.filesystem import SafetyError

class Offline:
    def __init__(self,*args):pass
    def close(self):pass

class WriteCapability(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();p=pathlib.Path(self.temp.name)
        self.music=p/'music';self.music.mkdir();self.file=self.music/'fixture.flac';self.file.write_bytes(b'fixture only')
        self.cfg=Config(self.music,p/'data',write_enabled=True,allowed_hosts=('testserver',))
        self.app=create_app(self.cfg,provider_factory=Offline,start_worker=False)
        self.client=TestClient(self.app)
        self.client.post('/api/setup',json={'username':'fixture-admin','password':'fixture-password-123'})
        self.csrf=self.client.get('/api/session').json()['csrf']
        self.db=self.app.state.db
        st=self.file.stat();digest=hashlib.sha256(self.file.read_bytes()).hexdigest()
        with self.db.connect() as c:
            c.execute("INSERT INTO albums(id,group_key,folder,title,artist,version,updated) VALUES(1,'fixture','','Album','Artist','v1',?)",(now(),))
            c.execute("INSERT INTO files(id,path,folder,group_key,tags,hint,format,size,mtime_ns,device,inode,digest,scanned) VALUES(1,?,'','fixture','{}','{}','flac',?,?,?,?,?,?)",(self.file.name,st.st_size,st.st_mtime_ns,st.st_dev,st.st_ino,digest,now()))
            c.execute("INSERT INTO jobs(id,kind,state,params,created) VALUES(1,'apply','queued','{}',?)",(now(),))
            c.execute("INSERT INTO proposals(id,album_id,file_id,version,source,score,old,new,digest,mtime_ns,size) VALUES(1,1,1,'v1','Manual',100,?,?,?,?,?)",(dumps({}),dumps({'title':'Fixture title'}),digest,st.st_mtime_ns,st.st_size))
    def tearDown(self):
        self.client.close();self.app.state.covers.close();self.temp.cleanup()
    def test_configured_write_but_mount_read_only_is_exposed_and_denied(self):
        with patch('spdsongtag.capabilities.os.statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            self.assertEqual(write_capability(self.cfg)['reason'],'library_read_only')
            status=self.client.get('/api/settings').json()
            self.assertTrue(status['write_policy_enabled']);self.assertFalse(status['write_enabled'])
            self.assertEqual(status['write_capability']['reason'],'library_read_only')
            response=self.client.post('/api/jobs/apply',json={'confirmed':True,'proposal_ids':[1]},headers={'X-CSRF-Token':self.csrf})
            self.assertEqual(response.status_code,409);self.assertEqual(response.json()['detail'],'library_read_only')
            with self.assertRaisesRegex(SafetyError,'library_read_only'):
                self.app.state.worker.operations.apply(1,1,{'confirmed':True})
        self.assertEqual(self.db.one('SELECT COUNT(*) AS n FROM journal')['n'],0)
        self.assertEqual(list((self.cfg.data/'undo').iterdir()),[])
    def test_nested_directory_read_only_fails_before_backup(self):
        # Root itself is writable; the specific file's mount is not.
        with patch('spdsongtag.capabilities.os.fstatvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            with self.assertRaisesRegex(SafetyError,'library_read_only'):
                self.app.state.worker.operations.apply(1,1,{'confirmed':True})
        self.assertEqual(self.file.read_bytes(),b'fixture only')
        self.assertEqual(self.db.one('SELECT COUNT(*) AS n FROM journal')['n'],0)
        self.assertEqual(list((self.cfg.data/'undo').iterdir()),[])
