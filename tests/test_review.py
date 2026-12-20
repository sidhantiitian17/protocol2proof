import copy
import unittest

from protocol2proof import review


def ledger(route="both"):
    return {"study_id": "S1", "version": "1", "obligations": [
        {"id": "o1", "route": route, "visit_label": "Visit 1", "concept": "Pulse",
         "unit": "bpm", "evidence": ["Sheet1!B2"]}
    ]}


def row(name="r1"):
    return {"id": name, "obligation_ids": ["o1"], "visit_label": "Visit 1",
            "evidence": ["Sheet1!B2"], "classification": "New", "review_state": "pending"}


def artifacts():
    return {family: [row(family + "-1")] for family in ("ecrf", "cdash", "collation", "dta")}


def build():
    return {**ledger(), "ledger": ledger(), "artifacts": artifacts()}


class VerificationTests(unittest.TestCase):
    def test_deleted_required_family_is_not_verified_by_survivors(self):
        data = artifacts()
        del data["dta"]
        result = review.verify(ledger(), data)
        self.assertFalse(result["ok"])
        self.assertIn(("MISSING_ARTIFACT", "dta", "o1"), [
            (x["code"], x["family"], x["obligation_id"]) for x in result["issues"]])

    def test_draft_pass_is_not_approval(self):
        result = review.verify(ledger(), artifacts())
        self.assertTrue(result["ok"])
        self.assertTrue(result["draft_only"])

    def test_orphan_wrong_route_and_bad_evidence_are_reported(self):
        data = artifacts()
        data["reports"] = [dict(row("orphan"), obligation_ids=["nonexistent"])]
        data["cdash"][0]["evidence"] = []
        codes = {x["code"] for x in review.verify(ledger("EDC"), data)["issues"]}
        self.assertTrue({"ORPHAN_OBLIGATION", "WRONG_ROUTE", "MISSING_EVIDENCE"} <= codes)

    def test_wrong_generated_value_vs_valid_source_amendment(self):
        data = artifacts()
        data["ecrf"][0]["unit"] = "kg"
        self.assertIn("SEMANTIC_MISMATCH", {x["code"] for x in review.verify(ledger(), data)["issues"]})
        amended = ledger()
        amended["obligations"][0]["unit"] = "kg"
        self.assertTrue(review.verify(amended, data)["ok"])

    def test_flat_unknown_route_never_approved(self):
        data = {"reports": [dict(row(), review_state="approved")]}
        codes = {x["code"] for x in review.verify(ledger("unknown"), data)["issues"]}
        self.assertTrue({"UNRESOLVED_ROUTE", "UNVERIFIED_APPROVAL"} <= codes)
