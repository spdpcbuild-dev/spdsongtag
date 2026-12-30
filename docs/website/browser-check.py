"""Private actual Chromium verification of gallery language/theme and mobile layout."""
import os, threading, functools, sys
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright,expect
ROOT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).with_name("dist")
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*a):pass
server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/"
try:
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,timeout=20000,args=["--no-sandbox","--disable-dev-shm-usage"])
        context=browser.new_context(viewport={"width":1440,"height":920},device_scale_factor=1)
        page=context.new_page();errors=[];page.on("pageerror",lambda e: errors.append(str(e)))
        page.goto(url);expect(page.locator("html")).to_have_attribute("lang","en")
        for lang in ("en","pl"):
            if lang=="pl":page.get_by_role("link",name="Polski",exact=True).click()
            expect(page.locator("html")).to_have_attribute("lang",lang)
            for theme in ("dark","light"):
                page.locator(f'[data-theme-button="{theme}"]').click()
                expect(page.locator("html")).to_have_attribute("data-theme",theme)
                page.evaluate("document.querySelectorAll('img[loading=lazy]').forEach(x=>x.loading='eager')")
                page.wait_for_function("() => Array.from(document.querySelectorAll('[data-capture]')).every(i=>i.complete&&i.naturalWidth>0)")
                assert page.locator("[data-capture]").count()==8
                for view in ("dashboard","library","automation","history","organizer","notifications","mobile"):
                    for i in page.locator(f'[data-capture="{view}"]').all():
                        expected=f"{view}-{lang}-{theme}.webp"
                        assert i.get_attribute("src").endswith(expected)
                        assert i.locator("..").get_attribute("href").endswith(expected)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.screenshot(path=f"/tmp/song-site-{lang}-{theme}.png",animations="disabled")
                page.set_viewport_size({"width":390,"height":844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.set_viewport_size({"width":1440,"height":920})
        page.get_by_role("link",name="English",exact=True).click()
        expect(page.locator("html")).to_have_attribute("lang","en")
        expect(page.locator("html")).to_have_attribute("data-theme","light")
        assert not errors,errors
        context.close();browser.close()
    print("PASS: real Chrome EN/PL × dark/light; 8 images per page; mobile no overflow; theme retained on locale change.")
finally:server.shutdown()
