"""Synthetic-only Playwright smoke; explicit invocation, never unit-test discovery."""
from contextlib import contextmanager
from hashlib import sha256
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
def synthetic_origin(*, positive_controls=False):
    if any(os.environ.get(key) for key in ("P2P_LOCAL_KIT", "P2P_REVIEW_DB", "P2P_CROSSWALK_PACKAGE", "P2P_CROSSWALK_REGISTRY")):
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
            [sys.executable, "-m", "uvicorn",
             *(["browser_fixture_server:fixture_app", "--factory", "--app-dir", str(ROOT / "tests")]
               if positive_controls else ["protocol2proof.api:app"]), "--fd", str(listener.fileno())],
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
                ("lantern", "synthetic"), ("orbit", "synthetic"), ("lantern-workbook", "synthetic")
            }, "Non-synthetic or unexpected catalog"
            yield base
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


def crosswalk_journey(page, base):
    expected = page.request.get(base + "/api/crosswalk?study=lantern&version=1")
    assert expected.ok
    snapshot = expected.json()
    checked = {r["review_key"] for r in snapshot["rows"] if r["state"] == "evidence_checked"}
    blocked = {r["review_key"] for r in snapshot["rows"] if r["state"] != "evidence_checked"}
    assert len(checked) == 2 and blocked, "Synthetic fixture must exercise checked and unresolved mappings."
    # Unresolved mappings must be findable independently of the attestation-only picker.
    problem = next(r for r in snapshot["rows"] if r["state"] in {"unresolved", "ambiguous"})
    page.locator("#map-state").select_option("needs_review")
    page.locator("#map-search").fill(problem["review_key"])
    expect(page.locator("#map-list button")).to_have_count(1)
    page.locator("#map-list button").press("Enter")
    expect(page.locator("#map-inspect")).to_be_focused()
    expect(page.locator("#map-inspect")).to_contain_text(problem["reason"])
    expect(page.locator("#map-inspect").get_by_role("button", name="Inspect local attestation form")).to_have_count(0)
    page.locator("#map-inspect").get_by_role("button", name="Leave unchanged").click()
    expect(page.locator("#map-count")).to_contain_text("No decision recorded.")
    expect(page.locator("#map-list button")).to_be_focused()
    select = page.locator("#crosswalk-row")
    expect(select.locator("option")).to_have_count(2)
    assert set(select.locator("option").evaluate_all("(opts) => opts.map(o => o.value)")) == checked
    expect(page.locator("#crosswalk-form")).to_be_visible()
    key = sorted(checked)[0]
    select.select_option(key)
    expect(page.locator("#crosswalk-evidence pre")).to_contain_text(key)
    expect(page.get_by_text("Not clinically validated", exact=False).first).to_be_visible()
    page.locator("#crosswalk-reviewer").fill("Synthetic fixture reviewer")
    page.locator("#crosswalk-reason").fill("Compared both cited links on this draft.")
    page.locator("#crosswalk-confirm").check()
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/crosswalk-review" and r.request.method == "POST") as post:
        page.locator("#crosswalk-save").click()
    assert post.value.ok and post.value.json()["authenticated"] is False
    expect(page.locator("#crosswalk-status")).to_contain_text("1 available for local attestation")
    assert select.input_value() == next(iter(checked - {key}))
    # Re-open from a fresh page, not an optimistic DOM state or cached response.
    page.reload()
    expect(select.locator("option")).to_have_count(1)
    assert set(select.locator("option").evaluate_all("(opts) => opts.map(o => o.value)")) == checked - {key}
    page.locator("#crosswalk-report summary").click()
    records = {r["review_key"]: r for r in json.loads(page.locator("#crosswalk-report pre").inner_text())}
    assert records[key]["review_status"] == "sme_accepted_local_attestation"
    assert records[key]["local_attestation"]["reviewer"] == "Synthetic fixture reviewer"
    assert records[key]["local_attestation"]["build_id"] == snapshot["build_id"]
    assert all(not records[k]["local_attestation"] for k in blocked)
    expect(page.get_by_text("Not clinically validated", exact=False).first).to_be_visible()


def inspect_download(page, folder, base, study_id, key):
    response = page.request.get(base + f"/api/study?study={key}&version=1")
    assert response.ok
    study = response.json()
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
            study_id, "1.0", "draft"
        ), "Downloaded workbook did not match selected study/version or draft mode"
        assert {"Issues", "Evidence", "Manifest", "Decisions"} <= set(wb.sheetnames)
        assert manifest["clinical_status"] == "not_clinically_validated"
        assert manifest["structural_verification_ok"] is study["verification"]["ok"]
        assert manifest["draft_readiness"] == study["readiness"]["status"]
        assert manifest["source_scope"] == study["source_binding"]["scope"]
        assert manifest["protocol_sha256"] == study["source_binding"]["protocol_sha256"]
        assert manifest["decision_history_scope"] == "local_draft_events" and manifest["local_decision_count"] == 0
        assert manifest["m11_coverage_status"] == "not_provided"
    finally:
        wb.close()


def exercise(page, base, folder):
    page.goto(base.rstrip("/")+"/evidence", wait_until="domcontentloaded")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-LANTERN · version 1.0.")
    expect(page.get_by_label("Study dossier", exact=True)).to_have_value("lantern")
    expect(page.locator("#num-f")).to_have_text("8")
    expect(page.get_by_text("Draft outputs · Human review")).to_be_visible()

    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/occurrence-scope") as scope:
        page.get_by_role("button",name="Inspect occurrence scope").click()
    assert scope.value.ok
    expect(page.locator("#detail")).to_contain_text("not proof of patient eligibility")
    expect(page.locator("#sponsor-links")).to_be_visible()
    assert "build_id=" in page.locator("#sponsor-intake").get_attribute("href")
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/candidate-matrix") as matrix:
        page.locator("#matrix-load").click()
    assert matrix.value.ok and matrix.value.json()["importable"] is False
    expect(page.locator("#matrix-download")).to_be_visible()
    with page.expect_download() as candidate_download:
        page.locator("#matrix-download").click()
    assert json.loads(Path(candidate_download.value.path()).read_text()) == matrix.value.json()

    crosswalk_journey(page, base)
    expect(page.locator("#prep-body")).to_be_hidden()
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/crosswalk-preparation") as read:
        page.locator("#prep-load").click()
    assert read.value.ok
    dossier = read.value.json()
    assert dossier["scope"] == "candidate_preparation_only"
    assert len(dossier["rows"]) <= 20 and dossier["total"] >= 2
    assert any(r["state"] == "candidate" for r in dossier["rows"])
    assert any(r["state"] == "unresolved" for r in dossier["rows"])
    expect(page.locator("#prep-status")).to_contain_text("Proposals only")
    candidate_idx = next(i for i,r in enumerate(dossier["rows"]) if r["state"] == "candidate")
    offered = page.locator("#prep-results > details").nth(candidate_idx)
    offered.locator("summary").first.click()
    expect(offered.get_by_label("Inspect one candidate")).to_be_visible()
    expect(offered).to_contain_text("source-bound catalogue reference")
    missing_idx = next(i for i,r in enumerate(dossier["rows"]) if r["state"] == "unresolved")
    gap = page.locator("#prep-results > details").nth(missing_idx)
    gap.locator("summary").first.click()
    expect(gap).to_contain_text("No acquisition candidate supplied")
    expect(gap.get_by_role("button", name="Record local attestation")).to_have_count(0)
    # The potentially expensive candidate report is requested explicitly, not an approved artifact.
    expect(page.locator("#dmp-controls")).to_be_hidden()
    with page.expect_response(lambda r: urlsplit(r.url).path == "/api/dmp-candidates") as read:
        page.locator("#dmp-load").click()
    assert read.value.ok
    proposals = read.value.json()
    assert proposals["status"] == "review_only"
    expect(page.locator("#dmp-status")).to_contain_text(f"{len(proposals['groups'])} matching")
    expect(page.locator("#dmp-status")).to_contain_text("none auto-selected")
    page.locator("#dmp-search").fill("Synthetic nonexistent group")
    expect(page.locator("#dmp-results")).to_contain_text("No proposed groups match")
    inspect_download(page, folder, base, "SYNTH-LANTERN", "lantern")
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
    inspect_download(page, folder, base, "SYNTH-ORBIT", "orbit")

    page.set_viewport_size({"width": 390, "height": 844})
    # A horizontal viewport overflow isn't fixed by elements merely being present.
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Phone viewport overflows horizontally"
    page.locator("#obligations button").first.click()
    expect(page.locator("#inspector-title")).to_be_in_viewport()
    expect(page.locator("#detail h3").first).to_be_visible()


def positive_candidate_journey(page, base):
    """Read real rendered, source-backed proposals; opening them cannot attest or approve."""
    page.goto(base.rstrip("/")+"/evidence", wait_until="domcontentloaded")
    expect(page.locator("#notice")).to_contain_text("SYNTH-LANTERN")
    page.locator("#study-picker").select_option("orbit")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-ORBIT · version 1.0.")
    def state():
        out=[]
        for endpoint in ("history","crosswalk","study"):
            response=page.request.get(f"{base}/api/{endpoint}?study=orbit&version=1")
            assert response.ok
            out.append(response.json())
        return out
    before=state()
    writes=[]
    page.on("request",lambda r: writes.append(r.url) if r.method not in {"GET","HEAD","OPTIONS"} else None)
    page.locator("#matrix-load").click()
    cell=page.locator("#matrix-cells > details").first
    cell.locator("summary").click()
    expect(cell).to_contain_text("ORBIT.QS")
    expect(cell).to_contain_text("form usage unconfirmed")
    cell.get_by_text("Source pointers and occurrence",exact=True).first.click()
    expect(cell.locator("pre").first).to_contain_text("orbit-review.json#/collection/0")
    page.locator("#prep-load").click()
    row=page.locator("#prep-results > details").filter(has_text="Comfort score")
    row.locator("summary").first.click()
    expect(row.get_by_label("Inspect one candidate")).to_be_visible()
    expect(row).to_contain_text("ORBIT.COMFORT")
    expect(row.get_by_text('Dictionary hint only: QS.QSORRES · condition: QSTESTCD EQ "COMFORT"',exact=True)).to_be_visible()
    expect(row).not_to_contain_text('QSTESTCD EQ "OTHER"')
    source_sha=sha256((ROOT/"tests"/"browser_fixtures"/"orbit-review.json").read_bytes()).hexdigest()
    for title,ptr in (("Inspect source pointers and SHA-256","orbit-review.json#/collection/0"),
                      ("Target source references","orbit-review.json#/sdtm/0")):
        row.get_by_text(title,exact=True).click()
        pre=row.locator("pre").filter(has_text=ptr)
        expect(pre).to_be_visible()
        assert json.loads(pre.inner_text())==[{"pointer":ptr,"source_sha256":source_sha}]
    row.get_by_role("button", name="Inspect field dictionary").click()
    field=row.locator(".field-review")
    expect(field).to_contain_text("Not clinically validated")
    expect(field).to_contain_text("orbit-review.json#/collection/0")
    expect(field).to_contain_text('WHERE: QSTESTCD EQ "OTHER" · study applicability not evaluated')
    with page.expect_download() as download:
        field.get_by_role("button", name="Download local reviewer packet").click()
    packet=json.loads(Path(download.value.path()).read_text())
    assert packet["status"]=="pending_review" and packet["importable"] is False
    assert packet["study"]=="orbit" and packet["dictionary"]["field_oid"]=="ORBIT.COMFORT"
    assert packet["dictionary"]["evidence"]==[{"pointer":"orbit-review.json#/collection/0","source_sha256":source_sha}]
    page.locator("#prep-priority").check()
    expect(page.get_by_role("button",name="Download local reviewer packet")).to_have_count(0)
    page.locator("#dmp-load").click()
    group=page.locator("#dmp-results > details")
    expect(group).to_have_count(1)
    group.locator("summary").first.click()
    group.get_by_text("Proposed only · QC-COMFORT",exact=True).click()
    body=group.locator("pre").filter(has_text="QC-COMFORT")
    expect(body).to_be_visible()
    c=json.loads(body.inner_text())
    assert c["item_evidence"]==["orbit-review.json#/dmp/0"]
    assert c["review_text"]=="Review the comfort score for transcription errors."
    assert c["report"]=={"id":"ORBIT-QC-LIST","status":"catalogue_reference","label":"Synthetic comfort-score listing","evidence":["orbit-review.json#/reports/0"]}
    group.get_by_text("Protocol obligations and their source references",exact=True).click()
    protocol=group.locator("pre").filter(has_text="orbit-start")
    expect(protocol).to_be_visible()
    assert "/study/versions/0/biomedicalConcepts/0" in json.loads(protocol.inner_text())[0]["evidence"]
    assert state()==before, "Inspection changed the review history, mapping state or generated draft."
    assert writes==[], f"Inspection sent mutating requests: {writes}"


def main():
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser=p.chromium.launch(headless=True,chromium_sandbox=True)
        try:
            for positive in (False,True):
                with synthetic_origin(positive_controls=positive) as base:
                    context=browser.new_context(viewport={"width":1280,"height":800},service_workers="block")
                    errors,foreign=[],[]
                    expected=urlsplit(base)
                    def restrict(route):
                        url=urlsplit(route.request.url)
                        if (url.scheme,url.netloc)!=(expected.scheme,expected.netloc):
                            foreign.append(url.netloc)
                            return route.abort()
                        return route.continue_()
                    context.route("**/*",restrict)
                    page=context.new_page()
                    page.on("pageerror",lambda error: errors.append(str(error)))
                    try:
                        if positive:
                            positive_candidate_journey(page,base)
                            from browser_cell_trace import exercise_cell_trace
                            exercise_cell_trace(page,base)
                        else:
                            exercise(page,base,tmp)
                            from browser_tutorial import tutorial_journey
                            tutorial_journey(page,base,tmp)
                        assert not foreign and not errors,(foreign,errors)
                    finally:
                        context.close()
            print("PASS: synthetic desktop/phone, eight families, local attestation, source, two XLSX downloads; "
                  "separate positive ORBIT candidate/conditional SDTM and DMP proposal inspection, zero writes. "
                  f"Chromium {browser.version}.")
        finally:
            browser.close()


if __name__=="__main__":
    main()
