"""Fake fields and protocol properties: catalogue evidence and query evidence are different scopes."""
import unittest
from copy import deepcopy
from protocol2proof import demo
from protocol2proof.service import compile_study,FAMILIES
from protocol2proof.review import verify


class TypedHintEvidence(unittest.TestCase):
    def setUp(self):
        self.raw=demo.protocol();v=self.raw['study']['versions'][0]
        for i,c in enumerate(v['biomedicalConcepts']):
            c['properties']=[dict(id='q'+str(i),label='Meteor count',datatype='integer',isEnabled=True)]
        self.lib=demo.library();self.lib['collection_semantics_partial']=True
        def record(oid,f,ptr):
            return dict(id=oid+f,form_oid=oid,field_oid=f,form_name='Observation inventory',
                concept='Meteor count' if f=='INT' else 'Another role',form_domain='QS',domain='QS',route='EDC',
                evidence=['fixture:Fields!'+ptr,'fixture:Forms!'+oid],
                data_type_raw='integer',field_metadata_evidence={'data_type_raw':'fixture:Fields!D'+ptr})
        self.lib['collection']=[record('FORM-A','INT','8'),record('FORM-A','DATE','9'),record('FORM-B','OTHER','10')]
        b=compile_study(self.raw,self.lib);self.study=b['study'];self.arts={k:b['artifacts'][k] for k in FAMILIES}
        self.row=next(r for r in self.arts['ecrf'] if any('fixture:Fields!D8' in h['evidence'] for h in r['candidate_forms']))
        self.h=next(h for h in self.row['candidate_forms'] if 'fixture:Fields!D8' in h['evidence'])
        self.o=next(o for o in self.study['obligations'] if o['id'] in self.row['obligation_ids'])
    def codes(self):
        return {i['code'] for i in verify(self.study,self.arts,self.lib,source_payload=self.raw)['issues']}
    def test_generated_hint_uses_exact_original_cell_and_linked_property(self):
        self.assertIn(self.o['concept_properties'][0]['evidence'][0],self.h['query_evidence'])
        self.assertNotIn('UNSUPPORTED_CITATION',self.codes())
    def test_reject_other_field_on_same_form_and_other_form_and_nonexistent(self):
        for ptr in ['fixture:Fields!D9','fixture:Fields!D10','fixture:Fields!D8888']:
            with self.subTest(ptr=ptr):
                self.h['evidence'].append(ptr)
                self.assertIn('UNSUPPORTED_CITATION',self.codes())
                self.h['evidence'].pop()
    def test_other_concepts_property_not_evidence(self):
        foreign='/study/versions/0/biomedicalConcepts/1/properties/0'
        self.h['query_evidence'].append(foreign)
        self.assertIn('UNSUPPORTED_CITATION',self.codes())
    def test_both_hint_and_metadata_referencing_missing_raw_property_still_fail(self):
        wrong=self.o['concept_properties'][0]['evidence'][0].rsplit('/',1)[0]+'/999'
        self.o['concept_properties'][0]['evidence'].append(wrong);self.h['query_evidence'].append(wrong)
        self.assertIn('DANGLING_PROTOCOL_POINTER',self.codes())
