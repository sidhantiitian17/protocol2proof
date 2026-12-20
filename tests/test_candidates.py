import unittest

from protocol2proof.collection import build_collection


def hint(name, oid, keywords, **kwargs):
    return dict(id=oid+'-item',form_oid=oid,form_name=name,form_keywords=keywords,
                route='edc', evidence=['source:'+oid], **kwargs)


def collect(items, **overrides):
    ob = dict(id='local',concept='Solstice response',activity_name='Schedule',
              route='edc',evidence=['protocol:fixture'])
    ob.update(overrides)
    return build_collection(dict(study_id='S',obligations=[ob]),
                            dict(collection=items,collection_semantics_partial=True))


class RankedFormRetrievalTests(unittest.TestCase):
    def test_alias_retrieval_records_terms_and_both_sources_but_does_not_map(self):
        item=hint('Observations','OBS','Solstice response')
        out=collect([item]); row=out['ecrf'][0]
        self.assertEqual(['OBS'], [p['form_oid'] for p in row['candidate_forms']])
        h=row['candidate_forms'][0]
        self.assertIn('solstice',h['shared_terms'])
        self.assertIn('source:OBS',h['evidence'])
        self.assertEqual(['protocol:fixture'],h['query_evidence'])
        self.assertEqual((None,None,None,'pending'),tuple(row[k] for k in ('form_oid','field_oid','classification','review_state')))
        self.assertFalse(out['collation'])

    def test_tied_hints_cite_actual_form_and_remain_unassigned(self):
        forms=[hint('Echo','Z','Solstice response'),hint('Shadow','A','Solstice response')]
        before=collect(forms); after=collect(forms[::-1])
        self.assertEqual(before,after)
        self.assertEqual(['A','Z'],[p['form_oid'] for p in before['ecrf'][0]['candidate_forms']])
        self.assertFalse(before['collation'])

    def test_known_conflict_and_generic_words_return_no_candidates(self):
        self.assertFalse(collect([hint('Observations','A','Solstice response',specimen='water')],specimen='air')['ecrf'][0]['candidate_forms'])
        self.assertFalse(collect([hint('Study Visit','A','routine assessment')],concept='Routine assessment',activity_name='Study visit')['ecrf'][0]['candidate_forms'])
