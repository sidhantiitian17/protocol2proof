from unittest import TestCase
from protocol2proof.form_considerations import build_form_considerations

def prop(i,name):return dict(id=i,label=name,enabled=True,datatype='decimal',evidence=['/bc/'+i])
def item(i,name,**kw):
    return dict(form_oid='PR',form_name='Prism Instrument',id='PR.'+i,field_oid=i,form_domain='ZX',
                domain='ZX',route='EDC',concept=name,data_type_raw='float',evidence=['catalogue#'+i],
                field_metadata_evidence={'data_type_raw':'catalogue#type'+i})|kw

class TestConsiderations(TestCase):
    def setUp(self):
        self.ob=dict(id='O',design_id='D',timeline_id='T',instance_id='I',encounter_id='E',activity_id='A',concept_id='B',
                     concept='Other source title',activity_name='Instrument reading',domain='ZX',route='EDC',
                     route_evidence=['/source'],condition='conditional',condition_scopes=[dict(id='C',text='conditional',applies_to=['A'],context_ids=[],evidence=['/C'])],
                     evidence=['/instance','/activity','/encounter'],concept_properties=[prop('P','Radial displacement'),prop('Q','Angular drift')])
        self.fs=[item('X','Radial displacement'),item('Y','Angular drift')]
    def rows(self,**kw):
        return build_form_considerations(dict(study_id='S',version='1',obligations=[self.ob|kw]),{'collection':self.fs})['rows']
    def test_two_typed_independent_witnesses_exact_occur_not_approval(self):
        row,=self.rows()
        self.assertEqual(('PR','E','I','T','conditional'),tuple(row[k] for k in ('form_oid','encounter_id','instance_id','timeline_id','condition')))
        self.assertEqual(2,len(row['property_witnesses']))
        self.assertFalse(row['clinical_signoff']);self.assertFalse(row['study_applicable'])
    def test_unsupported_or_one_field_no_hypothesis(self):
        self.fs.pop()
        self.assertEqual([],self.rows())
        self.fs.append(item('Y','Angular drift',instance_id='unrelated'))
        self.assertEqual([],self.rows())
    def test_no_other_visit_or_logs(self):
        self.assertEqual([],self.rows(instance_id=None))
        self.fs=[x|dict(is_log=True) for x in self.fs]
        self.assertEqual(['E'],[r['encounter_id'] for r in self.rows()])
    def test_external_route_kept_as_explicit_block_not_review_proposal(self):
        row,=self.rows(route='vendor')
        self.assertEqual('non_edc_route',row['reason']);self.assertFalse(row['review_candidate'])
    def test_distinct_exact_titles_remain_ambiguous(self):
        self.fs.append(item('Z','Weight',form_oid='PR2'))
        self.assertTrue(all(r['reason']=='ambiguous_form_identity' for r in self.rows(concept='Prism Instrument')))
        self.assertEqual({'PR','PR2'},{r['form_oid'] for r in self.rows(concept='Prism Instrument')})
    def test_no_fabrication_by_dangling_condition_or_missing_source_refs(self):
        self.assertEqual([],self.rows(condition_scopes=[]))
        self.assertEqual([],self.rows(evidence=[]))
    def test_cited_event_wording_without_declaration_explains_block_not_logs_cell(self):
        row,=self.rows(description='Event-driven instrument completion',description_evidence=['/desc'])
        self.assertEqual('unsupported_log_channel',row['log_axis_reason'])
        self.assertIn('/desc',row['evidence'])
        self.assertEqual('E',row['encounter_id'])
    def test_decision_trace_bridges_exact_nonselected_with_independent_edges(self):
        from protocol2proof.candidate_matrix import build_candidate_decision_trace,build_candidate_matrix
        led=dict(study_id='S',version='1',obligations=[self.ob])
        lib={'collection':self.fs}
        self.assertEqual([],build_candidate_matrix(led,lib)['rows'])
        row,=build_candidate_decision_trace(led,lib)['rows']
        self.assertEqual(('PR','E'),(row['form_oid'],row['encounter_id']))
        w,=row['witnesses']
        self.assertEqual('NONSELECTED_TYPED_FORM_WITNESS',w['reason_code'])
        self.assertIn('/bc/P',w['source_evidence'])
        self.assertIn('catalogue#typeX',w['catalogue_evidence'])
        self.assertFalse(w['clinical_signoff'])
        self.assertEqual([],build_candidate_decision_trace(led,{'collection':self.fs[:1]})['rows'])
