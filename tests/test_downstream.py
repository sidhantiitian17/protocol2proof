"""Synthetic sponsor rules and protocol facts only."""
import unittest

from protocol2proof.downstream import build_downstream


def obligation(oid="o1", **changes):
    row = dict(id=oid, concept="Dummy analyte", source="Example Lab", route="vendor",
               specimen="serum", unit="u/L", domain="LB", test_code=None,
               encounter_id="v8", visit_label="Visit Eight", target_day=183,
               window_before=5, window_after=5, condition="fasting",
               evidence=[f"fixture:/soa/{oid}"])
    return {**row, **changes}


def lib_test(**changes):
    return dict(dict(id="t1", concept="Dummy analyte", source="Example Lab",
                     specimen="serum", unit="u/L", domain="LB", test_code="FAKE",
                     vendor_code="FAKE01", evidence=["fixture:/catalog/t1"]), **changes)


def build(obs, lib=None, collection=None):
    return build_downstream(dict(study_id="demo", version="1", obligations=obs),
                            collection or {}, lib or {})


class VendorTransmission(unittest.TestCase):
    def test_only_matching_vendor_visits_reach_dta(self):
        out = build([obligation(), obligation("o2", route="EDC", encounter_id="v9"),
                     obligation("o3", route="both", condition="repeat")],
                    {"vendor_tests": [lib_test()]})
        self.assertEqual(["o1", "o3"], [r["obligation_ids"][0] for r in out["dta"]])
        r = out["dta"][0]
        self.assertEqual(("FAKE01", "v8", "fasting", "pending", "Reused"),
                         tuple(r[k] for k in ("vendor_code", "encounter_id", "condition",
                                             "review_state", "classification")))
        self.assertEqual(["fixture:/soa/o1", "fixture:/catalog/t1"], r["evidence"])
        self.assertFalse(build([obligation("o2", route="EDC")])["dta"])

    def test_missing_ambiguous_or_incompatible_code_is_never_invented(self):
        for tests in ([], [lib_test(source="Other lab")], [lib_test(specimen="plasma")],
                      [lib_test(unit="mg/L")], [lib_test(evidence=[])],
                      [lib_test(), lib_test(id="t2", vendor_code="ALT")]):
            with self.subTest(tests=tests):
                row = build([obligation()], {"vendor_tests": tests,
                            "unit_conversions": [lib_test()]})["dta"][0]
                self.assertIsNone(row["vendor_code"])
                self.assertEqual("pending", row["review_state"])
                self.assertTrue(row["review_reason"])
