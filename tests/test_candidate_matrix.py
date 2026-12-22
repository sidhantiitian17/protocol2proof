import unittest
from protocol2proof.candidate_matrix import build_candidate_matrix

def fixture():
    ob=dict(id='O',activity_id='A',concept_id='C',activity_name='Observe amber density',concept='Amber Density',
            design_id='D',timeline_id='T',instance_id='I',encounter_id='E',source='site EDC',route='EDC',
            route_evidence=['protocol:route'],evidence=['protocol:visit'],condition_scopes=[])
    item=dict(id='row',route='EDC',field_oid='f',form_oid='F',form_name='Amber Density',form_keywords='density',form_domain='Z',
              is_log=False,evidence=['catalogue:form'])
    return ob,item

def rows(ob,items):
    return build_candidate_matrix({'study_id':'DEMO','version':'1','obligations':[ob]},
                                 {'collection':items}, {'ecrf':[]})['rows']

class ReviewMatrix(unittest.TestCase):
    def test_cited_exact_identity_and_slot_only(self):
        ob,item=fixture()
        r,=rows(ob,[item])
        self.assertEqual((r['form_oid'],r['encounter_id'],r['review_state']),('F','E','pending'))
        self.assertEqual(r['obligation_ids'],['O'])
        self.assertFalse(r['clinical_signoff'])
        self.assertIn('protocol:visit',r['evidence'])
        self.assertIn('catalogue:form',r['evidence'])
    def test_duplicate_identity_abstains(self):
        ob,item=fixture()
        self.assertEqual(rows(ob,[item,dict(item,form_oid='G')]),[])
    def test_uncited_negated_disjunctive_and_wrong_scope(self):
        ob,item=fixture()
        for change in [dict(evidence=[]),dict(route='vendor'),dict(activity_name='Do not collect amber density'),
                       dict(concept='Either amber density or blue density'),dict(instance_id=None)]:
            self.assertFalse(rows(dict(ob,**change),[item]),change)
        self.assertFalse(rows(ob,[dict(item,encounter_ids=['different'])]))
    def test_missing_visit_not_log_and_event_only_not_scheduled(self):
        ob,item=fixture()
        self.assertFalse(rows(dict(ob,encounter_id=None),[item]))
        for flag,expected in [(True,['LOGS']),(False,[])]:
            r=rows(dict(ob,description='Event-driven; completed whenever an episode occurs.',description_evidence=['p:d']),
                   [dict(item,is_log=flag)])
            self.assertEqual([x['encounter_id'] for x in r],expected)

class MixedAndUnscheduled(unittest.TestCase):
    def test_explicit_site_capture_unknown_subroute_not_inferred(self):
        ob,item=fixture()
        for source,n in [('EDC (local read, central over-read)',1),('external or EDC',0),
                         ('EDC not collected',0),('EDC (no local collection)',0)]:
            self.assertEqual(len(rows(dict(ob,route='unknown',source=source),[item])),n,source)
    def test_event_anchor_and_incompatible_conditions(self):
        ob,item=fixture()
        ob.update(timeline_id=None,instance_id=None,encounter_id=None,
                  description='Event-driven',description_evidence=['p:description'],
                  condition='Completed whenever symptom occurs.',
                  condition_scopes=[{'text':'Completed whenever symptom occurs.','applies_to':['A'],'evidence':['p:c']}])
        self.assertEqual([x['encounter_id'] for x in rows(ob,[dict(item,is_log=True)])],['LOGS'])
        self.assertEqual(rows(dict(ob,condition_scopes=[]),[dict(item,is_log=True)]),[])
    def test_bare_generic_and_wrong_modality_not_identical(self):
        ob,item=fixture()
        ob.update(concept='Trial specimen',activity_name='Trial specimen')
        self.assertEqual(rows(ob,[dict(item,form_name='Study specimen collection',form_keywords='sample')]),[])
    def test_event_ledger_is_not_new_form_per_scheduled_review(self):
        ob,item=fixture()
        ob.update(activity_name='Adverse events',concept='Adverse event assessment')
        item.update(form_name='Adverse Events',form_domain='AE',is_log=True,cdash_variable='AEONGO')
        self.assertEqual([r['encounter_id'] for r in rows(ob,[item])],['LOGS'])

    def test_log_capability_without_independent_source_evidence_is_not_a_log(self):
        ob,item=fixture()
        self.assertEqual([r['encounter_id'] for r in rows(ob,[dict(item,is_log=True)])],['E'])

    def test_condition_witness_remains_local_to_its_visit(self):
        a,x=fixture(); b=dict(a,id='O2',instance_id='I2',encounter_id='E2',condition='Only after confirmation')
        led={'study_id':'DEMO','version':'1','obligations':[a,b]}
        out=build_candidate_matrix(led,{'collection':[x]})
        self.assertEqual([(r['encounter_id'],r['witnesses'][0]['condition']) for r in out['rows']],
                         [('E',None),('E2','Only after confirmation')])
        self.assertEqual([r['obligation_ids'] for r in out['rows']],[['O'],['O2']])
    def test_vendor_only_unknown_role_and_alternative_veto(self):
        a,x=fixture()
        for y in [dict(x,route='vendor'),dict(x,acquisition_role='unrecognized'),dict(x,study_version='2')]:
            self.assertFalse(rows(a,[y]))
        self.assertFalse(rows(dict(a,description='Do not collect amber density.'),[x]))
    def test_return_is_separate_and_cannot_alter_existing_build(self):
        import copy
        a,x=fixture(); prior={'ecrf':[{'form_oid':'Unrelated'}]};before=copy.deepcopy(prior)
        out=build_candidate_matrix({'obligations':[a]}, {'collection':[x]}, prior)
        self.assertEqual(prior,before)
        self.assertTrue(out['review_only'])
        self.assertEqual([r['form_oid'] for r in out['rows']],['F'])
