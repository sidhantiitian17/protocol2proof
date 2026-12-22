import tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.workflow import ReviewStore


class CrosswalkReviewApi(unittest.TestCase):
    def test_evidence_is_not_sme_attestation_and_unknown_chain_cannot_be_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            db=Path(td)/"reviews.db"; store=ReviewStore(db)
            with TestClient(create_app(store=store)) as client:
                result=client.get("/api/crosswalk")
                self.assertEqual(200,result.status_code)
                q=result.json(); self.assertNotIn("library",q)
                yes=next(r for r in q["rows"] if r["state"]=="evidence_checked")
                no=next(r for r in q["rows"] if r["state"]!="evidence_checked")
                self.assertFalse(yes["local_attestation"])
                body=dict(build_id=q["build_id"],review_key=no["review_key"],attest=True,reviewer="Fixture SME",reason="Reviewed both links")
                self.assertEqual(409,client.post("/api/crosswalk-review",json=body).status_code)
                body["review_key"]=yes["review_key"]
                for upd in ({"attest":1},{"reviewer":" "},{"reason":""}):
                    self.assertEqual(400,client.post("/api/crosswalk-review",json={**body,**upd}).status_code)
                self.assertEqual(409,client.post("/api/crosswalk-review",json={**body,"build_id":"old"}).status_code)
                ok=client.post("/api/crosswalk-review",json=body)
                self.assertEqual(200,ok.status_code,ok.text)
                self.assertFalse(ok.json()["authenticated"])
                self.assertEqual(409,client.post("/api/crosswalk-review",json=body).status_code)
                self.assertEqual([],client.get("/api/history").json()["history"])
                self.assertEqual("not_configured",client.get("/api/crosswalk?study=orbit").json()["scope"])
            store.close()
            restored=ReviewStore(db);self.addCleanup(restored.close)
            with TestClient(create_app(store=restored)) as client:
                row=next(r for r in client.get("/api/crosswalk").json()["rows"] if r["review_key"]==yes["review_key"])
                self.assertEqual("sme_accepted_local_attestation",row["review_status"])
                self.assertEqual("evidence_checked",row["state"])

    def test_selected_study_view_discloses_evidence_readiness_but_not_registry_contents(self):
        with TestClient(create_app()) as c:
            summary=c.get("/api/study").json()["crosswalk"]
            self.assertEqual("synthetic_example",summary["scope"])
            self.assertEqual(2,summary["counts"]["evidence_checked"])
            self.assertNotIn("library",summary)
            self.assertNotIn("rows",summary)
            self.assertEqual("not_configured",c.get("/api/study?study=orbit").json()["crosswalk"]["scope"])
