import unittest
from copy import deepcopy
from unittest.mock import patch

from protocol2proof import demo, service
from protocol2proof.selective_window import audit_window_patch


def build(raw):
    lib = demo.library()
    return service._envelope(service.compile_study(raw, lib), lib)


class SelectiveWindowTests(unittest.TestCase):
    def test_raw_timing_edit_updates_only_affected_checks(self):
        raw = demo.protocol(1)
        old = build(raw)
        ver = raw['study']['versions'][0]
        ver['versionIdentifier'] = '1.1'
        ver['studyDesigns'][0]['scheduleTimelines'][0]['timings'][0]['windowUpper'] = 'P9D'
        new = build(raw)
        from protocol2proof.downstream import _check
        with patch('protocol2proof.selective_window._check', wraps=_check) as compile_one:
            result = audit_window_patch(old, new)
        self.assertTrue(result['parity'])
        self.assertEqual(2, compile_one.call_count)
        self.assertEqual(2, result['counts']['reused'])
        self.assertEqual(2, result['counts']['regenerated'])
        self.assertFalse(result['clinical_validation'])

    def test_add_remove_and_order(self):
        old, new = build(demo.protocol(1)), build(demo.protocol(2))
        for a,b in [(old,new),(new,old)]:
            self.assertTrue(audit_window_patch(a,b)['parity'])
        result = audit_window_patch(new,old)
        self.assertEqual(1, result['counts']['removed'])
        old2=deepcopy(old)
        old2['ledger']['obligations'].reverse()
        old2['artifacts']['edit_checks'].reverse()
        self.assertTrue(audit_window_patch(old,old2)['parity'])

    def test_corrupt_cache_is_not_parity(self):
        old = build(demo.protocol(1))
        target = deepcopy(old)
        old['artifacts']['edit_checks'][0]['upper_day'] = 1000
        self.assertFalse(audit_window_patch(old,target)['parity'])

    def test_duplicate_identity_rejected(self):
        old = build(demo.protocol(1))
        new = deepcopy(old)
        new['ledger']['obligations'] += [deepcopy(new['ledger']['obligations'][0])]
        with self.assertRaises(ValueError):
            audit_window_patch(old,new)

    def test_cross_study_comparison_is_not_an_amendment(self):
        old = build(demo.protocol(1))
        new = build(demo.protocol(1,study_id='UNRELATED'))
        with self.assertRaises(ValueError):
            audit_window_patch(old,new)

    def test_catalog_routes_amendment_and_cross_study_separately(self):
        catalog=service.StudyCatalog()
        before=catalog.compare("lantern","1","lantern","2")
        self.assertEqual("within_study",before["comparison_kind"])
        self.assertTrue(before["selective_window_audit"]["parity"])
        cross=catalog.compare("lantern","1","orbit","1")
        self.assertEqual("cross_study",cross["comparison_kind"])
        self.assertNotIn("selective_window_audit",cross)
