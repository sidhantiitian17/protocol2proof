"""Independent invented catalogue. No reference samples or private rows."""
from copy import deepcopy
import unittest
from protocol2proof.service import StudyCatalog

def obligation(oid="o1", *, visit="v1", concept="Lunar pressure", domain="XY"):
    return dict(id=oid,design_id="design",activity_id="a",concept_id="c",encounter_id=visit,
                concept=concept,domain=domain,evidence=["/concept/1",f"/visit/{visit}"])

def item(i="I", *, domain="XY", description="Review lunar pressure with the site.", report="R"):
    return dict(id=i,domain=domain,review_text=description,threshold_text="If more than 7 per month",
                report_id=report,evidence=["catalogue:dmp:"+i])
def report(r="R"):
    return dict(id=r,label="Test listing",evidence=["catalogue:report:"+r])

class DmpReviewer(unittest.TestCase):
    def test_catalogue_queue_groups_source_visits_but_never_links_or_approves(self):
        obs=[obligation(),obligation("o2",visit="v2"),obligation("o3",concept="Unmatched")]
        lib={"dmp":[item(),item("X",domain="ZZ"),item("Y",description="Compare lunar pressures"),
                    item("Z",description="Pressure from a lunar sample")],"reports":[report()]}
        ledger=dict(study_id="DEMO",version="1",obligations=obs)
        before=deepcopy((ledger,lib))
        from protocol2proof.dmp_candidates import review_candidates
        q=review_candidates(ledger,lib)
        self.assertEqual("review_only",q["status"])
        self.assertEqual((4,3,2,1,1),tuple(q["counts"][k] for k in
                        ("catalogue_items","obligations","obligations_with_candidates","groups_with_candidates","candidate_pairs")))
        g,=q["groups"];i,=g["candidates"]
        self.assertEqual(("I","R","catalogue_reference"),(i["item_id"],i["report"]["id"],i["report"]["status"]))
        self.assertEqual(["catalogue:dmp:I"],i["item_evidence"]);self.assertEqual(["catalogue:report:R"],i["report"]["evidence"])
        self.assertEqual(["o1","o2"],[ob["id"] for ob in g["obligations"]]);self.assertTrue(all(ob["evidence"] for ob in g["obligations"]))
        self.assertEqual("If more than 7 per month",i["threshold_text"]);self.assertNotIn("threshold",i)
        self.assertNotIn("classification",i);self.assertNotIn("approved",i)
        self.assertEqual(before,(ledger,lib))

    def test_absent_ambiguous_report_ids_and_scopes_cannot_fabricate_reference_or_applicability(self):
        from protocol2proof.dmp_candidates import review_candidates
        no_witness=item("EMPTY");no_witness["evidence"]=[]
        no_source=obligation("oX");no_source["evidence"]=[]
        q=review_candidates(dict(study_id="DEMO",version="1",obligations=[obligation(),no_source,
             obligation("o2",concept="Lunar"),obligation("o3",domain="ALL")]),
             {"dmp":[item("NONE",report=None), item("DUP",report="R"), item("LOST",report="OTHER"),
                     item("COLLIDE"),item("COLLIDE"),no_witness],"reports":[report(),report(),report("NONE")]})
        g,=q["groups"];actual={x["item_id"]:x["report"] for x in g["candidates"]}
        self.assertEqual({"NONE":"not_specified","DUP":"unresolved","LOST":"unresolved"},{k:v["status"] for k,v in actual.items()})
        self.assertIsNone(actual["NONE"]["id"]);self.assertTrue(all(not x["evidence"] for x in actual.values()))
        self.assertEqual(1,q["counts"]["obligations_with_candidates"])

    def test_public_catalogue_method_returns_empty_queue_without_mutating_study(self):
        cat=StudyCatalog();before=deepcopy(cat.view("lantern","1"))
        self.assertTrue(callable(getattr(cat,"dmp_candidates",None)),"read-only candidate service missing")
        result=cat.dmp_candidates("lantern","1")
        self.assertEqual("review_only",result["status"]); self.assertEqual([],result["groups"])
        self.assertGreater(result["counts"]["obligations"],0);self.assertEqual(before,cat.view("lantern","1"))
