import io
import unittest
from docx import Document
from protocol2proof.draft_document import DocumentRefused, read_document
from protocol2proof.ingest import load_protocol


def tables(mark="X", duplicate=False, missing=False, lab=()):
    result = [
      [["Item","Entry"],["Sponsor Protocol Identifier","DOC-901"],["Version Number","1.0"]],
      [["USDM Encounter ID","Visit","Window"],["V1","Baseline","Day 1 ± 2 days"]],
      [["USDM Activity ID","Activity","Biomedical concept(s)","Data source"],
       ["A1","Fictional amber specimen","Amber","Central laboratory (external)"]],
      [["Activity","Baseline"],["Epoch","Screening"],["Day / window","Day 1 ± 2 days"],
       ["Fictional amber specimen",mark]],
    ]
    if duplicate:result[-1].append(result[-1][-1])
    if missing:result[-2].append(["A2","Absent activity","","EDC"])
    if lab:result.append([["Panel","Parameter","Specimen","Reporting unit","Data source"],*lab])
    return result


def word(data):
    d=Document()
    for rows in data:
        t=d.add_table(rows=0,cols=len(rows[0]))
        for row in rows:
            for cell,value in zip(t.add_row().cells,row):cell.text=value
    f=io.BytesIO();d.save(f);return f.getvalue()


class DocumentGate(unittest.TestCase):
    def test_exact_rows_and_pending_route(self):
        doc,report=read_document(word(tables(lab=[
            ["Amber panel","Amber","Serum","synthetic-unit","Central laboratory (external)"]])))
        ledger=load_protocol(doc)
        row,=ledger["obligations"]
        self.assertEqual((row["activity_id"],row["encounter_id"],row["specimen"],row["unit"]),("A1","V1","Serum","synthetic-unit"))
        self.assertFalse(report["clinical_signoff"])
        self.assertTrue(report["source_sha256"])
    def test_unknown_condition_missing_or_duplicate_reject(self):
        for shape in (tables("X (a)"),tables("if eligible"),tables(duplicate=True),tables(missing=True),
                     tables(lab=[["P","Amber","Serum","u1","Central laboratory (external)"],
                                 ["P","Amber","Plasma","u2","Central laboratory (external)"]])):
            with self.assertRaises(DocumentRefused):read_document(word(shape))
    def test_tiny_ruled_pdf_same_draft_geometry(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        # Authored vector grid + builtin Helvetica: no image, fixture binary or
        # external font, and no optional PDF-generation dependency.
        w=PdfWriter()
        page=w.add_blank_page(900,900)
        font={k:NameObject(v) for k,v in {"/Type":"/Font","/Subtype":"/Type1","/BaseFont":"/Helvetica","/Encoding":"/WinAnsiEncoding"}.items()}
        N=NameObject
        page[N("/Resources")]=DictionaryObject({N("/Font"):DictionaryObject({N("/F1"):DictionaryObject({N(k):v for k,v in font.items()})})})
        commands=[]; y=850
        for rows in tables():
            columns=len(rows[0]); bottom=y-28*len(rows)
            for col in range(columns+1):
                x=40+col*200; commands.append(f"{x} {bottom} m {x} {y} l S")
            for n,row in enumerate(rows):
                top=y-28*n;commands.append(f"40 {top} m {40+columns*200} {top} l S")
                for c,text in enumerate(row):
                    safe=text.replace("\\","\\\\").replace("(","\\(").replace(")","\\)").replace("±","\\261")
                    commands.append(f"BT /F1 10 Tf {45+c*200} {top-16} Td ({safe}) Tj ET")
            commands.append(f"40 {bottom} m {40+columns*200} {bottom} l S")
            y=bottom-34
        content=DecodedStreamObject();content.set_data("\n".join(commands).encode("ascii"))
        page[N("/Contents")]=w._add_object(content)
        f=io.BytesIO();w.write(f)
        doc,report=read_document(f.getvalue())
        self.assertEqual(report["source"],"PDF")
        self.assertEqual(load_protocol(doc)["obligations"][0]["encounter_id"],"V1")

    def test_notes_refused_and_uninterpreted_endpoint_eligibility_never_invented(self):
        original=word(tables())
        for text in ("Notes: (a) For adults only. (a) For other participants.", "Footnote: (a) timing is conditional."):
            d=Document(io.BytesIO(original));d.add_paragraph(text)
            f=io.BytesIO();d.save(f)
            with self.assertRaises(DocumentRefused):read_document(f.getvalue())
        d=Document(io.BytesIO(original))
        d.add_heading("3.1 Objectives",level=2)
        d.add_paragraph("Endpoint (EP-01): Opposite endpoint description")
        table=d.add_table(rows=0,cols=3)
        for row in (("Objective ID","Endpoint ID","Endpoint"),("OBJ-1","EP-01","Reference measure")):
            for cell,text in zip(table.add_row().cells,row):cell.text=text
        d.add_heading("5.2 Inclusion",level=2)
        d.add_paragraph("EX-12 Not eligible")
        f=io.BytesIO();d.save(f)
        payload,report=read_document(f.getvalue())
        version=payload["study"]["versions"][0]
        self.assertNotIn("objectives",version["studyDesigns"][0])
        self.assertNotIn("eligibilityCriteria",version["studyDesigns"][0])
        self.assertIn("endpoints",report["notes"][1])

    def test_document_input_limit(self):
        with self.assertRaises(DocumentRefused):read_document(b"PK\x03\x04"+b"x"*(8<<20))

    def test_unbound_schedule_prose_and_exception_table_cannot_authorize_occurrences(self):
        original=word(tables())
        for paragraph in ("Collect Fictional amber specimen at Baseline only if subgroup eligibility is confirmed.",
                          "The schedule below applies to return participants."):
            d=Document(io.BytesIO(original));d.add_paragraph(paragraph)
            f=io.BytesIO();d.save(f)
            with self.assertRaises(DocumentRefused):read_document(f.getvalue())
        exception=[["Activity exception","Visit","Scope"],["Fictional amber specimen","Baseline","Cohort C"]]
        with self.assertRaises(DocumentRefused):read_document(word(tables()+[exception]))

class PartialWordEvidence(unittest.TestCase):
    @staticmethod
    def _save(doc):
        b=io.BytesIO();doc.save(b);return b.getvalue()

    @staticmethod
    def _toc(paragraph,instruction=r'TOC \o "1-2" \h \z \u'):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        for kind,val in (("begin",None),("instruction",instruction),("separate",None),
                         ("text","Cached contents are not evidence"),("end",None)):
            tag={"instruction":"instrText","text":"t"}.get(kind,"fldChar")
            element=OxmlElement("w:"+tag)
            if val is None:element.set(qn("w:fldCharType"),kind)
            else:element.text=val
            paragraph.add_run()._r.append(element)

    def test_partial_does_not_interpret_schedule_and_only_quotes_explicit_appendices(self):
        from protocol2proof.draft_document import inspect_partial_document
        data=tables("X if subgroup eligible")
        data[0][1][0]+=":"
        data[0][2][0]+=":"
        d=Document(io.BytesIO(word(data[:1])))
        self._toc(d.add_paragraph())
        d.add_heading("Appendix A · identifiers",level=1)
        for rows in data[1:]:
            t=d.add_table(rows=0,cols=len(rows[0]))
            for row in rows:
                for c,value in zip(t.add_row().cells,row):c.text=value
        d.add_paragraph("This schedule applies to a restricted cohort only.")
        raw=self._save(d)
        with self.assertRaises(DocumentRefused):read_document(raw)
        r=inspect_partial_document(raw)
        self.assertEqual((r["study"],r["version"]),("DOC-901","1.0"))
        self.assertFalse(r["confirmable"])
        self.assertEqual(r["coverage"],dict(visits=1,activities=1,tables=4,
            schedule_tables_uninterpreted=1,schedule_occurrences=0))
        evidence,=r["literal_schedule_cells"]
        self.assertEqual(evidence["raw_mark"],"X if subgroup eligible")
        self.assertEqual(evidence["state"],"observed_only")
        self.assertEqual((evidence["encounter_id"],evidence["activity_id"]),("V1","A1"))
        self.assertEqual(evidence["source_cell"],"document:table:4:row:4:col:2")
        self.assertEqual(r["schedule_shape"]["partial_or_unlinked_cells"],0)
        self.assertEqual([(x["kind"],x["id"],x["source_row"],x["section"]) for x in r["observations"]],[
            ("visit","V1","document:table:2:row:2","Appendix A · identifiers"),
            ("activity","A1","document:table:3:row:2","Appendix A · identifiers")])
        self.assertNotIn("Cached contents",str(r))
        self.assertNotIn("restricted cohort",str(r))
        self.assertTrue(r["pending"])
        self.assertNotIn("payload",r)

    def test_fail_closed_for_other_fields_in_cells_and_duplicate_identity(self):
        from protocol2proof.draft_document import inspect_partial_document
        for instruction,target in ((r'INCLUDETEXT "external.docx"',None),(None,(0,1,1))):
            d=Document(io.BytesIO(word(tables())))
            paragraph=d.add_paragraph() if target is None else d.tables[target[0]].cell(*target[1:]).paragraphs[0]
            if instruction is None:self._toc(paragraph)
            else:self._toc(paragraph,instruction)
            with self.assertRaises(DocumentRefused):inspect_partial_document(self._save(d))
        data=tables()
        data[0].append(["Sponsor Protocol Identifier:","DOC-902"])
        with self.assertRaises(DocumentRefused):inspect_partial_document(word(data))
        data=tables()
        data[2].append(["A1","Different source label","","EDC"])
        with self.assertRaises(DocumentRefused):inspect_partial_document(word(data))

    def test_bookmarks_are_inert_and_continuation_columns_are_not_positionally_guessed(self):
        from protocol2proof.draft_document import inspect_partial_document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        source=tables()
        source[-1][0][1]="Unregistered visit abbreviation"
        continuation=[["Activity","Baseline"],["Epoch","Later"],["Day / window","Day 9"],
                      ["Fictional amber specimen","(a)"]]
        d=Document(io.BytesIO(word(source+[continuation])))
        tbl=d.tables[0]._tbl
        for kind in ("bookmarkStart","bookmarkEnd"):
            el=OxmlElement("w:"+kind);el.set(qn("w:id"),"1")
            if kind=="bookmarkStart":el.set(qn("w:name"),"sourceAnchor")
            tbl.addprevious(el)
        report=inspect_partial_document(self._save(d))
        self.assertEqual(report["schedule_shape"]["unmerged_additional_tables"],1)
        one,two=report["literal_schedule_cells"]
        self.assertIsNone(one["encounter_id"])
        self.assertEqual(two["encounter_id"],"V1")
        self.assertEqual(two["raw_mark"],"(a)")
        self.assertEqual(report["schedule_shape"]["partial_or_unlinked_cells"],1)
        self.assertEqual(report["schedule_shape"]["non_literal_x_markers"],1)
        self.assertEqual(report["coverage"]["schedule_occurrences"],0)
