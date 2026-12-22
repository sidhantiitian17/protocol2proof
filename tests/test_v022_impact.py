import unittest
from protocol2proof import draft_changes

class Comparison(unittest.TestCase):
    def test_full_summary_keeps_status_and_removed_aspect(self):
        unchanged=("Visits","v","Start",{})
        old=("Visits","w","End",{"scope":"restricted"})
        new=("Visits","w","End",{})
        rows=draft_changes.compare([unchanged,old],[unchanged,new],include_unchanged=True)
        self.assertEqual([x["change"] for x in rows],["unchanged","modified"])
        self.assertEqual(rows[1]["before"],"restricted")

    def test_library_fields_scoped_by_form_and_duplicate_identity_is_unresolved(self):
        from protocol2proof.draft_compare import compare
        field=lambda f,q:{"FormOID":f,"FieldOID":"X","Question Text":q,"Classification":"Reused"}
        tables=lambda rows:{"Fields":([],rows)}
        parts={r["part"]:r for r in compare(tables([field("A","first"),field("B","second"),field("B","second again")]),
                                           tables([field("A","first"),field("B","second")]))["parts"]}
        row=parts["Library fields"]
        self.assertEqual(row["shared"],["first"])
        self.assertTrue(row["ambiguous"])

    def test_new_form_name_does_not_identify_same_study_form(self):
        from protocol2proof.draft_compare import compare
        tables=lambda oid:{"Forms":([],[dict(FormOID=oid,FormName="Diary",Classification="New")])}
        row=next(p for p in compare(tables("A"),tables("B"))["parts"] if p["part"]=="New forms")
        self.assertFalse(row["shared"]);self.assertEqual(row["left"],["Diary"]);self.assertEqual(row["right"],["Diary"])

    def test_repeated_field_identity_cannot_imply_unique_amendment(self):
        rows=lambda q:{"Fields":([], [{"FormOID":"A","FieldOID":"X","Question Text":"same"},
                                      {"FormOID":"A","FieldOID":"X","Question Text":q}]), "Visits":([],[])}
        delta,=draft_changes.output_changes(rows("prior"), rows("next"), {})
        self.assertEqual((delta["added"],delta["removed"],delta["changed"]),(1,1,0))

    def test_vendor_test_code_does_not_identify_specimen_and_case_sensitive_units(self):
        from protocol2proof.draft_compare import compare
        row=dict(DTAID="D",VendorTestCode="Z",ConceptID="X",ConceptName="Zinc",Specimen="serum",ReportedUnit="mU",Route="central")
        for change in ({"Specimen":"urine"},{"ReportedUnit":"MU"},{"Specimen":None},{"Route":"local"},{"Route":None}):
            datasets=lambda r:{"DTA_Concepts":([], [r])}
            out=next(p for p in compare(datasets(row),datasets({**row,**change}))["parts"] if p["part"]=="Vendor tests")
            self.assertFalse(out["shared"])
        out=next(p for p in compare(datasets(row),datasets(row))["parts"] if p["part"]=="Vendor tests")
        self.assertEqual(out["shared"],["Zinc"])
