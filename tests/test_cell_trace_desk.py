import json
import unittest
from copy import deepcopy
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog

class TraceDesk(unittest.TestCase):
    def setUp(self):
        cat=StudyCatalog()
        self.client=TestClient(create_app(catalog=cat))
        src=cat.view("lantern","1")["source_binding"]["protocol_sha256"]
        self.params=dict(study="lantern",version="1",protocol_sha256=src)
    def test_bound_current_version_download_and_print_status(self):
        base=self.client.get("/api/evidence-ladder",params=self.params).json()
        params={**self.params,"build_id":base["record_sha256"]}
        res=self.client.get("/api/cell-trace",params=params)
        self.assertEqual(res.status_code,200)
        r=res.json()
        self.assertEqual(r["build_sha256"],base["record_sha256"])
        self.assertIsNone(r["counts"]["reference_universe"])
        self.assertIsNone(r["counts"]["unlinked_reference_cells"])
        self.assertIsNone(r["counts"]["independently_adjudicated_insufficient"])
        self.assertIs(r["clinical_signoff"],False)
        page=self.client.get("/api/cell-trace/report",params=params)
        self.assertEqual(page.status_code,200)
        self.assertIn("Not measured",page.text)
        self.assertIn("Download cell trace",page.text)
        self.assertIn("cache-control",res.headers)
        self.assertIn("/api/cell-trace/report?",self.client.get("/api/evidence-ladder/report",params=self.params).text)
        self.assertEqual(self.client.post("/api/cell-trace",params=params).status_code,405)
    def test_reject_unpinned_stale_and_wrong_study(self):
        for p in [self.params,{**self.params,"build_id":"a"*64},
                  {**self.params,"build_id":"a"*64,"study":"orbit"}]:
            self.assertIn(self.client.get("/api/cell-trace/report",params=p).status_code,(400,409,422))
    def test_count_one_rejected_cell_per_distinct_axis_not_per_witness_and_no_narratives(self):
        from protocol2proof.cell_trace_desk import project
        b={"study_id":"X","version":"1","source_sha256":"a"*64,"record_sha256":"b"*64,
           "metrics":{"strict_draft_rows":4,"candidate_cells":1}}
        w={"reason_code":"LOG_USAGE_NOT_EVIDENCED","source_evidence":["/visits/0"],"catalogue_evidence":["catalog.json#/f/0"],
           "condition":"PRIVATE CONDITION TEXT"}
        rows=[dict(form_oid="F",encounter_id="LOGS",clinical_signoff=False,witnesses=[w,w])]
        trace=dict(schema="candidate-decision-trace/1",study_id="X",version="1",rows=rows,clinical_signoff=False,review_only=True)
        matrix=dict(study_id="X",version="1",rows=[dict(form_oid="F",encounter_id="V")],clinical_signoff=False,review_only=True)
        out=project(b,matrix,trace)
        self.assertEqual(out["counts"]["considered_not_emitted_cells"],1)
        self.assertEqual(out["counts"]["emitted_review_cells"],1)
        self.assertEqual(out["counts"]["strict_draft_rows"],4)
        self.assertNotIn("PRIVATE CONDITION",json.dumps(out));self.assertIn("/visits/0",json.dumps(out))
        self.assertIn("catalog.json#/f/0",json.dumps(out))
        for mutate in ("same_cell","missing_evidence","duplicate","different_version"):
            wrong=deepcopy(trace)
            if mutate=="same_cell": wrong["rows"][0]["encounter_id"]="V"
            if mutate=="missing_evidence":wrong["rows"][0]["witnesses"][0]["catalogue_evidence"]=[]
            if mutate=="duplicate":wrong["rows"].append(deepcopy(wrong["rows"][0]))
            if mutate=="different_version":wrong["version"]="2"
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):project(b,matrix,wrong)
