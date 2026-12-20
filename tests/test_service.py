"""Tests cross-stage data flow without implying independent clinical validation."""
import unittest
from protocol2proof import service
from protocol2proof import demo


def stages():
    ledger = {"study_id":"demo","version":"1","obligations":[],"warnings":["source caution"]}
    log = []
    def stage(name, result):
        def invoke(*args):
            log.append((name, args))
            return result
        return invoke
    return (service.Stages(stage("ingest",ledger),
        stage("collection",{"ecrf":[{"id":"E"}],"warnings":["collection caution"]}),
        stage("downstream",{"dta":[{"id":"D"}],"warnings":["downstream caution"]}),
        stage("verify",{"ok":False,"issues":["incomplete"],"draft_only":True}),
        stage("compare",{"counts":{"modified":7}})), log)


class ServiceTests(unittest.TestCase):
    def test_compile_passes_evidence_and_preserves_unresolved_results(self):
        ops, log = stages()
        p, lib = {"study":{}}, {"collection":[]}
        result = service.compile_study(p, lib, stages=ops)
        self.assertEqual(["ingest","collection","downstream","verify"], [s for s,_ in log])
        self.assertEqual((p,),log[0][1])
        self.assertEqual((result["study"],lib),log[1][1])
        self.assertEqual([{"id":"E"}],log[2][1][1]["ecrf"])
        self.assertEqual(["source caution","collection caution","downstream caution"],result["artifacts"]["warnings"])
        self.assertEqual((result["study"],{k:v for k,v in result["artifacts"].items() if k!="warnings"}),log[-1][1])
        self.assertEqual(False,result["verification"]["ok"])
        self.assertIsNone(result["comparison"])
    def test_demo_compares_separate_compiled_envelopes(self):
        ops, log = stages()
        got = service.compile_demo(2, stages=ops)
        self.assertEqual(2, sum(s=="verify" for s,_ in log))
        old, new = log[-1][1]
        self.assertIn("ledger",old)
        self.assertIn("artifacts",new)
        self.assertNotIn("warnings",new["artifacts"])
        self.assertEqual({"counts":{"modified":7}},got["comparison"])
    def test_demo_is_reproducible_synthetic_and_cross_study_is_distinct(self):
        a=demo.protocol(1); other=demo.protocol(1,study_id="SYNTH-ALT")
        self.assertNotEqual(a["study"]["id"],other["study"]["id"])
        self.assertNotEqual(a,demo.protocol(2))
        a.clear()
        self.assertIn("study",demo.protocol(1))
        self.assertTrue(demo.library()["collection"])
        with self.assertRaises(ValueError):
            demo.protocol(3)

class SeparateStudyTests(unittest.TestCase):
    def test_separate_fixture_is_not_just_a_renamed_version(self):
        other = demo.other_protocol()
        primary = demo.protocol(1)
        self.assertNotEqual(primary["study"]["id"], other["study"]["id"])
        a = primary["study"]["versions"][0]; b = other["study"]["versions"][0]
        self.assertNotEqual(a["studyDesigns"][0]["scheduleTimelines"],b["studyDesigns"][0]["scheduleTimelines"])
        self.assertNotEqual(a["biomedicalConcepts"],b["biomedicalConcepts"])

class IntegratedDemoTests(unittest.TestCase):
    def test_compiler_families_review_and_amendment_against_actual_modules(self):
        # A feature-only checkout lacks sibling implementations; never silently
        # skip tests in a merged checkout merely because a module fails to import.
        from importlib.util import find_spec
        required = ("ingest","collection","downstream","review")
        missing = [name for name in required if find_spec(f"protocol2proof.{name}") is None]
        if missing:
            self.skipTest("requires other feature branches: " + ", ".join(missing))
        before = service.compile_demo(1)
        after = service.compile_demo(2)
        self.assertEqual((4,5),tuple(len(s["study"]["obligations"]) for s in (before,after)))
        for result in (before,after):
            self.assertEqual([],result["verification"]["issues"])
            self.assertTrue(result["verification"]["draft_only"])
            self.assertTrue(all(result["artifacts"][k] for k in service.FAMILIES))
            dta=result["artifacts"]["dta"]
            self.assertEqual(1,sum(r["vendor_code"] is None and r["review_state"]=="pending" for r in dta))
        for key in ("added","modified","unchanged"):
            self.assertGreater(after["comparison"]["counts"][key],0)
        # Separate study uses a distinct design, not a cloned ledger with a new ID.
        other = service.compile_study(demo.other_protocol(),demo.library())
        self.assertNotEqual(other["study"]["study_id"],before["study"]["study_id"])
        self.assertTrue({r["id"] for r in other["study"]["obligations"]}.isdisjoint(
                        {r["id"] for r in before["study"]["obligations"]}))
