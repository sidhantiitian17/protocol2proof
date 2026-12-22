"""Real browser, real server, synthetic kit: suggestion, refusal, approval, amendment and download."""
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
from test_study_drafts import STUDY, write_kit  # noqa: E402


def journey(page, base):
    status, todo = page.locator("#draft-status"), page.locator("#draft-filter option").first
    page.goto(base)
    expect(status).to_contain_text("bundled example")
    page.locator("#study-picker").select_option(STUDY)
    expect(status).to_contain_text("0 of 7")
    expect(page.locator("#draft-reviewed")).to_be_hidden()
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
        elif page.get_by_text("No form chosen").count():
            page.locator("#draft-detail").get_by_label("Add a form").select_option("QCM")
            page.get_by_label("Reason (needed").fill("Synthetic choice")
        page.get_by_role("button", name="Approve form").click()
        expect(todo).not_to_have_text(before)
    with page.expect_download() as download:
        page.get_by_role("link", name="Download locally reviewed draft").click()
    assert download.value.suggested_filename == f"{STUDY}_V1.0_local-rehearsal_reviewed.xlsx"
    page.locator("#version").select_option("2.0")
    expect(todo).to_have_text("To review (7)")
    expect(page.locator("#draft-detail")).to_contain_text("Changed since")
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
