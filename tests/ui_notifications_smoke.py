"""Actual FastAPI + compiled React notifications smoke, with synthetic job records only.
Run after building frontend; use SPDTAG_CHROMIUM_PATH when using system Chromium.
"""
import os
from pathlib import Path
import tempfile
from playwright.sync_api import sync_playwright, expect
from ui_real_smoke import app_process, USER, PASSWORD
from spdsongtag.db import DB, dumps, now


def run(browser, directory):
    (directory/"silence-library").mkdir()
    with app_process(directory,write=False) as url:
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        with db.connect(immediate=True) as c:
            jid=c.execute("INSERT INTO jobs(kind,state,params,created) VALUES('scan','queued',?,?)",(dumps({}),now())).lastrowid
            c.execute("UPDATE jobs SET state='running',started=? WHERE id=?",(now(),jid))
            c.executemany("INSERT INTO job_items(job_id,target,state,error) VALUES(?,?,'failed','unsupported_audio')",
                          [(jid,"fixture-private-path-"+str(i)) for i in range(100)])
            c.execute("UPDATE jobs SET state='completed_with_errors',ended=? WHERE id=?",(now(),jid))
        context=browser.new_context(viewport={"width":1440,"height":960})
        context.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url+"/") else route.abort())
        page=context.new_page();page.set_default_timeout(12000)
        problems=[];page.on("pageerror",lambda e:problems.append(str(e)))
        page.goto(url)
        page.locator("input[autocomplete=username]").fill(USER)
        page.locator("input[type=password]").first.fill(PASSWORD)
        page.locator("input[type=password]").nth(1).fill(PASSWORD)
        page.get_by_role("button",name="Utwórz konto i zaloguj się",exact=True).click()
        nav=page.locator(".sidebar")
        nav.get_by_role("button",name="Powiadomienia",exact=False).first.click()
        panel=page.locator(".notifications-view")
        expect(panel.get_by_role("heading",name="Powiadomienia",exact=True)).to_be_visible()
        expect(panel.locator(".notification-list li")).to_have_count(3)
        expect(panel.locator(".notification-filter-heading")).to_contain_text("3 nieprzeczytane")
        panel.get_by_label("Kategoria",exact=True).select_option("errors")
        expect(panel.locator(".notification-list li")).to_have_count(1)
        expect(panel.locator(".notification-list li").first).to_contain_text("100")
        assert "fixture-private-path" not in panel.inner_text()
        panel.get_by_role("button",name="Oznacz przeczytane",exact=True).click()
        expect(panel.locator(".notification-filter-heading")).to_contain_text("2 nieprzeczytane")
        panel.get_by_label("Stan odczytu").select_option("unread")
        expect(panel.locator(".notification-empty")).to_be_visible()
        panel.get_by_label("Stan odczytu").select_option("")
        expect(panel.locator(".notification-list li")).to_have_count(1)
        for width in (320,360,390,430,1440):
            page.set_viewport_size({"width":width,"height":844})
            expect(panel.locator(".notification-list li").first).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),("overflow",width)
            assert panel.evaluate("el=>el.scrollWidth <= el.clientWidth+1"),("notification panel overflow",width)
        panel.get_by_role("button",name="Ustawienia powiadomień",exact=True).click()
        expect(panel.get_by_role("heading",name="Ustawienia powiadomień")).to_be_visible()
        panel.locator(".notification-settings-panel").first.locator("input[type=number]").fill("101")
        panel.get_by_role("button",name="Zapisz ustawienia").click()
        expect(panel.locator(".notification-settings-panel").first.get_by_role("status")).to_contain_text("Ustawienia zapisane.")
        discord=panel.locator(".delivery-channel").first
        expect(discord.get_by_role("heading",name="Discord")).to_be_visible()
        discord.get_by_role("button",name="Testuj Discord").click()
        expect(discord.get_by_role("status")).to_contain_text("Najpierw zapisz dane dostępowe.")
        discord.get_by_label("Adres webhooka").fill("https://discord.com/api/webhooks/123456789012345678/fictional_test_token_123456789")
        discord.get_by_label("Język wiadomości").select_option("pl")
        discord.get_by_role("button",name="Zapisz Discord").click()
        expect(discord.get_by_role("status")).to_contain_text("Kanał zapisany.")
        expect(discord.get_by_label("Adres webhooka")).to_have_value("")
        expect(discord.get_by_label("Adres webhooka")).to_have_attribute("placeholder","Zapisano (puste = bez zmian)")
        for width in (320,360,390,430,1440):
            page.set_viewport_size({"width":width,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),("settings overflow",width)
        page.get_by_role("button",name="Zmień język").click()
        expect(panel.get_by_role("heading",name="Notification settings")).to_be_visible()
        panel.get_by_role("button",name="Notifications",exact=True).click()
        panel.get_by_label("Category",exact=True).select_option("errors")
        expect(panel.locator(".notification-empty")).to_be_visible()
        panel.get_by_label("Category",exact=True).select_option("")
        expect(panel.locator(".notification-list li")).to_have_count(2)
        panel.get_by_role("button",name="Mark all read").click()
        expect(panel.locator(".notification-filter-heading")).to_contain_text("0 unread")
        assert not problems,problems
        context.close()
    print("Actual React+FastAPI notifications smoke passed: grouping, read markers, filters, settings, EN/PL and all five viewports.")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        try:run(browser,Path(temp))
        finally:browser.close()
