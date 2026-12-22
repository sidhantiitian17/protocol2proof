import unittest
from protocol2proof.source_identity import candidate_identity

def row(oid='PRF',title='Breathing Diary',words='night symptoms; BDQ'):
    return dict(id=oid+'.ITEM',form_oid=oid,field_oid='ITEM',form_name=title,form_keywords=words,form_domain='QS',route='EDC',evidence=['/lib/'+oid])
def source(title='Daily BDQ assessment'):
    return dict(id='ob',activity_name=title,concept=title,domain='QS',route='edc',evidence=['/activity'],description_evidence=['/activity/description'])
class SourceIdentityTests(unittest.TestCase):
    def test_sources_not_a_sponsor_assignment(self):
        o=source();o.update(condition='when indicated',description='Event-driven; only when indicated.')
        h=candidate_identity(o,[row()]);self.assertEqual(h['form_oid'],'PRF')
        self.assertEqual(h['source_identity']['usage'],'conditional_event');self.assertNotIn('field_oid',h)
    def test_prevent_shared_abbreviation_and_irrelevant_route(self):
        self.assertIsNone(candidate_identity(source(),[row(),row('CLONE','Different Form')]))
        self.assertIsNone(candidate_identity(dict(source(),route='vendor'),[row()]))
    def test_administrative_only_generic_and_derived_do_not_count(self):
        self.assertIsNone(candidate_identity(source('Baseline result assessment'),[row(title='Baseline',words='result')]))
        self.assertIsNone(candidate_identity(source(),[dict(row(),acquisition_role='derived_read_only')]))
    def test_confounders_and_unsourced_synonyms_abstain(self):
        for title in ('BDQ versus BPQ','No BDQ','Historical BDQ not collected'):
            self.assertIsNone(candidate_identity(source(title),[row()]))
        self.assertIsNone(candidate_identity(dict(source('instrument'),concept_synonyms=[{'label':'BDQ'}]),[row()]))
    def test_specific_keyword_requires_domain_and_uniqueness(self):
        o=source('Daily night symptoms questionnaire')
        self.assertEqual(candidate_identity(o,[row()])['source_identity']['kind'],'catalogue_keyword')
        self.assertIsNone(candidate_identity(dict(o,domain=None),[row()]))

class MissingDomainTests(unittest.TestCase):
    def test_absent_domain_only_whole_unique_title_can_be_suggested(self):
        ob=dict(source('Breathing Diary'),domain=None)
        self.assertEqual('domain_not_supplied',candidate_identity(ob,[row()])['source_identity']['domain_basis'])
        self.assertIsNone(candidate_identity(dict(ob,activity_name='Daily BDQ',concept='Daily BDQ'),[row()]))
        self.assertIsNone(candidate_identity(ob,[row(),dict(row('OTHER'),form_domain='ZZ')]))
    def test_negated_description_and_multiple_version_abstain(self):
        o=dict(source(),description='Do not perform the BDQ assessment.')
        self.assertIsNone(candidate_identity(o,[row()]))
        self.assertIsNone(candidate_identity(source('BDQ version 1 or version 2'),[row()]))
