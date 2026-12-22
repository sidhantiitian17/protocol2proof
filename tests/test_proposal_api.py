import test_shared_workbench as existing
ORIGIN=existing.ORIGIN
import unittest
class ProposalTests(unittest.TestCase):
    setUp=existing.WorkspaceReview.setUp
    login=existing.WorkspaceReview.login
    client=existing.WorkspaceReview.client
    def test_review_is_individual_server_bound_and_isolated(self):
        c,h=self.login();v,vh=self.login('two');b,bh=self.login('three')
        base='/shared/lantern/1/'
        r=c.get(base+'proposals'); self.assertEqual(r.status_code,200)
        row=next(r for r in r.json()['proposals'] if r['can_approve'])
        pay={k:row[k] for k in ('activity_id','revision','proposal_sha256')}
        pay.update(state='approved',reason='Checked the cited metadata.')
        path=base+'proposal-decision'
        self.assertEqual(v.post(path,json=pay,headers=vh).status_code,403)
        self.assertEqual(c.post(path,json=dict(pay,reviewer='forged'),headers=h).status_code,400)
        self.assertEqual(c.post(path,json=pay,headers=h).status_code,200)
        self.assertEqual(c.post(path,json=pay,headers=h).status_code,409)
        snap=c.get(base+'decision-snapshot').json()['snapshot']
        self.assertEqual([r['reviewer'] for r in snap['decisions'] if r['state']=='approved'],['one'])
        self.assertFalse(any(r['state']=='approved' for r in b.get(base+'decision-snapshot').json()['snapshot']['decisions']))
    def test_empty_snapshot_exports_no_unapproved_rows_and_stale_pin_refused(self):
        c,h=self.login(); base='/shared/lantern/1/'
        snap=c.get(base+'decision-snapshot').json()
        self.assertEqual(c.get(base+'approved-artifacts',params={'snapshot_sha256':'0'*64,'preview':'true'}).status_code,409)
        r=c.get(base+'approved-artifacts',params={'snapshot_sha256':snap['sha256'],'preview':'true'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(r.json()['artifacts']),8)
        self.assertFalse(any(r.json()['artifacts'].values()))
    def test_activity_and_technical_approval_are_separate(self):
        c,h=self.login();base='/shared/lantern/1/'
        prop=next(r for r in c.get(base+'proposals').json()['proposals'] if r['can_approve'])
        pay={k:prop[k] for k in ('activity_id','revision','proposal_sha256')}
        self.assertEqual(c.post(base+'proposal-decision',json=dict(pay,state='approved',reason='Individual synthetic packet'),headers=h).status_code,200)
        def exp():
            pin=c.get(base+'decision-snapshot').json()['sha256']
            return c.get(base+'approved-artifacts',params={'snapshot_sha256':pin,'preview':'true'}).json()
        self.assertFalse(any(exp()['artifacts'].values()))
        q=c.get(base+'queue').json()
        item=next(r for r in q['rows'] if r['family']=='ecrf' and not r['blockers'] and r['preview'].get('form_oid') in prop['forms'])
        body={k:item[k] for k in ('row_id','family','expected_token')}
        self.assertEqual(c.post(base+'decision',json=dict(body,build_id=q['build_id'],decision='accept',reason='Technical source review'),headers=h).status_code,200)
        self.assertTrue(exp()['artifacts']['ecrf'])
