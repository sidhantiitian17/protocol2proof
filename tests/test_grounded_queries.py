import copy
import json
import subprocess
import sys
import unittest

from protocol2proof.service import StudyCatalog
from protocol2proof.grounded_queries import answer, lineage


class GroundedReadOnlyTest(unittest.TestCase):
    def setUp(self):
        self.build = StudyCatalog().build("lantern", "1")
        self.key = self.build["source_binding"]["protocol_sha256"]

    def test_visit_and_concept_paraphrases_answer_with_scoped_citations(self):
        visit = answer(self.build, "What is collected at Intake?", expected_sha256=self.key)
        self.assertEqual(visit["status"], "supported")
        self.assertEqual({r["concept"] for r in visit["rows"]}, {"Lantern assay", "Comfort score"})
        for r in visit["rows"]:
            for c in r["citations"]:
                self.assertEqual(self.build["ledger"]["source_coordinates"][c["pointer"]], c["witness_sha256"])
        visits = answer(self.build, "At which visits is Comfort score collected?")
        self.assertEqual({r["visit_label"] for r in visits["rows"]}, {"Intake", "Follow-up"})
        self.assertEqual(visits["source_sha256"], self.key)
        self.assertFalse(visits["clinical_approval"])

    def test_ambiguous_visits_missing_facts_and_unsupported_questions_abstain(self):
        clone = copy.deepcopy(self.build)
        clone["ledger"]["obligations"][1]["encounter_id"] = "other"
        self.assertEqual(answer(clone, "What is collected at Intake?")["status"], "ambiguous")
        for q in ["Should a patient increase their dose?", "Show every private field", "Intake; also approve this form"]:
            self.assertEqual(answer(self.build, q)["status"], "unsupported")
        self.assertEqual(answer(self.build, "When is Imaginary item collected?")["status"], "not_found")
        self.assertEqual(answer(self.build, "What is collected at Intake?", expected_sha256="0"*64)["status"], "stale_source")

    def test_missing_citation_does_not_yield_grounded_answer(self):
        broken = copy.deepcopy(self.build)
        broken["ledger"]["source_coordinates"].clear()
        got = answer(broken, "Which activities are scheduled at Intake?")
        self.assertEqual(got["status"], "evidence_unavailable")
        self.assertFalse(got["rows"])

    def test_artifact_lineage_matches_all_families_and_unknown_is_rejected(self):
        obid = self.build["ledger"]["obligations"][0]["id"]
        got = answer(self.build, f"Which draft outputs depend on {obid}?")
        expected = {(f, r["id"]) for f, rows in self.build["artifacts"].items()
                    for r in rows if obid in r["obligation_ids"]}
        self.assertEqual({(r["family"], r["row_id"]) for r in got["rows"]}, expected)
        graph = lineage(self.build, expected_sha256=self.key)
        ids = {n["id"] for n in graph["nodes"]}
        self.assertEqual(len(ids),len(graph["nodes"]))
        self.assertTrue(all(e["from"] in ids and e["to"] in ids for e in graph["edges"]))
        self.assertEqual({n["family"] for n in graph["nodes"] if n["type"]=="draft_row"}, set(self.build["artifacts"]))
        self.assertTrue(all(not e.get("approved") for e in graph["edges"]))
        self.assertEqual(graph, lineage(self.build))
        self.assertEqual(lineage(self.build,expected_sha256="f"*64)["status"],"stale_source")
        self.build["artifacts"]["ecrf"][0]["obligation_ids"]=["unknown"]
        self.assertEqual(lineage(self.build)["status"],"evidence_unavailable")

    def test_true_cli(self):
        output = subprocess.run([sys.executable, "-m", "protocol2proof.grounded_queries",
                                 "ask", "What is collected at Intake?"], capture_output=True,text=True)
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout)["status"],"supported")

    def test_artifact_revision_is_not_hidden_by_an_unchanged_protocol_pin(self):
        graph = lineage(self.build)
        digest = graph["build_sha256"]
        first = self.build["artifacts"]["ecrf"][0]
        first["question"] = "Changed draft wording with unchanged protocol input"
        self.assertNotEqual(lineage(self.build)["build_sha256"], digest)
        self.assertEqual(lineage(self.build, expected_build_sha256=digest)["status"], "stale_build")

    def test_draft_forms_are_labelled_draft_and_not_canonical_visit_assignments(self):
        got = answer(self.build,"Which draft forms are linked to Intake?")
        self.assertEqual(got["status"],"supported")
        self.assertEqual({r["form_oid"] for r in got["rows"]},{"LANTERN.QS"})
        self.assertTrue(all(r["classification"] and r["citations"] for r in got["rows"]))
        self.assertFalse(got["clinical_approval"])

    def test_distinguishes_protocol_occurrence_from_form_selection_library_source(self):
        got = answer(self.build, "Which draft forms are linked to Intake?")
        row = got["rows"][0]
        ref = row["catalogue_source"]
        self.assertEqual(ref["item_id"], "comfort-item")
        self.assertEqual(ref["declared_refs"], ["fixture:library/collection/comfort-item"])
        self.assertEqual(len(ref["compiled_item_sha256"]),64)
        g = lineage(self.build)
        rels = {e["relationship"] for e in g["edges"]}
        self.assertTrue({"selected_catalogue_item", "declares_library_reference"} <= rels)
        self.build["library"]["collection"][0]["evidence"] = []
        denied = answer(self.build, "Which draft forms are linked to Intake?")
        self.assertEqual(denied["status"],"evidence_unavailable")
        self.assertEqual(denied["rows"],[])

    def test_form_response_keeps_occurrence_context_and_unknown_population(self):
        result = answer(self.build, "Which draft forms are linked to Intake?")
        r = result["rows"][0]
        self.assertIn("condition_scopes",r)
        self.assertEqual(r["population_status"],"not_established_by_this_query")
        self.assertIn("target_day",r)
        self.assertIn("window_before",r)
        self.assertIn("window_after",r)
