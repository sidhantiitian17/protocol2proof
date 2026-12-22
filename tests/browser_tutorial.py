"""Hosted synthetic workbook journey. Invoked by browser_smoke's sandboxed runner."""
import json
from pathlib import Path
from urllib.parse import urlsplit
from openpyxl import load_workbook
from playwright.sync_api import expect

FAMILIES = ("eCRF", "CDASH", "Collation", "DTA", "SDTM", "Edit Checks", "DMP", "Reports")


def records(book, sheet):
    header, *body = book[sheet].values
    return [dict(zip(header, r)) for r in body]


def wait_for_review_transition(page, remaining):
    # An HTTP response is not a rendered acknowledgement. The submit handler still
    # resets fields, re-fetches the crosswalk, replaces options and restores Submit.
    suffix = f"{len(remaining)} available for local attestation."
    status = page.locator("#crosswalk-status")
    expect(status).to_contain_text("Local review recorded.")
    expect(status).to_contain_text(suffix)
    if remaining:
        options = page.locator("#crosswalk-row option")
        expect(options).to_have_count(len(remaining))
        assert set(options.evaluate_all("(items) => items.map(item => item.value)")) == {r["review_key"] for r in remaining}
        expect(page.locator("#crosswalk-save")).to_be_enabled()
    else:
        expect(page.locator("#crosswalk-form")).to_be_hidden()


def tutorial_journey(page, base, folder):
    page.goto(base.rstrip("/")+"/evidence", wait_until="domcontentloaded")
    expect(page.locator("#study-picker")).to_have_value("lantern")
    page.locator("#study-picker").select_option("lantern-workbook")
    expect(page.locator("#notice")).to_have_text("Showing SYNTH-LANTERN-WORKBOOK · version 1.0.")
    query = "?study=lantern-workbook&version=1"
    crosswalk = page.request.get(base + "/api/crosswalk" + query).json()
    build = crosswalk["build_id"]
    checked = [r for r in crosswalk["rows"] if r["state"] == "evidence_checked"]
    no_map, = (r for r in crosswalk["rows"] if r["state"] == "documented_no_map")
    assert len(checked) == 2
    link = page.locator("#sponsor-book")
    expect(link).to_be_visible()
    assert build in link.get_attribute("href")

    def read_download():
        with page.expect_download() as dl:
            link.click()
        path = Path(folder) / "tutorial-reviewed.xlsx"
        dl.value.save_as(path)
        book = load_workbook(path, read_only=True)
        try:
            status, = records(book, "Status")
            assert status["build_id"] == build and status["draft_only"] is True and status["clinical_signoff"] is False
            return {f: records(book, f) for f in FAMILIES}
        finally:
            book.close()

    assert not any(read_download().values())
    # Do not admit unresolved, incomplete or unrelated mappings to the UI picker.
    allowed = checked + [no_map]
    picker = page.locator("#crosswalk-row option")
    expect(picker).to_have_count(len(allowed))
    assert set(picker.evaluate_all("(opts) => opts.map(o => o.value)")) == {r["review_key"] for r in allowed}
    for i, row in enumerate(allowed):
        page.locator("#crosswalk-row").select_option(row["review_key"])
        expect(page.locator("#crosswalk-evidence pre")).to_contain_text(row["review_key"])
        if row is no_map:
            expect(page.locator("#crosswalk-evidence pre")).to_contain_text("Fixture collection-only use.")
        page.locator("#crosswalk-reviewer").fill("Fictional CI reviewer")
        page.locator("#crosswalk-reason").fill("Checked fictional source and usage scope.")
        page.locator("#crosswalk-confirm").check()
        assert page.locator("#crosswalk-form").evaluate("(form) => form.checkValidity()"), row["review_key"]
        expect(page.locator("#crosswalk-save")).to_be_enabled()
        with page.expect_response(lambda r: urlsplit(r.url).path == "/api/crosswalk-review" and r.request.method == "POST") as post:
            page.locator("#crosswalk-save").click()
        assert post.value.ok and post.value.json()["authenticated"] is False
        submitted = post.value.request.post_data_json
        assert submitted["build_id"] == build and submitted["review_key"] == row["review_key"] and submitted["attest"] is True
        wait_for_review_transition(page, allowed[i+1:])
        if i == 0:
            assert not all(read_download().values())
    expect(page.locator("#crosswalk-form")).to_be_hidden()
    # A second request with the reviewed no-map key cannot silently attest twice.
    duplicate = page.request.post(base + "/api/crosswalk-review" + query, data={
        "build_id": build, "review_key": no_map["review_key"], "attest": True,
        "reviewer": "Fictional CI reviewer", "reason": "Duplicate must refuse.",
    })
    assert duplicate.status == 409
    result = read_download()
    assert all(result.values())
    for rows in result.values():
        assert all(r["build_id"] == build and r["clinical_signoff"] is False for r in rows)
    collection, = (r for r in result["eCRF"] if r["state"] == "documented_no_map")
    assert collection["reason"] == "Fixture collection-only use."
    assert collection["decision_id"] and all(r["decision_id"] != collection["decision_id"] for r in result["SDTM"])
    assert all(len(result[f][0]["rule_source_sha256"]) == 64 for f in ("Edit Checks", "DMP", "Reports"))

    page.locator("#gap-panel > summary").click()
    page.locator("#gap-load").click()
    expect(page.locator("#gap-status")).to_contain_text("SYNTH-LANTERN-WORKBOOK / 1.0")
    expect(page.locator("#gap-output details")).to_have_count(8)
    with page.expect_download() as dl:
        page.locator("#gap-download").click()
    report = json.loads(Path(dl.value.path()).read_bytes())
    assert report["study_id"] == "SYNTH-LANTERN-WORKBOOK" and report["version"] == "1.0"
    assert report["clinical_signoff"] is False and report["importable"] is False
    page.locator("#study-picker").select_option("orbit")
    expect(page.locator("#notice")).to_contain_text("SYNTH-ORBIT")
    expect(page.locator("#gap-download")).to_be_hidden()
    assert page.locator("#gap-download").get_attribute("href") is None
