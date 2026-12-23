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


class RewordedAnswers(unittest.TestCase):
    """A true sentence in other words is kept. The same sentence with one fact changed is not. All data is invented."""
    VISIT = {"kind": "Protocol: Visit", "title": "Visit 4 – Week 6 (review)", "text": "day: 43; days allowed before: 4; days allowed after: 4; timing: Day 43 ± 4 days (scan ± 9 days)"}
    TOTAL = {"kind": "Trial summary", "title": "Planned Number of Subjects", "text": "PLANSUB = 250"}
    WHEN = {"kind": "Schedule", "title": "Visits for Lamp Check", "text": "LOGS: X. 2 visits: Visit 1 – Screening: X, Visit 4 – Week 6 (review): X. Reused form. Suggested."}
    PART = {"kind": "Schedule", "title": "Visits for Shade Test", "text": "2 visits: Visit 1 – Screening: X, Visit 4 – Week 6 (review): CONDITIONAL. New form. Suggested."}
    FORM = {"kind": "Decision", "title": "Lamp brightness", "text": "Forms: Lamp Check. Local rehearsal state: suggested (not clinical approval). Protocol activity: Lamp brightness · Safety · Central laboratory (external)."}
    OPEN = {"kind": "Open item", "title": "Lamp brightness", "text": "Not reviewed. Blocks the reviewed download: Yes."}
    CHECK = {"kind": "Edit check", "title": "STUDY-EC-004", "text": "Visit 4 – Week 6 (review) date must be between Day 39 and Day 47. Query: Visit 4 – Week 6 (review) is outside the protocol window (Day 39 to Day 47)."}
    PROSE = {"kind": "Protocol: Narrative", "title": "Section 9.1", "text": "text: Allowing for about 12% of lamps lost, 125 lamps per arm (250 in total) are tested. The dial is optional. Lamp A is recorded on the red form, lamp B on the blue form."}

    def test_reworded_facts_and_their_near_misses(self):
        for passage, right, wrong in (
            (self.VISIT, ("Visit 4 – Week 6 (review) is planned on Day 43, with 4 days allowed before and 4 days allowed after.",),
             ("Visit 4 – Week 6 (review) is planned on Day 4, with 43 days allowed before and 4 days allowed after.", "Visit 4 – Week 6 (review) is planned for Day 43 ± 9 days.", "Visit 4 – Week 6 (review) is planned on Day 39.",
              "Visit 5 – Week 6 (review) is planned on Day 43.", "Visit 4 – Week 6 (review) is planned on Week 43.", "Visit 4 – Week 6 (review) is planned for Day 43 ± 4 days (Day 39 to Day 43).", "Visit 4 – Week 6 (review) is planned on Day 43, with 4 days allowed after and 4 days allowed after.")),
            ({"kind": "Protocol: Activity", "title": "Lamp scan (SCALE 1.1)", "text": "visits: Visit 1 – Screening, Visit 4 – Week 6: scan and Cycle 2; data source: EDC"},
             ("Lamp scan (SCALE 1.1) is done at Visit 1 – Screening and Visit 4 – Week 6: scan and Cycle 2.",), ("Lamp scan (SCALE 1.1) is done at Visit 1 – Screening and Visit 4 – Week 6: scan and Cycle 4.", "Lamp scan (SCALE 1.2) is done at Visit 1 – Screening.")),
            (self.TOTAL, ("The planned number of participants is 250.", "250 participants are planned."), ("The planned number of participants is 25.", "At least 250 participants are planned.", "250 participants completed.")),
            (self.WHEN, ("Lamp Check is done at 2 visits: Visit 1 – Screening and Visit 4 – Week 6 (review).",),
             ("Lamp Check is done at 4 visits: Visit 1 – Screening and Visit 4 – Week 6 (review).", "Lamp Check is done at Visit 1 – Week 6.", "Lamp Check is done only at Visit 1 – Screening.", "Shade Test is done at Visit 1 – Screening.", "Lamp Check is optional at Visit 1 – Screening.")),
            (self.PART, ("Shade Test is conditional at Visit 4 – Week 6 (review).",), ("Shade Test is done at Visit 4 – Week 6 (review).", "Shade Test is done at both visits.")),
            (self.FORM, ("The suggested form for Lamp brightness is Lamp Check, which is not clinical approval.",),
             ("The approved form for Lamp brightness is Lamp Check.", "The mandatory form for Lamp brightness is Lamp Check.", "The suggested form for Lamp brightness is Lamp Check, with clinical approval.", "The suggested form for Shade width is Lamp Check.", "Lamp brightness is measured by the local laboratory.")),
            (self.OPEN, ("The Lamp brightness item is not reviewed and blocks the reviewed download.",), ("The Lamp brightness item is reviewed.", "The Lamp brightness item does not block the reviewed download.")),
            (self.CHECK, ("Edit check STUDY-EC-004 requires the visit date to be between Day 39 and Day 47.",),
             ("Edit check STUDY-EC-004 requires the visit date to be outside Day 39 and Day 47.", "Edit check STUDY-EC-004 requires the visit date to be between Day 39 and Day 39.", "Edit check STUDY-EC-009 requires the visit date to be between Day 39 and Day 47.")),
            (self.PROSE, ("125 lamps per arm (250 in total) are tested.",), ("250 lamps per arm are tested.", "12 lamps are lost.", "The dial is recorded.", "Lamp A is recorded on the blue form.", "The dial is required.")),
        ):
            for text in right:
                with self.subTest(right=text):
                    self.assertTrue(supported({"text": text, "sources": ["S1"]}, {"S1": {"source": "", **passage}}))
            for text in wrong:
                with self.subTest(wrong=text):
                    self.assertFalse(supported({"text": text, "sources": ["S1"]}, {"S1": {"source": "", **passage}}))

    def test_two_passages_join_only_about_the_same_thing(self):
        text = "The suggested form is Lamp Check, and it is not reviewed."
        about = lambda *p: supported({"text": text, "sources": [str(n) for n in range(len(p))]}, {str(n): {"source": "synthetic:LampBrightness", **x} for n, x in enumerate(p)})
        self.assertTrue(about(self.FORM, self.OPEN))
        self.assertFalse(about(self.FORM, {**self.OPEN, "title": "Shade width"}))
        self.assertFalse(about(self.FORM))
        self.assertFalse(about({**self.FORM, "source": ""}, {**self.OPEN, "source": ""}))
        self.assertFalse(about(self.FORM, {**self.OPEN, "source": "synthetic:other-record"}))

    def test_worked_out_days_need_a_source_that_states_them(self):
        text = "Visit 4 – Week 6 (review) is planned for Day 43 ± 4 days (Day 39 to Day 47)."
        shown = lambda t, *p: supported({"text": t, "sources": [str(n) for n in range(len(p))]}, {str(n): {"source": "", **x} for n, x in enumerate(p)})
        self.assertTrue(shown(text, self.VISIT, self.CHECK))
        self.assertFalse(shown(text, self.VISIT))
        self.assertFalse(shown(text.replace("Day 39 to", "Day 43 to"), self.VISIT, self.CHECK))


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

    def test_correct_windows_in_other_words(self):
        target = ("Visit 4 – Week 6: scan", "43", "4")
        for said in ("Visit 4 – Week 6: scan is planned for Day 43 ± 4 days, allowing 4 days before and 4 days after.", "Visit 4 – Week 6: scan is planned on study day 43, with 4 days either side (scan ± 9 days).",
                     "Visit 4 – Week 6: scan is planned on Day 43 ± 4 days.\nThe edit check requires the visit date to be between Day 39 and Day 47.", "Visit 4 – Week 6: scan is planned on Day 43 ± 4 days.\nImaging at this visit has a wider window of ± 9 days.",
                     "Visit 4 – Week 6: scan is planned for day 43.\nThe timing allows for 4 days before and 4 days after the scheduled day.", "Visit 4 – Week 6: scan is planned for day 43.\nThe days allowed before are 4 days and the days allowed after are 4 days.",
                     "Visit 4 – Week 6: scan is planned on Day 43 ± 4 days.\nThe check is marked as suggested (not clinical approval)."):
            with self.subTest(right=said):
                self.assertTrue(grade("window", target, said))
        for said in ("Visit 4 – Week 6: scan is planned on Day 43 ± 9 days.", "Visit 4 – Week 6: scan is planned on Day 39 ± 4 days.", "Visit 4 – Week 6: scan is planned on Day 43 ± 4 weeks.", "Visit 4 – Week 6: scan is planned on Day 43, with 4 days allowed before.",
                     "Visit 4 – Week 6: scan is planned on Day 43 ± 4 days.\nThe visit date must be between Day 40 and Day 47.", "Visit 4 – Week 6: scan is planned on Day 43.", "Visit 4 – Week 6: scan is not planned on Day 43 ± 4 days.",
                     "Visit 4 – Week 6: scan is planned for day 43.\nThe timing allows for 4 days before and 9 days after.", "Visit 4 – Week 6: scan is planned for day 43.\nScans are allowed 4 days before and 4 days after."):
            with self.subTest(wrong=said):
                self.assertFalse(grade("window", target, said))
