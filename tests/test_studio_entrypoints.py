"""Synthetic local entrypoints keep the demo, private kits and shared authority distinct."""
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, write_kit


class StudioEntrypoints(unittest.TestCase):
    def test_separate_root_and_evidence_route_with_exact_asset_allowlist(self):
        with tempfile.TemporaryDirectory() as root:
            d=Path(root); (d/"studio.html").write_text("Studio");(d/"index.html").write_text("Evidence")
            (d/"studio.css").write_text(".mast {display:block}");(d/"not-public.js").write_text("")
            c=TestClient(create_app(web_dir=d))
            self.assertEqual(c.get("/").text,"Studio")
            (d/"home.html").write_text("Home")
            self.assertEqual(c.get("/").text,"Home")
            self.assertEqual(c.get("/workspace").text,"Studio")
            self.assertEqual(c.get("/evidence").text,"Evidence")
            self.assertEqual(c.get("/web/studio.css").status_code,200)
            self.assertEqual(c.get("/web/not-public.js").status_code,404)
            for k in ("/shared/me","/shared/proposal-decision","/shared/session"):
                self.assertEqual(c.get(k).status_code,404)

    def test_studio_import_graph_is_available_from_the_real_asset_gate(self):
        import re
        c=TestClient(create_app())
        modules={'/'+x for x in re.findall(r'src="\./([^"?]+\.js)"',c.get('/workspace').text)}; self.assertIn('/studio.js',modules)
        seen=set()
        while modules:
            name=modules.pop()
            if name in seen: continue
            seen.add(name); resp=c.get(name); self.assertEqual(resp.status_code,200,name)
            modules.update('/'+x for x in re.findall(r'(?:from\s+|import\s+)[\'"]\./([^\'"]+\.js)[\'"]',resp.text))
        self.assertIn('/studio-queue.js',seen)

    def test_studio_never_defaults_to_private_study_from_ambient_or_opened_session(self):
        with tempfile.TemporaryDirectory() as folder:
            kit=Path(folder)/"kit.zip";write_kit(kit)
            catalog=StudyCatalog(kit)
            for mode,expected,kind in [(None,"lantern","private_participant_kit"),("explicit_kit",STUDY,"private_participant_kit"),("synthetic_demo",STUDY,"synthetic_demo")]:
                catalog.launch_mode=mode
                data=TestClient(create_app(catalog=catalog)).get("/api/studies").json()
                self.assertEqual(data["default_study"],"lantern")
                self.assertEqual(data["studio_default"],expected)
                self.assertEqual(next(s for s in data["studies"] if s["id"]==STUDY)["source"],kind)

    def test_local_persona_is_not_an_authority_or_clinical_signoff(self):
        with tempfile.TemporaryDirectory() as folder:
            kit=Path(folder)/"kit.zip";write_kit(kit)
            c=TestClient(create_app(catalog=StudyCatalog(kit)))
            out=c.get("/api/study-draft",params={"study":STUDY,"version":"1.0","persona":"medical"}).json()
            self.assertFalse(out["authenticated_reviewer"]);self.assertFalse(out["clinical_signoff"])
            self.assertFalse(out["persona_authorizes"]);self.assertEqual(out["review_authority"],"local_rehearsal")
            self.assertTrue(out["items"]);self.assertTrue(all(x["state"]=="suggested" for x in out["items"]))
