import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study,FAMILIES
from protocol2proof.review import verify

class CollectionSourceScope(unittest.TestCase):
    def check_row(self,scope,partial):
        p=demo.protocol(); lib=demo.library()
        if partial:
            lib["collection_semantics_partial"]=True
            lib["collection"][0]["form_name"]="Comfort score"
        b=compile_study(p,lib); arts={k:b["artifacts"][k] for k in FAMILIES}
        self.assertTrue(any(r.get("candidate_forms") if partial else r.get("field_oid") for r in arts["ecrf"]))
        lib["collection"][0].update(scope)
        return verify(b["study"],arts,lib,source_payload=p)
    def test_wrong_study_strict_field_does_not_verify(self):
        self.assertFalse(self.check_row(dict(study_id="FOREIGN"),False)["ok"])
    def test_wrong_version_form_hint_does_not_verify(self):
        self.assertFalse(self.check_row(dict(study_version="9"),True)["ok"])
    def test_original_record_same_scope_still_valid(self):
        self.assertTrue(self.check_row(dict(study_id="SYNTH-LANTERN",version="1.0"),False)["ok"])
        self.assertTrue(self.check_row(dict(study_version="1.0"),True)["ok"])
