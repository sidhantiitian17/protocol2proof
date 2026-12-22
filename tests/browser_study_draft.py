"""Real browser, real server, synthetic kit: suggestion, refusal, approval, amendment and download."""
from io import BytesIO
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
import protocol_documents as made  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from test_study_drafts import STUDY, protocol, write_kit  # noqa: E402

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def journey(page, base):
    status, todo = page.locator("#draft-status"), page.locator("#draft-filter option").first
    page.goto(base.rstrip("/")+"/evidence")
    expect(status).to_contain_text("bundled example")
    page.locator("#study-picker").select_option(STUDY)
    expect(status).to_contain_text("0 of 13")
    expect(page.locator("#draft-reviewed")).to_be_hidden()
    page.locator("#draft-plan-tools summary").click()
    page.locator("#draft-plan-kind").select_option("participants")
    page.get_by_label("Planned participants",exact=True).fill("73")
    page.locator("#draft-plan-go").click()
    expect(page.locator("#draft-plan-result")).to_contain_text("No version saved")
    expect(page.locator("#draft-plan-result")).to_contain_text("SDTM_TS")
    page.locator("#draft-trace-activity").select_option("ACT-01")
    page.locator("#draft-trace-go").click()
    expect(page.locator("#draft-trace-result")).to_contain_text("QGRIP")
    page.locator("#draft-trace-scope").select_option("reviewed")
    page.locator("#draft-trace-go").click()
    expect(page.locator("#draft-trace-result")).to_contain_text("No current local approval")
    page.locator("#draft-plan-tools summary").click()
    page.get_by_role("button", name="Select strong matches").click()
    page.locator("#draft-bulk").click()
    expect(status).to_contain_text("Enter the reviewer name")
    page.fill("#draft-reviewer", "Demo reviewer")
    page.locator("#draft-bulk").click()
    expect(status).to_contain_text("1 approved")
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
    page.locator("#draft-ask summary").click()
    expect(page.locator("#draft-ask-model")).to_contain_text("Local search only")
    page.locator("#draft-question").fill("Which forms are collected at Week 4?")
    page.locator("#draft-ask-send").click()
    expect(page.locator("#draft-answer")).to_contain_text("Schedule entries at Week 4")
    page.locator("#draft-quality-title").click()
    expect(page.locator("#draft-quality-title")).to_contain_text("0 to fix")
    expect(page.locator("#draft-quality-list li").first).to_be_visible()
    with page.expect_download() as design:
        page.locator("#draft-design-file").click()
    assert design.value.suggested_filename.endswith("_trial-design.zip")
    page.locator("#draft-values-title").click()
    page.locator("#draft-group").select_option("v|Vendor transfer: Central Laboratory")
    page.get_by_label("Vendor name: This transfer").fill("Example Labs")
    page.locator("#draft-values-form button").click()
    expect(page.locator("#draft-values-status")).to_contain_text("1 saved")
    page.locator("#draft-table").select_option("DTA_Requirements")
    expect(page.locator("#draft-grid")).to_contain_text("Example Labs")
    page.fill("#draft-value-reason","Synthetic values reviewed for this version only")
    page.locator("#draft-value-review").click()
    expect(page.locator("#draft-value-reviewed-state")).to_contain_text("reviewed locally")
    with page.expect_download() as download:
        page.get_by_role("link", name="Download locally reviewed draft").click()
    assert download.value.suggested_filename == f"{STUDY}_V1.0_local-rehearsal_reviewed.xlsx"
    page.locator("#version").select_option("2.0")
    expect(todo).to_have_text("To review (13)")
    expect(page.locator("#draft-detail")).to_contain_text("Changed since")
    page.locator("#draft-changes-title").click()
    expect(page.locator("#draft-changes-body")).to_contain_text("Aged 21 or over")
    page.locator("#draft-impact summary").click()
    page.locator("#draft-subject").select_option("endpoint|EP-1")
    expect(page.locator("#draft-impact-body")).to_contain_text("EDC build")
    third = protocol("2.0")
    third["study"]["versions"][0]["versionIdentifier"] = "3.0"
    page.locator("#draft-file").set_input_files({"name": "v3.json", "mimeType": "application/json", "buffer": json.dumps(third).encode()})
    page.locator("#draft-open-file").click()
    expect(page.locator("#draft-changes-title")).to_have_text("Changes since version 2.0")
    expect(page.locator("#version")).to_have_value("3.0")
    # A Word protocol shows what was read and what it does not say.
    page.locator("#draft-file").set_input_files({"name": "plan.docx", "mimeType": WORD, "buffer": made.word(made.content())})
    page.locator("#draft-open-file").click()
    expect(page.locator("#study-picker")).to_have_value(made.STUDY)
    expect(page.locator("#draft-read")).to_contain_text("4 visits, 5 activities, 12 scheduled assessments")
    expect(page.locator("#draft-read")).to_contain_text("no planned day (Within 7 days of leaving)")
    expect(page.locator("#draft-items")).to_contain_text("Protocol read from Word")
    # A worksheet filled in elsewhere is checked, then saved.
    page.locator("#draft-values-title").click()
    with page.expect_download() as got:
        page.locator("#draft-sheet-get").click()
    book = load_workbook(BytesIO(Path(got.value.path()).read_bytes()))
    book["README"]["B4"] = "Pat Example"
    row = next(r for r in book["Vendor and study values"].iter_rows(min_row=2) if r[2].value == "Vendor name")
    row[5].value = "Example Laboratory"
    filled = BytesIO()
    book.save(filled)
    page.locator("#draft-sheet-file").set_input_files({"name": "filled.xlsx", "mimeType": XLSX, "buffer": filled.getvalue()})
    page.locator("#draft-sheet-check").click()
    expect(page.locator("#draft-sheet-result")).to_contain_text("1 new answer from Pat Example")
    page.locator("#draft-sheet-save").click()
    expect(page.locator("#draft-sheet-result")).to_contain_text("1 saved from Pat Example")
    expect(page.locator("#draft-value-reviewed-state")).to_contain_text("not reviewed")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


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
                browser = p.chromium.launch(chromium_sandbox=True, channel=os.environ.get("P2P_TEST_BROWSER") or None)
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
