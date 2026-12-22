"""Opening a protocol, version changes and dependants, on the synthetic kit only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from protocol2proof import draft_intake
from protocol2proof.api import create_app
from protocol2proof.draft_changes import compare, excerpt
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, protocol, write_kit

HEAD = {"Content-Type": "application/json"}


class DraftChanges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.kit = Path(cls.tmp.name) / "kit.zip"
        write_kit(cls.kit)

    def setUp(self):
        self.client = TestClient(create_app(catalog=StudyCatalog(self.kit)))

    def get(self, path, version="2.0", study=STUDY, status=200, **extra):
        r = self.client.get("/api/study-draft" + path, params={"study": study, "version": version, **extra})
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def open(self, doc, **headers):
        return self.client.post("/api/study-draft/protocol", content=doc if isinstance(doc, bytes) else json.dumps(doc), headers={**HEAD, **headers})

    # version changes
    def test_changes_say_what_moved_and_ignore_renumbering(self):
        got = self.get("/changes", since="1.0")
        rows = {(c["area"], c["what"]): c for c in got["protocol"]}
        self.assertEqual(set(rows), {("Activities", "Grip strength"), ("Eligibility", "IN-1")})
        self.assertEqual((rows["Activities", "Grip strength"]["before"], rows["Activities", "Grip strength"]["after"]), ("Week 4", ""))
        self.assertEqual((rows["Eligibility", "IN-1"]["before"], rows["Eligibility", "IN-1"]["after"]), ("Aged 18 or over", "Aged 21 or over"))
        self.assertEqual({i["key"]: i["changed"] for i in got["review_again"]},
                         {"ACT-01": ["schedule"], "ACT-05": ["eligibility"], "DESIGN:SDTM": ["eligibility"], "QUALITY:ENDPOINTS": ["endpoints"]})
        outputs = {o["output"]: (o["added"], o["changed"], o["removed"]) for o in got["outputs"]}
        # New field IDs bind source concept identities; a renumbering without an authoritative alias is not hidden.
        self.assertEqual(outputs, {"Fields":(4,0,4),"Codelists":(4,0,4),"Occurrences":(0,0,1),
                                   "DMP_Items":(0,0,1),"ReviewReports":(0,0,1),"Form_by_Visit":(0,1,0),"SDTM_TI":(0,1,0)})
        self.assertTrue(all(o["team"] for o in got["outputs"]))

    def test_a_version_compared_with_itself_has_no_changes(self):
        got = self.get("/changes", version="1.0", since="1.0")
        self.assertEqual((got["protocol"], got["outputs"], got["review_again"]), ([], [], []))

    def test_reordering_is_unchanged_but_new_ids_and_rewording_are_changes(self):
        old = [("Visits", "E1", "Baseline", {"day": "1"}), ("Visits", "E2", "Week 4", {"day": "29"})]
        self.assertEqual(compare(old, list(reversed(old))), [])
        self.assertEqual(len(compare(old, [("Visits", "E9", "Week 4", {"day": "29"}), ("Visits", "E8", "Baseline", {"day": "1"})])), 4)
        change, = compare(old, [old[0], ("Visits", "E2", "Month 1", {"day": "29"})])
        self.assertEqual((change["aspect"], change["before"], change["after"]), ("wording", "Week 4", "Month 1"))
        added, removed = compare(old[:1], [("Visits", "E7", "Week 9", {"day": "64"})])
        self.assertEqual((added["change"], added["what"], removed["change"], removed["what"]), ("added", "Week 9", "removed", "Baseline"))

    def test_an_excerpt_shows_only_the_difference(self):
        text = " ".join(f"w{n}" for n in range(40))
        self.assertEqual(excerpt(text, text.replace("w20", "changed"), words=1), ("… w19 w20 w21 …", "… w19 changed w21 …"))

    # dependants
    def test_an_endpoint_leads_to_its_forms_outputs_and_teams(self):
        kinds = [s["kind"] for s in self.get("/impact", version="1.0")["subjects"]]
        self.assertEqual((kinds.count("endpoint"), kinds.count("visit"), kinds.count("activity")), (2, 2, 9))
        got = {o["output"]: o for o in self.get("/impact", version="1.0", kind="endpoint", id="EP-1")["outputs"]}
        self.assertEqual((got["Forms"]["rows"], got["Endpoints"]["rows"], got["EditChecks"]["rows"]), (2, 1, 2))
        self.assertNotIn("SDTM_TV", got)
        self.assertTrue(all(o["team"] for o in got.values()))

    def test_a_visit_leads_to_its_check_trial_visit_and_vendor_visit(self):
        got = {o["output"]: o["rows"] for o in self.get("/impact", version="1.0", kind="visit", id="ENC-01")["outputs"]}
        self.assertEqual({k: got.get(k) for k in ("Visits", "EditChecks", "TestCases", "SDTM_TV", "DTA_Visit_Map")},
                         {"Visits": 1, "EditChecks": 1, "TestCases": 6, "SDTM_TV": 1, "DTA_Visit_Map": 1})
        self.assertNotIn("Fields", got)                          # a form's fields do not depend on one visit
        self.get("/impact", version="1.0", kind="visit", id="ENC-99", status=404)
        self.get("/impact", version="1.0", kind="other", id="ENC-01", status=404)

    # opening a file
    def test_an_opened_protocol_is_drafted_listed_and_comparable(self):
        doc = protocol("2.0")
        doc["study"]["versions"][0]["versionIdentifier"] = "3.0"
        self.assertEqual(self.open(doc).json(), {"study": STUDY, "version": "3.0", "added": True})
        self.assertFalse(self.open(doc).json()["added"])
        study = next(s for s in self.client.get("/api/studies").json()["studies"] if s["id"] == STUDY)
        self.assertEqual((study["versions"], study["source"]), (["1.0", "2.0", "3.0"], "private_participant_kit"))
        self.assertEqual(self.get("/changes", version="3.0", since="2.0")["protocol"], [])
        self.assertTrue(self.get("", version="3.0")["available"])
        self.assertEqual(self.client.get("/api/study", params={"study": STUDY, "version": "3.0"}).status_code, 200)

    def test_a_new_study_is_marked_as_opened_this_session(self):
        doc = json.loads(json.dumps(protocol()).replace(STUDY, "NEW-1"))
        self.assertEqual(self.open(doc).status_code, 200)
        self.assertEqual([s["source"] for s in self.client.get("/api/studies").json()["studies"] if s["id"] == "NEW-1"], ["opened_this_session"])
        again = TestClient(create_app(catalog=StudyCatalog(self.kit)))
        self.assertNotIn("NEW-1", [s["id"] for s in again.get("/api/studies").json()["studies"]])

    def test_files_that_cannot_be_used_are_refused_with_a_reason_and_not_listed(self):
        before = self.client.get("/api/studies").json()
        dangling, odd = protocol(), protocol()
        dangling["study"]["versions"][0]["versionIdentifier"] = odd["study"]["versions"][0]["versionIdentifier"] = "4.0"
        dangling["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"][0]["instances"][0]["activityIds"].append("ACT-404")
        del odd["study"]["versions"][0]["studyDesigns"][0]["activities"][0]["name"]
        name = json.loads(json.dumps(protocol()).replace(STUDY, "../x"))
        for doc, words in ((b"nope", "valid JSON"), (b'{"a": NaN}', "valid JSON"), (b"[" * 200000, "valid JSON"), ({}, "USDM v4"), (b"[]", "USDM v4"),
                           (protocol(), "already open"), (dangling, "ACT-404"), (odd, ""), (name, "study identifier")):
            r = self.open(doc)
            self.assertEqual(r.status_code, 400, r.text[:200])
            self.assertIn(words, r.json()["detail"])
        self.assertEqual(self.client.get("/api/studies").json(), before)

    def test_a_refused_file_can_be_corrected_and_opened(self):
        doc = protocol()
        doc["study"]["versions"][0]["versionIdentifier"] = "5.0"
        activity = doc["study"]["versions"][0]["studyDesigns"][0]["activities"][0]
        name = activity.pop("name")
        self.assertEqual(self.open(doc).status_code, 400)
        activity["name"] = name
        self.assertEqual(self.open(doc).status_code, 200, "the failed attempt must not be cached")
        self.assertEqual(self.get("", version="5.0")["items"][0]["activity"], name)

    def test_limits_origin_and_missing_library(self):
        with patch.object(draft_intake, "MAX_OPEN", 0):
            doc = json.loads(json.dumps(protocol()).replace(STUDY, "NEW-2"))
            self.assertIn("already open", self.open(doc).json()["detail"])
        with patch("protocol2proof.study_drafts.MAX_BYTES", 10):
            self.assertEqual(self.open(protocol()).status_code, 413)
        self.assertEqual(self.open(protocol(), Origin="http://elsewhere.example").status_code, 403)
        bare = TestClient(create_app(catalog=StudyCatalog()))
        r = bare.post("/api/study-draft/protocol", content=b"{}", headers=HEAD)
        self.assertEqual(r.status_code, 400)
        self.assertIn("participant library", r.json()["detail"])


if __name__ == "__main__":
    unittest.main()
