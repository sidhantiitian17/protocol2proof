"""Real isolated CLI + HTTP workbook smoke; pass --browser for Chromium interaction."""
import argparse
from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode,urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError,URLError
from openpyxl import load_workbook

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from protocol2proof.demo_kit import STUDY
from test_study_drafts import write_kit, STUDY as EXPLICIT

@contextmanager
def service(folder,kit=None):
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    env={**os.environ,"P2P_LOCAL_KIT":str(folder/"nonexistent.zip"),"P2P_REVIEW_DB":str(folder/"should-not-exist.sqlite")}
    args=[sys.executable,"-m","protocol2proof","start","--port",str(port)]
    if kit:args.extend(["--kit",str(kit)])
    proc=subprocess.Popen(args,cwd=ROOT,env=env,start_new_session=True)
    url=f"http://127.0.0.1:{port}"
    try:
        until=time.monotonic()+50
        while time.monotonic()<until:
            if proc.poll() is not None:raise RuntimeError("CLI stopped before serving")
            try:
                with urlopen(url+"/api/studies",timeout=2):break
            except URLError:time.sleep(.15)
        else:raise TimeoutError("CLI startup")
        yield url
    finally:
        os.killpg(proc.pid,signal.SIGTERM) if proc.poll() is None else None
        proc.wait(timeout=15)

def native(url,study,grade):
    def read(path):
        with urlopen(url+path,timeout=30) as response:return response.read(),response.headers
    metadata=json.loads(read("/api/studies")[0])
    assert metadata["studio_default"]==study
    assert next(x for x in metadata["studies"] if x["id"]==study)["source"]==grade
    assert b"Study Studio" in read("/workspace")[0]
    try:read("/shared/me")
    except HTTPError as e:assert e.code==404
    else:raise AssertionError("shared route mounted on local app")
    q="?"+urlencode(dict(study=study,version="1.0"))
    draft=json.loads(read("/api/study-draft"+q)[0])
    assert draft["items"] and draft["clinical_signoff"] is False and draft["authenticated_reviewer"] is False
    raw,headers=read("/api/study-draft.xlsx"+q+"&scope=draft")
    assert headers.get_content_type()=="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    book=load_workbook(BytesIO(raw),read_only=True)
    assert {"Forms","Fields"}<=set(book.sheetnames) and next(book["Forms"].values)
    assert any(True for _ in book["Forms"].iter_rows(min_row=2,values_only=True))
    book.close()

def browser(url):
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as p:
        b=p.chromium.launch(chromium_sandbox=True)
        try:
            for width in (1240,390):
                ctx=b.new_context(viewport={"width":width,"height":830})
                ctx.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).netloc==urlsplit(url).netloc else r.abort())
                page=ctx.new_page();page.goto(url+"/workspace")
                expect(page.locator("#study-picker")).to_have_value(STUDY)
                expect(page.locator("#draft-body")).to_be_visible()
                expect(page.locator("#study-source")).to_contain_text("invented Studio demo")
                page.get_by_role("tab",name="Outputs",exact=True).click()
                expect(page.locator("#draft-download")).to_be_visible()
                page.locator("#version").select_option("2.0")
                expect(page.locator("#draft-download")).to_have_attribute("href",__import__("re").compile(r"version=2.0"))
                ctx.close()
        finally:b.close()

if __name__=="__main__":
    args=argparse.ArgumentParser();args.add_argument("--browser",action="store_true");opt=args.parse_args()
    with tempfile.TemporaryDirectory() as name:
        d=Path(name)
        with service(d) as url:
            native(url,STUDY,"synthetic_demo")
            if opt.browser:browser(url)
        kit=d/"explicit.zip";write_kit(kit)
        with service(d,kit) as url:native(url,EXPLICIT,"private_participant_kit")
        assert not (d/"should-not-exist.sqlite").exists()
    print("CLI native default/explicit isolation and genuine workbook: PASS; browser:", "PASS" if opt.browser else "NOT RUN")
