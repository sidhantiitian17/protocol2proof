import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from protocol2proof.narrative import intake, NarrativeError
from protocol2proof.narrative_bridge import preview

TEXT=b"Study ID: SYNTH-ASH\n\nVersion: 1.0\n\nThe site must record demo score at Intake."


def propose(raw=TEXT):
    reading=intake(raw,"txt")
    def selected(unit,value):
        row=reading["units"][unit]; start=row["quote"].index(value)
        return {"unit_id":row["id"],"locator":row["locator"],"quote_sha256":row["quote_sha256"],
                "start":start,"end":start+len(value),"text":value}
    return {"schema":"protocol2proof.narrative-mapping.v1","source_sha256":reading["source_sha256"],
            "study_id":selected(0,"SYNTH-ASH"),"version":selected(1,"1.0"),
            "items":[{"activity":selected(-1,"record demo score"),"concept":selected(-1,"demo score"),
                      "visit":selected(-1,"Intake")}]}


class ManualNarrativeDraft(unittest.TestCase):
    def test_all_fields_must_be_explicit_and_compiler_uses_only_cited_draft(self):
        res=preview(TEXT,"txt",propose())
        self.assertEqual(res["status"],"compiled_pending_review")
        self.assertFalse(res["clinical_approval"])
        self.assertEqual(res["source_sha256"],hashlib.sha256(TEXT).hexdigest())
        ledger=res["compiled"]["study"]
        self.assertEqual((ledger["study_id"],ledger["version"]),("SYNTH-ASH","1.0"))
        self.assertEqual(len(ledger["obligations"]),1)
        ob=ledger["obligations"][0]
        self.assertEqual((ob["activity_name"],ob["concept"],ob["visit_label"]),("record demo score","demo score","Intake"))
        self.assertIsNone(ob["target_day"])
        self.assertFalse(ob["test_code"])
        self.assertEqual(res["source_links"][0]["obligation_id"],ob["id"])
        self.assertTrue(all(r["review_state"]=="pending" for f,rows in res["compiled"]["artifacts"].items() if f!="warnings" for r in rows))
        self.assertIn("HUMAN_REVIEW_REQUIRED",res["compiled"]["readiness"]["blockers"])

    def test_wrong_pin_wrong_offset_wrong_quote_and_extra_field_fail_closed(self):
        for action in (lambda p:p.update(source_sha256="a"*64),lambda p:p["items"][0]["visit"].update(start=0),
                       lambda p:p["items"][0]["concept"].update(quote_sha256="b"*64),
                       lambda p:p["items"][0].update(target_day=1),lambda p:p["items"].append(p["items"][0])):
            p=propose();action(p)
            with self.assertRaises(NarrativeError):preview(TEXT,"txt",p)

    def test_unsupported_context_or_swapped_roles_cannot_generate_schedule(self):
        conditional=TEXT.replace(b"The site",b"Extension cohort only.\n\nThe site")
        res=preview(conditional,"txt",propose(conditional))
        self.assertEqual(res["status"],"scope_review_required");self.assertIsNone(res["compiled"])
        wrong=propose();row=wrong["items"][0];row["visit"],row["concept"]=row["concept"],row["visit"]
        self.assertIsNone(preview(TEXT,"txt",wrong)["structured_protocol"])
        forged=propose();forged["study_id"]=forged["items"][0]["concept"]
        with self.assertRaises(NarrativeError):preview(TEXT,"txt",forged)

    def test_cli_turns_real_source_and_author_selections_into_pending_draft(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"source.txt"; path.write_bytes(TEXT)
            selection=Path(d)/"choices.json";selection.write_text(json.dumps(propose()))
            p=subprocess.run([sys.executable,"-m","protocol2proof.narrative_bridge",str(path),"--proposal",str(selection)],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(len(json.loads(p.stdout)["compiled"]["study"]["obligations"]),1)

    def test_conflicting_study_or_version_headers_explicitly_refuse_compilation(self):
        for header,reason in [(b"Study ID: SYNTH-BIRCH","conflicting_study_id_headers"),
                              (b"Protocol Version: 2.0","conflicting_version_headers")]:
            raw=TEXT.replace(b"The site",header+b"\n\nThe site")
            result=preview(raw,"txt",propose(raw))
            self.assertEqual(result["status"],"scope_review_required")
            self.assertIsNone(result["compiled"])
            self.assertIn(reason,{i["reason"] for i in result["issues"]})

    def test_omitted_adjacent_qualifier_never_becomes_an_unconditional_compiled_row(self):
        raw = TEXT+b"\n\nThis rule is restricted to the extension group."
        base = propose()
        reading=intake(raw,"txt")
        for role in ("study_id","version"):base[role]["unit_id"]=reading["units"][0 if role=="study_id" else 1]["id"]
        for span in base["items"][0].values():span["unit_id"]=reading["units"][2]["id"]
        base["source_sha256"]=reading["source_sha256"]
        result=preview(raw,"txt",base)
        self.assertEqual(result["status"],"scope_review_required")
        self.assertIsNone(result["compiled"])

    def test_selectable_multipage_pdf_and_docx_feed_same_production_compiler(self):
        import io
        from docx import Document
        from pypdf import PdfWriter
        from pypdf.generic import (DictionaryObject, NameObject, DecodedStreamObject)
        paragraphs=TEXT.decode().split("\n\n")
        doc=Document()
        for paragraph in paragraphs:doc.add_paragraph(paragraph)
        d=io.BytesIO();doc.save(d)
        pdf=PdfWriter()
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        for paragraph in paragraphs:
            page=pdf.add_blank_page(500,800)
            stream=DecodedStreamObject();stream.set_data(("BT /F1 12 Tf 10 710 Td ("+paragraph+") Tj ET").encode())
            page[NameObject("/Contents")]=pdf._add_object(stream)
            page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        f=io.BytesIO();pdf.write(f)
        for fmt,raw in (("docx",d.getvalue()),("pdf",f.getvalue())):
            r=intake(raw,fmt);p=propose()
            for role,ix in (("study_id",0),("version",1)):
                p[role].update(unit_id=r["units"][ix]["id"],locator=r["units"][ix]["locator"])
            for span in p["items"][0].values():
                span.update(unit_id=r["units"][2]["id"],locator=r["units"][2]["locator"])
            p["source_sha256"]=r["source_sha256"]
            a=preview(raw,fmt,p)
            self.assertEqual(a["status"],"compiled_pending_review")
            self.assertEqual(a["compiled"]["study"]["obligations"][0]["visit_label"],"Intake")
