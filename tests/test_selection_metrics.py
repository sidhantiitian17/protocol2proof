import unittest

from protocol2proof.selection_metrics import score_study

class SelectionMetricsTest(unittest.TestCase):
    def test_reference_and_clinical_axes_are_independent(self):
        result = score_study({"a","b","c","d"}, {"a","b","c"},
                             {"a":.9,"d":.4}, {"b":"source:section-1"}, [.8])
        self.assertEqual(result["reference_recall"]["numerator"], 1)
        self.assertEqual(result["reference_recall"]["denominator"], 3)
        self.assertEqual(result["reference_precision"]["denominator"], 2)
        self.assertEqual(result["coverage"]["denominator"], 4)
        self.assertEqual(result["reference_misses"], {"cited_pending":1,"silent":1})
        self.assertEqual(result["clinical_judgments"]["unadjudicated"],4)
        self.assertEqual(result["selection_curve"][0]["retained"],1)
        self.assertEqual(result["selection_curve"][0]["reference_recall"]["denominator"],3)

    def test_empty_or_invalid(self):
        self.assertIsNone(score_study(set(),set(),{}, {}, [])["coverage"]["fraction"])
        for emitted,pending in [({"a":float("nan")},{}),({"a":1},{"a":"p"}),({},{"a":" "}),({"b":1},{})]:
            with self.assertRaises(ValueError):
                score_study({"a"},{"a"},emitted,pending,[])

    def test_manifest_pinned_scoring_has_no_row_data_and_fails_tampering(self):
        from protocol2proof.selection_metrics import score_manifest, manifest_digest
        record = {"studies":[{"study":"fiction-1","version":"v1","universe":["A","B","C"],
                  "reference":["A","B"],"emitted":{"C":0.2},
                  "citationIndex":["doc#7"],"pending":{"B":{"reason":"context absent","citation":"doc#7"}}}],
                  "thresholds":[0.1,0.3]}
        pin = manifest_digest(record)
        summary = score_manifest(record,pin)
        self.assertEqual(summary["manifest_sha256"],pin)
        out = summary["studies"][0]
        self.assertEqual(out["study"],"fiction-1")
        self.assertEqual(out["reference_misses"],{"cited_pending":1,"silent":1})
        self.assertEqual(out["selection_curve"][1]["reference_precision"]["fraction"],None)
        record["studies"][0]["pending"]["B"]["citation"]="invented"
        for sha in (pin,manifest_digest(record)):
            with self.assertRaises(ValueError):
                score_manifest(record,sha)

    def test_duplicates_disallowed_and_empty_intervals_remain_null(self):
        from protocol2proof.selection_metrics import score_manifest, manifest_digest
        record={"studies":[{"study":"x","version":"1","universe":["id","id"],"reference":[],
                  "citationIndex":[],"emitted":{},"pending":{}}],"thresholds":[]}
        with self.assertRaises(ValueError):
            score_manifest(record,manifest_digest(record))
