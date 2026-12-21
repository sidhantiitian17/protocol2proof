"""Independent synthetic controls for original catalogue visit restrictions."""
from copy import deepcopy
import unittest

from protocol2proof import demo
from protocol2proof.review import verify
from test_downstream_assurance import compile_fixture


class DownstreamListScope(unittest.TestCase):
    def setUp(self):
        self.lib=demo.library()
        self.lib["dmp"][0]["threshold"]=5

    @staticmethod
    def assessed(study,arts):
        visits={o["id"]:o["encounter_id"] for o in study["obligations"]}
        return (
            {visits[r["obligation_ids"][0]] for r in arts["dmp"] if r["threshold"] is not None},
            {visits[o] for r in arts["reports"] for o in r["obligation_ids"]},
        )

    def test_only_permitted_visit_gets_threshold_and_report(self):
        self.lib["dmp"][0]["encounter_ids"]=["follow"]
        study,arts=compile_fixture(self.lib)
        self.assertEqual(self.assessed(study,arts),({"follow"},{"follow"}))
        self.assertTrue(verify(study,arts,self.lib)["ok"])

    def test_invalid_or_unsupported_explicit_scope_never_expands(self):
        for key,value in (("encounter_ids",None),("encounter_ids","follow"),("encounter_ids",[]),
                          ("encounter_ids",["follow",None]),("encounter_ids",["unrecognized"]),
                          ("encounter_scope",{"exclude":"intake"}),("activity_ids",["some"]),
                          ("scope",{"phase":"induction"}),("timeline_id",{})):
            with self.subTest(key=key,value=value):
                lib=deepcopy(self.lib)
                lib["dmp"][0][key]=value
                study,arts=compile_fixture(lib)
                self.assertEqual(self.assessed(study,arts),(set(),set()))

    def test_verifier_rejects_previously_valid_outputs_after_restriction(self):
        study,arts=compile_fixture(self.lib)
        for restricted_table in ("dmp","reports"):
            lib=deepcopy(self.lib)
            lib[restricted_table][0]["encounter_ids"]=["follow"]
            failures=verify(study,arts,lib)["issues"]
            self.assertTrue({"dmp","reports"} <= {f["family"] for f in failures})
