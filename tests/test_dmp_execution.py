"""Independent, authored answers for the fictional LANTERN sponsor tutorial."""
import copy
import hashlib
import json
import subprocess
import sys
import unittest

from protocol2proof.service import StudyCatalog
from protocol2proof.workflow import ReviewStore


def pin(doc):
    raw = json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def setup_cases(bid):
    rule = "fictional-comfort-review"
    expected = [{"case_id": s, "rule_id":rule} for s in ("above","at","below","wrong-unit","missing")]
    plan = dict(schema="p2p-dmp-plan-v1", study_id="SYNTH-LANTERN-WORKBOOK", version="1.0",
                build_id=bid,expected=expected)
    base = dict(study_id="SYNTH-LANTERN-WORKBOOK",version="1.0",
                obligation_id="obl-236f99aaa98249ed3b19b13db209c0918c00a1ce35bfcdefd837b4c899241505",
                mapping_id="map-s-intake", encounter_id="intake",condition=None,
                measure="Comfort score",unit="points", population="tutorial cohort only",timing="at intake",
                acquisition=dict(channel="EDC",form_oid="SYN.QS",field_oid="SYN.COMFORT"))
    records=[{"case_id":s,"observation":dict(base, value=v,unit=u)}
             for s,v,u in (("at",91,"points"),("above",92,"points"),("below",90,"points"),("wrong-unit",95,"days"))]
    obs=dict(schema="p2p-synthetic-observations-v1",plan_sha256=pin(plan),rows=records)
    return plan, obs


class DmpExecution(unittest.TestCase):
    def setUp(self):
        self.catalog=StudyCatalog()
        self.store=ReviewStore()
        self.addCleanup(self.store.close)
        self.view=self.catalog.crosswalk("lantern-workbook","1")
        self.plan,self.obs=setup_cases(self.view["build_id"])

    def attest(self):
        from protocol2proof.sponsor_usage import reviewable
        for r in self.view["rows"]:
            if reviewable(r):
                self.store.attest_crosswalk(self.view, build_id=self.view["build_id"],review_key=r["review_key"],
                                           reviewer="fictional fixture role",reason="synthetic fixture exercise",attest=True)

    def execute(self,**overrides):
        from protocol2proof.dmp_execution import run_batch
        args=dict(plan=self.plan,plan_sha256=pin(self.plan),observations=self.obs,observations_sha256=pin(self.obs))
        return run_batch(self.catalog,self.store,"lantern-workbook","1",**(args|overrides))

    def test_reviewed_source_to_independently_expected_report(self):
        self.attest()
        result=self.execute()
        expected={"above":"manual_review","at":"within_rule","below":"within_rule",
                  "wrong-unit":"not_evaluable","missing":"not_evaluable"}
        self.assertEqual({r["case_id"]:r["status"] for r in result["results"]},expected)
        self.assertEqual(result["reports"],[{"report_id":"comfort-review","expected":5,"manual_review":1,
                                             "within_rule":2,"not_evaluable":2}])
        self.assertEqual(result["status"],"incomplete")
        self.assertFalse(result["clinical_signoff"])
        self.assertEqual(result,self.execute())
        self.assertNotIn("observed_value",json.dumps(result))
        self.assertEqual(result["plan_sha256"],pin(self.plan))
        self.assertEqual(result["observations_sha256"],pin(self.obs))

    def test_unreviewed_is_incomplete_not_a_clean_report(self):
        result=self.execute()
        self.assertEqual(result["status"],"incomplete")
        self.assertTrue(all(r["reason"]=="no_reviewed_executable_rule" for r in result["results"]))
        self.assertEqual(result["reports"],[])

    def test_pins_stale_and_self_consistent_foreign_study_refused(self):
        self.attest()
        for k in ("plan_sha256","observations_sha256"):
            with self.subTest(k=k),self.assertRaises(ValueError): self.execute(**{k:"0"*64})
        for k,bad in (("study_id","foreign"),("version","v999"),("build_id","0"*64)):
            with self.subTest(k=k):
                p=dict(self.plan,**{k:bad})
                obs=dict(self.obs,plan_sha256=pin(p))
                with self.assertRaises(ValueError):
                    self.execute(plan=p,plan_sha256=pin(p),observations=obs,observations_sha256=pin(obs))

    def test_refuses_ambiguous_unpinned_or_unplanned_observations(self):
        self.attest()
        extra=copy.deepcopy(self.obs["rows"][0]); extra["case_id"]="unregistered"
        cases=[dict(self.obs,rows=self.obs["rows"]+[extra]),
               dict(self.obs,rows=self.obs["rows"]+[self.obs["rows"][0]]),
               dict(self.obs,plan_sha256="0"*64),dict(self.obs,schema="subject-records"),
               dict(self.obs,subject_id="not allowed")]
        for doc in cases:
            with self.subTest(keys=list(doc)),self.assertRaises(ValueError):
                self.execute(observations=doc,observations_sha256=pin(doc))
        r=copy.deepcopy(self.obs["rows"][0]);r["observation"]["patient_name"]="not allowed"
        doc=dict(self.obs,rows=[r])
        with self.assertRaises(ValueError):self.execute(observations=doc,observations_sha256=pin(doc))

    def test_pending_or_unregistered_rules_cannot_disappear(self):
        for exp in ([],self.plan["expected"]*2,[{"case_id":"x","rule_id":"unknown"}]):
            p=dict(self.plan,expected=exp);obs=dict(self.obs,rows=[],plan_sha256=pin(p))
            with self.subTest(exp=exp),self.assertRaises(ValueError):
                self.execute(plan=p,plan_sha256=pin(p),observations=obs,observations_sha256=pin(obs))

    def test_cli_demo_renders_authored_review_counts_does_not_claim_a_human(self):
        p=subprocess.run([sys.executable,"-m","protocol2proof.dmp_execution","--demo"],
                         capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        result=json.loads(p.stdout)
        self.assertEqual(result["review_mode"],"simulated_tutorial_only")
        self.assertFalse(result["clinical_signoff"])
        self.assertEqual(result["reports"],[{"expected":5,"manual_review":1,"within_rule":2,
                                             "not_evaluable":2,"report_id":"comfort-review"}])
        self.assertEqual(result["status"],"incomplete")

    def test_local_cli_reads_pinned_inputs_and_never_autoattests(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            pfile,bfile,db=(Path(tmp)/name for name in ("plan.json","batch.json","local.sqlite"))
            s=ReviewStore(str(db));s.close()
            pfile.write_text(json.dumps(self.plan))
            bfile.write_text(json.dumps(self.obs))
            args=[sys.executable,"-m","protocol2proof.dmp_execution","--study","lantern-workbook",
                  "--version","1","--review-db",str(db),"--plan",str(pfile),"--plan-sha256",
                  pin(self.plan),"--observations",str(bfile),"--observations-sha256",pin(self.obs)]
            p=subprocess.run(args,capture_output=True,text=True,timeout=20)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(json.loads(p.stdout)["reports"],[])
            self.assertEqual({r["reason"] for r in json.loads(p.stdout)["results"]},{"no_reviewed_executable_rule"})
            bfile.write_text('{"rows":[],'+json.dumps(self.obs)[1:])
            bad=subprocess.run(args,capture_output=True,text=True,timeout=20)
            self.assertNotEqual(bad.returncode,0)
            self.assertEqual(bad.stdout,"")

    def test_review_key_binds_report_rule_and_records_citations(self):
        self.attest()
        result=self.execute()
        trace,=result["rule_trace"]
        r=next(r for r in self.view["rows"] if r["mapping_id"]=="map-s-intake")
        self.assertEqual(trace["review_key"],r["review_key"])
        self.assertEqual(trace["report_ref"],"fixture:library/reports/comfort-review")
        self.assertEqual(trace["source_ref"],"/study/versions/0/biomedicalConcepts/0")
        self.assertEqual(trace["source_sha256"],self.view["source_manifest"]["downstream_rules"]["sha256"])
        self.assertEqual(trace["window_mode"],"label_only")
        self.assertNotIn("reviewer",trace)

    def test_exact_boundary_with_false_population_timing_unit_must_not_flag(self):
        self.attest()
        for k,bad in (("population","other cohort"),("timing","late visit"),("condition","untested condition"),
                      ("version","2.0"),("value",True)):
            mutated=copy.deepcopy(self.obs)
            mutated["rows"][1]["observation"][k]=bad
            result=self.execute(observations=mutated,observations_sha256=pin(mutated))
            self.assertEqual(result["reports"][0]["manual_review"],0)
            self.assertEqual(result["reports"][0]["not_evaluable"],3)
