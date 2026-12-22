import copy
import unittest

from test_ingest import example
from protocol2proof.occurrence_scope import build_occurrence_graph, check_occurrence_scope


def fixture():
    p = example()
    v = p['study']['versions'][0]
    d = v['studyDesigns'][0]
    d.update(epochs=[{'id':'p1'}, {'id':'p2'}], arms=[{'id':'arm'}],
             population={'id':'pop','cohorts':[{'id':'subset'}]},
             studyCells=[{'id':'cell','epochId':'p1','armId':'arm'}])
    t = d['scheduleTimelines'][0]
    t['instances'][0].update(epochId='p1', defaultConditionId='i2')
    t['instances'].append({'id':'i2','activityIds':[]})
    t2 = copy.deepcopy(t)
    t2['id']='u'
    t2['instances'][0]['epochId']='p2'
    d['scheduleTimelines'].append(t2)
    return p


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.p = fixture()
    def build(self):
        self.g = build_occurrence_graph(self.p)
        self.r = next(r for r in self.g['occurrences'].values() if r['timeline_id']=='t' and r['concept_id']=='c1')
    def check(self, scopes, digest=None):
        return check_occurrence_scope(self.g,self.r['id'],scopes,digest or self.g['source_sha256'])
    def test_local_epoch_and_condition(self):
        self.build()
        self.assertTrue(self.check({'epoch_id':'p1','condition_id':'co'}))
        self.assertFalse(self.check({'epoch_id':'p2'}))
        self.assertFalse(self.check({'condition_id':'i2'}))
        self.assertEqual(self.r['sequence']['id'],'i2')
    def test_context_does_not_grant(self):
        self.build()
        for axis,value in [('arm_id','arm'),('population_id','pop'),('cohort_id','subset')]:
            self.assertFalse(self.check({axis:value}))
        self.assertFalse(self.check({'epoch_id':'p1'},'wrong'))
        self.assertFalse(self.check({}))
    def test_conditions_require_unique_applicable_predicate(self):
        self.p['study']['versions'][0]['conditions'].append({'id':'other','appliesToIds':['a'],'text':'Except when applicable'})
        self.build()
        self.assertFalse(self.check({'condition_id':'co'}))
    def test_ambiguous_role_does_not_bind(self):
        t=self.p['study']['versions'][0]['studyDesigns'][0]['scheduleTimelines'][0]
        t['instances'][0]['defaultConditionId']='absent'
        self.build()
        self.assertIsNone(self.r['sequence'])
        self.assertFalse(self.check({'epoch_id':'p1'}))
        self.assertFalse(self.check({'condition_id':'absent'}))

    def test_unrecognized_direct_qualification_blocks_context_match(self):
        t=self.p['study']['versions'][0]['studyDesigns'][0]['scheduleTimelines'][0]
        t['instances'][0]['populationId']='pop'
        self.build()
        self.assertTrue(self.r['unresolved_scope'])
        self.assertFalse(self.check({'epoch_id':'p1'}))
