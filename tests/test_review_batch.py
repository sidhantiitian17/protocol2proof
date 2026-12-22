import copy
import json
import unittest

from protocol2proof import clinical_edge_eval as edge, demo
from protocol2proof.blind_validation import digest
from protocol2proof.review_batch import pilot


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.pack = edge.prepare(json.dumps(demo.protocol()).encode(), demo.library())

    def test_batch_is_blind_source_bound_deterministic_and_subset_only(self):
        p = self.pack
        pilot_pack = pilot(p, digest(p), 2, 'locked-plan')
        self.assertEqual(pilot_pack, pilot(p, digest(p), 2, 'locked-plan'))
        audit = pilot_pack['pilot']
        self.assertEqual(audit['parent_sha256'], digest(p))
        self.assertEqual(audit['unselected_tasks'], 10)
        self.assertEqual(audit['independent_ballot_entries'], 20)
        a=edge.ballot(pilot_pack,digest(pilot_pack),'reviewer-a')
        b=edge.ballot(pilot_pack,digest(pilot_pack),'reviewer-b')
        for ballot in (a,b):
            for r in ballot['rows']:
                ob=next(o for o in pilot_pack['obligations'] if o['id']==r['obligation'])
                r.update(disposition='unknown',reason='Synthetic unresolved',evidence=ob['evidence'][:1])
        result=edge.settle(pilot_pack,digest(pilot_pack),a,digest(a),b,digest(b),'third',[])
        self.assertEqual(len(result['rows']), 10)
        self.assertFalse(result['clinical_signoff'])
        with self.assertRaises(ValueError):
            edge.settle(p,digest(p),a,digest(a),b,digest(b),'third',[])

    def test_repeated_source_pattern_does_not_generate_propagated_labels(self):
        p=copy.deepcopy(self.pack)
        ob=copy.deepcopy(p['obligations'][0]); ob['id']+='-replicate'
        p['obligations'].append(ob)
        plan=pilot(p,digest(p),99,'locked-plan')
        self.assertEqual(len(plan['obligations']),4)
        self.assertEqual(plan['pilot']['unselected_tasks'],5)
        self.assertEqual(plan['pilot']['labelled_tasks'],0)

    def test_mismatched_pin_bad_budget_and_thin_seed_refused(self):
        for pin,n,s in [('x',1,'fixed'),(digest(self.pack),0,'fixed'),(digest(self.pack),True,'fixed'),(digest(self.pack),2,'')]:
            with self.subTest(n=n,s=s), self.assertRaises(ValueError):
                pilot(self.pack,pin,n,s)
