"""Synthetic Word intake and Excel local edit through the actual CLI, optionally via Chromium."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from urllib.parse import urlencode,urlsplit
from openpyxl import load_workbook
from studio_launch_smoke import service
from test_v024_document import word,tables
from test_study_drafts import write_kit

XLSX="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
def edited(raw):
    book=load_workbook(BytesIO(raw)); ws=book["Local values"]
    row=next(row for row in ws.iter_rows(min_row=3) if row[0].value.endswith("|Vendor name"))
    row[4].value="Fictional local vendor";f=BytesIO();book.save(f);book.close()
    return f.getvalue(),row[0].value

def check(url,raw,browser):
    def http(route,data=None,mime=None):
        r=Request(url+route,data=data,headers={"Content-Type":mime} if mime else {})
        with urlopen(r,timeout=30) as resp:return resp.read()
    def j(route,payload):return json.loads(http(route,json.dumps(payload).encode(),"application/json"))
    def blocked(q):
        try:http("/api/study-draft.xlsx"+q+"&scope=reviewed")
        except HTTPError as e:assert e.code==409
        else:raise AssertionError("Unexpected reviewed release")
    p="/api/study-draft/"
    scope=json.loads(http("/api/studies"));study=scope["studio_default"]
    q="?"+urlencode(dict(study=study,version="1.0")); docq="?study=DOC-901&version=1.0"
    if browser:
        from playwright.sync_api import sync_playwright,expect
        with sync_playwright() as pw:
            b=pw.chromium.launch(chromium_sandbox=True)
            try:
                page=b.new_page()
                page.route("**/*",lambda r:r.continue_() if urlsplit(r.request.url).netloc==urlsplit(url).netloc else r.abort())
                page.goto(url+"/workspace");expect(page.locator("#draft-body")).to_be_visible()
                page.locator("#version").select_option("1.0")
                page.get_by_text("Review spreadsheet edits",exact=True).click()
                with page.expect_download() as dl:page.locator("#intake-template").click()
                content,key=edited(Path(dl.value.path()).read_bytes())
                page.locator("#intake-sheet").set_input_files(dict(name="synthetic.xlsx",mimeType=XLSX,buffer=content))
                page.locator("#intake-inspect").click();choice=page.locator("#intake-rows input")
                expect(choice).to_have_count(1);expect(choice).not_to_be_checked()
                expect(page.locator("#intake-save")).to_be_disabled()
                choice.check();page.locator("#intake-name").fill("Local fixture");page.locator("#intake-save").click()
                expect(page.locator("#intake-sheet-note")).to_contain_text("1 selected edits saved locally")
                page.get_by_text("Preview an M11 document",exact=True).click()
                page.locator("#intake-doc").set_input_files(dict(name="synthetic.docx",mimeType="application/octet-stream",buffer=raw))
                page.locator("#intake-stage").click()
                expect(page.locator("#intake-status")).to_contain_text(sha256(raw).hexdigest())
                expect(page.locator("#intake-confirm")).to_be_disabled();page.locator("#intake-agree").check()
                page.locator("#intake-confirm").click();expect(page.locator("#study-picker")).to_have_value("DOC-901")
                expect(page.locator("#version")).to_have_value("1.0")
            finally:b.close()
    else:
        content,key=edited(http(p+"value-sheet.xlsx"+q))
        s=json.loads(http(p+"value-sheet/preview"+q,content,XLSX))
        assert [r["key"] for r in s["rows"]]==[key]
        a=j(p+"value-sheet/save"+q,dict(stage=s["stage"],selected=[key],reviewer="Local fixture",confirm_local=True))
        assert a["recorded"]==1 and not a["clinical_signoff"]
        s=json.loads(http(p+"document/preview",raw,"application/octet-stream"))
        assert s["study"]=="DOC-901" and s["version"]=="1.0" and s["source_sha256"]==sha256(raw).hexdigest()
        j(p+"document/confirm",{**{k:s[k] for k in ("study","version","preview_id","source_sha256")},"confirm":True})
    actual=json.loads(http(p+"values"+q))
    assert next(r for r in actual["values"] if r["key"]==key)["value"]=="Fictional local vendor"
    d=json.loads(http("/api/study-draft"+docq))
    assert d["confirmed_document_sha256"]==sha256(raw).hexdigest() and not d["clinical_signoff"]
    blocked(q);blocked(docq)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--browser",action="store_true");a=parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp);kit=folder/"synthetic.zip";write_kit(kit)
        with service(folder,kit) as url:check(url,word(tables()),a.browser)
    print("Local Studio DOCX receipt and selected XLSX edit passed; browser", "passed" if a.browser else "not run")
