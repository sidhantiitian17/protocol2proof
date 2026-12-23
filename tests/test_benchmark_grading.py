"""The benchmark must reward true statements, not answers that merely contain the right words or numbers."""
import unittest

import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory

from protocol2proof import benchmark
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


COUNTS = {"schedule", "endpoints", "matching", "gaps", "amendment", "impact"}


def run(model, wrong=0, seed=0, measure="sdtm"):
    """A made-up run of 40 items for each measure, the first `wrong` of them missed, in an order of its own."""
    items, ids = {}, {}
    for m in benchmark.PLAN["measures"]:
        rows = [(f"S|{i}", ([0, 0, 1] if m in COUNTS else 0) if m == measure and i < wrong else ([1, 0, 0] if m in COUNTS else 1)) for i in range(40)]
        random.Random(f"{seed}{m}").shuffle(rows)
        ids[m], items[m] = map(list, zip(*rows))
    return {"model": model, "items": {**items, "cited": [1, 1, 0]}, "ids": ids,
            "detail": {"sdtm": [["F", "Q", "VS.VSORRES", "SUPPVS.VSPOS", "high"], ["F", "Q", "VS.VSORRES", "LB.LBORRES", "low"], ["F", "Q", "VS.VSORRES", None, None]]}}


class Comparing(unittest.TestCase):
    def test_a_range_does_not_depend_on_the_order_items_were_saved_in(self):
        self.assertEqual(benchmark.interval([run("a", 5, 1)], 50), benchmark.interval([run("a", 5, 2)], 50))

    def test_the_same_answers_in_another_order_show_no_difference(self):
        _, out = benchmark.differences({"a": [run("a", 5, 1)], "b": [run("b", 5, 2)]}, draws=100)
        (got,) = out.values()
        self.assertEqual((got["overall"]["difference"], got["overall"]["range"], got["p"]), (0, [0, 0], 1))

    def test_a_planted_difference_is_found_and_corrected_for_the_number_of_models(self):
        top, out = benchmark.differences({"a": [run("a", 0, 1)], "b": [run("b", 30, 2)], "c": [run("c", 1, 3)]}, draws=400)
        self.assertEqual(top, "a")
        self.assertAlmostEqual(out["b"]["sdtm"]["difference"], .75)
        self.assertGreater(out["b"]["overall"]["range"][0], 0)
        self.assertAlmostEqual(out["b"]["p_corrected"], 2 * out["b"]["p"])
        self.assertLess(out["b"]["p_corrected"], .05)
        self.assertGreater(out["c"]["p_corrected"], .05)

    def test_an_extra_form_counts_against_the_run_that_named_it(self):
        extra = run("b")
        extra["items"]["matching"].append([0, 3, 0])
        extra["ids"]["matching"].append("S|+X")
        _, out = benchmark.differences({"a": [run("a")], "b": [extra]}, draws=50)
        self.assertGreater(out["b"]["matching"]["difference"], 0)

    def test_runs_that_cannot_be_paired_are_refused(self):
        old, short = run("b"), run("b")
        del old["ids"]
        short["items"]["sdtm"].pop(), short["ids"]["sdtm"].pop()
        for bad in (old, short):
            with self.assertRaises(ValueError):
                benchmark.differences({"a": [run("a")], "b": [bad]}, draws=5)

    def test_one_run_gives_no_repeat_agreement(self):
        one, two = benchmark.failures([run("a")]), benchmark.failures([run("a", 4, 1), run("a", 6, 2)])
        self.assertIsNone(one["same_item_score_twice"])
        self.assertEqual(two["same_item_score_twice"]["sdtm"], .95)
        self.assertEqual(one["sdtm"], {"wrong_domain": 1, "wrong_variable": 1, "no_answer": 1, "high_confidence": 1})
        self.assertEqual(one["sentences_kept"], [2, 3])

    def test_the_command_reads_files_and_names_tests_that_cannot_separate(self):
        with TemporaryDirectory() as d:
            files = [Path(d) / n for n in "ab"]
            for f, r in zip(files, (run("a"), run("b", 10))):
                f.write_text(json.dumps(r))
            out = benchmark.compare(files)
        self.assertNotIn("sdtm", out["rankings"]["cannot_separate"])
        self.assertIn("questions", out["rankings"]["cannot_separate"])
        self.assertEqual((out["top"], out["runs"], out["rankings"]["criteria_kept"]), ("a", {"a": 1, "b": 1}, ["create"]))
        self.assertEqual(out["rankings"]["first_under_random_weights"], {"a": 1, "b": 0})


if __name__ == "__main__":
    unittest.main()
