"""Actual compiled SPA on generated silence: defer, manual album edits, verified next."""
import os, tempfile, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from ui_real_smoke import app_process, make_fixture, ROOT, USER, PASSWORD, wait_until
from spdsongtag.db import DB

def run(browser,directory):
    album=make_fixture(directory)
    shutil.copytree(album,album.parent/"Fixture Album B")
    with app_process(directory,write=True) as url:
        context=browser.new_context(base_url=url,viewport={"width":390,"height":920})
        page=context.new_page();page.set_default_timeout(12000)
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_attached()
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        # Use real scan via API. The fixture provider is deliberately not called.
        csrf=page.request.get(url+"/api/session").json()["csrf"]
        r=page.request.post(url+"/api/jobs/scan",headers={"X-CSRF-Token":csrf,"Origin":url},data={"match_after":False})
        assert r.ok,r.text()
        wait_until(lambda:db.one("SELECT state FROM jobs WHERE id=?",(r.json()["job_id"],))["state"]=="completed")
        with db.connect(immediate=True) as c:
            c.execute("UPDATE albums SET state='review'")
        expect(page.get_by_role("button",name="Menu",exact=True)).to_be_visible()
        page.get_by_role("button",name="Menu",exact=True).click()
        page.locator(".sidebar").get_by_role("button",name="Do weryfikacji",exact=False).click()
        expect(page.locator(".album-table tbody tr")).to_have_count(2)
        page.locator(".album-table .table-primary-link").first.click()
        expect(page.get_by_role("button",name="Odłóż teraz",exact=True)).to_be_visible()
        first_id=int(page.url.split("/")[-1])
        page.get_by_role("button",name="Odłóż teraz",exact=True).click()
        page.wait_for_function("(id)=>location.hash.startsWith('#album/') && !location.hash.endsWith('/'+id)",arg=first_id)
        expect(page.get_by_role("button",name="Edytuj tagi całego albumu")).to_be_visible()
        page.get_by_role("button",name="Edytuj tagi całego albumu").click()
        page.locator("[role=dialog]").get_by_label("Gatunek",exact=True).fill("QA edition")
        page.locator("[role=dialog]").get_by_role("button",name="Zapisz",exact=True).click()
        expect(page.get_by_role("button",name="Zapisz i następny",exact=True)).to_be_enabled()
        with page.expect_request(lambda request:request.url.endswith("/api/jobs/apply") and request.method=="POST") as submitted:
            page.get_by_role("button",name="Zapisz i następny",exact=True).click()
        body=submitted.value.post_data_json
        assert body["confirmed"] and body["overwrite"] and body["artwork"] and body["proposal_ids"],body
        expect(page.locator("[role=dialog]")).to_have_count(0)
        page.wait_for_function("()=>location.hash==='#review'")
        page.get_by_role("button",name="Menu",exact=True).click()
        page.locator(".sidebar").get_by_role("button",name="Biblioteka",exact=True).click()
        page.get_by_label("Status",exact=True).select_option("deferred")
        expect(page.locator(".album-table tbody tr")).to_have_count(1)
        page.locator(".album-table .table-primary-link").first.click()
        expect(page.get_by_role("button",name="Przywróć do weryfikacji",exact=True)).to_be_visible()
        page.set_viewport_size({"width":1440,"height":1000})
        page.locator(".language-button").click()
        expect(page.get_by_role("button",name="Resume review",exact=True)).to_be_visible()
        page.get_by_role("button",name="Resume review",exact=True).click()
        expect(page.get_by_role("button",name="Defer for now",exact=True)).to_be_visible()
        context.close()
    print("PASS: real mobile PL defer + verified write-next and desktop EN restore")
def test_pagination(browser,directory):
    (directory/"silence-library").mkdir()
    with app_process(directory,write=False) as url:
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        with db.connect(immediate=True) as c:
            for i in range(1,24):
                name=f"Album {i:02}"
                c.execute("INSERT INTO albums(id,group_key,folder,title,artist,state,updated) VALUES(?,?,?,?,?,'review',?)",(i,name,name,name,"Fixture",i))
                c.execute("INSERT INTO files(id,path,folder,group_key,tags,hint,format,size,scanned,length) VALUES(?,?,?,?,?,?,?,?,?,?)",(i,name+"/a.flac",name,name,"{}","{}","flac",1,i,1))
        context=browser.new_context(viewport={"width":1440,"height":920},base_url=url)
        page=context.new_page();page.set_default_timeout(12000)
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        page.locator(".sidebar").get_by_role("button",name="Do weryfikacji",exact=False).click()
        page.get_by_label("Wierszy na stronę",exact=True).select_option("10")
        page.locator(".album-table th").get_by_role("button",name="Album",exact=False).first.click()
        page.get_by_role("button",name="Następna",exact=True).click()
        expect(page.locator(".album-table tbody tr").first).to_contain_text("Album 11")
        page.locator(".album-table .table-primary-link").last.click()
        expect(page.get_by_role("button",name="Odłóż teraz",exact=True)).to_be_visible()
        assert page.url.endswith("/20"),page.url
        page.get_by_role("button",name="Odłóż teraz",exact=True).click()
        page.wait_for_function("()=>location.hash==='#album/21'")
        expect(page.get_by_role("button",name="Odłóż teraz",exact=True)).to_be_visible()
        page.get_by_role("button",name="Odłóż teraz",exact=True).click()
        page.wait_for_function("()=>location.hash==='#album/22'")
        context.close()
    print("PASS: ordered page boundary successor after rows disappear")
def test_unchecked_file_stays_unchecked(browser,directory):
    """Album Save never asks, so a file left out must not be re-selected behind the user's back."""
    album=make_fixture(directory)
    content=lambda:{p.name:p.read_bytes() for p in album.glob("*.flac")}
    original=content()
    with app_process(directory,write=True) as url:
        context=browser.new_context(base_url=url,viewport={"width":1440,"height":1000})
        page=context.new_page();page.set_default_timeout(12000)
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_visible()
        csrf=page.request.get(url+"/api/session").json()["csrf"]
        assert page.request.post(url+"/api/jobs/scan",headers={"X-CSRF-Token":csrf,"Origin":url},data={"match_after":True}).ok
        found=wait_until(lambda:page.request.get(url+"/api/albums?state=matched").json()["items"])
        page.goto(f"{url}/#album/{found[0]['id']}")
        skipped="01 - Fixture Track 1.flac"
        assert skipped in original,sorted(original)
        boxes=page.locator("table.diff tbody tr").filter(has_text=skipped).get_by_role("checkbox")
        count=page.locator(".applybar .small")
        expect(count).to_contain_text("Zaznaczono: 5 ")
        boxes.first.uncheck()
        expect(count).to_contain_text("Zaznaczono: 4 ")
        save=page.locator(".applybar").get_by_role("button",name="Zastosuj wybrane")
        save.click()
        wait_until(lambda:sum(v!=original[k] for k,v in content().items())==4)
        # The save, its status polling and the following refresh are all finished.
        expect(page.get_by_text("Zapis potwierdzony.")).to_be_visible(timeout=15000)
        expect(count).to_contain_text("Zaznaczono: 0 ")
        page.wait_for_timeout(3000)
        for box in boxes.all():expect(box).not_to_be_checked()
        expect(save).to_be_disabled()
        assert content()[skipped]==original[skipped]
        boxes.first.check()
        expect(save).to_be_enabled();save.click()
        wait_until(lambda:content()[skipped]!=original[skipped])
        context.close()
    print("PASS: unchecked file stays unchecked after saving the rest of the album")
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        try:
            run(browser,Path(d)/"writes")
            (Path(d)/"pages").mkdir();test_pagination(browser,Path(d)/"pages")
            test_unchecked_file_stays_unchecked(browser,Path(d)/"unchecked")
        finally:browser.close()
