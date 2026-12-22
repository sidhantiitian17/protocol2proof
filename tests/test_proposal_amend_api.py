import unittest
from test_shared_workbench import SharedEvidenceReview as _Fixture

class AmendmentApi(unittest.TestCase):
    setUp=_Fixture.setUp
    def test_scoped_comparison_does_not_transfer_approval(self):
        path='/shared/lantern/1/proposal-amendment/2'
        c=self.clients['owner']; h=self.headers['owner']
        for profile in ['reader','current']:
            self.assertEqual(self.clients[profile].get(path).status_code,403)
        self.assertEqual(c.get('/shared/lantern/2/proposal-amendment/1').status_code,400)
        base='/shared/lantern/1/'
        r=next(x for x in c.get(base+'proposals').json()['proposals'] if x['can_approve'])
        body={k:r[k] for k in ('activity_id','proposal_sha256','revision')}
        self.assertEqual(c.post(base+'proposal-decision',headers=h,json={**body,'state':'approved','reason':'Synthetic verification'}).status_code,200)
        out=c.get(path);self.assertEqual(out.status_code,200,out.text)
        self.assertEqual(out.json()['statuses'][r['activity_id']],'review_required')
        self.assertEqual(self.clients['other'].get(path).json()['statuses'][r['activity_id']],'not_previously_approved')
        self.assertTrue(all(x['state']=='pending' for x in c.get('/shared/lantern/2/proposals').json()['proposals']))
del _Fixture
