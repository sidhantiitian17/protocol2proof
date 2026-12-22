"""A source-only desk must never imply the availability of external labels."""
import unittest
from copy import deepcopy
from fastapi.testclient import TestClient

from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog


class Ladder(unittest.TestCase):
    def setUp(self):
        self.catalog = StudyCatalog()
        self.client = TestClient(create_app(catalog=self.catalog))
        self.view = self.catalog.view("lantern", "1")
        self.pin = self.view["source_binding"]["protocol_sha256"]
        self.params = {"study": "lantern", "version": "1", "protocol_sha256": self.pin}

    def test_current_report_resolves_source_counts_and_binds_evidence(self):
        response = self.client.get("/api/evidence-ladder", params=self.params)
        self.assertEqual(response.status_code, 200)
        r = response.json()
        self.assertEqual(r["source_sha256"], self.pin)
        self.assertEqual(r["study_id"], self.view["study"]["study_id"])
        self.assertEqual(r["metrics"]["obligation_count"], len(self.view["study"]["obligations"]))
        self.assertEqual(r["metrics"]["strict_draft_rows"], len(self.view["artifacts"]["collation"]))
        self.assertEqual(r["rungs"][0]["matched_families"], 8)
        self.assertEqual(r["rungs"][0]["total_families"], 8)
        self.assertFalse(r["clinical_signoff"])
        self.assertIsNone(r["metrics"]["justified_abstentions"])
        for row in r["rungs"][1:]:
            self.assertNotEqual(row["status"], "verified")
        self.assertEqual(r["metrics"]["independently_reviewed_available"], 0)
        self.assertIsNone(r["metrics"]["clinical_accuracy"])
        for k in ("source_sha256", "artifact_sha256", "library_sha256", "record_sha256"):
            self.assertRegex(r[k], r"^[a-f0-9]{64}$")
        self.assertEqual(self.client.get("/api/evidence-ladder",params=self.params).json(),r)

    def test_report_has_replayable_environment_and_source_manifest(self):
        r=self.client.get("/api/evidence-ladder",params=self.params).json()
        run=r["run"]
        self.assertRegex(run["package_py_sha256"],r"^[0-9a-f]{64}$")
        self.assertEqual(run["source_basis"],"canonical_synthetic_json")
        self.assertTrue(run["python_version"] and run["openpyxl_version"])
        self.assertFalse(run["independent_reproduction"])
        self.assertEqual(run["study_alias"],"lantern")
        self.assertEqual(run["version_alias"],"1")

    def test_stale_and_missing_protocol_pins_do_not_render(self):
        for params in ({**self.params,"protocol_sha256":"0"*64}, {**self.params,"protocol_sha256":"abc"},
                       {"study":"lantern","version":"1"}):
            self.assertIn(self.client.get("/api/evidence-ladder",params=params).status_code,(400,409,422))

    def test_tampered_workbook_does_not_pass_roundtrip(self):
        from protocol2proof.evidence_ladder import check_projection
        from protocol2proof.export import build_workbook
        changed = deepcopy(self.view)
        changed["artifacts"]["ecrf"][0]["id"] += "-different"
        with self.assertRaisesRegex(ValueError,"projection"):
            check_projection(self.view,build_workbook(changed))

    def test_printable_page_separates_claims_and_local_pins(self):
        response = self.client.get("/api/evidence-ladder/report",params=self.params)
        self.assertEqual(response.status_code,200)
        for word in ("Evidence ladder","Strict draft","Review candidates","Standards silver","Organizer blind",
                     "not clinical","No linked score",self.pin):
            self.assertIn(word,response.text)
