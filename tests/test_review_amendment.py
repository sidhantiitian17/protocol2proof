import unittest,copy
from protocol2proof.review_amendment import compare_amendment,witness,rebuild_matches

class Amendment(unittest.TestCase):
 def setUp(self):
  self.a=dict(workspace='W',study='S',version='1',source_sha256='a'*64,catalogue_sha256='b'*64,rows=[dict(key='x',activity='A',form='F',scope='adult',evidence=['source text'],fields=['weight'],route='EDC',schedule=['baseline'])])
  self.b=copy.deepcopy(self.a);self.b.update(version='2',source_sha256='c'*64)
 def check(self):
  return compare_amendment(self.a,self.b,{'x':witness(self.a,self.a['rows'][0])})
 def test_carry(self):self.assertEqual(self.check(),{'x':'eligible_for_reconfirmation'})
 def test_changed(self):
  for k in ['scope','fields','route','schedule','activity','form','evidence']:
   with self.subTest(k=k):
    old=self.b['rows'][0][k];self.b['rows'][0][k]='changed'
    self.assertEqual(self.check()['x'],'review_required');self.b['rows'][0][k]=old
 def test_duplicate(self):
  self.b['rows']*=2
  with self.assertRaises(ValueError):self.check()
 def test_identity(self):
  self.b['workspace']='other'
  with self.assertRaises(ValueError):self.check()
 def test_new_removed(self):
  self.b['rows'][0]['key']='y'
  self.assertEqual(self.check(),{'x':'removed','y':'new'})
 def test_wrong_pin_or_catalogue(self):
  self.assertEqual(compare_amendment(self.a,self.b,{'x':'c'*64})['x'],'review_required')
  self.b['catalogue_sha256']='e'*64;self.assertEqual(self.check()['x'],'review_required')
 def test_rebuild_bytes(self):
  self.assertTrue(rebuild_matches({'draft':[1]}, {'draft':[1]}))
  self.assertFalse(rebuild_matches({'draft':[1]}, {'draft':[2]}))
