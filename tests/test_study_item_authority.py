import unittest

class QualityReview(unittest.TestCase):
    def test_reviewed_quality_selection_reopens_when_underlying_form_choice_changes(self):
        from test_study_drafts import StudyDrafts
        StudyDrafts.setUpClass()
        self.addCleanup(StudyDrafts.doClassCleanups)
        suite=StudyDrafts('test_classification_and_score_follow_the_evidence')
        suite.setUp()
        suite.approve_all()
        self.assertEqual(suite.item("QUALITY:ENDPOINTS")["state"],"approved")
        suite.ok(("ACT-01",{"forms":["QIE"]}),reason="Synthetic reassignment")
        self.assertEqual(suite.item("QUALITY:ENDPOINTS")["state"],"stale")
