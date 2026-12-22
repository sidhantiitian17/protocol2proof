"""Invented source disagreements must be reviewed, not resolved by precedence."""
import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study


class SourceConsistency(unittest.TestCase):
    def test_literal_day_contradicting_relative_anchor_blocks_numeric_window(self):
        def compile_day(label):
            payload = demo.protocol()
            design = payload['study']['versions'][0]['studyDesigns'][0]
            design['scheduleTimelines'][0]['timings'][0]['valueLabel'] = label
            return compile_study(payload, demo.library())
        consistent = compile_day('Day 15')
        good = [r for r in consistent['artifacts']['edit_checks'] if r['encounter_id'] == 'follow']
        self.assertTrue(good)
        self.assertTrue(all((r['lower_day'], r['upper_day']) == (14, 17) for r in good))
        conflict = compile_day('Day 30')
        bad = [r for r in conflict['artifacts']['edit_checks'] if r['encounter_id'] == 'follow']
        self.assertTrue(bad)
        self.assertTrue(all((r['lower_day'], r['upper_day']) == (None, None) for r in bad))
        self.assertTrue(any('conflict' in w.lower() for w in conflict['study']['warnings']))
        self.assertFalse(conflict['verification']['ok'])

    def test_negated_vendor_source_does_not_authorize_vendor_collection(self):
        def compile_source(value):
            payload = demo.protocol()
            act = payload['study']['versions'][0]['studyDesigns'][0]['activities'][0]
            act['extensionAttributes'][0]['valueString'] = value
            result = compile_study(payload, demo.library())
            rows = [r for r in result['study']['obligations'] if r['activity_id'] == act['id']]
            oids = {r['id'] for r in rows}
            vendor = [r for r in result['artifacts']['dta'] if oids.intersection(r['obligation_ids'])]
            return {r['route'] for r in rows}, vendor
        routes, vendor = compile_source('EDC and external vendor')
        self.assertEqual(routes, {'both'})
        self.assertTrue(vendor)
        for declaration in ('EDC without external vendor', 'EDC; no vendor collection', 'EDC; vendor excluded'):
            with self.subTest(source=declaration):
                routes, vendor = compile_source(declaration)
                self.assertEqual(routes, {'unknown'})
                self.assertFalse(vendor)
