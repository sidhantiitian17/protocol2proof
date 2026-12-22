import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from protocol2proof.draft_intake import open_protocol, IntakeRefused, _dangling
from protocol2proof.service import StudyCatalog
from test_study_drafts import protocol,write_kit,library


class Intake(unittest.TestCase):
    def test_failed_validation_is_never_public(self):
        with TemporaryDirectory() as d:
            kit=Path(d)/"kit.zip";write_kit(kit,library())
            c=StudyCatalog(kit); doc=protocol("9.0"); raw=json.dumps(doc).encode()
            def check(staged,s,v):
                self.assertIsNot(staged,c)
                self.assertNotIn((s,v),c._members)
                self.assertIn((s,v),staged._members)
                raise ValueError("no draft")
            with self.assertRaises(IntakeRefused):open_protocol(c,raw,check)
            self.assertFalse(c.uploads)
            self.assertTrue(open_protocol(c,raw,lambda *args: None)["added"])
            self.assertFalse(open_protocol(c,raw,lambda *args:self.fail())["added"])
            with self.assertRaises(IntakeRefused):open_protocol(c,raw+b" ",lambda *args:self.fail())

    def test_reference_type(self):
        design={"activities":[{"id":"A"}],"encounters":[{"id":"V"}],"scheduleTimelines":[{"instances":[{"activityIds":["V"],"encounterId":"A"}]}]}
        self.assertEqual(_dangling({"study":{"versions":[{"studyDesigns":[design]}]}}),["A","V"])

    def test_http_validation(self):
        from fastapi.testclient import TestClient
        from protocol2proof.api import create_app
        with TemporaryDirectory() as d:
            kit=Path(d)/"kit.zip";write_kit(kit,library())
            c=StudyCatalog(kit);client=TestClient(create_app(catalog=c))
            raw=json.dumps(protocol("9.0")).encode()
            for prefix in (b'"unknown":1,"unknown":2,',b'"unknown":1e999,'):
                self.assertEqual(client.post("/api/study-draft/protocol",content=b"{"+prefix+raw[1:],headers={"content-type":"application/json"}).status_code,400)
                self.assertFalse(c.uploads)
            r=client.post("/api/study-draft/protocol",content=raw,headers={"content-type":"application/json"})
            self.assertEqual(r.status_code,200,r.text)

    def test_version_design_and_typed_concept_gate(self):
        from protocol2proof.draft_intake import read_protocol
        for fault in ["schemaVersion","usdmVersion","multi","concept"]:
            doc=protocol("9.0");v=doc["study"]["versions"][0]
            if fault=="multi":v["studyDesigns"].append(dict(v["studyDesigns"][0],id="D2"))
            elif fault=="concept":v["studyDesigns"][0]["activities"][0]["biomedicalConceptIds"]=["ENC-01"]
            else:doc[fault]="3.0.0"
            with self.subTest(fault=fault), self.assertRaises(IntakeRefused):
                read_protocol(json.dumps(doc).encode())
        for extra in [{},{"usdmVersion":"4.0.0"}]:
            self.assertEqual(read_protocol(json.dumps(dict(protocol("9.0"),**extra)).encode())[2],"9.0")
