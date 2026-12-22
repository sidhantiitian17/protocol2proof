"""Local source-only intake contract; no participant or sponsor information."""
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from protocol2proof.narrative import intake, NarrativeError


def small_pdf():
    """A real two-page PDF: visible selectable text followed by vector art only."""
    first = b"BT /F1 12 Tf 72 710 Td (The site must record the demo score.) Tj ET"
    second = b"20 20 30 30 re S"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 800] /Contents 5 0 R "
        b"/Resources << /Font << /F1 7 0 R >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 800] /Contents 6 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(first) + first + b"\nendstream",
        b"<< /Length %d >>\nstream\n" % len(second) + second + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for ix, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(b"%d 0 obj\n" % ix + obj + b"\nendobj\n")
    xref = len(out)
    out.extend(b"xref\n0 8\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(b"%010d 00000 n \n" % offset)
    out.extend(b"trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return bytes(out)


def small_docx():
    doc = Document()
    doc.add_paragraph("The site shall record the demo score.")
    doc.add_paragraph("If available, the site must repeat the demo assessment.")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "The site must record the other score."
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


class NarrativeIntakeTest(unittest.TestCase):
    def test_text_quotes_are_pinned_not_facts(self):
        raw = b"Protocol objective\n\nThe site must record the demo score.\n"
        result = intake(raw, "txt")
        self.assertEqual(result["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["counts"]["candidate"], 1)
        self.assertEqual(result["counts"]["not_classified"], 1)
        row = result["units"][1]
        self.assertEqual(row["locator"], "text:paragraph:2")
        self.assertEqual(row["quote"], "The site must record the demo score.")
        self.assertEqual(row["quote_sha256"], hashlib.sha256(row["quote"].encode()).hexdigest())
        self.assertEqual(row["decision"], "candidate")
        self.assertFalse(result["approved_for_export"])
        self.assertEqual(result, intake(raw, "txt"))
        self.assertNotEqual(row["id"], intake(raw + b"\n", "txt")["units"][1]["id"])

    def test_conditional_negative_multiple_and_prior_version_remain_pending(self):
        samples = ["If the form is due, the site must record the demo score.",
                   "The site must not record the demo score.",
                   "The site may record a demo score.",
                   "The site must record A. The site must record B.",
                   "Previously the site had to enter a value.",
                   "The site must record the observation and submit a report."]
        for sentence in samples:
            with self.subTest(sentence=sentence):
                r = intake(sentence.encode(), "txt")
                self.assertNotEqual(r["units"][0]["decision"], "candidate")
                self.assertEqual(r["units"][0]["quote"], sentence)
                self.assertFalse(r["approved_for_export"])

    def test_real_pdf_preserves_page_and_flags_textless_page(self):
        result = intake(small_pdf(), "pdf")
        self.assertEqual(result["counts"]["candidate"], 1)
        self.assertEqual(result["units"][0]["locator"], "pdf:page:1:block:1")
        self.assertEqual(result["units"][0]["quote"], "The site must record the demo score.")
        self.assertIn({"locator":"pdf:page:2", "reason":"no_extractable_text_needs_ocr_or_visual_check"}, result["issues"])
        self.assertEqual(result["status"], "partial_review_required")

    def test_real_docx_structure_not_invented_as_a_schedule(self):
        result = intake(small_docx(), "docx")
        self.assertEqual(result["counts"]["candidate"], 1)
        self.assertEqual([(r["locator"], r["decision"]) for r in result["units"]], [
            ("docx:body:paragraph:1", "candidate"), ("docx:body:paragraph:2", "abstain"),
            ("docx:table:1:row:1:cell:1:paragraph:1", "abstain")])
        self.assertEqual(result["units"][2]["reason"], "table_context_requires_review")

    def test_invalid_formats_size_and_empty_input(self):
        for raw, fmt in [(b"", "txt"), (b"%PDF-no parseable object", "pdf"),
                         (b"not a zip", "docx"), (b"hello", "odt"),
                         (b"\xff", "txt"), (b"a\x00b", "txt"),
                         (b"x"*(8*1024*1024+1), "txt")]:
            with self.subTest(fmt=fmt, length=len(raw)):
                with self.assertRaises(NarrativeError):
                    intake(raw, fmt)

    def test_docx_requires_document_package_not_just_named_zip(self):
        output = io.BytesIO()
        with ZipFile(output, "w") as z:
            z.writestr("word/document.xml", "<document/>")
        with self.assertRaises(NarrativeError):
            intake(output.getvalue(), "docx")

    def test_cli_reads_actual_local_doc_and_invalid_errors_do_not_echo_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.pdf"
            path.write_bytes(small_pdf())
            args = [sys.executable, "-m", "protocol2proof.narrative", str(path)]
            good = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(json.loads(good.stdout)["source_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            path.write_bytes(b"private-input-must-not-leak")
            bad = subprocess.run(args, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertNotIn("private-input-must-not-leak", bad.stderr + bad.stdout)

    def test_max_unit_and_unit_count_refuse_without_truncating(self):
        for raw in (b"x" * 32769, b"X\n\n" * 4001):
            with self.assertRaises(NarrativeError):
                intake(raw, "txt")

    def test_pin_rejects_mismatch_and_bad_format(self):
        raw = b"The site must record the demo score."
        result = intake(raw, "txt", expected_sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["counts"]["candidate"], 1)
        for wrong in ["0" * 64, "garbage", ""]:
            with self.assertRaises(NarrativeError):
                intake(raw, "txt", expected_sha256=wrong)

    def test_context_is_not_silently_stripped_between_paragraphs(self):
        raw = b"For participants in the extension only:\n\nThe site must record the demo score."
        result = intake(raw, "txt")
        prev, row = result["units"]
        self.assertEqual(row["previous_unit_id"], prev["id"])
        self.assertEqual(row["decision"], "abstain")
        self.assertEqual(row["reason"], "preceding_context_requires_review")
        self.assertFalse(result["approved_for_export"])

    def test_negated_object_never_becomes_positive_directive(self):
        result = intake(b"The site must record no score.", "txt")
        self.assertEqual(result["units"][0]["decision"], "abstain")

    def test_encrypted_and_all_blank_pdf_require_human_intervention(self):
        from pypdf import PdfWriter
        for encrypted in (True, False):
            writer = PdfWriter()
            writer.add_blank_page(width=120, height=120)
            if encrypted:
                writer.encrypt("synthetic-password")
            output = io.BytesIO()
            writer.write(output)
            if encrypted:
                with self.assertRaisesRegex(NarrativeError, "encrypted"):
                    intake(output.getvalue(), "pdf")
            else:
                result = intake(output.getvalue(), "pdf")
                self.assertEqual(result["status"], "partial_review_required")
                self.assertEqual(result["counts"]["candidate"], 0)

    def test_detached_population_and_unclassified_scope_are_not_treated_as_global(self):
        for lead in ("In the extension cohort only.", "Extension cohort", "Within the second arm",
                     "Participants assigned to additional monitoring.", "Among the follow-up population"):
            with self.subTest(lead=lead):
                result = intake((lead+"\n\nThe site must collect the recovery survey.").encode(), "txt")
                self.assertEqual(result["units"][1]["decision"], "abstain")
                self.assertEqual(result["units"][1]["context_anchor_id"], result["units"][0]["id"])
                self.assertEqual(result["units"][1]["applicability"], "unassessed")
