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

    def test_preserves_raw_metadata_with_resolvable_cells_without_creating_a_unit(self):
        self.write("eCRF_Specification", {"Forms":[["FormOID","FormName"],["F","Fixture"]],
                   "Fields":[["Codelist/Unit","FieldOID","Data Type","FormOID"],
                             ["A | B; mg?","X","numeric","F"]]})
        c,=load_library(self.root)["collection"]
        self.assertEqual(("numeric","A | B; mg?",None),
                         (c.get("data_type_raw"),c.get("codelist_unit_raw"),c["unit"]))
        self.assertEqual({"data_type_raw":"Library_eCRF_Specification.xlsx#Fields!C2",
                          "codelist_unit_raw":"Library_eCRF_Specification.xlsx#Fields!A2"},
                         c["field_metadata_evidence"])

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

    def test_vendor_requires_actual_test_registration_not_conversion_and_preserves_source(self):
        self.write("Data_Transfer_Agreement",{
           "2_DTA_Data_Type":[["DTAID","Source / Data Type"],["BLUE","Remote chemistry"]],
           "3_Biomedical_Concepts":[["DTAID","ConceptID","ConceptName","Specimen","VendorTestCode",
             "ReportedUnit","Dataset Specialization"],["BLUE","Z7","Blue assay","saliva","V-700","pmol",
             'LB: LBTESTCD = "BLU"']],
           "6c_Unit_Conversions":[["Linked Concept ID","Test Code"],["NOT-REGISTERED","UNLISTED"]]})
        v,=load_library(self.root)["vendor_tests"]
        self.assertEqual(("Z7","Blue assay","Remote chemistry","V-700","LB","BLU"),
                         tuple(v[k] for k in ("id","concept","source","vendor_code","domain","test_code")))
        self.assertEqual(2,len(v["evidence"]))

    def test_dmp_report_link_is_explicit_no_threshold_or_sdtm_approval_inferred(self):
        self.write("Data_Management_Plan",{"DMP_Items":[["ItemID","ReportID","Threshold/Range","PrimaryDomain"],
                ["I1","R2","widen a little","XY"],["I9",None,None,"XY"]]})
        self.write("SDTM_Metadata",{"Variables":[["Domain","Variable","Label / Description","Origin / Source / Method / Comment"],
                 ["XY","XYSCORE","Amber scale","Assigned | Sponsor | Special study reviewer"]]})
        cat = load_library(self.root)
        self.assertEqual(["R2", None], [r["report_id"] for r in cat["dmp"]])
        self.assertIsNone(cat["dmp"][0]["threshold"])
        self.assertIsNone(cat["dmp"][0]["concept"])
        self.assertFalse(cat["sdtm"][0]["approved"])
        self.assertEqual("XY.XYSCORE",cat["sdtm"][0]["id"])

    def test_edit_check_is_catalogue_text_not_executable_or_approved(self):
        self.write("Edit_Check_Specification",{"EditChecks":[
            ["Check ID","CRF Form OID","Target Field","Condition / Logic (Plain English)"],
            ["CK1","FA","A1","Compare after explicit reviewer approval"]]})
        check, = load_library(self.root)["edit_checks"]
        self.assertEqual(("CK1","FA","A1",False),
                         tuple(check[k] for k in ("id","form_oid","field_oid","approved")))

    def test_partial_catalogue_does_not_claim_new_or_synthesize_form(self):
        from protocol2proof.collection import build_collection
        res = build_collection({"study_id":"Synthetic","obligations":[{"id":"o","concept":"New-sounding",
                  "route":"edc","evidence":["synthetic:3"]}]},
                  {"collection_semantics_partial":True,"collection":[{"concept":"another"}]})
        self.assertIsNone(res["ecrf"][0]["classification"])
        self.assertFalse(res["collation"])
        self.assertIn("partial",res["warnings"][0].lower())

    def test_ambiguous_allowlisted_inputs_rejected(self):
        p = self.root/"archive.zip"
        with zipfile.ZipFile(p,"w") as z:
            for prefix in ("","Library/"):
                z.writestr(prefix+"Library_Report_List.xlsx",workbook({"ReviewReports":[["ReportID","Report"]]}))
        with self.assertRaisesRegex(ValueError,"Ambiguous"):
            load_library_zip(p)

    @staticmethod
    def proposal(ob=None, rows=None):
        from protocol2proof.collection import build_collection
        task=dict(id="o",route="EDC",activity_name="Record cobalt comfort",
                  concept="Cobalt comfort",description="Assess comfort",domain="QS",
                  encounter_id="v1",visit_label="Day 1",evidence=["prot:2"])
        if ob: task.update(ob)
        base=dict(id="COB.C1",form_oid="COB",field_oid="C1",question="When did it start?",
                  form_name="Cobalt comfort survey",form_description="Participant-reported comfort",
                  concept="Start date",domain="QS",route="EDC",evidence=["lib:5"],
                  library_level="local",is_log=False)
        cat=[dict(base,**r) for r in (rows or [{}])]
        return build_collection({"study_id":"SYNTHETIC","obligations":[task]},
                                {"collection":cat,"collection_semantics_partial":True})

    def test_source_grounded_candidate_is_a_proposal_not_a_reuse_or_field_mapping(self):
        out=self.proposal()
        row,=out["ecrf"]
        self.assertEqual((None,"pending",True,"COB",None),
            tuple(row[k] for k in ("classification","review_state","proposal_only","form_oid","field_oid")))
        self.assertIsNone(row["cdash_variable"])
        self.assertIsNone(row["sdtm_target"])
        self.assertIsNone(row["library_id"])
        self.assertTrue(row["candidate_forms"])
        self.assertEqual({"lib:5","prot:2"},set(row["evidence"]))
        form,=out["collation"]
        self.assertEqual((True,"COB",["Day 1"],[]),
                         tuple(form[k] for k in ("proposal_only","form_oid","axes","field_oids")))

    def test_grounded_candidate_does_not_override_known_clinical_or_route_conflict(self):
        for change, task in [({"domain":"LB"},{}),({"route":"vendor"},{}),
                             ({"specimen":"saliva"},{"specimen":"serum"}),
                             ({"route":"unknown"},{}),({"evidence":[]},{})]:
            with self.subTest(change=change):
                out=self.proposal(task,[change])
                self.assertFalse(out["collation"])
                self.assertIsNone(out["cdash"][0]["form_oid"])

    def test_tied_or_non_specific_form_names_stay_candidates_not_collated(self):
        for rows in [[{},{"id":"C2.C1","form_oid":"C2"}],
                     [{"form_name":"Study data","form_description":"Participant record"}]]:
            with self.subTest(rows=rows):
                out=self.proposal(rows=rows)
                self.assertFalse(out["collation"])
