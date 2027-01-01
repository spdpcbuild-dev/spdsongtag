"""Compiled SPA responsive/UI integration with deterministic synthetic API responses.

Tests every viewport and exact report filter/row rendering through real Chromium;
does not call live services or alter any audio. Run after frontend build:
    python tests/ui_mobile_report.py
"""
import json
import os
import threading
from functools import partial
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
TITLE = "A deliberately long fictional album title with many ordinary words"
ARTIST = "Example Test Artist"
PATH = "Fixture Directory/Generated Test Album/01 - Synthetic Test Track.flac"
ALBUM = dict(id=1,title=TITLE,artist=ARTIST,files=5,formats="FLAC",score=91,state="matched",
             cover={"kind":"unavailable"},folder="Fixture Directory/Generated Test Album",updated=17)
JOB = dict(id=41,kind="scan",state="queued",created=1700000000,current=PATH,processed=2,total=5,
           percent=40,done=2,errors=1,queued=3,running=0,retry_at=2000000000,
           retry_reason="provider_rate_limited")
SETTINGS = dict(enabled=True,interval_hours=24,match_enabled=True,apply_tags=False,covers_enabled=True,
                apply_covers=False,overwrite=False,tag_threshold=75,cover_threshold=75,margin=10,
                scopes=["Fixture Directory"],excluded=[],fields=[])
CATEGORIES = ["matched","review","cover_selected","changed","skipped","errors"]
LABELS = ["Dopasowano","Do weryfikacji","Wybrano okładki","Zapisano","Pominięto","Błędy"]
COUNTS = dict(zip(CATEGORIES,[1,1,1,1,1,45]))
EVENT = dict(id="event-5",category="provider",action="request",path=PATH,state="deferred",
             source="MusicBrainz",created=1700000000,error="provider_rate_limited",job_id=41,
             run_id=7,http_status=429,duration_ms=30,retry_after=10,verified_write=False,changes=[])
def response(items):
    return {"items":items,"total":len(items),"page":1,"limit":25}

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def main():
    expect.set_options(timeout=20000)
    dist = ROOT/"frontend/dist"
    assert (dist/"index.html").exists(), "Build frontend first"
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(dist)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    seen=[]
    preview_requests=[]
    dashboard_has_job=True
    dashboard_job_kind="scan"
    dashboard_paused=False
    mixed_preview=False
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),args=["--no-sandbox"])
        context=browser.new_context()
        page=context.new_page()
        page.set_default_timeout(12000)
        failures=[]
        page.on("pageerror",lambda e:failures.append(str(e)))
        def route(r):
            u=urlsplit(r.request.url)
            if not r.request.url.startswith(base+"/"):
                return r.abort()
            if not u.path.startswith("/api/"):return r.continue_()
            q={k:v[-1] for k,v in parse_qs(u.query).items()}
            seen.append((u.path,q))
            path=u.path
            if path=="/api/session": data={"authenticated":True,"version":"0.7.8-beta.1","csrf":"fixture"}
            elif path=="/api/dashboard":data={"files":5,"albums":1,"matched":1,"review":0,"errors":1,"pending":0,"recent":[ALBUM],"jobs":[{**JOB,"kind":dashboard_job_kind,"current":PATH+"/"+("long-path-segment/"*12)}] if dashboard_has_job else [],"write_enabled":True}
            elif path=="/api/automation":data={"settings":SETTINGS,"state":"paused" if dashboard_paused else "waiting_provider","paused":dashboard_paused,"active_jobs":[JOB],"last_run":{"id":7,"state":"running","started":1700000000},"next_run":2000000000}
            elif path=="/api/automation/report":
                cat=q.get("category","changed")
                row=dict(id="row-"+cat,path=PATH,title=TITLE,artist=ARTIST,created=1700000000,
                         state="failed" if cat=="errors" else "matched",reason="release_not_confirmed" if cat=="errors" else "",
                         job_id=41,source="Fixture",score=91)
                data={**COUNTS,**response([row]),"run_id":7,"total":COUNTS[cat],"page":int(q.get("page",1))}
            elif path=="/api/albums":data=response([ALBUM])
            elif path=="/api/library":
                data=response([dict(id=1,album_id=1,path=PATH,format="FLAC",length=120,bitrate=700000,size=1000000,tags=dict(title=TITLE,artist=ARTIST,album=TITLE,track=1))] if q.get("kind")=="tracks" else [{"name":ARTIST,"albums":1}])
            elif path=="/api/jobs":data=response([JOB])
            elif path=="/api/errors":data=response([{"id":1,"target":PATH,"error":"unsupported_audio","job_id":41}])
            elif path=="/api/history":data={**response([EVENT]),"facets":{"states":["deferred"],"sources":["MusicBrainz"],"categories":["provider"]}}
            elif path=="/api/history/settings":data={"retention_days":90}
            elif path in ["/api/notifications/count","/api/notifications/unread"]:data={"unread":0,"count":0}
            elif path=="/api/notifications":data=response([])
            elif path=="/api/notifications/settings":data={}
            elif path=="/api/covers/settings":data={"sources":["local","embedded"],"enabled":["local"],"min_size":100,"cache_mb":64,"missing_only":True,"embed_default":False,"cache":{"images":0,"bytes":0,"selected":0}}
            elif path=="/api/covers/report":data=response([{"id":1,"title":TITLE,"artist":ARTIST,"missing":1,"files":5,"cached":0}])
            elif path.endswith("/cover"):return r.fulfill(status=404,body="")
            elif path=="/api/organizer/settings":data={"roots":["Fixture Directory"],"excluded":[],"rename_folders":True,"rename_files":True,"folder_template":"{album_artist_upper} - {year} - {album}","file_template":"{artist_upper} - {track_number} - {title}{feat}"}
            elif path=="/api/organizer/folders":data=response([{"path":"Fixture Directory/Generated Test Album","name":"Generated Test Album"}] if q.get("scope")=="Fixture Directory" else [{"path":"Fixture Directory","name":"Fixture Directory"}])
            elif path=="/api/organizer/preview":
                body=r.request.post_data_json
                preview_requests.append(body)
                first=(body["page"]-1)*body["limit"]
                ordered=list(range(7))
                if body.get('direction')=='desc':ordered.reverse()
                rows=[dict(id=f"preview-{i}",album_id=i,album_title=f"Fixture album {i}",album_artist=ARTIST,indexed_files=1,folder_before=f"Fixture Directory/Album {i}",folder_after=f"Fixture Directory/Sorted {i}",files=[{"before":"old.flac","after":"new.flac"}],state="ready",source=body["source"]) for i in ordered[first:first+body["limit"]]]
                if mixed_preview:
                    for row in rows:
                        row.update(state="skipped" if row["album_id"]%2 else "unchanged",
                                   files=[],folder_after=row["folder_before"],indexed_files=15)
                        if row["state"]=="skipped":
                            row["error"]="local_metadata_conflict"
                data={"items":rows,"total":7,"page":body["page"],"limit":body["limit"]}
            elif path=="/api/organizer/apply":data={"job_id":99}
            elif path=="/api/organizer/history":data=response([{"id":"fixture-plan","album_id":1,"album_title":TITLE,"album_artist":ARTIST,"indexed_files":5,"folder_before":"Fixture Directory/Generated Test Album","folder_after":"","files":[],"state":"skipped","error":"release_not_confirmed","created":1700000000}])
            else:data=response([])
            r.fulfill(status=200,content_type="application/json",body=json.dumps(data))
        context.route("**/*",route)
        def open_route(route_name, locator):
            page.goto(base+"/#"+route_name); page.reload()
            expect(page.locator(locator).first).to_be_visible()
        def overflow(label):
            issues=page.evaluate("""() => ({doc:document.documentElement.scrollWidth, viewport:innerWidth, clipped:[...document.querySelectorAll('main .tablewrap')].filter(e => e.querySelector('.responsive') && e.clientWidth+2<e.scrollWidth).map(e=>[e.clientWidth,e.scrollWidth])})""")
            assert issues["doc"]<=issues["viewport"]+2,(label,issues)
            if issues["viewport"]<=600: assert not issues["clipped"],(label,issues)
        for width in [int(x) for x in os.environ.get("SPDTAG_TEST_WIDTHS","320,360,390,430,1440").split(",")]:
            page.set_viewport_size({"width":width,"height":920})
            open_route("dashboard",".album-table .album-name")
            page.wait_for_timeout(120)
            overflow((width,"dashboard"))
            # Keep write status and shared branding, but remove the standalone
            # mount path and visually separate status from footer links.
            menu=page.get_by_role("button",name="Menu",exact=True)
            drawer=menu.is_visible()
            if drawer: menu.click()
            foot=page.locator(".sidebarfoot")
            expect(foot.locator(".access-pill")).to_be_visible()
            expect(foot.get_by_text("/music",exact=True)).to_have_count(0)
            links=foot.locator(".brand-links")
            expect(links).to_be_visible()
            expect(links.locator("a")).to_have_count(3)
            for href in ["https://buymeacoffee.com/spdpc","https://spdpc.pl","https://github.com/spdpcbuild-dev/spdsongtag"]:
                expect(links.locator(f'a[href="{href}"]')).to_be_visible()
            expect(links).to_contain_text("SPDsongtag v0.7.8-beta.1")
            assert links.evaluate("(e)=>getComputedStyle(e).borderTopWidth")=="1px"
            assert links.evaluate("(e)=>getComputedStyle(e).borderTopStyle")=="solid"
            # All navigation rows keep a usable touch target. On a normal desktop
            # the entire menu and footer must fit without its own scrollbar.
            metrics=page.locator(".sidebar").evaluate("""e=>({height:e.clientHeight,scroll:e.scrollHeight,nav:[...e.querySelectorAll('button.nav')].map(b=>b.getBoundingClientRect().height)})""")
            assert len(metrics["nav"])==11 and min(metrics["nav"])>=43.5,(width,metrics)
            if not drawer: assert metrics["scroll"]<=metrics["height"]+1,(width,metrics)
            links.scroll_into_view_if_needed()
            expect(links).to_be_in_viewport()
            if drawer: page.locator(".drawer-close").click()
            def dashboard_geometry():
                return page.locator(".dashboard-grid").evaluate("""(grid)=> {
                    const a=grid.querySelector('.autopilot'), b=grid.querySelector('.dashboard-job-slot > .panel');
                    const ar=a.getBoundingClientRect(), br=b.getBoundingClientRect(), gr=grid.getBoundingClientRect();
                    return {a:ar.height,b:br.height,topA:ar.top,topB:br.top,bottomA:ar.bottom,bottomB:br.bottom,
                        gridHeight:gr.height,jobOverflow:b.scrollHeight>b.clientHeight+1,jobHorizontal:b.scrollWidth>b.clientWidth+2,
                        autoOverflow:a.scrollHeight>a.clientHeight+1,autoHorizontal:a.scrollWidth>a.clientWidth+2,
                        autoScroll:getComputedStyle(a).overflowY,jobScroll:getComputedStyle(b).overflowY,
                        autoContentInside:[...a.children].every(e=>e.getBoundingClientRect().top>=ar.top&&e.getBoundingClientRect().bottom<=ar.bottom),
                        jobContentInside:[...b.children].every(e=>e.getBoundingClientRect().top>=br.top&&e.getBoundingClientRect().bottom<=br.bottom)};
                }""")
            expect(page.locator(".dashboard-active-job")).to_be_visible()
            active=dashboard_geometry()
            assert not active["jobHorizontal"] and not active["autoHorizontal"],(width,active)
            if width>800:
                assert abs(active["a"]-active["b"])<=1,(width,active)
                assert abs(active["topA"]-active["topB"])<=1 and abs(active["bottomA"]-active["bottomB"])<=1,(width,active)
            else:
                assert active["autoScroll"]==active["jobScroll"]=="visible" and active["autoContentInside"] and active["jobContentInside"],(width,active)
                assert not active["autoOverflow"] and not active["jobOverflow"],(width,active)
                assert active["topB"]>=active["bottomA"],(width,active)
            # If a long path/notice forces a scroll, the action must remain reachable.
            job_action=page.locator(".dashboard-active-job").get_by_role("button",name="Anuluj",exact=True)
            job_action.scroll_into_view_if_needed()
            expect(job_action).to_be_in_viewport()
            dashboard_has_job=False
            expect(page.locator(".dashboard-idle-job")).to_be_visible()
            idle=dashboard_geometry()
            if width>800:
                assert abs(idle["a"]-active["a"])<=1 and abs(idle["b"]-active["b"])<=1 and abs(idle["gridHeight"]-active["gridHeight"])<=1,(width,idle,active)
            else:
                assert not idle["autoOverflow"] and not idle["jobOverflow"] and idle["autoContentInside"] and idle["jobContentInside"],(width,idle)
            expect(page.locator(".dashboard-idle-job").get_by_role("button")).to_be_visible()
            dashboard_has_job=True
            expect(page.locator(".dashboard-active-job")).to_be_visible()
            resumed=dashboard_geometry()
            if width>800:
                assert abs(resumed["a"]-idle["a"])<=1 and abs(resumed["b"]-idle["b"])<=1 and abs(resumed["gridHeight"]-idle["gridHeight"])<=1,(width,idle,resumed)
            else:
                assert not resumed["autoOverflow"] and not resumed["jobOverflow"] and resumed["autoContentInside"] and resumed["jobContentInside"],(width,resumed)
            page.evaluate("window.scrollTo(0,0)")
            title=page.locator(".album-table .album-name").first.bounding_box()
            if width<=600:
                assert title and title["width"]>=min(width-145,140),(width,title)
                assert title["height"]<120,(width,title)
                assert page.locator(".album-table tbody tr").first.evaluate("(row)=>getComputedStyle(row).display")=="grid"
            open_route("library",".tabs")
            page.get_by_role("button",name="Albumy",exact=True).click()
            expect(page.locator(".album-table .album-name").first).to_be_visible()
            overflow((width,"albums"))
            page.get_by_role("button",name="Utwory",exact=True).click()
            expect(page.locator(".track-table .file-row")).to_contain_text(TITLE)
            overflow((width,"tracks"))
            open_route("jobs",".responsive tbody tr")
            expect(page.locator("tbody tr").first).to_contain_text("Wznowienie")
            overflow((width,"jobs"))
            open_route("errors",".errors-table tbody tr")
            expect(page.locator(".errors-table tbody tr").first).to_contain_text("Nierozpoznany format")
            overflow((width,"errors"))
            open_route("history",".history-table tbody tr")
            expect(page.locator(".history-table tbody tr").first).to_contain_text("Limit zapytań API")
            expect(page.locator(".history-table").get_by_role("button",name="Cofnij",exact=True)).to_have_count(0)
            overflow((width,"history"))
            page.get_by_label("Kategoria",exact=True).select_option("provider")
            page.wait_for_timeout(120)
            assert any(path=="/api/history" and q.get("category")=="provider" for path,q in seen)
            assert "category=provider" in page.get_by_role("link",name="CSV").get_attribute("href")
            open_route("automation",".automation-report .report-tile")
            expect(page.locator(".report-tile")).to_have_count(6)
            for category,label in zip(CATEGORIES,LABELS):
                tile=page.locator(".report-tile").filter(has_text=label)
                tile.click()
                expect(tile).to_have_attribute("aria-pressed","true")
                expect(page.locator("#automation-category-details h3")).to_have_text(label+" · #7")
                expect(page.locator("#automation-category-details tbody tr").first).to_be_visible()
                assert any(path=="/api/automation/report" and q.get("run_id")=="7" and q.get("category")==category for path,q in seen)
                overflow((width,"report",category))
            expect(page.locator("#automation-category-details tbody")).to_contain_text("Niepotwierdzone wydanie albumu")
            page.locator("#automation-category-details").get_by_role("button",name="Następna").click()
            expect(page.locator("#automation-category-details .pagecount")).to_contain_text("Strona 2 / 2")
            assert any(path=="/api/automation/report" and q.get("category")=="errors" and q.get("page")=="2" for path,q in seen)
            open_route("organizer",".organizer-workflow")
            expect(page.get_by_label("Źródło metadanych")).to_be_visible()
            expect(page.get_by_role("button",name="Przygotuj podgląd",exact=True)).to_be_enabled()
            expect(page.get_by_role("button",name="Uruchom porządkowanie",exact=True)).to_be_disabled()
            expect(page.get_by_role("heading",name="Katalogi i zakres zmian")).to_have_count(0)
            overflow((width,"organizer"))
            page.get_by_role("button",name="Historia i cofanie",exact=True).click()
            expect(page.locator(".rename-plan-state").first).to_be_visible()
            expect(page.locator(".rename-table tbody tr").first).to_contain_text(TITLE)
            page.get_by_role("button",name="Ustawienia porządkowania",exact=True).click()
            page.get_by_role("button",name="Wybierz folder",exact=True).click()
            expect(page.get_by_role("checkbox",name="Dozwolony: Fixture Directory")).to_be_checked()
            page.get_by_role("button",name="Wykluczone",exact=True).click()
            expect(page.get_by_role("checkbox",name="Wykluczony: Fixture Directory")).to_be_disabled()
            page.get_by_role("button",name="Fixture Directory",exact=True).click()
            child=page.get_by_role("checkbox",name="Wykluczony: Fixture Directory/Generated Test Album")
            expect(child).to_be_enabled()
            child.check()
            expect(page.locator(".organizer-folder-chip.exclude")).to_contain_text("Generated Test Album")
            page.get_by_role("button",name="Dozwolone",exact=True).click()
            expect(page.get_by_role("checkbox",name="Dozwolony: Fixture Directory/Generated Test Album")).to_be_disabled()
            overflow((width,"organizer selection"))
            print("Responsive operational views:",width,"PASS")
        # Reproduce the owner's paused-autopilot and zero-ready Organizer views
        # at actual phone sizes in both languages; no requests to real services.
        dashboard_has_job=True
        dashboard_job_kind="match"
        dashboard_paused=True
        mixed_preview=True
        for width in [360,390,430]:
            page.set_viewport_size({"width":width,"height":920})
            for lang in ("pl","en"):
                page.goto(base+"/#dashboard")
                page.evaluate("(lang)=>localStorage.setItem('spdlang',lang)",lang)
                page.reload()
                auto=page.locator(".dashboard-grid .autopilot")
                expect(auto.get_by_role("heading",name="Tryb autonomiczny" if lang=="pl" else "Autonomous mode")).to_be_visible()
                expect(auto.get_by_role("button",name="Wznów automatyzację" if lang=="pl" else "Resume automation")).to_be_enabled()
                settings=auto.get_by_role("button",name="Ustawienia automatyzacji" if lang=="pl" else "Automation settings")
                expect(settings).to_be_visible()
                geometry=dashboard_geometry()
                assert geometry["autoScroll"]=="visible" and geometry["autoContentInside"] and not geometry["autoOverflow"],(width,lang,geometry)
                recognition=page.locator(".dashboard-active-job")
                expect(recognition.get_by_role("heading",name=("Rozpoznawanie" if lang=="pl" else "Matching")+" #41")).to_be_visible()
                assert geometry["jobScroll"]=="visible" and geometry["jobContentInside"] and not geometry["jobOverflow"],(width,lang,geometry)
                cancel=recognition.get_by_role("button",name="Anuluj" if lang=="pl" else "Cancel",exact=True)
                cancel.scroll_into_view_if_needed()
                expect(cancel).to_be_in_viewport()
                settings.scroll_into_view_if_needed()
                expect(settings).to_be_in_viewport()
                settings.click()
                expect(page.locator(".automation-report .report-tile").first).to_be_visible()
                open_route("organizer",".organizer-workflow")
                page.get_by_label("Źródło metadanych" if lang=="pl" else "Metadata source").select_option("tags")
                page.get_by_role("button",name="Przygotuj podgląd" if lang=="pl" else "Prepare preview",exact=True).click()
                workflow=page.locator(".organizer-workflow")
                expect(workflow.locator(".rename-table tbody tr")).to_have_count(7)
                expect(workflow.get_by_role("button",name="Przygotuj podgląd" if lang=="pl" else "Prepare preview",exact=True)).to_be_enabled()
                expect(workflow.locator(".organizer-selected-count")).to_contain_text("0 / 7")
                expect(workflow.get_by_role("button",name="Uruchom porządkowanie" if lang=="pl" else "Run organizer")).to_be_disabled()
                expect(workflow.locator(".rename-table tbody input:disabled")).to_have_count(7)
                expect(workflow.locator(".rename-table tbody tr").first).to_contain_text("Pliki w indeksie" if lang=="pl" else "Indexed files")
                expect(workflow.locator(".rename-table tbody tr").first).to_contain_text("Bez zmian" if lang=="pl" else "Unchanged")
                spacing=workflow.evaluate("""e=>{
                    const counters=e.querySelector('.organizer-selected-count'), prev=counters.previousElementSibling,
                        next=counters.nextElementSibling, table=e.querySelector('.rename-table'), row=table.querySelector('tbody tr'),
                        sort=table.querySelector('thead'), a=row.children[2].getBoundingClientRect(), b=row.children[3].getBoundingClientRect(),
                        r=row.getBoundingClientRect(), rect=x=>x.getBoundingClientRect();
                    return {above:rect(counters).top-rect(prev).bottom,below:rect(next).top-rect(counters).bottom,
                        sortGap:rect(sort).top-rect(next).bottom,fileStateRow:Math.abs(a.top-b.top),
                        contained:[...row.children].every(x=>rect(x).left>=r.left&&rect(x).right<=r.right&&rect(x).bottom<=r.bottom)};
                }""")
                assert min(spacing["above"],spacing["below"],spacing["sortGap"])>=8,(width,lang,spacing)
                assert spacing["fileStateRow"]<=1 and spacing["contained"],(width,lang,spacing)
                overflow((width,lang,"organizer mixed results"))
                print("Paused mobile dashboard + compact Organizer:",width,lang,"PASS")
        mixed_preview=False
        dashboard_paused=False
        dashboard_has_job=True
        preview_requests.clear()
        # Shorter desktop windows must still show all 11 entries and the footer.
        for lang in ["pl","en"]:
            page.evaluate("(lang)=>localStorage.setItem('spdlang',lang)",lang)
            for desktop in [{"width":1920,"height":946},{"width":1440,"height":768}]:
                page.set_viewport_size(desktop)
                open_route("dashboard",".album-table .album-name")
                metrics=page.locator(".sidebar").evaluate("""e=>({height:e.clientHeight,scroll:e.scrollHeight,nav:[...e.querySelectorAll('button.nav')].map(b=>b.getBoundingClientRect().height)})""")
                assert len(metrics["nav"])==11 and min(metrics["nav"])>=43.5 and metrics["scroll"]<=metrics["height"]+1,(lang,desktop,metrics)
                expect(page.locator(".sidebarfoot .brand-links")).to_be_in_viewport()
                print("Compact sidebar:",lang,desktop,metrics,"PASS")
        page.evaluate("localStorage.setItem('spdlang','pl');localStorage.removeItem('spd-organizer-source')")
        # A page of seven ready albums is prepared through two smaller API batches.
        page.set_viewport_size({"width":1440,"height":1000})
        open_route("organizer",".organizer-workflow")
        page.get_by_label("Źródło metadanych").select_option("tags")
        page.get_by_label("Zakres",exact=True).select_option("Fixture Directory")
        page.get_by_label("Wierszy podglądu na stronę").select_option("10")
        page.get_by_role("button",name="Przygotuj podgląd",exact=True).click()
        preview=page.locator("article.panel").filter(has=page.get_by_role("heading",name="Podgląd operacji"))
        expect(preview.locator("tbody tr")).to_have_count(7)
        expect(preview.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        assert [(r["page"],r["limit"],r["source"]) for r in preview_requests]==[(1,5,"tags"),(2,5,"tags")],preview_requests
        preview.get_by_label("Zaznacz wszystkie na stronie").check()
        expect(preview.locator("tbody input:checked")).to_have_count(7)
        expect(preview.get_by_role("button",name="Uruchom porządkowanie")).to_be_enabled()
        # Reject the explicit confirmation without sending a rename request.
        page.once("dialog",lambda dialog:dialog.dismiss())
        preview.get_by_role("button",name="Uruchom porządkowanie").click()
        assert not any(path=="/api/organizer/apply" for path,q in seen)
        # New default is most recent match descending. Selecting folder starts
        # ascending; clicking the same header reverses. Persist the final sort.
        expect(preview.locator("th[aria-sort=descending]")).to_contain_text("Ostatnie dopasowanie")
        assert preview_requests[-1]["sort"]=="recent" and preview_requests[-1]["direction"]=="desc"
        folder_head=preview.locator("thead th").get_by_role("button",name="Album / katalog")
        folder_head.click()
        expect(preview.locator("th[aria-sort=ascending]")).to_contain_text("Album / katalog")
        expect(preview.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        folder_head.click()
        expect(preview.locator("th[aria-sort=descending]")).to_contain_text("Album / katalog")
        expect(preview.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        expect(preview.locator("tbody tr").first).to_contain_text("Fixture album 6")
        page.reload()
        expect(page.get_by_label("Źródło metadanych")).to_have_value("tags")
        expect(page.get_by_label("Zakres",exact=True)).to_have_value("Fixture Directory")
        page.get_by_role("button",name="Przygotuj podgląd",exact=True).click()
        expect(preview.locator("th[aria-sort=descending]")).to_be_visible()
        expect(preview.get_by_role("button",name="Przygotuj podgląd")).to_be_enabled()
        assert preview_requests[-1]["direction"]=="desc" and preview_requests[-1]["source"]=="tags" and preview_requests[-1]["scope"]=="Fixture Directory"
        expect(preview.locator("tbody tr").first).to_contain_text("Fixture album 6")
        preview.get_by_label("Zaznacz wszystkie na stronie").check()
        page.once("dialog",lambda dialog:dialog.accept())
        preview.get_by_role("button",name="Uruchom porządkowanie").click()
        expect(page.get_by_text("Zadanie dodane do kolejki #99",exact=True)).to_be_visible()
        assert sum(path=="/api/organizer/apply" for path,q in seen)==1
        # Every sortable table retains its own column and direction; assert the
        # actual first HTTP request after reload, not merely the arrow icon.
        def request_sort(path,column,direction,extra=None):
            def matches(request):
                url=urlsplit(request.url)
                q={k:v[-1] for k,v in parse_qs(url.query).items()}
                return url.path==path and q.get("sort")==column and q.get("direction")==direction and all(q.get(k)==v for k,v in (extra or {}).items())
            return matches
        def remember_sort(path,column,button,extra=None,after_reload=None):
            header=button.locator("..")
            # Normalize to descending regardless of initial persisted preference.
            if header.get_attribute("aria-sort")!="ascending":
                with page.expect_request(request_sort(path,column,"asc",extra)):
                    button.click()
            with page.expect_request(request_sort(path,column,"desc",extra)):
                button.click()
            expect(header).to_have_attribute("aria-sort","descending")
            if after_reload is None:
                with page.expect_request(request_sort(path,column,"desc",extra)):
                    page.reload()
            else:
                page.reload()
                with page.expect_request(request_sort(path,column,"desc",extra)):
                    after_reload()
            expect(header).to_have_attribute("aria-sort","descending")
        for kind,name,column,label,path in [
            ("albums","Albumy","title","Album","/api/albums"),
            ("tracks","Utwory","title","Tytuł","/api/library"),
            ("folders","Foldery","albums","Albumy","/api/library"),
            ("artists","Wykonawcy","albums","Albumy","/api/library"),
        ]:
            open_route("library",".tabs")
            page.get_by_role("button",name=name,exact=True).click()
            button=page.locator("main thead").get_by_role("button",name=label,exact=True)
            expect(button).to_be_visible()
            remember_sort(path,column,button,{"kind":kind} if kind!="albums" else None)
            expect(page.locator(".tabs button.active")).to_have_text(name)
        for route_name,path,column,label in [
            ("review","/api/albums","title","Album"),
            ("jobs","/api/jobs","kind","Operacja"),
            ("errors","/api/errors","error","Błąd"),
            ("history","/api/history","source","Źródło"),
            ("settings","/api/covers/report","missing","Pliki bez okładki"),
        ]:
            open_route(route_name,"main thead")
            button=page.locator("main thead").get_by_role("button",name=label,exact=True)
            remember_sort(path,column,button,{"state":"review"} if route_name=="review" else None)
        open_route("automation",".automation-report .report-tile")
        page.locator(".report-tile").filter(has_text="Błędy").click()
        button=page.locator("#automation-category-details thead").get_by_role("button",name="Plik / album",exact=True)
        expect(button).to_be_visible()
        remember_sort("/api/automation/report","path",button,{"category":"errors"},lambda:page.locator(".report-tile").filter(has_text="Błędy").click())
        open_route("organizer",".organizer-tabs")
        page.get_by_role("button",name="Historia i cofanie",exact=True).click()
        button=page.locator(".rename-table thead").get_by_role("button",name="Data",exact=True)
        expect(button).to_be_visible()
        remember_sort("/api/organizer/history","created",button,None,lambda:page.get_by_role("button",name="Historia i cofanie",exact=True).click())
        assert not failures,failures
        browser.close()
    server.shutdown()
    print("All five viewports and all 6 report categories passed")
if __name__=="__main__":main()
