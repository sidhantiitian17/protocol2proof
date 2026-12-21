import hashlib
import json
import unittest
from protocol2proof import demo, clinical_edge_eval as edge
from protocol2proof.blind_validation import digest
from protocol2proof.review_batch import pilot, intake_template, check_intake


class IntakeTests(unittest.TestCase):
    def setUp(self):
        p=edge.prepare(json.dumps(demo.protocol()).encode(),demo.library())
        self.p=pilot(p,digest(p),1,'test'); self.pin=digest(self.p)
        self.t=intake_template(self.p,self.pin)
        self.record=self.t['requests'][0]
        self.note={'row_id':'SYN-R1', 'occurrence':self.record['occurrence'],
                   'study_id':self.p['study_id'],'version':self.p['version'],
                   'source_sha256':self.p['source_sha256'],'family':'field',
                   'scope':{'form_oid':'SYN-F','arm':'SYN-A','population':'SYN-P','condition':'SYN-C'},
                   'target':{'form_oid':'SYN-F','field_oid':'SYN-I'}}
        raw=json.dumps([self.note]).encode()
        self.reg={'syn':{'raw':raw,'sha256':hashlib.sha256(raw).hexdigest(),
                         'authority':'Synthetic standards lead','revision':'SYN-1'}}
        self.claim={'source':'syn','sha256':self.reg['syn']['sha256'],'revision':'SYN-1',
                    'authority':'Synthetic standards lead','row_id':'SYN-R1'}

    def test_blank_has_no_labels_and_missing_provenance_is_not_an_approval(self):
        self.assertIsNone(self.record['external_evidence'])
        self.assertEqual(check_intake(self.p,self.pin,self.record,None,{} )['status'],'missing_source')
        self.assertEqual(len(self.t['requests']),5)
        result=check_intake(self.p,self.pin,self.record,self.claim,self.reg)
        self.assertEqual(result['status'],'source_record_located')
        self.assertFalse(result['clinical_signoff'])

    def test_changed_bytes_wrong_occurrence_or_unsupported_shape_rejected(self):
        for field,value in [('raw',b'[]'),('revision','SYN-2')]:
            entry=dict(self.reg['syn'],**{field:value})
            with self.assertRaises(ValueError): check_intake(self.p,self.pin,self.record,self.claim,{'syn':entry})
        for key in ('encounter_id','obligation_id'):
            row=dict(self.record,occurrence=dict(self.record['occurrence'],**{key:'wrong'}))
            with self.assertRaises(ValueError): check_intake(self.p,self.pin,row,self.claim,self.reg)
        with self.assertRaises(ValueError): check_intake(self.p,self.pin,dict(self.record,patient_name='x'),self.claim,self.reg)
