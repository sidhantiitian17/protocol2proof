"""All examples are invented software fixtures; no sponsor source material."""
import copy
import unittest

from protocol2proof.ingest import load_protocol


def ext(key, value):
    return {"url": "https://nest3.0/usdm-ext/" + key, "valueString": value}


def example():
    concepts = [
        {"id": cid, "name": name, "extensionAttributes": [
            ext("targetSdtmDomain", "ZZ"), ext("proposedTestCode", cid.upper()),
            ext("specimen", "sample"), ext("protocolUnit", "points")]}
        for cid, name in [("c1", "Score one"), ("c2", "Score two")]]
    design = {"id": "d", "activities": [
        {"id": "a", "name": "Scores", "description": "Collect scores.",
         "biomedicalConceptIds": ["c1", "c2"],
         "extensionAttributes": [ext("dataSource", "EDC; external vendor")]},
        {"id": "log", "name": "Review log", "biomedicalConceptIds": []}],
        "encounters": [{"id": "e", "label": "First visit",
                        "extensionAttributes": [ext("nominalStudyDay", "1")]}],
        "scheduleTimelines": [{"id": "t", "instances": [
            {"id": "i", "encounterId": "e", "activityIds": ["a", "log"]}]}]}
    return {"study": {"id": "study-A", "versions": [{"versionIdentifier": "1.0",
        "biomedicalConcepts": concepts, "studyDesigns": [design], "conditions": [
            {"id": "co", "text": "Only if applicable", "appliesToIds": ["a"]}]}]}}


class LedgerTests(unittest.TestCase):
    def test_one_obligation_per_scheduled_concept_and_untagged_log(self):
        p = example()
        got = load_protocol(p)
        self.assertEqual((got["study_id"], got["version"]), ("study-A", "1.0"))
        rows = got["obligations"]
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["concept_id"] for r in rows}, {"c1", "c2", None})
        r = next(r for r in rows if r["concept_id"] == "c2")
        self.assertEqual((r["concept"], r["test_code"], r["domain"], r["unit"],
                          r["specimen"]), ("Score two", "C2", "ZZ", "points", "sample"))
        self.assertEqual((r["route"], r["source"], r["condition"], r["target_day"]),
                         ("both", "EDC; external vendor", "Only if applicable", 1))
        self.assertEqual(next(r for r in rows if r["activity_id"] == "log")["route"], "unknown")
        for row in rows:
            self.assertTrue(row["evidence"])
            for pointer in row["evidence"]:
                node = p
                for token in pointer.removeprefix("/").split("/"):
                    node = node[int(token)] if isinstance(node, list) else node[token]

    def test_identity_survives_amendment_and_is_scoped_to_study(self):
        p = example()
        ids = lambda doc: {r["id"] for r in load_protocol(doc)["obligations"]}
        old = ids(p)
        p["study"]["versions"][0]["versionIdentifier"] = "2.0"
        p["study"]["versions"][0]["biomedicalConcepts"].reverse()
        self.assertEqual(ids(p), old)
        p["study"]["id"] = "study-B"
        self.assertTrue(ids(p).isdisjoint(old))

    def test_anchor_relative_window_and_unscheduled_log(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        t = d["scheduleTimelines"][0]
        d["encounters"].append({"id": "next", "label": "Later", "scheduledAtId": "tim"})
        d["encounters"].append({"id": "event", "label": "When needed", "description": "On request"})
        t["instances"] += [{"id": "i2", "encounterId": "next", "activityIds": ["a"]},
                           {"id": "i3", "encounterId": "event", "activityIds": ["a"]}]
        t["timings"] = [{"id": "tim", "relativeFromScheduledInstanceId": "i2",
                         "relativeToScheduledInstanceId": "i", "type": {"decode": "After"},
                         "value": "P4D", "windowLower": "P1D", "windowUpper": "P2D"}]
        d["activities"] += [{"id": "log2", "name": "A rolling log"}]
        got = load_protocol(p)
        rows = got["obligations"]
        timed = next(r for r in rows if r["encounter_id"] == "next")
        self.assertEqual((timed["target_day"], timed["window_before"], timed["window_after"]), (5, 1, 2))
        self.assertIn("/study/versions/0/studyDesigns/0/scheduleTimelines/0/timings/0", timed["evidence"])
        event = next(r for r in rows if r["encounter_id"] == "event")
        self.assertIsNone(event["target_day"])
        self.assertEqual(event["timing_description"], "On request")
        log = next(r for r in rows if r["activity_id"] == "log2")
        self.assertIsNone(log["encounter_id"])
        self.assertIsNone(log["target_day"])

    def test_relative_before_and_unresolved_anchor(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        d["encounters"][0]["extensionAttributes"] = [ext("nominalStudyDay", "20")]
        d["encounters"].append({"id": "prior", "scheduledAtId": "when"})
        t = d["scheduleTimelines"][0]
        t["instances"].append({"id": "prior-instance", "encounterId": "prior", "activityIds": ["a"]})
        t["timings"] = [{"id": "when", "type": {"decode": "Before"}, "value": "P4D",
                         "relativeFromScheduledInstanceId": "prior-instance", "relativeToScheduledInstanceId": "i"}]
        target = lambda: next(r["target_day"] for r in load_protocol(p)["obligations"]
                              if r["encounter_id"] == "prior")
        self.assertEqual(target(), 16)
        t["timings"][0]["relativeToScheduledInstanceId"] = "ghost"
        self.assertIsNone(target())
        self.assertTrue(load_protocol(p)["warnings"])

    def test_unknown_reference_and_duplicate_scope_do_not_false_match(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        d["activities"][0]["biomedicalConceptIds"] = ["missing"]
        got = load_protocol(p)
        self.assertIsNone(got["obligations"][0]["domain"])
        self.assertTrue(any("missing" in w for w in got["warnings"]))
        d["activities"].append(copy.deepcopy(d["activities"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_protocol(p)

    def test_untrusted_extension_namespace_does_not_choose_route(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        d["activities"][0]["extensionAttributes"][0]["url"] = "https://elsewhere/dataSource"
        self.assertEqual(load_protocol(p)["obligations"][0]["route"], "unknown")

    def test_conditional_source_split_requires_review_not_both_routes_everywhere(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        src = "Type A: external vendor; Type B: EDC"
        d["activities"][0]["extensionAttributes"] = [ext("dataSource", src)]
        got = load_protocol(p)
        row = got["obligations"][0]
        self.assertEqual((row["source"], row["route"]), (src, "unknown"))
        self.assertTrue(any("route" in w for w in got["warnings"]))

    def test_unmatched_condition_does_not_disappear_without_a_warning(self):
        p = example()
        p["study"]["versions"][0]["conditions"][0]["appliesToIds"] = ["not-here"]
        got = load_protocol(p)
        self.assertTrue(any("not-here" in w for w in got["warnings"]))
        self.assertTrue(all(not r["condition"] for r in got["obligations"]))

    def test_duplicate_reference_and_nonlist_rejected(self):
        p = example()
        d = p["study"]["versions"][0]["studyDesigns"][0]
        d["activities"][0]["biomedicalConceptIds"] = ["c1", "c1"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            load_protocol(p)
        d["activities"][0]["biomedicalConceptIds"] = "c1"
        with self.assertRaisesRegex(ValueError, "array"):
            load_protocol(p)

    def test_no_schedules_or_activities_is_not_a_successful_empty_study(self):
        p = example()
        p["study"]["versions"][0]["studyDesigns"] = []
        with self.assertRaisesRegex(ValueError, "obligation"):
            load_protocol(p)
