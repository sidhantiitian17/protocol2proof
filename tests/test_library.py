import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from openpyxl import Workbook

from protocol2proof.library import load_library, load_library_zip

def workbook(sheets):
    """Original, synthetic workbook rows; no sponsor-provided bytes."""
    out = io.BytesIO()
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        sheet = wb.create_sheet(name)
        for row in rows:
            sheet.append(row)
    wb.save(out)
    wb.close()
    return out.getvalue()


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def write(self, key, sheets):
        p=self.root/("Library_"+key+".xlsx")
        p.write_bytes(workbook(sheets))
        return p

    def test_form_field_exact_join_template_and_trace(self):
        self.write("eCRF_Specification",{
            "Forms":[["FormOID","FormName","IsLog","LibraryLevel"],["FA","Amber log","Yes","Custom"]],
            "Fields":[["FormOID","FieldOID","Short Question Text","Question Text","CDASH Variable","SDTM Target Domain","SDTM Target Variable","Codelist/Unit"],
                      ["FA","AMVAL","Amber value","Enter amber value","XYVAL","XY","XYVAL","AMB-UNIT"]]})
        self.write("CDASH_Metadata",{"Form_Templates":[
            ["Template","Field Name","Question Text","CDASH Variable","SDTM Target"],
            ["Amber log","Amber value","Enter amber value","XYVAL","XY.XYVAL"]]})
        lib=load_library(self.root)
        c,=lib["collection"]
        self.assertEqual(("FA","AMVAL",True,"XYVAL","XY.XYVAL"),tuple(c[k] for k in
                         ("form_oid","field_oid","is_log","cdash_variable","sdtm_target")))
        self.assertEqual(3,len(c["evidence"]))
        self.assertTrue(any("Form_Templates" in p and "2" in p for p in c["evidence"]))
        self.assertIsNone(c["unit"])  # codelist identifier is not unit evidence
        self.assertTrue(lib["collection_semantics_partial"])

    def test_read_only_exact_allowlisted_members_never_open_other_workbooks(self):
        p = self.root/"data.zip"
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("Library/Library/Library_Report_List.xlsx",workbook({
                "ReviewReports":[["ReportID","Report"],["R9","Amber trends"]]}))
            z.writestr("Protocols/private.xlsx",b"not an xlsx")
            z.writestr("Archive/Library_Report_List.xlsx",b"no")
        lib=load_library_zip(p)
        self.assertEqual(["R9"],[r["id"] for r in lib["reports"]])
        self.assertGreater(len(lib["diagnostics"]), 0)
