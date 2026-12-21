"""Independent, wholly synthetic DOCX identity and coordinate witnesses."""
import unittest
from test_reconcile import table
from test_reconcile_semantics import run_change

def compare(label, heading, window, band, glossary=(), duplicate=False):
    def change(doc):
        a,grid=doc.tables[2],doc.tables[3]
        a.rows[1].cells[1].text=label
        a.rows[1].cells[2].text=window
        grid.rows[0].cells[1].text=heading
        if band is not None:
            cells=grid.add_row().cells
            cells[0].text="Day / Window";cells[1].text=band
        if duplicate:
            a.rows[2].cells[2].text=window
        if glossary:
            table(doc,[["Abbreviation","Definition"],*glossary])
    return run_change(change)

class WitnessTests(unittest.TestCase):
    def test_entire_glossary_defined_visit_is_positive_with_bound_evidence(self):
        x=compare("Visit 1 - Final observation", "V1 FO", "Day 20 ± 2 days","Day 20 ± 2 days",
                  [("FO","Final observation")])
        self.assertEqual(x["counts"]["positive_matches"],1)
        self.assertEqual(x["evidence"][0]["visit_witness"]["method"],"document_glossary")
        self.assertIn("table:",x["evidence"][0]["visit_witness"]["glossary_refs"][0])

    def test_conflicting_independent_day_window_blocks_even_identical_heading(self):
        for band in ("Day -20 ± 2 days","Day 20 ± 3 days"):
            with self.subTest(band=band):
                x=compare("Visit 1 - Intro","V1 Intro","Day 20 ± 2 days",band)
                self.assertEqual(x["counts"]["positive_matches"],0)
                self.assertIn("VISIT_WINDOW_CONFLICT",[i["code"] for i in x["issues"]])

    def test_aligned_day_window_is_review_evidence_not_qualifier_approval(self):
        x=compare("Visit 1 - Month 2 telephone", "V1 M2", "Day 60 ± 4 days","Day 60 ± 4 days")
        self.assertEqual(x["counts"]["positive_matches"],0)
        i=next(i for i in x["issues"] if i["code"]=="AMBIGUOUS_VISIT")
        self.assertEqual(i["coordinate_witness"]["candidate_encounter_id"],"v1")
        self.assertEqual(len(i["coordinate_witness"]["refs"]),3)

    def test_glossary_must_be_unique_and_cover_complete_heading_and_appendix(self):
        for label,heading,glossary in (
          ("Visit 1 - Final observation only if eligible","V1 FO",[("FO","Final observation")]),
          ("Visit 1 - Final observation","V1 FO",[("FO","Final observation"),("FO","First observation")]),
          ("Visit 1 - Final observation","V1 FO arm B",[("FO","Final observation")])):
            with self.subTest(heading=heading,glossary=glossary):
                self.assertEqual(compare(label,heading,"Day 20","Day 20",glossary)["counts"]["positive_matches"],0)

    def test_generic_duplicated_absent_and_wrong_windows_do_not_supply_anchor(self):
        for win,band,dup in [("± 2 days","± 2 days",False),("Day 20","Day 20",True),("Day 20",None,False),
                             ("Day 20","Day 21",False)]:
            with self.subTest(win=win,band=band,dup=dup):
                x=compare("Visit 1 - Month 2","V1 M2",win,band,duplicate=dup)
                self.assertEqual(x["counts"]["positive_matches"],0)
                self.assertFalse(any("coordinate_witness" in i for i in x["issues"]))
