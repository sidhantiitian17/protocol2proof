"""Public HTTP contract and backend boundaries use invented records only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof import demo
import json


class StudyRoutes(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(create_app())
        self.addCleanup(self.client.close)
    def test_workbench_module_served_as_script(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/"workbench.js").write_text("export const ready=true")
            with TestClient(create_app(web_dir=root)) as client:
                self.assertEqual("export const ready=true",client.get("/workbench.js").text)

    def test_study_catalog_baseline_amendment_crossstudy_and_bad_key(self):
        data=self.client.get("/api/studies").json()
        self.assertEqual({"lantern","orbit","lantern-workbook"},{s["id"] for s in data["studies"]})
        s=self.client.get("/api/study",params={"study":"lantern","version":"2"}).json()
        self.assertEqual("2.0",s["study"]["version"])
        self.assertTrue(s["comparison"]["modified"])
        self.assertEqual("not_provided",s["reconciliation"]["status"])
        self.assertNotIn("library",s)
        self.assertEqual(404,self.client.get("/api/study?study=unknown").status_code)
        c=self.client.get("/api/compare?study=lantern&version=1&other_study=orbit&other_version=1").json()
        self.assertTrue(c["cross_study"]["shared"])
    def test_grounded_lookup_and_cited_exact_pointer_only(self):
        r=self.client.get("/api/question",params={"q":"twilight panel"}).json()
        self.assertEqual("supported",r["status"])
        self.assertTrue(r["rows"] and r["evidence"])
        self.assertEqual("unsupported",self.client.get("/api/question?q=xyzzy").json()["status"])
        ev=self.client.get("/api/source",params={"pointer":r["evidence"][0]}).json()
        self.assertEqual(r["evidence"][0], ev["pointer"])
        self.assertIn("value",ev)
        self.assertEqual(404,self.client.get("/api/source?pointer=/study").status_code)


class PrivateKit(unittest.TestCase):
    def test_only_selected_protocol_pair_and_sponsor_library_reader_are_used(self):
        from protocol2proof.service import StudyCatalog
        with tempfile.TemporaryDirectory() as td:
            z=Path(td)/"fixture.zip"
            prefix="Protocols/Protocols/NEST3.0_Digital_Protocols/"
            fname=prefix+"DEMO-123_USDM_v4_Protocol_V1.0.json"
            docname=prefix+"DEMO-123_Protocol_V1.0_ICH-M11.docx"
            doc=b"fake DOCX for injected reader"
            with ZipFile(z,"w") as f:
                f.writestr(fname,json.dumps(demo.protocol(study_id="DEMO-123")))
                f.writestr(docname,doc)
                f.writestr("Organiser Only/forbidden.xlsx",b"never open")
                f.writestr("elsewhere/DEMO-999_USDM_v4_Protocol_V1.0.json",b"not exposed")
            opened=[]; original=ZipFile.open
            def audited(self, member, *args, **kw):
                name=getattr(member,"filename",member); opened.append(name)
                if name not in {fname,docname}: raise AssertionError("unexpected member read")
                return original(self,member,*args,**kw)
            with patch.object(ZipFile,"open",audited):
                catalog=StudyCatalog(z,library_reader=lambda _:demo.library(),
                    reconciler=lambda raw,ledger:{"size":len(raw),"id":ledger["study_id"]})
                self.assertEqual(["1.0"],next(x for x in catalog.list()["studies"] if x["id"]=="DEMO-123")["versions"])
                result=catalog.view("DEMO-123","1.0")
                self.assertEqual({"size":len(doc),"id":"DEMO-123"},result["reconciliation"])
                self.assertEqual({fname,docname}, set(opened))
                with self.assertRaises(KeyError):
                    catalog.view("DEMO-999","1.0")


class ReviewRoutes(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(create_app())
        self.addCleanup(self.client.close)
    def test_no_cache_private_api_and_no_cross_origin_or_non_json_decisions(self):
        self.assertEqual("no-store",self.client.get("/api/study").headers.get("cache-control"))
        self.assertEqual(403,self.client.post("/api/decision",json={},headers={"origin":"http://other.test"}).status_code)
        self.assertEqual(415,self.client.post("/api/decision",data={"form":"post"}).status_code)
        self.assertEqual(413,self.client.post("/api/decision",json={"comment":"a"*20000}).status_code)
        self.assertEqual(400,self.client.get("/api/studies",headers={"host":"external.test"}).status_code)
    def test_real_xlsx_review_and_stale_retry_on_one_selected_build(self):
        from importlib.util import find_spec
        missing=[x for x in ("workflow","export") if not find_spec("protocol2proof."+x)]
        if missing: self.skipTest("requires sibling branches: "+",".join(missing))
        from io import BytesIO
        from openpyxl import load_workbook
        from protocol2proof.export import SHEETS
        res=self.client.get("/api/export?study=orbit&version=1")
        self.assertEqual(200,res.status_code)
        with BytesIO(res.content) as raw:
            book=load_workbook(raw,read_only=True)
            try: self.assertTrue(set(SHEETS.values())<=set(book.sheetnames))
            finally: book.close()
        q=self.client.get("/api/queue?study=lantern&version=1").json()
        item=next(r for r in q["rows"] if not r["blockers"])
        decision={k:item[k] for k in ("family","row_id","expected_token")}
        decision.update(build_id=q["build_id"],reviewer="Demo reviewer",reason="Matches source",decision="accept")
        self.assertEqual(200,self.client.post("/api/decision",json=decision).status_code)
        self.assertEqual(409,self.client.post("/api/decision",json=decision).status_code)
        self.assertEqual(409,self.client.post("/api/decision?study=orbit&version=1",json=decision).status_code)
        self.assertEqual(1,len(self.client.get("/api/history").json()["history"]))
        carry=self.client.post("/api/amend?study=lantern&version=1&other_version=2",json={"confirm":True})
        self.assertEqual(200,carry.status_code)
        self.assertEqual(1,len(carry.json()["preserved"])+len(carry.json()["stale"]))

class DraftEvidenceBoundary(unittest.TestCase):
    def test_production_verifier_receives_original_library_not_a_projected_subset(self):
        from protocol2proof.service import compile_study
        src, catalog = demo.protocol(), demo.library()
        seen = []
        def require_original(ledger, artifacts, library=None):
            seen.append(library is catalog)
            return {"ok":bool(seen[-1]),"issues":[],"counts":{},"draft_only":True}
        with patch("protocol2proof.review.verify", require_original):
            result=compile_study(src,catalog)
        self.assertEqual([True],seen)
        self.assertTrue(result["verification"]["ok"])

    def test_structural_success_is_not_missing_docx_or_design_approval(self):
        with TestClient(create_app()) as client:
            result=client.get("/api/study").json()
        report=result["readiness"]
        self.assertEqual("draft_review_required",report["status"])
        self.assertEqual("not_provided",report["m11"])
        self.assertIn("M11_NOT_PROVIDED",report["blockers"])
        self.assertIn("UNRESOLVED_DRAFT_ROWS",report["blockers"])
        self.assertGreater(report["unresolved_rows"],0)
        self.assertEqual(bool(result["verification"]["ok"]),report["structural_ok"])

    def test_wrong_vendor_output_fails_actual_catalog_verifier(self):
        from protocol2proof.service import compile_study
        from protocol2proof.downstream import build_downstream
        def wrong_vendor_code(*args):
            result=build_downstream(*args)
            mapped=next(r for r in result["dta"] if r["vendor_code"] is not None)
            mapped["vendor_code"]="UNSUPPORTED-SYNTHETIC-MAPPING"
            return result
        with patch("protocol2proof.downstream.build_downstream",wrong_vendor_code):
            result=compile_study(demo.protocol(),demo.library())
        self.assertFalse(result["verification"]["ok"])
        self.assertIn("CATALOG_PROJECTION_MISMATCH",{i["code"] for i in result["verification"]["issues"]})
        self.assertIn("STRUCTURAL_OR_EVIDENCE_ISSUES",result["readiness"]["blockers"])
