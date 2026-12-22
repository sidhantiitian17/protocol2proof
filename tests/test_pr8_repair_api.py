"""Synthetic local workbench integration; no clinical labels and no network."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.study_drafts import draft_content_digest
from test_study_drafts import STUDY, write_kit


class PreviewRoutes(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "kit.zip"
        write_kit(self.path)
        self.client = TestClient(create_app(catalog=StudyCatalog(self.path)))
        self.q = {"study": STUDY, "version": "1.0"}

    def test_source_only_comparison_rejects_same_study_and_unavailable(self):
        path = "/api/study-draft/compare"
        self.assertEqual(self.client.get(path, params={**self.q, "other": STUDY, "other_version":"2.0"}).status_code, 400)
        self.assertEqual(self.client.get(path, params={**self.q, "other": "not-a-study", "other_version":"1"}).status_code, 404)

    def test_lineage_scope_cannot_implicitly_expand_to_all_or_assert_clinical_signoff(self):
        path = "/api/study-draft/lineage"
        got = self.client.get(path, params={**self.q, "activity_id":"ACT-01"})
        self.assertEqual(got.status_code, 200, got.text)
        self.assertEqual(got.json()["scope"], "draft")
        self.assertFalse(got.json()["clinical_signoff"])
        for extra in ({"activity_id":"ACT-01","scope":"unknown"}, {"activity_id":"not-an-activity"}):
            self.assertIn(self.client.get(path, params={**self.q, **extra}).status_code, (400,404))
        self.assertEqual(self.client.get(path, params=self.q).status_code, 422)

    def test_receipt_binds_nonempty_lineage_record_sheet(self):
        r = self.client.get("/api/study-draft.xlsx", params=self.q)
        self.assertEqual(r.status_code,200,r.text[:200])
        wb=load_workbook(BytesIO(r.content))
        self.assertIn("Lineage_Records",wb.sheetnames)
        self.assertGreater(wb["Lineage_Records"].max_row,1)
        receipt=dict(wb["README"].values)["Content SHA-256"]
        self.assertEqual(receipt,draft_content_digest(wb))
        wb["Lineage_Records"]["A2"]="Changed"
        self.assertNotEqual(receipt,draft_content_digest(wb))

    def test_transient_preview_recompiles_without_mutating_source_or_accepting_writes(self):
        p="/api/study-draft/what-if"
        opts=self.client.get(p,params=self.q)
        self.assertEqual(opts.status_code,200,opts.text)
        original=self.client.get("/api/study-draft/values",params=self.q).json()
        manifest=self.client.get("/api/studies").json()
        request={"source_sha256":opts.json()["source_sha256"],"basis_sha256":opts.json()["basis_sha256"],"edit":{"kind":"participants","count":73}}
        got=self.client.post(p,params=self.q,json=request)
        self.assertEqual(got.status_code,200,got.text)
        v=got.json()
        self.assertNotIn("document",v)
        self.assertTrue(v["hypothetical"])
        self.assertFalse(v["clinical_signoff"])
        self.assertEqual(v["decisions_carried"],0)
        self.assertIn("SDTM_TS",{r["output"] for r in v["output_changes"]})
        self.assertEqual(self.client.post(p,params=self.q,json={**request,"source_sha256":"0"*64}).status_code,409)
        self.assertEqual(self.client.post(p,params=self.q,json={**request,"carry_approvals":True}).status_code,400)
        fresh=TestClient(create_app(catalog=StudyCatalog(self.path)))
        self.assertEqual(fresh.get("/api/study-draft",params={"study":STUDY,"version":v["preview_sha256"]}).status_code,404)
        self.assertEqual(self.client.get("/api/studies").json(),manifest)
        self.assertEqual(self.client.get("/api/study-draft/values",params=self.q).json(),original)

    def test_cross_study_comparison_runs_with_two_source_catalogue_versions(self):
        from zipfile import ZipFile
        from test_study_drafts import protocol, PREFIX
        import json
        other="SYNTH-221"
        with ZipFile(self.path,"a") as z:
            raw=json.dumps(protocol()).replace(STUDY,other)
            z.writestr(f"{PREFIX}{other}_USDM_v4_Protocol_V1.0.json",raw)
        c=TestClient(create_app(catalog=StudyCatalog(self.path)))
        q={**self.q,"other":other,"other_version":"1.0"}
        before=c.get("/api/study-draft/compare",params=q)
        self.assertEqual(before.status_code,200,before.text)
        values=before.json()
        self.assertEqual(values["decisions_used"],0)
        self.assertTrue(next(p for p in values["parts"] if p["part"]=="Library forms")["shared"])
        self.assertFalse(next(p for p in values["parts"] if p["part"]=="New forms")["shared"])
        item=next(i for i in c.get("/api/study-draft",params=self.q).json()["items"] if i["key"]=="ACT-01")
        resp=c.post("/api/study-draft/decisions",params=self.q,json={"reviewer":"Local", "reason":"Synthetic test override", "items":[{"key":item["key"], "dep_hash":item["dep_hash"], "action":"reject"}]})
        self.assertEqual(resp.status_code,200,resp.text)
        self.assertEqual(c.get("/api/study-draft/compare",params=q).json(),values)

    def test_unchanged_protocol_changed_catalogue_cannot_replay_old_preview_basis(self):
        from test_study_drafts import library
        options="/api/study-draft/what-if"
        old=self.client.get(options,params=self.q).json()
        books=library()
        formbook=load_workbook(BytesIO(books["eCRF_Specification"]))
        formbook["Fields"]["D2"]="Different short question"
        binary=BytesIO();formbook.save(binary);books["eCRF_Specification"]=binary.getvalue()
        alternate=self.path.parent/"other.zip";write_kit(alternate,books)
        c=TestClient(create_app(catalog=StudyCatalog(alternate)))
        new=c.get(options,params=self.q).json()
        self.assertEqual(old["source_sha256"], new["source_sha256"])
        self.assertNotEqual(old["basis_sha256"],new["basis_sha256"])
        req={"source_sha256":old["source_sha256"],"basis_sha256":old["basis_sha256"],"edit":{"kind":"participants","count":73}}
        self.assertEqual(c.post(options,params=self.q,json=req).status_code,409)
        original=self.client.post(options,params=self.q,json=req).json()["preview_sha256"]
        req["basis_sha256"]=new["basis_sha256"]
        current=c.post(options,params=self.q,json=req)
        self.assertEqual(current.status_code,200,current.text)
        self.assertNotEqual(original,current.json()["preview_sha256"])
