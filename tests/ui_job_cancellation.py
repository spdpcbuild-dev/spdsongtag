"""Real React/FastAPI cancel-button regression, synthetic media only.

A fixture-only barrier waits after the real Mutagen edit of a temporary file,
before the production operation may replace the original. No production hook
or special app mode is required. Run after frontend build:
    PYTHONPATH=backend:tests python tests/ui_job_cancellation.py
"""
import contextlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from ui_real_smoke import ROOT, USER, PASSWORD, make_fixture, sha, wait_until


def server(directory,port):
    import uvicorn
    from spdsongtag.api import create_app
    from spdsongtag.config import Config
    from spdsongtag import operations
    from test_automation import FixtureProvider

    original=operations.write_audio
    def delayed(*args,**kwargs):
        result=original(*args,**kwargs)
        marker=directory/"inside-real-tag-write"
        if not marker.exists():
            marker.touch()
            wait_until(lambda:(directory/"finish-real-tag-write").exists(),timeout=60)
        return result
    operations.write_audio=delayed
    app=create_app(Config(directory/"silence-library",directory/"persisted-data",
                          write_enabled=True,allowed_hosts=("127.0.0.1",),mb_interval=0),
                   provider_factory=FixtureProvider,static_dir=ROOT/"frontend/dist")
    uvicorn.run(app,host="127.0.0.1",port=port,log_level="warning")


@contextlib.contextmanager
def app_process(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    command=[os.environ.get("SPDTAG_BACKEND_PYTHON",sys.executable),str(Path(__file__).resolve()),
             "--server",str(directory),str(port)]
    env={**os.environ,"PYTHONPATH":str(ROOT/"backend"),"PYTHONDONTWRITEBYTECODE":"1"}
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
            # Release the synthetic operation before shutdown even on test failure.
            (directory/"finish-real-tag-write").touch()
            proc.terminate()
            try:proc.wait(timeout=30)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)


def browser_test(browser,directory):
    from playwright.sync_api import expect
    from spdsongtag.db import DB

    album=make_fixture(directory)
    baseline={p:sha(p) for p in album.glob("*.flac")}
    with app_process(directory) as url:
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
        expect(nav).to_be_visible()
        csrf=page.request.get(url+"/api/session").json()["csrf"]
        def post(path,body):
            r=page.request.post(url+"/api"+path,data=body,headers={"X-CSRF-Token":csrf})
            assert r.ok,(path,r.status,r.text())
            return r.json()
        jid=post("/jobs/scan",{"scope":"","match_after":False})["job_id"]
        db=DB(directory/"persisted-data"/"spdsongtag.sqlite3")
        wait_until(lambda:db.one("SELECT state FROM jobs WHERE id=?",(jid,))["state"]=="completed")
        aid=db.one("SELECT id FROM albums")["id"]
        for file in db.all("SELECT id FROM files ORDER BY id LIMIT 2"):
            post(f"/albums/{aid}/manual",{"file_id":file["id"],"changes":{"genre":"Fixture Genre"}})
        jid=post("/jobs/apply",{"album_ids":[aid],"fields":["genre"],"confirmed":True})["job_id"]
        wait_until(lambda:(directory/"inside-real-tag-write").exists())
        nav.get_by_role("button",name="Zadania",exact=True).click()
        row=page.locator("tbody tr").filter(has=page.get_by_role("cell",name=f"#{jid}",exact=True))
        expect(row.get_by_text("W toku",exact=True)).to_be_visible()
        row.get_by_role("button",name="Anuluj",exact=True).click()
        expect(row.get_by_text("Anulowanie…",exact=True)).to_be_visible()
        expect(row.get_by_role("button",name="Ponów",exact=True)).to_have_count(0)
        assert not db.one("SELECT ended FROM jobs WHERE id=?",(jid,))["ended"]
        assert {p:sha(p) for p in baseline}==baseline
        page.get_by_role("button",name="Zmień język").click()
        expect(row.get_by_text("Cancelling…",exact=True)).to_be_visible()
        expect(row.get_by_role("button",name="Retry",exact=True)).to_have_count(0)
        (directory/"finish-real-tag-write").touch()
        expect(row.get_by_text("Cancelled",exact=True)).to_be_visible()
        expect(row.get_by_role("button",name="Retry",exact=True)).to_be_visible()
        assert sum(sha(p)!=digest for p,digest in baseline.items())==1
        counts=dict((r["state"],r["n"]) for r in db.all("SELECT state,COUNT(*) AS n FROM job_items WHERE job_id=? GROUP BY state",(jid,)))
        assert counts=={"completed":1,"cancelled":1},counts
        assert db.one("SELECT worker_active,ended FROM jobs WHERE id=?",(jid,))["worker_active"]==0
        assert not problems,problems
        context.close()
    print("Actual React+FastAPI cancellation smoke passed: real temporary tag write, safe checkpoint, PL/EN and one completed item.")


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--server":
        server(Path(sys.argv[2]),int(sys.argv[3]))
    else:
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("SPDTAG_CHROMIUM_PATH"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
            try:browser_test(browser,Path(temp))
            finally:browser.close()
