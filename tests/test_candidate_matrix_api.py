import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
class CandidateEndpoint(unittest.TestCase):
    def test_private_read_only_and_download_equal_all_rows(self):
        c=TestClient(create_app(catalog=StudyCatalog()))
        res=c.get('/api/candidate-matrix?study=lantern&version=1')
        self.assertEqual(res.status_code,200);data=res.json()
        self.assertTrue(data['review_only']);self.assertFalse(data['clinical_signoff']);self.assertFalse(data['importable'])
        self.assertEqual(res.headers['cache-control'],'no-store')
        f=c.get('/api/candidate-matrix?study=lantern&version=1&download=true')
        self.assertIn('attachment',f.headers['Content-Disposition']);self.assertEqual(f.json(),data)
        self.assertEqual(c.post('/api/candidate-matrix',json=data).status_code,405)
        self.assertEqual(c.get('/api/candidate-matrix?study=missing').status_code,404)
