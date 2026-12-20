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


class TypedFormIdentityTests(unittest.TestCase):
    def test_exact_catalogue_alias_in_matching_domain_becomes_form_only(self):
        res=collect([hint('Signal tracking log','F1','LGR; lamp gradient response',form_domain='ZZ')],
                    concept='LGR',activity_name='Measure baseline trajectories',domain='ZZ')
        row=res['ecrf'][0]
        self.assertEqual(('F1',True,None,None,'pending'),tuple(row[k] for k in
                         ('form_oid','proposal_only','classification','field_oid','review_state')))
        self.assertIn('alias',row['candidate_forms'][0]['rank_basis'])
        self.assertEqual(['F1'],[c['form_oid'] for c in res['collation']])

    def test_alias_needs_unique_form_domain_evidence_and_whole_phrase(self):
        base=hint('Signal tracking log','F1','LGR; lamp gradient response',form_domain='ZZ')
        examples=[
          (dict(concept='LGR',domain=None),[base]),
          (dict(concept='LGR',domain='XY'),[base]),
          (dict(concept='Lamp',domain='ZZ'),[base]),
          (dict(concept='LGR',domain='ZZ'),[base,dict(base,id='F2-x',form_oid='F2')]),
        ]
        for attrs,forms in examples:
            with self.subTest(attrs=attrs,forms=len(forms)):
                res=collect(forms,activity_name='Routine visit',**attrs)
                self.assertIsNone(res['ecrf'][0]['form_oid'])

    def test_sourced_multiword_form_title_can_be_found_in_long_named_activity(self):
        res=collect([hint('Prism reading','FR','refraction')],
                    concept='Angle',activity_name='Collect baseline Prism reading before administration of scheduled regimen')
        self.assertEqual('FR',res['ecrf'][0]['form_oid'])
        self.assertIsNone(res['ecrf'][0]['field_oid'])

    def test_negated_activity_never_assigns_a_draft_form_or_suggests_it(self):
        out=collect([hint('Prism reading','FR','refraction')],
                    concept='Prism reading',activity_name='Do not perform Prism reading')
        self.assertFalse(out['collation'])
        self.assertFalse(out['ecrf'][0]['candidate_forms'])

    def test_partially_typed_citation_cannot_turn_an_equal_label_into_field_reuse(self):
        item=hint('Observations','F','zz',concept='Solstice response',field_oid='FIELD',domain='ZZ',cdash_variable='VX')
        row=collect([item],domain='ZZ')['ecrf'][0]
        self.assertEqual((None,None,None),tuple(row[k] for k in ('classification','field_oid','cdash_variable')))

    def test_conflicting_stated_instrument_editions_never_become_candidates(self):
        item=hint('Aurora spectrum edition 3','S3','spectral assessment')
        res=collect([item],concept='Aurora spectrum edition 2',activity_name='Perform instrument')
        self.assertFalse(res['collation'])
        self.assertFalse(res['ecrf'][0]['candidate_forms'])

    def test_version_numbers_are_not_visit_numbers(self):
        res=collect([hint('Aurora spectrum edition 2','S2','spectral measurement')],
                    concept='Aurora spectrum edition 2',activity_name='Collect at visit 3')
        self.assertEqual('S2',res['ecrf'][0]['form_oid'])

    def test_explicit_alternative_names_are_not_an_unconditional_draft_assignment(self):
        res=collect([hint('Aurora spectrum','AS','refraction')],
                    concept='Choose instrument',activity_name='Collect either Aurora spectrum or Prism vibration')
        row=res['ecrf'][0]
        self.assertIsNone(row['form_oid'])
        self.assertEqual(['AS'],[c['form_oid'] for c in row['candidate_forms']])

    def test_explicit_not_required_is_pending_scope_not_scheduled_form(self):
        res=collect([hint('Prism reading','FR','refraction')],
                    concept='Prism reading',activity_name='Prism reading not required')
        self.assertFalse(res['collation'])
        self.assertFalse(res['ecrf'][0]['candidate_forms'])

    def test_range_of_editions_does_not_choose_one_even_if_catalogue_has_only_one(self):
        res=collect([hint('Aurora spectrum edition 2','S2','calibration')],
                    concept='Aurora spectrum edition 2–4',activity_name='Complete Aurora spectrum')
        self.assertFalse(res['collation'])
