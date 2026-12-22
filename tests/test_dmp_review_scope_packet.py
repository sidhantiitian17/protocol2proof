"""Synthetic contributor fixtures: no clinical or participant labels."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import unittest

from test_library import workbook
from test_dmp_review_queue import obligation, item, report
from protocol2proof.library import load_library
from protocol2proof.dmp_candidates import review_candidates

def queue(items, reports):
    return review_candidates({"study_id":"DEMO","version":"1","obligations":[obligation(),obligation("o2",visit="v2")]},
                             {"dmp":items,"reports":reports})

class ReviewScope(unittest.TestCase):
    def test_scoped_catalogue_items_do_not_reach_an_incompatible_visit(self):
        i=item(); i["encounter_ids"]=["v2"]
        groups=queue([i],[report()])["groups"]
        self.assertEqual(["o2"],[o["id"] for g in groups for o in g["obligations"]])

    def test_only_report_not_in_scope_keeps_item_but_marks_report_unresolved(self):
        r=report();r["encounter_id"]="v1"
        groups=queue([item()],[r])["groups"]
        states={o["id"]:g["candidates"][0]["report"]["status"] for g in groups for o in g["obligations"]}
        self.assertEqual({"o1":"catalogue_reference","o2":"unresolved"},states)

    def test_unknown_item_scope_and_explicit_negative_scope_abstain(self):
        for patch in ({"study_id":"ANOTHER"},{"study_version":"2"},{"encounter_ids":[]},{"scope":{"phase":"X"}},{"condition":"night only"},{"unit":"incompatible"}):
            with self.subTest(patch=patch):self.assertEqual([],queue([dict(item(),**patch)],[report()])["groups"])

class ReviewPacket(unittest.TestCase):
    def test_foreign_cell_or_unpinned_source_not_presented_as_bound_metadata(self):
        from protocol2proof.dmp_candidates import review_candidates
        i=item();i["evidence"]=["D.xlsx#DMP_Items!2"]
        led={"study_id":"DEMO","version":"1","obligations":[obligation()]}
        for ptr,digest in (("D.xlsx#DMP_Items!H3","a"*64),("D.xlsx#Other!H2","a"*64),("D.xlsx#DMP_Items!H2","b"*64)):
            with self.subTest(ptr=ptr,digest=digest):
                i["review_metadata"]={"cross_form":{"value":"untrusted","pointer":ptr,"workbook_sha256":digest}}
                lib={"dmp":[i],"reports":[report()],"files":{"D.xlsx":"a"*64}}
                v=review_candidates(led,lib)["groups"][0]["candidates"][0]["review_packet"]
                self.assertEqual({},v["item_metadata"])

    def test_review_uses_source_cells_for_cross_form_role_window_and_prose_not_threshold(self):
        with TemporaryDirectory() as d:
            root=Path(d); names=["Library_Data_Management_Plan.xlsx","Library_Report_List.xlsx"]
            (root/names[0]).write_bytes(workbook({"DMP_Items":[["ItemID","ReportID","Data Review Check","PrimaryDomain","Cross Form","Role","Threshold/Range"],["I","R","Review lunar pressure","XY","Synthetic comparator form","Pilot reviewer","If 2 per hour"]]}))
            (root/names[1]).write_bytes(workbook({"ReviewReports":[["ReportID","Report","Typical filter / visits","Purpose"],["R","Sample list","Evening only","Investigate synthetic records"]]}))
            lib=load_library(root); led={"study_id":"DEMO","version":"1","obligations":[obligation()]}
            candidate=review_candidates(led,lib)["groups"][0]["candidates"][0]
            msg=candidate.get("review_packet")
            self.assertIsInstance(msg,dict,"no auditable reviewer packet")
            self.assertEqual(msg["status"],"requires_study_evidence")
            cell=msg["item_metadata"]["cross_form"]
            self.assertEqual(cell,{"value":"Synthetic comparator form","pointer":names[0]+"#DMP_Items!E2","workbook_sha256":sha256((root/names[0]).read_bytes()).hexdigest()})
            self.assertEqual("Pilot reviewer",msg["item_metadata"]["responsible_role"]["value"])
            self.assertEqual("If 2 per hour",msg["item_metadata"]["threshold_prose"]["value"])
            self.assertEqual("Evening only",msg["report_metadata"]["visit_filter"]["value"])
            self.assertIn("CONFIRM_REPORT_FILTER",msg["required_evidence"])
            self.assertIn("CONFIRM_CROSS_FORM_SCOPE",msg["required_evidence"])
            self.assertIn("SUPPLY_TYPED_THRESHOLD_CONTEXT",msg["required_evidence"])
            self.assertNotIn("threshold",candidate)
