"""Entirely synthetic conformance packet, never clinical ground truth."""
import csv
import hashlib
import io
import unittest
from protocol2proof.silver_reference import audit, Concepts
from protocol2proof.standard_reference import KEEP, PinnedSpecializations


def data(keys, rows):
    b = io.StringIO()
    w = csv.DictWriter(b, fieldnames=keys)
    w.writeheader()
    w.writerows(rows)
    raw = b.getvalue().encode()
    return raw, hashlib.sha256(raw).hexdigest()


class Silver(unittest.TestCase):
    def setUp(self):
        self.bc = Concepts(*data(['bc_id','package_date','ncit_code','dec_id'], [
            dict(bc_id='C123',package_date='2025-01-01',ncit_code='C123',dec_id='C222')]))
        base = dict(domain='LB',vlm_group_id='G',bc_id='C123',package_date='2025-01-01',
                    sdtmig_start_version='3-2',sdtmig_end_version='3-4')
        self.dss = PinnedSpecializations(*data(KEEP, [
            dict(base,sdtm_variable='LBTESTCD',comparator='EQ',assigned_value='TEST'),
            dict(base,sdtm_variable='LBSPEC',comparator='EQ',assigned_value='SERUM'),
            dict(base,sdtm_variable='LBORRES',vlm_target='Y',codelist='C456')]))
        self.q = dict(bc_id='C123',domain='LB',test_code='TEST',variable='LBORRES',
                      ig_version='3.3',group='G',codelist='C456',
                      conditions={'LBTESTCD':'TEST','LBSPEC':'SERUM'},
                      evidence=[dict(pointer='example#1',sha256='1'*64)])
    def status(self, **changes):
        return audit(self.bc,self.dss,self.q|changes)['status']
    def test_complete_chain(self):
        result=audit(self.bc,self.dss,self.q)
        self.assertEqual('conformant',result['status'])
        self.assertTrue(result['references']['bc_records'])
        self.assertFalse(result['study_approved'])
    def test_absence_is_not_contradiction_or_conformance(self):
        for missing in ('bc_id','ig_version','conditions','codelist','evidence','group'):
            with self.subTest(missing=missing):
                self.assertEqual('unknown',self.status(**{missing:None}))
    def test_explicit_conflicts(self):
        for delta in [dict(bc_id='C999'),dict(ig_version='3.5'),dict(codelist='C765'),
                      dict(conditions={'LBTESTCD':'TEST','LBSPEC':'URINE'})]:
            with self.subTest(delta=delta): self.assertEqual('contradiction',self.status(**delta))
    def test_version_not_guessed(self):
        for v in ('03.3','3x3','3.3.0','3-03',3.3):
            self.assertEqual('unknown',self.status(ig_version=v))
    def test_concept_pin(self):
        with self.assertRaises(ValueError): Concepts(b'bc_id\nC123\n','1'*64)
