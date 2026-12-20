"""Synthetic public-API contracts for draft review and export."""
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app


class ApiContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())
        self.addCleanup(self.client.close)

    def test_carry_requires_literal_json_boolean_confirmation(self):
        url = "/api/amend?study=lantern&version=1&other_version=2"
        for value in (1, 1.0, "true", None, False):
            with self.subTest(value=value):
                self.assertEqual(400, self.client.post(url, json={"confirm":value}).status_code)
        self.assertEqual(200, self.client.post(url, json={"confirm":True}).status_code)
        self.assertEqual([], self.client.get("/api/history?study=lantern&version=2").json()["history"])

    def test_export_declines_unsupported_mode_instead_of_returning_a_draft(self):
        for mode in ("approved", "final", ""):
            with self.subTest(mode=mode):
                res = self.client.get("/api/export", params={"mode":mode})
                self.assertEqual(400, res.status_code)
                self.assertNotIn("content-disposition", res.headers)
        for query in ("", "?mode=draft"):
            res = self.client.get("/api/export"+query)
            self.assertEqual(200, res.status_code)
            self.assertIn("draft.xlsx", res.headers["content-disposition"])

    def test_two_different_decisions_using_one_row_token_commit_only_one(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        q=self.client.get("/api/queue").json()
        row=next(item for item in q["rows"] if not item["blockers"])
        start=Barrier(2)
        def vote(verdict):
            body={k:row[k] for k in ("family","row_id","expected_token")}
            body.update(build_id=q["build_id"],reviewer="Test reviewer",reason="Same observed draft",decision=verdict)
            start.wait(timeout=3)
            return self.client.post("/api/decision",json=body).status_code
        with ThreadPoolExecutor(max_workers=2) as executor:
            result=list(executor.map(vote,["accept","reject"]))
        self.assertEqual([200,409],sorted(result))
        self.assertEqual(1,len(self.client.get("/api/history").json()["history"]))
