"""Independent integration acceptance: synthetic operator input is not authorization."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, write_kit


class ReviewedExport(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        kit=Path(folder.name)/"synthetic.zip";write_kit(kit)
        self.c=TestClient(create_app(catalog=StudyCatalog(kit)));self.addCleanup(self.c.close)

    def request(self, path="", *, version="1.0", body=None, **params):
        options={"params":{"study":STUDY,"version":version,**params}}
        if body is None: return self.c.get("/api/study-draft"+path,**options)
        return self.c.post("/api/study-draft"+path,json=body,**options)

    def ok(self,r):
        self.assertEqual(r.status_code,200,r.text[:200] if r.status_code!=200 else "")
        return r

    def read(self,path="",**kw):
        return self.ok(self.request(path,**kw)).json()

    def supply(self,row,**payload):
        self.ok(self.request("/values",body={"revision":self.read("/values")["revision"],"reviewer":"Synthetic local operator","reason":"Fixture-only test",
              "values":[{"key":row["key"],"basis":row["basis"],**payload}]}))

    def test_dataset_json_requires_current_design_approval(self):
        path="/trial-design.zip"
        for params in ({},{"scope":"reviewed"}):
            self.assertEqual(self.request(path,**params).status_code,409)
        candidate=self.ok(self.request(path,scope="draft"))
        self.assertRegex(candidate.headers["content-disposition"].lower(),"candidate|draft")
        design=next(x for x in self.read()["items"] if x["key"]=="DESIGN:SDTM")
        self.ok(self.request("/decisions",body={"reviewer":"Synthetic local operator","reason":"Synthetic only",
                  "items":[{"key":design["key"],"dep_hash":design["dep_hash"],"action":"approve"}]}))
        reviewed=self.ok(self.request(path,scope="reviewed"))
        with ZipFile(BytesIO(reviewed.content)) as archive:
            self.assertGreater(json.loads(archive.read("tv.json"))["records"],0)
        self.assertFalse(self.read()["authenticated_reviewer"])
        self.assertFalse(self.read()["clinical_signoff"])
        self.assertEqual(self.request(path,version="2.0",scope="reviewed").status_code,409)

    def test_value_input_is_neither_mapping_decision_nor_cross_version_evidence(self):
        key="DTA|T-LAB|Vendor name"
        def gap(v): return next(x for x in self.read("/values",version=v)["values"] if x["key"]==key)
        self.supply(gap("1.0"), value="Synthetic Laboratory")
        self.assertNotEqual(gap("2.0").get("value"),"Synthetic Laboratory")
        self.assertNotEqual(gap("2.0")["state"],"filled")
        for v in ("1.0","2.0"):
            self.assertFalse(any(x["state"]=="approved" for x in self.read(version=v)["items"]))
            self.assertEqual(self.request(".xlsx",version=v,scope="reviewed").status_code,409)

    def test_manual_fields_do_not_approve_new_form(self):
        form=self.read("/values")["forms"][0]
        self.supply(form,fields=[["Synthetic manual item","text",[]]])
        response=self.read()
        self.assertFalse(any(x["state"]=="approved" for x in response["items"]))
        self.assertEqual(response["review_authority"], "local_rehearsal")
        self.assertEqual(self.request(".xlsx",scope="reviewed").status_code,409)

    def test_acknowledgement_pins_latest_values_without_authorizing_any_form(self):
        key="DTA|T-LAB|Vendor name"
        def snapshot(): return self.read("/values")
        def gap(s): return next(r for r in s["values"] if r["key"]==key)
        def ack(t,version="1.0"):
            return self.request("/values/review",version=version,body={"token":t,"reviewer":"Synthetic operator",
                                  "reason":"Synthetic supplied value read back against source"})
        self.supply(gap(snapshot()),value="Example provider A")
        one=snapshot()["review_token"]
        self.supply(gap(snapshot()),value="Example provider B")
        two=snapshot()["review_token"]
        self.assertNotEqual(one,two)
        self.assertIn(ack(one).status_code,(400,409))
        self.assertIn(ack(two,"2.0").status_code,(400,409))
        self.ok(ack(two))
        self.assertFalse(any(x["state"]=="approved" for x in self.read()["items"]))
        self.assertEqual(self.request(".xlsx",scope="reviewed").status_code,409)
        self.supply(gap(snapshot()),value="Example provider C")
        self.assertNotEqual(snapshot()["review_token"], two)
        self.assertIn(ack(two).status_code,(400,409))
