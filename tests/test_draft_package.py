"""New-form proposals, study-specific changes, lineage and the deliverables package. Synthetic kit only."""
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import httpx
from openpyxl import load_workbook

from protocol2proof import draft_ask
from protocol2proof.draft_package import folder_codes
from protocol2proof.draft_proposals import differences, propose, short_code
from protocol2proof.study_drafts import MappingStore, base_variables
import test_draft_values as values
from test_study_drafts import STUDY

Q = {"study": STUDY, "version": "1.0"}


class Rules(unittest.TestCase):
    def test_variables_follow_the_question_type_and_domain(self):
        got = propose("QS", [("Date of assessment", "date"), ("Was the assessment performed?", "codelist"), ("Total score", "integer")])
        self.assertEqual([(p["cdash"], p["variable"]) for p in got], [("QSDAT", "QSDTC"), ("QSPERF", "QSSTAT"), ("QSORRES", "QSORRES")])
        got = propose("CM", [("Start date", "date"), ("Favourite colour", "string")])
        self.assertEqual([(p["domain"], p["variable"], p["standard"]) for p in got], [("CM", "CMSTDTC", True), ("SUPPCM", "QVAL", False)])
        self.assertEqual(propose(None, [("Total score", "integer")])[0]["variable"], "PENDING", "no domain, no proposal")

    def test_short_codes_are_readable_and_unique(self):
        self.assertEqual([short_code("Balance diary"), short_code("Hand and wrist strength"), short_code("Falls"), short_code("6 minute walk test")], ["BADI", "HWS", "FALL", "MWT"])
        self.assertEqual(short_code("Falls", {"FALL", "FALL2"}), "FALL3")

    def test_folder_names_come_from_the_label_and_never_repeat(self):
        labels = ["Visit 1 – Screening", "Visit 2 – Cycle 1 Day 1", "Visit 3 – Week 4", "Visit 4 – Week 4 (repeat)", "Visit 5 – Day 0 post-dose", "Early Termination (ET)", "Something else"]
        got = folder_codes([{"FolderOID": f"V{n}", "Visit": v} for n, v in enumerate(labels, 1)])
        self.assertEqual(list(got.values()), ["SCR", "C1D1", "V3", "V4", "D0PD", "ET", "V7"])

    def test_a_library_form_that_lacks_something_is_named(self):
        fields = [{"Question Text": "Which hand was tested?", "Short Question Text": "Hand tested", "Codelist/Unit": "HAND"}]
        lists = [{"CodelistID": "HAND", "CodedValue": "LEFT", "Decode": "Left"}]
        code = lambda c: {"code": {"code": c.upper(), "decode": c}}
        concept = [{"properties": [{"name": "Hand tested", "responseCodes": [code("Left"), code("Both")]}, {"name": "Grip duration"}]}]
        self.assertEqual(differences(concept, fields, lists), ["Add choices to Hand tested: Both", "Add a field: Grip duration"])
        self.assertEqual(differences([{"properties": [{"name": "Hand tested", "responseCodes": [code("Left")]}]}], fields, lists), [])

    def test_a_value_level_row_is_not_a_second_definition(self):
        rows = [{"Domain": "QS", "Variable": "QSORRES"}, {"Domain": "QS", "Variable": "QSORRES", "Where Condition": 'QSTESTCD EQ "A"'}, {"Domain": "MK", "Variable": "MKDTC"}, {"Domain": "MK", "Variable": "MKDTC"}]
        self.assertEqual(dict(base_variables({"variables": ((), rows)})), {("QS", "QSORRES"): 1, ("MK", "MKDTC"): 2})


class Package(unittest.TestCase):
    setUpClass, setUp = classmethod(values.DraftValues.setUpClass.__func__), values.DraftValues.setUp
    rows = staticmethod(values.DraftValues.rows)
    draft, item, decide, ok, approve_all, values_, saved, table, gap, fill, post = (getattr(values.DraftValues, n) for n in (
        "draft", "item", "decide", "ok", "approve_all", "values", "saved", "table", "gap", "fill", "post"))
    values = values.DraftValues.values

    def files(self, scope="draft", version="1.0"):
        r = self.client.get("/api/study-draft/package.zip", params={"study": STUDY, "version": version, "scope": scope})
        self.assertEqual(r.status_code, 200, r.text[:300])
        with ZipFile(BytesIO(r.content)) as z:
            return {n.removeprefix(STUDY + "_").removesuffix(".xlsx"): load_workbook(BytesIO(z.read(n))) for n in z.namelist()}

    def sheet(self, book, name):
        head, *rows = book[name].values
        return [dict(zip(head, r)) for r in rows]

    def test_each_deliverable_is_its_own_file(self):
        files = self.files()
        self.assertEqual(set(files), {"Collation_List", "eCRF_Specification", "Edit_Check_Specification", "Data_Management_Plan", "Report_List", "Data_Transfer_Agreement",
                                      "CDASH_Metadata", "SDTM_Metadata", "Lineage_and_Open_Items"})
        for name, book in files.items():
            self.assertIn("Independent expert review has not been done", " ".join(str(r[1]) for r in book["README"].values), name)
        self.assertEqual([c.value for c in files["Collation_List"]["Visits"][1]],
                         ["FolderOID", "Visit", "TargetDay", "WindowBefore(days)", "WindowAfter(days)", "Type", "USDM Encounter ID", "Timing (protocol)"])
        self.assertEqual([(r["FolderOID"], r["Type"]) for r in self.sheet(files["Collation_List"], "Visits")], [("BL", "Scheduled"), ("WK4", "Scheduled"), ("LOGS", "Log")])
        text = str([list(s.values) for n, b in files.items() for s in b if s.title != "Codes"])
        self.assertNotRegex(text, r"N[FI][0-9A-F]{64}")

    def test_new_fields_show_proposals_in_the_draft_and_only_answers_after_review(self):
        new = [r for r in self.sheet(self.files()["eCRF_Specification"], "Fields") if r["Classification"] == "New"]
        self.assertTrue(new)
        self.assertEqual({r["Variable Status"] for r in new}, {"Proposed; a data standards expert must confirm"})
        self.assertEqual({(r["CDASH Variable"], r["SDTM Target Variable"]) for r in new}, {("QSORRES", "QSORRES")})
        self.assertEqual({r["CDASH Variable"] for r in self.table("Fields") if r["Classification"] == "New"}, {"PENDING"}, "the full draft keeps the cell open")
        self.approve_all()
        self.assertEqual({r["SDTM Target Variable"] for r in self.sheet(self.files("reviewed")["eCRF_Specification"], "Fields") if r["Classification"] == "New"}, {"PENDING"})

    def test_a_standard_name_survives_review_and_a_local_code_does_not(self):
        self.approve_all()
        field = next(r for r in self.table("Fields") if r["Classification"] == "New")
        prefix = f"Fields|{field['FormOID']}|{field['FieldOID']}|"
        for name, kept in (("MKORRES", "MKORRES"), ("MKLOCAL", "PENDING")):
            self.saved(**{prefix + "SDTM Target Domain": "MK", prefix + "SDTM Target Variable": "MKORRES", prefix + "CDASH Variable": name})
            r = self.client.post("/api/study-draft/values/review", params=Q, json={"token": self.values()["review_token"], "reviewer": "Example specialist", "reason": "Checked"})
            self.assertEqual(r.status_code, 200, r.text)
            book = load_workbook(BytesIO(self.client.get("/api/study-draft.xlsx", params={**Q, "scope": "reviewed"}).content))
            row = next(r for r in self.sheet(book, "Fields") if r["FieldOID"] == field["FieldOID"])
            self.assertEqual((row["CDASH Variable"], row["SDTM Target Variable"]), (kept, "MKORRES"))

    def test_new_forms_bring_checks_with_cases(self):
        own = [r for r in self.table("EditChecks") if str(r["Check ID"]).startswith("STUDY-NF-")]
        cases = {r["Check ID"] for r in self.table("TestCases")}
        self.assertTrue(all(r["Classification"] == "New" and "confirm" in r["Applicability"] for r in own))
        self.assertLessEqual({r["Check ID"] for r in own}, cases)

    def test_a_reviewer_records_a_change_to_a_library_form(self):
        item = self.item("ACT-01")
        body = {"key": "ACT-01", "action": "approve", "dep_hash": item["dep_hash"], "forms": ["QGRIP"], "modification": "Add the hand used"}
        send = lambda reason: self.client.post("/api/study-draft/decisions", params=Q, json={"reviewer": "A person", "reason": reason, "items": [body]})
        self.assertEqual(send("").status_code, 400)
        self.assertEqual(send("The protocol asks for it").status_code, 200)
        form = next(r for r in self.table("Forms") if r["FormOID"] == "QGRIP")
        self.assertEqual((form["Classification"], form["Study-specific Change"]), ("Reused with modification", "Add the hand used"))
        self.assertEqual({r["Classification"] for r in self.table("Fields") if r["FormOID"] == "QGRIP"}, {"Reused"})

    def test_an_older_decision_file_gains_the_column(self):
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "r.db")
            MappingStore(path)._db.close()
            with sqlite3.connect(path) as db:
                db.execute("ALTER TABLE mapping_decisions DROP COLUMN modification")
            db.close()
            self.assertEqual(MappingStore(path).history(STUDY), [])

    def test_lineage_records_and_map_walk_both_ways(self):
        rows = self.sheet(self.files(version="2.0")["Lineage_and_Open_Items"], "Lineage")
        field = next(r for r in rows if r["Artifact"] == "eCRF field" and r["Artifact ID"] == "QGRIP.GRIPVAL")
        self.assertEqual((field["Protocol Source"], field["Protocol Section"], field["Library Origin"], field["Change Status"]), ("ACT-01", "8.1", "QGRIP Global library", "Unchanged"))
        self.assertIn("Modified", {r["Change Status"] for r in rows})
        ask = lambda **k: self.client.get("/api/study-draft/map", params={**Q, **k})
        self.assertIn("Endpoint:EP-1", [e["id"] for e in ask().json()["elements"]])
        down = {g["kind"]: [n["code"] for n in g["nodes"]] for g in ask(element="Endpoint:EP-1").json()["to"]}
        self.assertIn("QGRIP", down["Form"])
        up = {g["kind"]: [n["code"] for n in g["nodes"]] for g in ask(element="SDTM variable:MK.MKORRES").json()["from"]}
        self.assertEqual((up["Endpoint"], up["Form"]), (["EP-1"], ["QGRIP"]))
        self.assertEqual(ask(element="Form:NONE").status_code, 404)

    def test_the_reviewed_package_waits_for_decisions(self):
        self.assertEqual(self.client.get("/api/study-draft/package.zip", params={**Q, "scope": "reviewed"}).status_code, 409)
        self.approve_all()
        self.assertIn("Only items approved here", str(list(self.files("reviewed")["Report_List"]["README"].values)))


FOUND = [{"kind": "Schedule", "title": "Schedule entries at Week 4", "text": "2 forms: Grip Strength: X, Adverse Events: X", "source": "Collation"},
         {"kind": "Protocol: Visits", "title": "Week 4", "text": "Day 29, window 3 days", "source": "ENC-02"}]


class ModelOnThisDevice(unittest.TestCase):
    MODEL = draft_ask.Model("http://127.0.0.1:9/v1", "tiny")

    def ask(self, *sentences, model=None, seen=None):
        def reply(request):
            (seen if seen is not None else []).append(request)
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"answer": [{"text": t, "sources": s} for t, s in sentences]})}}]})
        return draft_ask.ask("Which forms are collected at Week 4?", FOUND, model or self.MODEL, httpx.MockTransport(reply))

    def test_only_an_address_on_this_device_is_accepted(self):
        on = lambda url, name="tiny": draft_ask.on_this_device({"P2P_LOCAL_MODEL_URL": url, "P2P_LOCAL_MODEL": name})
        self.assertIsNone(draft_ask.on_this_device({}))
        for url in ("http://127.0.0.1:11434/v1", "http://localhost:8080/v1", "http://[::1]:1/v1"):
            self.assertEqual(on(url).name, "tiny")
        for url in ("https://model.example/v1", "http://10.0.0.5/v1", "http://127.0.0.1.example/v1", "http://localhost@model.example/v1", "http://127.0.0.1:bad/v1", "file:///x", ""):
            with self.subTest(url), self.assertRaises(draft_ask.ModelFailed):
                on(url)
        with self.assertRaises(draft_ask.ModelFailed):
            on("http://127.0.0.1:1/v1", "")

    def test_a_model_elsewhere_is_never_called(self):
        seen = []
        got = self.ask(("Two forms.", ["S1"]), model=draft_ask.Model("https://model.example/v1", "tiny"), seen=seen)
        self.assertEqual((got["mode"], seen), ("search", []))

    def test_unsupported_sentences_are_removed(self):
        got = self.ask(("Grip Strength is collected at Week 4.", ["S1"]), ("It is collected at Week 8.", ["S1"]), ("There are 7 forms at Week 4.", ["S1"]),
                       ("Yes, it is collected.", ["S1"]), ("No source here.", []), ("Unknown source.", ["S9"]))
        self.assertEqual(([s["text"] for s in got["sentences"]], got["removed"], got["mode"]), (["Grip Strength is collected at Week 4."], 5, "answer"))
        self.assertEqual(len(got["passages"]), 2)
        self.assertEqual(self.ask(("It is Week 9.", ["S1"]))["mode"], "search")

    def test_a_failing_model_leaves_the_search_results(self):
        for transport in (httpx.MockTransport(lambda r: httpx.Response(500)), httpx.MockTransport(lambda r: httpx.Response(200, text="nonsense")),
                          httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("no")))):
            got = draft_ask.ask("Week 4", FOUND, self.MODEL, transport)
            self.assertEqual((got["mode"], len(got["passages"])), ("search", 2))
            self.assertIn("odel", got["note"])

    def test_the_setting_is_reported(self):
        import os
        from fastapi.testclient import TestClient
        from protocol2proof.api import create_app
        with patch.dict(os.environ, {"P2P_LOCAL_MODEL_URL": "https://model.example/v1", "P2P_LOCAL_MODEL": "tiny"}):
            got = TestClient(create_app()).get("/api/study-draft/ask").json()
        self.assertEqual((got["model"], got["network_enabled"]), (None, False))
        self.assertIn("on this device", got["problem"])


if __name__ == "__main__":
    unittest.main()
