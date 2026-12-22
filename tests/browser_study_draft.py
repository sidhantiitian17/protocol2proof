"""Real browser, real server, synthetic kit: suggestion, refusal, approval, amendment and download."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_study_drafts import STUDY, protocol, write_kit  # noqa: E402


def journey(page, base):
    status, todo = page.locator("#draft-status"), page.locator("#draft-filter option").first
    tab = lambda name: page.locator(f"#tab-{name}").click()
    # Overview: the first study is open already, and the next step is one button
    page.goto(base)
    expect(page.locator("#next-title")).to_have_text("0 of 13 reviewed")
    page.get_by_role("button", name="Approve 3 strong matches").click()
    expect(status).to_contain_text("Enter your name first")
    page.fill("#draft-reviewer", "Demo reviewer")
    page.get_by_role("button", name="Approve 3 strong matches").click()
    expect(page.locator("#next-title")).to_have_text("3 of 13 reviewed")
    page.locator("#role").select_option("statistician")
    expect(page.locator("#role-title")).to_have_text("For the Statistician")
    expect(page.locator("#next-title")).to_have_text("0 of 2 reviewed")
    page.locator("#role").select_option("all")
    tab("ask")
    expect(page.locator("#draft-ask-model")).to_contain_text("No language model is connected")
    page.locator("#draft-question").fill("Which forms are collected at Week 4?")
    page.locator("#draft-ask-send").click()
    expect(page.locator("#draft-answer")).to_contain_text("Forms collected at Week 4")
    # Lineage in both directions
    tab("lineage")
    expect(page.locator(".map-focus")).to_contain_text("Change in grip")
    page.locator("#draft-find").fill("grip strength result")
    page.locator("#draft-found button").first.click()
    expect(page.locator(".map-focus")).to_contain_text("Field")
    expect(page.locator(".map-column").first).to_contain_text("Endpoint (1)")
    # Review everything
    tab("review")
    while todo.inner_text() != "To review (0)":
        before = todo.inner_text()
        log = page.get_by_label("How is the new form filled in?")
        if log.count():
            log.select_option("no")
        elif page.locator("#draft-detail").get_by_text("No form chosen").count():
            page.locator("#draft-detail").get_by_label("Add a form").select_option("QCM")
            page.get_by_label("Reason (needed").fill("Synthetic choice")
        page.locator("#draft-detail").get_by_role("button", name="Approve").click()
        expect(todo).not_to_have_text(before)
    page.locator("#draft-values-title").click()
    page.locator("#draft-group").select_option("v|Vendor transfer: Central Laboratory")
    page.get_by_label("Vendor name: This transfer").fill("Example Labs")
    page.locator("#draft-values-form button").click()
    expect(page.locator("#draft-values-status")).to_contain_text("1 saved")
    tab("outputs")
    page.locator("#draft-table").select_option("DTA_Requirements")
    expect(page.locator("#draft-grid")).to_contain_text("Example Labs")
    page.locator("#draft-quality-title").click()
    expect(page.locator("#draft-quality-title")).to_contain_text("0 to fix")
    with page.expect_download() as design:
        page.locator("#draft-design-file").click()
    assert design.value.suggested_filename.endswith("_trial-design.zip")
    tab("overview")
    with page.expect_download() as download:
        page.get_by_role("button", name="Download reviewed workbook").click()
    assert download.value.suggested_filename == f"{STUDY}_V1.0_reviewed.xlsx"
    # A what-if drafts the study again, asks for another look, and can be closed
    tab("changes")
    form = page.locator("#draft-whatif-form")
    form.locator("select[name=id]").select_option("ENC-02")
    form.locator("input[name=before]").fill("9")
    form.locator("button").click()
    expect(page.locator("#studio-whatif")).to_contain_text("What-if, not a protocol version")
    expect(page.locator("#draft-changes-body")).to_contain_text("Days allowed before: “2” became “9”")
    expect(page.locator("#tab-review")).not_to_have_text("Review")
    page.get_by_role("button", name="Close it").click()
    expect(page.locator("#studio-whatif")).to_be_hidden()
    expect(page.locator("#tab-review")).to_have_text("Review")
    # Amendment, then a file from this device, then a comparison
    page.locator("#version").select_option("2.0")
    expect(page.locator("#tab-review")).to_have_text("Review (3)")
    tab("review")
    expect(page.locator("#draft-detail")).to_contain_text("Changed since")
    tab("changes")
    expect(page.locator("#draft-changes-body")).to_contain_text("Aged 21 or over")
    expect(page.locator("#draft-changes-body")).to_contain_text("unchanged")
    page.locator("#draft-impact summary").click()
    page.locator("#draft-subject").select_option("endpoint|EP-1")
    expect(page.locator("#draft-impact-body")).to_contain_text("EDC build")
    send = lambda doc: page.locator("#draft-file").set_input_files({"name": "p.json", "mimeType": "application/json", "buffer": doc.encode()})
    send("not json")
    expect(status).to_contain_text("not a valid JSON file")
    send(json.dumps(protocol("1.0")).replace(STUDY, "OTHER-1"))
    expect(page.locator("#study-picker")).to_have_value("OTHER-1")
    expect(page.locator("#next-title")).to_have_text("0 of 13 reviewed")
    tab("changes")
    page.locator("#draft-other").select_option(f"{STUDY}|1.0")
    expect(page.locator("#draft-compare-body")).to_contain_text("shared")
    page.set_viewport_size({"width": 390, "height": 844})
    for name in ("overview", "review", "outputs", "changes", "lineage", "ask"):
        tab(name)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390, name


def main():
    with TemporaryDirectory() as tmp:
        kit = Path(tmp) / "kit.zip"
        write_kit(kit)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("P2P_")}
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "protocol2proof.api:app", "--host", "127.0.0.1", "--port",
                                   str(port), "--log-level", "error"], cwd=ROOT, env={**env, "P2P_LOCAL_KIT": str(kit)})
        try:
            base = f"http://127.0.0.1:{port}/"
            for _ in range(80):
                try:
                    urlopen(base).close()
                    break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as p:
                browser = p.chromium.launch(channel=os.environ.get("P2P_TEST_BROWSER") or None)
                page, errors = browser.new_page(), []
                page.on("pageerror", lambda e: errors.append(str(e)))
                journey(page, base)
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait()
    print("study draft browser journey: ok")


if __name__ == "__main__":
    main()
