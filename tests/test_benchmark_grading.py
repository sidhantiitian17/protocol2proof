"""The benchmark must reward true statements, not answers that merely contain the right words or numbers."""
import unittest

from protocol2proof.benchmark import grade

VISIT = "Visit 7 – Week 26 (primary endpoint)"
WINDOW = (VISIT, "183", "5")
FORMS = ["Prior Anticancer Therapy", "Anticancer Therapy", "Laboratory Sample Collection", "Vital Signs"]
FORM = ("Laboratory Sample Collection", "HbA1c", FORMS)
PLAN = ["Visit 1 – Screening", "Visit 2 – Day 1", VISIT, "Early Termination (ET)"]
VISITS = (PLAN, {PLAN[0], PLAN[2]})


class Grading(unittest.TestCase):
    def check(self, kind, want, right, wrong):
        for text in right:
            self.assertTrue(grade(kind, want, text), text)
        for text in wrong:
            self.assertFalse(grade(kind, want, text), text)

    def test_window(self):
        self.check("window", WINDOW, [
            f"{VISIT} is planned on Day 183, with 5 days allowed before and 5 days allowed after (Day 183 ± 5 days).",
            f"{VISIT} is planned for Day 183 ± 5 days; imaging ± 7 days. The check requires Day 178 to Day 188.",
            f"{VISIT} is planned for Day 183.\nDays allowed before {VISIT} are 5 days.\nDays allowed after {VISIT} are 5 days.",
            "It is planned on study day 183, and 5 days either side are allowed."], [
            f"{VISIT} is planned for Day 183.\nDays allowed before {VISIT} are 5 days.\nDays allowed after {VISIT} are 7 days.",
            f"{VISIT} is planned for Day 183.\nDays allowed before {VISIT} are 7 days.",
            f"{VISIT} is planned on Day 183 ± 5 weeks.", f"{VISIT} is planned on Day 5 ± 183 days.",
            f"{VISIT} is not planned on Day 183 ± 5 days.", "The numbers 183 and 5 appear in the protocol.",
            f"{VISIT} is planned on Day 190 ± 5 days, not Day 183.", f"{VISIT} is planned on Day 183. No window is stated for check 5.", ""])

    def test_count(self):
        self.check("count", "720", ["720 participants are planned.", "The planned number of participants is 720.", "PLANSUB = 720.",
                                    "720 participants are planned: 360 participants per arm."],
                   ["720 sites are planned.", "360 participants are planned at 720 sites.", "It is not true that 720 participants are planned.", "The protocol mentions 720.", "7,200 participants are planned."])

    def test_form(self):
        self.check("form", FORM, ["The suggested form for HbA1c is Laboratory Sample Collection.", "Laboratory Sample Collection is suggested. It replaces nothing on Vital Signs."],
                   ["Vital Signs is suggested, not Laboratory Sample Collection.", "Laboratory Sample Collection is not the suggested form.", "The form is not Laboratory Sample Collection.", "A laboratory form is suggested."])
        self.check("form", ("Anticancer Therapy", "Drugs", FORMS), ["Anticancer Therapy is suggested."], ["Prior Anticancer Therapy is suggested."])

    def test_visits(self):
        self.check("visits", VISITS, [f"It is done at Visit 1 – Screening and {VISIT}.", "It is done at Visits 1 and 7. It is not done at Visit 2."],
                   ["It is done at Visit 1 – Screening.", "It is done at Visits 1, 2 and 7.", "It is not done at Visits 1 and 7.", "It is done at Visit 1. It is not done at Visit 7."])

    def test_refusal(self):
        self.check("none", None, [""], ["The budget is not stated, but about 5000."])

    def test_a_true_list_survives_a_later_line_about_a_removed_visit(self):
        labels = ["Visit 1 – Screening", "Visit 2 – Day 1", "Visit 3 – Month 8", "Early Termination (ET)"]
        said = "It is done at:\nVisit 1 – Screening\nVisit 2 – Day 1\nEarly Termination (ET)\nThe Month 8 check was removed by Amendment 1."
        self.assertTrue(grade("visits", (labels, {labels[0], labels[1], labels[3]}), said))
        self.assertFalse(grade("visits", (labels, set(labels)), said))


if __name__ == "__main__":
    unittest.main()
