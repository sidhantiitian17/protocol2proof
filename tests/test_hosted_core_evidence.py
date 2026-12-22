import io
import json
import unittest

from protocol2proof.hosted_core_evidence import present

def lines(*rows):
    return io.StringIO(''.join(json.dumps(row)+'\n' for row in rows))
def observation(case,target):
    return dict(case=case,status='REPORT_OBSERVED',target=target,raw_sha256='a'*64,input_sha256='b'*64,
                summary=dict(expected_rule_count=562,unique_provided_rules=562,unique_applied_rules=7,
                             domains={d:{'passed':1,'findings':0,'execution_errors':0} for d in ('TA','TE','TV','TI','TS')},
                             report_errors={},coverage='INCOMPLETE',verdict='FAIL'))
control=dict(mutation_control='PREDECLARED_TA_RULE_DETECTED',not_clinical_validation=True)
class PublishEvidence(unittest.TestCase):
    def test_process_zero_needs_two_distinct_visible_reports_and_the_target(self):
        a=observation('baseline','PASSED'); b=observation('mutation','FINDING')
        self.assertEqual(present(lines(a,b,control),0,io.StringIO()),0)
        for missing in ((),(control,),(a,control),(a,a,control),(a,b),(a,b,dict(control,mutation_control='INCONCLUSIVE')),
                        (a,dict(b,target='PASSED'),control),(a,dict(b,summary=None),control)):
            self.assertEqual(present(lines(*missing),0,io.StringIO()),3)
        self.assertEqual(present(lines(a,b,control),1,io.StringIO()),3)
    def test_partial_preserves_counts_but_does_not_echo_raw_process_text(self):
        out=io.StringIO()
        a=observation('baseline','PASSED'); a['raw_response']='PRIVATE-SENTINEL'
        b=dict(case='mutation',status='INCOMPLETE',reason='engine_process_failed',summary=None)
        rc=present(lines({'raw':'PRIVATE-SENTINEL'},a,b,{'mutation_control':'INCONCLUSIVE'}),3,out)
        self.assertEqual(rc,3); self.assertIn('unique_applied_rules',out.getvalue())
        self.assertNotIn('PRIVATE-SENTINEL',out.getvalue()); self.assertIn('engine_process_failed',out.getvalue())
