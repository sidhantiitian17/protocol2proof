"""Source-backed proposals, not clinical approval. Invented examples only."""
import unittest
from test_candidates import collect, hint
from protocol2proof.collection import build_collection


def alias(label):
    return {'label':label,'evidence':['protocol:synonym']}

def prop(name,datatype,enabled=True):
    return dict(label=name,datatype=datatype,enabled=enabled,evidence=['protocol:property'])

def field(oid,dtype):
    return hint('Peripheral measurements',oid,'status',concept='Meteor count',form_domain='ZZ',
                 data_type_raw=dtype,field_metadata_evidence={'data_type_raw':'spec:Fields!D8'})

class RetrievalTests(unittest.TestCase):
    def test_named_synonym_matches_complete_domain_specific_title_with_bilateral_citations(self):
        res=collect([hint('Mosaic arc','M','rare',form_domain='ZZ')],domain='ZZ',
                    concept_synonyms=[alias('Mosaic arc')])
        row=res['ecrf'][0]
        self.assertEqual((True,'M',None,None),tuple(row[k] for k in ('proposal_only','form_oid','field_oid','classification')))
        self.assertIn('protocol:synonym',row['evidence'])
        self.assertIn('source:M',row['evidence'])

    def test_shared_source_alias_never_resolves_across_two_forms(self):
        res=collect([hint('Mosaic arc','A','rare',form_domain='ZZ'),hint('Mosaic arc','B','rare',form_domain='ZZ')],
                    domain='ZZ',concept_synonyms=[alias('Mosaic arc')])
        self.assertFalse(res['collation'])
        self.assertEqual(['A','B'],[h['form_oid'] for h in res['ecrf'][0]['candidate_forms']])

    def test_typed_property_role_gives_review_hint_not_field_for_matching_metadata(self):
        out=collect([field('DATE','date'),field('INT','integer')],domain='ZZ',
                    concept_properties=[prop('Meteor count','integer')])
        row=out['ecrf'][0]; h,=row['candidate_forms']
        self.assertEqual('INT',h['form_oid'])
        self.assertIn('protocol:property',h['query_evidence'])
        self.assertIn('spec:Fields!D8',h['evidence'])
        self.assertIsNone(row['form_oid'])
        self.assertIsNone(row['field_oid'])

    def test_missing_type_pointer_or_disabled_property_is_not_support(self):
        for f,p in [(field('Y','integer'),prop('Meteor count','integer',False)),
                     (dict(field('Y','integer'),field_metadata_evidence={}),prop('Meteor count','integer'))]:
            self.assertFalse(collect([f],domain='ZZ',concept_properties=[p])['ecrf'][0]['candidate_forms'])

    def test_obligation_specific_crosswalk_cannot_escape_into_another_identical_visit(self):
        c=dict(field('INT','integer'),concept='Solstice response',field_oid='F',id='C',
               route='edc',crosswalk_obligation_id='first')
        obs=[dict(id=id,concept='Solstice response',route='EDC',evidence=['s']) for id in ['first','second']]
        rows=build_collection({'study_id':'S','obligations':obs},{'collection':[c]})['ecrf']
        self.assertEqual('Reused',rows[0]['classification'])
        self.assertNotEqual('Reused',rows[1]['classification'])
        self.assertNotEqual('F',rows[1]['field_oid'])

    def test_named_synonym_and_independent_same_domain_complete_catalogue_keyword(self):
        data=collect([hint('Unrelated form title','Z','classification;VNX',form_domain='ZZ')],
                    domain='ZZ',concept_synonyms=[alias('VNX')])
        row=data['ecrf'][0]; self.assertEqual('Z',row['form_oid'])
        self.assertIn('protocol:synonym',row['candidate_forms'][0]['query_evidence'])
        self.assertIsNone(row['field_oid'])

    def test_weak_alias_retrieval_cites_the_supporting_source_synonym(self):
        data=collect([hint('Silver summary','Z','classification',form_domain='ZZ')],domain='ZZ',
                     concept_synonyms=[alias('Silver cloud')])
        row=data['ecrf'][0]; self.assertIsNone(row['form_oid'])
        self.assertIn('protocol:synonym',row['candidate_forms'][0]['query_evidence'])
