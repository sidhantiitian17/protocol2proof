"""Disposable local TLS test: two workspaces; optional real Chromium UI journey."""
import argparse
import contextlib
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time

import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from protocol2proof.shared_workbench import provision


def run(browser=False):
    if browser and os.geteuid()==0:
        raise RuntimeError("Run browser smoke as a non-root user; no sandbox fallback.")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); state=root/"state"; cert=root/"tls.crt"; key=root/"tls.key"
        keys={user:provision(state,user,role,ws,["lantern:1"])
              for user,role,ws in [("writer","reviewer","red"),("reader","viewer","red"),("other","viewer","blue")]}
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
                "-addext","subjectAltName=DNS:localhost","-keyout",str(key),"-out",str(cert)],check=True,capture_output=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
        origin=f"https://localhost:{port}"
        child=subprocess.Popen([sys.executable,"-m","protocol2proof.shared_workbench","--state-dir",str(state),"serve",
                                "--port",str(port),"--cert",str(cert),"--key",str(key)],stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            with contextlib.ExitStack() as stack:
                tls=ssl.create_default_context(cafile=str(cert))
                clients={n:stack.enter_context(httpx.Client(base_url=origin,verify=tls,trust_env=False)) for n in keys}
                for _ in range(100):
                    if child.poll() is not None: raise RuntimeError("HTTPS server did not start")
                    try:
                        if clients["reader"].get("/").status_code==200: break
                    except httpx.ConnectError: pass
                    time.sleep(.1)
                else: raise RuntimeError("HTTPS startup timeout")
                headers={}
                for n,c in clients.items():
                    r=c.post("/shared/session",json={"user":n,"key":keys[n]},headers={"Origin":origin})
                    r.raise_for_status(); headers[n]={"Origin":origin,"X-P2P-CSRF":r.json()["csrf"]}
                q=clients["reader"].get("/shared/lantern/1/queue").json(); row=next(r for r in q["rows"] if not r["blockers"])
                p={k:row[k] for k in ["family","row_id","expected_token"]}|dict(build_id=q["build_id"],reason="TLS review.",decision="accept")
                path="/shared/lantern/1/decision"
                assert clients["reader"].post(path,json=p,headers=headers["reader"]).status_code == 403
                assert clients["writer"].post(path,json=p,headers=headers["writer"]).json()["reviewer"]=="writer"
                assert clients["reader"].get("/shared/lantern/1/history").json()[0]["reviewer"]=="writer"
                assert not clients["other"].get("/shared/lantern/1/history").json()
                assert clients["reader"].get("/shared/lantern/1/export.xlsx").content.startswith(b"PK")
                print("PASS: real verified TLS, reviewer write, viewer denial, isolated workspace, draft XLSX.")
                if browser:
                    current_rows=clients["reader"].get("/shared/lantern/1/queue").json()["rows"]
                    fresh=next(r for r in current_rows if r["state"]=="pending" and not r["blockers"] and (r["family"],r["row_id"])!=(row["family"],row["row_id"]))
                    from playwright.sync_api import sync_playwright,expect
                    with sync_playwright() as pw:
                        chrome=pw.chromium.launch(headless=True,chromium_sandbox=True)
                        try:
                            # Disposable self-signed localhost fixture only; actual TLS verified above.
                            page=chrome.new_page(ignore_https_errors=True)
                            page.goto(origin); page.get_by_label("Account").fill("writer")
                            page.get_by_label("Enrollment key").fill(keys["writer"]); page.get_by_role("button",name="Open workspace").click()
                            expect(page.get_by_label("Artifact row")).to_be_visible()
                            page.get_by_role("button",name="Show task cards").click()
                            expect(page.locator("#task-list article").first).to_be_visible()
                            page.get_by_role("button",name="Trace selected draft row").click()
                            expect(page.locator("#chain h3")).to_contain_text("obligation")
                            page.get_by_label("Question about this study").fill("What is collected at Intake?")
                            page.get_by_role("button",name="Find cited answer").click()
                            expect(page.locator("#answer")).to_contain_text("Comfort score")
                            page.get_by_label("Artifact row",exact=True).select_option(label=fresh["family"]+" · "+fresh["row_id"])
                            expect(page.locator("#evidence")).to_contain_text(fresh["row_id"])
                            expect(page.get_by_label("Decision",exact=True)).to_be_visible()
                            page.get_by_label("Decision",exact=True).select_option("reject")
                            page.get_by_label("Review rationale").fill("Browser evidence check.")
                            page.get_by_role("button",name="Record decision").click()
                            expect(page.get_by_role("status")).to_have_text("Decision recorded.")
                            expect(page.locator("#history")).to_contain_text("Browser evidence check.")
                            events=clients["reader"].get("/shared/lantern/1/history").json()
                            assert any(e["reviewer"]=="writer" and e["decision"]=="reject" and e["row_id"]==fresh["row_id"] and e["reason"]=="Browser evidence check." for e in events)
                            page.get_by_role("button",name="Sign out").click()
                            expect(page.get_by_role("button",name="Open workspace")).to_be_visible()
                            print("PASS: real Chromium authenticated sign-in, study review, attributed history and logout.")
                        finally: chrome.close()
        finally:
            child.terminate()
            try: child.wait(timeout=5)
            except subprocess.TimeoutExpired: child.kill(); child.wait()

if __name__=="__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--browser",action="store_true")
    run(parser.parse_args().browser)
