"""Synthetic public-API fixtures: an answer must preserve the *relation*, not just its tokens."""
import unittest
from protocol2proof.ai_core import supported


def holds(kind, title, body, answer):
    passage = {"kind": kind, "title": title, "text": body, "source": "Synthetic"}
    return supported({"text": answer, "sources": ["s"]}, {"s": passage})


class TypedRelations(unittest.TestCase):
    def test_summary_subject_owns_its_quantity(self):
        for sep in (". ", "; ", ", "):
            text = "Drug alpha: 50 mg" + sep + "Drug beta: 100 mg."
            with self.subTest(sep=sep):
                check = lambda answer: holds("Trial summary", "Treatment allocation", text, answer)
                self.assertTrue(check("Drug alpha is 50 mg."))
                self.assertTrue(check("Drug beta is 100 mg."))
                self.assertFalse(check("Drug alpha is 100 mg."))
                self.assertFalse(check("Drug beta is 50 mg."))

    def test_activity_preserves_entire_visit_condition(self):
        visit = "Visit 2 – Screening"
        for condition in ("only if participant consents", "unless deferred by the reviewer"):
            body = f"visits: {visit} {condition}; data source: EDC"
            check = lambda answer: holds("Protocol: Activity", "Lamp Check", body, answer)
            claim = f"Lamp Check is collected at {visit}"
            with self.subTest(condition=condition):
                self.assertTrue(check(f"{claim} {condition}."))
                self.assertFalse(check(f"{claim}."))
                self.assertFalse(check(f"{claim} {condition.split(' ', 1)[0]}."))
                self.assertFalse(check(f"{claim} {condition.rsplit(' ', 1)[0]}."))

    def test_schedule_status_belongs_to_its_cell_in_either_order(self):
        visit = "Visit 2 – Screening"
        for cells in ("Lamp Check: X, Shade Test: CONDITIONAL", "Shade Test: CONDITIONAL, Lamp Check: X"):
            check = lambda form, pred: holds("Schedule", f"Schedule entries at {visit}",
                                             f"2 forms: {cells}. Suggested.", f"{form} is {pred} at {visit}.")
            with self.subTest(cells=cells):
                self.assertTrue(check("Lamp Check", "collected"))
                self.assertTrue(check("Shade Test", "conditional"))
                self.assertFalse(check("Lamp Check", "conditional"))
                self.assertFalse(check("Shade Test", "collected"))

    def test_endpoint_fields_are_not_interchangeable(self):
        body = "Primary. Timepoint: Week 26. Visits: Screening, Week 26. Forms: Tumour response."
        check = lambda what: holds("Endpoint links", "Response improvement", body,
                                    f"The timepoint for response improvement is {what}.")
        self.assertTrue(check("Week 26"))
        self.assertFalse(check("Screening"))

    def test_vendor_rationale_cannot_supply_another_specimen(self):
        body = "Reused. Vendor test code ALPHA. Specimen serum. Unit mg/L. Urine is used for the Beta assay."
        check = lambda what: holds("Vendor test", "Alpha assay", body, what)
        self.assertTrue(check("Specimen serum."))
        self.assertTrue(check("The specimen for the Alpha assay is serum."))
        self.assertFalse(check("The specimen for the Alpha assay is urine."))

    def test_conditional_edit_logic_does_not_become_unconditional(self):
        for stem in ("When consent is signed", "Provided consent is signed", "Unless consent is withdrawn"):
            body = f"{stem}, temperature must be recorded. Query: Supply temperature."
            with self.subTest(stem=stem):
                check = lambda what: holds("Edit check", "Test check", body, what)
                self.assertTrue(check(f"{stem}, temperature must be recorded."))
                self.assertFalse(check("Temperature must be recorded."))

    def test_reverse_schedule_same_binding(self):
        body = "2 visits: Screening: X, Follow-up: CONDITIONAL. Reused form. Pending."
        for visit, correct, incorrect in (("Screening", "collected", "conditional"), ("Follow-up", "conditional", "collected")):
            check = lambda pred: holds("Schedule", "Visits for Alpha", body, f"Alpha is {pred} at {visit}.")
            self.assertTrue(check(correct))
            self.assertFalse(check(incorrect))

    def test_identical_titles_do_not_link_distinct_records(self):
        passages = {
            "one": {"kind": "Protocol: Activity", "title": "Luminosity", "source": "ACT-RED",
                    "text": "description: red lamp; status: scheduled"},
            "two": {"kind": "Protocol: Activity", "title": "Luminosity", "source": "ACT-BLUE",
                    "text": "description: blue lamp; status: pending"},
        }
        self.assertTrue(supported({"text": "The red lamp is scheduled.", "sources": ["one"]}, passages))
        self.assertFalse(supported({"text": "The red lamp is pending.", "sources": list(passages)}, passages))
        self.assertFalse(supported({"text": "The red lamp is scheduled, and it is pending.",
                                    "sources": list(passages)}, passages))

    def test_activity_free_text_cannot_reassign_arm(self):
        body = "description: infusion for arm A only; arm B uses tablet; visits: Screening"
        self.assertFalse(holds("Protocol: Activity", "Treatment", body, "Arm B uses infusion."))
        self.assertFalse(holds("Protocol: Activity", "Treatment", body, "Arm A uses tablet."))

    def test_generic_source_shared_by_distinct_rows_is_not_identity(self):
        ps = {str(n): {"kind": "Narrative", "title": "Lamp", "text": text, "source": "Collation"}
              for n, text in enumerate(("The red lamp is scheduled.", "It is pending."))}
        self.assertFalse(supported({"text": "The red lamp is scheduled, and it is pending.", "sources": list(ps)}, ps))

    def test_conditional_dmp_action_and_named_roles(self):
        source = "When consent is signed, the report must be reviewed. Limit: 4. Role: Reader. Frequency: Weekly."
        test = lambda t: holds("Data management plan", "Report 1", source, t)
        self.assertTrue(test("When consent is signed, the report must be reviewed."))
        self.assertTrue(test("The role is Reader."))
        self.assertFalse(test("The report must be reviewed."))
        self.assertFalse(test("The role is Weekly."))

    def test_edit_logic_preserves_scope_and_modality(self):
        for logic, wrong in (
            ("Baseline temperature must be recorded. Follow-up temperature may be recorded.", "Follow-up temperature must be recorded."),
            ("For participants receiving infusions, temperature must be recorded.", "Temperature must be recorded.")):
            with self.subTest(logic=logic):
                check = lambda claim: holds("Edit check", "Test check", logic + " Query: Check temperature.", claim)
                self.assertTrue(check(logic))
                self.assertFalse(check(wrong))

    def test_scoped_activity_fields_cannot_be_dropped(self):
        record = "visits: Screening; population: participants receiving red tablets; data source: EDC"
        self.assertTrue(holds("Protocol: Activity", "Lamp check", record, record))
        self.assertFalse(holds("Protocol: Activity", "Lamp check", record, "Lamp check is collected at Screening."))

    def test_actual_fact_producer_and_both_answer_consumers(self):
        from protocol2proof import draft_changes, draft_ask
        plan = [{"USDM Encounter ID": "ENC", "Visit": "Screening", "TargetDay": "1",
                 "WindowBefore(days)": "0", "WindowAfter(days)": "1", "Timing (protocol)": "Day 1"}]
        design = {"scheduleTimelines": [{"instances": [{"activityIds": ["ACT"], "encounterId": "ENC"}]}],
                  "activities": [{"id": "ACT", "name": "Lamp check", "dataSource": "EDC",
                                  "description": "For participants receiving red tablets only"}],
                  "objectives": [{"id": "OBJ", "endpoints": [{"id": "EP", "text": "Temperature response",
                                  "assessedAtEncounterIds": "Screening", "analysisTimepoint": "Week 26"}]}]}
        facts = draft_changes.facts({}, design, lambda x: x, plan)
        tables = {k: ([], []) for k in ("Visits", "Form_by_Visit", "Fields", "Forms", "EditChecks", "Endpoints",
                                       "DMP_Items", "DTA_Summary", "DTA_Concepts", "SDTM_TS")}
        rows = {p["kind"]: p for p in draft_ask.passages(facts, {"tables": tables, "open": [], "items": []}, {})}
        for kind, wrong, right in (
            ("Protocol: Activities", "Lamp check is collected at Screening.", rows["Protocol: Activities"]["text"]),
            ("Protocol: Endpoints", "The timepoint for Temperature response is Screening.",
             "The timepoint for Temperature response is Week 26."),
        ):
            for text, ok in ((wrong, False), (right, True)):
                with self.subTest(kind=kind, text=text):
                    p = rows[kind]
                    answer = {"text": text, "sources": ["S1"]}
                    self.assertEqual(supported(answer, {"S1": p}), ok)
                    self.assertEqual(bool(draft_ask.supported([answer], [p])[0]), ok)

    def test_literal_source_heading_is_an_excerpt_not_permission_to_extend_it(self):
        record = "timepoint: Week 26; visits: Screening; objective: OBJ"
        check = lambda claim: holds("Protocol: Endpoints", "Temperature response", record, claim)
        self.assertTrue(check("Temperature response"))
        self.assertFalse(check("Temperature response is Screening."))

    def test_a_heading_alone_cannot_remove_scope(self):
        for kind in ("Protocol: Activities", "Unrecognized record"):
            for label in ("Screening blood draw is required", "Mandatory screening blood draw"):
                with self.subTest(kind=kind, label=label):
                    self.assertFalse(holds(kind, label, "Only for participants receiving red tablets.", label))
