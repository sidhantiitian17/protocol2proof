"""Entirely fictional rule and oracle, never a gold label for a real study."""
import unittest
from protocol2proof.dmp_rules import compile_rule, evaluate_check


def sample():
    scope=dict(encounter_id="S-1",condition="test condition",population="synthetic group",
               measure="Return delay",unit="days",timing="since scheduled return",
               acquisition={"channel":"EDC","form_oid":"RECEIPT","field_oid":"DELAY"})
    r=dict(id="rule1",study_id="EXAMPLE",version="3",obligation_id="O-1",mapping_id="M-1",
           item_id="I-1",report_id="R-1",null_report_reason=None,source_revision="3.1",
           source_ref="protocol#/a",item_ref="lib#DMP!2",report_ref="lib#Reports!9",
           reviewer_role="fixture reviewer",scope=scope,threshold={"operator":">","value":7})
    ob=dict(id="O-1",encounter_id="S-1",condition="test condition",concept="Return delay",
            unit="days",evidence=["protocol#/a"])
    u=dict(obligation=ob,obligation_id="O-1",mapping_id="M-1",state="evidence_checked",
           anchor={"encounter_id":"S-1","condition":"test condition"},source_evidence=["protocol#/a"],
           channel="EDC",form_oid="RECEIPT",field_oid="DELAY",review_key="a"*64,
           attestation={"build_id":"b"*64,"review_key":"a"*64}, evidence=["registration#1"])
    kw=dict(study_id="EXAMPLE",version="3",build_id="b"*64,
            source_pin=dict(id="fixture",revision="3.1",authority="Author",sha256="c"*64),
            item=dict(id="I-1",report_id="R-1",evidence=["lib#DMP!2"]),
            report=dict(id="R-1",label="Review return delays",evidence=["lib#Reports!9"]))
    return r,u,kw


class RuleTests(unittest.TestCase):
    def test_explicit_only_truth_table(self):
        r,u,kw=sample()
        out=compile_rule(r,u,**kw)
        self.assertEqual([len(out[k]) for k in ("edit_checks","dmp","reports")],[1,1,1])
        check=out["edit_checks"][0]
        observation=dict(r["scope"],study_id=r["study_id"],version=r["version"],
                         obligation_id=r["obligation_id"],mapping_id=r["mapping_id"])
        for value,expect in [(6,"within_rule"),(7,"within_rule"),(8,"manual_review"),(True,"not_evaluable")]:
            self.assertEqual(evaluate_check(check,dict(observation,value=value)),expect)
        for axis in ("encounter_id","condition","population","timing","measure","unit","acquisition","study_id","version","obligation_id","mapping_id"):
            self.assertEqual(evaluate_check(check,dict(observation,**{axis:"wrong","value":8})),
                             "not_evaluable")
    def test_no_invented_report(self):
        r,u,kw=sample();r.update(report_id=None,report_ref=None,null_report_reason="not_required")
        kw["item"]["report_id"]=None;kw["report"]=None
        self.assertEqual(compile_rule(r,u,**kw)["reports"],[])
        r["null_report_reason"]=None
        with self.assertRaises(ValueError):compile_rule(r,u,**kw)
    def test_foreign_or_incomplete_scope(self):
        for field in ("study_id","version","source_revision","source_ref","item_ref","report_ref","mapping_id"):
            r,u,kw=sample();r[field]="other"
            with self.subTest(field=field),self.assertRaises(ValueError):compile_rule(r,u,**kw)
        for field in ("encounter_id","condition","unit","measure","acquisition"):
            r,u,kw=sample();r["scope"][field]="other"
            with self.subTest(field=field),self.assertRaises(ValueError):compile_rule(r,u,**kw)
    def test_unreviewed_or_stale_no_execution(self):
        r,u,kw=sample();u["attestation"]["build_id"]="d"*64
        with self.assertRaises(ValueError):compile_rule(r,u,**kw)
        r,u,kw=sample();r["threshold"]=None
        self.assertEqual(compile_rule(r,u,**kw)["edit_checks"],[])

    def test_registered_vendor_target_and_independent_catalogue_contradictions(self):
        r,u,kw=sample()
        ac={"channel":"vendor","dta_id":"TRANSFER-A","vendor_code":"ASSAY-Q"}
        r["scope"]["acquisition"]=ac.copy();u.update(ac)
        self.assertEqual(compile_rule(r,u,**kw)["dmp"][0]["scope"]["acquisition"],ac)
        for key in ac:
            r["scope"]["acquisition"][key]="WRONG"
            with self.subTest(key=key),self.assertRaises(ValueError):compile_rule(r,u,**kw)
            r["scope"]["acquisition"][key]=ac[key]
        for src,key,bad in ((kw["item"],"threshold",8),(kw["item"],"concept","Other"),
                            (u["obligation"],"timing","Different anchor"),
                            (u["obligation"],"population","Different population"),
                            (kw["item"],"unit","hours")):
            prior=src.get(key);src[key]=bad
            with self.subTest(key=key),self.assertRaises(ValueError):compile_rule(r,u,**kw)
            src[key]=prior

    def test_unknown_boundaries_fail_closed(self):
        for candidate in ({"operator":">","value":False},{"operator":">","value":float("inf")},
                          {"operator":"approx","value":1},{"operator":">","value":7,"tolerance":1}):
            r,u,kw=sample();r["threshold"]=candidate
            with self.subTest(candidate=candidate),self.assertRaises(ValueError):compile_rule(r,u,**kw)

    def test_explicit_calendar_day_window_requires_bound_dated_evidence(self):
        r,u,kw=sample()
        r["day_window"]={"anchor_id":"EVENT-A","min_day":-1,"max_day":2}
        check=compile_rule(r,u,**kw)["edit_checks"][0]
        obs=dict(r["scope"],study_id="EXAMPLE",version="3",obligation_id="O-1",mapping_id="M-1",value=8)
        self.assertEqual(evaluate_check(check,obs),"not_evaluable")
        for observed,want in (("2024-02-27","not_evaluable"),("2024-02-28","manual_review"),
                              ("2024-03-02","manual_review"),("2024-03-03","not_evaluable"),
                              ("2024-02-30","not_evaluable"),("20240302","not_evaluable")):
            when=dict(anchor_id="EVENT-A",anchor_date="2024-02-29",observed_date=observed)
            self.assertEqual(evaluate_check(check,dict(obs,time_evidence=when)),want)
            self.assertEqual(evaluate_check(check,dict(obs,time_evidence=when|{"anchor_id":"EVENT-B"})),"not_evaluable")

    def test_malformed_calendar_window_is_not_interpreted_as_no_limit(self):
        for window in (None,{"anchor_id":"A","min_day":3,"max_day":2},
                       {"anchor_id":"A","min_day":True,"max_day":2},{"min_day":0,"max_day":2},
                       {"anchor_id":"A","min_day":0,"max_day":2,"unit":"months"}):
            r,u,kw=sample();r["day_window"]=window
            with self.subTest(window=window),self.assertRaises(ValueError): compile_rule(r,u,**kw)
