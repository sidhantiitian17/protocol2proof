from io import BytesIO
import json
from unittest import TestCase,mock
from zipfile import ZipFile
from fastapi import FastAPI
from fastapi.testclient import TestClient

class SponsorDeliveryAPI(TestCase):
    @classmethod
    def setUpClass(cls):
        from protocol2proof.delivery_download import router
        app=FastAPI();app.include_router(router());cls.client=TestClient(app)
    def test_download_two_real_generated_drafts_and_no_network(self):
        with mock.patch("socket.socket.connect",side_effect=AssertionError("unexpected network")),mock.patch.dict("os.environ",{"P2P_LOCAL_KIT":"/must-not-open","P2P_REVIEW_DB":"/must-not-open","P2P_TEST_XSD_ROOT":"/must-not-open"}):
            for kind,member in [("sponsor","sponsor-draft.xlsx"),("define","define-draft.xml")]:
                with self.subTest(kind=kind):
                    r=self.client.get("/api/demo/sponsor-delivery/"+kind)
                    self.assertEqual(200,r.status_code);self.assertIn("synthetic",r.headers["Content-Disposition"])
                    self.assertEqual("no-store",r.headers["Cache-Control"])
                    with ZipFile(BytesIO(r.content)) as z:
                        v=json.loads(z.read("validation.json"));self.assertGreater(len(z.read(member)),0)
                        self.assertFalse(v["clinical_signoff"]);self.assertTrue(v["synthetic_demonstration"])
                        self.assertEqual("simulated",v["review_provenance"])
                        if kind=="define":self.assertEqual("NOT_RUN",v["official_xsd"])
    def test_refuses_ambiguous_selected_study_and_unknown_kind(self):
        for args in ["?study=real","?build_id=other","?path=/tmp/x"]:
            self.assertEqual(400,self.client.get("/api/demo/sponsor-delivery/define"+args).status_code)
        self.assertEqual(404,self.client.get("/api/demo/sponsor-delivery/everything").status_code)
        self.assertEqual(405,self.client.post("/api/demo/sponsor-delivery/sponsor",json={"attest":True}).status_code)
