"""Generated fictitious instruments; expectations specified independently of the matcher."""
from unittest import TestCase
from protocol2proof.crosswalk_prep import prepare_crosswalk

def prop(i,label,**kw):
    return dict(id=i,name=label,label=label,datatype="decimal",enabled=True,evidence=["p#/"+i])|kw
def item(i,label,**kw):
    return dict(id="F."+i,field_oid=i,form_oid="F",form_name="Prism Arc",form_domain="ZX",route="EDC",domain="ZX",
                concept=label,data_type_raw="float",field_metadata_evidence={"data_type_raw":"fixture:type"+i},
                evidence=["fixture:field"+i])|kw

class ReviewQueueTest(TestCase):
    def setUp(self):
        self.ob=dict(id="ob",concept="Prism Arc",domain="ZX",route="EDC",evidence=["p#/ob"],
                     concept_properties=[prop("x","Radial displacement"),prop("y","Net angular drift")])
        self.items=[item("A","Radial displacement"),item("B","Net angular drift")]
    def queue(self):
        row=prepare_crosswalk(dict(study_id="study",version="1",obligations=[self.ob]),dict(collection=self.items))["rows"][0]
        self.assertEqual("unresolved",row["state"])
        self.assertEqual([],row["candidates"])
        return row["property_field_candidates"]
    def test_ranked_review_only_not_a_crosswalk(self):
        q=self.queue()
        self.assertEqual([("x","A"),("y","B")],[(p["property_id"],p["field_oid"]) for p in q])
        self.assertTrue(all(p["basis"] and p["evidence"] and p["property_evidence"] and not p["importable"] for p in q))
    def test_generic_type_question_or_label_alone_is_not_evidence(self):
        self.ob["concept_properties"]=[prop("x","Date of assessment",datatype="date")]
        self.items=[item("A","Date of assessment",data_type_raw="date")]
        self.assertEqual([],self.queue())
    def test_conflict_filters(self):
        self.ob["concept_properties"]=self.ob["concept_properties"][:1]
        for patch in [dict(domain="YY"),dict(form_domain="YY"),dict(data_type_raw="integer"),dict(acquisition_role="derived_read_only"),
                      dict(form_name="Other instrument"),dict(study_id="alien"),dict(field_metadata_evidence={}),dict(unit="nm")]:
            with self.subTest(patch=patch):
                self.ob["unit"]="cm";self.items=[item("A","Radial displacement",**patch)]
                self.assertEqual([],self.queue())
    def test_property_name_alias_and_cited_question(self):
        self.ob["concept_properties"]=[prop("x","Radius offset",name="Radial displacement")]
        self.items=[item("A","Reading",question="Radial displacement?",source_cells={"Question Text":"fixture:q"})]
        self.assertEqual(["A"],[p["field_oid"] for p in self.queue()])
    def test_duplicate_row_identity_and_property_id_abstain(self):
        self.items=self.items[:1]*2
        self.assertEqual([],self.queue())
        self.items=self.items[:1];self.ob["concept_properties"]*=2
        self.assertEqual([],self.queue())
    def test_permitted_values_conflict_or_unknown_abstain(self):
        self.ob["concept_properties"]=[prop("r","Optical band",datatype="codelist",response_codes=[dict(name="X",enabled=True,evidence=["p#/r/0"])])]
        self.items=[item("A","Optical band",data_type_raw="codelist",codelist_unit_raw="LIST")]
        self.assertEqual([],self.queue())
    def test_punctuation_preserved_and_unstated_scope_not_applicable(self):
        self.ob["concept_properties"]=[prop("p","Prism+ band")]
        self.items=[item("A","Prism- band")]
        self.assertEqual([],self.queue())
        self.items=[item("A","Prism+ band",specimen="plasma")]
        self.assertEqual([],self.queue())
    def test_two_properties_must_not_masquerade_as_independent_evidence_for_one_item(self):
        self.ob["concept_properties"]=[prop("p","Radial displacement"),prop("q","Radial displacement")]
        self.assertEqual([],self.queue())
    def test_only_identical_cited_code_decode_pairs_can_support_a_ranked_field(self):
        o=self.ob.copy();o["concept_properties"]=[prop("band","Wavelength band",datatype="codelist",response_codes=[
            dict(enabled=True,code=dict(code="X",label="Band one",usable=True,evidence=["p#/r/code"]))])]
        a=item("A","Wavelength band",data_type_raw="codelist",codelist_unit_raw="L")
        a["field_metadata_evidence"]["codelist_unit_raw"]="fixture:list"
        def run(decode):
            lib=dict(collection=[a],terminology={"collection":{"L":[dict(code="X",decode=decode,evidence=["fixture:v"])]}})
            return prepare_crosswalk(dict(study_id="S",version="1",obligations=[o]),lib)["rows"][0]["property_field_candidates"]
        self.assertEqual(["A"],[e["field_oid"] for e in run("Band one")])
        self.assertEqual([],run("Band two"))
