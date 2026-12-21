from copy import deepcopy
import unittest
from protocol2proof.service import StudyCatalog,FAMILIES


class StudyComparison(unittest.TestCase):
    def setUp(self):
        self.c = StudyCatalog()

    def test_routed_counts_not_semantic_equivalence(self):
        r=self.c.compare("lantern","1","orbit","1")["study_profile_comparison"]
        self.assertEqual(4, r["left"]["obligations"])
        self.assertEqual(2, r["right"]["obligations"])
        self.assertEqual({"edc":2,"vendor":2},r["left"]["routes"])
        self.assertEqual(-2, r["artifact_deltas"]["edit_checks"])
        self.assertEqual(set(FAMILIES),set(r["artifact_deltas"]))
        self.assertFalse(r["approval_transfer"])
        self.assertFalse(r["clinical_equivalence"])
        self.assertEqual(4,r["left"]["families"]["edit_checks"]["witness_linked"])

    def test_reference_does_not_prove_scope_or_clinical_correctness(self):
        from protocol2proof.study_comparison import compare_profiles
        left=deepcopy(self.c.build("lantern","1"));right=self.c.build("orbit","1")
        left["ledger"]["source_coordinates"]={}
        left["artifacts"]["edit_checks"][0]["obligation_ids"]=["not-a-source"]
        a=compare_profiles(left,right)
        self.assertEqual(0,a["left"]["families"]["edit_checks"]["witness_linked"])
        self.assertEqual(4,a["left"]["families"]["edit_checks"]["total"])
        with self.assertRaises(ValueError): compare_profiles(left,left)

    def test_order_invariance_reverse_delta_and_no_data_diff(self):
        from protocol2proof.study_comparison import compare_profiles
        left=deepcopy(self.c.build("lantern","1"));right=self.c.build("orbit","1")
        ref=compare_profiles(left,right)
        left["ledger"]["obligations"].reverse()
        for rows in left["artifacts"].values():rows.reverse()
        self.assertEqual(ref,compare_profiles(left,right))
        self.assertEqual({k:-v for k,v in ref["artifact_deltas"].items()},compare_profiles(right,left)["artifact_deltas"])
        del left["artifacts"]["dmp"]
        self.assertIsNone(compare_profiles(left,right)["artifact_deltas"]["dmp"])
