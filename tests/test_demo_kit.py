"""The invented demo opens, drafts and can be reviewed to the end without any supplied material."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from protocol2proof import demo_kit
from protocol2proof.__main__ import main
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog


class DemoKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.client = TestClient(create_app(catalog=StudyCatalog(demo_kit.write(Path(cls.tmp.name) / "kit.zip"))))

    def draft(self, version="1.0", study=demo_kit.STUDY):
        r = self.client.get("/api/study-draft", params={"study": study, "version": version})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_every_activity_gets_a_form_and_nothing_needs_fixing(self):
        for study, version in ((demo_kit.STUDY, "1.0"), (demo_kit.STUDY, "2.0"), (demo_kit.OTHER, "1.0")):
            d = self.draft(version, study)
            self.assertTrue(d["available"])
            self.assertEqual([i["activity"] for i in d["items"] if not i.get("kind") and not i["forms"]], [])
            self.assertEqual([q for q in d["quality"] if q["Result"] == "Fix"], [])
            self.assertEqual(self.client.get("/api/study", params={"study": study, "version": version}).status_code, 200)

    def test_it_shows_new_forms_vendor_gaps_an_amendment_and_a_library_candidate(self):
        d = self.draft()
        rows = lambda t: [dict(zip(d["tables"][t]["columns"], r)) for r in d["tables"][t]["rows"]]
        self.assertEqual({r["Classification"] for r in rows("DTA_Concepts") if r["DTAID"] == "V-LAB"}, {"Reused", "Reused with modification", "New"})
        self.assertEqual([(r["FormName"], r["Library Candidate"]) for r in rows("Forms") if r["Classification"] == "New"], [("Daily fatigue scale", "Yes")])
        r = self.client.get("/api/study-draft/changes", params={"study": demo_kit.STUDY, "version": "2.0", "since": "1.0"}).json()
        self.assertEqual({c["change"] for c in r["protocol"]}, {"added", "modified", "unchanged"})

    def test_it_can_be_reviewed_to_the_end(self):
        where = {"study": demo_kit.STUDY, "version": "1.0"}
        for i in self.draft()["items"]:
            entry = {"key": i["key"], "action": "approve", "dep_hash": i["dep_hash"], **({"new_log": "no"} if "NEW" in i["forms"] else {})}
            r = self.client.post("/api/study-draft/decisions", params=where, json={"reviewer": "Demo", "reason": "", "items": [entry]})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get("/api/study-draft.xlsx", params={**where, "scope": "reviewed"}).status_code, 200)

    def test_every_role_works_with_real_outputs_and_items(self):
        d = self.draft()
        self.assertEqual(len(d["personas"]), 6)
        for p in d["personas"]:
            self.assertLessEqual(set(p["outputs"]), set(d["tables"]))
            self.assertLessEqual(set(p["items"]), {"forms", "new_forms", "transfer", "checks", "design", "quality"})

    def test_pages_are_served_and_a_missing_kit_is_refused(self):
        page = self.client.get("/").text
        self.assertIn("Study build", page)
        self.assertIn("Protocol index", self.client.get("/evidence").text)
        for asset in re.findall(r'(?:href|src)="\./([\w.-]+)"', page):
            self.assertEqual(self.client.get("/" + asset).status_code, 200, asset)
        with self.assertRaises(SystemExit):
            main(["--kit", "/no/such/kit.zip"])


if __name__ == "__main__":
    unittest.main()
