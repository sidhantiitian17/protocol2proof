import unittest

from protocol2proof.candidate_matrix import build_candidate_matrix, build_candidate_decision_trace
from test_candidate_matrix import fixture


class JointActivityTest(unittest.TestCase):
    def setUp(self):
        ob, a = fixture()
        self.ob = dict(ob, activity_name="Amber Density and Violet Velocity (including sample weight)",
                       domain="A", evidence=["protocol:activity", "protocol:visit"])
        self.a = dict(a, form_domain="A")
        self.b = dict(a, form_oid="B", form_name="Violet Velocity", form_keywords="", form_domain="B",
                      evidence=["catalogue:violet"])
        self.ctx = {"study_id":"DEMO","version":"1"}

    def build(self, ob=None, forms=None):
        return build_candidate_matrix(dict(self.ctx, obligations=[ob or self.ob]),
                                      {"collection": forms or [self.a,self.b]})["rows"]

    def test_joint_names_are_independent_occurrence_witnesses_not_concept_assignments(self):
        rows = self.build()
        self.assertEqual([(r["form_oid"],r["encounter_id"]) for r in rows], [("B","E"),("F","E")])
        w, = rows[0]["witnesses"]
        self.assertEqual(w["identity_scope"],"activity_clause_only")
        self.assertEqual(w["source_clause"],"Violet Velocity")
        self.assertEqual(w["obligation_id"],"O")
        self.assertTrue({"protocol:activity","protocol:visit","catalogue:violet"} <= set(w["evidence"]))
        self.assertFalse(rows[0]["clinical_signoff"])
        self.assertEqual(rows[0]["review_state"],"pending")
        trace = build_candidate_decision_trace(dict(self.ctx, obligations=[self.ob]), {"collection":[self.a,self.b]})
        self.assertNotIn(("B","E"),[(r["form_oid"],r["encounter_id"]) for r in trace["rows"]])

    def test_independent_anchor_positive_conjunction_and_matching_scope_required(self):
        for changed in [
            {"concept":"Other measurement"},
            {"activity_name":"Amber Density or Violet Velocity"},
            {"activity_name":"Amber Density and Violet Velocity (if applicable)"},
            {"activity_name":"Amber Density and comparison with Violet Velocity"},
            {"activity_name":"Amber Density (including Violet Velocity)"},
            {"activity_name":"Amber Density and Violet Velocity at follow-up only"},
            {"description":"Do not record Violet Velocity"},
            {"description":"Collect Amber Density at this visit. Violet Velocity is collected separately at exit."},
            {"description":"Violet Velocity is optional at this visit."},
            {"description":"Defer Violet Velocity until Week 8."},
            {"description":"Violet Velocity collection has been discontinued."},
            {"condition":"Violet Velocity at discharge"},
            {"condition_scopes":[{"text":"Violet Velocity at discharge","evidence":["p:c"]}]},
            {"activity_name":"Amber Density and Violet Velocity (including only if positive)"},
            {"route":"vendor"},
        ]:
            self.assertNotIn("B",{r["form_oid"] for r in self.build(dict(self.ob,**changed))},changed)
        for rows in [[self.a, self.b, dict(self.b, form_oid="B2")],
                     [self.a, dict(self.b, encounter_ids=["NO"])],
                     [self.a, dict(self.b, concept_id="C")],
                     [self.a, dict(self.b, condition="restricted")],
                     [self.a, dict(self.b, route="vendor")]]:
            self.assertNotIn("B",{r["form_oid"] for r in self.build(forms=rows)},rows)

class ScopedIntegration(unittest.TestCase):
    def test_newly_resolved_route_remains_conditional_and_cited(self):
        from test_candidate_scope import ConditionalSpecimenWitness
        ob=ConditionalSpecimenWitness.source()
        _,f=fixture()
        f.update(form_name=ob["concept"],form_oid="A",form_keywords="",specimen="urine")
        ctx={"study_id":"Demo","version":"1","obligations":[ob]}
        rows=build_candidate_matrix(ctx,{"collection":[f]})["rows"]
        self.assertEqual([(r["form_oid"],r["encounter_id"]) for r in rows],[("A","visit")])
        w,=rows[0]["witnesses"]
        self.assertEqual(w["condition"],ob["condition"])
        self.assertIn("protocol:condition",w["evidence"])
        self.assertFalse(build_candidate_matrix(ctx,{"collection":[dict(f,specimen="serum")]})["rows"])
