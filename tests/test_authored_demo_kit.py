from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from protocol2proof.api import create_app
from protocol2proof.demo_kit import OTHER, STUDY, write
from protocol2proof.service import StudyCatalog


class AuthoredDemoKit(unittest.TestCase):
    def test_factory_is_deterministic_and_only_authored_sources(self):
        with TemporaryDirectory() as tmp:
            p=write(Path(tmp)/"a.zip")
            q=write(Path(tmp)/"b.zip")
            self.assertEqual(p.read_bytes(),q.read_bytes())
            with ZipFile(p) as z:
                names=z.namelist()
                self.assertEqual(sum(n.endswith(".json") for n in names),3)
                self.assertEqual(sum(n.endswith(".xlsx") for n in names),7)
                self.assertFalse(any("collation" in n.lower() or "organis" in n.lower() for n in names))

    def test_real_draft_workbook_and_pending_gate(self):
        with TemporaryDirectory() as tmp:
            catalog=StudyCatalog(write(Path(tmp)/"authored.zip"))
            client=TestClient(create_app(catalog=catalog))
            for study,version in ((STUDY,"1.0"),(STUDY,"2.0"),(OTHER,"1.0")):
                params={"study":study,"version":version}
                draft=client.get("/api/study-draft",params=params)
                self.assertEqual(draft.status_code,200,draft.text)
                self.assertIn("Fields",draft.json()["tables"])
                self.assertFalse(draft.json()["clinical_signoff"])
                book=client.get("/api/study-draft.xlsx",params=params|{"scope":"draft"})
                self.assertEqual(book.status_code,200)
                result=load_workbook(BytesIO(book.content),read_only=True)
                try:
                    self.assertGreater(result["Forms"].max_row,1)
                    self.assertIn("Fields",result.sheetnames)
                finally:result.close()
                self.assertEqual(client.get("/api/study-draft.xlsx",params=params|{"scope":"reviewed"}).status_code,409)
            changes=client.get("/api/study-draft/changes",params={"study":STUDY,"version":"2.0","since":"1.0"})
            self.assertEqual(changes.status_code,200,changes.text)
            self.assertIn("Return visit",changes.text)

    def test_read_only_demo_paths_compare_trace_and_preview(self):
        with TemporaryDirectory() as tmp:
            catalog=StudyCatalog(write(Path(tmp)/"authored.zip"))
            client=TestClient(create_app(catalog=catalog))
            params={"study":STUDY,"version":"1.0"}
            line=client.get("/api/study-draft/lineage",params=params|{"activity_id":"PULSE"})
            self.assertEqual(line.status_code,200,line.text)
            self.assertIn("DEMO.PULSE",line.text)
            cards=client.get("/api/study-draft/compare",params=params|{"other":OTHER,"other_version":"1.0"})
            self.assertEqual(cards.status_code,200,cards.text)
            route="/api/study-draft/what-if"
            opts=client.get(route,params=params).json()
            original=json.dumps(catalog._inputs(STUDY,"1.0")[0],sort_keys=True)
            plans=client.post(route,params=params,json={
                "source_sha256":opts["source_sha256"],"basis_sha256":opts["basis_sha256"],
                "edit":{"kind":"visit","id":"RETURN","day":17,"before":1,"after":2}})
            self.assertEqual(plans.status_code,200,plans.text)
            self.assertFalse(plans.json()["can_export"])
            self.assertEqual(plans.json()["decisions_carried"],0)
            self.assertEqual(json.dumps(catalog._inputs(STUDY,"1.0")[0],sort_keys=True),original)
