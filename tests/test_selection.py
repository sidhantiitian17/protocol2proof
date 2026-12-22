import unittest
from fastapi import HTTPException
from protocol2proof.proposal_service import selected_forms
class IndividualSelection(unittest.TestCase):
 def test_guesses_never_become_approval(self):
    for tier in ('CLASS','CITED','NAME'):
        row=dict(forms=['X'],approvable_forms=['X'],tier=tier)
        with self.assertRaises(HTTPException):selected_forms(row,None)
        self.assertEqual(selected_forms(row,['X']),['X'])
    row=dict(forms=['Z','Y'],approvable_forms=['Z','Y'],tier='BC')
    for selection in (None,[],['unknown'],['Y','Y'],['NEW:source']):
        with self.assertRaises(HTTPException):selected_forms(row,selection)
    self.assertEqual(selected_forms(row,['Y']),['Y'])
    self.assertEqual(selected_forms(row,['Y','Z']),['Y','Z'])
    for tier in ('PENDING','BC'):
        with self.assertRaises(HTTPException):selected_forms(dict(forms=['NEW:s'],approvable_forms=[],tier=tier),['NEW:s'])
