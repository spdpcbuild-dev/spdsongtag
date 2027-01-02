"""Actual FastAPI + compiled React smoke, using only disposable silent audio.

Run after building frontend and installing requirements + Playwright/Chromium:
  PYTHONPATH=backend python tests/ui_real_smoke.py
Optional SPDTAG_CHROMIUM_PATH and SPDTAG_BACKEND_PYTHON (different interpreter).
No real catalog: fixture-only metadata provider, all cover HTTP denied.
"""
import contextlib
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
USER="fixture-admin"
PASSWORD="fixture-password-123"

def server(data_dir,port,write):
    import httpx
    import uvicorn
    from test_core import FixtureProvider,RID
    from spdsongtag.api import create_app
    from spdsongtag.config import Config
    class MetadataFixture(FixtureProvider):
        def release(self,rid):
            result=super().release(rid)
            result["release-group"].update({"primary-type":"Album","secondary-types":[]})
            assert rid==RID
            return result
    directory=Path(data_dir)
    app=create_app(Config(directory/"silence-library",directory/"persisted-data",
                          write_enabled=write,allowed_hosts=("127.0.0.1",),mb_interval=0),
                   provider_factory=MetadataFixture,static_dir=ROOT/"frontend/dist")
    # Local covers and embedded metadata are exercised by actual backend.
    # Never permit network access for artwork providers during this test.
    app.state.covers.http.close()
    app.state.covers.http=httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(404)))
    # Test-only gate before the worker begins an apply job (no mutation lock is held).
    # This proves navigation and subsequent submissions do not rely on write completion.
    if os.environ.get("SPDTAG_UI_HOLD_APPLY")=="1":
        worker=app.state.worker;run_job=worker.run_job;gate=directory/"hold-apply"
        def gated_run(job):
            if job["kind"]=="apply":
                while gate.exists() and not worker.stop_event.is_set():time.sleep(.05)
            return run_job(job)
        worker.run_job=gated_run
    uvicorn.run(app,host="127.0.0.1",port=port,log_level="warning")

def make_fixture(directory):
    album=directory/"silence-library"/"Fixture Artist"/"Fixture Album"
    album.mkdir(parents=True)
    for i in range(1,6):
        p=album/f"{i:02} - Fixture Track {i}.flac"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-t","2",
                        "-c:a","flac","-metadata",f"title=Fixture Track {i}","-metadata","artist=Fixture Artist",
                        "-metadata","album=Fixture Album","-metadata",f"track={i}",str(p)],check=True)
    # Generated colored square, not a real copyrighted album cover.
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=360x360",
                    "-frames:v","1","-threads","1",str(album/"cover.jpg")],check=True)
    return album

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def wait_until(fn,timeout=40):
    deadline=time.monotonic()+timeout
    last=None
    while time.monotonic()<deadline:
        last=fn()
        if last:return last
        time.sleep(.2)
    raise AssertionError(f"condition not met: {last!r}")

@contextlib.contextmanager
def app_process(directory,write=True,hold_apply=False):
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    command=[os.environ.get("SPDTAG_BACKEND_PYTHON",sys.executable),str(Path(__file__).resolve()),
             "--server",str(directory),str(port),"rw" if write else "ro"]
    env={**os.environ,"PYTHONPATH":str(ROOT/"backend"),"PYTHONDONTWRITEBYTECODE":"1","SPDTAG_UI_HOLD_APPLY":"1" if hold_apply else "0"}
    with tempfile.TemporaryFile(mode="w+b") as log:
        proc=subprocess.Popen(command,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        url=f"http://127.0.0.1:{port}"
        def ready():
            if proc.poll() is not None:raise AssertionError(f"backend exited {proc.returncode}")
            try:
                with urlopen(url+"/health",timeout=1) as response:return response.status==200
            except OSError:return False
        try:
            wait_until(ready)
            yield url
        except BaseException:
            log.seek(0)
            print("Backend log:",log.read().decode(errors="replace")[-12000:],file=sys.stderr)
            raise
        finally:
            proc.terminate()
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

def browser_test(browser,directory):
    from playwright.sync_api import expect
    album=make_fixture(directory)
    orig={p.name:sha(p) for p in album.glob("*.flac")}
    errors=[];blocked=[]
    def page_for(url):
        context=browser.new_context(viewport={"width":1440,"height":1000},accept_downloads=True,base_url=url)
        def block_external(route):
            if route.request.url.startswith(url+"/"):route.continue_()
            else:
                blocked.append(route.request.url)
                route.abort()
        context.route("**/*",block_external)
        page=context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("console",lambda msg:errors.append("console: "+msg.text[:350]) if msg.type=="error" and "Failed to load resource" not in msg.text else None)
        page.on("dialog",lambda dialog:dialog.accept())
        # Browser must load the approved graphite/green asset, not cached blue artwork.
        expected_icon=(ROOT/"frontend/public/favicon.svg").read_bytes()
        assert b"#1ED760" in expected_icon and b"#29322C" in expected_icon
        icon_url="/favicon.svg?v="+hashlib.sha256(expected_icon).hexdigest()[:12]
        with page.expect_response(lambda response: response.url==url+icon_url) as loaded_icon:
            page.goto(url)
        response=loaded_icon.value
        assert response.ok and response.body()==expected_icon
        expect(page.locator("head link[rel=icon]")).to_have_attribute("href",icon_url)
        expect(page.locator(".topbar .logo")).to_have_css("background-image",f'url("{url}{icon_url}")')
        return context,page
    def login(page,setup):
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        if setup:page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się" if setup else "Zaloguj się",exact=True).click()
        expect(page.locator(".sidebar")).to_be_visible()
        expected_icon=(ROOT/"frontend/public/favicon.svg").read_bytes()
        icon_url="/favicon.svg?v="+hashlib.sha256(expected_icon).hexdigest()[:12]
        expect(page.locator(".topbar .logo")).to_have_css("background-image",f'url("{urlsplit(page.url).scheme}://{urlsplit(page.url).netloc}{icon_url}")')
        footer=page.locator(".brand-links")
        expect(footer.locator("a")).to_have_count(3)
        expect(footer.locator("a").nth(0)).to_have_attribute("href","https://buymeacoffee.com/spdpc")
        expect(footer.locator("a").nth(1)).to_have_attribute("href","https://spdpc.pl")
        expect(footer.locator("a").nth(2)).to_have_attribute("href","https://github.com/spdpcbuild-dev/spdsongtag")
        expect(footer.locator("a").nth(2)).to_contain_text("SPDsongtag v"+page.request.get("/api/session").json()["version"])
        # Locator assertions poll the actual decoded image without page-level eval (CSP).
        expect(footer.locator("img")).to_have_js_property("complete",True)
        expect(footer.locator("img")).to_have_js_property("naturalWidth",64)
    def nav(page,title):page.locator(".sidebar").get_by_role("button",name=title,exact=True).click()
    def api(page,path):
        r=page.request.get(path)
        assert r.ok,(path,r.status,r.text())
        return r.json()
    def completed(page,kind,start=0):
        rows=api(page,"/api/jobs?limit=100")["items"]
        jobs=[row for row in rows if row["kind"]==kind and row["id"]>start]
        if not jobs:return False
        job=max(jobs,key=lambda r:r["id"])
        if job["state"] in {"failed","completed_with_errors","cancelled"}:
            raise AssertionError(f"job failed: {job}")
        return job if job["state"]=="completed" else False
    def overflow(page,label):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),("overflow",label)
    def same_originals():return {p.name:sha(p) for p in album.glob("*.flac")}==orig
    def choose_scope(page,label):
        target=page.locator(".folder-control").filter(has_text=label)
        target.get_by_role("button",name="Wybierz folder",exact=True).click()
        target.locator(".folder-item").get_by_text("Fixture Artist",exact=True).click()
        target.get_by_role("button",name="Dodaj bieżący katalog",exact=True).click()
        expect(target.locator(".path-pill")).to_contain_text("Fixture Artist")
    with app_process(directory) as url:
        context,page=page_for(url)
        expect(page.get_by_role("heading",name="Utwórz konto administratora")).to_be_visible()
        login(page,True)
        assert api(page,"/api/session")["authenticated"]
        assert not api(page,"/api/session")["setup_required"]
        expect(page.locator(".hero-card")).to_have_count(4)
        overflow(page,"desktop dashboard")
        # Click whole card, not nested CTA link.
        page.get_by_role("button",name="Przeglądaj utwory",exact=True).click(position={"x":12,"y":12})
        expect(page.locator("main h1")).to_have_text("Utwory")
        page.get_by_role("button",name="SPDsongtag — Dashboard").click()
        page.locator("main .header").get_by_role("button",name="Nowe skanowanie").click()
        dialog=page.get_by_role("dialog")
        expect(dialog.get_by_role("switch")).to_have_attribute("aria-checked","true")
        dialog.get_by_role("button",name="Uruchom",exact=True).click()
        scan=wait_until(lambda:completed(page,"scan"))
        match=wait_until(lambda:completed(page,"match",scan["id"]))
        assert same_originals(),"Scan/match changed the actual files"
        nav(page,"Biblioteka")
        expect(page.locator("main h1")).to_have_text("Utwory")
        expect(page.locator(".track-table tbody tr")).to_have_count(5)
        page.get_by_role("button",name="Albumy",exact=True).click()
        expect(page.locator(".album-table tbody tr")).to_have_count(1)
        # Sort preference is per table; the first request after route entry/reload uses it.
        album_artist=page.locator("table.album-table th").filter(has=page.get_by_role("button",name="Wykonawca",exact=True))
        album_artist.get_by_role("button").click()
        album_artist.get_by_role("button").click()
        expect(album_artist).to_have_attribute("aria-sort","descending")
        page.get_by_role("button",name="Utwory",exact=True).click()
        track_title=page.locator("table.track-table th").filter(has=page.get_by_role("button",name="Tytuł",exact=True))
        track_title.get_by_role("button").click()
        expect(track_title).to_have_attribute("aria-sort","ascending")
        nav(page,"Zadania")
        nav(page,"Biblioteka")
        expect(track_title).to_have_attribute("aria-sort","ascending")
        page.reload()
        expect(track_title).to_have_attribute("aria-sort","ascending")
        page.get_by_role("button",name="Albumy",exact=True).click()
        expect(album_artist).to_have_attribute("aria-sort","descending")
        nav(page,"Zadania")
        operation=page.locator("table th").filter(has=page.get_by_role("button",name="Operacja",exact=True))
        operation.get_by_role("button").click()
        expect(operation).to_have_attribute("aria-sort","ascending")
        nav(page,"Biblioteka")
        expect(album_artist).to_have_attribute("aria-sort","descending")
        page.reload()
        expect(album_artist).to_have_attribute("aria-sort","descending")
        page.get_by_role("button",name="Utwory",exact=True).click()
        expect(track_title).to_have_attribute("aria-sort","ascending")
        page.get_by_role("button",name="Albumy",exact=True).click()
        expect(album_artist).to_have_attribute("aria-sort","descending")
        # Browser storage with a no-longer-supported column/direction falls back safely.
        page.evaluate("localStorage.setItem('spdsort:main-albums', JSON.stringify({column:'invalid',direction:'bad'}))")
        page.reload()
        expect(album_artist).to_have_attribute("aria-sort","none")
        # Open the actual album by its artwork/title, not only the old action button.
        page.get_by_role("button",name="Otwórz album: Fixture Album").locator(".cover-frame").click()
        expect(page.locator(".albumdetails")).to_be_visible()
        nav(page,"Biblioteka")
        page.get_by_role("button",name="Utwory",exact=True).click()
        page.get_by_role("button",name="Otwórz album utworu: Fixture Track 1").click()
        expect(page.locator(".albumdetails")).to_be_visible()
        nav(page,"Biblioteka")
        expect(track_title).to_be_visible()
        page.get_by_role("button",name="Albumy",exact=True).click()
        page.get_by_role("button",name="Otwórz album: Fixture Album").locator(".album-name").click()
        expect(page.locator(".albumdetails")).to_be_visible()
        expect(page.locator(".albumdetails")).to_contain_text("Fixture Album")
        page.wait_for_function("() => {let i=document.querySelector('.albumdetails .cover-frame img'); return i && i.complete && i.naturalWidth >= 300}")
        cover_size=page.locator(".albumdetails .cover-frame").bounding_box()
        assert cover_size and cover_size["width"]>=160 and abs(cover_size["width"]-cover_size["height"])<=3,cover_size
        assert api(page,"/api/albums")["items"][0]["state"]=="matched"
        expect(page.locator("table.diff tbody tr").first).to_be_visible()
        assert same_originals(),"Preview mutated files"
        with page.expect_request(lambda request:request.url.endswith("/api/jobs/apply") and request.method=="POST") as submitted:
            page.locator(".applybar").get_by_role("button",name="Zastosuj wybrane").click()
        body=submitted.value.post_data_json
        assert body["confirmed"] and body["overwrite"] and body["artwork"] and body["proposal_ids"] and not body.get("all_certain"),body
        expect(dialog).to_have_count(0)
        applied=wait_until(lambda:completed(page,"apply",match["id"]))
        changed={p.name:sha(p) for p in album.glob("*.flac")}
        assert changed.keys()==orig.keys() and all(changed[k]!=orig[k] for k in orig),"Real tag writes did not change each file"
        # History and actual before/after, then exercise real settings.
        nav(page,"Historia i raporty")
        page.get_by_label("Kategoria",exact=True).select_option("tags")
        page.get_by_label("Status",exact=True).select_option("applied")
        expect(page.locator("tbody tr")).to_have_count(5)
        hist=api(page,"/api/history?category=tags&state=applied")["items"]
        assert len(hist)==5 and all(x["state"]=="applied" and x["changes"] for x in hist),hist
        with page.expect_download() as downloaded:
            page.get_by_role("link",name="CSV").click()
        exported=Path(downloaded.value.path()).read_text()
        assert "Fixture Track 1.flac" in exported and "release_id" in exported and "before" in exported
        nav(page,"Automatyzacja")
        expect(page.get_by_role("heading",name="Poziomy dopasowania")).to_be_visible()
        page.get_by_role("spinbutton",name="Tagi i wydanie (od) %").fill("76")
        page.get_by_role("spinbutton",name="Okładki (od) %").fill("77")
        choose_scope(page,"Zakres automatyzacji")
        page.get_by_label("Godzina rozpoczęcia",exact=True).fill("03:30")
        page.get_by_role("button",name="Zapisz ustawienia").click()
        expect(page.get_by_text("Ustawienia zapisane.",exact=True)).to_be_visible()
        settings=api(page,"/api/automation")["settings"]
        assert settings["start_time"]=="03:30" and settings["tag_threshold"]==76 and settings["cover_threshold"]==77 and not settings["apply_tags"] and not settings["apply_covers"]
        page.get_by_role("button",name="SPDsongtag — Dashboard").click()
        resume=page.get_by_role("button",name="Wznów automatyzację")
        expect(resume).to_be_enabled();resume.click()
        wait_until(lambda:not api(page,"/api/automation")["paused"])
        nav(page,"Automatyzacja")
        run_now=page.get_by_role("button",name="Uruchom teraz")
        expect(run_now).to_be_enabled()
        run_now.click()
        def preview_run_finished():
            run=api(page,"/api/automation").get("last_run")
            if run and run["state"] in {"completed_with_errors","cancelled"}:
                raise AssertionError(f"Automation preview run failed: {run}")
            return bool(run and run["state"]=="completed" and run["ended"])
        wait_until(preview_run_finished)
        assert {p.name:sha(p) for p in album.glob("*.flac")}==changed
        page.get_by_role("button",name="SPDsongtag — Dashboard").click()
        pause=page.get_by_role("button",name="Wstrzymaj automatyzację")
        expect(pause).to_be_enabled();pause.click()
        wait_until(lambda:api(page,"/api/automation")["paused"])
        nav(page,"Organizacja biblioteki")
        expect(page.get_by_role("heading",name="Podgląd operacji")).to_be_visible()
        expect(page.get_by_role("button",name="Przygotuj podgląd")).to_be_disabled()
        expect(page.get_by_role("button",name="Uruchom porządkowanie")).to_be_disabled()
        page.get_by_role("button",name="Ustaw zakres",exact=True).click()
        expect(page.get_by_role("heading",name="Katalogi i zakres zmian")).to_be_visible()
        choose_scope(page,"Dozwolone foldery")
        for label in ["Zmieniaj nazwy katalogów albumów","Zmieniaj nazwy plików utworów"]:
            toggle=page.get_by_role("switch",name=label)
            if toggle.get_attribute("aria-checked")=="false":toggle.click()
        page.get_by_role("button",name="Zapisz ustawienia").click()
        expect(page.get_by_text("Ustawienia zapisane.",exact=True)).to_be_visible()
        # Hold a preview in the actual organizer UI; validate geometry before
        # resuming the real backend flow. No fixture files are changed.
        preview_url="**/api/organizer/preview"
        page.route(preview_url,lambda route:route.fulfill(json={"sorting":True,"done":0,"total":50}))
        page.get_by_role("button",name="Przygotuj podgląd").click()
        controls=page.locator(".organizer-preview-controls")
        expect(controls).to_be_visible()
        for language in ("pl","en"):
            for theme in ("dark","light"):
                for width in (320,390,600,1440):
                    page.set_viewport_size({"width":width,"height":1000})
                    cancel=controls.get_by_role("button",name="Przerwij podgląd" if language=="pl" else "Cancel preview")
                    row=controls.bounding_box()
                    bar=controls.locator("progress").bounding_box()
                    button=cancel.bounding_box()
                    assert row and bar and button
                    assert abs(row["x"]+row["width"]-button["x"]-button["width"])<=2, (width,language,theme,row,button)
                    assert (button["x"]>=bar["x"]+bar["width"]+10 or button["y"]>=bar["y"]+bar["height"]+10), (width,language,theme,bar,button)
                    overflow(page,"organizer progress "+str(width))
                page.get_by_role("button",name="Zmień motyw" if language=="pl" else "Change theme").click()
            page.get_by_role("button",name="Zmień język" if language=="pl" else "Change language").click()
        controls.get_by_role("button",name="Przerwij podgląd").click()
        expect(controls).to_have_count(0)
        page.unroute(preview_url)
        page.get_by_role("button",name="Przygotuj podgląd").click()
        preview_row=page.locator(".rename-table tbody tr").first
        expect(preview_row).to_be_visible()
        expect(preview_row).to_contain_text("Gotowe")
        expect(page.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        # History is separate and never offers Undo for an unapplied preview.
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        history_panel=page.locator("article.panel").filter(has=page.get_by_role("heading",name="Historia organizacji i cofanie"))
        history_filter=history_panel.locator('select:has(option[value="applied"])')
        expect(history_filter).to_have_value("applied")
        unapplied=history_panel.locator("tbody tr").filter(has_text="Niewykonany podgląd").first
        expect(unapplied).to_have_count(0)
        history_filter.select_option("all")
        expect(unapplied).to_be_visible(timeout=15000)
        expect(unapplied.get_by_role("checkbox")).to_be_disabled()
        history_state=history_panel.locator("th").filter(has=page.get_by_role("button",name="Stan",exact=True))
        history_state.get_by_role("button").click()
        history_state.get_by_role("button").click()
        expect(history_state).to_have_attribute("aria-sort","descending")
        history_filter.select_option("applied")
        expect(unapplied).to_have_count(0)
        page.get_by_role("button",name="Porządkowanie",exact=True).click()
        expect(preview_row.get_by_role("checkbox")).to_be_enabled()
        # Verify rename preview's actual backend state without touching files.
        assert {p.name:sha(p) for p in album.glob("*.flac")}==changed
        preview_row.get_by_role("checkbox").check()
        page.get_by_role("button",name="Uruchom porządkowanie").click()
        renamed_job=wait_until(lambda:completed(page,"organize",applied["id"]))
        renamed_album=album.parent/"FIXTURE ARTIST - 2020 - Fixture Album"
        assert not album.exists() and renamed_album.is_dir()
        assert sorted(sha(p) for p in renamed_album.glob("*.flac"))==sorted(changed.values())
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        history_row=page.locator(".rename-table tbody tr").filter(has_text="Zapisano").first
        expect(history_row).to_be_visible(timeout=15000)
        history_row.get_by_role("checkbox").check()
        page.get_by_role("button",name="Cofnij wybrane",exact=True).click()
        wait_until(lambda:completed(page,"organize_undo",renamed_job["id"]))
        assert not renamed_album.exists() and {p.name:sha(p) for p in album.glob("*.flac")}==changed
        # Switch to local embedded metadata, independent of the catalog.
        nav(page,"Dashboard")
        nav(page,"Organizacja biblioteki")
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        expect(history_state).to_have_attribute("aria-sort","descending")
        page.reload()
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        expect(history_state).to_have_attribute("aria-sort","descending")
        page.get_by_role("button",name="Porządkowanie",exact=True).click()
        page.get_by_label("Źródło metadanych",exact=True).select_option("tags")
        page.get_by_role("button",name="Przygotuj podgląd").click()
        local_row=page.locator(".rename-table tbody tr").first
        expect(local_row).to_contain_text("Istniejące tagi")
        expect(local_row).to_contain_text("Gotowe")
        expect(page.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        assert {p.name:sha(p) for p in album.glob("*.flac")}==changed
        local_row.get_by_role("checkbox").check()
        page.get_by_role("button",name="Uruchom porządkowanie").click()
        local_job=wait_until(lambda:completed(page,"organize",renamed_job["id"]))
        assert not album.exists() and renamed_album.is_dir()
        assert sorted(sha(p) for p in renamed_album.glob("*.flac"))==sorted(changed.values())
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        local_history=page.locator(".rename-table tbody tr").filter(has_text="Istniejące tagi").filter(has_text="Zapisano").first
        expect(local_history).to_be_visible(timeout=15000)
        local_history.get_by_role("checkbox").check()
        page.get_by_role("button",name="Cofnij wybrane",exact=True).click()
        wait_until(lambda:completed(page,"organize_undo",local_job["id"]))
        assert not renamed_album.exists() and {p.name:sha(p) for p in album.glob("*.flac")}==changed
        # Mobile navigation and pages, actual data.
        page.set_viewport_size({"width":390,"height":844})
        overflow(page,"mobile organizer")
        for title in ["Automatyzacja","Ustawienia","Biblioteka","Historia i raporty"]:
            page.get_by_role("button",name="Menu",exact=True).click()
            nav(page,title)
            expect(page.locator("main .header")).to_be_visible()
            page.wait_for_timeout(300)
            overflow(page,"mobile "+title)
        page.set_viewport_size({"width":1440,"height":1000})
        # Bulk Undo: select all five actual writes, one confirmation, exact bytes.
        nav(page,"Historia i raporty")
        page.get_by_label("Kategoria",exact=True).select_option("tags")
        page.get_by_label("Status",exact=True).select_option("applied")
        expect(page.locator("tbody tr")).to_have_count(5)
        page.get_by_label("Zaznacz zapisy na tej stronie").check()
        page.get_by_role("button",name="Cofnij zaznaczone",exact=True).click()
        page.get_by_role("dialog").get_by_role("button",name="Potwierdź",exact=True).click()
        last=wait_until(lambda:completed(page,"undo",applied["id"]))["id"]
        assert same_originals(),"Bulk Undo did not restore original bytes"
        # Manual edit must merge into the active provider preview. Direct Save
        # writes the selected fields together; backend protection tests cover bulk/automation.
        nav(page,"Biblioteka")
        page.get_by_role("button",name="Albumy",exact=True).click()
        page.get_by_role("button",name="Otwórz album: Fixture Album").locator(".album-name").click()
        page.get_by_role("button",name="Rozpoznaj",exact=True).click()
        last=wait_until(lambda:completed(page,"match",last))["id"]
        page.reload()
        expect(page.locator("table.diff tbody tr").first).to_be_visible()
        aid=api(page,"/api/albums")["items"][0]["id"]
        current=api(page,f"/api/albums/{aid}")
        first=next(p for p in current["proposals"] if p["file_id"]==current["files"][0]["id"])
        page.get_by_role("button",name="Edytuj tagi",exact=True).first.click()
        page.get_by_role("dialog").get_by_label("Tytuł",exact=True).fill("QA explicit manual title")
        page.get_by_role("dialog").get_by_role("button",name="Zapisz",exact=True).click()
        expect(page.locator("table.diff")).to_contain_text("QA explicit manual title")
        merged=next(p["new"] for p in api(page,f"/api/albums/{aid}")["proposals"] if p["file_id"]==first["file_id"])
        assert merged["_manual_fields"]==["title"] and merged["release_id"]==first["new"]["release_id"],merged
        with page.expect_request(lambda request:request.url.endswith("/api/jobs/apply") and request.method=="POST") as submitted:
            page.locator(".applybar").get_by_role("button",name="Zastosuj wybrane").click()
        body=submitted.value.post_data_json
        assert body["confirmed"] and body["overwrite"] and body["artwork"] and body["proposal_ids"] and not body.get("all_certain"),body
        expect(dialog).to_have_count(0)
        last=wait_until(lambda:completed(page,"apply",last))["id"]
        from spdsongtag.tags import read_audio
        with (album/sorted(orig)[0]).open("rb") as f:
            assert read_audio(f)["tags"]["title"]=="QA explicit manual title"
        nav(page,"Historia i raporty")
        page.get_by_label("Kategoria",exact=True).select_option("tags")
        page.get_by_label("Status",exact=True).select_option("applied")
        # Applied audit events from the first bulk Undo remain visible, but only the new verified writes are undoable.
        expect(page.locator("tbody tr")).to_have_count(10)
        expect(page.get_by_label("Zaznacz zapis",exact=True)).to_have_count(5)
        page.get_by_label("Zaznacz zapisy na tej stronie").check()
        page.get_by_role("button",name="Cofnij zaznaczone",exact=True).click()
        page.get_by_role("dialog").get_by_role("button",name="Potwierdź",exact=True).click()
        wait_until(lambda:completed(page,"undo",last))
        assert same_originals(),"Manual write Undo did not restore exact bytes"
        page.get_by_role("button",name="Wyloguj",exact=True).click()
        expect(page.get_by_role("heading",name="Zaloguj się")).to_be_visible()
        login(page,False)
        context.close()
    # Persisted filesystem + account loaded in a new real backend, in RO mode.
    with app_process(directory,write=False) as url:
        context,page=page_for(url)
        expect(page.get_by_role("heading",name="Zaloguj się")).to_be_visible()
        login(page,False)
        nav(page,"Biblioteka")
        expect(page.get_by_role("button",name="Zastosuj pewne dopasowania")).to_be_disabled()
        assert api(page,"/api/dashboard")["files"]==5
        assert api(page,"/api/automation")["settings"]["tag_threshold"]==76
        assert api(page,"/api/automation")["settings"]["start_time"]=="03:30"
        assert same_originals()
        context.close()
    assert not errors,errors
    assert not blocked,blocked
    print("Real browser smoke passed: setup/login, hero card, actual scan/match and preview, tag apply/report, automation settings + preview run + Play/Pause, CSV export, organizer preview/scope + actual folder/file rename and undo, mobile widths, bulk tag Undo and manual correction byte-for-byte, restart/RO account and settings.")

if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--server":
        server(sys.argv[2],int(sys.argv[3]),sys.argv[4]=="rw")
    else:
        from playwright.sync_api import sync_playwright
        assert (ROOT/"frontend/dist/index.html").is_file(),"build frontend first"
        with tempfile.TemporaryDirectory(prefix="spdsongtag-real-ui-") as directory,sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            try:browser_test(browser,Path(directory))
            finally:browser.close()
