import copy
from pathlib import Path
import tempfile
import unittest

from protocol2proof import demo, workflow
from protocol2proof.service import compile_study


def build(version=1):
    lib = demo.library()
    return {**compile_study(demo.protocol(version), lib), "library": lib}


def choice(q, row, decision="accept", **updates):
    return dict({"build_id": q["build_id"], "family": row["family"], "row_id": row["row_id"],
            "expected_token": row["expected_token"], "reviewer": "Synthetic reviewer",
            "reason": "Compared fixture sources", "decision": decision}, **updates)


class WorkflowTest(unittest.TestCase):
    def test_queue_provides_non_approving_draft_personas_and_stable_build(self):
        study = build()
        self.assertTrue(hasattr(workflow,"ReviewStore"), "review queue is required")
        store = workflow.ReviewStore()
        q = store.queue(study)
        self.assertTrue(q["draft_only"])
        self.assertTrue(all(r["state"] == "pending" for r in q["rows"]))
        self.assertEqual(q["build_id"], store.queue(copy.deepcopy(study))["build_id"])
        for persona in q["personas"]:
            selected = store.queue(study, persona=persona)["rows"]
            self.assertTrue(selected and all(r["persona"] == persona for r in selected))

    def test_accept_persists_per_build_without_modifying_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/"review.db"
            store = workflow.ReviewStore(filename)
            study = build()
            original = copy.deepcopy(study)
            q = store.queue(study)
            r = next(r for r in q["rows"] if r["family"]=="ecrf" and not r["blockers"])
            event = store.decide(study, **choice(q,r))
            self.assertEqual("accept", event["decision"])
            store.close()
            restored = workflow.ReviewStore(filename)
            self.assertEqual([event], restored.history(study))
            self.assertEqual("accepted", next(x for x in restored.queue(study)["rows"] if x["row_id"]==r["row_id"])["state"])
            self.assertEqual(original, study)
            restored.close()

    def test_stale_token_double_click_invalid_identity_and_unknowns_fail_closed(self):
        store, study = workflow.ReviewStore(), build()
        q = store.queue(study)
        r = next(r for r in q["rows"] if not r["blockers"])
        uncertain = next(r for r in q["rows"] if r["blockers"])
        for updates, code in [({"reviewer":"   "}, "REVIEWER_REQUIRED"),
                              ({"reason":""}, "REASON_REQUIRED"),
                              ({"row_id":"no such id"}, "UNKNOWN_ROW"),
                              ({"expected_token":"stale"}, "STALE_TOKEN"),
                              ({"build_id":"other"}, "STALE_BUILD")]:
            with self.subTest(code=code), self.assertRaisesRegex(workflow.WorkflowError, code):
                store.decide(study, **choice(q,r,**updates))
        with self.assertRaisesRegex(workflow.WorkflowError, "BLOCKED"):
            store.decide(study, **choice(q,uncertain))
        store.decide(study, **choice(q,uncertain, "reject"))
        store.decide(study, **choice(q,r))
        with self.assertRaisesRegex(workflow.WorkflowError,"STALE_TOKEN"):
            store.decide(study, **choice(q,r))
        now = next(x for x in store.queue(study)["rows"] if x["family"]==r["family"] and x["row_id"]==r["row_id"])
        with self.assertRaisesRegex(workflow.WorkflowError,"DUPLICATE_DECISION"):
            store.decide(study, **choice(q,now))
        self.assertEqual(2,len(store.history(study)))

    def test_amend_carries_only_safely_unchanged_reviews_and_is_idempotent(self):
        store, old = workflow.ReviewStore(), build()
        before = store.queue(old)
        rows = [r for r in before["rows"] if r["family"]=="ecrf" and not r["blockers"]]
        for r in rows:
            store.decide(old, **choice(before, r, "reclassify", classification="Modified"))
        new = copy.deepcopy(old)
        new["study"]["version"] = "amended"
        touched = new["artifacts"]["ecrf"][0]
        touched["evidence"] += ["fixture:new-evidence"]
        result = store.amend(old, new)
        self.assertEqual([touched["id"]], [r["row_id"] for r in result["stale"]])
        self.assertEqual(len(rows)-1, len(result["preserved"]))
        q = store.queue(new)
        self.assertEqual("pending", next(r["state"] for r in q["rows"] if r["row_id"]==touched["id"]))
        store.amend(old, new)
        self.assertEqual(len(rows)-1, len(store.history(new)))
        self.assertTrue(all(r["carried_from"]==before["build_id"] for r in store.history(new)))
        self.assertEqual(len(rows), len(store.history(old)))

    def test_unknown_reviewer_classification_and_preapproved_artifacts_fail(self):
        store, study = workflow.ReviewStore(), build()
        r0 = study["artifacts"]["ecrf"][0]
        r0["review_state"] = "approved"
        q = store.queue(study)
        r = next(r for r in q["rows"] if r["row_id"]==r0["id"])
        with self.assertRaisesRegex(workflow.WorkflowError, "BLOCKED"):
            store.decide(study, **choice(q,r))
        with self.assertRaisesRegex(workflow.WorkflowError, "CLASSIFICATION"):
            store.decide(study, **choice(q,r,"reclassify",classification="Clinically approved"))

    def test_review_preview_and_form_collation_bind_actual_library_contributors(self):
        store, old = workflow.ReviewStore(), build()
        q = store.queue(old)
        r = next(x for x in q["rows"] if x["family"] == "collation")
        self.assertEqual(old["artifacts"]["collation"][0],r.get("preview"))
        store.decide(old,**choice(q,r))
        new = copy.deepcopy(old)
        new["library"]["collection"][0]["evidence"].append("fixture:library/revision/B")
        result = store.amend(old,new)
        self.assertEqual([r["row_id"]],[x["row_id"] for x in result["stale"]])
        self.assertEqual([],store.history(new))

    def test_amend_does_not_treat_cross_study_reuse_as_human_approval(self):
        store, old = workflow.ReviewStore(), build()
        new = copy.deepcopy(old)
        new["study"]["study_id"] = "OTHER"
        with self.assertRaisesRegex(workflow.WorkflowError,"DIFFERENT_STUDY"):
            store.amend(old,new)

    def test_queue_hashes_full_build_once_for_many_unresolved_rows(self):
        from unittest.mock import patch
        source = build()
        # Independent synthetic, intentionally unresolved rows; never real protocols.
        template = source["artifacts"]["dta"][-1]
        source["artifacts"]["dta"].extend(
            dict(template, id=f"UNRESOLVED:{n}", classification=None) for n in range(160)
        )
        full_hashes = []
        real_hash = workflow._hash
        def count_full_envelopes(value):
            if isinstance(value, dict) and "ledger" in value and "artifacts" in value:
                full_hashes.append(1)
            return real_hash(value)
        with patch.object(workflow, "_hash", side_effect=count_full_envelopes):
            q = workflow.ReviewStore().queue(source)
        self.assertGreaterEqual(sum(bool(r["blockers"]) for r in q["rows"]),160)
        self.assertEqual(1,len(full_hashes))
