"""Public HTTP integration: source revisions versus locally reviewed destination."""
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app


class RevisionCarry(unittest.TestCase):
    def setUp(self):
        self.c=TestClient(create_app()); self.addCleanup(self.c.close)

    def row(self,v):
        q=self.c.get('/api/queue',params={'version':v}).json()
        return q['build_id'],next(r for r in q['rows'] if r['family']=='ecrf' and r['preview']['encounter_id']=='intake')

    def vote(self,v,decision):
        build,row=self.row(v)
        body={k:row[k] for k in ('family','row_id','expected_token')}
        body.update(build_id=build,decision=decision,reason='Synthetic QA scenario',reviewer='QA')
        res=self.c.post('/api/decision',params={'version':v},json=body)
        self.assertEqual(res.status_code,200,res.text)

    def carry(self):
        res=self.c.post('/api/amend',params={'study':'lantern','version':'1','other_version':'2'},json={'confirm':True})
        self.assertEqual(res.status_code,200,res.text)
        return res.json()

    def test_revised_prior_decision_not_silently_preserved(self):
        self.vote('1','accept');self.carry();self.vote('1','reject');result=self.carry()
        state=self.row('2')[1]['state']
        self.assertFalse(result['preserved'] and state=='accepted','Claims preserved although latest source was rejected')
        self.assertTrue(state=='rejected' or result['stale'] or result['superseded'])

    def test_destination_own_review_is_never_overwritten(self):
        self.vote('1','accept');self.carry();self.vote('2','reject')
        result=self.carry();self.assertEqual(self.row('2')[1]['state'],'rejected')
        self.assertTrue(result['superseded'])

if __name__=='__main__': unittest.main()
