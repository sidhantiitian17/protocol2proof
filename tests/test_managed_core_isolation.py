import runpy
import unittest
from pathlib import Path
R=Path(__file__).resolve().parents[1]

class ManagedIsolation(unittest.TestCase):
    def test_kernel_mutations_and_positive(self):
        m=runpy.run_path(str(R/'tools/core-runtime-check.py'))
        state=dict(uid=[65534]*4,gid=[65534]*4,status=dict(Groups=[65534],NoNewPrivs=1,Seccomp=2,
                  CapInh=0,CapPrm=0,CapEff=0,CapBnd=0,CapAmb=0),interfaces=['lo'],
                  mounts={'/':('overlay',{'ro'}),'/proof':('ext4',{'ro'}),'/tmp':('tmpfs',{'nosuid','nodev','rw'})},
                  size=m['CAP'],memory=m['CAP'],pids=512,cpu=[200000,100000],env={'HOME'},sock_absent=True)
        check=m['classify']; self.assertIsNone(check(**state))
        for k,v in [('uid',[0]*4),('gid',[0]*4),('interfaces',['lo','eth0']),('size',0),('memory',0),
                    ('pids',-1),('cpu',[0,100]),('sock_absent',False),('env',{'TOKEN'})]:
            self.assertIsNotNone(check(**dict(state,**{k:v})),k)
        for k,v in [('Groups',[0]),('Seccomp',0),('NoNewPrivs',0),('CapEff',1)]:
            self.assertIsNotNone(check(**dict(state,status=dict(state['status'],**{k:v}))),k)
        for path,v in [('/',('overlay',{'rw'})),('/proof',('ext4',{'rw'})),('/tmp',('ext4',{'rw'}))]:
            self.assertIsNotNone(check(**dict(state,mounts=dict(state['mounts'],**{path:v}))),path)
    def test_same_container_gate_runs_before_workload(self):
        script=(R/'tools/core-sql-manual.sh').read_text()
        self.assertEqual(script.count('docker run '),1)
        self.assertLess(script.index('python -I -B /proof/preflight.py || exit 3'),script.index('tar -xf /proof/engine.tar'))
        self.assertEqual(script.count('--mount '),1)
        self.assertIn('source=$bundle,target=/proof,readonly',script)
        host=(R/'tools/temporary-hosted-sql.sh').read_text()
        self.assertIn('MANAGED_PREFLIGHT_MISSING',host)
        self.assertIn('managed_preflight',host)

