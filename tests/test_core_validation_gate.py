import unittest
from unittest.mock import patch
from protocol2proof import core_check, draft_quality

def report(*status):
    return {"Rules_Report":[dict(core_id=f"CORE-{i:06}",status=s,message="test") for i,s in enumerate(status)],"Issue_Summary":[]}

class CoreCoverage(unittest.TestCase):
    def test_verdicts(self):
        for statuses,expected in [((),"INCOMPLETE"),(("SKIPPED",),"INCOMPLETE"),(("EXECUTION ERROR",),"INCOMPLETE"),
             (("SUCCESS","UNKNOWN"),"INCOMPLETE"),(("SUCCESS",),"PASS"),(("ISSUE REPORTED","EXECUTION ERROR"),"FAIL")]:
            self.assertEqual(core_check.summarise(report(*statuses))["verdict"],expected)
    def test_duplicate_and_advisory_rules_never_hide_findings(self):
        r=report("SUCCESS","SUCCESS")
        r["Rules_Report"][1]["core_id"]=r["Rules_Report"][0]["core_id"]
        self.assertEqual(core_check.summarise(r)["verdict"],"INCOMPLETE")
        r=report("ISSUE REPORTED")
        r["Rules_Report"][0]["core_id"]="CORE-000510"
        self.assertEqual(core_check.summarise(r)["verdict"],"FAIL")
    def test_archive_shape(self):
        for names in ([],["ta.json"],list(core_check.EXPECTED)+["ta.json"]):
            with self.assertRaises(ValueError):core_check.validate_members(names)
        core_check.validate_members(sorted(core_check.EXPECTED))
    def test_cli_nonzero_for_incomplete(self):
        with patch.object(core_check,"run",return_value=core_check.summarise(report())):
            self.assertEqual(core_check.main(["test.zip","--engine","synthetic"]),2)
