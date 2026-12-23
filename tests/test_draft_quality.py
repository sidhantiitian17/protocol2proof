"""Automatic checks, wider test cases, the trial design download and the engine summary. Synthetic data only."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient

from protocol2proof.api import create_app
from protocol2proof.core_check import SCOPE, run, summarise
from protocol2proof.draft_design import library_cases, split_text
from protocol2proof.draft_quality import check, datasets
from protocol2proof.service import StudyCatalog
from protocol2proof.study_drafts import DraftDesk, load_rules
from test_study_drafts import STUDY, write_kit


def cases(text, kind="Within-form consistency"):
    rows, _ = library_cases([{"Check ID": "X", "Check Category / Type": kind, "Condition / Logic (Plain English)": text}])
    return [(r["Case"], r["Expected Result"]) for r in rows]


class Wording(unittest.TestCase):
    def test_dates_follow_the_direction_and_the_same_day_rule(self):
        for rule, expected in (("not be before", ("No query", "Query", "No query")), ("be on or after", ("No query", "Query", "No query")),
                               ("be before", ("Query", "No query", "Query")), ("not be after", ("No query", "No query", "Query")), ("be after", ("Query", "Query", "No query"))):
            self.assertEqual(tuple(r for _, r in cases(f"Visit date must {rule} the consent date.")), expected, rule)

    def test_sizes_follow_the_equal_rule(self):
        for rule, expected in (("be greater than", ("No query", "Query", "Query")), ("be greater than or equal to", ("No query", "No query", "Query")),
                               ("not exceed", ("Query", "No query", "No query"))):
            self.assertEqual(tuple(r for _, r in cases(f"Peak value must {rule} the trough value.")), expected, rule)

    def test_conditions_blanks_records_display_and_repeats(self):
        self.assertEqual([r for _, r in cases("A reason is required when not done. (Condition: Done = No.)", "Required if")], ["No query", "Query", "No query"])
        self.assertEqual([r for _, r in cases("If Ongoing = Yes then end date must be blank.")], ["No query", "Query"])
        self.assertEqual([r for _, r in cases("If Related = Yes then an Event record must exist.")], ["No query", "Query"])
        self.assertEqual([r for _, r in cases("Reason is shown and required only when Done = No.", "Dynamic")], ["Shown", "Hidden"])
        self.assertEqual([r for _, r in cases("Two grip records exist for the same date.", "Duplicate record")], ["No query", "Query"])

    def test_wording_with_an_exception_or_a_second_rule_is_left_to_a_person(self):
        for text, kind in (("Start date must not be after the consent date unless flagged as new.", "Date sequence"), ("Dose must not be before the first dose.", "Date sequence"),
                           ("Reason is shown only when Done = No; other fields are disabled.", "Dynamic"), ("Mean of three readings", "Derivation"),
                           ("If Outcome = Fatal and there is no death record, query.", "Cross-form consistency"), ("Start date and time must not be before the consent date.", "Date sequence")):
            self.assertEqual(cases(text, kind), [], text)

    def test_numeric_and_future_cases_require_one_complete_supported_rule(self):
        for text in (
            "If repeated, weight should be between 1 and 9.",
            "Weight should be between 1 and 9 and must be recorded.",
            "Weight should not be between 1 and 9.",
            "Weight should be between 9 and 1.",
            "Weight should be between 0.1 and 0.123.",
            "Weight should be between 0.0000000000001 and 0.0000000000002.",
            "Cycle date must not be in the future; repeat if missing.",
            "If required cycle date must not be in the future.",
            "Cycle time must not be in the future.",
        ):
            self.assertEqual(cases(text), [], text)
        self.assertEqual(len(cases("Grip strength should be between 0 and 90.5 kg.")),4)
        self.assertEqual(len(cases("Cycle date must not be in the future.")),2)
        rows,_=library_cases([{"Check ID":"X","Condition / Logic (Plain English)":"Weight should be between -0.00001 and 0.00001."}])
        self.assertEqual([r["Input"] for r in rows],["-0.00001","0.00001","-0.00002","0.00002"])

    def test_long_summary_text_is_split_between_words_and_nothing_is_lost(self):
        text = " ".join(f"word{n}" for n in range(90))
        parts = split_text(text)
        self.assertEqual(list(parts), ["TSVAL", "TSVAL1", "TSVAL2"])
        self.assertTrue(all(len(p) <= 200 for p in list(parts.values())[:2]))
        self.assertEqual(" ".join(parts.values()), text)
        self.assertEqual(split_text("short"), {"TSVAL": "short"})
        self.assertEqual("".join(split_text("x" * 450).values()), "x" * 450)


class Quality(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(kit)
        cls.tables = DraftDesk(StudyCatalog(kit)).view(STUDY, "1.0")["tables"]
        cls.client = TestClient(create_app(catalog=StudyCatalog(kit)))

    def results(self, change=None):
        tables = deepcopy(self.tables)
        if change:
            change({k: rows for k, (_, rows) in tables.items()})
        return {r["Rule"]: r for r in check(tables, {"MK": {"MKORRES"}}, load_rules()["quality"])}

    def test_a_sound_draft_has_nothing_to_fix(self):
        self.assertEqual([r for r in self.results().values() if r["Result"] == "Fix"], [])

    def test_each_rule_reports_the_fault_it_is_for(self):
        faults = {
            "FRM-1": lambda t: t["Forms"].append(t["Forms"][0]), "FRM-2": lambda t: t["Fields"].append(t["Fields"][0]),
            "FRM-4": lambda t: t["Codelists"].clear(), "COL-2": lambda t: t["Visits"].append({**t["Visits"][0], "FolderOID": "V99", "Visit": "Lost"}),
            "CHK-1": lambda t: t["EditChecks"].append({"Check ID": "EC-9", "CRF Form OID": "GONE"}), "CHK-4": lambda t: t["TestCases"].append({"Check ID": "EC-9", "Expected Result": "Query"}),
            "END-1": lambda t: t["Endpoints"][0].update(Forms=""), "TA-1": lambda t: t["SDTM_TE"].pop(), "TA-2": lambda t: t["SDTM_TA"][0].update(TAETORD=5),
            "TV-1": lambda t: t["SDTM_TV"][1].update(VISITNUM=1), "TI-1": lambda t: t["SDTM_TI"].append(t["SDTM_TI"][0]),
            "TI-2": lambda t: t["SDTM_TI"][0].update(IECAT=None), "TD-1": lambda t: t["SDTM_TE"][0].update(ETCD="TOOLONGCODE"), "TD-2": lambda t: t["SDTM_TI"][0].update(IETEST="x" * 201),
            "DTA-1": lambda t: t["DTA_Visit_Map"][0].update(SponsorVisit="Elsewhere"),
            "DTA-2": lambda t: t["DTA_Visit_Map"].extend([{**t["DTA_Visit_Map"][0], "ProviderVisitCode": "A"}] * 2),
            "DTA-3": lambda t: t["DTA_Concepts"].append(t["DTA_Concepts"][0])}
        for rule, fault in faults.items():
            with self.subTest(rule):
                self.assertNotEqual(self.results()[rule]["Result"], "Fix")
                got = self.results(fault)[rule]
                self.assertIn(got["Result"], ("Fix", "Look at"))
                self.assertTrue(got["Problems"] and got["Examples"])
        got = self.results(lambda t: t["Fields"][0].update({"SDTM Target Domain": "MK", "SDTM Target Variable": "MKNOPE"}))["SDT-1"]
        self.assertIn("MK.MKNOPE", got["Examples"])

    def test_advisory_unknown_domain_and_one_sided_dynamic_cases(self):
        unknown = self.results(lambda t:t["Fields"][0].update({"SDTM Target Domain":"ZZ","SDTM Target Variable":"ZZVALUE"}))
        self.assertEqual(unknown["SDT-1"]["Result"],"Look at")
        missing = self.results(lambda t:t["Fields"][0].pop("SDTM Target Variable",None))
        self.assertEqual(missing["SDT-1"]["Result"],"Look at")
        self.assertIn("ZZ.ZZVALUE",unknown["SDT-1"]["Examples"])
        for domain, variable in ((None,"MKORRES"),("MK",""),("MK","..."),("MK","PENDING")):
            row = self.results(lambda t:t["Fields"][0].update({"SDTM Target Domain":domain,"SDTM Target Variable":variable}))["SDT-1"]
            self.assertEqual(row["Result"],"Look at")
            self.assertGreater(row["Rows checked"],0)
        def only_shown(t):
            t["EditChecks"].append({"Check ID":"EC-ONE-SIDED","CRF Form OID":"FV","Check Category / Type":"Dynamic"})
            t["TestCases"].append({"Check ID":"EC-ONE-SIDED","Expected Result":"Shown"})
        row = self.results(only_shown)["CHK-4"]
        self.assertIn("EC-ONE-SIDED",row["Examples"])
        self.assertEqual(row["Result"],"Look at")

    def test_a_soft_query_and_a_calculated_value_count_as_outcomes(self):
        def case(kind, *expected):
            def change(t):
                t["EditChecks"].append({"Check ID": "EC-X", "CRF Form OID": "FV", "Check Category / Type": kind})
                t["TestCases"].extend({"Check ID": "EC-X", "Expected Result": e} for e in expected)
            return "EC-X" in self.results(change)["CHK-4"]["Examples"]
        self.assertFalse(case("Completeness", "No query", "Soft query"))
        self.assertFalse(case("Derivation", "24.2"))
        self.assertTrue(case("Derivation"))
        self.assertTrue(case("Derivation", "No query"))
        self.assertTrue(case("Completeness", "Soft query"))
        self.assertTrue(case("Range", "No query"))

    def test_the_page_and_workbook_carry_the_checks(self):
        got = self.client.get("/api/study-draft", params={"study": STUDY, "version": "1.0"}).json()["quality"]
        self.assertGreater(sum(r["Result"] == "Pass" for r in got), 10)

    def test_trial_design_downloads_as_dataset_json(self):
        r = self.client.get("/api/study-draft/trial-design.zip", params={"study": STUDY, "version": "1.0", "scope": "draft"})
        self.assertEqual((r.status_code, r.headers["content-type"]), (200, "application/zip"))
        self.assertEqual(r.content, datasets(STUDY, "1.0", self.tables))                    # the same draft gives the same bytes
        with ZipFile(BytesIO(r.content)) as z:
            self.assertEqual(z.namelist(), ["ta.json", "te.json", "tv.json", "ti.json", "ts.json"])
            for name in z.namelist():
                d = json.loads(z.read(name))
                self.assertEqual((d["records"], d["studyOID"]), (len(d["rows"]), STUDY))
                self.assertTrue(all(len(row) == len(d["columns"]) for row in d["rows"]))
                self.assertNotIn("Review State", [c["name"] for c in d["columns"]])
            te = [c["name"] for c in json.loads(z.read("te.json"))["columns"]]
            self.assertNotIn("TEDUR", te)                                                      # permissible and empty
            self.assertIn("TATRANS", [c["name"] for c in json.loads(z.read("ta.json"))["columns"]])  # expected, kept though empty

    def test_engine_report_is_sorted_without_hiding_anything(self):
        rule = lambda i, s: {"core_id": i, "status": s, "message": "m"}
        known = next(iter(SCOPE))
        got = summarise({"Rules_Report": [rule("A", "SUCCESS"), rule("B", "ISSUE REPORTED"), rule(known, "ISSUE REPORTED"), rule("C", "EXECUTION ERROR"),
                                          rule("D", "SKIPPED"), rule("E", "SOMETHING NEW")], "Issue_Summary": [{"core_id": "B", "dataset": "TS"}]})
        self.assertEqual((got["passed"], got["not_applicable"], got["could_not_run"], got["unrecognised_status"]), (1, 1, ["C"], ["SOMETHING NEW"]))
        self.assertEqual([(f["rule"], f["datasets"]) for f in got["findings"]], [("B", ["TS"]), (known, [])])
        self.assertEqual([f["rule"] for f in got["out_of_scope"]], [known])

    def test_only_objections_to_the_long_text_columns_are_set_apart(self):
        def one(rule, *values):
            return summarise({"Rules_Report": [{"core_id": rule, "status": "ISSUE REPORTED", "message": "m"}], "Issue_Summary": [],
                              "Issue_Details": [{"core_id": rule, "variables": ["v"], "values": v} for v in values]})
        order = [str(["TSPARM", "TSVAL", "TSVAL1", "TSVALCD"]), str(["TSPARM", "TSVAL", "TSVALCD"])]
        for got in (one("CORE-000550", ["TSVAL1"]), one("CORE-001082", ["TSVAL2", "Char", "null"]), one("CORE-000852", order)):
            self.assertEqual((got["verdict"], len(got["findings"])), ("FAIL", 1))
        for got in (one("CORE-000550", ["TSVAL1"], ["TSFOO"]), one("CORE-000852", [str(["TSVAL1", "TSFOO"]), str([])]), one("CORE-000999", ["TSVAL1"]), one("CORE-000550")):
            self.assertEqual((len(got["about_long_text_columns_only"]), len(got["findings"])), (0, 1))

    def test_engine_runner_refuses_a_missing_engine_and_unexpected_files(self):
        folder = Path(self.tmp.name)
        with self.assertRaisesRegex(SystemExit, "No core.py"):
            run(folder / "x.zip", folder, "python", "ct")
        (folder / "core.py").write_text("")
        with ZipFile(folder / "bad.zip", "w") as z:
            z.writestr("../evil.json", "{}")
        with self.assertRaisesRegex(ValueError, "Exactly five"):
            run(folder / "bad.zip", folder, "python", "ct")


if __name__ == "__main__":
    unittest.main()
