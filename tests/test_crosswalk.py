import copy
import hashlib
import json
import unittest
from protocol2proof import crosswalk as x, demo
from protocol2proof.ingest import load_protocol


class CrosswalkTest(unittest.TestCase):
    def setUp(self):
        self.ledger = load_protocol(demo.protocol())
        self.assertTrue(hasattr(x,"synthetic_crosswalk"),"need synthetic traceable positive and negative fixtures")
        self.package,self.registry=x.synthetic_crosswalk()

    def evaluate(self):
        return x.evaluate_crosswalk(self.ledger,self.package,self.registry)

    def edit(self,kind,mutate):
        pin=self.package["sources"][kind]
        entry=self.registry[pin["id"]]
        doc=json.loads(entry["data"])
        mutate(doc)
        entry["data"]=json.dumps(doc).encode()
        pin["sha256"]=entry["sha256"]=hashlib.sha256(entry["data"]).hexdigest()

    def test_two_positive_chains_one_documented_no_map_one_ambiguous(self):
        res=self.evaluate()
        self.assertEqual({"evidence_checked":2,"documented_no_map":1,"ambiguous":1,"unresolved":0},res["counts"])
        self.assertTrue(res["synthetic"])
        self.assertEqual(2,len(res["library"]["sdtm"]))
        for r in res["rows"]:
            self.assertIn(r["obligation_id"],{o["id"] for o in self.ledger["obligations"]})
            if r["state"]=="evidence_checked":
                self.assertTrue(r["mapping_id"] and r["component_id"] and r["evidence"])
                self.assertFalse(r["sme_accepted"])

    def test_trust_not_established_by_a_manifest_or_an_approval_flag(self):
        pin=self.package["sources"]["mapping_spec"]
        raw=self.registry[pin["id"]]["data"]
        self.registry[pin["id"]]["data"]=raw+b" "
        with self.assertRaises(ValueError):
            self.evaluate()
        self.registry[pin["id"]]["data"]=raw
        del self.registry[pin["id"]]
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_scope_cannot_jump_to_duplicate_visit_or_later_study(self):
        original=self.ledger["obligations"][0]
        self.ledger["obligations"].append(dict(original,id="different-design-obligation"))
        res=self.evaluate()
        self.assertEqual("unresolved",next(r for r in res["rows"] if r["obligation_id"]=="different-design-obligation")["state"])
        self.ledger["version"]="2.0"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_unreleased_or_unreviewed_mapping_never_promotes(self):
        for field,value in (("status","draft"),("decision_id",""),("approver_role","")):
            with self.subTest(field=field):
                self.package,self.registry=x.synthetic_crosswalk()
                self.edit("mapping_spec",lambda d:d["records"][0].update({field:value}))
                self.assertLess(self.evaluate()["counts"]["evidence_checked"],2)

    def test_unsupported_terms_wrong_version_and_conversion_only_abstain(self):
        for kind,mutate in (
            ("terminology",lambda d:d["records"][0].update(terms=[])),
            ("standards",lambda d:d["records"][0].update(version="WRONG")),
            ("vendor_registry",lambda d:[r.update(type="unit_conversion") for r in d["records"]]),
            ("form_dictionary",lambda d:[r.update(form_oid=None) for r in d["records"]])):
            with self.subTest(kind=kind):
                self.package,self.registry=x.synthetic_crosswalk()
                self.edit(kind,mutate)
                self.assertLess(self.evaluate()["counts"]["evidence_checked"],2)

    def test_source_hash_revision_and_protocol_citations_in_review_evidence(self):
        res=self.evaluate()
        for r in res["rows"]:
            if r["state"]!="evidence_checked":
                continue
            self.assertTrue(r.get("source_evidence"))
            self.assertEqual(self.package["standards"],res.get("standards"))
            self.assertEqual(self.package["sources"],res.get("source_manifest"))
            self.assertTrue(r.get("decision_id"))

    def test_amended_schedule_same_obligation_id_is_not_the_original_source(self):
        r=self.ledger["obligations"][0]
        r["window_after"]=99
        result=self.evaluate()
        row=next(v for v in result["rows"] if v["obligation_id"]==r["id"])
        self.assertEqual("unresolved",row["state"])

    def test_invalid_component_reference_types_refuse_not_crash(self):
        self.edit("mapping_spec",lambda d:d["records"][0].update(component_id=["bad"]))
        self.assertEqual(1,self.evaluate()["counts"]["unresolved"])

    def test_unknown_release_pin_or_duplicate_record_id_refuses_whole_import(self):
        self.edit("vendor_registry", lambda d:d["records"].append(dict(d["records"][0])))
        with self.assertRaisesRegex(ValueError,"duplicate"):
            self.evaluate()
