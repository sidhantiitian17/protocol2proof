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
