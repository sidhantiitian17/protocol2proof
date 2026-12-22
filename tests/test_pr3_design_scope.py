"""Synthetic source-bound trial design controls."""
import unittest
from protocol2proof.draft_design import trial_design, endpoints, critical_data, visit_checks

class Design(unittest.TestCase):
    def test_no_fabricated_summary_or_category(self):
        d = {"population":{"plannedSex":[{"decode":"Unknown"}]},"studyPhase":{"code":"X1","decode":"Stage A"},
             "eligibilityCriteria":[{"name":"Unknown category"}]}
        t,_ = trial_design({"versionIdentifier":"1"},d,[],"T")
        rows={x["TSPARMCD"]:x for x in t["SDTM_TS"]}
        self.assertNotIn("SEXPOP",rows)
        self.assertIsNone(rows["TPHASE"].get("TSVCDREF"))
        self.assertIsNone(t["SDTM_TI"][0]["IECAT"])

    def test_unknown_epoch_and_unscheduled_day(self):
        d={"arms":[{"id":"A","name":"test"}],"studyCells":[{"armId":"A","epochId":"missing","elementIds":["X"]}]}
        plan=[{"Visit":"Unscheduled","Type":"Unscheduled","TargetDay":5,"WindowBefore(days)":1,"WindowAfter(days)":1,"Timing (protocol)":"","USDM Encounter ID":"v"}]
        t,notes=trial_design({"versionIdentifier":"1"},d,plan,"T")
        self.assertEqual(t["SDTM_TA"],[])
        self.assertIsNone(t["SDTM_TV"][0]["VISITDY"])
        self.assertTrue(any("cell" in n.lower() for n in notes))
        self.assertEqual(visit_checks(plan,{"forms":([],[]),"fields":([],[])},{"visit_date":{"domain":"SV","form":"X","question":"X"}}),([],[]))

    def test_disconnected_endpoint_no_ctq(self):
        d={"objectives":[{"endpoints":[{"id":"E","level":{"decode":"primary"},"text":"Q"}]}],
           "scheduleTimelines":[{"instances":[{"encounterId":"a","activityIds":["x"]}]}]}
        e=endpoints(d,lambda _:{"measuredByActivityIds":"x","assessedAtEncounterIds":"b"},
                    [{"USDM Encounter ID":"b","Visit":"follow-up"}])
        self.assertEqual(critical_data(e,{"x":["F"]},{"F":{"domain":"Q","name":"form"}}),[])
