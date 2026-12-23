"""Synthetic fixtures only. Exercise the real study report boundary, not the engine."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from protocol2proof import core_study
import test_core_study as fixture_study
from protocol2proof import core_sql_report, synthetic_sql_compare
from test_core_sql_report import valid


class StudyCoverage(unittest.TestCase):
    def study(self, raw):
        def engine(command, **kwargs):
            Path(command[-1]+".json").write_text(json.dumps(raw))
            return SimpleNamespace(returncode=0, stderr=b"")
        with patch.object(core_study.subprocess, "run", side_effect=engine):
            return core_study.run(fixture_study.archive(), ".", "python")

    def test_one_rule_across_all_five_datasets_cannot_certify_its_own_scope(self):
        out = self.study(valid())
        self.assertEqual(out["verdict"], "INCOMPLETE")
        self.assertNotEqual(out["coverage"], "PINNED_RULE_SET_OBSERVED")
        self.assertEqual(out["expected_rule_count"], 562)
        self.assertEqual(out["rules_in_report"], 1)

    def test_truncated_report_preserves_findings_and_marks_incomplete_coverage(self):
        r = valid()
        r["results_data"][0]["results"][0]["errors"] = [{"value": "fake"}]
        out = self.study(r)
        self.assertEqual((out["verdict"], out["coverage"]), ("FAIL", "INCOMPLETE"))
        self.assertEqual(out["findings"][0]["records"], 1)

    def test_contradictory_nested_skip_message_or_domain_is_not_suppressed(self):
        fixture=fixture_study.SkipNotes()
        for change in ({"message":"Rule skipped - doesn't apply to domain for rule id=CORE-000002, dataset=ta.xpt"},
                       {"message":"a real issue"}, {"domain":"TS"}):
            with self.subTest(change=change):
                s=fixture.summary(fixture.report(**change))
                self.assertEqual(s["repeated_skip_notes"],0)
                self.assertIn("ERROR_PAYLOAD_ON_UNEXECUTED_RESULT",s["report_errors"])

    def test_independent_roster_has_positive_and_negative_controls(self):
        from copy import deepcopy
        r=valid()
        ids=sorted(core_sql_report.official_roster())
        self.assertEqual(len(ids),562)
        r["results_data"]=[dict(deepcopy(r["results_data"][0]), id=i) for i in ids]
        self.assertEqual(self.study(r)["verdict"],"PASS")  # fabricated report accounting only
        self.assertEqual(synthetic_sql_compare.target(r),"PASSED")
        r["results_data"][0]["id"]="CUSTOM-NOTINLIST"
        s=self.study(r)
        self.assertEqual((s["missing_expected_rules"],s["unexpected_rules"]),([ids[0]],["CUSTOM-NOTINLIST"]))
        self.assertEqual((s["verdict"],s["coverage"]),("INCOMPLETE","INCOMPLETE"))
        self.assertEqual(synthetic_sql_compare.target(r),"NOT_ESTABLISHED")

    def test_wrong_ct_engine_and_unclassified_skip_prevent_pass(self):
        from copy import deepcopy
        r=valid()
        r["results_data"]=[dict(deepcopy(r["results_data"][0]), id=i) for i in sorted(core_sql_report.official_roster())]
        for key,wrong,error in (("CORE_Engine_Version","other","ENGINE_OR_STANDARD_MISMATCH"),
                                ("CT_Version","sdtmct-2025-09-26,unfrozen","TERMINOLOGY_MISMATCH")):
            meta=r["Conformance_Details"]; original=meta[key]; meta[key]=wrong
            self.assertIn(error,self.study(r)["report_errors"])
            self.assertEqual(synthetic_sql_compare.target(r),"NOT_ESTABLISHED")
            meta[key]=original
        r["results_data"][0]["results"][0].update(executionStatus="skipped",message="unknown",errors=None)
        s=self.study(r)
        self.assertEqual((s["verdict"],s["domains"]["TA"]["unclassified_skips"]),("INCOMPLETE",1))
        self.assertIn("INVALID_SKIP_PAYLOAD",s["report_errors"])
