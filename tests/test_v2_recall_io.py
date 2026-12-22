import unittest
from unittest.mock import patch

class V2ReviewIO(unittest.TestCase):
    def test_typed_fields_preserved_with_catalogue_evidence(self):
        from protocol2proof.recall_dev import _Kit
        rows=[
            ("Forms",{"FormOID":"F","FormName":"Surface temperature","IsLog":"No"},"src#Forms!2"),
            ("Fields",{"FormOID":"F","FieldOID":"A","Question Text":"Surface temperature","Short Question Text":"Temperature","Data Type":"float",
                       "SDTM Target Domain":"VS","Annotation":"derived; read-only on the form"},"src#Fields!8")]
        with patch("protocol2proof.recall_dev._read_workbook",return_value=iter(rows)),patch.object(_Kit,"_raw",return_value=b"synthetic"):
            actual=_Kit.__new__(_Kit).library()
        field=actual["F"]["fields"][0]
        self.assertEqual((field["id"],field["question"],field["short_question"],field["datatype"],field["domain"],field["role"]),
                         ("A","Surface temperature","Temperature","float","VS","derived_read_only"))
        self.assertIn("src#Fields!8",field["evidence"])

    def test_default_is_not_v2_and_ablations_are_explicit(self):
        from protocol2proof.recall_dev import matcher_settings
        self.assertEqual(matcher_settings(False,()),{})
        with self.assertRaises(ValueError):matcher_settings(False,["lab_route"])
        with self.assertRaises(ValueError):matcher_settings(True,["unknown"])
        self.assertEqual(matcher_settings(True,["field_coverage"])["v2_components"],frozenset(["lab_route","lesion_bundle"]))

class ResearchFlagTest(unittest.TestCase):
    def test_research_profile_independent_of_production_and_guarded_selector(self):
        from protocol2proof.recall_dev import parse_matcher_mode
        self.assertEqual(parse_matcher_mode(False,False), "v0.14_review")
        self.assertEqual(parse_matcher_mode(False,True), "research_nominations")
        self.assertEqual(parse_matcher_mode(True,False), "guarded_field_review_v2")
        with self.assertRaises(ValueError):parse_matcher_mode(True,True)

class ExplicitResearchPolicyTest(unittest.TestCase):
    def test_read_only_cited_configuration_is_never_inferred_from_gold(self):
        from protocol2proof.recall_dev import parse_research_policy, canonical, digest
        blob=canonical(dict(profile="research-review-policy/1",log_only={"SYNLOG":"synthetic policy note v1, item 4"}))
        self.assertEqual(parse_research_policy(blob,digest(blob)),{"SYNLOG":"synthetic policy note v1, item 4"})
        with self.assertRaises(ValueError):parse_research_policy(blob,"0"*64)
        for policy in ({"SYNLOG":""},["SYNLOG"],{"":"missing ID"}):
            raw=canonical(dict(profile="research-review-policy/1",log_only=policy))
            with self.assertRaises(ValueError):parse_research_policy(raw,digest(raw))
