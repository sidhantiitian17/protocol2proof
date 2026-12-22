"""Source-only row integrity and coverage; an XLSX must never become a clinical approval."""
from io import BytesIO
import unittest
from openpyxl import Workbook
from test_activity_packet import FORMS, source
from protocol2proof.activity_packet import make_packet
from protocol2proof.recall_dev import StudyScope

HEAD=["Study","Activity ID","Activity","Category","Data source","Protocol section","Form 1 (OID, NEW, NONE or UNSURE)","Form 2","Form 3","Form 4","Labeller","Reason / protocol evidence"]

def workbook(rows,forms=None):
    w=Workbook();s=w.active;s.title="Labels";s.append(HEAD)
    for row in rows:s.append(row)
    c=w.create_sheet("Library forms");c.append(["FormOID","FormName","Domain","Level","Description"])
    for r in forms or [["L1","Neutral form","VS","",""],["NEW"],["NONE"],["UNSURE"]]:c.append(r)
    b=BytesIO();w.save(b);return b.getvalue()

class WorksheetIntake(unittest.TestCase):
    def setUp(self):
        self.packet=make_packet([(StudyScope("SYN-100","1.0"),source())],[],FORMS,prior_exposure=["synthetic"])
        self.base=["SYN-100","A1","A source activity",None,"EDC",None]
    def intake(self,rows,forms=None):
        from protocol2proof.blind_worksheet import inspect_sheet
        return inspect_sheet(workbook(rows,forms), self.packet)
    def test_blank_is_not_ground_truth(self):
        r=self.intake([self.base]);self.assertEqual(r["baseline"],1);self.assertEqual(r["blank"],1)
        self.assertEqual(r["completed"],0);self.assertFalse(r["scored"])
    def test_marked_new_is_not_a_named_new_or_review_signoff(self):
        r=self.intake([self.base+["NEW","L1",None,None,"Rater A","Synthetic §4"]])
        self.assertEqual(r["completed"],1);self.assertTrue(r["requires_separate_evidence_and_adjudication"]);self.assertFalse(r["scored"])
    def test_all_identities_and_metadata_match_source(self):
        for rows in ([],[self.base,self.base],[["SYN-100","unknown"]+self.base[2:]], [self.base[:2]+["other procedure"]+self.base[3:]]):
            with self.subTest(rows=rows):
                with self.assertRaises(ValueError):self.intake(rows)
    def test_reject_unknown_mixed_duplicates_and_missing_attribution(self):
        for votes in (["NOID"],["NONE","L1"],["UNSURE","NEW"],["NEW","NEW"],["L1",None,None,None,None,"Source"]):
            with self.subTest(votes=votes):
                with self.assertRaises(ValueError):self.intake([self.base+votes])
    def test_formula_and_substituted_catalogue_fail(self):
        for rows,fs in (([self.base+["=1+1"]],None),([self.base],[["L1","Some other form","VS"]])):
            with self.assertRaises(ValueError):self.intake(rows,fs)
