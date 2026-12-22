import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog

class VersionSources(unittest.TestCase):
    def test_mixed_demo_amendments_and_new_upload(self):
        c=StudyCatalog()
        c.launch_mode="synthetic_demo"
        c._members={("DEMO","1"):(None,None),("DEMO","2"):(None,None)}
        c.register("DEMO","3",{}, "unused");c.register("OTHER","9",{},"unused")
        rows={s["id"]:s for s in TestClient(create_app(catalog=c)).get("/api/studies").json()["studies"]}
        self.assertEqual(rows["DEMO"]["version_sources"],{"1":"synthetic_demo","2":"synthetic_demo","3":"opened_this_session"})
        self.assertEqual(rows["OTHER"]["version_sources"],{"9":"opened_this_session"})
        self.assertEqual(rows["lantern"]["version_sources"]["1"],"synthetic")
