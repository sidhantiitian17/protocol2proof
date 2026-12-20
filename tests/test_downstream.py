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
        self.assertEqual("u/L", out["dmp"][0]["unit"])
        self.assertIsNone(out["dmp"][0]["threshold_unit"])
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

class StandardsMetadata(unittest.TestCase):
    def test_declared_domain_alone_is_not_a_mapping(self):
        r, = build([obligation(domain="FA")])["sdtm"]
        self.assertEqual("FA", r["declared_domain"])
        self.assertIsNone(r["sdtm_target"])
        self.assertIsNone(r["classification"])
        self.assertEqual("pending", r["review_state"])

    def test_approved_mapping_is_a_proposal_with_origin_method_value_level_and_lineage(self):
        cat={"sdtm":[{"id":"map1","concept":"Dummy analyte","domain":"LB","variable":"LBORRES",
                      "approved":True,"origin":"Vendor transfer","method":"Direct transfer",
                      "evidence":["fixture:/catalog/map1"]}]}
        c={"cdash":[{"id":"src1","obligation_ids":["o1"],"evidence":["fixture:/cdash/x"]},
                    {"id":"decoy","obligation_ids":["another"],"evidence":["fixture:/decoy"]}]}
        r, = build([obligation()], cat, c)["sdtm"]
        self.assertEqual(("LB.LBORRES","Vendor transfer","Direct transfer","fasting","pending"),
                         tuple(r[k] for k in ("sdtm_target","origin","method","condition","review_state")))
        self.assertEqual(["src1"], r["source_row_ids"])
        self.assertIn("fixture:/catalog/map1",r["evidence"])
        self.assertNotIn("fixture:/decoy",r["evidence"])
        for changed in ({"approved":False},{"domain":"VS"},{"variable":"VSORRES"},{"method":None},
                        {"evidence":[]}, {"unit":"wrong"}):
            with self.subTest(changed=changed):
                x=build([obligation()],{"sdtm":[{**cat["sdtm"][0],**changed}]})["sdtm"][0]
                self.assertIsNone(x["sdtm_target"])

    def test_uncertain_mapping_is_explained_but_never_called_validated(self):
        res = build([obligation()])
        self.assertTrue(res["warnings"])
        for family in ("dta","edit_checks","sdtm","dmp"):
            row, = res[family]
            self.assertEqual("pending",row["review_state"])
            self.assertTrue(row["review_reason"])
            self.assertEqual(["o1"],row["obligation_ids"])

class LimitsAndLineage(unittest.TestCase):
    def test_report_claim_requires_evidence_on_both_sides_of_join(self):
        r = build([obligation()], {"dmp":[{"id":"item","concept":"Dummy analyte","report_id":"r"}],
                                  "reports":[{"id":"r","evidence":["fixture:/r"]}]})
        self.assertEqual([], r["reports"])
        self.assertEqual("unresolved", r["dmp"][0]["report_link_status"])

    def test_explicitly_different_source_or_specimen_never_proposes_limit(self):
        item={"id":"item","concept":"Dummy analyte","unit":"u/L","threshold":7,"evidence":["fixture:/limit"]}
        for patch in ({"specimen":"plasma"},{"source":"Different Lab"}):
            row,=build([obligation()],{"dmp":[{**item,**patch}]})["dmp"]
            self.assertIsNone(row["threshold"])

    def test_draft_window_183_plus_minus_5(self):
        from protocol2proof.downstream import evaluate_visit_window
        row, = build([obligation()])["edit_checks"]
        self.assertEqual([False,True,True,False],[evaluate_visit_window(row,d) for d in [177,178,188,189]])


class DefensiblePlanLinks(unittest.TestCase):
    def draft(self, item, report=None, obs=None):
        base = {"id": "item1", "concept": "Dummy analyte", "unit": "u/L", "threshold": 42,
                "report_id": "r", "evidence": ["fixture:/limit"]}
        catalogue = {"dmp": [{**base, **item}],
                     "reports": [{"id": "r", "label": "Fixture", "evidence": ["fixture:/r"], **(report or {})}]}
        return build(obs or [obligation()], catalogue)

    def test_incompatible_obligation_never_inherits_report_or_report_evidence(self):
        out = self.draft({"specimen": "plasma"}, obs=[obligation(), obligation("plasma", specimen="plasma")])
        self.assertEqual(["unresolved", "matched"], [r["report_link_status"] for r in out["dmp"]])
        r, = out["reports"]
        self.assertEqual(["plasma"], r["obligation_ids"])
        self.assertNotIn("fixture:/soa/o1", r["evidence"])

    def test_incompatible_unit_domain_or_source_blocks_link_even_if_id_exists(self):
        for patch in ({"unit":"mg/L"}, {"domain":"VS"}, {"source":"Different lab"}):
            with self.subTest(patch=patch):
                out = self.draft(patch)
                self.assertEqual("unresolved", out["dmp"][0]["report_link_status"])
                self.assertEqual([], out["reports"])

    def test_invalid_limit_cannot_support_limit_or_report(self):
        for value in (True, False, "N/A", "42", {"not":"numeric"}, [42], float("nan"),
                      float("inf"), float("-inf")):
            with self.subTest(value=value):
                out = self.draft({"threshold":value})
                row, = out["dmp"]
                self.assertIsNone(row["threshold"])
                self.assertIsNone(row["threshold_unit"])
                self.assertIsNone(row["classification"])
                self.assertEqual(("pending","unresolved"),(row["review_state"],row["report_link_status"]))
                self.assertEqual([],out["reports"])

    def test_optional_limit_is_not_malformed_and_finite_limits_are_exact(self):
        for value in (None, 0, -2, 2.75):
            with self.subTest(value=value):
                out = self.draft({"threshold":value})
                row, = out["dmp"]
                self.assertEqual(value, row["threshold"])
                self.assertEqual(type(value), type(row["threshold"]))
                self.assertEqual("matched",row["report_link_status"])
                self.assertEqual(["o1"],out["reports"][0]["obligation_ids"])


class GroundedCatalogAssertions(unittest.TestCase):
    def library(self):
        return {
            "vendor_tests": [lib_test()],
            "dmp": [{"id":"d1", "concept":"Dummy analyte", "threshold":7, "report_id":"r1",
                     "unit":"u/L", "evidence":["fixture:dmp"]}],
            "reports": [{"id":"r1","label":"Fixture report","evidence":["fixture:report"]}],
            "sdtm": [{"id":"m1","concept":"Dummy analyte","domain":"LB","variable":"LBORRES",
                      "approved":True,"origin":"Test fixture","method":"Direct","evidence":["fixture:map"]}],
        }

    @staticmethod
    def assertions(out):
        return (out["dta"][0]["vendor_code"], out["dmp"][0]["threshold"],
                bool(out["reports"]),out["sdtm"][0]["sdtm_target"])

    def test_registry_cannot_replace_missing_protocol_evidence(self):
        lib=self.library()
        self.assertEqual(("FAKE01",7,True,"LB.LBORRES"),self.assertions(build([obligation()],lib)))
        self.assertEqual((None,None,False,None),self.assertions(build([obligation(evidence=[])],lib)))

    def test_explicit_condition_visit_and_day_are_scope_not_decoration(self):
        for field, bad in (("condition","fed"),("encounter_id","different"),("target_day",0)):
            lib=self.library()
            for family in lib:
                lib[family][0][field]=bad
            with self.subTest(field=field):
                self.assertEqual((None,None,False,None),self.assertions(build([obligation()],lib)))
                self.assertEqual(("FAKE01",7,True,"LB.LBORRES"),
                                 self.assertions(build([obligation(**{field:bad})],lib)))

    def test_report_own_applicability_and_dmp_code_are_checked_separately(self):
        lib=self.library()
        lib["reports"][0]["specimen"]="plasma"
        self.assertEqual(("FAKE01",7,False,"LB.LBORRES"),self.assertions(build([obligation()],lib)))
        self.assertEqual("unresolved",build([obligation()],lib)["dmp"][0]["report_link_status"])
        lib=self.library()
        lib["dmp"][0]["test_code"]="OTHER"
        self.assertIsNone(build([obligation(test_code="S1")],lib)["dmp"][0]["threshold"])

    def test_referenced_id_must_be_unique_even_if_other_entry_is_ineligible(self):
        lib=self.library()
        for entries in lib.values():
            entries.append({**entries[0],"evidence":[]})
        out=build([obligation()],lib)
        self.assertEqual((None,None,False,None),self.assertions(out))
        self.assertEqual(1,len({r["id"] for r in out["dmp"]}))
        self.assertEqual(1,len(out["dmp"]))

    def test_vendor_code_must_be_nonblank_text(self):
        for code in ("  ", True, 52, {"code":"not textual"}):
            lib=self.library()
            lib["vendor_tests"][0]["vendor_code"]=code
            with self.subTest(code=code):
                self.assertIsNone(build([obligation()],lib)["dta"][0]["vendor_code"])

    def test_missing_timing_source_cannot_become_an_evaluable_window(self):
        row,=build([obligation(evidence=[])])["edit_checks"]
        self.assertEqual((None,None,None),(row["classification"],row["lower_day"],row["upper_day"]))
