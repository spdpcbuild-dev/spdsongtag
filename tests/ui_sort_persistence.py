"""Actual React/FastAPI regression: per-table persisted sorts, desktop/mobile."""
import os,tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from ui_real_smoke import app_process, USER, PASSWORD
from spdsongtag.db import DB,dumps,now

def test(browser, directory):
    (directory/'silence-library').mkdir()
    with app_process(directory,write=False) as url:
        db=DB(directory/'persisted-data'/'spdsongtag.sqlite3')
        with db.connect() as c:
            for i,title in enumerate(('Zulu','Alpha'),1):
                c.execute('INSERT INTO albums(id,group_key,folder,title,artist,updated) VALUES(?,?,?,?,?,?)',(i,title,title,title,'Artist '+str(i),now()))
                for j,track in enumerate(('Track Z','Track A'),1):
                    f=i*10+j
                    c.execute('INSERT INTO files(id,path,folder,group_key,tags,hint,format,size,scanned,length) VALUES(?,?,?,?,?,?,?,?,?,?)',(f,title+'/'+track+'.flac',title,title,dumps({'title':track,'artist':'Artist '+str(i),'track':str(j)}),dumps({'track':str(j)}),'flac',1,now(),float(j)))
        ctx=browser.new_context(viewport={'width':1440,'height':1000},base_url=url)
        ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url+'/') else route.abort())
        page=ctx.new_page()
        page.goto(url)
        page.locator('input[autocomplete=username]').fill(USER)
        page.locator('input[type=password]').first.fill(PASSWORD)
        page.locator('input[type=password]').nth(1).fill(PASSWORD)
        page.get_by_role('button',name='Utwórz konto i zaloguj się',exact=True).click()
        page.goto(url+'/#library')
        table=page.locator('table.album-table')
        expect(table.locator('tbody tr')).to_have_count(2)
        title=table.locator('th').filter(has_text='Album').get_by_role('button',name='Album',exact=False)
        title.click()
        expect(table.locator('th[aria-sort=ascending]')).to_contain_text('Album')
        expect(table.locator('tbody tr').first).to_contain_text('Alpha')
        title.click()
        expect(table.locator('th[aria-sort=descending]')).to_contain_text('Album')
        expect(table.locator('tbody tr').first).to_contain_text('Zulu')
        page.reload()
        expect(table.locator('th[aria-sort=descending]')).to_contain_text('Album')
        expect(table.locator('tbody tr').first).to_contain_text('Zulu')
        page.set_viewport_size({'width':390,'height':844})
        expect(title).to_be_visible()
        title.click()
        expect(table.locator('th[aria-sort=ascending]')).to_contain_text('Album')
        expect(table.locator('tbody tr').first).to_contain_text('Alpha')
        page.goto(url+'/#album/1')
        tracks=page.locator('table.track-table')
        expect(tracks.locator('tbody tr')).to_have_count(2)
        tracktitle=tracks.locator('th').filter(has_text='Tytuł').get_by_role('button')
        expect(tracktitle).to_be_visible()
        tracktitle.click()
        expect(tracks.locator('tbody tr').first).to_contain_text('Track A')
        page.reload()
        expect(tracks.locator('th[aria-sort=ascending]')).to_contain_text('Tytuł')
        page.goto(url+'/#library')
        expect(table.locator('th[aria-sort=ascending]')).to_contain_text('Album')
        page.get_by_role('button',name='Wyloguj',exact=True).click()
        expect(page.locator('input[autocomplete=username]')).to_be_visible()
        page.locator('input[autocomplete=username]').fill(USER)
        page.locator('input[type=password]').first.fill(PASSWORD)
        page.get_by_role('button',name='Zaloguj się',exact=True).click()
        page.goto(url+'/#library')
        expect(table.locator('th[aria-sort=ascending]')).to_contain_text('Album')
        expect(table.locator('tbody tr').first).to_contain_text('Alpha')
        ctx.close()

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('SPDTAG_CHROMIUM_PATH'),args=['--no-sandbox'])
        test(browser,Path(tmp));browser.close()
    print('PASS: desktop/mobile table sorting; persistent album and track preferences')
