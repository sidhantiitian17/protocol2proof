import unittest
from test_collection import build,item,obligation

class NewStudyLibrary(unittest.TestCase):
    def test_study_level_literal_properties_not_sponsor_standards(self):
        o=obligation(concept_properties=[{"id":"P1","label":"Reading","datatype":"integer","enabled":True,"required":True,
            "evidence":["/concepts/0/properties/0"],"response_codes":[]}],cdash_variable="UNTRUSTED",sdtm_target="LB.FAKE")
        r=build([o],items=[item(concept="Red index",test_code="RED")])["ecrf"][0]
        self.assertEqual(("Study","pending"),(r["library_level"],r["review_state"]))
        n=r["new_library_proposal"];self.assertEqual("Study",n["forms"]["LibraryLevel"])
        self.assertEqual(r["form_oid"],n["fields"]["FormOID"])
        self.assertEqual({"obligation_id":"o1","activity_id":"a1","concept_id":"C17649"},n["source_ids"])
        self.assertEqual("/concepts/0/properties/0",n["property_evidence"][0]["evidence"][0])
        self.assertEqual("integer",n["property_evidence"][0]["datatype"])
        for k in ("Data Type","CDASH Variable","Codelist/Unit","SDTM Target Domain","SDTM Target Variable"):
            self.assertIsNone(n["fields"][k])
        self.assertFalse(n["ready_for_library_import"])
        self.assertIn("Data Type",n["missing_field_metadata"])
    def test_missing_or_ambiguous_source_never_proposes_new(self):
        for o in (obligation(evidence=[]),obligation(concept="")):
            r=build([o])["cdash"][0];self.assertIsNone(r.get("new_library_proposal"));self.assertIsNone(r["library_level"])
    def test_unknown_source_properties_excluded(self):
        r=build([obligation(concept_properties=[{"id":"NO","datatype":"text","evidence":[]}])], items=[item(concept="Other")])["ecrf"][0]
        self.assertEqual([],r["new_library_proposal"]["property_evidence"])
