"""Honest registry re-pinning is not proof a standard's condition applies."""
import hashlib
import json
import unittest

from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.crosswalk import synthetic_crosswalk
from protocol2proof.service import StudyCatalog


def pinned_client(extra):
    package, registry=synthetic_crosswalk()
    pin=package["sources"]["standards"]
    entry=registry[pin["id"]]
    data=json.loads(entry["data"])
    record=next(r for r in data["records"] if r["id"]=="LB")
    record.update(extra)
    entry["data"]=json.dumps(data,sort_keys=True).encode()
    pin["sha256"]=entry["sha256"]=hashlib.sha256(entry["data"]).hexdigest()
    return TestClient(create_app(catalog=StudyCatalog(crosswalk_inputs={("SYNTH-LANTERN","1.0"):(package,registry)})))


class TargetPredicateBinding(unittest.TestCase):
    def result(self,client):
        response=client.get("/api/crosswalk")
        self.assertEqual(response.status_code,200)
        data=response.json()
        self.assertEqual(data["scope"],"synthetic_example")
        return data,next(r for r in data["rows"] if r["mapping_id"]=="map-l-intake")

    def test_honestly_repinned_but_wrong_assay_unresolved_and_not_attestable(self):
        with pinned_client({"where":'LBTESTCD EQ "DIFFERENT_ASSAY"'}) as client:
            data,row=self.result(client)
            self.assertEqual(row["state"],"unresolved")
            self.assertNotIn("target",row)
            self.assertIn("predicate",row["reason"].lower())
            self.assertEqual(client.post("/api/crosswalk-review",json=dict(build_id=data["build_id"],
                review_key=row["review_key"],reviewer="Synthetic reviewer",reason="Fixture",attest=True)).status_code,409)

    def test_exact_supported_predicate_is_bound_and_displayed(self):
        for condition in ('LBTESTCD EQ "LANTERN"','LBTESTCD = "LANTERN"'):
            with self.subTest(condition=condition),pinned_client({"where":condition}) as client:
                _,row=self.result(client)
                self.assertEqual((row["state"],row.get("target_where")),("evidence_checked",condition))

    def test_unsupported_malformed_and_wrong_namespace_conditions_never_pass(self):
        for extra in ({"where":'LBTESTCD EQ "LANTERN" OR LBTESTCD EQ "OTHER"'},
                      {"where":'QSTESTCD EQ "LANTERN"'},{"where":'LBTESTCD EQ "lantern"'},
                      {"where":""},{"where":{"equals":"LANTERN"}},{"where":False},
                      {"whereClause":'LBTESTCD EQ "OTHER"'}):
            with self.subTest(extra=extra),pinned_client(extra) as client:
                _,row=self.result(client)
                self.assertEqual(row["state"],"unresolved")
