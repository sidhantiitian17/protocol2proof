"""Invented form dictionary / standards metadata, not clinical or sponsor validation."""
import io
import json
import unittest
from copy import deepcopy

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.crosswalk import synthetic_crosswalk, _bytes, _digest
from protocol2proof.sponsor_usage import anchor


def fixture(change=None, *, payload=None, released=False, mixed=False, rule_inputs=None):
    pkg, reg = synthetic_crosswalk()
    docs = {k: json.loads(reg[p['id']]['data']) for k, p in pkg['sources'].items()}
    mappings = docs['mapping_spec']['records']
    obs = {o['id']:o for o in StudyCatalog().build('lantern','1')['ledger']['obligations']}
    for m in mappings:
        m['usage'] = dict(anchor=anchor(obs[m['obligation_id']]), scheduled=True, log=m['channel']=='EDC')
    m = next(m for m in mappings if m['channel']=='EDC' and m['disposition']=='map')
    field = next(c for c in docs['form_dictionary']['records'] if c['id']==m['component_id'])
    std = docs['standards']['records']
    std.append(dict(next(c for c in std if c['id']=='cdash-field'), id='cd2', variable='QSCAT'))
    std.append(dict(next(c for c in std if c['id']=='QS'), id='sd2', variable='QSCAT'))
    altfield = dict(deepcopy(field), id='extra', field_oid='SYN.TYPE', cdash_ref='cd2',
                    cdash_variable='QSCAT',question='Synthetic classification?')
    docs['form_dictionary']['records'].append(altfield)
    alt = dict(deepcopy(m), id='mapping-extra', component_id='extra', decision_id='decision-extra',
               standard_ref='sd2', target='QS.QSCAT')
    mappings.append(alt)
    members = [dict(mapping_id=x['id'], component_id=x['component_id'], acquisition_id=f['field_oid'], target=x['target'])
               for x, f in ((m,field),(alt,altfield))]
    for record in (m,alt):
        record['link_set'] = dict(id='case-fixture-01',members=deepcopy(members))
    if mixed:
        from protocol2proof import demo
        from protocol2proof.ingest import load_protocol
        payload=demo.protocol()
        act=payload['study']['versions'][0]['studyDesigns'][0]['activities'][0]
        act['extensionAttributes'][0]['valueString']='EDC and external vendor'
        ledger=load_protocol(payload)
        selected=next(ob for ob in ledger['obligations'] if ob['id']==m['obligation_id'])
        assert selected['route']=='both',act
        for dec in (m,alt):
            dec['scope']['source']=selected['source']
            dec['obligation_sha256']=_digest(_bytes(selected))
        for field in (field,altfield):
            field['scope']['source']=selected['source']
        regrow=dict(id='fixture-companion-assay',type='registered_assay',scope=deepcopy(m['scope']),
                    dta_id='SYN-COUPLED',vendor_code='SYN-ASSAY',status='released')
        docs['vendor_registry']['records'].append(regrow)
        companion=dict(deepcopy(m),id='companion-map',channel='vendor',component_id=regrow['id'],
                       origin='Synthetic transfer',decision_id='companion-decision')
        mappings.append(companion)
        members.append(dict(mapping_id=companion['id'],component_id=regrow['id'],acquisition_id='SYN-ASSAY',target=companion['target']))
        for r in (m,alt,companion):
            r['link_set']=dict(id='case-fixture-01',mode='mixed_channels',members=deepcopy(members))
        released=True
    if released:
        for dec in mappings:
            dec['protocol_canonical_sha256']=_digest(_bytes(payload))
    if change:
        change(alt,altfield,docs)
    for k,p in pkg['sources'].items():
        entry=reg[p['id']]
        entry['data']=_bytes(docs[k]); entry['sha256']=p['sha256']=_digest(entry['data'])
    catalog=StudyCatalog(crosswalk_inputs={(pkg['study_id'],pkg['version']):(pkg,reg)},rule_inputs=rule_inputs)
    if payload is not None:
        original=catalog._inputs
        catalog._inputs=lambda s,v:(payload,*original(s,v)[1:])
    return TestClient(create_app(catalog=catalog))


def attest(c,q,r):
    return c.post('/api/crosswalk-review',json=dict(build_id=q['build_id'],review_key=r['review_key'],
                  reviewer='Fixture operator',reason='Synthetic only',attest=True)).status_code


def rows(c,bid):
    response=c.get('/api/sponsor-draft.xlsx',params={'build_id':bid})
    assert response.status_code==200, response.text
    book=load_workbook(io.BytesIO(response.content),read_only=True)
    result={}
    for sheet in book:
        it=iter(sheet.values); keys=next(it)
        result[sheet.title]=[dict(zip(keys,r)) for r in it]
    book.close()
    return result


class LinkSets(unittest.TestCase):
    def test_reviewed_rows_read_from_actual_five_sheet_export(self):
        with fixture() as c:
            q=c.get('/api/crosswalk').json(); bid=q['build_id']
            group=[r for r in q['rows'] if r.get('link_set_id')=='case-fixture-01']
            self.assertEqual(2,len(group))
            self.assertEqual(200,attest(c,q,group[0]))
            self.assertEqual([],rows(c,bid)['eCRF'], 'partial field set leaked')
            for r in q['rows']:
                if r['state']=='evidence_checked' and r!=group[0]: self.assertEqual(200,attest(c,q,r))
            out=rows(c,bid)
            self.assertEqual({'SYN.COMFORT','SYN.TYPE'},{r['field_oid'] for r in out['eCRF']})
            self.assertEqual({'QSORRES','QSCAT'},{r['cdash_variable'] for r in out['CDASH']})
            self.assertEqual(1,len(out['Collation']))
            self.assertTrue(out['Collation'][0]['scheduled'] and out['Collation'][0]['log'])
            self.assertEqual(1,len(out['DTA']))
            self.assertEqual({'QS.QSORRES','QS.QSCAT','LB.LBORRES'},{r['target'] for r in out['SDTM']})
            self.assertTrue(all(r['review_status']=='local_reviewed_draft' and r['clinical_signoff'] is False
                                and r['build_id']==bid and r['evidence'] for sheet in ('eCRF','CDASH','DTA','SDTM','Collation') for r in out[sheet]))
            self.assertEqual(409,c.get('/api/sponsor-draft.xlsx',params={'build_id':'wrong'}).status_code)

    def test_incomplete_or_contradictory_set_never_silently_degrades_to_single(self):
        changes=[lambda m,f,d: f.update(field_oid='other'), lambda m,f,d:f['scope'].update(specimen='other'),
                 lambda m,f,d:m['usage']['anchor'].update(condition='other'), lambda m,f,d:m['scope'].update(encounter_id='foreign'),
                 lambda m,f,d:next(x for x in d['standards']['records'] if x['id']=='sd2').update(version='stale'),
                 lambda m,f,d:m.pop('link_set'),lambda m,f,d:m['link_set']['members'].pop(),
                 lambda m,f,d:m['usage'].update(log=False)]
        for index,change in enumerate(changes):
            with self.subTest(index=index), fixture(change) as c:
                q=c.get('/api/crosswalk').json()
                self.assertFalse(any(r['state']=='evidence_checked' and r['channel']=='EDC' for r in q['rows']))
                self.assertFalse(rows(c,q['build_id'])['eCRF'])

    def test_flat_vendor_scope_must_agree_with_component_and_obligation(self):
        for key, value, ok in [('unit','u/L',True),('unit','mg',False),('specimen','serum',True),('specimen','urine',False)]:
            with self.subTest(key=key,value=value), fixture(lambda m,f,d:d['vendor_registry']['records'][0].update({key:value})) as c:
                q=c.get('/api/crosswalk').json(); row=next(r for r in q['rows'] if r.get('channel')=='vendor' and r['state']!='ambiguous')
                self.assertEqual('evidence_checked' if ok else 'unresolved',row['state'])
                self.assertEqual(200 if ok else 409,attest(c,q,row))
                self.assertEqual(1 if ok else 0,len(rows(c,q['build_id'])['DTA']))

    def test_preexisting_registration_not_rebuilt_across_raw_scope_change(self):
        from protocol2proof.demo import protocol
        for axis in ('epochId','armId','populationId','defaultConditionId'):
            payload=protocol()
            payload['study']['versions'][0]['studyDesigns'][0]['scheduleTimelines'][0]['instances'][0][axis]='changed'
            with self.subTest(axis=axis), fixture(payload=payload) as c:
                q=c.get('/api/crosswalk').json()
                self.assertEqual(0,q['counts']['evidence_checked'])
                self.assertEqual(409,attest(c,q,q['rows'][0]))
                self.assertEqual([],rows(c,q['build_id'])['DTA'])

    def test_exact_cross_channel_chain_cannot_materialize_until_all_three_links_reviewed(self):
        with fixture(mixed=True) as c:
            q=c.get('/api/crosswalk').json(); bid=q['build_id']; group=[r for r in q['rows'] if r.get('link_set_id')]
            self.assertEqual(['EDC','EDC','vendor'],sorted(r['channel'] for r in group))
            for i,r in enumerate(group):
                self.assertEqual(200,attest(c,q,r))
                o=rows(c,bid)
                if i<2: self.assertFalse(o['SDTM'] or o['DTA'] or o['eCRF'])
            self.assertEqual({'SYN-COUPLED'},{r['dta_id'] for r in o['DTA']})
            self.assertEqual(3,len(o['SDTM'])); self.assertEqual(1,len(o['Collation']))
            self.assertEqual(1,len({r['obligation_id'] for r in o['SDTM']}))
            self.assertEqual(1,len({r['link_set_id'] for r in o['SDTM']}))
        with fixture(lambda m,f,d:d['vendor_registry']['records'][-1].update(vendor_code='FOREIGN'),mixed=True) as c:
            q=c.get('/api/crosswalk').json()
            self.assertFalse(any(r.get('link_set_id') for r in q['rows']))
            self.assertFalse(rows(c,q['build_id'])['SDTM'])

    def test_released_scope_needs_exact_evidenced_epoch_and_not_design_population(self):
        from protocol2proof.demo import protocol
        payload=protocol()
        design=payload['study']['versions'][0]['studyDesigns'][0]
        design['epochs']=[dict(id='e-1',label='Synthetic epoch')]
        design['scheduleTimelines'][0]['instances'][0]['epochId']='e-1'
        def scoped(axis,value):
            def apply(m,f,d):
                for row in d['mapping_spec']['records']:
                    row['usage']['occurrence_scope']=dict(source_sha256=_digest(_bytes(payload)),equals={axis:value})
            return apply
        for axis,value,ok in [('epoch_id','e-1',True),('epoch_id','other',False),('population_id','p',False)]:
            with self.subTest(axis=axis,value=value),fixture(scoped(axis,value),payload=payload,released=True) as c:
                q=c.get('/api/crosswalk').json()
                for r in q['rows']:
                    if r['state']=='evidence_checked': self.assertEqual(200,attest(c,q,r))
                out=rows(c,q['build_id'])
                self.assertEqual(2 if ok else 0,len(out['eCRF']))
                if ok: self.assertIn('/epochId',out['eCRF'][0]['occurrence_evidence'])
        design['scheduleTimelines'][0]['instances'][0]['populationId']='unknown'
        with fixture(scoped('epoch_id','e-1'),payload=payload,released=True) as c:
            self.assertEqual(0,c.get('/api/crosswalk').json()['counts']['evidence_checked'])

    def test_programmatic_scope_lookup_cannot_use_another_protocols_graph(self):
        from protocol2proof import demo
        from protocol2proof.crosswalk import evaluate_crosswalk
        from protocol2proof.ingest import load_protocol
        from protocol2proof.occurrence_scope import build_occurrence_graph
        raw=demo.protocol(); ledger=load_protocol(raw); pkg,reg=synthetic_crosswalk()
        other=deepcopy(raw); design=other['study']['versions'][0]['studyDesigns'][0]
        design['scheduleTimelines'][0]['instances'][0]['populationId']='unresolved'
        othergraph=build_occurrence_graph(other)
        with self.assertRaisesRegex(ValueError,'graph'):
            evaluate_crosswalk(ledger,pkg,reg,occurrence_graph=othergraph)
        moved=load_protocol(other)
        p=pkg['sources']['mapping_spec']; e=reg[p['id']]; doc=json.loads(e['data'])
        for m in doc['records']:
            m['protocol_canonical_sha256']=moved['protocol_canonical_sha256']
        e['data']=_bytes(doc); e['sha256']=p['sha256']=_digest(e['data'])
        with self.assertRaisesRegex(ValueError,'graph'):
            evaluate_crosswalk(moved,pkg,reg)
