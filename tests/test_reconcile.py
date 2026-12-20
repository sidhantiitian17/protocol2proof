"""Invented protocol examples; no sponsor table or prose."""
import io
import unittest
from docx import Document

from protocol2proof.reconcile import compare_docx


def table(doc, rows):
    tab = doc.add_table(rows=0, cols=len(rows[0]))
    for values in rows:
        cells = tab.add_row().cells
        for c, v in zip(cells, values):
            c.text = v


def document(mark="X", second="", version="1", notes="", duplicate=False):
    d = Document()
    table(d, [["Item", "Entry"], ["Sponsor Protocol Identifier:", "TRAIN"], ["Version Number:", version]])
    acts = [["USDM Activity ID", "Activity", "Biomedical concept(s)"], ["a", "Toy observation", ""]]
    if duplicate:
        acts.append(["other", "Toy observation", ""])
    table(d, acts)
    table(d, [["USDM Encounter ID", "Visit", "Window"], ["v1", "Visit 1 - Intro", ""],
              ["v2", "Visit 2 - Repeat", ""]])
    for name, value in [("V1 Intro", mark), ("V2 Repeat", second)]:
        table(d, [["Activity", name, "Section"], ["Toy observation", value, "9"]])
    if notes:
        d.add_paragraph("Notes: " + notes)
    buf = io.BytesIO(); d.save(buf); return buf.getvalue()


def ledger():
    return {"study_id": "TRAIN", "version": "1", "obligations": [
        {"id": "one", "activity_id": "a", "activity_name": "Toy observation",
         "encounter_id": "v1", "visit_label": "Visit 1 - Intro", "evidence": ["/example/1"]}]}


class ReconcileTests(unittest.TestCase):
    def test_independent_marks_from_multipart_schedule(self):
        x = compare_docx(document(), ledger())
        self.assertEqual(x["counts"]["soa_tables"], 2)
        self.assertEqual(x["counts"]["matches"], 2)
        self.assertEqual(x["readiness"], "schedule_cells_match")
        self.assertEqual(len(x["evidence"]), 2)
        self.assertTrue(all(e["docx_ref"].startswith("table:") for e in x["evidence"]))

    def test_wrong_cell_detects_missing_and_extra_even_with_same_names_and_count(self):
        x = compare_docx(document(mark="", second="X"), ledger())
        self.assertEqual({i["code"] for i in x["issues"]}, {"MISSING_IN_LEDGER", "EXTRA_IN_LEDGER"})
        self.assertEqual(x["readiness"], "review_required")

    def test_version_mismatch_never_computes_matches(self):
        x = compare_docx(document(version="2"), ledger())
        self.assertEqual(x["counts"]["matches"], 0)
        self.assertEqual(x["issues"][0]["code"], "IDENTITY_MISMATCH")

    def test_footnotes_resolve_name_but_not_condition_semantics(self):
        d = Document(io.BytesIO(document(notes="(a) Only if reviewer agrees.")))
        for tab in d.tables[3:]:
            tab.rows[1].cells[0].text = "Toy observation (a)"
        out = io.BytesIO(); d.save(out)
        x = compare_docx(out.getvalue(), ledger())
        self.assertEqual(x["counts"]["matches"], 2)
        self.assertEqual(x["counts"]["positive_matches"], 1)
        self.assertEqual(x["readiness"], "review_required")
        self.assertIn("FOOTNOTE_REVIEW", {i["code"] for i in x["issues"]})
        self.assertTrue(x["evidence"][0]["footnote_refs"])

    def test_ambiguous_and_unknown_evidence_never_earn_matches(self):
        x = compare_docx(document(mark="maybe", duplicate=True), ledger())
        self.assertEqual(x["counts"]["matches"], 0)
        self.assertIn("UNEVALUATED_CELL", {i["code"] for i in x["issues"]})

    def test_repeated_table_pair_flagged_not_double_counted(self):
        d = Document(io.BytesIO(document()))
        table(d, [["Activity", "V1 Intro", "Section"], ["Toy observation", "X", "9"]])
        buf = io.BytesIO(); d.save(buf)
        x = compare_docx(buf.getvalue(), ledger())
        self.assertEqual(x["counts"]["matches"], 2)
        self.assertIn("REPEATED_GRID_CELL", {i["code"] for i in x["issues"]})
