"""Synthetic metadata only; no sponsor identities or independent SME labels."""
import json
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.crosswalk import synthetic_crosswalk, _bytes, _digest
from protocol2proof.sponsor_usage import anchor


class Usage(unittest.TestCase):
    def configured(self, edit=None, corrupt=False):
        pkg,reg=synthetic_crosswalk()
        p=pkg['sources']['mapping_spec']; entry=reg[p['id']]
        doc=json.loads(entry['data'])
        obs={o['id']:o for o in StudyCatalog().build('lantern','1')['ledger']['obligations']}
        for m in doc['records']:
            o=obs[m['obligation_id']]
            m['usage']={'anchor':anchor(o),'scheduled':True,'log':m['channel']=='EDC'}
            if edit: edit(m)
        entry['data']=_bytes(doc); p['sha256']=entry['sha256']=_digest(entry['data'])
        if corrupt: entry["data"]+=b" "
        return TestClient(create_app(catalog=StudyCatalog(crosswalk_inputs={(pkg['study_id'],pkg['version']):(pkg,reg)})))

    def test_materialize_only_after_review(self):
        with self.configured() as c:
            q=c.get('/api/crosswalk').json()
            url='/api/sponsor-draft'
            self.assertEqual([],c.get(url,params={'build_id':q['build_id']}).json()['rows'])
            for r in q['rows']:
                if r['state']=='evidence_checked':
                    self.assertEqual(200,c.post('/api/crosswalk-review',json=dict(build_id=q['build_id'],review_key=r['review_key'],reviewer='Fixture',reason='Synthetic review',attest=True)).status_code)
            draft=c.get(url,params={'build_id':q['build_id']}).json()
            self.assertTrue(draft['draft_only'])
            self.assertFalse(draft['clinical_signoff'])
            self.assertEqual(2,len(draft['rows']))
            edc=next(r for r in draft['rows'] if r['channel']=='EDC')
            self.assertEqual(('SYN.QS','SYN.COMFORT','QS.QSORRES','intake',True,True),
                (edc['form_oid'],edc['field_oid'],edc['target'],edc['anchor']['encounter_id'],edc['scheduled'],edc['log']))
            vendor=next(r for r in draft['rows'] if r['channel']=='vendor')
            self.assertEqual('SYN-DTA',vendor['dta_id']); self.assertTrue(vendor['vendor_code'])
            self.assertTrue(all(r['attestation']['reviewer']=='Fixture' and r['evidence'] for r in draft['rows']))
            self.assertEqual(409,c.get(url,params={'build_id':'old'}).status_code)

    def test_wrong_usage_is_blocked(self):
        for field,value in [('condition','wrong'),('instance_id','other'),('encounter_id','other')]:
            with self.subTest(field=field), self.configured(lambda m:m['usage']['anchor'].update({field:value})) as c:
                q=c.get('/api/crosswalk').json()
                self.assertEqual(0,q['counts']['evidence_checked'])

    def test_legacy_missing_usage_never_materializes(self):
        with self.configured(lambda m:m.pop("usage")) as c:
            q=c.get('/api/crosswalk').json()
            r=next(r for r in q['rows'] if r['state']=='evidence_checked')
            self.assertEqual(200,c.post('/api/crosswalk-review',json=dict(build_id=q['build_id'],review_key=r['review_key'],reviewer='Fixture',reason='Legacy',attest=True)).status_code)
            self.assertEqual([],c.get('/api/sponsor-draft',params={'build_id':q['build_id']}).json()['rows'])

    def test_pins_version_and_axis_failures(self):
        with self.configured(corrupt=True) as c:
            self.assertEqual(400,c.get('/api/crosswalk').status_code)
        for edit in (lambda m:m.update(version='other'),lambda m:m.update(obligation_sha256='0'*64),
                     lambda m:m['usage'].update(scheduled=False,log=False),
                     lambda m:m['usage'].update(scheduled=1)):
            with self.configured(edit) as c:
                self.assertEqual(0,c.get('/api/crosswalk').json()['counts']['evidence_checked'])

    def test_log_only_not_coerced_to_scheduled_and_template_blank(self):
        with self.configured(lambda m:m['usage'].update(scheduled=False,log=True)) as c:
            template=c.get('/api/sponsor-usage-template').json()
            self.assertTrue(all(r['usage']['scheduled'] is None and r['usage']['log'] is None for r in template['rows']))
            q=c.get('/api/crosswalk').json()
            rows=[r for r in q['rows'] if r['state']=='evidence_checked']
            self.assertEqual(2,len(rows))
            self.assertTrue(all(r['usage_fields']['scheduled'] is False and r['usage_fields']['log'] for r in rows))

    def test_collection_only_requires_review_and_never_emits_an_sdtm_target(self):
        for edit,expected_status in ((None,200),(lambda m:m['usage']['anchor'].update(condition='foreign'),409),
                                     (lambda m:m.pop('usage'),409)):
            with self.configured(edit) as c:
                q=c.get('/api/crosswalk').json()
                row=next(r for r in q['rows'] if r.get('decision_id','') and r['decision_id'].endswith('s-follow'))
                params=dict(build_id=q['build_id'])
                self.assertEqual([],c.get('/api/sponsor-draft',params=params).json()['rows'])
                res=c.post('/api/crosswalk-review',json=dict(build_id=q['build_id'],review_key=row['review_key'],
                      reviewer='Fixture reviewer',reason='Source explicitly says collection only',attest=True))
                self.assertEqual(expected_status,res.status_code)
                drafts=c.get('/api/sponsor-draft',params=params).json()['rows']
                if expected_status!=200:
                    self.assertFalse(drafts);continue
                self.assertEqual(1,len(drafts)); d=drafts[0]
                self.assertEqual(('SYN.QS','SYN.COMFORT','follow','documented_no_map',None),
                          (d['form_oid'],d['field_oid'],d['anchor']['encounter_id'],d['state'],d['target']))
                self.assertNotIn('vendor_code',d); self.assertNotIn('where',d)
                self.assertEqual('Fixture collection-only use.',d['reason'])

    def test_foreign_flat_population_on_released_decision_refused(self):
        with self.configured(lambda m:m.update(population='foreign')) as c:
            self.assertEqual(400,c.get('/api/crosswalk').status_code)
