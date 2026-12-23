import unittest
from protocol2proof.core_sql_report import summarise_sql


COUNTS={key:1 for key in ("TA","TE","TV","TI","TS")}


def valid():
    return {
      "Conformance_Details":{"CORE_Engine_Version":"1.0.0","Standard":"SDTMIG","Version":"V3.4","CT_Version":"sdtmct-2025-09-26"},
      "Dataset_Details":[dict(filename=d,length=n) for d,n in COUNTS.items()],
      "results_data":[dict(id="CORE-000001",execution_status="success",
                           results=[dict(dataset=d.lower()+".xpt",executionStatus="success",errors=[]) for d in COUNTS])],
    }


class CoreSQLReport(unittest.TestCase):
    def test_success_requires_actual_checks_for_all_expected_domains(self):
        report=summarise_sql(valid(),COUNTS,expected_rule_ids={"CORE-000001"})
        self.assertEqual(report["verdict"],"PASS")
        self.assertEqual(report["domains"]["TV"]["passed"],1)
        for amend in (
            lambda d:d["results_data"].clear(),
            lambda d:d["results_data"][0]["results"].pop(),
            lambda d:d["Dataset_Details"][0].update(length=2),
            lambda d:d["Dataset_Details"].append(d["Dataset_Details"][0].copy()),
            lambda d:d["Conformance_Details"].update(Version="V3.3"),
        ):
            d=valid();amend(d)
            self.assertEqual(summarise_sql(d,COUNTS)["verdict"],"INCOMPLETE")

    def test_mixed_execution_and_findings_survive_without_raw_echo(self):
        d=valid();r=d["results_data"][0]["results"]
        r[0].update(errors=[{"value":{"USUBJID":"never print this"}}])
        r[1].update(executionStatus="execution_error",message="SQL operator private details")
        r[2].update(executionStatus="skipped",message="Not applicable: requires define.xml")
        out=summarise_sql(d,COUNTS)
        self.assertEqual(out["verdict"],"FAIL")
        self.assertEqual(out["coverage"],"INCOMPLETE")
        self.assertEqual(out["domains"]["TA"]["findings"],1)
        self.assertEqual(out["domains"]["TE"]["execution_errors"],1)
        self.assertEqual(out["domains"]["TV"]["prerequisite_skips"],1)
        self.assertNotIn("private details",str(out))
        self.assertNotIn("never print this",str(out))

    def test_skipped_scope_does_not_substitute_for_domain_coverage(self):
        d=valid();d["results_data"][0]["results"][0].update(executionStatus="skipped",
            message="Rule skipped - doesn't apply to domain for rule id=CORE-000001, dataset=ta.xpt")
        self.assertEqual(summarise_sql(d,COUNTS)["verdict"],"INCOMPLETE")
        d["results_data"].append(dict(id="CORE-000002",execution_status="success",
            results=[dict(dataset=d.lower()+".xpt",executionStatus="success",errors=[]) for d in COUNTS]))
        self.assertEqual(summarise_sql(d,COUNTS,expected_rule_ids={"CORE-000001","CORE-000002"})["verdict"],"PASS")


    def test_requires_independent_rule_universe(self):
        observed=summarise_sql(valid(),COUNTS)
        self.assertEqual(observed["verdict"],"INCOMPLETE")
        self.assertEqual(observed["coverage"],"OBSERVED_ONLY")
        self.assertEqual(observed["unique_applied_rules"],1)
        d=summarise_sql(valid(),COUNTS,expected_rule_ids={"CORE-000001","CORE-000002"})
        self.assertEqual(d["missing_expected_rules"],["CORE-000002"])
        self.assertEqual(d["verdict"],"INCOMPLETE")

    def test_scope_suffix_and_report_status_must_match_observations(self):
        d=valid()
        row=d["results_data"][0]["results"][0]
        row.update(executionStatus="skipped",message="Rule skipped - doesn't apply to domain for rule id=CORE-000001, dataset=tv.xpt")
        d["results_data"][0]["execution_status"]="skipped"
        d["results_data"][0]["results"][1].update(executionStatus="execution_error",errors=[{"private":"not a clinical finding"}])
        out=summarise_sql(d,COUNTS,expected_rule_ids={"CORE-000001"})
        self.assertEqual(out["verdict"],"INCOMPLETE")
        self.assertIn("RULE_EXECUTION_STATUS_MISMATCH",out["report_errors"])
        self.assertIn("SCOPE_SKIP_IDENTITY_MISMATCH",out["report_errors"])
        self.assertIn("ERROR_PAYLOAD_ON_UNEXECUTED_RESULT",out["report_errors"])
        self.assertEqual(out["findings"],[])
