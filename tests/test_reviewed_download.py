from io import BytesIO
from openpyxl import load_workbook
import unittest
import test_shared_workbench as shared_suite


def test_download_pin_binds_both_formats_and_new_technical_review():
    fixture=shared_suite.WorkspaceReview()
    try:
        fixture.setUp()
        client,headers=fixture.login()
        base="/shared/lantern/1"
        snapshot=client.get(base+"/decision-snapshot").json()["sha256"]
        url=base+"/approved-artifacts"
        unpinned={"snapshot_sha256":snapshot}
        assert client.get(url,params=unpinned).status_code==422
        preview=client.get(url,params=dict(unpinned,preview="true"))
        assert preview.status_code==200,preview.text
        assert "content-disposition" not in preview.headers
        gen=preview.json()["generation_sha256"]
        params=dict(unpinned,generation_sha256=gen)
        response=client.get(url,params=params)
        assert response.status_code==200
        assert response.json()==preview.json()
        book=client.get(url,params=dict(params,format="xlsx"))
        assert book.status_code==200 and book.headers["x-generation-sha256"]==gen
        workbook=load_workbook(BytesIO(book.content),read_only=True)
        assert len(workbook.sheetnames)==(12 if 'reviewed_links' in response.json() else 10)
        metadata={k:v for k,v in list(workbook["Metadata"].values)[1:]}
        assert metadata["generation_sha256"]==gen
        assert fixture.client().get(url,params=params).status_code==401
        response=client.post(base+"/decision",json=fixture.mint_decision(client),headers=headers)
        assert response.status_code==200,response.text
        for fmt in ("json","xlsx"):
            assert client.get(url,params=dict(params,format=fmt)).status_code==409
        assert client.get(base+"/decision-snapshot").json()["sha256"]==snapshot
    finally:
        fixture.doCleanups()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([unittest.FunctionTestCase(t) for t in (test_download_pin_binds_both_formats_and_new_technical_review,test_reviewed_links_appear_as_literal_cells,test_xlsx_is_byte_stable_across_distinct_core_clocks)])


def test_reviewed_links_appear_as_literal_cells():
    from protocol2proof.export import SHEETS
    from protocol2proof.proposal_service import _approved_xlsx
    report=dict(artifacts={k:[] for k in SHEETS}, unresolved=[],generation_sha256="sample",
                reviewed_links={"crf_rows":[{"id":"=literal"}],"schedule_rows":[{"id":"x"}]})
    book=load_workbook(BytesIO(_approved_xlsx(report)))
    assert book["Reviewed CRF"]["A2"].value=="=literal" and book["Reviewed CRF"]["A2"].data_type=="s"
    assert book["Schedule Candidates"]["A2"].value=="x"


def test_xlsx_is_byte_stable_across_distinct_core_clocks():
    from datetime import datetime
    from unittest.mock import patch
    from zipfile import ZipFile
    from xml.etree.ElementTree import fromstring
    from protocol2proof.export import SHEETS
    from protocol2proof.proposal_service import _approved_xlsx
    class Clock(datetime):
        now_year=2020

        @classmethod
        def now(cls,tz=None):
            return cls(cls.now_year,1,2,tzinfo=tz)

    report=dict(artifacts={k:[] for k in SHEETS},unresolved=[],generation_sha256="sample")
    with patch("openpyxl.writer.excel.datetime.datetime",Clock):
        x=_approved_xlsx(report)
        Clock.now_year=2030
        y=_approved_xlsx(report)
    assert x==y
    with ZipFile(BytesIO(x)) as z:
        assert z.namelist()==sorted(z.namelist())
        assert len({m.date_time for m in z.infolist()})==1
        core=fromstring(z.read("docProps/core.xml"))
        stamps=[el.text for el in core if el.tag in {f"{{http://purl.org/dc/terms/}}{k}" for k in ("created","modified")}]
        assert stamps==["2000-01-01T00:00:00Z"]*2
    report["artifacts"]["ecrf"].append(dict(id="changed evidence"))
    changed=_approved_xlsx(report)
    assert x!=changed
    book=load_workbook(BytesIO(changed))
    assert book["eCRF"]["A2"].value=="changed evidence"
