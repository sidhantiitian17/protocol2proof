"""Logical local-draft receipts distinguish scope and review records, not author identity."""
from io import BytesIO
import unittest
from openpyxl import load_workbook

from protocol2proof.study_drafts import workbook


def render(study="SYN", version="1", tables=None, findings=None, lineage=None, decisions=None, reviewed=False):
    tables = {"Forms": (["FormOID"], [{"FormOID": "TEST"}])} if tables is None else tables
    data = workbook(study, version, tables, findings or [], lineage or [], decisions or [], reviewed=reviewed)
    return load_workbook(BytesIO(data))


def receipt(wb):
    return dict(wb["README"].values)["Content SHA-256"]


class DraftReceiptTests(unittest.TestCase):
    def test_logical_content_binds_scope_review_and_findings(self):
        base = receipt(render())
        self.assertEqual(base, receipt(render()))
        for change in (
            {"study": "OTHER"}, {"version": "2"}, {"reviewed": True},
            {"tables": {"Forms": (["OID"], [{"OID": "TEST"}])}},
            {"findings": [{"Item": "TEST", "Issue": "Still pending"}]},
            {"lineage": [{"FormOID": "TEST", "Evidence": "Synthetic"}]},
            {"decisions": [{"id": 1, "action": "reject", "reviewer": "Local", "reason": "Synthetic"}]},
        ):
            with self.subTest(change=change):
                self.assertNotEqual(receipt(render(**change)), base)

    def test_visible_contents_can_be_recomputed_from_saved_xlsx(self):
        from protocol2proof.study_drafts import draft_content_digest
        book = render(decisions=[{"id": 1, "action": "reject", "reason": ""}])
        self.assertEqual(draft_content_digest(book), receipt(book))
        book["Decisions"]["J2"] = "A different rationale"
        self.assertNotEqual(draft_content_digest(book), receipt(book))
