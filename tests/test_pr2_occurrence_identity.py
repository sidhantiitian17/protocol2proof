"""Synthetic source-only scope and provisional identity controls."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from test_study_drafts import protocol
from protocol2proof import study_drafts as drafts


class OccurrenceIdentity(unittest.TestCase):
    def setUp(self):
        self.doc = protocol()
        self.ver = self.doc["study"]["versions"][0]
        self.design = self.ver["studyDesigns"][0]
        self.timeline = self.design["scheduleTimelines"][0]
        self.tables = {n: ([], []) for v in drafts.TABLES.values() for n in v.values()}

    def items(self):
        decisions = [{"tier":"PENDING","why":"no approved mapping","forms":["NEW:X"],"citation":None,
                      "source_activity":"fixture", "alternatives":[]} for _ in self.design["activities"]]
        with patch.object(drafts, "diagnostic_activity_report", return_value=(decisions, [])):
            return drafts.suggest(self.doc, {}, self.tables, {}, {}, study="S", version="1")[0]

    def outputs(self):
        return drafts.build(self.doc, drafts.with_state(self.items(), []), self.tables, reviewed=False)[0]

    def test_conditional_occurrences_do_not_collapse_into_definite_x(self):
        duplicate = deepcopy(self.timeline["instances"][0])
        duplicate.update(id="second", activityIds=["ACT-01"])
        self.timeline["instances"].append(duplicate)
        self.ver["conditions"] = [{"id":"only", "appliesToIds":["second"], "text":"Only in cohort Blue"}]
        before = self.items()[0]
        self.ver["conditions"][0]["text"] = "Only in cohort Red"
        after = self.items()[0]
        self.assertNotEqual(before["parts"]["conditions"], after["parts"]["conditions"])
        output = self.outputs()
        grid = next(x for x in output["Form_by_Visit"][1] if x["Source Activity IDs"] == "ACT-01")
        self.assertEqual((grid["V01"], grid["V02"]), ("MIXED", "X"))
        entries = [r for r in output["Occurrences"][1] if r["Activity ID"] == "ACT-01"]
        self.assertEqual(len(entries), 3)
        self.assertIn("cohort Red", next(r for r in entries if r["Instance ID"] == "second")["Conditions"])

    def test_population_timing_change_invalidates_but_reordering_does_not(self):
        self.design["arms"] = [{"id":"Arm-A", "description":"blue only"},{"id":"Arm-B","description":"red only"}]
        self.timeline["instances"][0]["armId"] = "Arm-A"
        t = self.timeline["timings"][0]
        t["relativeFromScheduledInstanceId"] = "SAI-01"
        a = self.items()[0]["dep_hash"]
        self.design["arms"].reverse()
        self.timeline["instances"].reverse()
        self.assertEqual(a, self.items()[0]["dep_hash"])
        self.design["arms"][1]["description"] = "new population"
        b = self.items()[0]["dep_hash"]
        self.assertNotEqual(a, b)
        t["value"] = "PT8H"
        self.assertNotEqual(b, self.items()[0]["dep_hash"])

    def test_full_activity_and_property_identity_not_suffix_or_position(self):
        other = deepcopy(self.design["activities"][1])
        other["id"]="TASK-02"
        self.design["activities"].append(other)
        def snapshot():
            return {(r["Source Activity IDs"],r["Question Text"]):(r["FormOID"],r["FieldOID"]) for r in self.outputs()["Fields"][1]}
        first=snapshot()
        self.assertIn(("ACT-02","Dizzy spells"), first)
        self.assertIn(("TASK-02","Dizzy spells"), first)
        self.assertNotEqual(first[("ACT-02","Dizzy spells")], first[("TASK-02","Dizzy spells")])
        self.ver["biomedicalConcepts"][1]["properties"].reverse()
        self.assertEqual(first,snapshot())
        self.ver["biomedicalConcepts"][1]["properties"][0]["id"]=self.ver["biomedicalConcepts"][1]["properties"][1]["id"]
        with self.assertRaises(drafts.DraftUnavailable):
            self.outputs()
