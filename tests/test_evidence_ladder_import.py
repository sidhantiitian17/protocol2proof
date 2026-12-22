"""Only owner-selected pinned files; no external score can become authentication."""
import copy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from protocol2proof import selection_metrics, candidate_adjudication as ca
from protocol2proof.service import StudyCatalog
from protocol2proof.evidence_ladder import evidence_ladder, digest, report_html

class ImportedEvidence(unittest.TestCase):
    def setUp(self):
        self.c=StudyCatalog(); self.pin=self.c.view("lantern","1")["source_binding"]["protocol_sha256"]
        self.base=evidence_ladder(self.c,"lantern","1",self.pin)
        self.id=self.base["study_id"]; self.v=self.base["version"]
        self.manifest={"studies":[{"study":self.id,"version":self.v,"universe":["a","b","c"],
          "reference":["a","b"],"emitted":{"a":1},"pending":{"b":{"reason":"Requires source","citation":"S"}},"citationIndex":["S"]}],"thresholds":[0.9]}
        result=selection_metrics.score_manifest(self.manifest,digest(self.manifest))
        self.s=self.entry(selection_metrics,self.manifest,result)
        item={"item":"opaqueXXX","study":self.id,"version":self.v,"source_sha256":self.pin,"family":"collation","evidence":["never-send://private"]}
        pack={"schema":"blind-cell-packet/1","items":[{**item,"item":f"opaqueXXX{i}"} for i in range(60)],"responses":list(ca.RESPONSES)}
        bs,j=ca.demo_votes(pack); result=ca.evaluate(pack,digest(pack),bs,list(map(digest,bs)),j,digest(j),synthetic=True)
        self.a=self.entry(ca,pack,result)
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
    def entry(self,module,manifest,report):
        run=dict(producer=module.__name__.split('.')[-1],producer_sha256=sha256(Path(module.__file__).read_bytes()).hexdigest(),
                 input_sha256=digest(manifest),output_sha256=digest(report))
        return dict(run=run,run_sha256=digest(run),manifest=manifest,report=report)
    def env(self):
        return dict(schema="local-evaluation-binding/1",study_id=self.id,version=self.v,protocol_sha256=self.pin,
                    ladder_base_sha256=self.base["record_sha256"],authority="owner_asserted_scope",evidence=[self.s,self.a])
    def load(self,env,wrong=False):
        path=Path(self.tmp.name)/"bundle.json"; raw=json.dumps(env).encode();path.write_bytes(raw)
        with patch.dict("os.environ",P2P_EVALUATION_BUNDLE=str(path),P2P_EVALUATION_SHA256=("a"*64 if wrong else sha256(raw).hexdigest())):
            return evidence_ladder(self.c,"lantern","1",self.pin)
    def test_only_pinned_numeric_projection_and_distinct_authority(self):
        report=self.load(self.env()); scored,review=report["linked_evaluations"]
        self.assertEqual(scored["reference_precision"],[1,1]); self.assertEqual(scored["coverage"],[1,3])
        self.assertEqual((review["selected"],review["evaluation_mode"]), (60,"synthetic"))
        self.assertEqual(report["metrics"]["independently_reviewed_available"],0)
        self.assertIn("Owner-bound evaluation",report_html(report)); self.assertNotIn("opaqueXXX",json.dumps(report)); self.assertNotIn("never-send",report_html(report))
    def test_reject_wrong_pin_scope_or_mixed_packet(self):
        with self.assertRaises(ValueError): self.load(self.env(),True)
        for key in ("study_id","version","protocol_sha256","ladder_base_sha256","authority"):
            with self.subTest(key=key),self.assertRaises(ValueError): self.load({**self.env(),key:"unknown"})
        for k in ("run_sha256","manifest","report"):
            env=copy.deepcopy(self.env());env["evidence"][0][k]=None
            with self.subTest(k=k),self.assertRaises(ValueError):self.load(env)
        env=self.env(); pack=copy.deepcopy(self.a["manifest"]);pack["items"][0]["study"]="other"
        rep={**self.a["report"],"pack_sha256":digest(pack)}
        env["evidence"]=[self.entry(ca,pack,rep)]
        with self.assertRaises(ValueError):self.load(env)
    def test_reject_rehashed_forgery_and_expert_claim(self):
        env=self.env();rep=copy.deepcopy(self.s["report"]);rep["studies"][0]["coverage"]["numerator"]=3
        env["evidence"]=[self.entry(selection_metrics,self.manifest,rep)]
        with self.assertRaises(ValueError):self.load(env)
        env["evidence"]=[self.entry(ca,self.a["manifest"],{**self.a["report"],"expert_verified":1})]
        with self.assertRaises(ValueError):self.load(env)
