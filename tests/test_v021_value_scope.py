import unittest
from protocol2proof import draft_values as v
class Scope(unittest.TestCase):
    def test_history(self):
        s=v.ValueStore();s.add("S","1","R",[("x","a","basis")],expected_revision=0);s.add("S","2","R",[("x","b","basis")],expected_revision=0)
        self.assertEqual([h["value"] for h in s.history("S","1")],["a"])
    def test_date(self):
        g=dict(key="TS|SSTDTC",basis="a",field="Date",max=20,rule=v.FORMAT["date"][0],label="Date",format="date")
        with self.assertRaises(v.ValueRefused):v.check_values(dict(reviewer="R",values=[dict(key=g["key"],basis="a",value="2025-02-29")]),[g],[])
    def test_check_basis(self):
        self.assertNotEqual(v.check_basis({"Condition":"Only A"},scope=("S","1","A")),v.check_basis({"Condition":"Only B"},scope=("S","1","A")))
    def test_warning_remains_on_partial_specimen(self):
        t={"DTA_Summary":([], [{"DTAID":"D","Needs attention":"Test X: no library test code"}]),
           "DTA_Visit_Map":([], []),"DTA_Concepts":([], [{"DTAID":"D","ConceptName":"Test X","ConceptID":"C","VendorTestCode":v} for v in ["ABC","PENDING"]])}
        v._refresh_cards(t,{})
        self.assertIn("no library test code",t["DTA_Summary"][1][0]["Needs attention"])
    def test_cas(self):
        s=v.ValueStore();s.add("S","1","R",[("K","v","h")],expected_revision=0)
        with self.assertRaises(v.ValueRefused):s.add("S","1","R",[("K","w","h")],expected_revision=0)
    def test_exact_specimen_and_visit_identity(self):
        base={"DTAID":"D","ConceptName":"X","Specimen":"A"}
        a=v._key_of("DTA_Concepts",base)
        b=v._key_of("DTA_Concepts",{**base,"Specimen":"B"})
        self.assertNotEqual(a,b)
        row={"DTAID":"D","SponsorVisit":"Baseline","condition":"morning"}
        self.assertNotEqual(v._key_of("DTA_Visit_Map",row),v._key_of("DTA_Visit_Map",{**row,"condition":"evening"}))
    def test_wrong_version_field_design_not_emitted(self):
        tables={"Forms":([], [{"FormOID":"N","FormName":"New","Classification":"New"}]),"Fields":([],[]),"Codelists":([],[])}
        _,forms=v.design_forms(tables,[],scope=("S","1","A"))
        hist=[{"key":"FORM|N","basis":forms[0]["basis"],"reviewer":"Local","ts":"t","version":"1","value":'[["Q","text",[]]]'}]
        self.assertEqual(len(v.design_forms(tables,hist,scope=("S","1","A"))[0]["Fields"][1]),1)
        self.assertEqual(v.design_forms(tables,hist,scope=("S","3","A"))[0]["Fields"][1],[])
