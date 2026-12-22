from copy import deepcopy
import unittest
from protocol2proof.demo import protocol,library
from protocol2proof.service import compile_demo
from protocol2proof.workflow import _envelope,_hash
from protocol2proof.review_generation import generate_reviewed_artifacts

class ReviewedLinkProjection(unittest.TestCase):
 def test_novel_reviewed_link_and_revoke_no_automatic_downstream(self):
    source=protocol(1)
    b=dict(compile_demo(), library=library())
    env=_envelope(b)
    strict={r.get('form_oid') for r in env['artifacts']['ecrf']}
    new=deepcopy(env['library']['collection'][0]); new['form_oid']='SYN-OTHER';new['id']='SYN.item'
    new['evidence']=['fixture:catalog/mapped-form']
    self.assertNotIn(new['form_oid'],strict)
    b['library']['collection'].append(new)
    ledger=b['study'];o=next(o for o in ledger['obligations'] if o['encounter_id'])
    dec=dict(activity_id=o['activity_id'],forms=[new['form_oid']],state='approved',reviewer='synthetic-rater',
        reason='Individually selected in synthetic test',revision=1,proposal_sha256='a'*64,source_refs=o['evidence'][:1])
    snap=dict(schema='decision-snapshot/1',source_sha256=_hash(source),study=ledger['study_id'],version=ledger['version'],decisions=[dec])
    technical=dict(schema='artifact-row-snapshot/1',build_id=_hash(_envelope(b)),rows=[])
    def project():
        return generate_reviewed_artifacts(source,b,snap,snapshot_sha256=_hash(snap),row_approvals=technical,row_approvals_sha256=_hash(technical))
    r=project();self.assertFalse(any(r['artifacts'].values()))
    links=r['reviewed_links']
    self.assertEqual([row['form_oid'] for row in links['crf_rows']],['SYN-OTHER'])
    self.assertTrue(links['schedule_rows'])
    self.assertTrue(all(not row['cell_approved'] and row['encounter_id'] for row in links['schedule_rows']))
    self.assertTrue(all(row['form_oid']=='SYN-OTHER' and row['activity_id']==o['activity_id'] for row in links['schedule_rows']))
    self.assertEqual(links,project()['reviewed_links'])
    dec.update(state='rejected',revision=2)
    self.assertFalse(project()['reviewed_links']['crf_rows']);self.assertFalse(project()['reviewed_links']['schedule_rows'])
