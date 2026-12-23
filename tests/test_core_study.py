"""The study run of CDISC CORE: conversion, explanations and the engine's repeated skip notes. The engine itself is not needed."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from protocol2proof import core_study, draft_design, draft_quality
from test_core_sql_report import valid
from protocol2proof.core_sql_report import summarise_sql


def archive(**ti):
    row = lambda domain, **k: {"STUDYID": "S-1", "DOMAIN": domain, **k}
    rows = {"SDTM_TA": [row("TA", ARMCD="ARM_A", ARM="A", TAETORD=1, ETCD="E1", ELEMENT="Screening", TATRANS="", EPOCH="SCREENING")],
            "SDTM_TE": [row("TE", ETCD="E1", ELEMENT="Screening", TESTRL="Consent")], "SDTM_TV": [row("TV", VISITNUM=1, VISIT="Day 0", VISITDY=0, TVSTRL="Day 0")],
            "SDTM_TI": [row("TI", IETESTCD="IN01", IETEST="Age ≥ 18", IECAT="INCLUSION", TIVERS="1") | ti], "SDTM_TS": [row("TS", TSSEQ=1, TSPARMCD="TITLE", TSPARM="Trial Title", TSVAL="T")]}
    return draft_quality.datasets("S-1", "1.0", {k: (draft_design.DESIGN[k], v) for k, v in rows.items()})


def read(raw):
    with ZipFile(BytesIO(raw)) as z:
        return {n: json.loads(z.read(n)) for n in z.namelist()}


class Conversion(unittest.TestCase):
    def test_symbols_are_written_out_and_long_text_is_reported(self):
        raw, changes = core_study.prepare(archive(IETEST="Age ≥ 18 " + "x" * 300))
        text = read(raw)["ti.json"]["rows"][0][3]
        self.assertTrue(text.startswith("Age >= 18") and text.isascii() and len(text) <= 200)
        self.assertEqual(changes["characters_written_out"], {"≥": 1})
        self.assertEqual([c["variable"] for c in changes["text_over_200_characters"]], ["IETEST"])

    def test_a_variable_has_one_length_across_datasets(self):
        lengths = [c["length"] for d in read(archive()).values() for c in d["columns"] if c["name"] == "ARMCD"]
        self.assertEqual(lengths, [5, 5])


class Categories(unittest.TestCase):
    def test_the_protocols_own_labels_give_inclusion_or_exclusion(self):
        for label, want in (("Inclusion Criteria", "INCLUSION"), ("exclusion criterion", "EXCLUSION"), ("Exclusion", "EXCLUSION"), ("Withdrawal Criteria", None), (None, None)):
            self.assertEqual(draft_design._category({"decode": label}), want)
        self.assertEqual(draft_design._category({"code": "C25370"}), "EXCLUSION")
        self.assertIsNone(draft_design._category(None))


class SkipNotes(unittest.TestCase):
    def report(self, **change):
        d = valid()
        row = d["results_data"][0]["results"][0]
        note = {"executionStatus": "skipped", "dataset": row["dataset"], "domain": row.get("domain"), "variables": [], "message": "Rule skipped", "errors": []} | change
        row.update(executionStatus="skipped", message="Rule skipped - doesn't apply to domain for rule id=CORE-000001, dataset=" + row["dataset"], errors=[note])
        return d

    def summary(self, d):
        return summarise_sql(d, {"TA": 1, "TE": 1, "TV": 1, "TI": 1, "TS": 1}, terminology="sdtmct-2025-09-26", expected_rule_ids={r["id"] for r in d["results_data"]})

    def test_the_engines_repeated_skip_note_is_not_a_contradiction(self):
        self.assertNotIn("ERROR_PAYLOAD_ON_UNEXECUTED_RESULT", self.summary(self.report())["report_errors"])

    def test_any_real_finding_on_a_skipped_result_still_is(self):
        for change in ({"errors": [{"value": 1}]}, {"dataset": "ts.xpt"}, {"executionStatus": "success"}, {"variables": ["ARM"]}):
            self.assertIn("ERROR_PAYLOAD_ON_UNEXECUTED_RESULT", self.summary(self.report(**change))["report_errors"], change)


if __name__ == "__main__":
    unittest.main()
