"""Real React/FastAPI scheduled renaming: same controls as recognition, actual rename and Undo.

Synthetic silence only. Run after the frontend build:
  PYTHONPATH=backend:tests python tests/ui_organizer_automation.py
Optional SPDTAG_UI_SHOTS=<directory> keeps screenshots for visual review.
"""
import os
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from ui_real_smoke import PASSWORD, USER, app_process, make_fixture, wait_until

SHOTS = os.environ.get("SPDTAG_UI_SHOTS")


def test(browser, directory):
    album = make_fixture(directory)
    renamed = album.parent / "FIXTURE ARTIST - 2020 - Fixture Album"
    with app_process(directory) as url:
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, base_url=url)
        context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
        page = context.new_page()
        page.set_default_timeout(12000)
        errors, dialogs = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))

        def api(path, body=None):
            return page.evaluate("""async ([path, body]) => {
              const s = await (await fetch('/api/session')).json();
              const r = await fetch('/api' + path, body ? {method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':s.csrf}, body:JSON.stringify(body)} : {});
              return r.json() }""", [path, body])

        def shot(name):
            if SHOTS:
                page.screenshot(path=str(Path(SHOTS) / (name + ".png")), full_page=True)

        def gaps(name):
            # Consecutive schedule rows must never touch each other, the switch above or the one below.
            values = page.evaluate("""() => { const f = document.querySelector('.schedule-fields');
              const rows = [f.previousElementSibling.querySelector('.switch-copy'), ...f.children, f.nextElementSibling.querySelector('.switch-copy')];
              return rows.slice(1).map((r, i) => r.getBoundingClientRect().top - rows[i].getBoundingClientRect().bottom) }""")
            assert min(values) >= 10, (name, values)

        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button", name="Utwórz konto i zaloguj się", exact=True).click()
        expect(page.locator(".sidebar")).to_be_visible()
        menu = page.locator(".sidebar .navlabel, .sidebar .nav-text").all_inner_texts()
        assert menu.index("BIBLIOTEKA") < menu.index("Organizacja biblioteki") < menu.index("ZARZĄDZANIE"), menu
        api("/jobs/scan", {"scope": "", "match_after": True})
        wait_until(lambda: api("/albums?state=matched")["total"] == 1)

        page.goto(url + "/#automation")
        labels = ["Interwał (godziny)", "Godzina rozpoczęcia"]
        for label in labels:
            expect(page.get_by_label(label)).to_be_visible()
        page.get_by_label("Godzina rozpoczęcia").fill("01:30")
        expect(page.get_by_role("button", name="Wyczyść godzinę")).to_be_visible()
        gaps("identify")
        shot("identify-pl")
        page.get_by_role("button", name="Wyczyść godzinę").click()
        page.get_by_role("button", name="Porządkowanie folderów i nazw", exact=True).click()
        for label in labels:
            expect(page.get_by_label(label)).to_be_visible()
        expect(page.locator(".template-examples")).to_contain_text("EXAMPLE ARTIST - 2020 - Example Album")
        for name in ("Uruchom teraz", "Wznów", "Zapisz ustawienia"):
            expect(page.get_by_role("button", name=name, exact=True)).to_be_visible()
        expect(page.get_by_role("switch", name="Automatyczny zapis zmian nazw")).to_have_attribute("aria-checked", "false")

        scope = page.locator(".folder-control").filter(has_text="Zakres automatyzacji")
        scope.get_by_role("button", name="Wybierz folder").click()
        expect(scope.get_by_role("button", name="Dodaj całą bibliotekę")).to_be_disabled()
        scope.get_by_role("button", name="Fixture Artist", exact=True).click()
        scope.get_by_role("button", name="Dodaj bieżący katalog").click()
        page.get_by_role("switch", name="Cykliczne porządkowanie").click()
        page.get_by_label("Godzina rozpoczęcia").fill("04:15")
        page.get_by_role("button", name="Zapisz ustawienia", exact=True).click()
        expect(page.get_by_text("Ustawienia zapisane.")).to_be_visible()
        expect(page.get_by_text("dopiero po wznowieniu")).to_be_visible()
        gaps("organize")
        shot("organize-paused-pl")
        assert not dialogs, "preview-only settings need no write authorization"
        page.get_by_role("button", name="Wznów", exact=True).click()
        expect(page.get_by_text("dopiero po wznowieniu")).to_have_count(0)
        page.get_by_role("button", name="Uruchom teraz", exact=True).click()
        tile = lambda label: page.locator(".report-tile").filter(has_text=label)
        expect(tile("Do zmiany (podgląd)").locator("strong")).to_have_text("1", timeout=15000)
        tile("Do zmiany (podgląd)").click()
        expect(page.locator("#automation-category-details tbody")).to_contain_text(renamed.name)
        assert album.exists() and not renamed.exists()

        page.get_by_role("switch", name="Automatyczny zapis zmian nazw").click()
        page.get_by_role("button", name="Zapisz ustawienia", exact=True).click()
        expect(page.get_by_text("Ustawienia zapisane.")).to_be_visible()
        assert len(dialogs) == 1 and "zmianę nazw" in dialogs[0]
        page.get_by_role("button", name="Uruchom teraz", exact=True).click()
        expect(tile("Zmieniono nazwy").locator("strong")).to_have_text("1", timeout=15000)
        tile("Zmieniono nazwy").click()
        expect(page.locator("#automation-category-details tbody")).to_contain_text("Zapis zweryfikowany")
        assert renamed.is_dir() and not album.exists() and len(list(renamed.glob("FIXTURE ARTIST - 0*.flac"))) == 5
        shot("organize-pl")
        page.reload()
        page.get_by_role("button", name="Porządkowanie folderów i nazw", exact=True).click()
        expect(page.get_by_label("Godzina rozpoczęcia")).to_have_value("04:15")

        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "mobile overflow"
        shot("organize-mobile")
        page.evaluate("localStorage.setItem('spdlang','en');localStorage.setItem('spdtheme','light')")
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.reload()
        page.get_by_role("button", name="Folder and file names", exact=True).click()
        expect(page.get_by_role("switch", name="Automatic rename writes")).to_have_attribute("aria-checked", "true")
        shot("organize-en-light")

        plan = api("/organizer/history?state=applied")["items"][0]["id"]
        api("/organizer/undo", {"confirmed": True, "plan_ids": [plan]})
        wait_until(lambda: album.is_dir() and not renamed.exists())
        wait_until(lambda: not api("/organizer/automation")["active_jobs"] and api("/organizer/history?state=undone")["total"] == 1)
        page.get_by_role("button", name="Run now", exact=True).click()
        expect(page.locator(".report-tile").filter(has_text="Skipped").locator("strong")).to_have_text("1", timeout=15000)
        assert album.is_dir()
        assert not errors, errors
        context.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"), args=["--no-sandbox"])
        test(browser, Path(tmp))
        browser.close()
    print("PASS: scheduled renaming settings, preview, verified rename, persistence, mobile, Undo protection")
