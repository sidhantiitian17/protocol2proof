"""Invented DOCX shorthand and independently unresolved grid notation."""
import io
import unittest
from docx import Document
from protocol2proof.reconcile import compare_docx
from test_reconcile import document, ledger


def run_change(change):
    d = Document(io.BytesIO(document()))
    change(d)
    out = io.BytesIO(); d.save(out)
    return compare_docx(out.getvalue(), ledger())


class GridSemantics(unittest.TestCase):
    def test_cycle_day_can_only_resolve_a_unique_explicit_cycle_day_pair(self):
        def set_pair(d):
            d.tables[2].rows[1].cells[1].text = 'Cycle 3 Day 4 (both arms)'
            d.tables[3].rows[0].cells[1].text = 'C3D4'
        got = run_change(set_pair)
        self.assertEqual(got['counts']['positive_matches'], 1)
        def ambiguous(d):
            set_pair(d)
            d.tables[2].rows[2].cells[1].text = 'Cycle 3 Day 4 (other arm)'
        self.assertEqual(run_change(ambiguous)['counts']['positive_matches'], 0)

    def test_cycle_day_shorthand_must_not_consume_ranges_negations_or_stratum(self):
        for label in ("Cycle 3 Day 4 or Day 8", "Cycle 3 Day 4–8", "Not Cycle 3 Day 4",
                      "Cycle 3 Day 4 (only Arm A)"):
            with self.subTest(label=label):
                def compound(d):
                    d.tables[2].rows[1].cells[1].text = label
                    d.tables[3].rows[0].cells[1].text = "C3D4"
                got = run_change(compound)
                self.assertEqual(got["counts"]["positive_matches"], 0)
                self.assertIn("AMBIGUOUS_VISIT", {i["code"] for i in got["issues"]})

    def test_unidentified_row_with_unrecognized_symbol_is_not_a_clean_match(self):
        def extra(d):
            c = d.tables[3].add_row().cells
            c[0].text = 'Uncatalogued item'; c[1].text = '?'
        got = run_change(extra)
        self.assertEqual(got['readiness'], 'review_required')
        self.assertTrue(any(i['code']=='UNRESOLVED_ACTIVITY' for i in got['issues']))
