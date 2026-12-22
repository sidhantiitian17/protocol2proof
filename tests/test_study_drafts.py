"""Reviewable study drafts on an independently authored synthetic kit. No participant material."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.study_drafts import DraftUnavailable, MappingStore, bind_rules, load_rules

PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
STUDY = "SYNTH-020"
ext = lambda **kv: [{"url": "https://nest3.0/usdm-ext/" + k, "valueString": v} for k, v in kv.items()]
FORMS = [  # FormOID, FormName, domain, level, IsLog, description, keywords
    ("QAE", "Adverse Events", "AE", "Global", "Yes", "Untoward events", "adverse event"),
    ("QCM", "Concomitant Medications", "CM", "Global", "Yes", "Other medicines", "medication"),
    ("QSAMP", "Laboratory Sample Collection", "LB", "Global", "No", "Sample taken", "sample"),
    ("QEX", "Study Treatment Administration", "EX", "Global", "Yes", "Dose given", "dose"),
    ("QDA", "Study Treatment Accountability", "DA", "Global", "Yes", "Units returned", "returned"),
    ("QMOD", "Dose Modification", "EX", "Global", "Yes", "Dose change", "change"),
    ("QCYC", "Treatment Cycle", "EX", "Global", "No", "Cycle", "cycle"),
    ("QRAD", "Radioligand Administration", "EX", "Global", "No", "Activity", "radioligand"),
    ("QCOMP", "Treatment Compliance", "DA", "Global", "No", "Adherence", "adherence"),
    ("QIE", "Eligibility Criteria", "IE", "Global", "No", "Criteria met", "eligibility"),
    ("QGRIP", "Grip Strength", "MK", "Global", "No", "Hand grip", "grip"),
    ("QSURG", "Surgical History", "PR", "Global", "No", "Operations", "surgery"),
]
FIELDS = [("QGRIP", "GRIPPERF", "Was grip strength performed?", "GRIPNY", "MK", "MKSTAT"),
          ("QGRIP", "GRIPVAL", "Grip strength result", "kg", "MK", "MKORRES"),
          ("QIE", "IEYN", "Were all criteria met?", "GRIPNY", "IE", "IEORRES"),
          *[(f[0], f[0] + "DT", f"Date of {f[1].lower()}", None, f[2], f[2] + "DTC") for f in FORMS if f[0] not in ("QGRIP", "QIE")]]


def workbook(**sheets):
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        ws = book.create_sheet(title)
        for r in rows:
            ws.append(r)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def library():
    field_header = ["FormOID", "FieldOID", "Question Text", "Short Question Text", "CDASH Variable", "Data Type", "Codelist/Unit",
                    "SDTM Target Domain", "SDTM Target Variable", "LibraryLevel"]
    return {
        "eCRF_Specification": workbook(
            Forms=[["FormOID", "FormName", "Primary SDTM Domain", "LibraryLevel", "IsLog", "Description", "Keywords"], *FORMS],
            Fields=[field_header, *[[f, o, q, q, None, "text", c, d, v, "Global"] for f, o, q, c, d, v in FIELDS]],
            Codelists=[["CodelistID", "CodedValue", "Decode", "Order"], ["GRIPNY", "Y", "Yes", 1], ["OTHER", "Z", "Unused", 1]]),
        "CDASH_Metadata": workbook(Form_Templates=[["Template", "CDASH Variable", "Question Text"],
            ["Grip Strength", "MKPERF", "Was grip strength performed?"], ["Treatment Cycle", "EXCYC", "Cycle"]]),
        "Data_Transfer_Agreement": workbook(**{"2_DTA_Data_Type": [["DTAID", "Source / Data Type"]],
            "3_Biomedical_Concepts": [["DTAID", "ConceptID", "ConceptName", "VendorTestCode"]]}),
        "Data_Management_Plan": workbook(DMP_Items=[["ItemID", "LibraryLevel", "Type", "PrimaryDomain", "Cross Form", "CrossDomains", "ReportID"],
            ["MR-1", "Global", "Manual Review", "MK", None, None, "REP-9"], ["KRI-1", "Global", "KRI", "MK", None, None, None],
            ["MR-2", "Global", "Manual Review", "EX", None, None, "MR-2"], ["MR-3", "Oncology", "Manual Review", "MK", None, None, "MR-3"],
            ["MR-4", "Global", "Manual Review", "MK", "Dose Modification", None, "MR-4"]]),
        "Report_List": workbook(ReviewReports=[["ReportID", "Report"], ["REP-9", "Grip listing"], ["MR-1", "Wrong join"], ["MR-2", "Dose listing"]]),
        "SDTM_Metadata": workbook(Datasets=[["Dataset", "Description"], ["MK", "Musculoskeletal"], ["EX", "Exposure"]],
            Variables=[["Domain", "Variable", "Label / Description", "Controlled Terminology", "Origin / Source / Method / Comment"],
                ["MK", "STUDYID", "Study", None, "Assigned | Sponsor"], ["MK", "MKORRES", "Result", "CL.GRIP", "Collected | CRF: QGRIP.GRIPVAL"],
                ["MK", "MKREFL", "Reflex", None, "Collected | CRF: OTHER.REFLEX"], ["EX", "EXDOSE", "Dose", None, "Collected | CRF: QEX.DOSE"]],
            Codelists=[["CodelistID", "Term (Submission Value)", "Decoded Value"], ["CL.GRIP", "KG", "Kilogram"], ["CL.X", "X", "Unused"]]),
        "Edit_Check_Specification": workbook(EditChecks=[["Check ID", "Target Field", "CRF Form OID"],
            ["EC-1", "GRIPVAL", "QGRIP"], ["EC-2", "QCYCDT", "QCYC"]]),
    }


def protocol(version="1.0"):
    act = lambda i, name, category="Efficacy", source="Site / EDC", section="8.1", concepts=(): {
        "id": i, "name": name, "biomedicalConceptIds": list(concepts),
        "extensionAttributes": ext(category=category, dataSource=source, m11Section=section)}
    prop = lambda i, name, codes=(): {"id": i, "name": name, "datatype": "string", "responseCodes": [
        {"id": f"{i}-{c}", "code": {"id": f"{i}-{c}c", "code": c, "decode": c.title()}} for c in codes]}
    enc = lambda i, label, day: {"id": f"ENC-{i}", "label": label, "scheduledAtId": f"T-{i}", "description": f"Day {day} ± 2 days",
                                 "extensionAttributes": ext(nominalStudyDay=str(day))}
    at = lambda i, *acts: {"id": f"SAI-{i}", "encounterId": f"ENC-{i}", "activityIds": list(acts)}
    timing = lambda i: {"id": f"T-{i}", "windowLower": "P2D", "windowUpper": "P2D"}
    design = {"id": "SD-1", "encounters": [enc("01", "Baseline", 1), enc("02", "Week 4", 29)],
        "activities": [act("ACT-01", "Grip strength", concepts=["BC-1"]), act("ACT-02", "Balance diary", concepts=["BC-2"]),
            act("ACT-03", "Adverse event assessment", "Safety"), act("ACT-04", "Knee surgery details", "Baseline"),
            act("ACT-05", "Inclusion / exclusion criteria review", "Eligibility"),
            act("ACT-06", "Zebra whisker appraisal"), act("ACT-07", "Rescue therapy", section="6.1")],
        "eligibilityCriteria": [{"id": "IN-1", "name": "IN-1", "criterionItemId": "I-1"}],
        "scheduleTimelines": [{"id": "TL", "timings": [timing("01"), timing("02")], "instances": [
            at("01", "ACT-01", "ACT-02", "ACT-03", "ACT-04", "ACT-05"), at("02", "ACT-01", "ACT-02", "ACT-03", "ACT-06", "ACT-07")]}]}
    ver = {"id": "V", "versionIdentifier": version, "studyIdentifiers": [{"id": "SI", "text": STUDY}], "studyDesigns": [design],
        "eligibilityCriterionItems": [{"id": "I-1", "text": "Aged 18 or over"}],
        "narrativeContentItems": [{"id": "N1", "name": "6.1", "text": "Rescue therapy on its own form."}], "conditions": [],
        "biomedicalConcepts": [
            {"id": "BC-1", "name": "Grip strength", "extensionAttributes": ext(targetSdtmDomain="MK"),
             "properties": [prop("P1", "Was grip strength performed?", ["Y"]), prop("P2", "Grip strength result")]},
            {"id": "BC-2", "name": "Balance diary", "extensionAttributes": ext(targetSdtmDomain="QS"),
             "properties": [prop("P3", "Falls since last visit", ["NONE", "SOME"]), prop("P4", "Dizzy spells")]}]}
    if version == "2.0":
        design["scheduleTimelines"][0]["instances"][1]["activityIds"].remove("ACT-01")   # schedule change
        ver["eligibilityCriterionItems"][0]["text"] = "Aged 21 or over"                  # criterion change
        ver["biomedicalConcepts"][1]["id"] = design["activities"][1]["biomedicalConceptIds"][0] = "BC-77"  # renumbered only
    return {"study": {"id": "S", "name": STUDY, "versions": [ver], "documentedBy": [
        {"versions": [{"contents": [{"sectionNumber": "6.1", "contentItemId": "N1"}]}]}]}}


def write_kit(path, books=None):
    with ZipFile(path, "w") as z:
        for v in ("1.0", "2.0"):
            z.writestr(f"{PREFIX}{STUDY}_USDM_v4_Protocol_V{v}.json", json.dumps(protocol(v)))
        for kind, raw in (books or library()).items():
            z.writestr(f"Library/Library/Library_{kind}.xlsx", raw)
        z.writestr("Library/Organiser Only.xlsx", b"MUST NOT READ")


class StudyDrafts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(cls.kit)

    def setUp(self):
        self.client = TestClient(create_app(catalog=StudyCatalog(self.kit)))

    def draft(self, version="1.0"):
        r = self.client.get("/api/study-draft", params={"study": STUDY, "version": version})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def item(self, key, version="1.0"):
        return next(i for i in self.draft(version)["items"] if i["key"] == key)

    def decide(self, *entries, version="1.0", reviewer="Rae", reason=""):
        items = []
        for key, extra in entries:
            i = self.item(key, version)
            items.append({"key": key, "action": "approve", "dep_hash": i["dep_hash"], **extra})
        return self.client.post("/api/study-draft/decisions", params={"study": STUDY, "version": version},
                                json={"reviewer": reviewer, "reason": reason, "items": items})

    def ok(self, *a, **k):
        r = self.decide(*a, **k)
        self.assertEqual(r.status_code, 200, r.text)

    def book(self, scope, version="1.0"):
        r = self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": version, "scope": scope})
        self.assertEqual(r.status_code, 200, r.text)
        return load_workbook(BytesIO(r.content))

    @staticmethod
    def rows(table):
        return [dict(zip(table["columns"], r)) for r in table["rows"]]

    def forms(self, version="1.0"):
        return {r["FormOID"]: r for r in self.rows(self.draft(version)["tables"]["Forms"])}

    def approve_all(self, version="1.0"):
        for i in self.draft(version)["items"]:
            if i["state"] in ("suggested", "stale"):
                extra = {"new_log": "no"} if "NEW" in i["forms"] else {} if i["forms"] else {"forms": ["QCM"]}
                self.ok((i["key"], extra), version=version, reason="Synthetic choice")

    # 1. the matcher feeds the draft
    def test_every_activity_has_a_suggestion_state_and_evidence_but_no_approval(self):
        d = self.draft()
        self.assertEqual([i["key"] for i in d["items"]], [f"ACT-0{n}" for n in range(1, 8)])
        self.assertEqual({i["state"] for i in d["items"]}, {"suggested"})
        self.assertFalse(d["clinical_signoff"])
        for i in d["items"]:
            self.assertTrue(i["evidence"] and all(e["text"] and e["source"] for e in i["evidence"]))
            self.assertTrue(i["score_basis"])

    def test_classification_and_score_follow_the_evidence(self):
        got = {k: (i["forms"], i["classification"], i["match_score"]) for k in ("ACT-01", "ACT-02", "ACT-03", "ACT-04", "ACT-07")
               for i in [self.item(k)]}
        self.assertEqual(got["ACT-01"], (["QGRIP"], "Reused", 1.0))
        self.assertEqual(got["ACT-02"][:2], (["NEW"], "New"))
        self.assertLess(got["ACT-02"][2], 0.6)
        self.assertEqual(got["ACT-03"][0], ["QAE"])
        self.assertEqual(got["ACT-04"], (["QSURG"], "Reused", None))      # type only: no score is claimed
        self.assertEqual(got["ACT-07"], (["NEW"], "New", None))           # the protocol asks for its own form

    def test_an_activity_without_evidence_stays_empty(self):
        i = self.item("ACT-06")
        self.assertEqual((i["forms"], i["classification"]), ([], None))

    def test_synthetic_examples_say_why_there_is_no_draft(self):
        r = self.client.get("/api/study-draft", params={"study": "lantern", "version": "1"}).json()
        self.assertFalse(r["available"])
        self.assertIn("library", r["reason"])
        self.assertEqual(self.client.get("/api/study-draft", params={"study": "nope", "version": "1"}).status_code, 404)

    def test_rules_refuse_a_missing_or_ambiguous_form(self):
        forms = {o: {"name": n, "domain": d} for o, n, d, *_ in FORMS}
        bind_rules(load_rules(), forms)
        for bad in ({k: v for k, v in forms.items() if k != "QCYC"}, {**forms, "Q2": forms["QCYC"]}):
            with self.assertRaises(DraftUnavailable):
                bind_rules(load_rules(), bad)

    # 2. approval fills the outputs
    def test_approving_one_form_fills_every_linked_output(self):
        self.ok(("ACT-01", {}))
        r = self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": "1.0", "scope": "reviewed"})
        self.assertEqual(r.status_code, 409)                              # others are still open
        from protocol2proof.study_drafts import DraftDesk
        store = MappingStore()
        desk = DraftDesk(StudyCatalog(self.kit), store)
        i = next(x for x in desk.items(STUDY, "1.0")[1] if x["key"] == "ACT-01")
        store.add(STUDY, "1.0", [dict(key="ACT-01", action="approve", forms=["QGRIP"], new_name="", new_log="", reviewer="Rae",
                                      reason="", bulk=False, dep_hash=i["dep_hash"], parts={**i["parts"], "selected_dependencies":desk.selected_pin(["QGRIP"])})])
        t = {k: rows for k, (_, rows) in desk.view(STUDY, "1.0", reviewed=True)["tables"].items()}
        pick = lambda name, col: [r[col] for r in t[name]]
        self.assertEqual(pick("Forms", "FormOID"), ["QGRIP"])
        self.assertEqual(pick("Fields", "FieldOID"), ["GRIPPERF", "GRIPVAL"])
        self.assertEqual(pick("Codelists", "CodelistID"), ["GRIPNY"])
        self.assertEqual(pick("Form_Templates", "Template"), ["Grip Strength"])
        self.assertEqual(pick("EditChecks", "Check ID"), ["EC-1"])
        self.assertEqual(pick("DMP_Items", "ItemID"), ["MR-1", "KRI-1"])  # not other level, not a missing cross form
        self.assertEqual(pick("ReviewReports", "ReportID"), ["REP-9"])    # joined on ReportID, not ItemID
        self.assertEqual(pick("SDTM_Variables", "Variable"), ["STUDYID", "MKORRES"])
        self.assertEqual(pick("SDTM_Codelists", "CodelistID"), ["CL.GRIP"])

    def test_rejecting_removes_the_rows_and_needs_a_reason(self):
        self.assertIn("QGRIP", self.forms())
        self.assertEqual(self.decide(("ACT-01", {"action": "reject"})).status_code, 400)
        self.ok(("ACT-01", {"action": "reject"}), reason="Not collected")
        self.assertNotIn("QGRIP", self.forms())

    def test_library_columns_keep_their_names_and_order(self):
        cols = self.draft()["tables"]["Fields"]["columns"]
        self.assertEqual(cols[:3], ["FormOID", "FieldOID", "Question Text"])
        self.assertEqual(cols[-3:], ["Classification", "Review State", "Source Activity IDs"])

    def test_log_only_forms_have_no_visit_ticks(self):
        grid = {r["FormOID"]: r for r in self.rows(self.draft()["tables"]["Form_by_Visit"])}
        self.assertEqual((grid["QAE"]["V01"], grid["QAE"]["LOGS"]), (None, "X"))
        self.assertEqual((grid["QGRIP"]["V01"], grid["QGRIP"]["V02"], grid["QGRIP"]["LOGS"]), ("X", "X", None))

    # 3. New forms
    def test_new_form_can_be_approved_and_marks_unknown_values_pending(self):
        self.assertEqual(self.decide(("ACT-02", {})).status_code, 400)    # must say how it is filled in
        self.ok(("ACT-02", {"new_log": "yes", "new_name": "Balance Diary Form"}))
        form = next(r for r in self.forms().values() if r["Source Activity IDs"] == "ACT-02")
        self.assertEqual((form["FormName"], form["LibraryLevel"], form["IsLog"], form["Primary SDTM Domain"], form["Classification"],
                          form["Review State"]), ("Balance Diary Form", "Study", "Yes", "QS", "New", "Approved"))
        fields = [r for r in self.rows(self.draft()["tables"]["Fields"]) if r["FormOID"] == form["FormOID"]]
        self.assertEqual([f["Question Text"] for f in fields], ["Falls since last visit", "Dizzy spells"])
        self.assertEqual({f["CDASH Variable"] for f in fields} | {f["SDTM Target Variable"] for f in fields}, {"PENDING"})
        self.assertEqual({f["Source Activity IDs"] for f in fields}, {"ACT-02"})
        codes = [r["CodedValue"] for r in self.rows(self.draft()["tables"]["Codelists"]) if r["CodelistID"] == fields[0]["Codelist/Unit"]]
        self.assertEqual(codes, ["NONE", "SOME"])

    def test_undecided_log_setting_blocks_the_reviewed_export(self):
        self.approve_all()
        self.book("reviewed")
        self.ok(("ACT-02", {"new_log": "pending"}))
        r = self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": "1.0", "scope": "reviewed"})
        self.assertEqual(r.status_code, 409)

    # decisions
    def test_invalid_decisions_store_nothing(self):
        for entries, kw, code in (([("ACT-01", {})], {"reviewer": " "}, 400), ([("ACT-01", {"dep_hash": "0" * 64})], {}, 409),
                ([("ACT-01", {"forms": ["ZZ"]})], {"reason": "x"}, 400), ([("ACT-01", {"forms": ["QEX"]})], {}, 400),
                ([("ACT-01", {"forms": []})], {}, 400), ([("ACT-01", {"action": "sign"})], {}, 400),
                ([("ACT-01", {}), ("ACT-04", {})], {}, 400), ([("ACT-01", {}), ("ACT-02", {"new_log": "no"})], {}, 400),
                ([("ACT-01", {}), ("ACT-01", {})], {}, 400)):
            with self.subTest(entries=entries):
                self.assertEqual(self.decide(*entries, **kw).status_code, code)
        self.assertEqual({i["state"] for i in self.draft()["items"]}, {"suggested"})

    def test_only_exact_bc_coverage_is_eligible_for_local_batch(self):
        strong = [i["key"] for i in self.draft()["items"] if i["bulk_ok"]]
        self.assertEqual(strong, ["ACT-01"])
        self.assertEqual(self.decide(("ACT-01", {}), ("ACT-03", {})).status_code, 400)
        self.assertEqual({i["state"] for i in self.draft()["items"]}, {"suggested"})
        self.ok(*[(k, {}) for k in strong])
        self.assertEqual({self.item(k)["state"] for k in strong}, {"approved"})

    def test_local_scope_is_explicit_even_if_reviewer_types_an_admin_label(self):
        self.assertEqual(self.draft()["review_authority"], "local_rehearsal")
        got = self.decide(("ACT-01", {}), reviewer="Administrator")
        self.assertEqual(got.status_code, 200)
        self.assertFalse(got.json()["authenticated_reviewer"])
        self.assertFalse(got.json()["clinical_signoff"])
        self.approve_all()
        response = self.client.get("/api/study-draft.xlsx", params={"study": STUDY, "version": "1.0", "scope": "reviewed"})
        self.assertIn("local-rehearsal", response.headers["content-disposition"])
        self.assertIn("not authenticated", self.book("reviewed")["README"]["B4"].value)
        self.assertEqual(self.client.get("/shared/me").status_code, 404)

    def test_cross_origin_decision_is_refused(self):
        r = self.client.post("/api/study-draft/decisions", params={"study": STUDY, "version": "1.0"}, json={"items": []},
                             headers={"Origin": "https://example.org"})
        self.assertEqual(r.status_code, 403)

    def test_log_is_durable_and_append_only(self):
        path = str(Path(self.tmp.name) / "log.sqlite")
        MappingStore(path).add("S", "1", [dict(key="A", action="approve", forms=["F"], new_name="", new_log="", reviewer="r", reason="",
                                               bulk=False, dep_hash="h", parts={})])
        self.assertEqual(MappingStore(path).history("S")[0]["forms"], ["F"])
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        for sql in ("UPDATE mapping_decisions SET reviewer='x'", "DELETE FROM mapping_decisions"):
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute(sql)

    # amendment
    def test_amendment_impacts_are_selective_without_carrying_approval(self):
        self.approve_all()
        rows = self.draft("2.0")["items"]
        self.assertEqual({row["state"] for row in rows}, {"suggested"})
        impact = {row["key"]:row["amendment_changed"] for row in rows if row["amendment_review"]=="inputs_changed"}
        self.assertEqual(impact, {"ACT-01":["schedule"], "ACT-05":["eligibility"]})
        self.assertEqual({row["key"] for row in rows if row["amendment_review"]=="eligible_for_reconfirmation"},
                         {"ACT-02","ACT-03","ACT-04","ACT-06","ACT-07"})
        self.assertEqual({i["state"] for i in self.draft("1.0")["items"]}, {"approved"})

    # export
    def test_draft_and_reviewed_workbooks_state_what_they_are(self):
        draft = self.book("draft")
        self.assertIn("no one has approved", draft["README"]["B4"].value)
        header = [c.value for c in draft["Forms"][1]]
        self.assertEqual({r[header.index("Review State")] for r in draft["Forms"].iter_rows(min_row=2, values_only=True)}, {"Suggested"})
        self.approve_all()
        done = self.book("reviewed")
        self.assertIn("Not clinical", done["README"]["B4"].value)
        self.assertEqual({r[header.index("Review State")] for r in done["Forms"].iter_rows(min_row=2, values_only=True)}, {"Approved"})
        self.assertEqual(done["Decisions"].max_row, 8)
        self.assertEqual(done["README"]["B6"].value, self.book("reviewed")["README"]["B6"].value)


if __name__ == "__main__":
    unittest.main()
