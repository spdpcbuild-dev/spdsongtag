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
        page.get_by_role("button",name="Zapisz i następny",exact=True).click()
        page.locator("[role=dialog]").get_by_role("button",name="Zapisz tagi",exact=True).click()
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
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        try:run(browser,Path(d))
        finally:browser.close()
