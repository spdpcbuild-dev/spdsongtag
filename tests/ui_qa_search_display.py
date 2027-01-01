"""Real React/FastAPI QA for literal Unicode search and localized job context.

Synthetic index only; no library writes, no external traffic, optional screenshots.
Run after frontend build: PYTHONPATH=backend python tests/ui_qa_search_display.py
"""
import os
from pathlib import Path
import tempfile

from playwright.sync_api import sync_playwright, expect
from ui_real_smoke import app_process, ROOT, USER, PASSWORD
from spdsongtag.db import DB, dumps, now
from spdsongtag.events import record_event


def seed(directory):
    db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
    # Use actual configured DB from the fixture app, not an external data directory.
    with db.connect() as c:
        for i,title in enumerate(("Łuna_A","ŁunaXA"),1):
            c.execute("""INSERT INTO albums(id,group_key,folder,title,artist,updated)
                         VALUES(?,?,?,?,?,?)""",(i,title,title,title,"Żółć",now()))
            c.execute("""INSERT INTO files(id,path,folder,group_key,tags,hint,format,size,scanned,length)
                         VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      (i,title+"/a.flac",title,title,dumps({"title":title,"artist":"Żółć","album":title}),"{}","flac",1,now(),1))
        c.execute("""INSERT INTO organization_plans(id,album_id,state,document,created,updated)
                     VALUES('fixture-plan',1,'applied','{}',?,?)""",(now(),now()))
        c.execute("""INSERT INTO jobs(id,kind,state,params,created,current)
                     VALUES(1,'organize','failed','{}',?,'fixture-plan')""",(now(),))
        c.execute("""INSERT INTO job_items(job_id,target,state,error)
                     VALUES(1,'fixture-plan','failed','audio_format_mismatch')""")
    record_event(db,category="provider",action="request",state="deferred",source="MusicBrainz",
                 album_id=1,detail="review",retry_after=59.997976541519165)


def browser_test(browser,directory):
    (directory/"silence-library").mkdir()
    with app_process(directory,write=False) as url:
        seed(directory)
        context=browser.new_context(viewport={"width":1440,"height":1000},base_url=url)
        context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url+"/") else route.abort())
        page=context.new_page()
        page.set_default_timeout(12000)
        errors=[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_visible()
        evidence=os.environ.get("SPDTAG_QA_SCREENSHOTS")
        def shot(name):
            if evidence:
                path=Path(evidence);path.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(path/(name+".png")),full_page=True)
        for lang,width in (("pl",1440),("en",1440),("en",390),("pl",390)):
            page.set_viewport_size({"width":width,"height":1000})
            if page.locator("html").get_attribute("lang")!=lang:
                page.locator(".language-button").click()
            def nav(name):
                if width<800:page.get_by_role("button",name="Menu",exact=True).click()
                page.locator(".sidebar").get_by_role("button",name=name,exact=True).click()
            nav("Biblioteka" if lang=="pl" else "Library")
            page.get_by_role("button",name="Albumy" if lang=="pl" else "Albums",exact=True).click()
            query=page.locator("main input[type=search]")
            query.fill("łuna_a")
            expect(page.locator(".album-table tbody tr")).to_have_count(1)
            expect(page.locator(".album-table tbody tr")).to_contain_text("Łuna_A")
            expect(page.locator(".header .subtitle")).to_have_text("1 album")
            query.fill("łuna")
            expect(page.locator(".album-table tbody tr")).to_have_count(2)
            query.fill("łuna_a")
            page.locator(".album-table tbody tr").first.get_by_role("button",name=("Otwórz album: " if lang=="pl" else "Open album: ")+"Łuna_A").click()
            expect(page.locator(".albumdetails .definition")).to_contain_text("1 utwór" if lang=="pl" else "1 track")
            tiles=[page.locator(".album-scores .confidence").nth(i).bounding_box() for i in (0,1)]
            assert tiles[1]["y"]-tiles[0]["y"]-tiles[0]["height"]>=8,(lang,width,tiles)
            # The mobile Tag/Artwork score tiles must not touch or overflow.
            # Exercise the actual album route at phone and small tablet widths.
            for album_width in (320,360,390,430,768):
                page.set_viewport_size({"width":album_width,"height":920})
                scores=page.locator(".album-scores")
                expect(scores.locator(".confidence")).to_have_count(2)
                geometry=scores.evaluate("""e=>{
                    const [first,second]=[...e.querySelectorAll('.confidence')].map(x=>x.getBoundingClientRect());
                    const r=e.getBoundingClientRect();
                    return {gap:second.top-first.bottom,widths:[first.width,second.width],wrapper:r.width,
                            overflow:e.scrollWidth>e.clientWidth+1,viewportOverflow:document.documentElement.scrollWidth>innerWidth+2};
                }""")
                assert geometry["gap"]>=9.5 and not geometry["overflow"] and not geometry["viewportOverflow"],(lang,album_width,geometry)
                assert all(abs(w-geometry["wrapper"])<=1 for w in geometry["widths"]),(lang,album_width,geometry)
            page.set_viewport_size({"width":width,"height":1000})
            nav("Błędy" if lang=="pl" else "Errors")
            expect(page.locator(".errors-table")).to_contain_text("Łuna_A")
            expect(page.locator(".errors-table")).to_contain_text(
                "Format audio nie odpowiada rozszerzeniu pliku" if lang=="pl" else "Audio format does not match the file extension")
            expect(page.locator(".errors-table")).not_to_contain_text("fixture-plan")
            shot(f"errors-{lang}-{width}")
            nav("Zadania" if lang=="pl" else "Jobs")
            expect(page.locator(".job-target")).to_contain_text("Łuna_A")
            shot(f"jobs-{lang}-{width}")
            nav("Historia i raporty" if lang=="pl" else "History and reports")
            page.locator("main input[type=search]").fill("łuna_a")
            page.get_by_label("Kategoria" if lang=="pl" else "Category",exact=True).select_option("provider")
            expect(page.locator(".history-table")).to_contain_text("60 s")
            expect(page.locator(".pagecount")).to_contain_text("1 wynik" if lang=="pl" else "1 result")
            expect(page.locator(".pagecount")).not_to_contain_text("1 wyników" if lang=="pl" else "1 results")
            expect(page.locator(".history-table")).to_contain_text("Wymaga weryfikacji" if lang=="pl" else "Review required")
            expect(page.locator(".history-table")).not_to_contain_text("59.997")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),("overflow",lang,width)
            shot(f"history-{lang}-{width}")
        assert not errors,errors
        context.close()
    print("Real browser QA passed: Unicode + literal underscore, singular counts, localized errors, resolved target paths and retry rounding in PL/EN at desktop/mobile sizes.")


if __name__=="__main__":
    assert (ROOT/"frontend/dist/index.html").is_file(),"build frontend first"
    with tempfile.TemporaryDirectory(prefix="spdsongtag-ui-qa-") as directory,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        try: browser_test(browser,Path(directory))
        finally: browser.close()
