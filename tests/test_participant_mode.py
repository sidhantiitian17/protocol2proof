"""Private mode is opt-in, origin-restricted, source pinned and grant constrained."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json,unittest
from fastapi.testclient import TestClient
from test_no_bc_recall_cli import kit_fixture
from protocol2proof.shared_workbench import provision,create_shared_app
from protocol2proof.recall_dev import canonical,digest

class ParticipantMode(unittest.TestCase):
 def setUp(self):
    self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); p=Path(self.tmp.name)
    self.state=p/'state';k=p/'kit.zip';kit_fixture(k);r=p/'recipe.json';t=p/'routes.json'
    r.write_bytes(canonical(dict(schema="diagnostic-recipe/1",collection_form="SAMPLE",exposure_form="DOSE",log_only={},citation="Synthetic operator config")))
    t.write_bytes(canonical(dict(schema="diagnostic-routes/1",citation="Synthetic",roles={"exposure":"DOSE","accountability":"DISP","dose_modification":"MOD","cycle":"CYC","dosimetry":"DOS","adherence":"ADH","conmed":"MED"},background_sections=["6.9"])))
    self.cfg={"studies":["SYNTH-010:3.0"]}
    for name,path in (('kit',k),('recipe',r),('routes',t)):
        self.cfg[name]=path;self.cfg[name+'_sha256']=digest(path.read_bytes())
 def test_no_implicit_private_grant_even_if_kit_exists(self):
    with self.assertRaises(ValueError):provision(self.state,'alice','reviewer','test',['SYNTH-010:3.0'])
 def test_private_requires_exact_origin_and_pins(self):
    provision(self.state,'bob','viewer','test',['lantern:1'])
    for origin,cfg in (('https://example.org',self.cfg),('https://localhost',dict(self.cfg,kit_sha256='0'*64)),
                        ('https://localhost',dict(self.cfg,studies=['SYNTH-010:7.0']))):
        with self.assertRaises(ValueError):create_shared_app(self.state,origin,participant=cfg)
 def test_private_grant_intersects_operator_scope_and_is_bound_to_kit(self):
    key=provision(self.state,'alice','reviewer','test',['SYNTH-010:3.0'],participant=self.cfg)
    origin='https://localhost:8443'
    with TestClient(create_shared_app(self.state,origin,participant=self.cfg),base_url=origin) as c:
        self.assertEqual(c.post('/shared/session',headers={'Origin':origin},json={'user':'alice','key':key}).status_code,200)
        self.assertEqual(c.get('/shared/me').json()['studies'],[{'key':'SYNTH-010:3.0'}])
        self.assertEqual(c.get('/shared/lantern/1/queue').status_code,403)
    with TestClient(create_shared_app(self.state,origin),base_url=origin) as c:
        self.assertNotEqual(c.post('/shared/session',headers={'Origin':origin},json={'user':'alice','key':key}).status_code,200)

 def test_changed_policy_isolates_durable_audit_storage_and_prior_accounts(self):
    from protocol2proof.participant_review_config import selection
    from protocol2proof.shared_workbench import _Access
    version='SYNTH-010:3.0'
    provision(self.state,'first','reviewer','team',[version],participant=self.cfg)
    old=_Access(self.state,lambda:0,selection(self.cfg,'https://localhost')[0])
    a=old._account('first')
    # Same protocol and form catalogue, but a newly selected operator policy.
    file=self.cfg['routes']; content=json.loads(file.read_bytes())
    content['citation']='Revised synthetic policy'; file.write_bytes(canonical(content))
    cfg=dict(self.cfg,routes_sha256=digest(file.read_bytes()))
    provision(self.state,'next','reviewer','team',[version],participant=cfg)
    new=_Access(self.state,lambda:0,selection(cfg,'https://localhost')[0])
    self.assertIsNone(new._account('first'))
    b=new._account('next')
    self.assertNotEqual(a['workspace'],b['workspace'])
    for access,account in ((old,a),(new,b)):access.store(account)
    self.assertEqual(len(list(self.state.glob('reviews-*.sqlite'))),2)
