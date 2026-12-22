"""Synthetic protocol and catalogue vocabulary, never a clinical approval."""
import unittest
from test_candidates import collect, hint

def property_(name,kind,i):
    return dict(id=f"p{i}",name=name,label=name,datatype=kind,enabled=True,evidence=[f"protocol:property:{i}"])

def field(oid,fid,name,kind,**extra):
    return dict(id=f"{oid}/{fid}",form_oid=oid,field_oid=fid,
                form_name="Lunar readings" if oid=="LR" else "Other panel",route="edc",
                form_domain="ZZ",concept=name,data_type_raw=kind,evidence=[f"source:{oid}:{fid}"],
                field_metadata_evidence={"data_type_raw":f"source:{oid}:{fid}:type"},**extra)

class CorroboratedFormTests(unittest.TestCase):
    def setUp(self):
        self.items=[field("LR","X","Radial displacement","float"),field("LR","Y","Horizontal drift","integer"),
                    field("LR","D","Date of measurement","date"),field("OT","D","Date of measurement","date")]
        self.props=[property_("Radial displacement","decimal",1),property_("Horizontal drift","integer",2),
                    property_("Date of measurement","date",3)]

    def run_form(self,items=None,props=None,**ob):
        return collect(self.items if items is None else items,domain="ZZ",concept="Mechanics battery",
                       activity_name="Orientation test",concept_properties=self.props if props is None else props,**ob)

    def test_distinct_field_fingerprint_is_a_cited_form_proposal_not_an_item_assignment(self):
        r=self.run_form();row=r["ecrf"][0]
        self.assertEqual((None,None,None,False),tuple(row[k] for k in ("form_oid","field_oid","classification","proposal_only")))
        witnesses=row["candidate_forms"][0]["property_witnesses"]
        self.assertEqual([("p1","X"),("p2","Y")],[(w["property_id"],w["field_oid"]) for w in witnesses])
        self.assertTrue(all(w["property_evidence"] and w["field_evidence"] and w["datatype_evidence"] for w in witnesses))
        self.assertEqual("pending",row["review_state"])
        self.assertEqual("LR",row["candidate_forms"][0]["form_oid"])
        self.assertEqual([],r["collation"])

    def test_form_identity_does_not_assign_log_visit_or_conditional_axes(self):
        for log, visit, condition in ((True,None,None),(False,"Week 4",None),(True,"Week 4",None),(True,"Week 4","Only if eligible")):
            with self.subTest(log=log,visit=visit,condition=condition):
                r=self.run_form(items=[dict(row,is_log=log) for row in self.items],visit_label=visit,condition=condition)
                self.assertEqual([],r["collation"])
                h=r["ecrf"][0]["candidate_forms"][0]
                self.assertEqual("LR",h["form_oid"])
                self.assertTrue(h["query_evidence"] and h["evidence"])

    def test_no_structural_assignment_when_evidence_is_ambiguous_or_not_independent(self):
        for name,items,props in [
            ("one field",self.items,self.props[:1]),
            ("generic dates",self.items,self.props[1:]),
            ("wrong type",self.items,[self.props[0],property_("Horizontal drift","date",2)]),
            ("uncited", self.items,[self.props[0],dict(self.props[1],evidence=[])]),
            ("disabled",self.items,[self.props[0],dict(self.props[1],enabled=False)]),
            ("derived", [self.items[0],dict(self.items[1],acquisition_role="derived_read_only")],self.props),
            ("shared field",self.items+[field("OT","Y","Horizontal drift","integer")],self.props),
            ("tied forms",self.items+[field("OT","X","Radial displacement","float"),field("OT","Y","Horizontal drift","integer")],self.props),
            ("duplicated role", [self.items[0],dict(self.items[0],field_oid="Z")],self.props[:1]*2),
        ]:
            with self.subTest(name=name): self.assertIsNone(self.run_form(items,props)["ecrf"][0]["form_oid"])

    def test_unique_complete_multiword_inflected_title_with_administrative_suffix(self):
        rows=[hint("Lunar transmissions","LT","",form_domain="ZZ")]
        out=collect(rows,domain="ZZ",concept="Lunar transmission assessment",activity_name="Screening")
        self.assertEqual((None,None,False),tuple(out["ecrf"][0][k] for k in ("form_oid","field_oid","proposal_only")))
        self.assertEqual("LT",out["ecrf"][0]["candidate_forms"][0]["form_oid"])
        for concept in ("Prior lunar transmission at baseline","No lunar transmission required","Not applicable"):
            with self.subTest(concept=concept): self.assertIsNone(collect(rows,domain="ZZ",concept=concept,activity_name="Screening")["ecrf"][0]["form_oid"])

class WitnessIntegrityTests(unittest.TestCase):
    def test_independent_verifier_refuses_swapped_witness_on_a_valid_form(self):
        from copy import deepcopy
        from protocol2proof.review import verify,FAMILIES
        from protocol2proof.collection import build_collection
        t=CorroboratedFormTests();t.setUp()
        ob=dict(id="o",route="EDC",evidence=["protocol:concept"],domain="ZZ",
                activity_name="Orientation test",concept="Mechanics battery",concept_properties=t.props)
        led=dict(study_id="R",version="1",obligations=[ob]);lib=dict(collection=t.items,collection_semantics_partial=True)
        build=build_collection(led,lib);arts={k:deepcopy(build.get(k,[])) for k in FAMILIES}
        def codes():return {i["code"] for i in verify(led,arts,lib)["issues"]}
        self.assertNotIn("INVALID_TYPED_FORM_WITNESS",codes())
        arts["ecrf"][0]["candidate_forms"][0]["property_witnesses"][0]["field_oid"]="Y"
        self.assertIn("INVALID_TYPED_FORM_WITNESS",codes())

class StudyScopeTests(unittest.TestCase):
    def test_foreign_version_typed_form_and_strict_field_do_not_escape(self):
        from protocol2proof.collection import build_collection
        t=CorroboratedFormTests();t.setUp()
        ob=dict(id="o",route="EDC",evidence=["protocol"],domain="ZZ",concept="Mechanics battery",
                concept_properties=t.props,activity_name="Orientation")
        led=dict(study_id="R",version="2",obligations=[ob])
        for scope in (dict(study_id="foreign"),dict(study_version="1"),dict(study_version=["2"])):
            for partial in (True,False):
                with self.subTest(scope=scope,partial=partial):
                    items=[dict(i,**scope) for i in t.items] if partial else [dict(id="exact",form_oid="LR",field_oid="X",route="EDC",concept=ob["concept"],domain="ZZ",evidence=["ref"],**scope)]
                    r=build_collection(led,dict(collection=items,collection_semantics_partial=partial))["ecrf"][0]
                    self.assertNotEqual("LR",r["form_oid"])
                    self.assertFalse(r["candidate_forms"])
