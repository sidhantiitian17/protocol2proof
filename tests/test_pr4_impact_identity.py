import unittest
from protocol2proof.draft_changes import compare, output_changes, facts


class Impact(unittest.TestCase):
    def test_order_and_cell_semantics(self):
        def tables(cols):
            return {"Visits": ([], [{"Visit": n, "FolderOID": f, "USDM Encounter ID": i} for f,i,n,_ in cols]),
                    "Form_by_Visit": ([], [{"FormOID": "F", **{f:v for f,_,_,v in cols}}])}
        a = tables([("F1","A","Day","X"),("F2","B","Day","MIXED")])
        b = tables([("F1","B","Day","MIXED"),("F2","A","Day","X")])
        self.assertEqual(output_changes(a,b,{}),[])
        for state in ("CONDITIONAL","MIXED"):
            b["Form_by_Visit"][1][0]["F2"] = state
            self.assertEqual(output_changes(a,b,{})[0]["changed"],1)

    def test_reject_duplicate_identity(self):
        row = ("Visits","E1","Repeat",{})
        with self.assertRaises(ValueError): compare([row,row],[row])

    def test_condition_and_endpoint_bindings(self):
        def src(key):
            return facts({"conditions":[{"id":"C","text":"same","appliesToIds":[key]}]},
                         {"scheduleTimelines":[],"activities":[],"objectives":[{"id":"O","endpoints":[{"id":"E","text":"test","measuredByActivityIds":key}]}]},lambda o:o,[])
        self.assertEqual({r["area"] for r in compare(src("A1"),src("A2"))},{"Conditions","Endpoints"})
