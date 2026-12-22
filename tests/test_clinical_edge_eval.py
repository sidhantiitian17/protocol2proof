import copy
import json
import unittest
from protocol2proof import demo, clinical_edge_eval as ev
from protocol2proof.blind_validation import digest


class EdgeReview(unittest.TestCase):
    def setUp(self):
        self.raw = json.dumps(demo.protocol()).encode()
        self.lib = demo.library()
        self.pack = ev.prepare(self.raw, self.lib)
        self.pin = digest(self.pack)

    def ballot(self, name):
        ballot = ev.ballot(self.pack, self.pin, name)
        for row in ballot['rows']:
            o = next(o for o in self.pack['obligations'] if o['id']==row['obligation'])
            row.update(disposition='unknown', evidence=[o['evidence'][0]], reason='Synthetic exercise only')
        return ballot

    def settle(self, a, b, decisions=()):
        return ev.settle(self.pack,self.pin,a,digest(a),b,digest(b),'third',list(decisions))

    def test_freeze_unfiltered_source_universe(self):
        self.assertEqual(set(self.pack['targets']), set(ev.FAMILIES))
        self.assertEqual(len(self.ballot('first')['rows']), 4*5)
        self.assertNotIn('candidate_ids', json.dumps(self.pack))
        with self.assertRaises(ValueError): ev.ballot(self.pack,'unfrozen','a')

    def test_adj_and_scoring_separate_unknown_from_error(self):
        a,b=self.ballot('first'),self.ballot('second')
        r=next(r for r in a['rows'] if r['family']=='field')
        target=next(iter(self.pack['targets']['field'].values()))
        r.update(disposition='classified', choices={target['key']:{'state':'required','evidence':[target['evidence'][0]]}})
        with self.assertRaises(ValueError): self.settle(a,b)
        final=self.settle(a,b,[r])
        predicted={f:set() for f in ev.FAMILIES}
        m=ev.score(self.pack,self.pin,final,digest(final),predicted)
        self.assertEqual(m['families']['field']['required_recall'],0)
        self.assertIsNone(m['families']['field']['selective_precision'])
        predicted['field'].add((r['obligation'],target['key']))
        m=ev.score(self.pack,self.pin,final,digest(final),predicted)
        self.assertEqual(m['families']['field']['required_recall'],1)
        self.assertEqual(m['families']['field']['selective_precision'],1)
        self.assertFalse(m['clinical_signoff'])
        self.assertEqual(m['families']['field']['unknown_tasks'],3)

    def test_foreign_or_empty_cites_missing_rows_self_review_rejected(self):
        a,b=self.ballot('first'),self.ballot('second')
        r=next(r for r in a['rows'] if r['family']=='field')
        key=next(iter(self.pack['targets']['field']))
        r.update(disposition='classified',choices={key:{'state':'excluded','evidence':['wrong ref']}})
        with self.assertRaises(ValueError): self.settle(a,b,[r])
        with self.assertRaises(ValueError): self.settle(b,copy.deepcopy(b))
        a=self.ballot('first');a['rows'].pop()
        with self.assertRaises(ValueError): self.settle(a,b)

    def test_predictions_from_real_compiler_exclude_suggestions(self):
        from protocol2proof.service import compile_study
        build=compile_study(json.loads(self.raw),self.lib)
        out=ev.predictions(self.pack,build)
        self.assertTrue(out['field'])
        self.assertTrue(out['vendor'])
        self.assertFalse(out['sdtm'])
        self.assertTrue(all(k in self.pack['targets']['field'] for _,k in out['field']))

    def test_audit_none_applicable_unresolved_claim_is_known_false_positive(self):
        a,b=self.ballot('first'),self.ballot('second')
        row=next(r for r in a['rows'] if r['family']=='field')
        for ballot in (a,b):
            next(r for r in ballot['rows'] if r['family']=='field')['disposition']='none_applicable'
        ref=self.settle(a,b)
        pred={f:set() for f in ev.FAMILIES}
        pred['field'].add((row['obligation'],'unresolved:bad'))
        m=ev.score(self.pack,self.pin,ref,digest(ref),pred)['families']['field']
        self.assertEqual((m['excluded_emitted'],m['unjudged_emitted'],m['selective_precision']),(1,0,0.0))

    def test_audit_source_scope_visible_without_model_decisions(self):
        lib=copy.deepcopy(self.lib)
        t=lib['vendor_tests'][0]
        t.update(study_id='STUDY-X',encounter_id='V9',test_code='QUALIFIER',condition='fasting',
                 suggested_decision='leak',reviewer_note='leak')
        p=ev.prepare(self.raw,lib)
        target=next(iter(p['targets']['vendor'].values()))
        for k in ('study_id','encounter_id','test_code','condition'):
            self.assertEqual(target[k],t[k])
        self.assertIn('evidence',target)
        self.assertNotIn('reviewer_note',target)
        self.assertNotIn('suggested_decision',target)
        ob=p['obligations'][0]
        for key in ('instance_id','test_code','domain','route','route_evidence','condition_scopes','window_before'):
            self.assertIn(key,ob)
        self.assertTrue(ob['evidence'])

    def test_audit_rehashed_reference_missing_provenance_refused(self):
        ref=self.settle(self.ballot('first'),self.ballot('second'))
        pred={f:set() for f in ev.FAMILIES}
        for name,value in [('ballot_sha256',[]),('ballot_sha256',['x','y']),('reviewers',['a','A']),
                    ('adjudicator','first'),('disagreements',-1),('clinical_signoff',True)]:
            with self.subTest(name=name,value=value):
                forged={**ref,name:value}
                with self.assertRaises(ValueError):ev.score(self.pack,self.pin,forged,digest(forged),pred)
