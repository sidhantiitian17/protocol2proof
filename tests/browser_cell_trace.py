"""Read-only, source-bound trace navigation and export. Uses existing synthetic server."""
import json
from pathlib import Path
from playwright.sync_api import expect

def exercise_cell_trace(page,base):
    expect(page.locator("#notice")).to_contain_text("SYNTH-ORBIT")
    page.get_by_role("link",name="Open the study evidence ladder").click()
    page.get_by_role("link",name="Inspect the cell decision trace").click()
    expect(page.get_by_role("heading",name="Cell decision trace")).to_be_visible()
    expect(page.get_by_text("ORBIT.QS",exact=True).first).to_be_visible()
    expect(page.get_by_text("Emitted for review",exact=True).first).to_be_visible()
    expect(page.locator("dt").filter(has_text="Unlinked reference cells")).to_contain_text("Not measured")
    expect(page.locator("form")).to_have_count(0)
    with page.expect_download() as download:
        page.get_by_role("link",name="Download cell trace (JSON)").click()
    result=json.loads(Path(download.value.path()).read_text())
    assert result["study_id"]=="SYNTH-ORBIT" and result["clinical_signoff"] is False
    assert result["counts"]["unlinked_reference_cells"] is None
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
