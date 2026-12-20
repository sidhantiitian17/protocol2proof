"""Only the machine operator selects the JSON package and separate trusted registry."""
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof import demo

class OperatorImport(unittest.TestCase):
    def test_incomplete_configuration_refuses_startup(self):
        with patch.dict("os.environ",{"P2P_CROSSWALK_PACKAGE":"missing","P2P_CROSSWALK_REGISTRY":""}):
            with self.assertRaisesRegex(ValueError,"both"):
                create_app()

    def test_operator_registry_and_package_are_separate_and_evaluation_handles_digest_mismatch(self):
        from protocol2proof.crosswalk import synthetic_crosswalk
        package,registry=synthetic_crosswalk()
        with tempfile.TemporaryDirectory() as path:
            pkg,reg=Path(path)/"package.json",Path(path)/"registry.json"
            serial={k:{**{f:x for f,x in v.items() if f!="data"},"data_utf8":v["data"].decode()} for k,v in registry.items()}
            pkg.write_text(json.dumps(package));reg.write_text(json.dumps(serial))
            config={"P2P_CROSSWALK_PACKAGE":str(pkg),"P2P_CROSSWALK_REGISTRY":str(reg)}
            with patch.dict("os.environ",config):
                with TestClient(create_app()) as c:
                    self.assertEqual(2,c.get("/api/crosswalk").json()["counts"]["evidence_checked"])
                serial[next(iter(serial))]["data_utf8"]+=" "
                reg.write_text(json.dumps(serial))
                with TestClient(create_app()) as c:
                    self.assertEqual(400,c.get("/api/crosswalk").status_code)
                with patch.dict("os.environ",{"P2P_CROSSWALK_REGISTRY":str(pkg)}):
                    with self.assertRaisesRegex(ValueError,"separate"): create_app()
