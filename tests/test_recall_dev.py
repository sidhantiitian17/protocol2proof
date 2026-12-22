import unittest
from protocol2proof.recall_dev import StudyScope, reconstruct, parse_reference, fit_policy, freeze, run_fold


class RecallDevTest(unittest.TestCase):
    def setUp(self):
        self.scope=StudyScope("LAB-987","1.0")
        self.design={"activities":[{"id":"a","name":"Reagent inventory"}],
            "encounters":[{"id":"e1"},{"id":"e2"}],
            "scheduleTimelines":[{"instances":[{"id":"i1","encounterId":"e1","activityIds":["a"]}]},
                                 {"instances":[{"id":"i2","encounterId":"e2","activityIds":["a"]}]}]}
        self.doc={"study":{"name":"LAB-987","versions":[{"versionIdentifier":"1.0","studyDesigns":[self.design]}]}}
        self.library={"F":{"name":"Synthetic reagent", "is_log":True}}
        self.ref=[dict(id="F",kind="library",activities=["a"],cells=["LOGS"],study="LAB-987",version="1.0"),
                  dict(id="GOLD-Q",kind="new",activities=["a"],cells=["e1","e2","LOGS"],study="LAB-987",version="1.0")]

    def test_conditional_oracle_shows_spurious_ticks_and_residual_logs(self):
        out=reconstruct(self.scope,self.doc,self.ref,self.library,log_only=["F"])
        self.assertEqual(out["schedule_only"],{"tp":2,"fp":2,"fn":0})
        self.assertEqual(out["with_log_rules"],{"tp":3,"fp":0,"fn":1})
        self.design["scheduleTimelines"].pop()
        self.assertEqual(reconstruct(self.scope,self.doc,self.ref,self.library,log_only=["F"])["schedule_only"]["fn"],1)

    def test_parser_fails_closed(self):
        visits=[("FolderOID","USDM Encounter ID"),("A","e1"),("B","e2"),("LOGS",None)]
        matrix=[("FormOID","FormName","A","B","LOGS","Source Activity IDs"),("F","s","X",None,"X","a")]
        self.assertEqual(parse_reference(self.scope,visits,matrix,self.library)[0]["cells"],["e1","LOGS"])
        for broken in [[matrix[0],("F","s","?",None,"X","a")],matrix+[matrix[1]]]:
            with self.assertRaises(ValueError):
                parse_reference(self.scope,visits,broken,self.library)
        with self.assertRaises(ValueError):
            parse_reference(self.scope,visits+[("C","e1")],matrix,self.library)

    def test_fold_fit_never_trains_on_same_study_or_new_form_ids(self):
        other=StudyScope("OTHER-123","2.0")
        with self.assertRaises(ValueError): fit_policy(self.scope,self.scope,self.doc,self.ref,self.library)
        policy=fit_policy(self.scope,other,self.doc,self.ref,self.library)
        self.assertNotIn("GOLD-Q",str(policy))
        self.assertNotIn("Reagent inventory",policy["bundles"]) # training New + library mixed: abstain
        self.assertEqual(policy["log_only"],["F"])

    def test_prediction_frozen_before_evaluation(self):
        events=[]
        def build():
            events.append("predict")
            return [{"id":"L","kind":"library","activities":["a"],"cells":["e1"]}]
        def target():
            events.append("target")
            return [{"id":"L","kind":"library","activities":["a"],"cells":["e1"]}]
        result=run_fold(self.scope,build,target)
        self.assertEqual(events,["predict","target"])
        self.assertEqual(result["scores"]["exact_oid"]["tp"],1)
        self.assertEqual(result["prediction_sha256"],freeze(build())[1])

class EdgeMeasuresTest(unittest.TestCase):
    def test_library_row_coverage_is_not_top_one_or_bundle_recall(self):
        from protocol2proof.recall_dev import linkage_measures
        def row(oid,activities): return dict(id=oid,kind="library",activities=activities)
        ref=[row("F",["a","b"]),row("G",["a"]),row("H",["c"])]
        pred=[row("F",["a","b"]),row("H",["b"])]
        out=linkage_measures(pred,ref)
        self.assertEqual((out["rows_with_correct_edge"],out["reference_library_rows"]),(1,3))
        self.assertEqual(out["edges"],{"tp":2,"fp":1,"fn":2})
        self.assertEqual(out["single_choice_exact"],{"correct":0,"eligible_activities":2})
        self.assertEqual(out["bundle_exact"],{"correct":0,"eligible_activities":1})

class ReviewUnionTest(unittest.TestCase):
    def test_known_form_for_same_activity_suppresses_duplicate_new_hypothesis(self):
        from protocol2proof.recall_dev import combine_review
        base=[dict(id="L",kind="library",activities=["a"],cells=["e1"],provenance=[],study="S",version="1")]
        novel=dict(id="local-x",kind="proposed_new",activities=["a"],cells=["e2"],pending=["LOGS"])
        self.assertEqual(combine_review(base,[novel]),base)
        self.assertEqual(combine_review(base,[dict(novel,activities=["b"])])[1]["id"],"local-x")
        # Caller inputs remain untouched even when same-OID rows merge.
        out=combine_review(base,[dict(id="L",kind="library",activities=["a"],cells=["e2"],pending=["e1"])])
        self.assertEqual(out[0]["cells"],["e1","e2"])
        self.assertEqual(out[0]["pending"],[])
        self.assertEqual(base[0]["cells"],["e1"])

class PendingEdgeTest(unittest.TestCase):
    def test_pending_witness_on_otherwise_emitted_form_cannot_earn_activity_credit(self):
        from protocol2proof.recall_dev import linkage_measures
        pred=[dict(id="F",kind="library",activities=["a","b"],cells=["e1"],
            provenance=[{"activity_id":"a","emitted":["e1"]},{"activity_id":"b","emitted":[]}])]
        gold=[dict(id="F",kind="library",activities=["a","b"],cells=["e1"])]
        self.assertEqual(linkage_measures(pred,gold)["edges"],{"tp":1,"fp":0,"fn":1})

class SourceWitnessTest(unittest.TestCase):
    def test_local_id_alone_cannot_authorize_a_new_visit_alignment(self):
        from protocol2proof.recall_dev import validate_new_witnesses
        scope=StudyScope("S","1")
        d={"id":"D","activities":[{"id":"A"}],"encounters":[{"id":"E"}],
           "scheduleTimelines":[{"id":"T","instances":[{"id":"I","encounterId":"E","activityIds":["A"]}]}]}
        doc={"study":{"name":"S","versions":[{"versionIdentifier":"1","studyDesigns":[d]}]}}
        prefix="/study/versions/0/studyDesigns/0/"
        witness=dict(design_id="D",timeline_id="T",instance_id="I",activity_id="A",encounter_id="E",
                     emitted=["E"],evidence=[prefix+"activities/0",prefix+"scheduleTimelines/0/instances/0"])
        r=dict(id="proposal",kind="proposed_new",activities=["A"],cells=["E"],pending=["LOGS"],provenance=[witness])
        validate_new_witnesses(scope,doc,[r])
        for edit in [dict(evidence=[]),dict(activity_id="OTHER"),dict(timeline_id="U"),dict(encounter_id="Z"),dict(emitted=["LOGS"])]:
            with self.assertRaises(ValueError): validate_new_witnesses(scope,doc,[dict(r,provenance=[dict(witness,**edit)])])

class ManifestTest(unittest.TestCase):
    def test_private_cohort_pins_exact_sample_and_denominators_before_execution(self):
        from protocol2proof.recall_dev import parse_cohort, canonical, digest
        sample=lambda s:dict(study=s,version="1.0",positive_cells=5,reference_sha256="1"*64)
        x=dict(studies=[sample("SYN-100"),sample("SYN-200")],oracle_log_only=["SYNTH-LOG"])
        raw=canonical(x); rows,policy=parse_cohort(raw,digest(raw))
        self.assertEqual([r.scope.study for r in rows],["SYN-100","SYN-200"])
        self.assertEqual(policy,["SYNTH-LOG"])
        for bad in [dict(x,studies=[sample("SYN-100")]*2),dict(x,studies=[dict(sample("SYN-100"),study="../PRIVATE"),sample("SYN-200")]),
                    dict(x,studies=[dict(sample("SYN-100"),reference_sha256="unpinned"),sample("SYN-200")])]:
            blob=canonical(bad)
            with self.assertRaises(ValueError):parse_cohort(blob,digest(blob))
        with self.assertRaises(ValueError):parse_cohort(raw,"0"*64)
