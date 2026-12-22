"""Independent adversarial synthetic controls: matrix is not clinical authority."""
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog

class EvidenceGaps(unittest.TestCase):
    def test_read_only_and_complete(self):
        c=TestClient(create_app())
        r=c.get('/api/evidence-gaps')
        self.assertEqual(r.status_code,200)
        data=r.json()
        build=StudyCatalog().build('lantern','1')
        self.assertEqual(data['occurrence_count'],len(build['ledger']['obligations']))
        self.assertEqual(set(data['rows'][0]['families']),set(build['artifacts']))
        self.assertFalse(data['importable'])
        self.assertFalse(data['clinical_signoff'])
        self.assertEqual(r.headers['cache-control'],'no-store')
        self.assertEqual(c.post('/api/evidence-gaps').status_code,405)
        self.assertEqual(c.get('/api/evidence-gaps?study=not-a-study').status_code,404)

    def test_route_report_and_hypothesis_separation(self):
        from protocol2proof.evidence_gaps import compile_gaps
        from protocol2proof.candidate_matrix import build_candidate_matrix
        cat=StudyCatalog()
        b=cat.build('lantern','1')
        g=cat.occurrence_graph('lantern','1')
        m=build_candidate_matrix(b['ledger'],b['library'])
        ob=b['ledger']['obligations'][0]; oid=ob['id']
        ob['route']='unknown'
        b['artifacts']['dmp']=[{'id':'d','obligation_ids':[oid],'report_link_status':'unlinked','report_id':None}]
        m['rows']=[{'obligation_ids':[oid],'form_oid':'X','encounter_id':'Y'}]
        result=compile_gaps(b,g,m)
        item=next(r for r in result['rows'] if r['obligation_id']==oid)
        self.assertEqual(item['families']['collation'],'unknown_route')
        self.assertEqual(item['families']['reports'],'unknown')
        self.assertEqual(item['candidate_cells'],1)
        req={x['request_id'] for x in result['requests'] if oid in x['obligation_ids']}
        self.assertIn('acquisition_route',req)
        self.assertNotIn('visit_form_usage',req)
        b['artifacts']['dmp'][0].update(report_link_status='not_required',applicability_evidence=['p'],item_id='q')
        b['artifacts']['reports']=[]
        item=next(r for r in compile_gaps(b,g,m)['rows'] if r['obligation_id']==oid)
        self.assertEqual(item['families']['reports'],'unknown')  # a row's own assertion is insufficient
        link=dict(study_id=b['ledger']['study_id'],version=b['ledger']['version'],obligation_id=oid,
                  concept=ob['concept'],basis='reviewed_crosswalk',reviewer='synthetic',
                  source_ref=ob['evidence'][0],item_ref='item:p',evidence=['p'],null_report_reason='not_required')
        b['library']['dmp']=[dict(id='q',evidence=['item:p'],applicability_links=[link])]
        item=next(r for r in compile_gaps(b,g,m)['rows'] if r['obligation_id']==oid)
        self.assertEqual(item['families']['reports'],'explicitly_not_required')
        ob['route']='vendor'; ob['route_evidence']=['p']
        self.assertEqual(next(r for r in compile_gaps(b,g,m)['rows'] if r['obligation_id']==oid)['families']['ecrf'],'outside_declared_route')
        g=dict(g,protocol_sha256='bad')
        with self.assertRaises(ValueError): compile_gaps(b,g,m)

    def test_missing_rows_partition_and_rank_without_threshold_invention(self):
        from protocol2proof.evidence_gaps import compile_gaps
        from protocol2proof.candidate_matrix import build_candidate_matrix
        cat=StudyCatalog(); b=cat.build('lantern','1'); graph=cat.occurrence_graph('lantern','1')
        matrix=build_candidate_matrix(b['ledger'],b['library'])
        for family in b['artifacts']: b['artifacts'][family]=[]
        for ob in b['ledger']['obligations']: ob.update(route='both',route_evidence=['synthetic'])
        first,second,*_=b['ledger']['obligations']
        b['artifacts']['edit_checks']=[dict(id='bounded',obligation_ids=[first['id']],lower_day=0,upper_day=0)]
        b['artifacts']['dta']=[dict(id='blank',obligation_ids=[second['id']],vendor_test_id=None)]
        d=compile_gaps(b,graph,matrix)
        byid={r['obligation_id']:r for r in d['rows']}
        for oid,row in byid.items():
            expected={f:'missing_artifact' for f in ['ecrf','cdash','collation','dta','edit_checks','sdtm','dmp']}
            expected['reports']='unknown'
            if oid==first['id']:expected['edit_checks']='draft_link_only'
            if oid==second['id']:expected['dta']='unresolved_draft'
            self.assertEqual(row['families'],expected)
        self.assertEqual(sorted(len(r['obligation_ids']) for r in d['requests'])[::-1],
                         [r['occurrence_count'] for r in d['requests']])
        for req in d['requests']:
            self.assertEqual(set(req['obligation_ids']),{oid for oid,r in byid.items() if req['request_id'] in r['request_ids']})
        for states in d['by_family'].values(): self.assertEqual(sum(states.values()),len(byid))
