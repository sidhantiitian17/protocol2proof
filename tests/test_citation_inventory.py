"""Independent citation mutations on invented data. No filesystem or network lookup."""
import copy
import unittest
from protocol2proof import demo
from protocol2proof.review import verify
from protocol2proof.service import compile_study,FAMILIES

class CitationInventory(unittest.TestCase):
    def setUp(self):
        self.raw=demo.protocol(); self.lib=demo.library(); b=compile_study(self.raw,self.lib)
        self.ledger=b['study']; self.a={k:b['artifacts'][k] for k in FAMILIES}
        self.r=next(r for r in self.a['dta'] if r['vendor_code'])
    def result(self, **kwargs):
        return verify(self.ledger,self.a,self.lib,**kwargs)
    def test_valid_source_and_external_witnesses(self):
        self.assertTrue(self.result(source_payload=self.raw)['ok'])
    def test_fake_added_source_reference(self):
        self.r['evidence'].append('/study/CONFIRMED-BUT-NONEXISTENT')
        self.assertFalse(self.result()['ok'])
    def test_unknown_library_reference(self):
        self.r['evidence'].append('fixture:library/vendor_tests/missing')
        self.assertFalse(self.result()['ok'])
    def test_existing_but_unrelated_catalogue_reference(self):
        self.r['evidence'].extend(self.lib['reports'][0]['evidence'])
        self.assertFalse(self.result()['ok'])
    def test_existing_but_unrelated_source_reference(self):
        self.r['evidence'].append('/study/versions/0/biomedicalConcepts/0')
        self.assertFalse(self.result()['ok'])
    def test_mirrored_dangling_evidence_rejected_against_raw_bytes(self):
        bad='/study/versions/7'; ob=self.ledger['obligations'][0];ob['evidence'].append(bad)
        for rs in self.a.values():
            for r in rs:
                if ob['id'] in r['obligation_ids']:r['evidence'].append(bad)
        result=self.result(source_payload=self.raw)
        self.assertIn('DANGLING_PROTOCOL_POINTER',[i['code'] for i in result['issues']])
    def test_uncertainty_when_library_omitted_not_claim_of_fabrication(self):
        r=verify(self.ledger,self.a)
        self.assertIn('CITATION_AUTHORITY_UNAVAILABLE',[i['code'] for i in r['issues']])
    def test_candidate_hint_cannot_cite_unrelated_form(self):
        self.a['cdash'][0]['candidate_forms']=[dict(form_oid='bogus', evidence=self.lib['collection'][0]['evidence'],query_evidence=[])]
        self.assertFalse(self.result()['ok'])
    def test_escaped_pointer_to_array_member(self):
        self.raw['a/b']={'~':[None]};self.ledger['obligations'][0]['evidence'].append('/a~1b/~0/0')
        for rows in self.a.values():
            for r in rows:
                if self.ledger['obligations'][0]['id'] in r['obligation_ids']:r['evidence'].append('/a~1b/~0/0')
        self.assertTrue(self.result(source_payload=self.raw)['ok'])
