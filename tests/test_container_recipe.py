from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
UI=("index.html","shared.css","shared.js")
WORKBOOK=("registration","form_dictionary","vendor_registry","mapping_spec","standards","terminology","rules","define_xsd_pins")
ASSETS=tuple(f"protocol2proof/shared_web/{x}" for x in UI)
FIXTURES=tuple(f"protocol2proof/fixtures/workbook/{x}.json" for x in WORKBOOK)
BASE=("requirements.txt","protocol2proof/*.py","web/*.js","web/*.css","web/*.html")

def copies():
    return [(line.split()[1:-1],line.split()[-1]) for line in
        (ROOT/'deploy/shared/Dockerfile').read_text().splitlines() if line.startswith('COPY ')]

class ContainerRecipe(unittest.TestCase):
    def test_context_denied_by_default_and_unprivileged_entry(self):
        ignore=(ROOT/'.dockerignore').read_text().splitlines()
        dirs=('protocol2proof/','web/','protocol2proof/shared_web/','protocol2proof/fixtures/','protocol2proof/fixtures/workbook/')
        self.assertEqual(ignore[0],'**')
        self.assertEqual({x for x in ignore if not x.startswith('!')},{'**','protocol2proof/**','web/**','protocol2proof/shared_web/**','protocol2proof/fixtures/**','protocol2proof/fixtures/workbook/**'})
        self.assertEqual({x[1:] for x in ignore if x.startswith('!')},set(BASE+dirs+ASSETS+FIXTURES))
        self.assertEqual({w for entries,_ in copies() for w in entries},set(BASE+ASSETS+FIXTURES))
        image=(ROOT/'deploy/shared/Dockerfile').read_text()
        self.assertIn('USER 10001:10001',image)
        self.assertNotIn('COPY . ',image)
        self.assertIn('protocol2proof.shared_workbench',image)

    def test_native_app_runs_from_exact_copy_stage_without_checkout_fallback(self):
        # Exercise only files copied by the recipe, not the populated checkout.
        with tempfile.TemporaryDirectory() as tmp:
            stage=Path(tmp)/'stage';stage.mkdir()
            for patterns,destination in copies():
                folder=stage/destination
                self.assertTrue(folder.is_relative_to(stage))
                folder.mkdir(parents=True,exist_ok=True)
                for pattern in patterns:
                    paths=list(ROOT.glob(pattern));self.assertTrue(paths,pattern)
                    for path in paths:
                        self.assertTrue(path.is_file() and not path.is_symlink())
                        shutil.copyfile(path,folder/path.name)
            result=subprocess.run([sys.executable,'-I','-c',"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path.cwd()))
from fastapi.testclient import TestClient
import protocol2proof.shared_workbench as sw
from protocol2proof.define_delivery import PINS
assert Path(sw.__file__).resolve().is_relative_to(Path.cwd())
assert PINS.is_file()
state=Path.cwd().parent/'state'
key=sw.provision(state,'viewer','viewer','alpha',['lantern:1'])
origin='https://localhost:8443'
with TestClient(sw.create_shared_app(state,origin),base_url=origin) as c:
 for path,typ in (('/','text/html'),('/shared.js','javascript'),('/shared.css','text/css')):
  r=c.get(path);assert r.status_code==200 and typ in r.headers['content-type'] and r.content
 assert c.post('/shared/session',headers={'Origin':origin},json={'user':'viewer','key':key}).status_code==200
 assert c.get('/shared/lantern/1/proposals').json()['proposals']
 assert c.get('/shared/lantern/1/export.xlsx').content.startswith(b'PK')
"""],cwd=stage,env={k:v for k,v in os.environ.items() if k!="PYTHONPATH"},capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
