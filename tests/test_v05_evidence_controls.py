"""Evidence and review regressions on only hand-authored fixtures."""
import copy
import unittest
from fastapi.testclient import TestClient
from protocol2proof import demo
from protocol2proof.api import create_app
from protocol2proof.review import verify, compare
from protocol2proof.service import StudyCatalog, compile_study, FAMILIES
from protocol2proof.workflow import ReviewStore, WorkflowError


def compiled(payload):
    b = compile_study(payload, demo.library())
    return {"ledger": b["study"], "artifacts": {k:b["artifacts"][k] for k in FAMILIES}, "library":demo.library()}


class ScopeVerifier(unittest.TestCase):
    def test_scoped_field_reuse_independently_refused_only_on_wrong_encounter(self):
        b = compiled(demo.protocol())
        # Deliberately assess an otherwise valid cached build against a scope-restricted catalogue.
        b["library"]["collection"][0]["encounter_id"] = "intake"
        result = verify(b["ledger"], b["artifacts"], b["library"])
        rows = {(i["family"],i["row_id"]) for i in result["issues"] if i["code"]=="CATALOG_SCOPE_MISMATCH"}
        self.assertEqual(rows,{(f,r["id"]) for f in ("ecrf","cdash") for r in b["artifacts"][f] if r["encounter_id"]=="follow"})
        self.assertTrue(rows)

    def test_reordered_raw_concepts_make_old_ledger_pointers_invalid(self):
        p=demo.protocol()
        b=compiled(p)
        p["study"]["versions"][0]["biomedicalConcepts"].reverse()
        result=verify(b["ledger"],b["artifacts"],b["library"],source_payload=p)
        self.assertIn("SOURCE_OWNER_MISMATCH",[x["code"] for x in result["issues"]])
        rebuilt=compiled(p)
        self.assertTrue(verify(rebuilt["ledger"],rebuilt["artifacts"],rebuilt["library"],source_payload=p)["ok"])

    def test_reordered_source_explained_as_relocation_not_clinical_change(self):
        p=demo.protocol()
        before=compiled(p)
        p["study"]["versions"][0]["biomedicalConcepts"].reverse()
        after=compiled(p)
        result=compare(before,after)
        self.assertTrue(result["modified"])
        self.assertEqual({r["source_status"] for r in result["modified"]},{"source_evidence_relocated"})
        p["study"]["versions"][0]["biomedicalConcepts"][0]["name"]="New twilight assay"
        actual=compare(before,compiled(p))
        self.assertIn("source_changed",{r["source_status"] for r in actual["modified"]})


class DownstreamDecisions(unittest.TestCase):
    def test_reject_upstream_stales_accepted_aggregate_and_blocks_reaccept(self):
        store=ReviewStore()
        self.addCleanup(store.close)
        b=compiled(demo.protocol())
        def get(family):
            q=store.queue(b);return q["build_id"],next(r for r in q["rows"] if r["family"]==family and r["preview"].get("form_oid")=="LANTERN.QS")
        def decide(family,decision):
            bid,r=get(family)
            return store.decide(b,build_id=bid,family=family,row_id=r["row_id"],expected_token=r["expected_token"],reviewer="R",reason="Synthetic review",decision=decision)
        decide("collation","accept")
        decide("ecrf","reject")
        self.assertEqual(get("collation")[1]["state"],"stale")
        self.assertIn("UPSTREAM_REVIEW_REJECTED",get("collation")[1]["blockers"])
        with self.assertRaisesRegex(WorkflowError,"BLOCKED_EVIDENCE"):
            decide("collation","accept")
        decide("ecrf","accept")
        self.assertEqual(get("collation")[1]["state"],"stale")
        decide("collation","accept")
        self.assertEqual(get("collation")[1]["state"],"accepted")

class DMPCandidateRoute(unittest.TestCase):
    def test_get_only_dispatches_to_selected_read_only_catalog(self):
        class Catalog:
            def dmp_candidates(self,study,version):
                return {"scope":"candidate_only","selected":[study,version]}
        with TestClient(create_app(catalog=Catalog())) as client:
            r=client.get("/api/dmp-candidates?study=lantern&version=2")
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["selected"],["lantern","2"])
            self.assertEqual(client.post("/api/dmp-candidates").status_code,405)

class AdditionalAssurance(unittest.TestCase):
    def test_changed_normalized_claim_fails_even_when_reference_still_exists(self):
        from protocol2proof.collection import build_collection
        from protocol2proof.downstream import build_downstream
        b=compiled(demo.protocol())
        for ob in b["ledger"]["obligations"]:
            if ob["concept_id"]=="l": ob["unit"]="unrelated-units"
        coll=build_collection(b["ledger"],b["library"])
        ds=build_downstream(b["ledger"],coll,b["library"])
        a={k:coll.get(k,[])+ds.get(k,[]) for k in FAMILIES}
        out=verify(b["ledger"],a,b["library"],source_payload=demo.protocol())
        self.assertIn("SOURCE_VALUE_MISMATCH",{i["code"] for i in out["issues"]})

    def test_partial_candidate_witness_must_fit_encounter(self):
        p=demo.protocol()
        lib=demo.library()
        lib["collection_semantics_partial"]=True
        lib["collection"][0]["form_name"]="Comfort score"
        b=compile_study(p,lib)
        lib["collection"][0]["encounter_id"]="intake"
        a={k:b["artifacts"][k] for k in FAMILIES}
        result=verify(b["study"],a,lib,source_payload=p)
        self.assertTrue(any(x["code"]=="CATALOG_SCOPE_MISMATCH" for x in result["issues"]))

    def test_rejected_contributor_in_original_stales_an_already_carried_aggregate(self):
        b=compiled(demo.protocol())
        after=copy.deepcopy(b);after["ledger"]["version"]="Synthetic amendment"
        store=ReviewStore();self.addCleanup(store.close)
        def decide(family,decision):
            q=store.queue(b)
            r=next(r for r in q["rows"] if r["family"]==family and r["preview"].get("form_oid")=="LANTERN.QS")
            store.decide(b,build_id=q["build_id"],family=family,row_id=r["row_id"],expected_token=r["expected_token"],
                         reviewer="Fixture",reason="Independently inspected",decision=decision)
        decide("collation","accept")
        self.assertEqual(len(store.amend(b,after)["preserved"]),1)
        decide("ecrf","reject")
        self.assertEqual(next(r for r in store.queue(after)["rows"] if r["family"]=="collation")["state"],"stale")
        self.assertTrue(store.amend(b,after)["stale"])

    def test_read_only_crosswalk_dossier_routes_are_paginated_and_validate_bounds(self):
        from types import ModuleType
        from unittest.mock import patch
        mod=ModuleType("protocol2proof.crosswalk_prep")
        mod.prepare_crosswalk=lambda ledger,lib: {"scope":"candidate_preparation_only","rows":[{"n":n} for n in range(3)]}
        mod.browse_form_fields=lambda library,form_oid,query,ledger: {"form_oid":form_oid,"study_id":ledger["study_id"],"rows":[{"query":query}]}
        with patch.dict("sys.modules",{"protocol2proof.crosswalk_prep":mod}),TestClient(create_app()) as client:
            r=client.get("/api/crosswalk-preparation?offset=1&limit=1")
            self.assertEqual(r.status_code,200)
            self.assertEqual((r.json()["total"],r.json()["rows"]),(3,[{"n":1}]))
            fields=client.get("/api/form-fields?form_oid=ZZ&q=scalar").json()
            self.assertEqual(fields["rows"],[{"query":"scalar"}])
            from protocol2proof.ingest import load_protocol
            self.assertEqual(fields["study_id"], load_protocol(demo.protocol())["study_id"])
            self.assertEqual(client.get("/api/crosswalk-preparation?limit=999999").status_code,422)

class RawGatePropagation(unittest.TestCase):
    def test_workflow_does_not_drop_raw_only_issue_when_rechecking_normalized_data(self):
        from protocol2proof.service import _envelope
        p=demo.protocol();lib=demo.library();b=compile_study(p,lib)
        r=b["artifacts"]["ecrf"][0]
        oid=r["obligation_ids"][0]
        # Simulate a raw-witness defect found at the composition boundary; the
        # review store deliberately does not retain the raw protocol itself.
        b["verification"]["issues"].append({"code":"SOURCE_VALUE_MISMATCH","family":None,"row_id":None,"obligation_id":oid})
        b["verification"]["ok"]=False
        store=ReviewStore();self.addCleanup(store.close)
        row=next(x for x in store.queue(_envelope(b,lib))["rows"] if x["row_id"]==r["id"])
        self.assertIn("SOURCE_VALUE_MISMATCH",row["blockers"])
