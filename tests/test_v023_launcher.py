import unittest
from unittest.mock import patch
from protocol2proof import __main__ as launch
class Launcher(unittest.TestCase):
    def test_ambient_config_is_not_forwarded(self):
        with patch.dict("os.environ",{"P2P_LOCAL_KIT":"/private","P2P_REVIEW_DB":"/private.db","OPENAI_API_KEY":"fake","PYTHONPATH":"private"}),patch("subprocess.run") as run:
            run.return_value.returncode=0
            launch.main(["--start"])
            args,kwargs=run.call_args
            self.assertNotIn("/private",args[0])
            for k in ("OPENAI_API_KEY","P2P_LOCAL_KIT","P2P_REVIEW_DB","PYTHONPATH"):self.assertNotIn(k,kwargs["env"])
            self.assertIn("-I",args[0])
    def test_public_refused(self):
        with self.assertRaises(SystemExit):launch.main(["start","--host","0.0.0.0"])
    def test_actual_factory_and_ipv6_hosts(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from urllib.parse import urlsplit
        from fastapi.testclient import TestClient
        from test_study_drafts import write_kit
        from protocol2proof import api
        real=api.create_app
        seen=[]
        def factory(*,catalog):
            seen.append(catalog.launch_mode)
            return real(catalog=catalog)
        def inspect(app,**opts):
            c=TestClient(app)
            self.assertEqual(c.get("/api/studies",headers={"host":"[::1]:8000"}).status_code,200)
            self.assertEqual(c.get("/api/studies",headers={"host":"[::2]:8000"}).status_code,400)
        with TemporaryDirectory() as d,patch.object(api,"create_app",factory),patch("uvicorn.run",inspect):
            kit=Path(d)/"explicit.zip";write_kit(kit)
            launch._serve(str(kit),"::1","8000")
        self.assertEqual(seen,["explicit_kit"])
