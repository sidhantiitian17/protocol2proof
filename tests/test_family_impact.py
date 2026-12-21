import unittest
from copy import deepcopy
from protocol2proof import service, demo
from protocol2proof.family_impact import audit_families

def build(raw=None, lib=None):
    raw = raw or demo.protocol()
    lib = lib or demo.library()
    return service._envelope(service.compile_study(raw,lib),lib)

class ImpactTests(unittest.TestCase):
    def test_compare_includes_eight_independently_rebuilt_families(self):
        result = service.StudyCatalog().compare("lantern","1","lantern","2")["family_impact"]
        self.assertEqual(set(result["families"]),set(service.FAMILIES))
        self.assertTrue(result["full_rebuild_parity"])
        self.assertFalse(result["approval_transfer"])

    def test_vendor_switch_not_inferred_from_timing(self):
        old = build()
        raw = demo.protocol()
        raw["study"]["versions"][0]["studyDesigns"][0]["activities"][1]["extensionAttributes"][0]["valueString"] = "EDC"
        out = audit_families(old,build(raw))
        self.assertTrue(out["families"]["dta"]["counts"]["removed"])
        self.assertTrue(out["families"]["ecrf"]["counts"]["added"])
        self.assertTrue(out["full_rebuild_parity"])

    def test_report_source_and_unrelated_library(self):
        old = build()
        lib = demo.library()
        lib["reports"].append(dict(id="unrelated", label="unused", evidence=["synthetic"]))
        out = audit_families(old,build(lib=lib))
        self.assertFalse(any(r["status"]=="dependency_changed" for v in out["families"].values() for r in v["rows"]))
        lib["reports"][0]["review_note"]="corrected source"
        out = audit_families(old,build(lib=lib))
        self.assertTrue(out["families"]["reports"]["counts"]["dependency_changed"])
        self.assertEqual(out["families"]["dta"]["counts"]["dependency_changed"],0)

    def test_target_tampering_and_missing_dependency_never_reused(self):
        old = build()
        new = deepcopy(old)
        new["artifacts"]["edit_checks"][0]["upper_day"]=999
        out = audit_families(old,new)
        self.assertFalse(out["full_rebuild_parity"])
        new = deepcopy(old)
        new["artifacts"]["dta"][0]["dependency_ids"]=["unresolved"]
        rows = audit_families(old,new)["families"]["dta"]["rows"]
        self.assertTrue(any(r["dependency_state"]=="unknown" for r in rows))

    def test_sponsor_review_separates_semantic_delta_from_snapshot_pin(self):
        from protocol2proof.family_impact import sponsor_review_impact
        row=dict(obligation_id="o",component_id="x",mapping_id="m",channel="vendor",unit="g",review_key="r1")
        old=dict(build_id="a",rows=[dict(row,local_attestation=dict(build_id="a",review_key="r1"))])
        for target,status,stale in [
            (dict(build_id="a",rows=[row]),"unchanged",False),
            (dict(build_id="b",rows=[dict(row,review_key="r2")]),"unchanged",True),
            (dict(build_id="b",rows=[dict(row,unit="mg")]),"changed",True),
            (dict(build_id="b",rows=[]),"removed",True),
            (dict(build_id=None,rows=[]),"unknown",True)]:
            item=sponsor_review_impact(old,target)["rows"][0]
            self.assertEqual((status,stale),(item["status"],item["requires_new_attestation"]))

    def test_whatif_only_stales_selected_reviews(self):
        from protocol2proof.whatif import preview_window
        base=build()
        checks=base["artifacts"]["edit_checks"]
        history=[dict(family="edit_checks",row_id=r["id"]) for r in checks]
        out=preview_window(base,dict(encounter_id="follow",window_before=3,window_after=7),history)
        rows=out["family_impact"]["families"]["edit_checks"]["rows"]
        self.assertEqual({r["id"] for r in checks if r["encounter_id"]=="follow"},
                         {r["id"] for r in rows if r["requires_review"]})
