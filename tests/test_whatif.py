"""A hypothetical timing is not a source observation or a saved approval."""
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app

class WhatIf(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(create_app())
        self.addCleanup(self.client.close)
        self.body={"encounter_id":"follow","window_before":2,"window_after":5}
    def test_preview_rebuilds_affected_and_unaffected_without_touching_source_or_decisions(self):
        before=self.client.get("/api/study").json()
        queue=self.client.get("/api/queue").json()
        row=next(r for r in queue["rows"] if r["family"]=="edit_checks" and not r["blockers"] and r["preview"]["encounter_id"]=="follow")
        params={k:row[k] for k in ("family","row_id","expected_token")}
        params.update(build_id=queue["build_id"],decision="accept",reviewer="Synthetic reviewer",reason="Original scope")
        self.assertEqual(200,self.client.post("/api/decision",json=params).status_code)
        history=self.client.get("/api/history").json()
        response=self.client.post("/api/what-if",json=self.body)
        self.assertEqual(200,response.status_code,response.text)
        out=response.json()
        self.assertTrue(out["hypothetical"]); self.assertFalse(out["persisted"])
        self.assertTrue(out["changes"]["modified"] and out["changes"]["unchanged"])
        self.assertIn("data-management",out["affected_teams"])
        self.assertIn(row["row_id"],[r["id"] for r in out["review_indicators"]])
        win=next(r for r in out["changed_checks"] if r["id"]==row["row_id"])
        self.assertEqual((13,20),(win["lower_day"],win["upper_day"]))
        self.assertTrue(any(e.startswith("hypothetical:") for e in win["evidence"]))
        self.assertTrue(any(e.startswith("/study/") for e in win["evidence"]))
        self.assertEqual(before,self.client.get("/api/study").json())
        self.assertEqual(history,self.client.get("/api/history").json())
    def test_unknown_unscheduled_invalid_and_original_window_refused(self):
        for change in [dict(encounter_id="bogus"),dict(encounter_id="intake"),dict(window_before=True),
                       dict(window_after=366),dict(window_before=-1),dict(window_after="5"),
                       dict(window_before=1,window_after=2),dict(garbage=True)]:
            with self.subTest(change=change):
                self.assertEqual(400,self.client.post("/api/what-if",json={**self.body,**change}).status_code)
        self.assertEqual(403,self.client.post("/api/what-if",json=self.body,headers={"origin":"http://other.test"}).status_code)
