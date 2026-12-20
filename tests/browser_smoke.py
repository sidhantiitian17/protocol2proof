"""Synthetic-only Playwright smoke; explicit invocation, never unit-test discovery."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FAMILIES = ("eCRF", "CDASH", "Collation", "DTA", "Edit checks", "DMP", "Reports", "SDTM")


@contextmanager
def synthetic_origin():
    if os.environ.get("P2P_LOCAL_KIT") or os.environ.get("P2P_REVIEW_DB"):
        raise RuntimeError("Refusing operator-selected input or persistent review storage.")
    if os.geteuid() == 0:
        raise RuntimeError("Run browser smoke as a non-root user; no sandbox fallback.")
    # Reserve the port and pass its descriptor. No scan/race or connection to an existing server.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "protocol2proof.api:app", "--fd", str(listener.fileno())],
            pass_fds=(listener.fileno(),), cwd=ROOT,
            env={**os.environ, "P2P_REVIEW_DB": ":memory:"},
        )
        try:
            client = build_opener(ProxyHandler({}))
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError(f"Local server exited: {server.returncode}")
                try:
                    with client.open(base + "/api/studies", timeout=2) as res:
                        catalog = json.load(res)
                    break
                except (URLError, TimeoutError):
                    time.sleep(.1)
            else:
                raise RuntimeError("Local server did not become available.")
            assert {(s["id"], s["source"]) for s in catalog["studies"]} == {
                ("lantern", "synthetic"), ("orbit", "synthetic")
            }, "Non-synthetic or unexpected catalog"
            yield base
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def inspect_download(page, folder):
    with page.expect_download() as started:
        page.get_by_role("link", name="Download draft XLSX").click()
    destination = Path(folder) / "synthetic-download.xlsx"
    download = started.value
    assert download.suggested_filename.lower().endswith(".xlsx")
    download.save_as(destination)
    wb = load_workbook(destination, read_only=True)
    try:
        manifest = dict(wb["Manifest"].iter_rows(min_row=2, values_only=True))
        assert (manifest["study_id"], manifest["version"], manifest["mode"]) == (
            "SYNTH-ORBIT", "1.0", "draft"
        ), "Downloaded workbook did not match selected study/version or draft mode"
        assert {"Issues", "Evidence", "Manifest"} <= set(wb.sheetnames)
    finally:
        wb.close()


def exercise(page, base, folder):
    page.goto(base, wait_until="domcontentloaded")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-LANTERN · version 1.0.")
    expect(page.get_by_label("Study dossier", exact=True)).to_have_value("lantern")
    expect(page.locator("#num-f")).to_have_text("8")
    expect(page.get_by_text("Draft outputs · Human review")).to_be_visible()

    for family in FAMILIES:
        button = page.locator("#families").get_by_role("button", name=family, exact=True)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#family-title")).to_have_text(f"{family} · Draft rows")
        expect(page.locator("#artifact-list li").first).to_be_visible()

    record = page.locator("#obligations button").first
    record.focus()
    record.press("Enter")
    expect(page.locator("#inspector-title")).to_be_focused()
    page.locator("#detail").get_by_role("button", name="Read source excerpt").first.click()
    expect(page.locator("#detail .source-preview pre").first).to_be_visible()
    assert page.locator("#detail .source-preview pre").first.inner_text().strip()

    page.locator("#version").select_option("2")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-LANTERN · version 2.0.")
    page.locator("#study-picker").select_option("orbit")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-ORBIT · version 1.0.")
    page.locator("#queue button").first.click()
    expect(page.locator("#decision")).to_be_focused()
    expect(page.locator("#queue-evidence summary")).to_be_visible()
    inspect_download(page, folder)

    page.set_viewport_size({"width": 390, "height": 844})
    # A horizontal viewport overflow isn't fixed by elements merely being present.
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Phone viewport overflows horizontally"
    page.locator("#obligations button").first.click()
    expect(page.locator("#inspector-title")).to_be_in_viewport()
    expect(page.locator("#detail h3").first).to_be_visible()


def main():
    with synthetic_origin() as base, TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(headless=True, chromium_sandbox=True)
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
            errors, foreign = [], []
            expected = urlsplit(base)
            def restrict(route):
                url = urlsplit(route.request.url)
                if (url.scheme, url.netloc) != (expected.scheme, expected.netloc):
                    foreign.append(url.netloc)
                    return route.abort()
                return route.continue_()
            context.route("**/*", restrict)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            exercise(page, base, tmp)
            assert not foreign and not errors, (foreign, errors)
            print("PASS synthetic browser journey: 2 studies, 2 Lantern versions, 8 families, "
                  "keyboard and source inspection, queue, XLSX, 390px phone viewport; "
                  f"Chromium {browser.version}.")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
