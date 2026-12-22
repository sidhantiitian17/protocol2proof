import copy
import json
import unittest

from protocol2proof import candidate_adjudication as a
from protocol2proof.blind_validation import digest


class CandidateReviewTests(unittest.TestCase):
    def setUp(self):
        self.sources,self.frame=a.demo_inputs()
        self.pack,self.audit=a.issue(self.sources,self.frame,60,'seed')
        self.bs,self.j=a.demo_votes(self.pack)

    def evaluate(self):
        return a.evaluate(self.pack,digest(self.pack),self.bs,list(map(digest,self.bs)),self.j,digest(self.j))

    def test_full_workflow_roundtrip(self):
        r=self.evaluate()
        self.assertEqual(r['selected'],60)
        self.assertEqual(r['expert_verified'],0)
        self.assertGreater(r['disagreements'],0)
        self.assertTrue(all(v['n'] for v in r['by_family'].values()))
        self.assertEqual(sum(v['n'] for v in r['by_family'].values()),60)
        self.assertEqual(self.audit['excluded'],len(self.frame)-60)
        self.assertEqual(set(s['outcome'] for s in self.audit['strata']),set(a.OUTCOMES))
        for forbidden in ['matched_reference','emitted_unreferenced','confidenceBand','outcomeClass','target_key','generator']:
            self.assertNotIn(forbidden,json.dumps(self.pack))
        self.assertEqual(self.pack,a.issue(self.sources,list(reversed(self.frame)),60,'seed')[0])

    def test_bad_or_missing_cites_aliases_or_decisions_refuse(self):
        for fn in [lambda:self.bs[0]['rows'][0].update(evidence=['fake']),
                   lambda:self.bs[0]['rows'][0].update(reason=' '),
                   lambda:self.bs[1].update(reviewer=self.bs[0]['reviewer'].upper()),
                   lambda:self.j.update(decisions=[]),
                   lambda:self.j.update(decisions=self.j['decisions']*2),
                   lambda:self.bs[0]['attestation'].update(blinded=False)]:
            self.bs,self.j=a.demo_votes(self.pack)
            fn()
            with self.assertRaises(ValueError): self.evaluate()

    def test_stale_ballot_and_wrong_source_rejected(self):
        with self.assertRaises(ValueError):
            a.evaluate(self.pack,digest(self.pack),self.bs,['bad']*2,self.j,digest(self.j))
        self.frame[0]['sourcePack']='bad'
        with self.assertRaises(ValueError): a.issue(self.sources,self.frame,60,'seed')

    def test_explicit_refusal_of_sparse_universe_and_duplicate_cells(self):
        for frame,n in [(self.frame[:20],60),(self.frame,59),(self.frame+[self.frame[0]],60)]:
            with self.assertRaises(ValueError): a.issue(self.sources,frame,n,'seed')

    def test_known_kappa_and_degenerate_counts(self):
        c,i=a.RESPONSES[0],a.RESPONSES[2]
        x=[c]*5+[i]*5
        out=a.metrics(x,[i,c,c,c,c,c,i,i,i,i],x)
        self.assertAlmostEqual(out['kappa'],0.6)
        self.assertEqual(out['agreement'],0.8)
        self.assertIsNone(a.metrics([c]*20,[c]*20,[c]*20)['kappa'])
        self.assertIsNone(a.metrics(x[:5],x[:5],x[:5])['kappa'])
        unknown=[a.RESPONSES[-1]]*10
        self.assertIsNone(a.metrics(x,x,unknown)['acceptable_among_determinate']['wilson95'])
