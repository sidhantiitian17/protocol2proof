"""Integrated producer to consumer, synthetic only. No fabricated expert ballots."""
import copy
import json
import unittest
from protocol2proof import demo, clinical_edge_eval as edge, exact_cell_review as review
from protocol2proof.blind_validation import digest
from protocol2proof.candidate_matrix import build_candidate_decision_trace
from protocol2proof.ingest import load_protocol


class Interop(unittest.TestCase):
    def setUp(self):
        doc=demo.protocol()
        concept=doc['study']['versions'][0]['biomedicalConcepts'][1]  # vendor, intake
        properties=['Radial displacement','Angular drift']
        concept['properties']=[dict(id='p'+str(i),label=name,datatype='decimal',isEnabled=True)
                               for i,name in enumerate(properties)]
        lib=demo.library()
        lib['collection']=[dict(form_oid='F',field_oid=str(i),id='f'+str(i),form_name='Prism Instrument',
            route='EDC',form_domain='LB',domain='LB',concept=name,data_type_raw='float',evidence=['cat:field:'+str(i)],
            field_metadata_evidence={'data_type_raw':'cat:type:'+str(i)}) for i,name in enumerate(properties)]
        self.raw=json.dumps(doc).encode(); self.lib=lib
        self.source=edge.prepare(self.raw,lib); self.study=self.source['study_id'];self.ver=self.source['version']
        self.trace=build_candidate_decision_trace(load_protocol(doc),lib)
        self.coords=[{'form_oid':'F','axis':'intake'},{'form_oid':'OTHER','axis':'intake'}]
        ids=[review.coordinate(self.study,self.ver,c['form_oid'],c['axis']) for c in self.coords]
        self.comparison={'thresholds':[],'studies':[{'study':self.study,'version':self.ver,
            'universe':ids,'reference':ids,'emitted':{},'pending':{},'citationIndex':[]}]}

    def make(self, trace, raw=None, lib=None):
        docs=(self.source,self.comparison,self.coords,trace)
        return review.index_trace(*docs,list(map(digest,docs)),protocol_bytes=raw,library=lib)

    def test_real_multifield_witness_round_trip(self):
        row,=self.trace['rows']; w,=row['witnesses']
        self.assertEqual(w['reason_code'],'EXPLICIT_NON_EDC_ROUTE')
        self.assertEqual(w['contenders'],[])
        self.assertEqual(len(w['property_witnesses']),2)
        idx=self.make(self.trace,self.raw,self.lib)
        self.assertEqual(idx['cells'][0]['candidates'],[w['obligation_id']])
        requested=self.comparison['studies'][0]['universe']
        p,a=review.issue(self.source,self.comparison,idx,list(map(digest,[self.source,self.comparison,idx])),requested)
        self.assertTrue(all(r['state']=='unjudged' for r in a['cells']))
        self.assertEqual(p['items'][0]['occurrences'],p['items'][1]['occurrences'])

    def test_fully_repinned_forged_content_and_wrong_source_refused(self):
        for kind in ('form','reason','field','pointer','foreign','empty','downgrade'):
            t=copy.deepcopy(self.trace); row=t['rows'][0]; w=row['witnesses'][0]
            if kind=='form': row['form_oid']='OTHER'
            if kind=='reason': w['reason_code']='UNRESOLVED_SOURCE_ROUTE'
            if kind=='field': w['property_witnesses'][0]['field_oid']='neighbour'
            if kind=='pointer': w['property_witnesses'][0]['datatype_evidence']='cat:type:1'
            if kind=='empty': w['catalogue_evidence']=[]
            if kind=='foreign': w['timeline_id']='foreign'
            if kind=='downgrade': del w['trace_kind']
            with self.subTest(kind=kind),self.assertRaises(ValueError): self.make(t,self.raw,self.lib)
        with self.assertRaises(ValueError): self.make(self.trace)
        with self.assertRaises(ValueError): self.make(self.trace,self.raw+b' ',self.lib)
        with self.assertRaises(ValueError): self.make(self.trace,self.raw,{})
