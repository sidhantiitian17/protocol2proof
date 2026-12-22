import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from protocol2proof import api

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.dir = Path(self.t.name)/"web"; self.dir.mkdir()
        (self.dir/"index.html").write_text("<h1>Workbench</h1>", encoding="utf-8")
        (self.dir/"styles.css").write_text("body{}", encoding="utf-8")
        self.calls = []
        def compile_version(v):
            self.calls.append(v)
            return {"study":{"version":str(v)},"artifacts":{},"verification":{},"comparison":None}
        self.client = TestClient(api.create_app(compiler=compile_version, web_dir=self.dir))
        self.addCleanup(self.client.close)
    def test_version_default_and_explicit_but_invalid_version_never_compiles(self):
        self.assertEqual("1",self.client.get("/api/demo").json()["study"]["version"])
        self.assertEqual("2",self.client.get("/api/demo?version=2").json()["study"]["version"])
        self.assertEqual(422,self.client.get("/api/demo?version=3").status_code)
        self.assertEqual([1,2],self.calls)
    def test_static_allowlist_skips_unknown_and_symlinked_assets(self):
        self.assertEqual("<h1>Workbench</h1>",self.client.get("/").text)
        self.assertEqual("body{}",self.client.get("/styles.css").text)
        self.assertEqual("body{}",self.client.get("/web/styles.css").text)
        (self.dir/"unexpected.txt").write_text("not a browser asset")
        (self.dir/"app.js").symlink_to(self.dir/"unexpected.txt")
        self.assertEqual(404,self.client.get("/web/unexpected.txt").status_code)
        self.assertEqual(404,self.client.get("/web/app.js").status_code)
    def test_missing_ui_and_post_are_not_successes(self):
        (self.dir/"index.html").unlink()
        self.assertEqual(404,self.client.get("/").status_code)
        self.assertEqual(405,self.client.post("/api/demo",json={}).status_code)
