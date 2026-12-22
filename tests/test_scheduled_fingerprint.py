import unittest
from protocol2proof.candidate_matrix import build_candidate_matrix,build_candidate_decision_trace
from test_candidate_matrix import fixture
from test_v06_semantic_forms import property_,field

def mk():
 o,_=fixture()
 o.update(source="EDC",domain="ZZ",concept="Spectrometer fit",activity_name="Coated sensor readings",
          concept_properties=[property_("Amber angle","decimal",1),property_("Blue displacement","decimal",2)])
 fs=[field("LR","X","Amber angle","float"),field("LR","Y","Blue displacement","float")]
 return o,fs

def matrix(o,fs):
 return build_candidate_matrix(dict(study_id="L",version="1",obligations=[o]),{"collection":fs})["rows"]

class ScheduledFingerprintTests(unittest.TestCase):
 def test_independently_named_form_can_be_selected_property_fingerprint_alone_is_a_trace(self):
  o,fs=mk();fs=[dict(f,form_keywords="spectrometer") for f in fs]
  self.assertFalse(matrix(o,fs))
  trace=build_candidate_decision_trace(dict(study_id="L",version="1",obligations=[o]),{"collection":fs})
  self.assertTrue(any(w["reason_code"]=="NONSELECTED_TYPED_FORM_WITNESS" for r in trace["rows"] for w in r["witnesses"]))
  o.update(concept="Lunar readings",activity_name="Lunar readings")
  row,=matrix(o,fs)
  self.assertEqual((row["form_oid"],row["encounter_id"],row["review_state"]),("LR","E","pending"))
  self.assertFalse(row["clinical_signoff"])

 def test_not_from_log_eligibility_route_claim_or_property_alone(self):
  o,fs=mk()
  for kw in [dict(source="External"),dict(source=""),dict(route="vendor"),dict(instance_id=None),dict(route_evidence=[]),
             dict(description="Event-driven",description_evidence=["source"]),dict(domain="OTHER")]:
   self.assertFalse(matrix(dict(o,**kw),fs),kw)
  for rows in [fs[:1], fs+[dict(fs[1],form_oid="OT")],
               [fs[0],dict(fs[1],field_oid="X")], [fs[0],dict(fs[1],route="vendor")]]:
   self.assertFalse(matrix(o,rows))
 def test_two_generic_numerical_fields_cannot_name_an_unrelated_form(self):
  o,fs=mk()
  o.update(concept="Serum calcium",activity_name="Serum calcium")
  for names in [("Reference lower limit","Reference upper limit"),("Result value","Normal range"),("Measured concentration","Dilution factor")]:
   o["concept_properties"]=[property_(name,"decimal",i) for i,name in enumerate(names)]
   rows=[dict(f,concept=name,form_name="Glucose assessment") for f,name in zip(fs,names)]
   self.assertEqual(matrix(o,rows),[],names)

 def test_typed_keyword_cannot_overrule_unparsed_scope(self):
  o,fs=mk()
  fs=[dict(f,form_keywords="spectrometer") for f in fs]
  for kw in [{"description":"Use the spectrometer only after discharge."},{"condition":"Collect at exit only"},
             {"condition_scopes":[{"evidence":["source"],"text":"ready at a different visit"}]}]:
   self.assertFalse(matrix(dict(o,**kw),fs),kw)

 def test_a_shared_method_or_population_is_not_the_analyte(self):
  o,fs=mk()
  for modifier in ("Fasting","Capillary","Pediatric","Fluorometry"):
   o.update(concept=modifier+" calcium",activity_name=modifier+" calcium",
            concept_properties=[property_("Measured concentration","decimal",1),property_("Dilution factor","decimal",2)])
   rows=[dict(f,concept=name,form_name="Glucose assessment",form_keywords=modifier.casefold())
         for f,name in zip(fs,("Measured concentration","Dilution factor"))]
   self.assertFalse(matrix(o,rows),modifier)
