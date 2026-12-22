import unittest
from protocol2proof.draft_lineage_scoped import lineage_graph

class Scoped(unittest.TestCase):
    def test_scoped_occurrence_and_ambiguous_target(self):
        v={"items":[{"key":"A","state":"suggested"}],"lineage":[{"Activity ID":"A","FormOID":"F","Review State":"Suggested","Protocol Source":"p"}],"tables":{n:([],rs) for n,rs in {"Occurrences":[{"Activity ID":"A","FormOID":"F","Timeline ID":"T","Instance ID":"I","Encounter ID":"V","Applicability":"Conditional","Source scope":"serum"},{"Activity ID":"B","FormOID":"F","Instance ID":"other"}],"Fields":[{"FormOID":"F","FieldOID":"x","SDTM Target Domain":"LB","SDTM Target Variable":"TEST","Target Resolution":"Exact library row; not approved"}],"SDTM_Variables":[{"Domain":"LB","Variable":"TEST"}]*2}.items()}}
        g=lineage_graph("s","1",v,activity_id="A")
        self.assertFalse(g["clinical_signoff"])
        self.assertEqual([e["target"] for e in g["edges"] if e["kind"]=="occurrence"],[["s","1","occurrence","A","F","T","I","V"]])
        self.assertFalse(any(e["kind"]=="sdtm_target" for e in g["edges"]))
        self.assertTrue(g["gaps"])
        self.assertFalse(lineage_graph("s","1",v,activity_id="A",scope="reviewed")["edges"])

    def test_distinct_specimens_and_exact_foreign_keys(self):
        rows={"DTA_Concepts":[{"DTAID":"L","ConceptName":"X","Specimen":s,"Source Activity IDs":a} for s,a in [("urine","B"),("blood","A")]],
              "EditChecks":[{"CRF Form OID":"F","Check ID":"C"}],"TestCases":[{"Check ID":"C","Case":"positive"}],
              "Endpoints":[{"Activity IDs":"A","Endpoint ID":"E"}],"DMP_Items":[{"Selected Because":"measures E","ItemID":"D","ReportID":"R"}],
              "ReviewReports":[{"ReportID":"R"}]}
        view={"items":[{"key":"A","state":"suggested"}],"tables":{k:([],v) for k,v in rows.items()},
              "lineage":[{"Activity ID":"A","FormOID":"F"}]}
        g=lineage_graph("s","1",view,activity_id="A")
        self.assertTrue({"vendor_test","edit_check","test_case","endpoint","dmp_item","report"} <= {e["kind"] for e in g["edges"]})
        vendor,=[e for e in g["edges"] if e["kind"]=="vendor_test"]
        self.assertIn("blood",vendor["target"]);self.assertNotIn("urine",str(vendor))
