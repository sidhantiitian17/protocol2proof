import unittest

from protocol2proof.collection import build_collection


def obligation(**overrides):
    row = dict(id="o1", activity_id="a1", concept_id="C17649", concept="Indigo index",
               specimen="serum", unit="u/L", domain="LB", test_code="INDIGO",
               route="EDC", encounter_id="v1", visit_label="Day 1", target_day=1,
               evidence=["protocol:p3"])
    return dict(row, **overrides)


def item(**overrides):
    row = dict(id="lib1", concept="Indigo index", specimen="serum", unit="u/L",
               domain="LB", test_code="INDIGO", route="EDC", form_oid="F.COLOR",
               field_oid="F.INDIGO", question="Indigo index value?", cdash_variable="LBORRES",
               sdtm_target="LB.LBORRES", is_log=False, library_level="sponsor",
               evidence=["library:row8"])
    return dict(row, **overrides)


def build(obs=None, items=None):
    return build_collection({"study_id": "S42", "version": "1", "obligations":
                             [obligation()] if obs is None else obs},
                            {"collection": [item()] if items is None else items})


class CollectionTests(unittest.TestCase):
    def test_exact_match_reuses_one_library_item_for_both_outputs(self):
        outputs = build()
        for name in ("ecrf", "cdash"):
            row, = outputs[name]
            self.assertEqual(("Reused", "pending", ["o1"]),
                             (row["classification"], row["review_state"], row["obligation_ids"]))
            self.assertEqual({"protocol:p3", "library:row8"}, set(row["evidence"]))
            self.assertEqual(("F.COLOR", "F.INDIGO"), (row["form_oid"], row["field_oid"]))
        self.assertEqual(outputs["cdash"][0]["sdtm_target"], "LB.LBORRES")
        self.assertEqual(outputs["collation"][0]["form_oid"], "F.COLOR")

    def test_same_units_or_generic_term_never_substitute_for_analyte(self):
        out = build(items=[item(concept="Amber index", test_code="C17649")])
        row, = out["ecrf"]
        self.assertEqual("New", row["classification"])
        self.assertIsNone(row["library_id"])
        self.assertNotEqual(row["field_oid"], "F.INDIGO")
        self.assertIsNone(out["cdash"][0]["sdtm_target"])

    def test_conflicting_specimen_or_code_is_not_reuse(self):
        for key, value in [("specimen", "urine"), ("test_code", "AMBER"), ("domain", "VS")]:
            with self.subTest(key=key):
                row, = build(items=[item(**{key:value})])["ecrf"]
                self.assertNotEqual("Reused", row["classification"])
                self.assertIsNone(row["library_id"])

    def test_missing_evidence_and_semantic_gaps_are_unresolved(self):
        for ob, lib in [(obligation(evidence=[]), item()), (obligation(), item(evidence=[])),
                        (obligation(), item(specimen=None)),
                        (obligation(concept=None, test_code="C17649"), item(test_code="C17649"))]:
            with self.subTest(ob=ob, lib=lib):
                outputs = build([ob], [lib])
                row, = outputs["ecrf"]
                self.assertIsNone(row["classification"])
                self.assertEqual("pending", row["review_state"])
                self.assertTrue(outputs["warnings"])

    def test_ambiguous_matches_never_select_first(self):
        libs = [item(), item(id="lib2", field_oid="OTHER")]
        a, b = build(items=libs), build(items=libs[::-1])
        self.assertEqual(a, b)
        row, = a["cdash"]
        self.assertIsNone(row["classification"])
        self.assertIsNone(row["library_id"])
        self.assertEqual(["lib1","lib2"], row["candidate_ids"])

    def test_modified_units_preserve_required_units_without_conversion(self):
        outputs = build(items=[item(unit="mU/L", adaptable_units=["u/L"])])
        row, = outputs["cdash"]
        self.assertEqual(("Modified", "u/L", "mU/L", "pending"),
                         (row["classification"], row["unit"], row["library_unit"], row["review_state"]))
        self.assertIn("unit", row["reason"].lower())

    def test_vendor_only_does_not_create_site_forms(self):
        for route in ("vendor", "unknown"):
            with self.subTest(route=route):
                out = build([obligation(route=route)])
                for artifact in ("ecrf", "cdash", "collation"):
                    self.assertFalse(out[artifact])
                if route == "unknown":
                    self.assertTrue(out["warnings"])

    def test_both_routes_match_edc_artifact_not_vendor_candidate(self):
        out = build([obligation(route="both")], [item(route="vendor", id="vendor1"), item()])
        row, = out["ecrf"]
        self.assertEqual(("both","lib1"), (row["route"], row["library_id"]))

    def test_exact_match_precedes_unit_change(self):
        row, = build(items=[item(unit="mU/L", id="lib2"), item()])["cdash"]
        self.assertEqual(("Reused","lib1"), (row["classification"],row["library_id"]))

    def test_form_major_collation_preserves_logs_and_each_scheduled_encounter(self):
        obs = [obligation(), obligation(id="o2", encounter_id="v2", visit_label="Day 8",
                                        target_day=8, evidence=["protocol:p4"])]
        out = build(obs, [item(is_log=True)])
        crf, = out["collation"]
        self.assertEqual(("F.COLOR", ["o1", "o2"], ["LOGS", "Day 1", "Day 8"]),
                         (crf["form_oid"], crf["obligation_ids"], crf["axes"]))
        self.assertEqual([("v1", 1), ("v2", 8)],
                         [(v["encounter_id"], v["target_day"]) for v in crf["visits"]])
        self.assertEqual(["library:row8", "protocol:p3", "protocol:p4"], crf["evidence"])
        self.assertEqual(["F.INDIGO"], crf["field_oids"])

    def test_form_rows_do_not_invent_schedule_for_a_log(self):
        crf, = build([obligation(encounter_id=None, visit_label=None, target_day=None)],
                     [item(is_log=True)])["collation"]
        self.assertEqual(["LOGS"], crf["axes"])
        self.assertEqual([], crf["visits"])

    def test_unmatched_source_linked_new_forms_appear_in_collation(self):
        out = build(items=[item(concept="Red index", test_code="RED")])
        form, = out["collation"]
        self.assertEqual(["Day 1"], form["axes"])
        self.assertEqual("New", form["classification"])
        self.assertEqual(out["ecrf"][0]["form_oid"], form["form_oid"])

    def test_collation_order_is_independent_of_obligation_order(self):
        obs = [obligation(), obligation(id="o2", encounter_id="v2", visit_label="Day 8",
                                        target_day=8, evidence=["protocol:p4"])]
        self.assertEqual(build(obs), build(obs[::-1]))

    def test_known_or_unverified_context_conflict_is_pending_not_new(self):
        for ob, lib in [(obligation(specimen="urine"), item()),
                        (obligation(), item(purpose="eligibility")),
                        (obligation(modality="MRI"), item(modality="CT")),
                        (obligation(condition="fasting"), item(condition="postprandial")),
                        (obligation(), item(unit="kg"))]:
            with self.subTest(ob=ob, lib=lib):
                row, = build([ob], [lib])["ecrf"]
                self.assertEqual((None, ["lib1"], None),
                                 (row["classification"], row["candidate_ids"], row["library_id"]))

    def test_pending_does_not_borrow_library_target_or_create_a_form(self):
        out = build([obligation(specimen="urine")])
        self.assertFalse(out["collation"])
        self.assertIsNone(out["cdash"][0]["sdtm_target"])

    def test_audit_metadata_has_transparent_nonprobabilistic_basis(self):
        row, = build()["ecrf"]
        self.assertEqual(1.0, row["match_score"])
        self.assertIn("clinical", row["score_basis"])
        self.assertEqual(row["source"], obligation().get("source"))
        self.assertEqual("v1", row["encounter_id"])
