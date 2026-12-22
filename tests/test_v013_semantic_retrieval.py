"""Fictional sources. No sponsor, study or evaluation labels used in these fixtures."""
import unittest

from protocol2proof.source_identity import candidate_identity


def source(label):
    return dict(activity_name=label, concept=label, route="edc", evidence=["/s/activity"])


def form(oid="A", title="Coral Pulse Observations", desc="Serial nocturnal pulse series."):
    return dict(id=oid+".VALUE", form_oid=oid, field_oid="VALUE", form_name=title,
                form_description=desc, form_domain="XY", route="EDC", evidence=["/catalogue/"+oid])


class QualifiedFormRetrieval(unittest.TestCase):
    def test_exact_ordered_title_and_supported_insert_is_named_not_assigned(self):
        ob=source("Coral nocturnal pulse observations")
        hint=candidate_identity(ob,[form()])
        self.assertEqual("A",hint["form_oid"])
        self.assertEqual("catalogue_qualified_title",hint["source_identity"]["kind"])
        self.assertEqual("review_only",hint["source_identity"]["assignment"])
        self.assertEqual(["/catalogue/A"],hint["evidence"])
        self.assertEqual(["/s/activity"],hint["query_support"])
        self.assertEqual(["nocturnal"],hint["source_identity"]["qualifiers"])
        self.assertEqual("nocturnal pulse",hint["source_identity"]["descriptor_phrase"])
        self.assertNotIn("field_oid",hint)

    def test_require_catalogue_context_not_bag_of_words(self):
        ob=source("Coral nocturnal pulse observations")
        for description in ("Coral pulse observations.", "Pulse series. Nocturnal interventions archived.",
                            "Do not collect nocturnal pulse readings.", "Optional nocturnal pulse readings.",
                            "Exclude nocturnal pulse readings; use diurnal pulse recordings.",
                            "Nocturnal pulse readings are captured on a different form.",
                            "Nocturnal pulse recordings belong in the separate sleep diary.",
                            "Nocturnal pulse readings discontinued.",
                            "Serial nocturnal pulse series. These observations belong elsewhere.",
                            "Refers users to a diary that records nocturnal pulse readings."):
            with self.subTest(description=description):
                self.assertIsNone(candidate_identity(ob,[form(desc=description)]))

    def test_literal_field_identifies_qualified_title_even_with_unparsed_background(self):
        ob=source("Coral nocturnal pulse observations")
        field=dict(form(desc="Collection methods and signoff. See protocol."),concept="Nocturnal pulse")
        h=candidate_identity(ob,[field])
        self.assertEqual("catalogue_field_label",h["source_identity"]["descriptor_source"])
        # A catalogue with an internally conflicting routing statement isn't evidence.
        self.assertIsNone(candidate_identity(ob,[dict(field,form_description="Captured on a separate form.")]))
        # An arbitrary substring in the field label does not suffice.
        self.assertIsNone(candidate_identity(ob,[dict(field,concept="Previous nocturnal pulse example")]))

    def test_scope_conflict_no_proposal_and_tied_identities_abstain(self):
        ob=source("Coral nocturnal pulse observations")
        for bad in (dict(ob,domain="ZZ"), dict(ob,route="vendor"), dict(ob,evidence=[])):
            self.assertIsNone(candidate_identity(bad,[form()]))
        self.assertIsNone(candidate_identity(ob,[form(),form("B")]))
        self.assertIsNone(candidate_identity(ob,[dict(form(),evidence=[])]))

    def test_do_not_invent_qualifiers_reorder_or_invert_polarity(self):
        for label in ("Pulse nocturnal Coral observations","Coral blue pulse observations",
                      "Coral non-nocturnal pulse observations","Coral extra nocturnal pulse observations",
                      "Coral 13 pulse observations", "Coral possibly pulse observations"):
            self.assertIsNone(candidate_identity(source(label),[form()]),label)
        self.assertIsNone(candidate_identity(source("Visit nocturnal status"),[form(title="Visit Status",desc="Nocturnal status.")]))


class TypedKeywordReview(unittest.TestCase):
    def setUp(self):
        self.ob=dict(source("Neon fluxometry"),domain="XX",concept_properties=[
            dict(id="P1",label="Drift coefficient",datatype="decimal",enabled=True,evidence=["/s/P1"])])
        self.r=dict(form(title="Neon Monitoring"),form_domain="XX",form_keywords="fluxometry",concept="Drift coefficient",
                    data_type_raw="float",field_metadata_evidence={"data_type_raw":"/cat/type"})

    def get(self,ob=None,rows=None,universe=None):
        from protocol2proof.semantic_forms import typed_review_identity
        return typed_review_identity(ob or self.ob,rows if rows is not None else [self.r],universe)

    def test_independent_source_keyword_and_typed_field_supported_not_assigned(self):
        h=self.get()
        self.assertEqual("A",h["form_oid"])
        self.assertEqual("fluxometry",h["keyword_witness"]["keyword"])
        self.assertEqual(set(["/s/P1","/s/activity"]),set(h["query_support"]))
        self.assertEqual(["/cat/type"],[w["datatype_evidence"] for w in h["property_witnesses"]])
        self.assertNotIn("field_oid",h)
        self.assertIs(False,h["clinical_signoff"])

    def test_keyword_and_field_references_bind_to_their_own_evidence(self):
        typed_field=dict(self.r,form_keywords="",evidence=["/only-field"])
        named_form=dict(self.r,evidence=["/only-form-keyword"])
        h=self.get(rows=[typed_field],universe=[named_form])
        self.assertEqual(["/only-form-keyword"],h["keyword_witness"]["catalogue_evidence"])
        self.assertEqual(["/only-field"],h["property_witnesses"][0]["field_evidence"])

    def test_duplicate_keyword_target_considered_in_full_eligible_universe(self):
        other=dict(self.r,form_oid="OTHER",field_oid="other",id="OTHER.other",concept="Separate measure")
        self.assertIsNone(self.get(universe=[self.r,other]))
        self.assertIsNone(self.get(rows=[self.r,dict(self.r,id="A.another",field_oid="another")]))

    def test_wrong_type_domain_route_unanchored_disabled_or_redundant_abstain(self):
        for bad in (dict(self.r,form_domain="YY"),dict(self.r,route="vendor"),dict(self.r,data_type_raw="integer"),
                    dict(self.r,field_metadata_evidence={}),dict(self.r,evidence=[])):
            self.assertIsNone(self.get(rows=[bad]))
        p=self.ob["concept_properties"][0]
        for change in (dict(enabled=False),dict(evidence=[]),dict(datatype="date")):
            self.assertIsNone(self.get(ob=dict(self.ob,concept_properties=[dict(p,**change)])))
        self.assertIsNone(self.get(ob=dict(self.ob,concept_properties=[dict(p,label="Fluxometry result")]),
                                   rows=[dict(self.r,concept="Fluxometry result")]))
        self.assertIsNone(self.get(ob=dict(self.ob,activity_name="No fluxometry",concept="No fluxometry")))
        self.assertIsNone(self.get(ob=dict(self.ob,domain=None)))

    def test_generic_class_plus_administrative_field_cannot_identify_a_form(self):
        p=dict(self.ob["concept_properties"][0],label="Start date",datatype="date")
        ob=dict(source("Special therapy"),domain="XX",concept_properties=[p])
        self.assertIsNone(self.get(ob=ob,rows=[dict(self.r,form_keywords="therapy",concept="Start date",data_type_raw="date")]))

    def test_common_lab_markers_do_not_corroborate_even_unambiguous_keyword(self):
        for label in ("Reference lower limit","Reference upper limit","Normal range","Result value","Serum concentration"):
            ob=dict(self.ob,concept_properties=[dict(self.ob["concept_properties"][0],label=label)])
            with self.subTest(label=label):
                self.assertIsNone(self.get(ob=ob,rows=[dict(self.r,concept=label)]))

    def test_matching_handling_method_population_never_substitutes_for_measure_identity(self):
        p=self.ob["concept_properties"][0]
        for kw in ("fasting","capillary","pediatric","fluorometry"):
            src=dict(source(kw+" Radiance"),domain="XX",concept_properties=[dict(p,label="Dilution factor")])
            row=dict(self.r,form_name="Gravity assessment",form_keywords=kw,concept="Dilution factor")
            with self.subTest(kw=kw):
                self.assertIsNone(self.get(ob=src,rows=[row]))

    def test_shared_target_plus_unmatched_qualifier_is_also_insufficient(self):
        self.assertIsNone(self.get(ob=dict(self.ob,concept="Neon red fluxometry")))
