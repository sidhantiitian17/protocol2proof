"""The study package, the checks written for new forms, and what-if on ordinary USDM schedules."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from protocol2proof import delivery, draft_design, draft_whatif
from protocol2proof.api import create_app
from protocol2proof.recall_dev import canonical, digest
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, protocol, write_kit


class Codes(unittest.TestCase):
    def test_visit_codes_come_from_the_visit_label(self):
        used = set()
        labels = {"Visit 1 – Screening": "SCR", "Visit 2 – Cycle 1 Day 1": "C1D1", "Visit 5 – Week 8: imaging and Cycle 2": "WK8",
                  "Visit 8 – Week 36, then every 12 weeks until progression": "WK36Q12", "Visit 2 – Day 0 post-dose (6 h)": "D0PD",
                  "Visit 2 – Day -1 (admission)": "DM1", "End of Treatment (EOT)": "EOT", "Early Termination (ET)": "ET",
                  "Unscheduled visit (symptoms)": "UNS", "Visit 9 – Month 6 (Cycle 7 Day 1)": "M6", "Repeat Week 8": "WK8_2"}
        self.assertEqual({x: delivery.folder(x, used) for x in labels}, labels)

    def test_form_codes_are_short_readable_and_unique(self):
        used = {"VTE"}
        names = {"Diabetes Treatment Satisfaction Questionnaire (DTSQ)": "DTSQ", "Six-minute walk distance": "SMWD", "KCCQ-12 scores": "KCCQ12",
                 "Venous thromboembolism event": "VTE2", "Castration status": "CASTSTAT"}
        self.assertEqual({x: delivery.form_code(x, used) for x in names}, names)


class Package(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        write_kit(Path(cls.tmp.name) / "kit.zip")
        cls.client = TestClient(create_app(catalog=StudyCatalog(Path(cls.tmp.name) / "kit.zip")))
        cls.books = cls.read(cls.get("package.zip"))
        cls.later = cls.read(cls.get("package.zip", version="2.0"))

    @classmethod
    def get(cls, path, version="1.0", **more):
        return cls.client.get("/api/study-draft/" + path, params={"study": STUDY, "version": version, **more})

    @staticmethod
    def read(response):
        assert response.status_code == 200, response.text
        with ZipFile(BytesIO(response.content)) as z:
            return {re.sub(r"^.*?_V[\d.]+_|\.xlsx$", "", n): load_workbook(BytesIO(z.read(n))) for n in z.namelist()}

    def rows(self, book, sheet, books=None):
        head, *rows = (books or self.books)[book][sheet].iter_rows(values_only=True)
        return [dict(zip(head, r)) for r in rows]

    def test_every_deliverable_has_its_own_workbook_and_library_sheets(self):
        self.assertEqual(set(self.books), {"Collation_List", "eCRF_Specification", "CDASH_Metadata", "Edit_Check_Specification", "Data_Management_Plan",
                                           "Report_List", "Data_Transfer_Agreement", "SDTM_Metadata", "Lineage", "Open_Items"})
        self.assertEqual(self.books["Collation_List"].sheetnames, ["README", "Visits", "Form_by_Visit", "Conditions", "Occurrences"])
        self.assertLessEqual({"3_Biomedical_Concepts", "5_Visit_Timepoint_Map", "6c_Unit_Conversions"}, set(self.books["Data_Transfer_Agreement"].sheetnames))

    def test_no_generated_long_id_reaches_a_deliverable_and_links_still_hold(self):
        for book in self.books.values():
            for sheet in (s for s in book if s.title != "ID_Map"):          # the one sheet that lists them, next to the short IDs
                for row in sheet.iter_rows(values_only=True):
                    self.assertFalse([c for c in row if isinstance(c, str) and delivery.LONG.search(c)], sheet.title)
        forms = [r["FormOID"] for r in self.rows("eCRF_Specification", "Forms")]
        self.assertEqual(len(forms), len(set(forms)))
        for book, sheet, column in (("eCRF_Specification", "Fields", "FormOID"), ("Collation_List", "Form_by_Visit", "FormOID")):
            self.assertLessEqual({r[column] for r in self.rows(book, sheet)}, set(forms))

    def test_collation_list_uses_the_sample_layout(self):
        sheet = self.books["Collation_List"]["Form_by_Visit"]
        head = [c.value for c in sheet[1]]
        folders = [r["FolderOID"] for r in self.rows("Collation_List", "Visits")]
        self.assertEqual(head, ["FormOID", "FormName", *folders, "Source Activity IDs"])
        self.assertEqual(folders[-1], "LOGS")
        self.assertLessEqual({c for r in sheet.iter_rows(min_row=2, min_col=3, max_col=len(head) - 1, values_only=True) for c in r}, {"X", "CONDITIONAL", "MIXED", None})

    def test_an_unstated_window_stays_blank_and_a_stated_zero_stays_zero(self):
        rows = self.rows("Collation_List", "Visits")
        self.assertIn("Window Source", rows[0])
        for r in rows:
            blank = [r[k] is None for k in ("WindowBefore(days)", "WindowAfter(days)")]
            if r["Window Source"] == "Stated in the protocol":
                self.assertEqual(blank, [False, False], r)
            elif r["Window Source"] in ("Not stated in the protocol", "No fixed day"):
                self.assertEqual(blank, [True, True], r)

    def test_every_occurrence_keeps_its_exact_source_ids(self):
        wanted = self.client.get("/api/study-draft", params={"study": STUDY, "version": "1.0"}).json()["tables"]["Occurrences"]
        got = self.rows("Collation_List", "Occurrences")
        self.assertEqual(len(got), len(wanted["rows"]))
        for column in ("Timeline ID", "Instance ID", "Encounter ID"):
            at = wanted["columns"].index(column)
            self.assertEqual([r[column] or "" for r in got], [r[at] or "" for r in wanted["rows"]], column)

    def test_components_say_why_they_are_there(self):
        for book, sheet in (("eCRF_Specification", "Forms"), ("eCRF_Specification", "Fields"), ("Edit_Check_Specification", "EditChecks"),
                            ("Data_Management_Plan", "DMP_Items"), ("Report_List", "ReviewReports"), ("SDTM_Metadata", "Variables")):
            for r in self.rows(book, sheet):
                self.assertIn(r["Classification"], ("Reused", "Reused with modification", "New"), sheet)
                self.assertTrue(r["Rationale"], (sheet, r))
                if r["Classification"] == "New":
                    self.assertIsNone(r["Match Score"])

    def test_lineage_marks_what_an_amendment_changed(self):
        self.assertEqual({r["Change status"] for r in self.rows("Lineage", "Artifacts")}, {"First version"})
        self.assertLessEqual({r["Change status"] for r in self.rows("Lineage", "Artifacts", self.later)}, {"Added", "Changed", "Unchanged"})

    def test_new_fields_have_checks_and_every_new_check_has_cases(self):
        fields = {(r["FormOID"], r["FieldOID"]) for r in self.rows("eCRF_Specification", "Fields") if r["Classification"] == "New"}
        checks = [r for r in self.rows("Edit_Check_Specification", "EditChecks") if r["Classification"] == "New"]
        self.assertTrue(fields)
        self.assertLessEqual(fields, {(r["CRF Form OID"], r["Target Field"]) for r in checks})
        self.assertTrue(all(r["Test cases"] and r["Source"] for r in checks))
        self.assertEqual(len({r["Check ID"] for r in checks}), len(checks))

    def test_a_reviewed_package_waits_for_decisions(self):
        self.assertEqual(self.get("package.zip", scope="reviewed").status_code, 409)
        self.assertEqual(self.get("package.zip", scope="other").status_code, 400)

    def test_a_proposed_change_gives_marked_drafts_and_saves_nothing(self):
        at = {"study": STUDY, "version": "1.0"}
        before = self.client.get("/api/study-draft", params=at).json()
        pins = self.get("what-if").json()
        body = {k: pins[k] for k in ("source_sha256", "basis_sha256")} | {"edit": {"kind": "participants", "count": 321}}
        books = self.read(self.client.post("/api/study-draft/what-if/package.zip", params=at, json=body))
        self.assertIn("Hypothetical", books["Collation_List"]["README"]["A3"].value)
        self.assertIn("321", [str(r["TSVAL"]) for r in self.rows("SDTM_Metadata", "TS", books)])
        self.assertEqual(before, self.client.get("/api/study-draft", params=at).json())


class StudyChecks(unittest.TestCase):
    TABLES = {"Forms": ((), [{"FormOID": "DM", "FormName": "Demographics", "Primary SDTM Domain": "DM", "Review State": "Suggested", "Source Activity IDs": "ACT-1"}]),
              "Fields": ((), [{"FormOID": "DM", "FieldOID": "AGE", "Question Text": "What is the age in years?", "Data Type": "integer"}]),
              "EditChecks": ((), [{"Check ID": "STUDY-EC-004"}]),
              "Occurrences": ((), [{"FormOID": "DM", "Activity ID": "ACT-1", "Conditions": json.dumps([{"text": "Only for adults."}])}])}

    def test_age_limits_and_conditions_come_from_the_protocol(self):
        checks, cases = draft_design.study_checks(self.TABLES, [("IN-01", "Adults aged 18 to 80 years at consent.")])
        self.assertEqual([r["Check ID"] for r in checks], ["STUDY-EC-005", "STUDY-EC-006"])
        self.assertIn("Only for adults.", checks[0]["Condition / Logic (Plain English)"])
        expected = {r["Input"]: r["Expected Result"] for r in cases if r["Check ID"] == "STUDY-EC-006"}
        self.assertEqual(expected, {"18 years": "No query", "80 years": "No query", "17 years": "Query", "81 years": "Query"})

    def test_a_form_that_is_sometimes_unconditional_gets_no_condition_check(self):
        tables = {**self.TABLES, "Occurrences": ((), [*self.TABLES["Occurrences"][1], {"FormOID": "DM", "Activity ID": "ACT-2", "Conditions": "[]"}])}
        self.assertEqual(draft_design.study_checks(tables)[0], [])


class OrdinarySchedule(unittest.TestCase):
    """Visits as the kit writes them: an epoch, the next visit, and a duration from Day 1."""
    def setUp(self):
        self.doc = protocol()
        design = self.doc["study"]["versions"][0]["studyDesigns"][0]
        line = design["scheduleTimelines"][0]
        first, second = line["instances"][:2]
        first.update(epochId="EPOCH-1", defaultConditionId=second["id"])
        second.update(epochId="EPOCH-1")
        self.visit = second["encounterId"]
        timing = next(t for t in line["timings"] if t["id"] == next(e for e in design["encounters"] if e["id"] == self.visit)["scheduledAtId"])
        timing.update(type={"decode": "After"}, relativeToFrom={"decode": "Start to Start"}, relativeFromScheduledInstanceId=second["id"],
                      relativeToScheduledInstanceId=first["id"], value="P28D", valueLabel="Day 29")
        self.timing = timing["id"]

    def move(self, day, doc=None):
        doc = doc or self.doc
        out = draft_whatif.preview(doc, STUDY, "1.0", {"kind": "visit", "id": self.visit, "day": day, "before": 1, "after": 3}, source_sha256=digest(canonical(doc)))
        design = out["document"]["study"]["versions"][0]["studyDesigns"][0]
        return next(t for t in design["scheduleTimelines"][0]["timings"] if t["id"] == self.timing)

    def test_day_duration_and_window_move_together(self):
        moved = self.move(36)
        self.assertEqual([moved[k] for k in ("value", "valueLabel", "windowLower", "windowUpper")], ["P35D", "Day 36", "P1D", "P3D"])

    def test_a_contradictory_or_reversed_timing_is_refused(self):
        wrong = deepcopy(self.doc)
        next(t for t in wrong["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"][0]["timings"] if t["id"] == self.timing)["value"] = "P20D"
        for day, doc in ((36, wrong), (0, None), (-3, None)):
            with self.subTest(day=day), self.assertRaises(draft_whatif.WhatIfRefused):
                self.move(day, doc)


if __name__ == "__main__":
    unittest.main()
