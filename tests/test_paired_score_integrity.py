"""Do not publish paired comparisons across unequal expected IDs or describe scores as answers."""
import unittest
from protocol2proof import benchmark
from test_benchmark_grading import run


class PairedScoreIntegrity(unittest.TestCase):
    def test_missing_regular_f1_ids_refused_even_at_equal_counts(self):
        for measure in ("schedule", "endpoints", "matching", "gaps", "amendment", "impact"):
            a, b = run("a"), run("b")
            b["ids"][measure][-1] = "S|different-truth-item"
            with self.subTest(measure=measure), self.assertRaises(ValueError):
                benchmark.differences({"a": [a], "b": [b]}, draws=5)

    def test_only_genuine_extra_false_positive_rows_are_optional(self):
        for key, row in (("S|missing", [0, 1, 0]), ("S|+spurious", [1, 0, 0]), ("S|+spurious", [0, 0, 1])):
            a, b = run("a"), run("b")
            b["ids"]["matching"].append(key)
            b["items"]["matching"].append(row)
            with self.subTest(key=key, row=row), self.assertRaises(ValueError):
                benchmark.differences({"a": [a], "b": [b]}, draws=5)

    def test_equal_scores_need_not_mean_identical_answers(self):
        a, b = run("a", wrong=1), run("a", wrong=1)
        # Two different wrong predictions, both score 0 on that item.
        b["detail"]["sdtm"][0][3] = "LB.LBORRES"
        got = benchmark.failures([a, b])
        self.assertEqual(got["same_item_score_twice"]["sdtm"], 1)
        self.assertNotIn("same_result_twice", got)
