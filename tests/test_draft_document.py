"""Word and PDF protocols, on synthetic documents only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient

from protocol2proof import draft_document
from protocol2proof.api import create_app
from protocol2proof.draft_document import DocumentRefused, read_document, timing
from protocol2proof.draft_intake import read_protocol
from protocol2proof.service import StudyCatalog
import protocol_documents as made
from protocol_documents import STUDY, content
from test_study_drafts import write_kit

WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def swap(table, old, new):
    return [[new if c == old else c for c in row] for row in table]


def part(name):
    """One named table of the standard document."""
    first = {"soa": "Activity", "visits": "USDM Encounter ID", "activities": "USDM Activity ID", "schema": "Arm", "design": "Characteristic"}[name]
    return next(b[1] for b in content() if b[0] == "t" and b[1][0][0] == first)


class ReadDocument(unittest.TestCase):
    def setUp(self):
        self.document, self.report = read_document(made.word(content()))
        self.version = self.document["study"]["versions"][0]
        self.design = self.version["studyDesigns"][0]

    def test_the_schedule_keeps_every_mark_and_group(self):
        at = {i["encounterId"]: i["activityIds"] for i in self.design["scheduleTimelines"][0]["instances"]}
        self.assertEqual(at, {"ENC-01": ["ACT-01", "ACT-03", "ACT-04"], "ENC-02": ["ACT-01", "ACT-02", "ACT-04"],
                              "ENC-03": ["ACT-01", "ACT-02", "ACT-03", "ACT-04"], "ENC-04": ["ACT-01", "ACT-04"]})
        facts = {a["id"]: {e["url"].rsplit("/", 1)[1]: e["valueString"] for e in a["extensionAttributes"]} for a in self.design["activities"]}
        self.assertEqual(facts["ACT-03"], {"category": "Safety – central laboratory", "dataSource": "Central laboratory (external)", "m11Section": "8.4"})
        self.assertEqual(facts["ACT-01"], {"category": "Efficacy", "m11Section": "8.1"}, "a route the document does not state stays open")
        self.assertEqual(facts["ACT-05"], {}, "an activity outside the schedule is kept without a visit")

    def test_concept_names_with_commas_come_from_the_laboratory_table(self):
        names = {c["id"]: c["name"] for c in self.version["biomedicalConcepts"]}
        self.assertEqual([names[i] for i in self.design["activities"][2]["biomedicalConceptIds"]], ["Zinc", "Iron, total"])

    def test_notes_criteria_objectives_and_design(self):
        self.assertEqual([(c["appliesToIds"], c["text"]) for c in self.version["conditions"]],
                         [(["ACT-02"], "Only for people who agree to it (a signed form is needed)."), (["ACT-03"], "Taken before breakfast.")])
        self.assertEqual([i["text"] for i in self.version["eligibilityCriterionItems"]], ["Aged 18 or over.", "Able to hold a pen.", "Broken wrist."])
        self.assertEqual([(o["id"], o["text"], o["level"]["decode"], [e["level"]["decode"] for e in o["endpoints"]]) for o in self.design["objectives"]],
                         [("OBJ-01", "To improve grip.", "Primary Objective", ["Primary Endpoint"]), ("OBJ-02", "To count falls.", "Secondary Objective", ["Secondary Endpoint"])])
        people = self.design["population"]
        self.assertEqual((people["plannedEnrollmentNumber"]["value"], people["includesHealthySubjects"]), (1200, True))
        self.assertEqual([(people["plannedAge"][k]["value"], people["plannedAge"][k]["unit"]["standardCode"]["decode"]) for k in ("minValue", "maxValue")], [(6, "Month"), (70, "Year")])
        self.assertEqual([e["name"] for e in self.design["elements"]], ["Screening", "Exercise", "Usual care"])

    def test_the_report_lists_what_the_document_does_not_say(self):
        text = " ".join(self.report["open"])
        for words in ("no planned day (Within 7 days of leaving)", "2 endpoints to activities or visits", "4 activities do not say", "2 concepts are named without"):
            self.assertIn(words, text)
        read_protocol(json.dumps(self.document).encode())             # passes the checks a supplied JSON file gets

    def test_a_pdf_reads_the_same_as_the_word_file(self):
        raw = made.pdf(content())
        self.assertGreater(raw.count(b"/Type /Page "), 4, "the tables must run over several pages")
        design = lambda d: json.dumps(d["study"]["versions"][0]["studyDesigns"], ensure_ascii=False).replace("–", "-")
        document, report = read_document(raw)
        self.assertEqual(design(document), design(self.document))
        self.assertEqual((report["source"], report["read"]), ("PDF", self.report["read"]))

    def test_timing_wording(self):
        for text, want in {"Day 29 ± 3 days": (29, 3, 3), "Day -14 to Day -1": (-14, 0, 13), "Day -2 to Day 2": (-2, 0, 3), "Day 1": (1, None, None),
                           "Day 57 ± 1 week": (57, 7, 7), "Day 57 (-3/+5 days)": (57, 3, 5), "Day 5 (90 h ± 3 h after the first meal)": (5, None, None),
                           "Second birthday ± 10 days (nominal Day 90)": (90, 10, 10), "Any time between Day 2 and Day 20": (None, None, None),
                           "Within 9 days of leaving": (None, None, None), "Every 5 months (± 9 days)": (None, None, None)}.items():
            with self.subTest(text):
                self.assertEqual(timing(text), want)

    def test_documents_that_disagree_with_themselves_are_refused(self):
        soa = part("soa")
        cases = {
            "disagree at Visit 3": dict(visits=swap(part("visits"), "Day 29 ± 3 days", "Day 30 ± 3 days")),
            "which the activity table": dict(activities=[r for r in part("activities") if r[0] != "ACT-02"]),
            "more than a mark": dict(soa=[r if r[0] != "Grip strength" else ["Grip strength", "X", "pre-dose", "X", "X", "8.1"] for r in soa]),
            "states 3 arms": dict(design=[r if r[0] != "Number of Arms" else ["Number of Arms", "3"] for r in part("design")]),
            "which the trial schema": dict(soa=swap(soa, "Treatment", "Extension")),
            "more than once": dict(soa=[*soa, soa[4]]),
            "used twice": dict(activities=swap(part("activities"), "ACT-02", "ACT-01")),
            "No schedule of activities": dict(soa=[["Task", "V1"], ["Walk", "X"]]),
        }
        for words, change in cases.items():
            with self.subTest(words), self.assertRaisesRegex(DocumentRefused, words):
                read_document(made.word(content(**change)))

    def test_missing_identifiers_are_numbered_in_word_and_refused_in_pdf(self):
        blocks = [b for b in content() if b[0] != "t" or not b[1][0][0].startswith("USDM")]
        document, report = read_document(made.word(blocks))
        design = document["study"]["versions"][0]["studyDesigns"][0]
        self.assertEqual(([e["id"] for e in design["encounters"]], design["activities"][1]["name"]), (["ENC-01", "ENC-02", "ENC-03", "ENC-04"], "Balance diary"))
        self.assertIn("numbered in schedule order", " ".join(report["open"]))
        with self.assertRaisesRegex(DocumentRefused, "Section 12.4"):
            read_document(made.pdf(blocks))

    def test_unsafe_or_unreadable_files(self):
        def edited(change):
            out = BytesIO()
            with ZipFile(BytesIO(made.word(content()))) as old, ZipFile(out, "w") as new:
                for n in old.namelist():
                    new.writestr(n, change(old.read(n)) if n == "word/document.xml" else old.read(n))
            return out.getvalue()
        macro = BytesIO(made.word(content()))
        with ZipFile(macro, "a") as z:
            z.writestr("word/vbaProject.bin", b"x")
        for words, raw in {"tracked changes": edited(lambda x: x.replace(b"<w:body>", b'<w:body><w:ins w:id="1" w:author="a"/>')),
                           "not a readable Word": edited(lambda x: b"<!DOCTYPE a>" + x), "without macros": macro.getvalue(),
                           "PDF cannot be read": b"%PDF-1.4 nothing here", "Word document": b"plain text"}.items():
            with self.subTest(words), self.assertRaisesRegex(DocumentRefused, words):
                read_document(raw)
        with patch.object(draft_document, "MAX_CELLS", 5), self.assertRaisesRegex(DocumentRefused, "too many table cells"):
            read_document(made.word(content()))


class OpenDocument(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(cls.kit)

    def setUp(self):
        self.client = TestClient(create_app(catalog=StudyCatalog(self.kit)))

    def send(self, raw, kind=WORD):
        return self.client.post("/api/study-draft/protocol", content=raw, headers={"content-type": kind})

    def draft(self):
        r = self.client.get("/api/study-draft", params={"study": STUDY, "version": "1.0"}).json()
        return r, {i["key"]: i for i in r["items"]}

    def test_a_word_protocol_is_drafted_and_must_be_confirmed(self):
        raw = made.word(content())
        r = self.send(raw)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["study"], r.json()["added"], r.json()["report"]["read"]["visits"]), (STUDY, True, 4))
        self.assertFalse(self.send(raw).json()["added"])
        draft, items = self.draft()
        source = items["SOURCE:DOCUMENT"]
        self.assertEqual((source["activity"], source["bulk_ok"]), ("Protocol read from Word", False))
        self.assertIn("Not in the document: 4 activities do not say", " ".join(e["text"] for e in source["evidence"]))
        blocks = lambda: [o for o in self.draft()[0]["open"] if o["Item"] == "SOURCE:DOCUMENT" and o["Blocks reviewed export"] == "Yes"]
        self.assertTrue(blocks())
        for action, left in (("reject", True), ("approve", False)):
            item = self.draft()[1]["SOURCE:DOCUMENT"]
            sent = self.client.post("/api/study-draft/decisions", params={"study": STUDY, "version": "1.0"}, json={
                "reviewer": "A person", "reason": "Compared with the file", "items": [{"key": item["key"], "action": action, "dep_hash": item["dep_hash"]}]})
            self.assertEqual(sent.status_code, 200, sent.text)
            self.assertEqual(bool(blocks()), left, action)

    def test_a_concept_without_fields_is_not_called_new(self):
        self.send(made.word(content()))
        _, items = self.draft()
        self.assertEqual((items["ACT-01"]["tier"], items["ACT-01"]["forms"]), ("NAME", ["QGRIP"]))
        self.assertEqual((items["ACT-02"]["tier"], items["ACT-02"]["forms"], items["ACT-02"]["classification"]), ("PENDING", [], None))
        self.assertEqual((items["ACT-03"]["forms"], items["ACT-03"]["match_score"], items["ACT-03"]["bulk_ok"]), (["QSAMP"], None, False))
        self.assertIn("TRANSFER:T-LAB", items)

    def test_refusals_are_plain_and_other_types_are_not_accepted(self):
        r = self.send(made.word(content(soa=[["Task", "V1"], ["Walk", "X"]])))
        self.assertEqual((r.status_code, "No schedule of activities" in r.json()["detail"]), (400, True))
        self.assertEqual(self.send(made.word(content()), "text/plain").status_code, 415)
        self.assertEqual(self.send(b"%PDF-1.4 nothing", "application/pdf").status_code, 400)


if __name__ == "__main__":
    unittest.main()
