import unittest
from test_collection import build,obligation,item
from protocol2proof.provenance import scope_matches
class CollectionGuards(unittest.TestCase):
    def test_explicit_null_and_unresolved_subject_or_role_never_reuse(self):
        for patch in (dict(timeline_id=None),dict(encounter_id=None),dict(participant_id='another'),
                      dict(acquisition_role='administrative_read_only'),dict(acquisition_role='unrecognised')):
            with self.subTest(patch=patch):
                out=build(items=[item(**patch)])
                self.assertNotEqual('Reused',out['ecrf'][0]['classification'])
                self.assertIsNone(out['ecrf'][0]['library_id'])
    def test_same_visit_label_and_encounter_id_on_distinct_timelines_do_not_merge(self):
        v=build(obs=[obligation(id='a',timeline_id='main'),obligation(id='b',timeline_id='extension')])['collation'][0]['visits']
        self.assertEqual({'main','extension'},{r['timeline_id'] for r in v})
        self.assertTrue(all(len(r['obligation_ids'])==1 for r in v))
    def test_verifier_rejects_present_but_null_id(self):
        self.assertFalse(scope_matches(obligation(),item(encounter_id=None)))

class LogClaimGuard(unittest.TestCase):
    def test_dictionary_capability_explained_but_not_attestable_as_study_usage(self):
        from protocol2proof import demo,review
        from protocol2proof.service import compile_study
        lib=demo.library();lib['collection'][0]['is_log']=True
        b=compile_study(demo.protocol(),lib);r=next(r for r in b['artifacts']['collation'] if 'LOGS' in r['axes'])
        deps=review.dependencies_for(dict(ledger=b['study'],artifacts=b['artifacts'],library=lib),'collation',r)
        self.assertEqual('dictionary_capability_only',r['log_usage_status'])
        with self.assertRaisesRegex(ValueError,'LOGS'):
            review.approval_record(r,'reviewer','looked at draft',deps)
        # A self-asserted status is not evidence, including older rows without a status.
        for flag in ('verified',None):
            with self.assertRaisesRegex(ValueError,'LOGS'):
                review.approval_record(dict(r,log_usage_status=flag),'reviewer','reviewed',deps)
