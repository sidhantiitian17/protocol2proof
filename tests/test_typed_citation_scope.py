"""One foreign-study decision must not justify a local DMP/report pair."""
from copy import deepcopy
import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study, FAMILIES
from protocol2proof.review import verify

class TypedCitationScope(unittest.TestCase):
    def test_existing_catalogue_ids_do_not_trump_missing_typed_scope(self):
        lib=demo.library(); b=compile_study(demo.protocol(),lib)
        lib['dmp'][0]['applicability_links']=[]
        arts={f:b['artifacts'][f] for f in FAMILIES}
        issues=verify(b['study'],arts,lib)['issues']
        self.assertTrue(any(i['code']=='UNSUPPORTED_DMP_APPLICABILITY' for i in issues))
        self.assertTrue(any(i['family']=='reports' for i in issues))

    def test_item_alone_with_no_report_or_threshold_still_requires_reviewed_scope(self):
        lib=demo.library();lib['dmp'][0]['report_id']=None
        b=compile_study(demo.protocol(),lib);lib['dmp'][0]['applicability_links']=[]
        arts={f:b['artifacts'][f] for f in FAMILIES}
        self.assertIn('UNSUPPORTED_DMP_APPLICABILITY',{i['code'] for i in verify(b['study'],arts,lib)['issues']})
