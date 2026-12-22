"""Inject inconsistent outputs after compilation; do not rely on generator checks."""
from copy import deepcopy
import unittest

from protocol2proof import demo
from protocol2proof.review import verify
from protocol2proof.service import compile_study, FAMILIES


def compile_fixture(lib):
    built = compile_study(demo.protocol(), lib)
    return built["study"], {f: built["artifacts"][f] for f in FAMILIES}


class IndependentScopeChecks(unittest.TestCase):
    def test_wrong_visit_dmp_limit_injected_after_compile_is_rejected(self):
        lib = demo.library()
        lib["dmp"][0].update(encounter_id="follow", threshold=5)
        study, artifacts = compile_fixture(lib)
        self.assertTrue(verify(study, artifacts, lib)["ok"])
        rows = [r for r in artifacts["dmp"] if r["item_id"]=="plan-comfort"]
        intake, = [r for r in rows if r["threshold"] is None]
        follow, = [r for r in rows if r["threshold"]==5]
        intake.update(threshold=follow["threshold"], threshold_unit=follow["threshold_unit"])
        self.assertIn(("dmp",intake["id"]), [(i["family"],i["row_id"]) for i in
                      verify(study,artifacts,lib)["issues"]])

    def test_scope_is_checked_at_final_report_not_only_dmp_report_id_join(self):
        lib=demo.library()
        lib["reports"][0]["encounter_id"]="follow"
        study, arts=compile_fixture(lib)
        self.assertTrue(verify(study,arts,lib)["ok"])
        # Both generated projections now falsely agree. Only the original report can expose it.
        unconditional=demo.library()
        _, fabricated=compile_fixture(unconditional)
        arts["dmp"], arts["reports"]=fabricated["dmp"], fabricated["reports"]
        issues=verify(study,arts,lib)["issues"]
        self.assertIn("reports",{i["family"] for i in issues})
        self.assertIn("dmp",{i["family"] for i in issues})

    def test_vendor_and_sdtm_original_scope_checked_for_nonnull_claims(self):
        lib=demo.library()
        lib["sdtm"]=[dict(id="fixture-map",concept="Comfort score",domain="QS",variable="QSORRES",
                          approved=True,origin="Fixture CRF",method="Direct",evidence=["fixture:map"])]
        study,arts=compile_fixture(lib)
        self.assertTrue(verify(study,arts,lib)["ok"])
        for k,v in (("encounter_id","other"),("visit_label","different"),("target_day",0),
                    ("activity_id","a-different"),("concept_id","missing"),("condition","wrong")):
            with self.subTest(key=k):
                narrow=deepcopy(lib)
                for table in ("sdtm","vendor_tests"):
                    narrow[table][0][k]=v
                families={i["family"] for i in verify(study,arts,narrow)["issues"]}
                self.assertTrue({"sdtm","dta"} <= families)

    def test_report_cannot_inherit_a_wrong_visit_from_an_inapplicable_dmp_item(self):
        lib=demo.library()
        study,arts=compile_fixture(lib)
        lib["dmp"][0]["encounter_id"]="follow"
        issues=verify(study,arts,lib)["issues"]
        self.assertIn("reports",{i["family"] for i in issues})
