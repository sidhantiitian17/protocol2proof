"""Independent, synthetic round-trip: a structurally valid study can have the wrong DOCX edition."""
from io import BytesIO
import json
import unittest
from docx import Document
from openpyxl import load_workbook
from protocol2proof.export import build_workbook
from protocol2proof.reconcile import compare_docx
from protocol2proof.service import StudyCatalog

def opened(compiled, **kwargs):
    return load_workbook(BytesIO(build_workbook(compiled, **kwargs)), read_only=True)

def metadata(wb):
    return dict(wb["Manifest"].iter_rows(min_row=2, values_only=True))

class ExportReadiness(unittest.TestCase):
    def test_real_wrong_edition_preserves_diagnostic_and_never_calls_structural_ok_an_approval(self):
        compiled = dict(StudyCatalog().view("orbit","1"))
        doc = Document()
        tab = doc.add_table(rows=3, cols=2)
        for row, (k,v) in zip(tab.rows,[("Item","Entry"),("Sponsor Protocol Identifier:","SYNTH-ORBIT"),("Version Number:","2.0")]):
            row.cells[0].text=k; row.cells[1].text=v
        buf=BytesIO();doc.save(buf)
        compiled["reconciliation"]=compare_docx(buf.getvalue(),compiled["study"])
        self.assertTrue(compiled["verification"]["ok"])
        self.assertEqual("IDENTITY_MISMATCH",compiled["reconciliation"]["issues"][0]["code"])
        compiled["source_binding"]={"scope":"conflicting_companion","blockers":["IDENTITY_MISMATCH"],"protocol_sha256":"a"*64,"companion_sha256":"b"*64}
        b=opened(compiled);self.addCleanup(b.close);m=metadata(b)
        self.assertNotIn("verification_ok",m)
        self.assertIs(m["structural_verification_ok"],True)
        self.assertEqual("not_clinically_validated",m["clinical_status"])
        self.assertEqual("not_evaluated_identity",m["m11_coverage_status"])
        self.assertEqual("conflicting_companion",m["source_scope"])
        self.assertEqual("b"*64,m["companion_sha256"])
        issues=list(b["Issues"].values)
        row=next(r for r in issues if r[:2]==("reconciliation","IDENTITY_MISMATCH"))
        self.assertIn("cover:identity",row[-1])

    def test_local_history_distinguishes_omitted_empty_and_reviewer_recorded(self):
        compiled=StudyCatalog().view("orbit","1");row=compiled["artifacts"]["ecrf"][0]
        for events,expected in [(None,None),([],0),([{"seq":3,"build_id":"local-build","family":"ecrf","row_id":row["id"],"reviewer":"Synthetic reviewer","reason":"Fixture only","decision":"accept"}],1)]:
            with self.subTest(expected=expected):
                b=opened(compiled,review_history=events);self.addCleanup(b.close);m=metadata(b)
                self.assertEqual(expected,m["local_decision_count"])
                self.assertEqual("not_supplied" if events is None else "local_draft_events",m["decision_history_scope"])
                self.assertEqual(events is not None,"Decisions" in b.sheetnames)
                if events:
                    lines=list(b["Decisions"].values);self.assertEqual("accept",lines[1][lines[0].index("decision")])
                    self.assertNotIn("accepted",str(list(b["eCRF"].values)))
    def test_unavailable_m11_coverage_is_unknown_not_zero(self):
        b=opened(StudyCatalog().view("orbit","1"));self.addCleanup(b.close)
        self.assertEqual("not_provided",metadata(b)["m11_coverage_status"])
        self.assertIsNone(metadata(b)["m11_cells_matched"])
