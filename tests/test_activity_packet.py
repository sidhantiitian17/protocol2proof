import unittest
from protocol2proof.activity_packet import make_packet, review_template, compare_reviews
from protocol2proof.recall_dev import StudyScope, canonical, digest


def source(s="SYN-100", v="1.0", domain="VS"):
    a={"id":"A1","name":"A source activity","biomedicalConceptIds":["C1"],"prediction":"not included"}
    a["extensionAttributes"]=[{"url":"https://nest3.0/usdm-ext/dataSource","valueString":"EDC"}]
    c={"id":"C1","name":"Quantity","extensionAttributes":[
        {"url":"https://nest3.0/usdm-ext/targetSdtmDomain","valueString":domain}]}
    d={"id":"D1","activities":[a],"encounters":[{"id":"E1","name":"Visit One"}],
       "scheduleTimelines":[{"id":"TL","instances":[{"id":"I1","encounterId":"E1","activityIds":["A1"]}]}]}
    return {"study":{"name":s,"versions":[{"versionIdentifier":v,"studyDesigns":[d],"biomedicalConcepts":[c]}]}}


FORMS={"L1":{"name":"Neutral form","domain":"VS","is_log":False,"questions":["Q"],"evidence":["library:1"]}}


class ActivityPacketTests(unittest.TestCase):
    def packet(self):
        return make_packet([(StudyScope("SYN-100","1.0"),source())],
                           [(StudyScope("SYN-100","2.0"),source(v="2.0"))],
                           FORMS,prior_exposure=["Example was discussed"])

    def test_projection_scopes_amendment_and_distinguishes_declared_domain(self):
        p=self.packet()
        self.assertEqual(p["baseline_activity_count"],1)
        self.assertEqual(p["amendment_activity_count"],1)
        self.assertNotEqual(p["activities"][0]["key"],p["activities"][1]["key"])
        self.assertNotIn(b'"prediction"',canonical(p))
        self.assertEqual(p["activities"][0]["concepts"][0]["target_sdtm_domain"]["status"],"protocol_declared")
        self.assertIn("Example was discussed",p["prior_exposure"])
        self.assertFalse(p["clinical_approval"])
        self.assertEqual(p["activities"][0]["encounters"][0]["encounter_id"],"E1")

    def test_same_study_different_baseline_versions_rejected(self):
        with self.assertRaises(ValueError):
            make_packet([(StudyScope("SYN-100","1.0"),source()),(StudyScope("SYN-100","2.0"),source(v="2.0"))],
                        [],FORMS,prior_exposure=["Example was discussed"])

    def test_review_template_has_no_apparent_votes(self):
        p=self.packet(); draft=review_template(p)
        self.assertIsNone(draft["reviewer_id"])
        self.assertFalse(draft["attests_independent_review"])
        self.assertTrue(all(row["decision"] is None for row in draft["answers"]))
        with self.assertRaises(ValueError): compare_reviews(p,draft,draft)

    def test_comparison_requires_distinct_complete_bound_reviewers(self):
        p=self.packet()
        def review(rid,choice):
            r=review_template(p);r.update(reviewer_id=rid,attests_independent_review=True,signed_at="2026-12-01T00:00:00Z")
            for row in r["answers"]:
                a=next(x for x in p["activities"] if x["key"]==row["key"])
                row.update(decision=choice,library_forms=["L1"] if choice=="library_only" else [],
                           evidence=[a["source_ref"],"library:1"] if choice=="library_only" else [a["source_ref"]],rationale="fixture")
            return r
        a,b=review("rater1","library_only"),review("rater2","undetermined")
        report=compare_reviews(p,a,b)
        self.assertEqual((report["agreed"],report["needs_adjudication"]),(0,2))
        for bad in [dict(b,reviewer_id="rater1"),dict(b,packet_sha256="0"*64),dict(b,answers=[])]:
            with self.assertRaises(ValueError): compare_reviews(p,a,bad)
