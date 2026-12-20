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

class VisitWindows(unittest.TestCase):
    def test_accepted_days_use_independent_both_boundaries(self):
        from protocol2proof.downstream import evaluate_visit_window
        row, = build([obligation(window_before=4, window_after=6)])["edit_checks"]
        self.assertEqual((179, 189), (row["lower_day"], row["upper_day"]))
        for day, expected in ((178, False), (179, True), (183, True), (189, True),
                              (190, False), (None, None), (True, None)):
            self.assertIs(evaluate_visit_window(row, day), expected)

    def test_absent_malformed_and_negative_width_are_not_zero(self):
        from protocol2proof.downstream import evaluate_visit_window
        for patch in (dict(target_day=None), dict(window_before=None), dict(window_after=-1)):
            with self.subTest(patch=patch):
                row, = build([obligation(**patch)])["edit_checks"]
                self.assertIsNone(evaluate_visit_window(row, 183))
                self.assertIsNone(row["lower_day"])
        row, = build([obligation(target_day=-14, window_before=0, window_after=0)])["edit_checks"]
        self.assertIs(evaluate_visit_window(row, -14), True)


class ManagementPlan(unittest.TestCase):
    def test_reportid_join_not_itemid_and_no_unsupported_threshold(self):
        catalog = {"dmp": [{"id":"item", "concept":"Dummy analyte", "report_id":"report",
                            "unit":"u/L","evidence":["fixture:/item"]}],
                   "reports": [{"id":"item", "label":"Decoy", "evidence":["fixture:/wrong"]},
                               {"id":"report", "label":"Monitoring", "evidence":["fixture:/report"]}]}
        out = build([obligation(), obligation("o2")], catalog)
        self.assertEqual(2, len(out["dmp"]))
        self.assertEqual("report", out["dmp"][0]["report_id"])
        self.assertIsNone(out["dmp"][0]["threshold"])
        report, = out["reports"]
        self.assertEqual("report", report["report_id"])
        self.assertEqual(["o1", "o2"], report["obligation_ids"])
        self.assertIn("fixture:/item", report["evidence"])
        self.assertNotIn("fixture:/wrong", report["evidence"])

    def test_unlinked_or_unknown_report_preserves_item_and_no_fabricated_report(self):
        for rid in (None,"not-in-library"):
            catalog = {"dmp":[{"id":"item", "concept":"Dummy analyte","report_id":rid,
                               "threshold":0, "unit":"u/L", "evidence":["fixture:/item"]}]}
            out = build([obligation()], catalog)
            self.assertEqual([], out["reports"])
            self.assertEqual(0, out["dmp"][0]["threshold"])
            self.assertEqual(rid, out["dmp"][0]["report_id"])

    def test_threshold_incompatible_units_or_without_evidence_cannot_transfer(self):
        for unit, ev in (("x/L",["fixture:/entry"]), ("u/L", [])):
            out = build([obligation()], {"dmp":[{"id":"item", "concept":"Dummy analyte",
                        "threshold":100, "unit":unit, "evidence":ev}]})
            self.assertIsNone(out["dmp"][0]["threshold"])
