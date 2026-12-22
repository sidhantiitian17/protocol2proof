import unittest
from protocol2proof.draft_transfers import match_concept,PENDING
class Registration(unittest.TestCase):
 def test_units_case_specimen_and_code_all_required(self):
  row=dict(DTAID="a",ConceptName="Alpha",VendorTestCode="X",ConceptID="L",Specimen="serum",ReportedUnit="mg")
  tables={"dta_concepts":([], [row]),"dta_conversions":([],[])}
  info=dict(proposedTestCode="X",protocolUnit="mg",specimen="serum")
  self.assertEqual(match_concept({"name":"Alpha"},info,"a",tables)[0]["ConceptID"],"L")
  for delta in (dict(protocolUnit="Mg"),dict(specimen="serum (other)"),dict(proposedTestCode="Y")):
   self.assertEqual(match_concept({"name":"Alpha"},dict(info,**delta),"a",tables)[0]["ConceptID"],PENDING)
 def test_mixed_routes_are_not_patient_test_assignments(self):
  from protocol2proof.draft_transfers import route
  rules={'transfers':[{'source':v,'template':v} for v in ('central','PK')],'external_source':'central|PK'}
  tables={'dta_types':([], [{'DTAID':v,'Source / Data Type':v} for v in ('central','PK')])}
  for source in ('central; PK','central and local','central; local','central and PK'):
   routed,pending=route([{'name':'A','dataSource':source}],lambda a:a,tables,rules)
   self.assertFalse(routed);self.assertTrue(pending)
 def test_basis_preserves_conversion_and_frequency(self):
  from protocol2proof.draft_transfers import transfer_basis
  from copy import deepcopy
  a={'dta_conversions':[{'factor':2}],'dta_card':[{'How often':'weekly'}],'dta_visits':[{'VisitNumber':1,'Timepoint':'Day 1'}]}
  for key,col,value in [('dta_conversions','factor',3),('dta_card','How often','monthly')]:
   b=deepcopy(a);b[key][0][col]=value
   self.assertNotEqual(transfer_basis(a),transfer_basis(b))
