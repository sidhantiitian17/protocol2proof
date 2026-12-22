from pathlib import Path
import unittest

class ContainerGate(unittest.TestCase):
 def test_hosted_job_runs_build_and_isolated_runtime_not_just_recipe(self):
    workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/ci.yml').read_text()
    self.assertIn('  container-smoke:',workflow)
    job=workflow.split('  container-smoke:',1)[1].split('\n  browser:',1)[0]
    for required in ('persist-credentials: false','docker build','--network none','--cap-drop ALL','--read-only','--security-opt no-new-privileges','image_smoke.py','--tmpfs /state'):
        self.assertIn(required,job)
    for forbidden in ('--privileged','--network host','docker.sock','docker push','continue-on-error','--publish','secrets.'):
        self.assertNotIn(forbidden,job)
