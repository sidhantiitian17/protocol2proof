"""Synthetic original source witnesses for nested sponsor decision restrictions."""
import unittest
from protocol2proof.review import verify
from test_dmp_scoped import sample, run


class NestedScope(unittest.TestCase):
    def test_nested_restrictions_block_report_and_forgeries(self):
        for patch in ({'population':'unlinked'},{'encounter_id':'v2'},{'epoch':'late'},{'unit':'weeks'},
                      {'unit':None},{'encounter_ids':[]},{'unknownDimension':'Z'},{'target_day':True}):
            with self.subTest(patch=patch):
                l,lib=sample()
                ob=l['obligations'][0];ob.update(encounter_id='v1',target_day=1)
                forged=run(l,lib)
                lib['dmp'][0]['applicability_links'][0].update(patch)
                updated=run(l,lib)
                self.assertEqual(updated['reports'][0]['obligation_ids'],['beta'])
                self.assertIsNone(updated['dmp'][0]['item_id'])
                issues=verify(l,forged,lib)['issues']
                self.assertTrue(any(i['code']=='UNSUPPORTED_DMP_APPLICABILITY' for i in issues))
                self.assertTrue(any(i['family']=='reports' and i['code']=='CATALOG_LINK_OUT_OF_SCOPE' for i in issues))

    def test_conjunctive_exact_supported_constraints_keep_both(self):
        l,lib=sample()
        l['obligations'][0].update(encounter_id='v1',target_day=1)
        lib['dmp'][0]['applicability_links'][0].update(encounter_id='v1',unit='days',target_day=1,encounter_ids=['v1'])
        self.assertEqual(run(l,lib)['reports'][0]['obligation_ids'],['alpha','beta'])
