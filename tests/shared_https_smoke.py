"""Disposable local TLS test: two workspaces; optional real Chromium UI journey."""
import argparse
import contextlib
import json
from urllib.parse import parse_qs, urlsplit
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


def proposal_browser(page, client):
    """Drive real authenticated endpoints; never intercept browser requests."""
    from openpyxl import load_workbook
    from playwright.sync_api import expect

    base="/shared/lantern/1/"
    proposals=client.get(base+"proposals").raise_for_status().json()["proposals"]
    options=[(i,r) for i,r in enumerate(proposals) if r["can_approve"] and r["approvable_forms"]]
    index,proposal=next(((i,r) for i,r in options if r["selection_required"]), options[0])
    select=page.get_by_label("Activity proposal",exact=True)
    expect(select).to_be_enabled()
    select.select_option(str(index))
    generate=page.get_by_role("button",name="Generate approved-only export")
    expect(generate).to_be_disabled()
    approve=page.get_by_role("button",name="Approve selected proposal")
    choice=page.get_by_label("Forms to approve (select explicitly)")
    selected=proposal["approvable_forms"][:1]
    if proposal["selection_required"]:
        expect(approve).to_be_disabled()
        choice.select_option(selected)
    else:
        expect(choice).to_be_hidden()
        selected=proposal["forms"]
    rationale=page.get_by_label("Proposal review rationale")
    rationale.fill("Individually selected in the real HTTPS browser.")
    old_pin=client.get(base+"decision-snapshot").raise_for_status().json()["sha256"]
    approve.click()
    expect(page.locator("#proposal-feedback")).to_have_text("Decision recorded.")
    expect(page.locator("#proposal-state")).to_contain_text("approved")
    snapshot=client.get(base+"decision-snapshot").raise_for_status().json()
    assert snapshot["sha256"]!=old_pin
    decision=next(r for r in snapshot["snapshot"]["decisions"] if r["activity_id"]==proposal["activity_id"])
    assert decision["state"]=="approved"
    assert list(decision["forms"])==list(selected)
    generate.click()
    link=page.get_by_role("link",name="Download approved-only export (JSON)")
    excel=page.get_by_role("link",name="Download approved-only export (XLSX)")
    expect(link).to_be_visible()
    expect(excel).to_be_visible()
    saved_uri=link.get_attribute("href")
    excel_uri=excel.get_attribute("href")
    pins=parse_qs(urlsplit(saved_uri).query)
    assert pins["snapshot_sha256"]==[snapshot["sha256"]]
    assert parse_qs(urlsplit(excel_uri).query)==dict(pins,format=["xlsx"])
    pinned=client.get(saved_uri).raise_for_status()
    assert pinned.headers["X-Generation-SHA256"]==pins["generation_sha256"][0]
    with page.expect_download() as json_download:
        link.click()
    actual=json.loads(json_download.value.path().read_bytes())
    assert actual==pinned.json() and actual["generation_sha256"]==pins["generation_sha256"][0]
    linked=actual["reviewed_links"]["crf_rows"]
    assert {(r["activity_id"],r["form_oid"]) for r in linked}=={(proposal["activity_id"],form) for form in selected}
    with page.expect_download() as workbook_download:
        excel.click()
    with workbook_download.value.path().open("rb") as handle:
        workbook=load_workbook(handle,read_only=True,data_only=True)
        try:
            meta=dict(list(workbook["Metadata"].values)[1:])
            assert meta["generation_sha256"]==pins["generation_sha256"][0]
            header,*rows=list(workbook["Reviewed CRF"].values)
            assert {row[header.index("form_oid")] for row in rows}==set(selected)
        finally:workbook.close()
    rationale.fill("Revoke the individual browser decision.")
    page.get_by_role("button",name="Reject selected proposal").click()
    expect(page.locator("#proposal-state")).to_contain_text("rejected")
    expect(link).to_have_count(0)
    expect(excel).to_have_count(0)
    assert client.get(saved_uri).status_code==409
    assert client.get(excel_uri).status_code==409


def run(browser=False):
    if browser and os.geteuid()==0:
        raise RuntimeError("Run browser smoke as a non-root user; no sandbox fallback.")
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); state=root/"state"; cert=root/"tls.crt"; key=root/"tls.key"
        keys={user:provision(state,user,role,ws,["lantern:1","lantern:2"] if user=="writer" else ["lantern:1"])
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
                amendment="/shared/lantern/1/proposal-amendment/2"
                assert clients["reader"].get(amendment).status_code==403
                writer_scopes=clients["writer"].get("/shared/me").raise_for_status().json()["studies"]
                reader_scopes=clients["reader"].get("/shared/me").raise_for_status().json()["studies"]
                assert next(s for s in writer_scopes if s["key"]=="lantern:1")["next_version"]=="2"
                assert reader_scopes==[{"key":"lantern:1"}]
                preview=clients["writer"].get(amendment).raise_for_status().json()
                assert preview["approvals_transferred"]==0 and preview["clinical_signoff"] is False
                print("PASS: real verified TLS, reviewer write, viewer denial, workspace isolation, draft XLSX and authorized adjacent amendment.")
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
                            page.get_by_label("Review rationale",exact=True).fill("Browser evidence check.")
                            page.get_by_role("button",name="Record decision").click()
                            expect(page.locator("#status")).to_have_text("Decision recorded.")
                            expect(page.locator("#history")).to_contain_text("Browser evidence check.")
                            events=clients["reader"].get("/shared/lantern/1/history").json()
                            assert any(e["reviewer"]=="writer" and e["decision"]=="reject" and e["row_id"]==fresh["row_id"] and e["reason"]=="Browser evidence check." for e in events)
                            proposal_browser(page,clients["reader"])
                            preview=page.get_by_role("button",name="Preview adjacent amendment")
                            expect(preview).to_be_enabled()
                            preview.click()
                            expect(page.locator("#amend-summary")).to_contain_text("0 approvals transferred")
                            expect(page.locator("#amend-counts")).to_contain_text("Eligible for reconfirmation (not approved)")
                            page.get_by_label("Study and version").select_option("lantern:2")
                            expect(page.locator("#amend-results")).to_be_hidden()
                            expect(preview).to_be_disabled()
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
