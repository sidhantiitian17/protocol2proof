import copy
import json
import unittest
from protocol2proof import demo, clinical_edge_eval as edge, candidate_adjudication as candidate
from protocol2proof import exact_cell_review as review
from protocol2proof.blind_validation import digest


class ExactCells(unittest.TestCase):
    def setUp(self):
        self.source=edge.prepare(json.dumps(demo.protocol()).encode(),demo.library())
        self.field=next(iter(self.source['targets']['field'].values()))
        self.form=self.field['form_oid']
        self.ob=next(o for o in self.source['obligations'] if o['encounter_id']=='intake')
        self.ids=[review.coordinate(self.source['study_id'],self.source['version'],form,axis)
                  for form,axis in [(self.form,'intake'),(self.form,'follow'),(self.form,'LOGS'),('OTHER','intake')]]
        x,y,z,w=self.ids
        self.comparison={'thresholds':[],'studies':[{'study':self.source['study_id'],'version':self.source['version'],
            'universe':self.ids,'reference':[x,y,z],'emitted':{x:1,w:1},'pending':{},'citationIndex':[]}]}
        self.index={'source_pack_sha256':digest(self.source),'study':self.source['study_id'],'version':self.source['version'],
                    'cells':[{'cell_id':cid,'form_oid':self.form if k!=3 else 'OTHER','axis':axis,
                              'candidates':[self.ob['id']] if k==0 else []}
                             for k,(cid,axis) in enumerate(zip(self.ids,['intake','follow','LOGS','intake']))]}
        self.docs=[self.source,self.comparison,self.index]
        self.pins=list(map(digest,self.docs))

    def issue(self, selected=None):
        return review.issue(*self.docs,self.pins,selected or self.ids)

    def test_blinded_and_no_occurrence_is_unjudged_not_insufficient(self):
        p,m=self.issue()
        self.assertEqual(set(z['state'] for z in m['cells']),{'unjudged'})
        self.assertEqual(m['reference_only_count'],2)
        for row in p['items']:
            for leak in ('emitted','reference','confidence','pending'):
                self.assertNotIn(leak,row)
        rows={z['axis']:z for z in p['items'] if z['form_oid']==self.form}
        self.assertTrue(rows['follow']['occurrences'])
        self.assertTrue(all(o['encounter_id']=='follow' for o in rows['follow']['occurrences']))
        self.assertEqual(rows['LOGS']['occurrences'],[])
        self.assertIn(self.ob['instance_id'],{o['instance_id'] for o in rows['intake']['occurrences']})
        self.assertIn(self.field['evidence'][0],rows['follow']['evidence'])

    def test_cross_visit_or_duplicate_coords_or_index_swaps_refuse(self):
        for kind in ('neighbour','duplicate','pin','missing','foreign_study'):
            old=copy.deepcopy(self.index)
            if kind=='neighbour': self.index['cells'][1]['candidates']=[self.ob['id']]
            if kind=='duplicate': self.index['cells'][1]['axis']='intake'
            if kind=='missing': self.index['cells'].pop()
            if kind=='foreign_study': self.index['study']='NOT-THIS-STUDY'
            self.pins[2]=digest(self.index) if kind!='pin' else '0'*64
            with self.assertRaises(ValueError): self.issue()
            self.index.clear(); self.index.update(old)

    def test_qualified_consensus_only_and_denominator_unchanged(self):
        p,m=self.issue(self.ids[1::2])
        bs=[candidate.ballot(p,r) for r in ('A','B')]
        j={'pack_sha256':digest(p),'adjudicator':'C','decisions':[]}
        for b in bs:
            b['attestation']=dict.fromkeys(b['attestation'],True)
            for row,item in zip(b['rows'],p['items']):
                row.update(response='not_determinable',reason='Synthetic: recorded scope insufficient.',evidence=item['evidence'][:1])
        def settle(): return review.settle(*self.docs,self.pins,self.ids[1::2],digest(p),bs,list(map(digest,bs)),j,digest(j))
        r=settle()
        self.assertEqual(r['reference_recall'],{'numerator':1,'denominator':3})
        self.assertEqual(r['miss_status'],{'unjudged':1,'self_attested_insufficiency':1,'other_reviewed':0})
        self.assertEqual(r['expert_verified'],0)
        bs[1]['rows'][0]['response']='incorrect'
        with self.assertRaises(ValueError): settle()
        j['decisions']=[dict(bs[0]['rows'][0])]
        with self.assertRaises(ValueError): settle()
        j['independently_reviewed_disputes']=True
        self.assertEqual(settle()['disagreements'],1)
        bs[0]['attestation']['blinded']=False
        with self.assertRaises(ValueError): settle()

    def test_same_visit_timeline_condition_candidates_remain_distinct(self):
        second=copy.deepcopy(self.ob)
        second.update(id='OTHER-OCC',timeline_id='other-timeline',condition='Different eligibility')
        self.source['obligations'].append(second)
        self.pins[0]=self.index['source_pack_sha256']=digest(self.source)
        self.index['cells'][0]['candidates'].append(second['id'])
        self.pins[2]=digest(self.index)
        p,_=self.issue()
        item=next(r for r in p['items'] if r['form_oid']==self.form and r['axis']=='intake')
        self.assertGreaterEqual(len(item['occurrences']),2)
        self.assertEqual({o['timeline_id'] for o in item['occurrences']},{'other-timeline',self.ob['timeline_id']})
        self.assertEqual({o['condition'] for o in item['occurrences']},{'Different eligibility',self.ob['condition']})

    def test_trace_adapter_refuses_other_timeline_or_unpinned_trace(self):
        o=self.ob
        witness={k:o.get(k) for k in ('design_id','timeline_id','instance_id','activity_id','concept_id','condition','condition_scopes')}
        witness.update(obligation_id=o['id'],source_encounter_id='intake',reason_code='LOG_USAGE_NOT_EVIDENCED',
                       reason='No log usage evidence',source_evidence=o['evidence'][:],
                       catalogue_evidence=self.field['evidence'][:],
                       contenders=[{'form_oid':self.form,'catalogue_evidence':self.field['evidence'][:]}])
        trace={'schema':'candidate-decision-trace/1','study_id':self.source['study_id'],'version':self.source['version'],
               'review_only':True,'clinical_signoff':False,'rows':[{'form_oid':self.form,'encounter_id':'LOGS',
               'clinical_signoff':False,'witnesses':[witness]}]}
        coords=[{'form_oid':c['form_oid'],'axis':c['axis']} for c in self.index['cells']]
        def call(pin):
            return review.index_trace(self.source,self.comparison,coords,trace,
                                      [digest(self.source),digest(self.comparison),digest(coords),pin])
        idx=call(digest(trace))
        self.assertEqual(idx['cells'][2]['candidates'],[o['id']])
        self.assertEqual(idx['cells'][1]['candidates'],[])
        with self.assertRaises(ValueError): call('bad')
        for change in ({'source_evidence':[]},{'source_evidence':['fabricated']},
                       {'catalogue_evidence':['wrong']},{'reason_code':'NONE'},{'contenders':[]}):
            original=copy.deepcopy(witness)
            witness.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError): call(digest(trace))
            witness.clear(); witness.update(original)
        trace['rows'][0]['encounter_id']='intake'
        with self.assertRaises(ValueError): call(digest(trace))
        trace['rows'][0]['encounter_id']='LOGS'
        # Remove the unrelated form from emitted so rejection must be for the unbacked form itself.
        self.comparison['studies'][0]['emitted'].pop(self.ids[3])
        trace['rows'][0].update(form_oid='OTHER',encounter_id='intake')
        with self.assertRaisesRegex(ValueError,'catalogue sources'): call(digest(trace))
        trace['rows'][0].update(form_oid=self.form,encounter_id='LOGS')
        witness['timeline_id']='other'
        with self.assertRaises(ValueError): call(digest(trace))

    def test_reviewer_context_is_identical_after_a_trace_link_changes(self):
        before,_=self.issue()
        self.index['cells'][0]['candidates']=[]
        self.pins[2]=digest(self.index)
        after,audit=self.issue()
        def visible(pack):
            return {(x['form_oid'],x['axis']):{k:v for k,v in x.items() if k!='item'} for x in pack['items']}
        self.assertEqual(visible(before),visible(after))
        for item in after['items']:
            self.assertEqual(item['context_role'],'visit_context_only_not_form_applicability')
