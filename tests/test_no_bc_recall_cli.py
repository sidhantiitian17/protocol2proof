import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from zipfile import ZipFile, ZipInfo

from docx import Document
from openpyxl import Workbook

from protocol2proof.recall_no_bc_cli import review_kit
from test_recall_matcher import design

PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
SOURCE = PREFIX+"SYNTH-010_USDM_v4_Protocol_V3.0_Amendment2.json"
DOCX = PREFIX+"SYNTH-010_Protocol_V3.0_Amendment2_ICH-M11.docx"
LIB = "Library/Library/Library_eCRF_Specification.xlsx"


def kit_fixture(path):
    document=design("Docetaxel administration")
    document["study"]["id"]="SYNTH-010"
    v=document["study"]["versions"][0]
    v["versionIdentifier"]="3.0"
    v["studyDesigns"][0]["activities"][0]["extensionAttributes"].extend([
        dict(url="https://nest3.0/usdm-ext/m11Section",valueString="12.2"),
        dict(url="https://nest3.0/usdm-ext/category",valueString="Trial intervention"),
    ])
    workbook=Workbook()
    s=workbook.active;s.title="Forms"
    s.append(["FormOID","FormName","Primary SDTM Domain","Keywords","IsLog"])
    s.append(["FORM-X","Treatment Exposure","EX","exposure","Yes"])
    workbook.create_sheet("Fields").append(["FormOID","Question Text"])
    xlsx=BytesIO();workbook.save(xlsx)
    companion=Document()
    for records in (
        [("Item","Entry"),("Sponsor Protocol Identifier","SYNTH-010"),("Version Number","3.0")],
        [("USDM activity ID","Activity"),("A","Docetaxel administration")],
    ):
        tbl=companion.add_table(rows=0,cols=2)
        for rec in records:
            for cell,value in zip(tbl.add_row().cells,rec):cell.text=value
    companion.add_heading("12.2 Current treatment",level=2)
    companion.add_paragraph("Docetaxel administration is recorded on the Treatment Exposure form.")
    docx=BytesIO();companion.save(docx)
    with ZipFile(path,"w") as z:
        z.writestr(SOURCE,json.dumps(document))
        z.writestr(DOCX,docx.getvalue())
        z.writestr(PREFIX+"SYNTH-010_Protocol_V3.0_ICH-M11.docx",b"UNPAIRED SOURCE DECOY")
        z.writestr(LIB,xlsx.getvalue())
        z.writestr("Collation Lists/Collation Lists/SYNTH-010_Collation_List.xlsx",b"MUST NOT READ")
        z.writestr("Library/Organiser Only.xlsx",b"MUST NOT READ")
    return document


class NoBCKitAdapter(unittest.TestCase):
    def test_selected_amendment_and_exact_allowed_member_reads(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"synthetic.zip"
            kit_fixture(path)
            before=hashlib.sha256(path.read_bytes()).hexdigest()
            orig=ZipFile.open;seen=[]
            def only_sources(z, name, *args, **kwargs):
                member=name.filename if isinstance(name,ZipInfo) else name
                if str(z.filename)==str(path):
                    self.assertIn(member,{SOURCE,DOCX,LIB})
                    seen.append(member)
                return orig(z,name,*args,**kwargs)
            with patch.object(ZipFile,"open",only_sources):
                r=review_kit(path,study="SYNTH-010",version="3.0")
            self.assertEqual(set(seen),{SOURCE,DOCX,LIB})
            self.assertEqual(r["counts"],dict(no_bc_activities=1,nominated_pending=1,unresolved_pending=0,undocumented=0))
            row,=r["items"]
            self.assertEqual(row["evidence_class"],"bound_m11_assignment")
            self.assertEqual(row["form_oid"],"FORM-X")
            self.assertTrue(row["catalogue_is_log_capable"])
            self.assertIsNone(row["study_log_applicability"])
            self.assertEqual(row["status"],"pending")
            self.assertNotIn("cells",row)
            self.assertFalse(r["clinical_signoff"])
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
            with self.assertRaises(ValueError):
                review_kit(path,study="SYNTH-010",version="2.0")
