"""Falsifiable, entirely fabricated tests; no competition crosswalks."""
import copy
import unittest

from protocol2proof.recall_matcher import predict


def design(label="Amber density", source="EDC"):
    prefix = "https://nest3.0/usdm-ext/"
    act = {"id": "A", "name": label, "extensionAttributes": [
        {"url": prefix + "dataSource", "valueString": source}
    ]}
    return {"study": {"id": "DEMO", "versions": [{"versionIdentifier": "1", "studyDesigns": [{
        "id": "D", "activities": [act],
        "encounters": [{"id": "E", "name": "Visit one"}, {"id": "F", "name": "Visit two"}],
        "scheduleTimelines": [
            {"id": "T1", "instances": [{"id": "I1", "encounterId": "E", "activityIds": ["A"]}]},
            {"id": "T2", "instances": [{"id": "I2", "encounterId": "F", "activityIds": ["A"]}]}]
    }]}]}}


def form(name, domain="AX", log=False, **values):
    return dict(name=name, domain=domain, is_log=log, **values)


def run(doc, forms, **cfg):
    return predict(doc, forms, study=doc["study"]["id"], version="1", **cfg)


class RecallMatcher(unittest.TestCase):
    def test_all_timelines_and_omit_unresolved_encounter(self):
        doc = design()
        forms = {"KNOWN": form("Amber density")}
        row, = run(doc, forms)
        self.assertEqual(row["cells"], ["E", "F"])
        self.assertEqual(row["activities"], ["A"])
        self.assertFalse(row["clinical_signoff"])
        self.assertEqual({p["timeline_id"] for p in row["provenance"]}, {"T1", "T2"})
        doc["study"]["versions"][0]["studyDesigns"][0]["encounters"].pop()
        self.assertEqual(run(doc, forms)[0]["cells"], ["E"])

    def test_hybrid_log_is_independent_and_explicit_log_only(self):
        doc = design()
        forms = {"KNOWN": form("Amber density", log=True)}
        self.assertEqual(run(doc, forms)[0]["cells"], ["E", "F", "LOGS"])
        self.assertEqual(run(doc, forms, log_only={"KNOWN": "rule:1"})[0]["cells"], ["LOGS"])
        with self.assertRaises(ValueError):
            run(doc, {"KNOWN": form("Amber density")}, log_only={"KNOWN": "rule:1"})

    def test_bundle_validates_citation_and_never_auto_extends(self):
        forms = {"ABC": form("Amber images"), "DEF": form("Index image lesion")}
        bundle = {"Amber density": {"members": ["DEF", "ABC"], "citation": "registry:study-independent:p4"}}
        pred = run(design(), forms, bundles=bundle)
        self.assertEqual([(r["id"], r["cells"]) for r in pred], [("ABC", ["E", "F"]), ("DEF", ["E", "F"])])
        self.assertTrue(all("registry:study-independent:p4" in r["provenance"][0]["evidence"] for r in pred))
        with self.assertRaises(ValueError):
            run(design(), forms, bundles={"Amber density": {"members": ["DEF", "Z"], "citation": "x"}})
        self.assertEqual({r["kind"] for r in run(design("Different record"), forms, bundles=bundle)}, {"proposed_new"})
        self.assertEqual(run(design(source="vendor"), forms, bundles=bundle), [])

    def test_pub_alias_and_tie_instead_of_arbitrary_choice(self):
        doc = design("Amber Densitometry")
        alias = {"Amber Densitometry": {"target": "Amber density", "citation": "enumeration:row1"}}
        row, = run(doc, {"KNOWN": form("Amber density")}, aliases=alias)
        self.assertEqual(row["id"], "KNOWN")
        self.assertEqual(row["provenance"][0]["basis"], "registry_alias")
        rows = run(doc, {"A": form("Amber density"), "B": form("Amber density")}, aliases=alias)
        self.assertEqual({r["id"] for r in rows}, {"A", "B"})
        self.assertTrue(all(not r["cells"] and r["pending"] == ["E", "F"] for r in rows))

    def test_typed_question_and_domain_filter(self):
        doc = design()
        ver = doc["study"]["versions"][0]
        ver["studyDesigns"][0]["activities"][0]["biomedicalConceptIds"] = ["C"]
        ver["biomedicalConcepts"] = [{"id":"C", "name":"Amber density", "extensionAttributes":[
            {"url":"https://nest3.0/usdm-ext/targetSdtmDomain", "valueString":"AX"}]}]
        rows = run(doc, {"NO": form("Amber density", domain="BZ"),
                         "YES": form("Amber assessment", questions=["Amber density"])})
        self.assertEqual({p["id"] for p in rows}, {"YES"})
        self.assertEqual(rows[0]["provenance"][0]["basis"], "catalogue_question")
        self.assertFalse(any(r["kind"] == "proposed_new" for r in run(doc, {"NO": form("Amber density", domain="BZ")})))

    def test_description_requires_complete_source_label_and_explicit_matching_domain(self):
        doc = design()
        ver = doc["study"]["versions"][0]
        ver["studyDesigns"][0]["activities"][0]["extensionAttributes"].append(
            {"url": "https://nest3.0/usdm-ext/targetSdtmDomain", "valueString": "AX"})
        rows = run(doc, {"D": form("Amber assessment", description="Amber density."),
                         "NEG": form("Amber catalog", description="Do not capture amber density here."),
                         "OTHER": form("Amber monitoring", description="Amber density.", domain="BZ")})
        self.assertEqual([r["id"] for r in rows], ["D"])
        self.assertEqual(rows[0]["provenance"][0]["basis"], "catalogue_exact_descriptor")

    def test_alias_does_not_erase_explicit_instrument_edition(self):
        doc = design("Amber density version 2")
        aliases = {"Amber density version 2": {"target": "Amber density version 1", "citation":"registry:row4"}}
        row, = run(doc, {"V1": form("Amber density version 1")}, aliases=aliases)
        self.assertEqual(row["cells"], [])
        self.assertEqual(row["pending"], ["E", "F"])

    def test_new_source_identity_scoped_and_never_guesses_logs(self):
        doc = design("A novel amber instrument")
        row, = run(doc, {})
        self.assertEqual(row["kind"], "proposed_new")
        self.assertEqual(row["cells"], ["E", "F"])
        self.assertEqual(row["pending"], ["LOGS"])
        other = copy.deepcopy(doc)
        other["study"]["id"] = "DIFFERENT"
        self.assertNotEqual(run(other, {})[0]["id"], row["id"])
        with self.assertRaises(ValueError):
            predict(other, {}, study="DEMO", version="1")

    def test_bare_route_and_condition_fail_closed(self):
        forms = {"KNOWN": form("Amber density")}
        self.assertEqual(run(design(source="central laboratory"), forms), [])
        self.assertEqual(run(design(source="external or EDC"), forms), [])
        self.assertEqual(run(design("Do not collect amber density"), forms), [])
        doc = design()
        doc["study"]["versions"][0]["conditions"] = [{"id":"C", "text":"Only for cohort blue",
                                                       "appliesToIds":["I2"], "contextIds":["CohortBlue"]}]
        row, = run(doc, forms)
        self.assertEqual(row["cells"], ["E"])
        self.assertEqual(row["pending"], ["F"])

    def test_epoch_and_default_edge_recorded_without_inventing_eligibility(self):
        doc = design()
        d = doc["study"]["versions"][0]["studyDesigns"][0]
        d["epochs"] = [{"id": "EP"}]
        t = d["scheduleTimelines"][0]
        second = d["scheduleTimelines"].pop()["instances"][0]
        t["instances"].append(second)
        first = t["instances"][0]
        first.update({"epochId":"EP", "defaultConditionId":"I2"})
        second.update({"epochId":"EP", "defaultConditionId":None})
        forms = {"KNOWN": form("Amber density")}
        row, = run(doc, forms)
        self.assertEqual(row["cells"], ["E", "F"])
        self.assertEqual(row["provenance"][0]["epoch_id"], "EP")
        self.assertEqual(row["provenance"][0]["default_next_instance_id"], "I2")
        for key, value in [("epochId","EP_MISSING"), ("defaultConditionId","I_MISSING"),
                           ("defaultConditionId","I1"), ("populationId","POP")]:
            altered = copy.deepcopy(doc)
            altered["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"][0]["instances"][0][key] = value
            row, = run(altered, forms)
            self.assertEqual(row["cells"], ["F"], (key, value))
            self.assertEqual(row["pending"], ["E"], (key, value))

    def test_slot_reserved_and_local_id_collision(self):
        doc = design()
        d = doc["study"]["versions"][0]["studyDesigns"][0]
        d["encounters"][0]["id"] = "LOGS"
        with self.assertRaises(ValueError):
            run(doc, {})
        doc = design()
        d = doc["study"]["versions"][0]["studyDesigns"][0]
        copy_d = copy.deepcopy(d)
        copy_d["id"] = "D2"
        doc["study"]["versions"][0]["studyDesigns"].append(copy_d)
        with self.assertRaises(ValueError):
            run(doc, {})


if __name__ == "__main__":
    unittest.main()
