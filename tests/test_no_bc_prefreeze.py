import unittest
from test_activity_packet import source, FORMS
from protocol2proof.activity_packet import make_packet
from protocol2proof.recall_dev import StudyScope, canonical, digest

class PredictionLock(unittest.TestCase):
    def setUp(self):
        doc=source();s=StudyScope("SYN-100","1.0")
        self.packet=make_packet([(s,doc)],[],FORMS,prior_exposure=["synthetic"])
        self.prepared={(s.study,s.version):("D1",digest(canonical(doc)),[{"study":s.study,"version":s.version,"activity_id":"A1","emitted_forms":["NEW:A1"],"clinical_signoff":False,"qualified":False}])}
    def lock(self):
        from protocol2proof.activity_prefreeze import freeze_answers
        return freeze_answers(self.packet,self.prepared)
    def test_generic_new_is_not_named_and_does_not_guess_an_oid(self):
        a=self.lock()["answers"][0];self.assertEqual(a["decision"],"new_only");self.assertEqual(a["new_form_titles"],[])
    def test_no_dedup_across_studies_or_unknown_activities(self):
        rows=next(iter(self.prepared.values()))[2]
        for bad in (dict(rows[0],study="OTHER-200"),dict(rows[0],activity_id="A2"),dict(rows[0],emitted_forms=["NEW:A2"]),
                    dict(rows[0],emitted_forms=["L1","L1"]),dict(rows[0],emitted_forms=["unknown"])):
            with self.subTest(bad=bad):
                saved=rows[:];rows[:]=[bad]
                with self.assertRaises(ValueError):self.lock()
                rows[:]=saved
    def test_empty_is_pending_not_negative(self):
        next(iter(self.prepared.values()))[2][0]["emitted_forms"]=[]
        self.assertEqual(self.lock()["answers"][0]["decision"],"undetermined")
    def test_source_revision_mismatch_fails(self):
        k=next(iter(self.prepared));d,_,rows=self.prepared[k];self.prepared[k]=(d,"0"*64,rows)
        with self.assertRaises(ValueError):self.lock()

    def test_same_answers_but_changed_source_rule_get_distinct_seal(self):
        from protocol2proof.activity_prefreeze import attribution
        prep=self.prepared;d=next(iter(prep.values()))[2][0]
        d.update(tier="CITED",why="historical own/new form hypothesis")
        ans=self.lock();first=attribution(self.packet,prep,ans,"no-bc-plus")
        d.update(tier="NAME",why="historical containment of form-name words")
        second=attribution(self.packet,prep,self.lock(),"no-bc-plus")
        self.assertEqual(first["prediction_sha256"],second["prediction_sha256"])
        self.assertNotEqual(digest(canonical(first)),digest(canonical(second)))
        self.assertEqual(first["rows"][0]["rule"],"cited_new")
        self.assertEqual(first["rows"][0]["decision_sha256"],digest(canonical(ans["answers"][0])))
    def test_unknown_decision_rule_rejected_not_reported_as_a_known_gate(self):
        from protocol2proof.activity_prefreeze import attribution
        next(iter(self.prepared.values()))[2][0].update(tier="CITED",why="unrecognised synthetic reason")
        with self.assertRaises(ValueError):attribution(self.packet,self.prepared,self.lock(),"no-bc-plus")
    def test_same_oid_does_not_allow_another_matcher_catalogue(self):
        from protocol2proof.activity_prefreeze import verify_catalogue
        import copy
        fs=copy.deepcopy(FORMS);pin=digest(canonical(fs))
        self.assertEqual(verify_catalogue(self.packet,fs,pin),pin)
        fs["L1"]["keywords"]="changed source keywords"
        with self.assertRaises(ValueError):verify_catalogue(self.packet,fs,pin)
        fs["L1"]["name"]="changed name"
        with self.assertRaises(ValueError):verify_catalogue(self.packet,fs,digest(canonical(fs)))
