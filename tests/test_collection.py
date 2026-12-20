import unittest

from protocol2proof.collection import build_collection


def obligation(**overrides):
    row = dict(id="o1", activity_id="a1", concept_id="C17649", concept="Indigo index",
               specimen="serum", unit="u/L", domain="LB", test_code="INDIGO",
               route="EDC", encounter_id="v1", visit_label="Day 1", target_day=1,
               evidence=["protocol:p3"])
    return dict(row, **overrides)


def item(**overrides):
    row = dict(id="lib1", concept="Indigo index", specimen="serum", unit="u/L",
               domain="LB", test_code="INDIGO", route="EDC", form_oid="F.COLOR",
               field_oid="F.INDIGO", question="Indigo index value?", cdash_variable="LBORRES",
               sdtm_target="LB.LBORRES", is_log=False, library_level="sponsor",
               evidence=["library:row8"])
    return dict(row, **overrides)


def build(obs=None, items=None):
    return build_collection({"study_id": "S42", "version": "1", "obligations":
                             [obligation()] if obs is None else obs},
                            {"collection": [item()] if items is None else items})


class CollectionTests(unittest.TestCase):
    def test_exact_match_reuses_one_library_item_for_both_outputs(self):
        outputs = build()
        for name in ("ecrf", "cdash"):
            row, = outputs[name]
            self.assertEqual(("Reused", "pending", ["o1"]),
                             (row["classification"], row["review_state"], row["obligation_ids"]))
            self.assertEqual({"protocol:p3", "library:row8"}, set(row["evidence"]))
            self.assertEqual(("F.COLOR", "F.INDIGO"), (row["form_oid"], row["field_oid"]))
        self.assertEqual(outputs["cdash"][0]["sdtm_target"], "LB.LBORRES")
        self.assertEqual(outputs["collation"][0]["form_oid"], "F.COLOR")
