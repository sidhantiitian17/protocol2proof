import unittest
from protocol2proof.collation_diagnostic import score_collation
from protocol2proof.recall_dev import canonical,digest

def cell(**kw):
    return dict(dict(design_id="DESIGN",activity_id="ACT",form_oid="TEST.FORM",axis="scheduled",
                     encounter_id="VISIT",occurrence_id="INST",condition_ids=[],state="positive"),**kw)

def run(p,g,alter=None):
    identity=dict(study="SYNTH",version="1.0",source_sha256="a"*64)
    p=canonical(dict(schema="collation-cells/1",role="prediction",cells=p,**identity))
    g=canonical(dict(schema="collation-cells/1",role="reference",cells=g,**identity))
    r=dict(schema="collation-reference-receipt/1",reference_sha256=digest(g),positive_count=len(__import__('json').loads(g)['cells']),**identity)
    receipt=canonical(r)
    return score_collation(p,g,receipt,prediction_sha256=digest(p),receipt_sha256=digest(receipt),expected_source_sha256="b"*64 if alter else "a"*64)

class Tests(unittest.TestCase):
    def test_exact_accounting_with_repeats_conditions_and_pending(self):
        out=run([cell(),cell(occurrence_id="INST2",state="pending"),cell(condition_ids=["ONLY"])],
                [cell(),cell(occurrence_id="INST2"),cell(condition_ids=["OTHER"])])
        self.assertEqual((out["tp"],out["fp"],out["fn"],out["pending"]),(1,1,2,1))
        self.assertEqual(out["expert_review"],"pending")

    def test_duplicate_blank_and_ambiguity_refuse(self):
        for row in (cell(),cell(form_oid=""),cell(occurrence_id=None),cell(state="ambiguous"),cell(condition_ids=["C","C"])):
            with self.subTest(row=row), self.assertRaises(ValueError):run([cell(),row],[cell()])

    def test_valid_log_does_not_overlap_scheduled(self):
        out=run([cell(axis="logs",encounter_id=None,occurrence_id=None)],[cell()])
        self.assertEqual((out["tp"],out["fp"],out["fn"]),(0,1,1))

    def test_source_pin_mismatch(self):
        with self.assertRaises(ValueError):run([cell()],[cell()],alter=True)


class WorkbookTests(unittest.TestCase):
    def test_practical_long_format_repeated_occurrence_and_local_new_refused(self):
        from io import BytesIO
        from openpyxl import Workbook
        from protocol2proof.collation_xlsx import normalize_workbook, COLUMNS
        workbook=Workbook()
        metadata=workbook.active; metadata.title="Identity"
        metadata.append(["study","version","source_sha256","role"])
        metadata.append(["SYNTH","1.0","a"*64,"prediction"])
        matrix=workbook.create_sheet("Cells");matrix.append(COLUMNS)
        for occurrence in ("INST1","INST2"):
            matrix.append(["DESIGN","ACT","TEST.FORM","scheduled","VISIT",occurrence,"[]","positive"])
        def normalize():
            b=BytesIO();workbook.save(b);raw=b.getvalue()
            return normalize_workbook(raw,expected_workbook_sha256=digest(raw),expected_source_sha256="a"*64)
        self.assertEqual(len(__import__('json').loads(normalize())["cells"]),2)
        matrix["C2"]="proposed-form-one"
        matrix["C3"]="proposed-form-two"
        with self.assertRaises(ValueError): normalize()
        matrix["H2"]="pending";matrix["H3"]="pending"
        self.assertEqual(len(__import__('json').loads(normalize())["cells"]),2)
        matrix["C2"]="=a"
        with self.assertRaises(ValueError): normalize()


class EmptyCohortTests(unittest.TestCase):
    def test_zero_positives_are_explicitly_not_scored(self):
        out=run([cell()],[])
        self.assertEqual(out["status"],"not_scored_no_reference_positives")
        self.assertEqual(out["fp"],1)
        self.assertIsNone(out["precision"])

    def test_export_dimension_cannot_mask_physical_false_positive(self):
        from io import BytesIO
        from openpyxl import Workbook
        from zipfile import ZipFile
        from protocol2proof.collation_xlsx import normalize_workbook,COLUMNS
        w=Workbook();sheet=w.active;sheet.title="Identity"
        sheet.append(["study","version","source_sha256","role"])
        sheet.append(["SYNTH","1.0","a"*64,"prediction"])
        cells=w.create_sheet("Cells");cells.append(COLUMNS)
        for oid in ["KNOWN","EXTRA"]:
            cells.append(["DESIGN","ACT",oid,"scheduled","VISIT","INST","[]","positive"])
        b=BytesIO();w.save(b)
        raw=b.getvalue()
        self.assertIn(b"EXTRA",normalize_workbook(raw,expected_workbook_sha256=digest(raw),expected_source_sha256="a"*64))
        dst=BytesIO()
        with ZipFile(b) as src, ZipFile(dst,"w") as target:
            for name in src.namelist():
                content=src.read(name)
                if name=="xl/worksheets/sheet2.xml":
                    self.assertIn(b'ref="A1:H3"', content)
                    content=content.replace(b'ref="A1:H3"',b'ref="A1:H2"')
                target.writestr(name,content)
        raw=dst.getvalue()
        with self.assertRaises(ValueError):
            normalize_workbook(raw,expected_workbook_sha256=digest(raw),expected_source_sha256="a"*64)
