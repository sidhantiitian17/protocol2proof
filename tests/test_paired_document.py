from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from docx import Document
from protocol2proof.demo import protocol
from protocol2proof.recall_dev import canonical
from protocol2proof.service import StudyCatalog, _PREFIX
from protocol2proof.paired_document import preview_pair,confirm_pair

def word(title):
    doc=Document();doc.add_heading(title,0);doc.add_paragraph("Synthetic source")
    b=BytesIO();doc.save(b);return b.getvalue()

def register(z,sid,raw):
    z.writestr(f"{_PREFIX}{sid}_USDM_v4_Protocol_V1.0.json",canonical(protocol(study_id=sid)))
    z.writestr(f"{_PREFIX}{sid}_Protocol_V1.0_ICH-M11.docx",raw)

class PairedDocument(unittest.TestCase):
    def test_bound_preview_and_confirm_are_not_mapping_writes(self):
        raw=word("One")
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"kit.zip"
            with ZipFile(path,"w") as z:
                register(z,"TEST-123",raw)
                register(z,"OTHER-123",word("Two"))
            catalog=StudyCatalog(path)
            self.assertIsNone(preview_pair(catalog,word("Unknown")))
            with self.assertRaises(ValueError):preview_pair(catalog,raw,study="OTHER-123",version="1.0")
            result=preview_pair(catalog,raw)
            self.assertEqual((result["study"],result["version"]),("TEST-123","1.0"))
            self.assertEqual(result["reconciliation"]["readiness"],"review_required")
            self.assertFalse(result["standalone_word_reconstruction"])
            self.assertFalse(result["cover_identity_verified"]); self.assertEqual(result["identity_scope"], "registered_bytes_only")
            signed=confirm_pair(catalog,raw,study="TEST-123",version="1.0",receipt_sha256=result["receipt_sha256"])
            self.assertTrue(signed["confirmed"])
            self.assertFalse(signed["clinical_approval"])
            self.assertFalse(catalog.uploads)
            self.assertFalse(catalog.document_receipts)
            with path.open("ab") as f:f.write(b"different")
            with self.assertRaises(ValueError):preview_pair(catalog,raw)
    def test_identical_document_registered_for_two_scopes_refuses(self):
        raw=word("Shared")
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"kit.zip"
            with ZipFile(path,"w") as z:
                register(z,"TEST-123",raw)
                register(z,"OTHER-123",raw)
            with self.assertRaises(ValueError):preview_pair(StudyCatalog(path),raw)

    def test_cover_conflict_refused_even_when_other_field_missing(self):
        from docx import Document
        d=Document()
        t=d.add_table(rows=1,cols=2)
        t.rows[0].cells[0].text="Item";t.rows[0].cells[1].text="Entry"
        def add(key,value):
            cells=t.add_row().cells;cells[0].text=key;cells[1].text=value
        add("Version Number","2.0")
        def inspect():
            buffer=BytesIO();d.save(buffer);raw=buffer.getvalue()
            with TemporaryDirectory() as tmp:
                p=Path(tmp)/"kit.zip"
                with ZipFile(p,"w") as z:register(z,"TEST-123",raw)
                return preview_pair(StudyCatalog(p),raw)
        with self.assertRaises(ValueError):inspect()
        t.rows[1].cells[1].text="1.0"; add("Sponsor Protocol Identifier","TEST-123")
        self.assertTrue(inspect()["cover_identity_verified"])
