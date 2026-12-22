import unittest
from pathlib import Path
import json
import subprocess

ROOT=Path(__file__).resolve().parents[1]


class HostedGate(unittest.TestCase):
    def test_scope(self):
        s=(ROOT/'.github/workflows/temporary-synthetic-sql.yml').read_text()
        for value in ('proof/core-sql-v025-once','!github.event.deleted','github.repository ==','contents: read','timeout-minutes:','ubuntu-22.04','GITHUB_SHA'):
            self.assertIn(value,s)
        for value in ('secrets.','workflow_dispatch','pull_request','github.event.created','uses:','upload-artifact','contents: write'):
            self.assertNotIn(value,s)

    def test_rootless_or_fail(self):
        s=(ROOT/'tools/temporary-hosted-sql.sh').read_text()
        for v in ('name=rootless','DOCKER_HOST','uid_map','unset DOCKER_CONTEXT','docker pull','tools/core-sql-manual.sh','ROOTLESS_UNAVAILABLE','HARNESS_INCONCLUSIVE','systemd-run --user','--property=Delegate=yes','systemctl --user stop','USER_MANAGER_UNAVAILABLE'):
            self.assertIn(v,s)
        for forbidden in ('sudo ','--privileged','/var/run/docker.sock','sysctl -w','docker login'):
            self.assertNotIn(forbidden,s)
        subprocess.run(['bash','-n',str(ROOT/'tools/temporary-hosted-sql.sh')],check=True)

    def test_wheel_selection_requires_the_pinned_digest_host_and_size(self):
        import runpy
        metadata=runpy.run_path(str(ROOT/'tools/temporary-proof-wheels.py'))['metadata']
        digest='a'*64
        row={'filename':'some-1-py3-none-any.whl','url':'https://files.pythonhosted.org/packages/some-1-py3-none-any.whl','size':2,'yanked':False,'packagetype':'bdist_wheel','digests':{'sha256':digest}}
        self.assertEqual(metadata([row],digest),row)
        for rows in ([],[row,row],[dict(row,yanked=True)],[dict(row,url='https://not-pypi.test/some-1-py3-none-any.whl')],[dict(row,size=0)],[dict(row,filename='../some.whl')]):
            with self.assertRaises(ValueError):metadata(rows,digest)
