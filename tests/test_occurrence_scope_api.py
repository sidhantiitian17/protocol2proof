import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog

class ScopeAPI(unittest.TestCase):
    def test_review_only_get(self):
        catalog=StudyCatalog()
        c=TestClient(create_app(catalog=catalog))
        o=next(iter(catalog.occurrence_graph('lantern','1')['occurrences']))
        r=c.get('/api/occurrence-scope',params={'obligation_id':o})
        self.assertEqual(r.status_code,200)
        d=r.json()
        self.assertTrue(d['review_only'])
        self.assertFalse(d['sponsor_form_usage'])
        self.assertFalse(d['clinical_signoff'])
        self.assertEqual(r.headers['cache-control'],'no-store')
        self.assertEqual(d['row']['id'],o)
        self.assertEqual(d['protocol_sha256'],d['source_sha256'])
        self.assertEqual(c.get('/api/occurrence-scope?obligation_id=absent').status_code,404)
        self.assertEqual(c.post('/api/occurrence-scope').status_code,405)
