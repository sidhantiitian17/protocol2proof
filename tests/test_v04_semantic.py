"""Original fixture-based contracts; no organizer or sponsor assets."""
import unittest

from test_ingest import example, ext
from protocol2proof.ingest import load_protocol


class RouteGrammarTests(unittest.TestCase):
    def test_contrast_has_one_explicit_destination(self):
        for text, expected in [('EDC instead of external vendor','EDC'),
                               ('External vendor rather than EDC','vendor')]:
            with self.subTest(text=text):
                self.assertEqual(expected,route(text))

    def test_unrecognized_source_narratives_are_never_routed_by_token_presence(self):
        for text in ['EDC awaits vendor decision','EDC was retired; external vendor pending',
                     'vendor may forward to EDC','Former EDC']:
            with self.subTest(text=text): self.assertEqual('unknown',route(text))

    def test_explicit_affirmative_joint_routes_remain_joint(self):
        self.assertEqual('both', route('EDC and external vendor'))


def route(text):
    p=example()
    p['study']['versions'][0]['studyDesigns'][0]['activities'][0]['extensionAttributes']=[ext('dataSource',text)]
    return next(o for o in load_protocol(p)['obligations'] if o['concept_id'])['route']


class QualifierGrammarTests(unittest.TestCase):
    def test_clinician_and_specialty_noun_phrases_qualify_site_edc(self):
        for text in ('EDC (trained occupational therapist)','EDC (blinded raters)',
                     'EDC (internal medicine)','EDC (accredited pathology laboratory report)',
                     'EDC (occupational therapist / clinician)'):
            with self.subTest(text=text): self.assertEqual('EDC',route(text))

    def test_non_neutral_qualifier_is_not_a_care_setting(self):
        for text in ['EDC (local vendor)','EDC (local retired)',
                     'EDC (trained therapist pending approval)','EDC (blinded but discontinued)']:
            with self.subTest(text=text): self.assertEqual('unknown',route(text))

    def test_explicit_compartment_pair_uses_exact_typed_specimen_at_obligation(self):
        p=example(); v=p['study']['versions'][0]
        v['studyDesigns'][0]['activities'][0]['extensionAttributes']=[ext('dataSource','Plasma: external vendor; Saliva: EDC')]
        for c,specimen in zip(v['biomedicalConcepts'],['Saliva','unlisted']):
            c['extensionAttributes']=[ext('specimen',specimen)]
        rows={r['concept_id']:r for r in load_protocol(p)['obligations']}
        self.assertEqual(('EDC','unknown'),(rows['c1']['route'],rows['c2']['route']))
        self.assertIn('/studyDesigns/',rows['c1']['route_evidence'][0])

    def test_multiple_compartment_clauses_or_missing_qualifier_never_choose_first(self):
        p=example();v=p['study']['versions'][0]
        v['studyDesigns'][0]['activities'][0]['extensionAttributes']=[ext('dataSource','Plasma: EDC; Plasma: vendor')]
        v['biomedicalConcepts'][0]['extensionAttributes']=[ext('specimen','Plasma')]
        self.assertEqual('unknown',next(r for r in load_protocol(p)['obligations'] if r['concept_id']=='c1')['route'])
