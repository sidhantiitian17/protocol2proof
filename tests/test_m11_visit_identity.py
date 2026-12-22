"""Synthetic adversarial visit identities, exercised through DOCX comparison."""
import unittest

from test_reconcile_semantics import run_change


def compare_label(appendix_label, column_label):
    def mutate(doc):
        doc.tables[2].rows[1].cells[1].text = appendix_label
        doc.tables[3].rows[0].cells[1].text = column_label
    return run_change(mutate)


class VisitIdentity(unittest.TestCase):
    def test_number_does_not_override_material_qualifiers(self):
        for appendix, heading in [
            ("Visit 7 - Before meal", "V7 After meal"),
            ("Visit 7 - Arm A", "V7 Arm B"),
            ("Visit 7.2", "V7.1"),
            ("Visit 7 - Morning", "V7"),
            ("Visit 7", "V7 if symptomatic"),
            ("Visit 7 - Weeks 1–3", "V7 Weeks 13"),
            ("Visit 7 - Day +2", "V7 Day -2"),
        ]:
            with self.subTest(appendix=appendix, heading=heading):
                got = compare_label(appendix, heading)
                self.assertEqual(got["readiness"], "review_required")
                self.assertEqual(got["counts"]["positive_matches"], 0)
                self.assertIn("AMBIGUOUS_VISIT", {i["code"] for i in got["issues"]})

    def test_exact_and_syntactically_equivalent_visit_labels(self):
        for appendix, heading in [
            ("Visit 7 - Before meal", "V7 Before meal"),
            ("Visit 7 - Before meal", "Visit 7 - Before meal"),
            ("Visit 7: Before meal", "V7   BEFORE MEAL"),
            ("Visit 7.2", "V7.2"),
            ("Visit 7", "V7"),
        ]:
            with self.subTest(appendix=appendix, heading=heading):
                got = compare_label(appendix, heading)
                self.assertEqual(got["readiness"], "schedule_cells_match")
                self.assertEqual(got["counts"]["positive_matches"], 1)

    def test_parenthetical_condition_is_not_an_alias_for_the_whole_visit(self):
        got = compare_label("Unscheduled assessment (only if symptomatic)", "only if symptomatic")
        self.assertEqual(got["counts"]["positive_matches"], 0)

    def test_acronym_for_complete_name_is_accepted(self):
        got = compare_label("Early Termination (ET)", "ET")
        self.assertEqual(got["counts"]["positive_matches"], 1)

    def test_numbered_time_coordinates_expand_only_if_complete(self):
        for appendix, heading in [
            ("Visit 7 - Day -3", "V7 D-3"),
            ("Visit 7 - Week 14", "V7 W14"),
            ("Visit 7 - Month 2", "V7 2 mo"),
            ("Visit 7 - Cycle 3 Day 4", "V7 C3D4"),
            ("Visit 7 - Week 14 (EOT)", "V7 W14 EOT"),
        ]:
            with self.subTest(appendix=appendix, heading=heading):
                got = compare_label(appendix, heading)
                self.assertEqual(got["counts"]["positive_matches"], 1)

    def test_coordinate_shorthands_do_not_grant_implicit_clinical_equivalence(self):
        for appendix, heading in [
            ("Visit 7 - Day -3", "V7 D3"),
            ("Visit 7 - Week 14 (safety only)", "V7 W14"),
            ("Visit 7 - Week 14 (EOT)", "V7 W14 EOS"),
            ("Visit 7 - Month 2", "V7 M2"),
            ("Visit 7 - 2 months of age", "V7 2 mo"),
            ("Visit 7 - Cycle 3 Day 4 (before infusion)", "V7 C3D4"),
        ]:
            with self.subTest(appendix=appendix, heading=heading):
                self.assertEqual(compare_label(appendix, heading)["counts"]["positive_matches"], 0)
