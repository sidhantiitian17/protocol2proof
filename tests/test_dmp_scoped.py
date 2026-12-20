"""Independent fictitious sponsor decisions; no private participant data."""
from copy import deepcopy
import unittest
from protocol2proof.downstream import build_downstream


def sample():
    obs=[dict(id=s,concept='Form return',route='EDC',unit='days',domain='ZZ',evidence=['source:'+s]) for s in ('alpha','beta')]
    ledger=dict(study_id='ALDER',version='3',obligations=obs)
    links=[dict(study_id='ALDER',version='3',obligation_id=o['id'],concept='Form return',
                basis='reviewed_crosswalk',source_ref=o['evidence'][0],item_ref='catalog:item',
                evidence=['decision:'+o['id']],reviewer='Pilot reviewer') for o in obs]
    lib=dict(dmp=[dict(id='ITEM-7',domain='ZZ',report_id='R-9',evidence=['catalog:item'],applicability_links=links)],
             reports=[dict(id='R-9',label='Pilot monitoring',evidence=['catalog:report'])])
    return ledger,lib

def run(ledger,lib):
    return build_downstream(ledger,{},lib)

class DmpScope(unittest.TestCase):
    def test_explicitly_reviewed_link_not_itemid_report_fallback(self):
        l,lib=sample();out=run(l,lib)
        self.assertEqual([r['item_id'] for r in out['dmp']],['ITEM-7']*2)
        self.assertEqual([r['report_id'] for r in out['reports']], ['R-9'])
        self.assertEqual(set(out['reports'][0]['obligation_ids']),{'alpha','beta'})
        self.assertEqual(set(out['reports'][0]['evidence']),{'source:alpha','source:beta','catalog:item','catalog:report','decision:alpha','decision:beta'})
        self.assertTrue(all(r['review_state']=='pending' and r['threshold'] is None for r in out['dmp']))
    def test_wrong_version_item_evidence_missing_review_or_ambiguous_link_abstains(self):
        for patch in ({'version':'4'},{'item_ref':'other'},{'source_ref':'unrelated'},{'reviewer':''},{'study_id':'OTHER'},{'concept':'Other'}):
            with self.subTest(patch=patch):
                l,lib=sample(); lib['dmp'][0]['applicability_links'][0].update(patch)
                out=run(l,lib); self.assertIsNone(out['dmp'][0]['item_id'])
                self.assertEqual(out['reports'][0]['obligation_ids'],['beta'])
        l,lib=sample();links=lib['dmp'][0]['applicability_links'];links.append(deepcopy(links[0]))
        self.assertIsNone(run(l,lib)['dmp'][0]['item_id'])
    def test_explicit_source_must_name_the_item_not_merely_contain_a_pointer(self):
        l,lib=sample();link=lib['dmp'][0]['applicability_links'][0];link.update(basis='protocol_explicit');link.pop('reviewer')
        self.assertIsNone(run(l,lib)['dmp'][0]['item_id'])
        l['obligations'][0]['dmp_item_refs']=[{'item_id':'ITEM-7','pointer':'source:alpha'}]
        self.assertEqual(run(l,lib)['dmp'][0]['item_id'],'ITEM-7')
    def test_reference_absence_vs_documented_no_report_and_incomplete_threshold(self):
        l,lib=sample();item=lib['dmp'][0];item['report_id']=None
        self.assertEqual(run(l,lib)['dmp'][0]['report_link_status'],'unspecified')
        item['applicability_links'][0]['null_report_reason']='not_required'
        self.assertEqual(run(l,lib)['dmp'][0]['report_link_status'],'not_required')
        item.update(threshold=9,unit='days');row=run(l,lib)['dmp'][0]
        self.assertIsNone(row['threshold'])
        item['threshold_context']=dict(operator='>=',population='study-defined group',time_window='planned interval',basis='monitoring plan',evidence=['catalog:item'])
        row=run(l,lib)['dmp'][0];self.assertEqual((row['threshold'],row['threshold_unit']), (9,'days'))
        self.assertEqual(row['threshold_context'],item['threshold_context'])
        item['threshold_context']['operator']='unknown';self.assertIsNone(run(l,lib)['dmp'][0]['threshold'])

class BoundProjections(unittest.TestCase):
    def test_identical_semantics_cannot_move_crosswalk_to_another_obligation(self):
        from test_downstream import obligation,lib_test,build
        obs=[obligation('A'),obligation('B')]; vendor=lib_test(crosswalk_obligation_id='A')
        sdtm=dict(id='map',approved=True,crosswalk_obligation_id='A',domain='LB',variable='LBORRES',
                  concept='Dummy analyte',origin='Trial record',method='Direct',evidence=['fixture:spec'])
        out=build(obs,dict(vendor_tests=[vendor],sdtm=[sdtm]))
        self.assertEqual([r['vendor_code'] for r in out['dta']],['FAKE01',None])
        self.assertEqual([r['mapping_id'] for r in out['sdtm']],['map',None])
        self.assertTrue(all(r['review_state']=='pending' for k in ('dta','sdtm') for r in out[k]))
