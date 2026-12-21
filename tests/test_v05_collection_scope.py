"""A visit-restricted library record is not a study-wide mapping."""
import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study
from protocol2proof.collection import build_collection
from test_candidates import hint


class CollectionScopeTests(unittest.TestCase):
    def test_scoped_named_record_supported_for_its_own_visit_only(self):
        lib=demo.library(); field=lib['collection'][0];field['encounter_id']='intake'
        build=compile_study(demo.protocol(),lib)
        rows=[r for r in build['artifacts']['ecrf'] if r['concept']==field['concept']]
        self.assertTrue(any(r['encounter_id']=='intake' and r['classification']=='Reused' for r in rows))
        self.assertTrue(all(r['library_id'] is None and r['classification'] is None for r in rows if r['encounter_id']=='follow'))

    def test_explicit_scope_is_honored_in_cached_review_only_hints(self):
        base=dict(id='aa',concept='Prism gradient',activity_name='Prism gradient',route='EDC',evidence=['P'])
        obs=[dict(base,id=oid,encounter_id=visit) for oid,visit in [('a','intake'),('b','follow'),('c',None)]]
        for sc in [dict(encounter_ids=['intake']),dict(encounter_id='intake')]:
            with self.subTest(scope=sc):
                f=hint('Prism gradient','F','zz',**sc)
                rows=build_collection(dict(study_id='S',obligations=obs),dict(collection=[f],collection_semantics_partial=True))['ecrf']
                self.assertEqual([True,False,False],[bool(r['candidate_forms']) for r in rows])
                self.assertIsNone(rows[1]['form_oid'])

    def test_malformed_explicit_visit_list_cannot_act_as_wildcard(self):
        for val in [[],None,'intake',['intake',''],[True]]:
            with self.subTest(val=val):
                lib=demo.library(); lib['collection'][0]['encounter_ids']=val
                self.assertFalse(any(r['classification']=='Reused' for r in
                   compile_study(demo.protocol(),lib)['artifacts']['ecrf']))
