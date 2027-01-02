"""Actual compiled SPA on generated silence: defer, manual edits and asynchronous next."""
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
        assert body["review_next"] and body["confirmed"] and body["overwrite"] and body["artwork"] and body["proposal_ids"],body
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
    print("PASS: real mobile PL defer + queued write-next and desktop EN restore")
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
        # Hold the successor-page request before it reaches the server. If
        # album 21 is deferred during this gap, offset pagination shifts album
        # 22 into the preceding page. The next mutation must wait for the
        # in-flight successor snapshot, not for the worker's file writes.
        page.evaluate("""()=>{
            const original=window.fetch.bind(window);let resume;
            const gate=new Promise(resolve=>{resume=resolve});
            window.reviewPageHeld=false;window.defer21Sent=false;
            window.releaseReviewPage=resume;
            window.fetch=async(input,init)=>{
                const u=new URL(typeof input==='string'?input:input.url,location.origin);
                if(location.hash==='#album/21' && u.pathname==='/api/albums' && u.searchParams.get('page')==='3' && !window.reviewPageHeld){
                    window.reviewPageHeld=true;await gate;
                }
                if(u.pathname==='/api/albums/21/defer')window.defer21Sent=true;
                return original(input,init);
            };
        }""")
        page.get_by_role("button",name="Odłóż teraz",exact=True).click()
        page.wait_for_function("()=>location.hash==='#album/21'")
        expect(page.get_by_role("button",name="Odłóż teraz",exact=True)).to_be_visible()
        page.wait_for_function("()=>window.reviewPageHeld===true")
        page.get_by_role("button",name="Odłóż teraz",exact=True).click()
        expect(page.get_by_role("button",name="Odłóż teraz",exact=True)).to_be_disabled()
        assert not page.evaluate("window.defer21Sent"),"mutation raced with successor-page snapshot"
        page.evaluate("window.releaseReviewPage()")
        page.wait_for_function("()=>location.hash==='#album/22'")
        context.close()
    print("PASS: ordered page boundary successor after rows disappear")
def test_queued_review_saves(browser,directory):
    album=make_fixture(directory)
    shutil.copytree(album,album.parent/"Fixture Album B")
    shutil.copytree(album,album.parent/"Fixture Album C")
    gate=directory/"hold-apply";gate.touch()
    with app_process(directory,write=True,hold_apply=True) as url:
        context=browser.new_context(base_url=url,viewport={"width":1440,"height":1000})
        page=context.new_page();page.set_default_timeout(12000);page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_visible()
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        csrf=page.request.get(url+"/api/session").json()["csrf"]
        r=page.request.post(url+"/api/jobs/scan",headers={"X-CSRF-Token":csrf,"Origin":url},data={"match_after":False})
        assert r.ok,r.text();wait_until(lambda:db.one("SELECT state FROM jobs WHERE id=?",(r.json()["job_id"],))["state"]=="completed")
        with db.connect(immediate=True) as c:c.execute("UPDATE albums SET state='review'")
        page.locator(".sidebar").get_by_role("button",name="Do weryfikacji",exact=False).click()
        expect(page.locator(".album-table tbody tr")).to_have_count(3)
        page.locator(".album-table .table-primary-link").first.click()
        ids=[]
        for i in range(3):
            expect(page.get_by_role("button",name="Edytuj tagi całego albumu")).to_be_visible()
            aid=int(page.url.split("/")[-1]);assert aid not in ids;ids.append(aid)
            page.get_by_role("button",name="Edytuj tagi całego albumu").click()
            page.locator("[role=dialog]").get_by_label("Gatunek",exact=True).fill("Queued fixture")
            page.locator("[role=dialog]").get_by_role("button",name="Zapisz",exact=True).click()
            save=page.get_by_role("button",name="Zapisz i następny",exact=True)
            expect(save).to_be_enabled()
            if i==0:
                # A rejected enqueue is not a successful save-and-next.
                page.route("**/api/jobs/apply",lambda route:route.fulfill(status=409,json={"detail":"operation_in_progress"}),times=1)
                save.click();expect(page.locator("main .panel.bad")).to_be_visible()
                expect(save).to_be_enabled();assert page.url.endswith("/"+str(aid))
                assert not db.all("SELECT id FROM jobs WHERE kind='apply'")
            save.click()
            expect(page.get_by_role("status").filter(has_text="Zadanie dodane do kolejki — zapis w tle")).to_be_visible()
            if i<2:page.wait_for_function("(id)=>location.hash.startsWith('#album/') && !location.hash.endsWith('/'+id)",arg=aid,timeout=5000)
            else:page.wait_for_function("()=>location.hash==='#review'",timeout=5000)
            active=db.all("SELECT id,state FROM jobs WHERE kind='apply' ORDER BY id")
            assert len(active)==i+1 and all(j["state"] in ("running","queued") for j in active),active
            assert not db.one("SELECT id FROM journal LIMIT 1"),"worker wrote before gate release"
        expect(page.get_by_text("Zapisy albumów w kolejce lub w trakcie: 3")).to_be_visible()
        # Change one synthetic file outside the app. A failed queued write must
        # be reported without sending the reviewer back or losing the album link.
        changed=db.one("SELECT f.path FROM files f JOIN albums a ON a.group_key=f.group_key WHERE a.id=? LIMIT 1",(ids[0],))["path"]
        with (directory/"silence-library"/changed).open("ab") as f:f.write(b"external synthetic change")
        gate.unlink()
        wait_until(lambda:len(db.all("SELECT id FROM jobs WHERE kind='apply' AND state IN ('completed','completed_with_errors','completed_with_skips','failed','cancelled')"))==3)
        states=[j["state"] for j in db.all("SELECT state FROM jobs WHERE kind='apply' ORDER BY id")]
        assert states==["completed_with_errors","completed","completed"],states
        expect(page.get_by_text("Zapisy albumów w kolejce lub w trakcie:",exact=False)).to_have_count(0)
        expect(page.get_by_text("Zapis nie został w pełni potwierdzony:")).to_have_count(0)
        expect(page.locator("main .panel.bad")).to_have_count(0)
        page.set_viewport_size({"width":390,"height":920})
        expect(page.locator("main .panel.bad")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),"mobile overflow after completed saves"
        page.set_viewport_size({"width":1440,"height":1000})
        assert page.url.endswith("#review"),page.url
        jobs=db.all("SELECT id,state FROM jobs WHERE kind='apply' ORDER BY id")
        for job,album_id,state in zip(jobs,ids,states):
            reported=page.request.get(url+f"/api/jobs/{job['id']}/status").json()
            assert reported['review_album_id']==album_id and reported['review_album_title'] and reported['state']==state,reported
            history=page.request.get(url+f"/api/history?job_id={job['id']}").json()['items']
            assert any(row['category']=='job' and row['action']=='apply' and row['state']==state for row in history),history
        # Terminal results are durable, not modal notifications. Reload and
        # use the Jobs view and its exact-job history link to read the outcome.
        page.locator(".sidebar").get_by_role("button",name="Zadania",exact=True).click()
        page.reload()
        failed=page.locator(f"tr[data-job-id='{jobs[0]['id']}']")
        expect(failed).to_contain_text("Zakończono z błędami")
        for job in jobs[1:]:expect(page.locator(f"tr[data-job-id='{job['id']}']")).to_contain_text("Zakończono")
        failed.get_by_role("button",name="Wynik zapisu",exact=True).click()
        page.wait_for_function("()=>location.hash==='#history'")
        expect(page.get_by_label("Zadanie (ID)")).to_have_value(str(jobs[0]['id']))
        expect(page.locator('.history-table')).to_contain_text("Zakończono z błędami")
        expect(page.locator("main .panel.bad")).to_have_count(0)
        page.locator(".language-button").click()
        expect(page.locator(".history-table")).to_contain_text("Completed with errors")
        page.locator(".sidebar").get_by_role("button",name="Jobs",exact=True).click()
        expect(page.locator(f"tr[data-job-id='{jobs[0]['id']}']").get_by_role("button",name="Write result",exact=True)).to_be_visible()
        context.close()
    print("PASS: three durable queued writes, immediate navigation, quiet outcome reporting and exact-job history (PL/EN)")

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
def test_batch_best_on_visible_page(browser,directory):
    album=make_fixture(directory)
    for suffix in ("B","C"):shutil.copytree(album,album.parent/("Fixture Album "+suffix))
    gate=directory/"hold-apply";gate.touch()
    with app_process(directory,write=True,hold_apply=True) as url:
        context=browser.new_context(base_url=url,viewport={"width":390,"height":920})
        page=context.new_page();page.set_default_timeout(12000)
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_attached()
        csrf=page.request.get(url+"/api/session").json()["csrf"]
        r=page.request.post(url+"/api/jobs/scan",headers={"X-CSRF-Token":csrf,"Origin":url},data={"match_after":True})
        assert r.ok,r.text()
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        wait_until(lambda:len(db.all("SELECT id FROM albums WHERE candidates!='[]'"))==3)
        ids=[a["id"] for a in db.all("SELECT id FROM albums ORDER BY id")]
        with db.connect(immediate=True) as c:
            for aid,title in zip(ids,("A Fixture","B Fixture","Z Fixture")):
                c.execute("UPDATE albums SET title=?,state='review',version=NULL,selected=NULL WHERE id=?",(title,aid))
            for i in range(8):
                name=f"M Fixture {i}"
                c.execute("INSERT INTO albums(group_key,folder,title,artist,state,updated) VALUES(?,?,?,?,'review',?)",(name,name,name,"Fixture",i))
                c.execute("INSERT INTO files(path,folder,group_key,tags,hint,format,size,scanned,length) VALUES(?,?,?,?,?,?,?,?,?)",(name+"/a.flac",name,name,"{}","{}","flac",1,i,1))
        page.get_by_role("button",name="Menu",exact=True).click()
        page.locator(".sidebar").get_by_role("button",name="Do weryfikacji",exact=False).click()
        page.get_by_label("Wierszy na stronę",exact=True).select_option("10")
        page.locator(".album-table th").get_by_role("button",name="Album",exact=False).first.click()
        rows=page.locator(".album-table tbody tr")
        expect(rows).to_have_count(10);expect(rows.first).to_contain_text("A Fixture")
        row=rows.first
        row.get_by_role("checkbox").check()
        assert page.url.endswith("#review")
        row.get_by_role("checkbox").uncheck()
        for width in (320,390):
            page.set_viewport_size({"width":width,"height":920})
            boxes=row.evaluate("""r=>{let b=s=>r.querySelector(s).getBoundingClientRect();return {height:r.getBoundingClientRect().height,cover:b('.cover-frame').width,tags:b('.album-tags').top,art:b('.album-artwork').top,status:b('.album-status').top,overflow:document.documentElement.scrollWidth>innerWidth}}""")
            assert boxes["height"]<190 and boxes["cover"]>=43 and not boxes["overflow"],(width,boxes)
            assert abs(boxes["tags"]-boxes["art"])<2 and abs(boxes["tags"]-boxes["status"])<2,boxes
        row.locator(".album-status").click()
        expect(page.get_by_text("Najlepsze dopasowanie — domyślnie zaznaczone",exact=True)).to_be_visible()
        expect(page.get_by_role("button",name="Zapisz i następny",exact=True)).to_be_enabled()
        page.get_by_role("button",name="Biblioteka",exact=False).last.click()
        expect(rows).to_have_count(10)
        page.get_by_label("Zaznacz wszystkie na stronie",exact=True).check()
        expect(page.locator(".album-table tbody input:checked")).to_have_count(10)
        page.get_by_role("button",name="Akceptuj najlepsze (2)",exact=True).click()
        expect(page.get_by_role("dialog")).to_contain_text("Pominięte albumy")
        assert not db.all("SELECT id FROM jobs WHERE kind='apply'")
        page.get_by_role("button",name="Potwierdź i kolejkuj",exact=True).click()
        wait_until(lambda:len(db.all("SELECT id FROM jobs WHERE kind='apply'"))==2)
        assert not db.all("SELECT id FROM journal")
        assert db.one("SELECT state FROM albums WHERE id=?",(ids[2],))["state"]=="review"
        gate.unlink()
        wait_until(lambda:len(db.all("SELECT id FROM jobs WHERE kind='apply' AND state='completed'"))==2)
        page.set_viewport_size({"width":1440,"height":920})
        expect(rows).to_have_count(9)
        rows.last.locator(".album-status").click()
        page.wait_for_function("()=>location.hash.startsWith('#album/')")
        context.close()
    print("PASS: mobile compact clickable cards, default best preview, page-only batch queue and desktop row navigation")

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        try:
            run(browser,Path(d)/"writes")
            (Path(d)/"pages").mkdir();test_pagination(browser,Path(d)/"pages")
            test_unchecked_file_stays_unchecked(browser,Path(d)/"unchecked")
            test_queued_review_saves(browser,Path(d)/"queue")
            test_batch_best_on_visible_page(browser,Path(d)/"batch")
        finally:browser.close()
