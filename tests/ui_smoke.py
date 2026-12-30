"""Optional UI smoke; never talks to a real application or music library.
Run after npm run build --prefix frontend with playwright installed and a Chromium
binary: SPDTAG_CHROMIUM_PATH=/path/to/chromium python tests/ui_smoke.py.
Screenshots are temporary unless SPDTAG_UI_SCREENSHOTS points to an output folder.
"""
import os, threading, functools, json, tempfile
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright
root=str(Path(__file__).resolve().parents[1]/'frontend/dist')
output=Path(os.environ.get('SPDTAG_UI_SCREENSHOTS') or tempfile.mkdtemp(prefix='spdsongtag-ui-'))
output.mkdir(parents=True,exist_ok=True)
write_enabled=True
settings={'enabled':False,'scopes':[],'excluded':[],'interval_hours':24,'match_enabled':True,'tag_threshold':75,'margin':8,'covers_enabled':True,'cover_threshold':95,'apply_tags':False,'apply_covers':False,'overwrite':False,'fields':[]}
automation={'settings':settings,'paused':True,'state':'paused','write_enabled':True,'active_jobs':[],'report':{},'last_run':None}
class Handler(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_GET(self):
  gets.append(self.path);p=self.path.split('?')[0]; rows=[dict(id=i,title=t,artist=a,files=n,formats=f,score=s,state=state) for i,t,a,n,f,s,state in [(1,'Northern Lights','Signal Room',12,'FLAC',98,'matched'),(2,'Acoustic Sessions','Night Station',9,'MP3',82,'review'),(3,'Live Recordings Vol. 2','Coastal Ensemble',17,'MP3',None,'pending'),(4,'Studio Archive','The Sonics Lab',11,'FLAC',97,'matched'),(5,'Compilation 2024','Various Artists',23,'M4A',None,'pending')]]
  if p.startswith('/api'):
   if p.endswith('/session'): data={'authenticated':True,'csrf':'test','version':'0.1.0-dev'}
   elif p.endswith('/dashboard'):data={'write_enabled':write_enabled,'files':31248,'albums':4860,'artists':824,'formats':4,'matched':3490,'review':280,'errors':42,'pending':1048,'recent':rows,'jobs':[{'id':6,'kind':'scan','state':'running','total':31248,'processed':19804,'percent':63,'done':19765,'errors':39,'queued':11443,'running':1,'current':'Signal Room/Northern Lights/07 - Track.flac'}]}
   elif p=='/api/albums':data={'items':rows,'total':5,'limit':30}
   elif p=='/api/albums/1':data={**rows[0],'folder':'Signal Room/Northern Lights','version':'test','candidates':[],'files':[{'id':11,'path':'Signal Room/Northern Lights/01.flac','tags':{'title':'Track 01'},'hint':{'track':1,'title':'Track 01'},'format':'FLAC','length':123}],'proposals':[{'id':100,'file_id':11,'old':{'albumartist':''},'new':{'albumartist':'Signal Room'},'source':'MusicBrainz','score':98}]}
   elif p=='/api/albums/1/cover':self.send_error(404);return
   elif p=='/api/settings':data={'write_enabled':write_enabled,'root':'/music','available':True,'acoustid_configured':False}
   elif p=='/api/automation':data=automation
   elif p=='/api/organizer/settings':data={'roots':[],'excluded':[],'rename_folders':False,'rename_files':False,'folder_template':'{album_artist_upper} - {year} - {album}','file_template':'{artist_upper} - {track_number} - {title}{feat}','tokens':{'folder':['album_artist_upper','year','album'],'file':['artist_upper','track_number','title','feat']},'sample_values':{'folder':{'album_artist_upper':'FIXTURE ARTIST','year':'2020','album':'Demo'},'file_single':{'artist_upper':'FIXTURE ARTIST','track_number':'01','title':'Example','feat':''},'file_multi':{'artist_upper':'FIXTURE ARTIST','track_number':'CD02-03','title':'Example','feat':' (Feat GUEST)'}}}
   elif p=='/api/covers/settings':data={'sources':['embedded','local','caa','caa_group','fanart','commons'],'enabled':['embedded','local','caa'],'min_size':300,'cache_mb':256,'missing_only':True,'embed_default':False,'fanart_project_configured':False,'fanart_personal_configured':False,'cache':{'images':6,'bytes':100000,'selected':1}}
   elif p=='/api/covers/report':data={'items':[],'total':0}
   else:data={'items':[],'total':0,'limit':30}
   b=json.dumps(data).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b);return
  return super().do_GET()
 def do_POST(self): 
  b=self.rfile.read(int(self.headers['Content-Length'])); requests.append((self.path,json.loads(b)))
  body=(b'{"items":[],"errors":{},"best_id":null,"selected_id":null}' if self.path.endswith('/covers/search') else b'{"job_id":11}');self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(body)
requests=[];gets=[]
s=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Handler,directory=root))
threading.Thread(target=s.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{s.server_port}'
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.environ.get('SPDTAG_CHROMIUM_PATH'),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
 page=b.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
 errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
 page.goto(url);page.locator('.metric .value').first.wait_for();page.wait_for_timeout(300)
 assert page.locator('.nav-glyph svg').count()==11
 assert page.locator('.access-pill').first.inner_text().strip()=='Zapis do biblioteki włączony'
 page.screenshot(path=str(output/'dashboard.png'),full_page=True)
 page.locator('.hero-card').nth(1).focus();page.keyboard.press('Enter');page.locator('tbody tr').first.wait_for()
 page.get_by_role('button',name='Zastosuj pewne dopasowania').click()
 assert 'Cała biblioteka' in page.locator('.write-confirm').inner_text()
 assert not any(p.endswith('/jobs/apply') for p,_ in requests)
 page.get_by_role('button',name='Zapisz tagi',exact=True).click();page.wait_for_timeout(200)
 assert any(p=='/api/jobs/apply' and v['confirmed'] is True and v['all_certain'] is True and v['overwrite'] is False for p,v in requests)
 page.get_by_role('columnheader').filter(has_text='Album').get_by_role('button').first.click(); page.wait_for_timeout(300)
 assert any('sort=title' in p for p in gets)
 page.get_by_label('Wierszy na stronę').select_option('100');page.wait_for_timeout(300)
 assert any('limit=100' in p for p in gets)
 page.locator('tbody tr').first.get_by_role('button',name='Otwórz').click()
 page.locator('.albumdetails').wait_for();page.screenshot(path=str(output/'album.png'),full_page=True)
 page.get_by_role('button',name='SPDsongtag — Dashboard').click();page.locator('.cards').wait_for()
 page.get_by_role('button',name='Zmień motyw').click();page.wait_for_timeout(200)
 page.screenshot(path=str(output/'light.png'),full_page=True)
 page.get_by_role('button',name='Automatyzacja',exact=True).click();page.get_by_role('switch').first.wait_for();page.screenshot(path=str(output/'automation.png'),full_page=True)
 page.get_by_role('button',name='Organizacja biblioteki',exact=True).click();page.get_by_role('button',name='Ustawienia porządkowania',exact=True).click();page.get_by_role('switch').first.wait_for();page.screenshot(path=str(output/'organizer.png'),full_page=True)
 page.get_by_role('button',name='SPDsongtag — Dashboard').click();page.locator('.cards').wait_for()
 page.get_by_role('button',name='Zmień motyw').click()
 page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200)
 page.screenshot(path=str(output/'mobile.png'),full_page=True)
 assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), 'mobile overflow'
 page.locator('.menu').click();page.locator('.sidebar.open').wait_for();page.wait_for_timeout(300)
 page.screenshot(path=str(output/'mobile-nav.png'),full_page=False)
 page.get_by_role('button',name='Ustawienia',exact=True).click();page.locator('.cover-provider').first.wait_for();page.screenshot(path=str(output/'settings.png'),full_page=True)
 assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), 'settings mobile overflow'
 print('UI smoke passed: 9 custom nav icons, desktop/light/mobile, write scope + POST only after explicit confirmation, album navigation, mobile Settings. JS errors:',errors)
 assert not errors
 write_enabled=False
 page.set_viewport_size({'width':1440,'height':1000})
 page.goto(url+'/#library');page.reload();page.get_by_role('button',name='Zastosuj pewne dopasowania').wait_for()
 page.wait_for_timeout(300)
 assert page.get_by_role('button',name='Zastosuj pewne dopasowania').is_disabled()
 print('Read-only mode protected; screenshots:',output)
 b.close()
