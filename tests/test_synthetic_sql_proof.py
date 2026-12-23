import json
import unittest
from io import BytesIO
from zipfile import ZipFile
from protocol2proof.synthetic_sql_proof import fixture_archive


class Proof(unittest.TestCase):
    def test_mutation_is_one_cell(self):
        def read(case):
            raw = fixture_archive(case)
            self.assertEqual(raw, fixture_archive(case))
            with ZipFile(BytesIO(raw)) as z:
                return {n: json.loads(z.read(n)) for n in z.namelist()}
        before, after = read('baseline'), read('mutation')
        self.assertEqual(set(before), {d+'.json' for d in ('ta','te','ti','ts','tv')})
        ta = before['ta.json']
        col = [c['name'] for c in ta['columns']].index('ETCD')
        te = before['te.json']
        codes = {row[[c['name'] for c in te['columns']].index('ETCD')] for row in te['rows']}
        self.assertIn(ta['rows'][0][col], codes)
        self.assertNotIn(after['ta.json']['rows'][0][col], codes)
        ta['rows'][0][col] = after['ta.json']['rows'][0][col]
        self.assertEqual(before, after)

    def test_no_external_source_argument(self):
        with self.assertRaises(ValueError):
            fixture_archive('/some/path')
