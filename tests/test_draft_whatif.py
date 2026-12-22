"""What-if versions, proposed variables, lineage and study comparison. Synthetic data only."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from protocol2proof.api import create_app
from protocol2proof.draft_variables import candidate, form_checks, propose
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, protocol, write_kit


class Variables(unittest.TestCase):
    def names(self, domain, *fields):
        return [p["variable"] for p in propose(domain, fields)]

    def test_wording_and_type_pick_the_standard_variable(self):
        self.assertEqual(self.names("QS", ("Was the questionnaire completed", "codelist"), ("Date of completion", "date"), ("Total score", "integer"), ("Mode of completion", "codelist")),
                         ["QSSTAT", "QSDTC", "QSORRES", "QSMETHOD"])
        self.assertEqual(self.names("CE", ("Date of onset", "date"), ("Severity", "codelist"), ("Outcome", "codelist"), ("Was it confirmed by biopsy", "codelist")),
                         ["CESTDTC", "CESEV", "CEOUT", "QVAL"])
        self.assertEqual(self.names("CM", ("Medicine name", "string"), ("Dose", "decimal"), ("Start date", "date"), ("End date", "date"), ("Is the medicine ongoing", "codelist")),
                         ["CMTRT", "CMDOSE", "CMSTDTC", "CMENDTC", "CMENRTPT"])

    def test_one_variable_is_not_used_for_two_dates(self):
        self.assertEqual(self.names("FA", ("Date of assessment", "date"), ("Date rescue started", "date")), ["FADTC", "FAORRES"])
        self.assertEqual(self.names("CE", ("Date of onset", "date"), ("Hospital admission date", "date")), ["CESTDTC", "QVAL"])

    def test_no_domain_means_no_proposal(self):
        self.assertEqual({p["variable"] for d in (None, "PENDING", "") for p in propose(d, [("Date of test", "date")])}, {"PENDING"})

    def test_library_candidate_gives_a_reason(self):
        self.assertEqual(candidate("Foot pain", "FA", [], [("S2", "Foot pain score")])[0], "Yes")
        self.assertEqual(candidate("Walk test", "FT", [], [])[0], "Consider")
        self.assertEqual(candidate("Titration choice", "FA", [], [("S2", "Foot pain")])[0], "No")

    def test_new_form_checks_use_only_limits_printed_in_the_question(self):
        rows = [{"FieldOID": n, "Question Text": q, "Data Type": t} for n, q, t in (("A", "Pain now (0–10)", "integer"), ("B", "Visit date", "date"), ("C", "Weight", "decimal"))]
        got = form_checks({"FormOID": "N1", "FormName": "X"}, rows)
        self.assertEqual([(c["Target Field"], c["Condition / Logic (Plain English)"]) for c in got],
                         [("A", "Pain now (0–10) should be between 0 and 10."), ("B", "Visit date must not be in the future.")])


class WhatIf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(cls.kit)

    def setUp(self):
        self.client = TestClient(create_app(catalog=StudyCatalog(self.kit)))

    def get(self, path="", version="1.0", **extra):
        r = self.client.get("/api/study-draft" + path, params={"study": STUDY, "version": version, **extra})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def rows(self, name, version="1.0"):
        t = self.get(version=version)["tables"][name]
        return [dict(zip(t["columns"], r)) for r in t["rows"]]

    def change(self, status=200, version="1.0", **body):
        r = self.client.post("/api/study-draft/what-if", params={"study": STUDY, "version": version}, json=body)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def decide(self, key, version, action="approve", **extra):
        item = next(i for i in self.get(version=version)["items"] if i["key"] == key)
        r = self.client.post("/api/study-draft/decisions", params={"study": STUDY, "version": version},
                             json={"reviewer": "Rae", "reason": "Because", "items": [{"key": key, "action": action, "dep_hash": item["dep_hash"], **extra}]})
        self.assertEqual(r.status_code, 200, r.text)

    def state(self, key, version):
        return next(i["state"] for i in self.get(version=version)["items"] if i["key"] == key)

    def test_a_wider_window_regenerates_every_output_that_uses_it(self):
        got = self.change(kind="visit", id="ENC-02", day=29, before=7, after=7)
        self.assertEqual((got["version"], got["change"]), ("1.0-W1", "Week 4: Day 29 ± 7 days"))
        rule = lambda v: next(r["Condition / Logic (Plain English)"] for r in self.rows("EditChecks", v) if r["Source Activity IDs"] == "ENC-02")
        self.assertIn("between Day 22 and Day 36", rule("1.0-W1"))
        self.assertIn("between Day 27 and Day 31", rule("1.0"))                       # the protocol is untouched
        diff = self.get("/changes", version="1.0-W1", since="1.0")
        self.assertEqual({c["what"] for c in diff["protocol"] if c["change"] != "unchanged"}, {"Week 4"})
        self.assertLessEqual({"Visits", "EditChecks", "TestCases", "SDTM_TV"}, {o["output"] for o in diff["outputs"]})
        self.assertTrue(all(o["team"] for o in diff["outputs"]))

    def test_an_endpoint_can_move_and_changes_can_be_combined(self):
        first = self.change(kind="endpoint", id="EP-1", visit="ENC-01")
        self.assertEqual(next(r["Visits"] for r in self.rows("Endpoints", first["version"]) if r["Endpoint ID"] == "EP-1"), "Baseline")
        second = self.change(version=first["version"], kind="participants", count=90)
        self.assertEqual(second["version"], "1.0-W2")
        self.assertIn("EP-1 moves", second["change"])
        self.assertEqual(next(r["TSVAL"] for r in self.rows("SDTM_TS", "1.0-W2") if r["TSPARMCD"] == "PLANSUB"), "90")

    def test_an_activity_can_be_added_or_removed(self):
        at = lambda v: next(r for r in self.rows("Form_by_Visit", v) if r["FormOID"] == "QGRIP")
        self.assertEqual(at("1.0")["V02"], "X")
        self.assertIsNone(at(self.change(kind="activity", id="ACT-01", visit="ENC-02", change="remove")["version"])["V02"])
        self.assertIn("added at Week 4", self.change(kind="activity", id="ACT-05", visit="ENC-02", change="add")["change"])

    def test_bad_changes_are_refused_and_leave_nothing_open(self):
        for body in ({}, {"kind": "arms"}, {"kind": "visit", "id": "ENC-02", "day": 29, "before": 2, "after": 2}, {"kind": "visit", "id": "ENC-02", "day": 29, "before": -1, "after": 2},
                     {"kind": "visit", "id": "ENC-02", "day": "29", "before": 1, "after": 2}, {"kind": "visit", "id": "ENC-9", "day": 29, "before": 1, "after": 2},
                     {"kind": "endpoint", "id": "EP-1", "visit": "ENC-02"}, {"kind": "activity", "id": "ACT-01", "visit": "ENC-02", "change": "add"},
                     {"kind": "activity", "id": "ACT-05", "visit": "ENC-02", "change": "remove"}, {"kind": "participants", "count": 60}, {"kind": "participants", "count": True}):
            self.change(400, **body)
        study = next(s for s in self.client.get("/api/studies").json()["studies"] if s["id"] == STUDY)
        self.assertEqual((study["versions"], study["what_if"]), (["1.0", "2.0"], {}))

    def test_what_if_decisions_never_reach_the_real_version(self):
        self.decide("ACT-01", "1.0")
        w = self.change(kind="participants", count=90)["version"]
        self.assertEqual(self.state("ACT-01", w), "approved")                            # unchanged input, so the approval holds
        self.decide("ACT-01", w, "reject")
        self.decide("ACT-03", w)
        self.assertEqual([self.state(k, "1.0") for k in ("ACT-01", "ACT-03")], ["approved", "suggested"])
        self.assertEqual([self.state(k, w) for k in ("ACT-01", "ACT-03")], ["rejected", "approved"])

    def test_a_what_if_can_be_closed_and_says_what_it_is_in_the_workbook(self):
        w = self.change(kind="participants", count=90)["version"]
        book = load_workbook(BytesIO(self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": w, "scope": "draft"}).content))
        self.assertIn("What-if draft", book["README"]["B4"].value)
        where = {"study": STUDY, "version": w}
        self.assertEqual(self.client.delete("/api/study-draft/what-if", params=where, headers={"Origin": "http://elsewhere.example"}).status_code, 403)
        self.assertEqual(self.client.delete("/api/study-draft/what-if", params=where).status_code, 200)
        self.assertEqual(self.client.get("/api/study-draft", params=where).status_code, 404)
        self.assertEqual(self.client.delete("/api/study-draft/what-if", params={**where, "version": "1.0"}).status_code, 404)

    def test_amendment_compares_real_versions_only(self):
        self.change(kind="participants", count=90)
        r = self.client.get("/api/studies").json()["studies"]
        self.assertEqual(next(s["versions"] for s in r if s["id"] == STUDY), ["1.0", "1.0-W1", "2.0"])

    # lineage
    def test_lineage_walks_both_ways(self):
        end = self.get("/lineage", id="Endpoint:EP-1")
        self.assertEqual([g["kind"] for g in end["from"]], [])
        self.assertLessEqual({"Activity", "Form", "Field", "Edit check", "Review item"}, {g["kind"] for g in end["to"]})
        field = self.get("/lineage", id="Field:QGRIP.GRIPVAL")
        sources = {g["kind"]: [n["code"] for n in g["nodes"]] for g in field["from"]}
        self.assertEqual((sources["Endpoint"], sources["Activity"], sources["Form"]), (["EP-1"], ["ACT-01"], ["QGRIP"]))
        self.assertEqual(self.client.get("/api/study-draft/lineage", params={"study": STUDY, "version": "1.0", "id": "Form:NOPE"}).status_code, 404)

    def test_a_vendor_test_leads_back_to_its_own_activity(self):
        got = self.get("/lineage", id="Vendor test:T-LAB.Zinc")
        self.assertEqual([[n["code"] for n in g["nodes"]] for g in got["from"] if g["kind"] == "Activity"], [["ACT-08"]])

    def test_every_artifact_has_a_record_with_source_origin_and_change_status(self):
        book = load_workbook(BytesIO(self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": "2.0", "scope": "draft"}).content))
        head, *rows = book["Lineage_Records"].iter_rows(values_only=True)
        rows = {(r[0], r[1]): dict(zip(head, r)) for r in rows}
        field = rows["eCRF field", "QGRIP.GRIPVAL"]
        self.assertEqual((field["Protocol Source"], field["Protocol Section"], field["Library Origin"], field["Change Status"]), ("ACT-01", "8.1", "Global library", "Unchanged"))
        self.assertEqual((rows["Trial design criterion", "IN1"]["Change Status"], rows["eCRF form", "N02"]["Library Origin"]), ("Modified", "New for this study"))
        self.assertTrue(all(r["Protocol Source"] and r["Library Origin"] and r["Change Status"] for r in rows.values()))

    # another study
    def test_two_studies_can_be_compared(self):
        doc = json.loads(json.dumps(protocol()).replace(STUDY, "OTHER-1"))
        acts = doc["study"]["versions"][0]["studyDesigns"][0]
        acts["activities"] = [a for a in acts["activities"] if a["id"] not in ("ACT-02", "ACT-09")]
        for i in acts["scheduleTimelines"][0]["instances"]:
            i["activityIds"] = [a for a in i["activityIds"] if a not in ("ACT-02", "ACT-09")]
        self.assertEqual(self.client.post("/api/study-draft/protocol", json=doc).status_code, 200)
        parts = {p["part"]: p for p in self.get("/compare", other="OTHER-1", other_version="1.0")["parts"]}
        self.assertIn("Grip Strength", parts["Library forms"]["shared"])
        self.assertEqual((parts["New forms"]["left"], parts["New forms"]["right"]), (["Balance diary"], []))
        self.assertEqual(self.client.get("/api/study-draft/compare", params={"study": STUDY, "version": "1.0", "other": STUDY, "other_version": "2.0"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
