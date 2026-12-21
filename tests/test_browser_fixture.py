"""Independent positive controls for the actual isolated browser fixture."""
from unittest import TestCase
from fastapi.testclient import TestClient
from browser_fixture_server import fixture_app

class BrowserFixturePositives(TestCase):
    def setUp(self):
        self.client=TestClient(fixture_app())
    def read(self, route):
        r=self.client.get('/api/'+route,params={'study':'orbit','version':'1'})
        self.assertEqual(200,r.status_code)
        return r.json()
    def test_dmp_positive_exact_fields_not_materialized(self):
        before=self.read('history')
        groups=self.read('dmp-candidates')['groups']
        self.assertEqual(1,len(groups))
        candidate,=groups[0]['candidates']
        self.assertEqual('QC-COMFORT',candidate['item_id'])
        self.assertEqual(['orbit-review.json#/dmp/0'],candidate['item_evidence'])
        self.assertEqual('ORBIT-QC-LIST',candidate['report']['id'])
        self.assertEqual(['orbit-review.json#/reports/0'],candidate['report']['evidence'])
        self.assertEqual(before,self.read('history'))
    def test_sdtm_condition_excludes_mismatched_dictionary_row(self):
        rows=self.read('crosswalk-preparation')['rows']
        candidate,=next(r for r in rows if r['channel']=='EDC')['candidates']
        self.assertEqual('ORBIT.COMFORT',candidate['metadata']['field_oid'])
        target,=candidate['targets']
        self.assertEqual(('QS.QSORRES','QSTESTCD EQ "COMFORT"','dictionary_metadata_only'),
            (target['target'],target['where'],target['basis']))
        self.assertEqual('orbit-review.json#/sdtm/0',target['evidence'][0]['pointer'])
