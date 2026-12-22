import unittest
from protocol2proof.study_drafts import _downstream
class Routing(unittest.TestCase):
 def test_exact_target_and_cross_domain(self):
  tables={k:([],[]) for k in ('cdash','checks','dmp','reports','datasets','variables','sdtm_codelists')}
  tables['dmp'][1].append(dict(PrimaryDomain='DS',CrossDomains='XX',LibraryLevel='Global',ReportID='rep'))
  tables['reports'][1].append(dict(ReportID='rep'))
  fields=[{'FormOID':'XX','FieldOID':'K','SDTM Target Domain':'DS','SDTM Target Variable':'SUPPTEST'}]
  forms={'XX':{'FormName':'test','Primary SDTM Domain':'DS'}}
  gaps=[];out=_downstream(tables,{'XX'},forms,fields,gaps)
  self.assertFalse(out['dmp']);self.assertFalse(out['reports']);self.assertTrue(gaps);self.assertEqual(fields[0]['Target Resolution'],'PENDING')
  tables['datasets'][1].append({'Dataset':'DS'});tables['variables'][1].append({'Domain':'DS','Variable':'SUPPTEST'})
  gaps=[];out=_downstream(tables,{'XX'},forms,fields,gaps)
  self.assertFalse(gaps);self.assertEqual(fields[0]['Target Resolution'],'Exact library row; not approved')
  self.assertEqual(out['variables'][0]['Applicability'],'Candidate; independent review required')
 def test_duplicate_target_not_applicable_and_exact_reason_survives_xlsx(self):
  from protocol2proof.study_drafts import workbook
  from openpyxl import load_workbook
  from io import BytesIO
  t={k:([],[]) for k in ('cdash','checks','dmp','reports','datasets','variables','sdtm_codelists')}
  t['datasets'][1].append({'Dataset':'ZZ'})
  t['variables'][1].extend([{'Domain':'ZZ','Variable':'SUPPX'}]*2)
  t['dmp'][1].append({'PrimaryDomain':None,'LibraryLevel':'Global'})
  f={'FormOID':'ABC','FieldOID':'VALUE','SDTM Target Domain':'ZZ','SDTM Target Variable':'SUPPX'}
  gaps=[];o=_downstream(t,{'ABC'},{'ABC':{'FormName':'a'}},[f],gaps)
  self.assertEqual(o['variables'],[]);self.assertEqual(o['dmp'],[])
  book=load_workbook(BytesIO(workbook('Synthetic','1',{},gaps,[],[],reviewed=True)))
  values=str(list(book['Open_Items'].values));self.assertIn('ABC.VALUE',values);self.assertIn('ZZ.SUPPX',values);self.assertIn('duplicate',values)
