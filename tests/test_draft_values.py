"""Values, fields and test cases a person supplies, on the synthetic kit only."""
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
import test_study_drafts as base
from test_study_drafts import STUDY, protocol, write_kit


class DraftValues(unittest.TestCase):
    rows = staticmethod(base.StudyDrafts.rows)
    draft, item, decide, ok, approve_all, book = (getattr(base.StudyDrafts, n) for n in ("draft", "item", "decide", "ok", "approve_all", "book"))

    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(cls.kit)

    def setUp(self):
        self.client = TestClient(create_app(catalog=StudyCatalog(self.kit)))

    def values(self, version="1.0"):
        r = self.client.get("/api/study-draft/values", params={"study": STUDY, "version": version})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def gap(self, key, version="1.0"):
        found = self.values(version)["values"]
        def equivalent(actual):
            bits = actual.split("|")
            return "|".join(bits[:-2]+bits[-1:]) if bits[0] in {"DTA_Concepts","DTA_Visit_Map"} else actual
        [gap] = [g for g in found if key in {g["key"],equivalent(g["key"])}]
        return gap

    def post(self, entries, version="1.0", reviewer="Rae"):
        return self.client.post("/api/study-draft/values", params={"study": STUDY, "version": version}, json={"revision":self.values(version)["revision"],"reviewer": reviewer, "values": entries})

    def fill(self, version="1.0", **by_key):
        r = self.post([{"key": self.gap(k,version)["key"], "value": v, "basis": self.gap(k, version)["basis"]} for k, v in by_key.items()], version)
        return r

    def saved(self, *a, **k):
        r = self.fill(*a, **k)
        self.assertEqual(r.status_code, 200, r.text)

    def table(self, name, version="1.0"):
        return self.rows(self.draft(version)["tables"][name])

    def test_every_open_cell_is_offered_once(self):
        keys = [g["key"] for g in self.values()["values"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue({"DTA|T-LAB|Vendor name", "DTA|T-LAB|DTA version", self.gap("DTA_Visit_Map|T-LAB|Baseline|ProviderVisitCode")["key"],
                         self.gap("DTA_Concepts|T-LAB|B-peptide (fasting)|VendorTestCode")["key"]} <= set(keys))
        pending = sum(v == "PENDING" for n in ("Fields", "DTA_Concepts", "DTA_Visit_Map") for r in self.table(n)
                      for k, v in r.items() if k in ("CDASH Variable", "SDTM Target Domain", "SDTM Target Variable", "ConceptID", "VendorTestCode", "ProviderVisitCode"))
        self.assertEqual(sum(k.split("|")[0] in ("Fields", "DTA_Concepts", "DTA_Visit_Map") for k in keys), pending)

    def test_a_vendor_value_fills_the_transfer_and_its_summary(self):
        self.saved(**{"DTA|T-LAB|Vendor name": "Acme Labs", "DTA|T-LAB|DTA version": "0.1", "DTA_Visit_Map|T-LAB|Baseline|ProviderVisitCode": "BL",
                      "DTA_Concepts|T-LAB|B-peptide (fasting)|VendorTestCode": "BPEP", "DTA_Concepts|T-LAB|B-peptide (fasting)|ConceptID": "C-NEW"})
        self.assertIn("Acme Labs", [r["Value"] for r in self.table("DTA_Requirements")])
        self.assertEqual(self.table("DTA_Study")[0]["Value"], STUDY + " 0.1")
        self.assertEqual(self.table("DTA_Visit_Map")[0]["ProviderVisitCode"], "BL")
        attention = self.table("DTA_Summary")[0]["Needs attention"]
        self.assertNotIn("Vendor name", attention)
        self.assertNotIn("visit codes", attention)
        self.assertIn("Pending registration", attention)  # local codes do not provide vendor registration
        self.assertIn("B-peptide", attention)
        self.assertIn("Iron", attention)                          # a unit difference still needs a person
        self.assertEqual(self.gap("DTA|T-LAB|Vendor name")["entered"]["reviewer"], "Rae")

    def test_a_blank_reopens_the_value_and_the_log_keeps_both(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"P2P_REVIEW_DB": str(Path(tmp) / "log.sqlite")}):
            self.saved(**{"DTA|T-LAB|Vendor name": "Acme"})
            self.saved(**{"DTA|T-LAB|Vendor name": ""})
            self.assertEqual(self.gap("DTA|T-LAB|Vendor name")["state"], "open")
            db = sqlite3.connect(Path(tmp) / "log.sqlite")
            self.assertEqual([r[0] for r in db.execute("SELECT value FROM draft_values")], ["Acme", ""])
            for sql in ("DELETE FROM draft_values", "UPDATE draft_values SET value='x'"):
                with self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)
            db.close()

    def test_new_version_requires_reentry_even_when_row_is_unchanged(self):
        limit = "DTA_Visit_Map|T-LAB|Baseline|ProviderVisitCode"
        self.saved(**{limit: "BL", "DTA|T-LAB|Vendor name": "Acme"})
        self.assertEqual({self.gap(k, "2.0")["state"] for k in (limit, "DTA|T-LAB|Vendor name")}, {"open"})
        doc = protocol("2.0")
        doc["study"]["versions"][0]["versionIdentifier"] = "3.0"
        doc["study"]["versions"][0]["studyDesigns"][0]["encounters"][0]["description"] = "Day 1 ± 5 days"
        self.assertEqual(self.client.post("/api/study-draft/protocol", json=doc).status_code, 200)
        self.assertEqual(self.gap(limit, "3.0")["state"], "open")
        self.assertEqual(self.table("DTA_Visit_Map", "3.0")[0]["ProviderVisitCode"], "PENDING")
        self.saved("3.0", **{limit: "BL"})
        self.assertEqual(self.table("DTA_Visit_Map", "3.0")[0]["ProviderVisitCode"], "BL")

    def test_bad_values_are_refused_and_nothing_is_saved(self):
        name, code = "DTA|T-LAB|Vendor name", "DTA_Concepts|T-LAB|B-peptide (fasting)|VendorTestCode"
        good = {"key": name, "value": "Acme", "basis": self.gap(name)["basis"]}
        for bad in ({**good, "key": "Fields|X|Y|Z"}, {**good, "basis": "old"}, {**good, "value": "a\nb"}, {**good, "value": "x" * 201},
                    {**good, "value": "PENDING"}, {**good, "value": 5}, {"key": code, "value": "two words", "basis": self.gap(code)["basis"]}, None):
            self.assertEqual(self.post([good, bad]).status_code, 400, bad)
        self.assertEqual(self.post([good, good]).status_code, 400)
        self.assertEqual(self.post([good], reviewer=" ").status_code, 400)
        self.assertEqual(self.gap(name)["state"], "open")

    def test_a_person_can_design_the_fields_of_an_empty_form(self):
        form = next(f for f in self.values()["forms"] if f["form"] in {r["FormOID"] for r in self.table("Forms") if r["Source Activity IDs"] == "ACT-07"})
        oid=form["form"]
        entry = lambda *fields: {"key": form["key"], "basis": form["basis"], "fields": list(fields)}
        for bad in (["", "text", []], ["Q", "colour", []], ["Q", "choice", ["one"]], ["Q", "text", ["a", "b"]], ["Q", "choice", ["a", "a"]]):
            self.assertEqual(self.post([entry(bad)]).status_code, 400, bad)
        self.assertEqual(self.post([entry(["Whisker length", "number", []], ["Side", "choice", ["Left", "Right"]])]).status_code, 200)
        rows = [r for r in self.table("Fields") if r["FormOID"] == oid]
        self.assertEqual([(r["FieldOID"], r["Data Type"], r["SDTM Target Variable"]) for r in rows], [(oid+"01", "float", "PENDING"), (oid+"02", "codelist", "PENDING")])
        self.assertEqual([r["Decode"] for r in self.table("Codelists") if r["CodelistID"] == oid+"02_CL"], ["Left", "Right"])
        self.saved(**{f"Fields|{oid}|{oid}01|SDTM Target Variable": "ZZORRES"})
        self.assertEqual(next(r for r in self.table("Fields") if r["FieldOID"] == oid+"01")["SDTM Target Variable"], "ZZORRES")

    def test_a_person_can_write_cases_for_a_check_the_wording_leaves_open(self):
        check = next(c for c in self.values()["checks"] if c["id"] == "EC-3")
        entry = lambda cases: [{"key": check["key"], "basis": check["basis"], "cases": cases}]
        self.assertEqual(self.post(entry([["Same hand", "Left / Left", "No query"]])).status_code, 400)      # one side only
        self.assertEqual(self.post(entry([["a", "b", "Maybe"], ["c", "d", "Query"]])).status_code, 400)
        cases = [["Same hand", "Left / Left", "No query"], ["Other hand", "Left / Right", "Query"]]
        self.assertEqual(self.post(entry(cases)).status_code, 200)
        self.assertEqual([list(r.values()) for r in self.table("TestCases") if r["Check ID"] == "EC-3"], [["EC-3", *c] for c in cases])
        self.assertFalse(any(o["Item"] == "TestCases" for o in self.draft()["open"]))

    def test_missing_trial_summary_parameters_can_be_supplied(self):
        self.assertEqual(self.fill(**{"TS|SSTDTC": "1 March 2027"}).status_code, 400)
        self.saved(**{"TS|SSTDTC": "2027-03-01", "TS|SDTIGVER": "3.4"})
        ts = {r["TSPARMCD"]: r for r in self.table("SDTM_TS")}
        self.assertEqual((ts["SSTDTC"]["TSVAL"], ts["SSTDTC"]["STUDYID"], ts["SDTIGVER"]["TSVAL"]), ("2027-03-01", STUDY, "3.4"))
        self.assertNotIn("SDTMVER", ts)

    def test_the_reviewed_workbook_shows_who_supplied_what(self):
        self.saved(**{"DTA|T-LAB|Vendor name": "=1+1"})
        self.approve_all()
        pending_book = self.book("reviewed")
        self.assertEqual(pending_book["Supplied_Values"].max_row, 1)
        token=self.values()["review_token"]
        self.assertEqual(self.client.post("/api/study-draft/values/review",params={"study":STUDY,"version":"1.0"},json={"token":token,"reviewer":"Fixture reviewer","reason":"Reviewed synthetic values"}).status_code,200)
        book = self.book("reviewed")
        rows = list(book["Supplied_Values"].iter_rows(min_row=2, values_only=True))
        self.assertEqual([(r[2], r[3], r[4], r[7]) for r in rows], [("Vendor name", "=1+1", "Rae", "In use")])
        self.assertEqual(book["Supplied_Values"]["D2"].data_type, "s")
        left = int(next(r[1] for r in book["README"].iter_rows(values_only=True) if r[0] == "Values still to supply"))
        self.assertEqual(left, sum(g["state"] != "filled" for g in self.values()["values"]))


if __name__ == "__main__":
    unittest.main()
