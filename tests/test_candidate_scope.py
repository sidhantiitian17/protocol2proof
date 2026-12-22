import unittest

from protocol2proof.candidate_scope import permits_edc_review, supplemental_axes


def obligation(**kwargs):
    return {**dict(id='obl', design_id='design', timeline_id='timeline', instance_id='instance',
                   activity_id='activity', concept_id='concept', encounter_id='visit',
                   activity_name='Amber Assessment', concept='Amber Assessment',
                   evidence=['protocol:scheduled-instance'], route='unknown',
                   route_evidence=['protocol:data-source']), **kwargs}


def form(**kwargs):
    return {**dict(form_name='Amber Assessment', form_oid='form', is_log=True,
                   evidence=['catalogue:definition']), **kwargs}


class CandidateScopeTests(unittest.TestCase):
    def test_external_video_review_is_not_the_site_edc_assessment(self):
        ob = obligation(source='EDC; video reviewed centrally (external)')
        self.assertTrue(permits_edc_review(ob, form()))
        self.assertFalse(permits_edc_review(ob, form(form_name='Central Video Review')))
        for changed in ['EDC if video reviewed centrally (external)', 'Local imaging; central video review',
                        'EDC; video reviewed centrally (external); source not confirmed']:
            self.assertFalse(permits_edc_review(dict(ob, source=changed), form()))
        self.assertFalse(permits_edc_review(dict(ob, route_evidence=[]), form()))

    def test_summary_only_requires_exact_summary_identity_on_source_and_form(self):
        ob = obligation(source='Amber vendor (external) summary entered in EDC', concept='Amber summary')
        self.assertTrue(permits_edc_review(ob))
        self.assertTrue(permits_edc_review(ob, form(form_name='Amber summary')))
        for title in ['Amber assessment','Blue summary','Amber raw stream','Summary']:
            self.assertFalse(permits_edc_review(ob, form(form_name=title)), title)
        self.assertFalse(permits_edc_review(dict(ob, concept='Amber raw stream'), form(form_name='Amber summary')))
        self.assertFalse(permits_edc_review(dict(ob, source='Not an amber vendor (external) summary entered in EDC'), form(form_name='Amber summary')))

    def test_independent_occurrence_and_log_require_two_cited_instructions_for_this_form(self):
        ob = obligation(route='EDC', description='Complete the Amber Assessment at this visit and log each episode between visits.',
                        description_evidence=['protocol:description'])
        expected=['catalogue:definition','protocol:data-source','protocol:description','protocol:scheduled-instance']
        self.assertEqual(supplemental_axes(ob, form()), {'LOGS':expected, 'visit':expected})
        for changed in [dict(condition='Only if enrolled'),dict(condition_scopes=[{'text':'If randomized'}]),
                        dict(description_evidence=[]),dict(visit_label='Unscheduled',instance_id=None),dict(timeline_id=None),
                        dict(route='vendor'),dict(concept_id=None,activity_name='Blue assessment')]:
            self.assertEqual(supplemental_axes(dict(ob, **changed), form()), {}, changed)
        for changed in [dict(form_name='Blue assessment'),dict(is_log=False),dict(evidence=[])]:
            self.assertEqual(supplemental_axes(ob,form(**changed)),{},changed)

    def test_does_not_project_across_axes_from_schedule_or_log_capability_alone(self):
        for desc in ['Complete the Amber Assessment at this visit.', 'Log each episode between visits.',
                     'Do not complete the Amber Assessment at this visit and log each episode between visits.',
                     'Complete the Amber Assessment at this visit and log each episode between visits if unblinded.',
                     'Complete the Blue Assessment at this visit and log each episode between visits.']:
            ob=obligation(route='EDC', description=desc,description_evidence=['protocol:description'])
            self.assertEqual(supplemental_axes(ob,form()),{},desc)

class ConditionalSpecimenWitness(unittest.TestCase):
    @staticmethod
    def source():
        text=('Only for participants in the amber cohort. Serum test at Baseline (central laboratory); '
              'urine tests at other indicated visits (local).')
        return obligation(source='Serum: central laboratory; Urine: EDC (local)',visit_label='Visit 4 – Week 12',
                          condition=text,condition_scopes=[{'text':text,'applies_to':['activity'],
                                                           'context_ids':[],'evidence':['protocol:condition']}])
    def test_scheduled_instance_with_explicit_conditional_route_is_review_only(self):
        from protocol2proof.candidate_scope import supplemental_route_refs
        o=self.source()
        self.assertTrue(permits_edc_review(o,form()))
        self.assertEqual(supplemental_route_refs(o),['protocol:condition','protocol:data-source','protocol:scheduled-instance'])
        self.assertFalse(permits_edc_review(o,form(specimen='serum')))
        self.assertTrue(permits_edc_review(o,form(specimen='urine')))

    def test_full_visit_label_not_a_followup_substring(self):
        o=self.source()
        for label in ['Week 12 – cancelled','Week 12 - status unknown','Week 3 – unscheduled before treatment',
                      'Week 12 (safety follow-up cancelled)','Week 12 if eligible','Delayed: Week 12',
                      'Screening/Week 4','Visit 4 - Day -14','Week 12 (Site discretion)',
                      'Week 12 (primary endpoint) superseded','Visit 2 — Cycle 1 Day 1']:
            self.assertFalse(permits_edc_review(dict(o, visit_label=label),form()),label)
        for label in ['Week 12',' Visit 4 — Week 12  ','Visit 7: Month 6 (Cycle 7 Day 1)',
                      'Visit 12 - Week 52 (EOT)','Week 57 Safety Follow-up',
                      'Cycle 2 Day 1','Week 26 (primary endpoint)']:
            self.assertTrue(permits_edc_review(dict(o, visit_label=label),form()),label)

    def test_untyped_or_named_conflicts_cannot_be_accepted(self):
        o=self.source()
        for label in ['Serum assay', 'Central laboratory pregnancy result','Serum/urine result']:
            self.assertFalse(permits_edc_review(o,form(form_name=label)),label)
        for word in ['skipped','withheld','absent']:
            text=o['condition'].replace('Serum test ',f'Serum {word} ').replace('urine tests ',f'urine {word} ')
            self.assertFalse(permits_edc_review(dict(o,condition=text,condition_scopes=[
                dict(o['condition_scopes'][0],text=text)]),form()),word)

    def test_unbound_or_contradictory_source_abstains(self):
        o=self.source()
        for change in [dict(visit_label='Visit 1 – Baseline'),dict(visit_label='Visit 1 – Screening/Baseline'),
                       dict(visit_label='Unknown'),dict(visit_label=None),dict(visit_label='Visit 10'),
                       dict(instance_id=None),dict(evidence=[]),dict(specimen='serum'),
                       dict(source='Urine: central laboratory; serum: EDC (local)'),dict(source='EDC or local'),
                       dict(condition_scopes=[dict(o['condition_scopes'][0],applies_to=['another'])]),
                       dict(condition_scopes=[dict(o['condition_scopes'][0],context_ids=['unresolved'])]),
                       dict(condition_scopes=[dict(o['condition_scopes'][0],evidence=[])]),
                       dict(condition=o['condition']+' Override if necessary.')]:
            self.assertFalse(permits_edc_review(dict(o, **change),form()),change)
