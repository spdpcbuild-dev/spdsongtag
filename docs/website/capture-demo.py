"""Capture only a disposable synthetic library through the real compiled SPA.
No network media; local fixture provider and silent FLAC files.
Run with locked frontend build, app requirements, Playwright and Chromium.
"""
import contextlib, os, sys, tempfile, hashlib, json, subprocess
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tests"))
sys.path.insert(0,str(ROOT/"backend"))
from ui_real_smoke import app_process, make_fixture, wait_until
# The smoke helper supplies fixture-only metadata and blocks artwork HTTP.
ASSETS=ROOT/"docs/website/assets"
ASSETS.mkdir(parents=True,exist_ok=True)
def capture(page,name,lang,theme):
    expect(page.locator("html")).to_have_attribute("lang",lang)
    expect(page.locator("html")).to_have_attribute("data-theme",theme)
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(250)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),name
    png=ASSETS/f"{name}-{lang}-{theme}.png"
    page.screenshot(path=str(png),animations="disabled")
    with Image.open(png) as im: im.convert("RGB").save(png.with_suffix(".webp"),quality=86,method=6)
    png.unlink()
def run():
    with tempfile.TemporaryDirectory(prefix="song-demo-") as tmp:
        directory=Path(tmp);album=make_fixture(directory)
        # Original, simple geometric artwork for the fictitious fixture album.
        im=Image.new("RGB",(360,360),(17,34,32));draw=ImageDraw.Draw(im)
        for i in range(18):
            draw.ellipse((18+i*8,18+i*8,342-i*8,342-i*8),outline=(32+i*5,130+i*5,102+i*4),width=2)
        draw.ellipse((150,150,210,210),fill=(234,193,101));im.save(album/"cover.jpg")
        with app_process(directory,write=True) as url,sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,timeout=20000,args=["--no-sandbox","--disable-dev-shm-usage"])
            c=browser.new_context(viewport={"width":1440,"height":920},device_scale_factor=1,base_url=url)
            c.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url+"/") else route.abort())
            page=c.new_page();errors=[];page.on("pageerror",lambda e: errors.append(str(e)))
            page.goto(url);page.locator("input[autocomplete=username]").fill("demo-admin")
            page.locator("input[type=password]").first.fill("demo-local-only-123")
            page.locator("input[type=password]").nth(1).fill("demo-local-only-123")
            page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
            expect(page.locator(".sidebar")).to_be_visible()
            page.locator("main .header").get_by_role("button",name="Nowe skanowanie").click()
            page.get_by_role("dialog").get_by_role("button",name="Uruchom",exact=True).click()
            def jobs_done():
                rows=page.request.get("/api/jobs?limit=100").json()["items"]
                if any(r["state"] in ("failed","completed_with_errors") for r in rows):raise AssertionError("Fixture job failed")
                return any(r["kind"]=="match" and r["state"]=="completed" for r in rows)
            wait_until(jobs_done)
            # Configure only the disposable artist scope. No rename is applied.
            page.locator(".sidebar").get_by_role("button",name="Organizacja biblioteki",exact=True).click()
            page.get_by_role("button",name="Ustaw zakres",exact=True).click()
            picker=page.locator(".folder-control").filter(has_text="Dozwolone foldery")
            picker.get_by_role("button",name="Wybierz folder",exact=True).click()
            picker.locator(".folder-item").get_by_text("Fixture Artist",exact=True).click()
            picker.get_by_role("button",name="Dodaj bieżący katalog",exact=True).click()
            for label in ("Zmieniaj nazwy katalogów albumów","Zmieniaj nazwy plików utworów"):
                toggle=page.get_by_role("switch",name=label)
                if toggle.get_attribute("aria-checked")=="false":toggle.click()
            page.get_by_role("button",name="Zapisz ustawienia").click()
            expect(page.get_by_text("Ustawienia zapisane.",exact=True)).to_be_visible()
            nav_names={"pl":{"dashboard":"Dashboard","library":"Biblioteka","automation":"Automatyzacja","history":"Historia i raporty","organizer":"Organizacja biblioteki","notifications":"Powiadomienia"},"en":{"dashboard":"Dashboard","library":"Library","automation":"Automation","history":"History and reports","organizer":"Library organizer","notifications":"Notifications"}}
            for lang in ("pl","en"):
                if lang=="en":page.get_by_role("button",name="Zmień język").click()
                for theme in ("dark","light"):
                    if page.locator("html").get_attribute("data-theme")!=theme:
                        page.get_by_role("button",name="Zmień motyw" if lang=="pl" else "Change theme").click()
                    for view in ("dashboard","library","automation","history","organizer","notifications"):
                        page.locator(".sidebar .nav-text").get_by_text(nav_names[lang][view],exact=True).click()
                        if view=="dashboard":
                            expect(page.locator(".hero-card")).to_have_count(4)
                            expect(page.locator(".hero-card").first.locator(".value")).to_have_text("5")
                        elif view=="library":
                            expect(page.locator("tbody tr")).to_have_count(1)
                            page.locator("tbody tr").first.get_by_role("button",name="Otwórz" if lang=="pl" else "Open",exact=True).click()
                            expect(page.locator(".albumdetails")).to_be_visible()
                            expect(page.locator(".albumdetails")).to_contain_text("Fixture Album")
                            page.wait_for_function("() => {let i=document.querySelector('.albumdetails img');return i&&i.complete&&i.naturalWidth>=300}")
                        elif view=="organizer":
                            expect(page.locator("main h1").first).to_have_text(nav_names[lang][view])
                            prepare=page.get_by_role("button",name="Przygotuj podgląd" if lang=="pl" else "Prepare preview",exact=True)
                            expect(prepare).to_be_enabled()
                            prepare.click()
                            row=page.locator(".rename-table tbody tr").first
                            expect(row).to_contain_text("Gotowe" if lang=="pl" else "Ready")
                            expect(prepare).to_be_enabled()
                            row.get_by_role("checkbox").check()
                            expect(page.get_by_role("button",name="Uruchom porządkowanie" if lang=="pl" else "Run organizer")).to_be_enabled()
                        else:
                            expect(page.locator("main h1").first).to_have_text(nav_names[lang][view])
                        capture(page,view,lang,theme)
                    page.locator(".sidebar").get_by_role("button",name="Dashboard",exact=True).click()
                    expect(page.locator(".hero-card")).to_have_count(4)
                    page.set_viewport_size({"width":390,"height":844})
                    capture(page,"mobile",lang,theme)
                    page.set_viewport_size({"width":1440,"height":920})
            assert not errors,errors
            c.close();browser.close()
    version=json.loads((ROOT/'frontend/package.json').read_text())['version']
    source_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    names=[f'{v}-{l}-{t}.webp' for v in ('dashboard','library','automation','history','organizer','notifications','mobile') for l in ('en','pl') for t in ('dark','light')]
    manifest={'version':version,'source_sha':source_sha,'assets':{name:hashlib.sha256((ASSETS/name).read_bytes()).hexdigest() for name in names}}
    (ASSETS/'captures.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print("28 actual screenshots captured (7 views × EN/PL × dark/light).")
if __name__=="__main__":run()
