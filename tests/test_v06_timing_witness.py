from dataclasses import replace
import unittest
from protocol2proof import demo, service
from protocol2proof.ingest import load_protocol

def build(raw, corrupt=None):
    ops=service._production_stages(demo.library(),raw)
    def ingest(p):
        led=load_protocol(p)
        for ob in led["obligations"]:
            if ob["encounter_id"]=="follow" and corrupt:
                ob.update(corrupt)
        return led
    return service.compile_study(raw,demo.library(),stages=replace(ops,ingest=ingest))

def mismatch(b):
    return {i.get("field") for i in b["verification"]["issues"] if i["code"]=="SOURCE_VALUE_MISMATCH"}

def timing(p):
    return p["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"][0]["timings"][0]

class Witness(unittest.TestCase):
    def test_bad_consistent_ingest_does_not_verify(self):
        b=build(demo.protocol(),dict(target_day=10015,window_before=3,window_after=4))
        self.assertFalse(b["verification"]["ok"])
        self.assertEqual({"target_day","window_before","window_after"},mismatch(b))
        envelope=service._envelope(b,demo.library())
        self.assertEqual(mismatch(b),{i["field"] for i in envelope["raw_evidence_issues"]})

    def test_real_timing_change_is_supported(self):
        p=demo.protocol(); timing(p).update(value="P20D",windowLower="P3D",windowUpper="P4D")
        b=build(p)
        self.assertTrue(b["verification"]["ok"],b["verification"]["issues"])
        self.assertEqual({"verified":2,"partial":2,"not_evaluated":0},b["verification"]["source_timing"])

    def test_conflicting_named_and_relative_day_has_no_numeric_witness(self):
        p=demo.protocol(); timing(p)["valueLabel"]="Day 50"
        b=build(p,dict(target_day=50))
        self.assertIn("target_day",mismatch(b))

    def test_unknown_anchor_cannot_manufacture_numeric_day(self):
        p=demo.protocol(); timing(p)["relativeToScheduledInstanceId"]="missing"
        b=build(p,dict(target_day=15)); self.assertIn("target_day",mismatch(b))
