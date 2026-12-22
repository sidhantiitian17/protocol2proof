import unittest
from test_candidate_matrix import fixture
from protocol2proof.candidate_matrix import build_candidate_decision_trace, build_candidate_matrix


def trace(obs, forms):
    return build_candidate_decision_trace({"study_id":"DEMO","version":"1","obligations":obs},{"collection":forms})["rows"]


class DecisionTraceTests(unittest.TestCase):
    def test_only_actual_identity_tie_with_exact_slot_and_both_sources(self):
        ob, f=fixture()
        g=dict(f, form_oid="G", evidence=["cat:g"])
        wrong=dict(f, form_oid="H", encounter_ids=["other"])
        rows=trace([ob],[f,g,wrong])
        self.assertEqual([(r["form_oid"],r["encounter_id"]) for r in rows],[("F","E"),("G","E")])
        self.assertFalse(rows[0]["clinical_signoff"])
        w,=rows[1]["witnesses"]
        self.assertEqual(w["reason_code"],"AMBIGUOUS_FORM_IDENTITY")
        self.assertEqual(w["catalogue_evidence"],["cat:g"])
        self.assertIn("protocol:visit",w["source_evidence"])
        self.assertEqual([x["form_oid"] for x in w["contenders"]],["F","G"])

    def test_log_capability_not_evidence_of_required_usage(self):
        ob, f=fixture(); f["is_log"]=True
        rows=trace([ob],[f]); r,=rows
        self.assertEqual((r["encounter_id"],r["witnesses"][0]["reason_code"]),("LOGS","LOG_USAGE_NOT_EVIDENCED"))
        self.assertEqual(trace([ob],[dict(f,is_log=False)]),[])

    def test_trace_cannot_include_emitted_cell_or_invent_axes(self):
        a,f=fixture(); g=dict(f,form_oid="G",form_name="Violet density",form_keywords="")
        b=dict(a,id="O2",concept="Violet density",instance_id="I2",activity_name="Violet density")
        c=dict(a,id="O3",concept="Violet density",instance_id="I3")
        rows=trace([a,b,c],[f,g]); self.assertEqual(rows,[])
        for wrong in [dict(a,route="vendor"),dict(a,encounter_id=None),dict(a,evidence=[])]:
            self.assertEqual(trace([wrong],[f,dict(f,form_oid="G")]),[])

    def test_distinct_timeline_conditional_witnesses_preserved_without_duplicate_rows(self):
        a,f=fixture();b=dict(a,id="O2",timeline_id="T2",instance_id="I2",
            condition="only if eligible",condition_scopes=[{"text":"only if eligible","evidence":["p:condition"]}])
        rows=trace([a,b],[f,dict(f,form_oid="G")])
        self.assertEqual(len(rows),2)
        self.assertEqual([(w["timeline_id"],w["condition"]) for w in rows[0]["witnesses"]],
            [("T",None),("T2","only if eligible")])
        self.assertIn("p:condition",rows[0]["witnesses"][1]["source_evidence"])
