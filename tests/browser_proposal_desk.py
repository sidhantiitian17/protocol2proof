"""Synthetic Chromium interaction test for the authenticated UI (API contract fixture)."""
from json import loads
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1] / "protocol2proof/shared_web"
PIN = "d" * 64


def main():
    rows = [
        dict(activity_id="A", tier="weak", forms=["EX","EX2"], alternatives=[], selection_required=True, approvable_forms=["EX","EX2"], source_refs=["/study/name"],
             proposal_sha256=PIN, state="pending", revision=0, reason="", can_approve=True),
        dict(activity_id="B", tier="pending", forms=[], alternatives=["FX"], source_refs=["Catalogue scope unresolved"],
             proposal_sha256=PIN, state="pending", revision=0, reason="", can_approve=False),
    ]
    decisions = []
    refuse_export = False
    role = "reviewer"

    def route(r):
        path=urlsplit(r.request.url).path
        def reply(value, status=200):
            r.fulfill(json=value,status=status)
        if path in ("/","/shared.js","/shared.css"):
            file=ROOT/("index.html" if path=="/" else path[1:])
            return r.fulfill(path=str(file))
        if path=="/shared/session":
            return reply(dict(csrf="synthetic"))
        if path=="/shared/me":
            return reply(dict(workspace="fixture",user="fixture-reviewer",role=role,studies=[dict(key="sample:1")]))
        tail=path.rsplit("/",1)[-1]
        if tail=="queue":return reply(dict(rows=[],source_binding=dict(protocol_sha256=PIN)))
        if tail=="history":return reply([])
        if tail=="proposals":return reply(dict(source_sha256=PIN,proposals=rows))
        if tail=="proposal-decision":
            d=loads(r.request.post_data)
            assert set(d)=={"activity_id","proposal_sha256","revision","state","reason","selected_forms"}
            assert d["selected_forms"]==["EX2"]
            assert r.request.headers["x-p2p-csrf"]=="synthetic"
            decisions.append(d)
            found=next(row for row in rows if row["activity_id"]==d["activity_id"])
            found.update(state=d["state"],reason=d["reason"],revision=d["revision"]+1)
            return reply(found)
        if tail=="decision-snapshot": return reply(dict(sha256=PIN,snapshot=dict(decisions=decisions)))
        if tail=="approved-artifacts":
            query=urlsplit(r.request.url).query
            if refuse_export:return reply(dict(detail="Stale"),409)
            if query=="snapshot_sha256="+PIN+"&preview=true":return reply(dict(generation_sha256=PIN))
            assert query.startswith("snapshot_sha256="+PIN+"&generation_sha256="+PIN)
            return reply(dict(forms=[r["selected_forms"] for r in decisions if r["state"]=="approved"]))
        return r.fulfill(status=404)

    with sync_playwright() as p:
        options=dict(headless=True,chromium_sandbox=True)
        if os.getenv("P2P_CHROMIUM_EXECUTABLE"):
            options["executable_path"]=os.environ["P2P_CHROMIUM_EXECUTABLE"]
        browser=p.chromium.launch(**options)
        page=browser.new_page();page.route("**/*",route)

        def sign_in():
            page.goto("https://p2p-synthetic.invalid/")
            page.get_by_label("Account").fill("fixture-reviewer")
            page.get_by_label("Enrollment key").fill("synthetic")
            page.get_by_role("button",name="Open workspace").click()
            expect(page.get_by_label("Activity proposal")).to_be_enabled()

        sign_in()
        export=page.get_by_role("button",name="Generate approved-only export")
        approve=page.get_by_role("button",name="Approve selected proposal")
        expect(export).to_be_disabled()
        page.get_by_label("Activity proposal").select_option("1")
        expect(approve).to_be_disabled()
        expect(page.get_by_text("Catalogue scope unresolved")).to_be_visible()
        page.get_by_label("Activity proposal").select_option("0")
        expect(page.get_by_role("link",name="/study/name")).to_be_visible()
        expect(approve).to_be_disabled()
        page.get_by_label("Forms to approve (select explicitly)").select_option("EX2")
        expect(approve).to_be_enabled()
        page.get_by_label("Proposal review rationale").fill("Checked the cited synthetic source.")
        approve.click()
        expect(page.get_by_text("Decision recorded.")).to_be_visible()
        assert len(decisions)==1 and decisions[0]["activity_id"]=="A"
        export.click()
        expect(page.get_by_role("link",name="Download approved-only export (JSON)")).to_be_visible()
        xlsx=page.get_by_role("link",name="Download approved-only export (XLSX)")
        expect(xlsx).to_have_attribute("href","/shared/sample/1/approved-artifacts?snapshot_sha256="+PIN+"&generation_sha256="+PIN+"&format=xlsx")
        with page.expect_download() as exported:
            page.get_by_role("link",name="Download approved-only export (JSON)").click()
        assert loads(exported.value.path().read_bytes())=={"forms":[["EX2"]]}
        refuse_export=True
        export.click()
        expect(page.get_by_text("Export is stale. Refresh and regenerate.")).to_be_visible()
        expect(page.get_by_role("link",name="Download approved-only export (JSON)")).to_have_count(0)
        expect(xlsx).to_have_count(0)
        role="viewer"
        sign_in()
        expect(approve).to_have_count(0)
        assert len(decisions)==1
        browser.close()
    print("Proposal desk: selected review, Pending refusal, approved-only export, stale refusal and viewer controls PASS")


if __name__ == "__main__":
    main()
