"""Synthetic regression controls for citation and benchmark scope; no providers."""
import unittest

from protocol2proof.ai_core import supported, shortened
from protocol2proof.benchmark import grade


def answer(text, *sources):
    passages = {str(i): {"title": "", "text": s, "source": ""} for i, s in enumerate(sources)}
    return supported({"text": text, "sources": list(passages)}, passages)


class AnswerBinding(unittest.TestCase):
    def test_numeric_or_is_a_threshold_but_other_alternatives_remain_logical(self):
        self.assertTrue(shortened("Four sites require recovered grade 1 or lower, and 4 or more nodes in total.",
                                  "Four sites: grade ≤ 1 and ≥ 4 nodes."))
        self.assertFalse(shortened("Grade 1 or lower, with consent or written exemption before entry.",
                                   "Grade ≤ 1, with consent and written exemption."))

    def test_typed_collation_membership_is_single_form_visit_and_mark(self):
        p = {"title": "Schedule entries at Week 4", "text": "2 forms: Test A: X, Test B: PENDING",
             "source": "Collation", "kind": "Schedule"}
        claim = lambda subject, when, record: supported(
            {"text": f"{subject} is collected at {when}.", "sources": ["S1"]}, {"S1": record})
        self.assertTrue(claim("Test A", "Week 4", p))
        self.assertFalse(claim("Test B", "Week 4", p))
        self.assertFalse(claim("Test A", "Week 5", p))
        self.assertFalse(claim("Test A", "Week 4", {**p, "kind": "Narrative"}))
        self.assertFalse(claim("Test A", "Week 4", {**p, "text": "1 forms: Subset, Test A: X"}))

    def test_loopback_answer_path_uses_same_claim_binding(self):
        from protocol2proof.draft_ask import supported as local_supported
        passages = [{"title": "Dosage", "text": "Drug A is 5 mg. Drug B is 10 mg.", "source": "demo"}]
        kept, dropped = local_supported([{"text": s, "sources": ["S1"]} for s in (
            "Drug A is 10 mg.", "Drug A is 5 mg.")], passages)
        self.assertEqual((kept, dropped), ([{"text": "Drug A is 5 mg.", "sources": [0]}], 1))

    def test_subject_and_quantity_are_one_fact(self):
        self.assertFalse(answer("Drug A is 10 mg.", "Drug A is 5 mg. Drug B is 10 mg."))
        self.assertFalse(answer("Drug A is 10 mg.", "Drug A is 5 mg.", "Drug B is 10 mg."))
        self.assertTrue(answer("Drug A is 5 mg.", "Drug A is 5 mg. Drug B is 10 mg."))

    def test_modality_is_evidence(self):
        self.assertFalse(answer("The biopsy is mandatory.", "The biopsy is optional."))
        self.assertTrue(answer("The biopsy is required.", "The biopsy is mandatory."))

    def test_threshold_direction_is_evidence(self):
        self.assertFalse(answer("Age must be less than 18 years.", "Age must be at least 18 years."))
        self.assertTrue(answer("Age must be ≥ 18 years.", "Age must be at least 18 years."))

    def test_eligibility_connectives_are_not_interchangeable(self):
        self.assertFalse(shortened("Adults must have consent and normal renal function.",
                                   "Adults must have consent or normal renal function."))
        self.assertFalse(shortened("Adults must have consent or normal renal function.",
                                   "Consent and normal renal function."))
        self.assertTrue(shortened("Adults must have informed consent and normal renal function.",
                                  "Adults: informed consent and normal renal function."))


class GraderScope(unittest.TestCase):
    def test_window_for_other_subject(self):
        self.assertFalse(grade("window", ("Biopsy", "29", "5"), "ECG is planned on Day 29 ± 5 days."))
        self.assertTrue(grade("window", ("Biopsy", "29", "5"), "Biopsy is planned on Day 29 ± 5 days."))

    def test_only_one_consistent_window(self):
        self.assertFalse(grade("window", ("Biopsy", "29", "5"), "Biopsy is planned on Day 29 ± 5 days. Actually Day 40 ± 10 days."))
        self.assertFalse(grade("window", ("Biopsy", "29", "5"), "Biopsy is planned on Day 29 ± 5 days, actually Day 40 ± 10 days."))

    def test_only_one_consistent_population_total(self):
        self.assertFalse(grade("count", "100", "100 participants. Actually 200 participants."))
        self.assertTrue(grade("count", "100", "100 participants are planned: 50 participants per arm."))

    def test_only_one_asserted_form(self):
        f = ("Vitals", "Heart rate", ["Vitals", "Family History"])
        self.assertFalse(grade("form", f, "Vitals is suggested. Family History is actually required."))
        self.assertTrue(grade("form", f, "Vitals is suggested."))

    def test_a_different_clause_cannot_supply_the_requested_subjects_facts(self):
        target = ("Imaging", "35", "2")
        for text in (
            "Imaging is not scheduled. ECG is planned on Day 35 ± 2 days.",
            "Imaging is not scheduled; ECG is planned on Day 35 ± 2 days.",
            "Imaging is optional, while ECG is planned on Day 35 ± 2 days.",
            "Imaging is requested. ECG is planned on Day 35 ± 2 days.",
            "Imaging is planned on Day 35. ECG is planned on Day 35 ± 2 days.",
            "Imaging is discussed, but ECG is planned on Day 35 ± 2 days.",
            "Imaging is planned on Day 35 ± 2 days. Imaging is not scheduled.",
        ):
            self.assertFalse(grade("window", target, text), text)
        self.assertTrue(grade("window", target, "Imaging is planned on Day 35 ± 2 days. ECG is planned on Day 42 ± 3 days."))
