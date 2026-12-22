"""Fictional local-only journey; refuses root/unsafe fallback, requires real Chromium."""
import os
from playwright.sync_api import expect,sync_playwright
from browser_smoke import synthetic_origin


def run_journey(page,base):
    page.goto(base.rstrip("/")+"/evidence")
    expect(page.locator("#notice")).to_contain_text("Showing")
    page.locator("#engineering-desk summary").click()
    expect(page.locator("#engineering-deliveries")).to_be_hidden()
    for name,label in [("clinical-data-manager","Clinical Data Manager"),("clinical-medical-experts","Clinical & Medical Experts"),
                       ("central-monitor","Central Monitor"),("statistician","Statistician"),("trial-leads","Trial Leads")]:
        page.select_option("#engineering-persona",name)
        page.locator("#engineering-tasks").click()
        expect(page.locator("#engineering-output h3").first).to_have_text(label)
    page.locator("#engineering-question").fill("What is collected at Intake?")
    page.locator("#engineering-ask").click()
    expect(page.locator("#engineering-output")).to_contain_text("Answer: supported")
    page.locator("#engineering-lineage").click()
    graph=page.get_by_role("region",name="Evidence graph explorer")
    expect(graph).to_be_visible()
    graph.locator(".lineage-columns > div").first.locator("li button").first.click()
    expect(graph).to_contain_text("Selected source_coordinate")
    graph.get_by_role("button",name="Previous selection").click()
    expect(graph).to_contain_text("Selected obligation")
    page.locator("#engineering-file").set_input_files({"name":"mock.txt","mimeType":"text/plain",
                                                     "buffer":b"Study ID: SYNTH-ASH\n\nVersion: 1.0\n\nThe site must record demo score at Intake."})
    page.locator("#engineering-read").click()
    expect(page.locator("#engineering-output")).to_contain_text("candidate: 1")
    author=page.get_by_role("region",name="Build one pending obligation")
    author.get_by_label("Source unit containing study ID").select_option("0")
    author.get_by_label("Exact study ID").fill("SYNTH-ASH")
    author.get_by_label("Source unit containing version").select_option("1")
    author.get_by_label("Exact version").fill("1.0")
    author.get_by_label("One instruction containing").select_option("2")
    author.get_by_label("Exact activity phrase").fill("record demo score")
    author.get_by_label("Exact concept phrase").fill("demo score")
    author.get_by_label("Exact visit label").fill("Intake")
    author.get_by_role("button",name="Preview cited draft").click()
    expect(page.locator("#engineering-output")).to_contain_text("Pending obligations: 1")
    page.select_option("#study-picker","lantern-workbook")
    expect(page.locator("#engineering-dmp")).to_be_enabled()
    delivery=page.locator("#engineering-deliveries");expect(delivery).to_be_visible()
    for kind in ("sponsor","define"):
        with page.expect_download() as event:
            delivery.locator(f'a[href$="/{kind}"]').click()
        assert event.value.suggested_filename==f"synthetic-{kind}-demo.zip"
    expect(page.locator("#engineering-output")).to_be_empty()
    page.locator("#engineering-dmp").click()
    expect(page.locator("#engineering-output")).to_contain_text("not_evaluable")
    expect(page.locator("#engineering-output li")).to_have_count(5)


if __name__=="__main__":
    with synthetic_origin() as base,sync_playwright() as playwright:
        kwargs={"chromium_sandbox":True}
        if os.environ.get("P2P_TEST_CHROMIUM"): kwargs["executable_path"]=os.environ["P2P_TEST_CHROMIUM"]
        browser=playwright.chromium.launch(**kwargs)
        try:
            page=browser.new_page()
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
            run_journey(page,base)
        finally: browser.close()
    print("Local engineering browser journey: PASS")
