import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
class ExactTemplate(unittest.TestCase):
    def test_bound_template_is_draft_and_rejects_stale_build(self):
        c=TestClient(create_app())
        bid=c.get('/api/crosswalk').json()['build_id']
        r=c.get('/api/sponsor-usage-template',params={'build_id':bid})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['build_id'],bid)
        self.assertFalse(r.json()['clinical_signoff'])
        self.assertEqual(c.get('/api/sponsor-usage-template',params={'build_id':'old'}).status_code,409)
