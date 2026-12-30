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
        google=[]
        def block(route):
            google.append(route.request.url);route.abort()
        context.route(lambda u: "google" in u,block)
        page.goto(url);expect(page.locator("html")).to_have_attribute("lang","en")
        banner=page.locator(".consent")
        if banner.count():
            # Nothing may reach Google before consent, after refusal or after withdrawal.
            expect(banner).to_be_visible();assert not google,google
            for width in (360,390,768,1440):
                page.set_viewport_size({"width":width,"height":844})
                box=banner.bounding_box();assert box["x"]>=0 and box["x"]+box["width"]<=width
                page.screenshot(path=f"/tmp/song-site-consent-{width}.png",animations="disabled")
            page.set_viewport_size({"width":1440,"height":920})
            page.locator('[data-consent="no"]').click();expect(banner).to_be_hidden()
            page.reload();expect(banner).to_be_hidden();assert not google,google
            page.locator("[data-consent-again]").click();expect(banner).to_be_visible()
            page.locator('[data-consent="yes"]').click();expect(banner).to_be_hidden()
            page.wait_for_function("() => !!document.querySelector('script[src*=googletagmanager]')")
            assert len(google)==1 and "googletagmanager.com/gtag/js" in google[0],google
            page.locator("[data-consent-again]").click();page.locator('[data-consent="no"]').click()
            google.clear();page.reload();expect(banner).to_be_hidden();assert not google,google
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
            # Exercise the real local Compose generator in each language.
            form=page.locator("[data-compose-generator]")
            expect(form).to_be_visible()
            output=form.locator("[data-compose-output]")
            assert 'target: "/music"' in output.input_value()
            assert 'SPDTAG_WRITE_ENABLED: "false"' in output.input_value()
            form.locator('[data-compose-field="libraryPath-0"]').fill('/fixture/Album Collection')
            form.locator('[data-compose-action="add"]').click()
            form.locator('[data-compose-field="libraryPath-1"]').fill('/fixture/Other Music')
            form.locator('[data-compose-field="alias-0"]').fill('albums')
            form.locator('[data-compose-field="alias-1"]').fill('other')
            form.locator('[data-compose-field="bindIp"]').fill('192.0.2.10')
            form.locator('[data-compose-field="allowedHosts"]').fill('localhost,songtag.example.test')
            form.locator('[data-compose-field="port"]').fill('18788')
            form.locator('[data-compose-field="write"]').check()
            form.locator('[data-compose-field="https"]').check()
            yaml=output.input_value()
            assert 'target: "/music/albums"' in yaml and 'target: "/music/other"' in yaml
            assert 'source: "/fixture/Other Music"' in yaml and 'SPDTAG_WRITE_ENABLED: "true"' in yaml
            assert 'SPDTAG_SECURE_COOKIE: "true"' in yaml and '192.0.2.10:18788:8080' in yaml
            form.locator('[data-compose-field="alias-1"]').fill('albums')
            expect(form.locator('[data-compose-action="copy"]')).to_be_disabled()
            expect(form.locator('[data-compose-action="download"]')).to_be_disabled()
            expect(form.locator('[data-compose-field="alias-1"]')).to_have_attribute("aria-invalid","true")
            form.locator('[data-compose-field="alias-1"]').fill('other')
            expect(form.locator('[data-compose-action="copy"]')).to_be_enabled()
            context.grant_permissions(["clipboard-read","clipboard-write"])
            form.locator('[data-compose-action="copy"]').click()
            page.wait_for_function("() => !!document.querySelector('[data-compose-status]').textContent")
            assert page.evaluate("navigator.clipboard.readText()")==output.input_value()
            with page.expect_download() as downloaded:
                form.locator('[data-compose-action="download"]').click()
            assert downloaded.value.suggested_filename=="compose.yaml"
            assert Path(downloaded.value.path()).read_text()==output.input_value()
            page.set_viewport_size({"width":390,"height":844})
            form.scroll_into_view_if_needed()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            page.screenshot(path=f"/tmp/song-site-generator-{lang}.png",animations="disabled")
            page.set_viewport_size({"width":1440,"height":920})
        page.get_by_role("link",name="English",exact=True).click()
        expect(page.locator("html")).to_have_attribute("lang","en")
        expect(page.locator("html")).to_have_attribute("data-theme","light")
        assert not errors,errors
        context.close();browser.close()
    print("PASS: real Chrome EN/PL × dark/light; 8 images per page; mobile no overflow; theme retained on locale change; Compose generator copy/download and invalid input tested.")
finally:server.shutdown()
