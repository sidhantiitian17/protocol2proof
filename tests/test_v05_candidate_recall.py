"""Invented retrieval fixtures; none of these candidates constitutes a clinical mapping."""
import unittest
from test_candidates import hint, collect


def sample(desc, **kw):
    return collect([hint('Lunar gradient','L','moon arc;MGC',form_domain='ZZ')],
                   domain='ZZ',concept='Study visit',activity_name='Routine measurement',
                   description=desc,description_evidence=['protocol:description'],**kw)


class EvidenceRetrievalTests(unittest.TestCase):
    def test_named_description_with_plural_supplies_cited_review_only_candidate(self):
        out=sample('At screening, record both lunar gradients in the worksheet.')
        row=out['ecrf'][0]; actual=[h['form_oid'] for h in row['candidate_forms']]
        self.assertEqual(['L'],actual)
        hint=row['candidate_forms'][0]
        self.assertIn('protocol:description',hint['query_evidence'])
        self.assertIn('source:L',hint['evidence'])
        self.assertIsNone(row['form_oid']); self.assertIsNone(row['field_oid'])
        self.assertFalse(out['collation'])

    def test_explicit_same_domain_acronym_requires_whole_token_and_citation(self):
        for desc,expected in [('Collect MGC at entry.',['L']),('Collect XMGC tomorrow.',[])]:
            with self.subTest(desc=desc):
                self.assertEqual(expected,[h['form_oid'] for h in sample(desc)['ecrf'][0]['candidate_forms']])
        self.assertFalse(collect([hint('Lunar gradient','L','MGC',form_domain='XY')],
                   concept='Intake',activity_name='Routine',domain='ZZ',description='Collect MGC.',description_evidence=['p:s'])['ecrf'][0]['candidate_forms'])

    def test_guarded_description_is_not_equivalent_to_scheduled_collection(self):
        for desc in ('Do not collect lunar gradients.', 'Record lunar gradients only if authorised.',
                     'Previously collected lunar gradients.', 'Collect spectra instead of lunar gradients.',
                     'Consider lunar gradients.', 'No lunar gradients are to be collected.'):
            with self.subTest(desc=desc):
                self.assertFalse(sample(desc)['ecrf'][0]['candidate_forms'])

    def test_spelling_variant_is_a_review_hint_and_not_a_pretext_for_fuzzy_mapping(self):
        forms=[hint('Signal polarization','P','oscillation',form_domain='ZZ')]
        out=collect(forms,domain='ZZ',concept='Signal polarisation',activity_name='Intake')
        h=out['ecrf'][0]['candidate_forms']
        self.assertEqual('spelling-equivalent source and catalogue term; review hint only',h[0]['rank_basis'])
        self.assertFalse(out['collation'])

    def test_real_ingest_binds_description_to_activity_not_another_concept(self):
        from test_ingest import example
        from protocol2proof.ingest import load_protocol
        p=example(); row=next(r for r in load_protocol(p)['obligations'] if r.get('concept_id'))
        self.assertEqual(['/study/versions/0/studyDesigns/0/activities/0/description'],row.get('description_evidence'))

    def test_supplemental_grounding_never_displaces_an_existing_full_review_queue(self):
        forms=[hint('Xenon '+suffix, suffix, 'phase',form_domain='ZZ')
               for suffix in ('Alpha','Beta','Gamma')]
        forms.append(hint('Delta arc','Delta','curve',form_domain='ZZ'))
        opts=dict(domain='ZZ',concept='Xenon',activity_name='Intake')
        control=collect(forms,**opts)['ecrf'][0]['candidate_forms']
        actual=collect(forms,description='Perform delta arc.',description_evidence=['p:desc'],**opts)['ecrf'][0]['candidate_forms']
        self.assertEqual(3,len(control))
        self.assertEqual([h['form_oid'] for h in control],[h['form_oid'] for h in actual])
