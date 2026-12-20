"""Synthetic protocol mutations with independent oracles; no sponsor inputs."""
from copy import deepcopy
import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study


def compiled(*, source=None, day_label=None, library=None):
    protocol=demo.protocol()
    design=protocol['study']['versions'][0]['studyDesigns'][0]
    if source:
        design['activities'][0]['extensionAttributes'][0]['valueString']=source
    if day_label:
        design['scheduleTimelines'][0]['timings'][0]['valueLabel']=day_label
    return compile_study(protocol,library or demo.library())


class CrossLane(unittest.TestCase):
    def test_supported_absolute_and_relative_day_agree(self):
        b=compiled(day_label='Day 15')
        self.assertEqual({15},{r['target_day'] for r in b['study']['obligations'] if r['encounter_id']=='follow'})

    def test_contradictory_absolute_day_does_not_override_anchor(self):
        # Day 1 plus 14 days cannot also be Day 30; neither can drive edit limits.
        b=compiled(day_label='Day 30')
        follow=[r for r in b['artifacts']['edit_checks'] if r['encounter_id']=='follow']
        self.assertEqual([(None,None)]*2,[(r['lower_day'],r['upper_day']) for r in follow])

    def test_route_does_not_assign_a_negated_destination(self):
        b=compiled(source='EDC without external vendor')
        rs=[r for r in b['study']['obligations'] if r['activity_id']=='as']
        self.assertEqual(2,len(rs))
        self.assertTrue(all(r['route'] in {'EDC','unknown'} for r in rs))
        self.assertFalse([r for r in b['artifacts']['dta'] if r['concept']=='Comfort score'])

    def test_dual_source_positive_control_reaches_both_families(self):
        b=compiled(source='EDC and external vendor')
        self.assertTrue(any(r['concept']=='Comfort score' for r in b['artifacts']['dta']))
        self.assertTrue(any(r['concept']=='Comfort score' for r in b['artifacts']['ecrf']))

    def test_visit_specific_dmp_limit_never_on_other_visit(self):
        lib=demo.library()
        lib['dmp'][0].update(encounter_id='follow',threshold=5)
        b=compiled(library=lib)
        row_obs={o['id']:o for o in b['study']['obligations']}
        rows=[(row_obs[r['obligation_ids'][0]]['encounter_id'],r['threshold']) for r in b['artifacts']['dmp'] if r.get('item_id')=='plan-comfort']
        self.assertIn(('follow',5),rows)
        self.assertNotIn(('intake',5),rows)

    def test_visit_specific_vendor_code_withheld_at_intake(self):
        lib=demo.library();lib['vendor_tests'][0]['encounter_id']='follow'
        b=compiled(library=lib)
        row=next(r for r in b['artifacts']['dta'] if r['concept']=='Lantern assay')
        self.assertIsNone(row['vendor_code'])

    def test_sdtm_mapping_only_at_permitted_visit(self):
        lib=demo.library();lib['sdtm']=[dict(id='qa-follow-only',concept='Comfort score',approved=True,
            evidence=['fixture:independent/follow'],domain='QS',variable='QSORRES',method='direct',
            origin='CRF',encounter_id='follow')]
        b=compiled(library=lib)
        obs={o['id']:o for o in b['study']['obligations']}
        mapped={obs[r['obligation_ids'][0]]['encounter_id'] for r in b['artifacts']['sdtm']
                if r.get('mapping_id')=='qa-follow-only'}
        self.assertEqual({'follow'},mapped)

    def test_duplicate_relative_link_does_not_create_fixed_window(self):
        p=demo.protocol();tl=p['study']['versions'][0]['studyDesigns'][0]['scheduleTimelines'][0]
        d=p['study']['versions'][0]['studyDesigns'][0]
        del d['encounters'][1]['scheduledAtId']
        second=deepcopy(tl['timings'][0]);second.update(id='other',value='P20D');tl['timings'].append(second)
        b=compile_study(p,demo.library())
        fs=[r for r in b['artifacts']['edit_checks'] if r['encounter_id']=='follow']
        self.assertEqual([(None,None)]*2,[(r['lower_day'],r['upper_day']) for r in fs])

if __name__=='__main__': unittest.main()
