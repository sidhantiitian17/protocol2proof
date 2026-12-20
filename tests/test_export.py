"""Read back the independent, synthetic workbook as a spreadsheet consumer."""
from io import BytesIO
import json
import unittest
from openpyxl import load_workbook
from protocol2proof.export import build_workbook, export_filename

FAMILIES = ("eCRF", "CDASH", "Collation", "DTA", "Edit Checks", "DMP", "Reports", "SDTM")


def compiled():
    return {"study": {"study_id":"DEMO-17","version":"2"},
            "artifacts":{"dta":[{"id":"draft:#7", "obligation_ids":["obl:01"],
                                 "review_state":"pending", "classification":None,
                                 "vendor_code":None, "condition":"Repeat if instructed",
                                 "evidence":["fixture:/visit/5","fixture:/catalog/9"]}],
                         "warnings":["Catalogue match unresolved"]},
            "verification":{"ok":False,"draft_only":True,
                            "issues":[{"code":"GAP","family":"dta","row_id":"draft:#7",
                                       "obligation_id":"obl:01","expected":"linked mapping"}]}}


def book(r):
    return load_workbook(BytesIO(build_workbook(r)), data_only=False)


def rows(sheet):
    values=iter(sheet.values)
    keys=next(values)
    return [dict(zip(keys,row)) for row in values]


class ReviewWorkbook(unittest.TestCase):
    def test_all_families_manifest_nulls_and_empty_families(self):
        b=book(compiled())
        self.assertEqual(["Manifest", *FAMILIES, "Evidence", "Issues"], b.sheetnames)
        manifest={r["key"]:r["value"] for r in rows(b["Manifest"])}
        self.assertEqual(("DEMO-17","2","draft"),tuple(manifest[k] for k in ("study_id","version","mode")))
        self.assertIn("not",manifest["approval_notice"].lower())
        self.assertIn("prototype",manifest["template"].lower())
        self.assertEqual(0,manifest["rows:ecrf"])
        self.assertEqual(1,manifest["rows:dta"])
        self.assertEqual([],rows(b["eCRF"]))
        rec,=rows(b["DTA"])
        self.assertEqual(("draft:#7","pending",None,None),tuple(rec[k] for k in
                         ("id","review_state","classification","vendor_code")))
        self.assertEqual(["obl:01"],json.loads(rec["obligation_ids"]))
        self.assertTrue(all(s.sheet_state=="visible" for s in b))

    def test_individual_evidence_edges_and_both_issue_sources_preserved(self):
        b=book(compiled())
        self.assertEqual([("dta","draft:#7","fixture:/visit/5"),
                          ("dta","draft:#7","fixture:/catalog/9")],
                         [(r["family"],r["row_id"],r["pointer"]) for r in rows(b["Evidence"])])
        findings=rows(b["Issues"])
        self.assertEqual({"verification","warning"},{r["source"] for r in findings})
        v=next(r for r in findings if r["source"]=="verification")
        self.assertEqual(("GAP","dta","draft:#7","obl:01"),
                         tuple(v[k] for k in ("code","family","row_id","obligation_id")))
        self.assertIn("linked mapping",v["detail"])

    def test_compiler_output_preserves_exact_ids_family_by_family(self):
        from protocol2proof.service import compile_demo
        r=compile_demo(2)
        b=book(r)
        for family in FAMILIES:
            key=family.lower().replace(" ","_")
            self.assertEqual([x["id"] for x in r["artifacts"][key]],[x["id"] for x in rows(b[family])])

class SafeSerialization(unittest.TestCase):
    def test_formula_looking_strings_are_literal_in_headers_details_and_evidence(self):
        r=compiled()
        malicious='=HYPERLINK("https://example.invalid","click")'
        data=r["artifacts"]["dta"][0]
        data["id"]=malicious
        data[malicious]="@SUM(1)"
        data["evidence"]=["=1+1","+1-1","-4+6","@SUM(1)"]
        r["artifacts"]["warnings"]=[malicious]
        b=book(r)
        self.assertEqual(malicious,rows(b["DTA"])[0]["id"])
        self.assertEqual(data["evidence"],[x["pointer"] for x in rows(b["Evidence"])])
        for sheet in b:
            for line in sheet:
                for cell in line:
                    self.assertNotEqual("f",cell.data_type)
                    self.assertIsNone(cell.hyperlink)
                    if cell.value in (malicious,"@SUM(1)","=1+1"):
                        self.assertEqual("s",cell.data_type)

    def test_final_or_approved_mode_refused(self):
        for mode in ("approved","final","","DRAFT"):
            with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,"draft"):
                build_workbook(compiled(),mode=mode)

    def test_no_silent_excel_truncation(self):
        r=compiled()
        r["artifacts"]["dta"][0]["condition"]="x"*32768
        with self.assertRaisesRegex(ValueError,"limit"):
            build_workbook(r)

    def test_no_ambiguous_concatenation_of_malformed_evidence(self):
        r=compiled()
        r["artifacts"]["dta"][0]["evidence"]="fixture:/one-pointer-not-an-array"
        with self.assertRaisesRegex(ValueError,"evidence"):
            build_workbook(r)

    def test_filename_has_study_version_but_no_path_or_control_characters(self):
        r=compiled()
        self.assertEqual("protocol2proof-DEMO-17-v2-draft.xlsx",export_filename(r))
        r["study"].update(study_id="../../Windows/CON\n",version=":/.")
        name=export_filename(r)
        self.assertRegex(name,r"\A[A-Za-z0-9_-]+[.]xlsx\Z")
        self.assertLess(len(name),120)
