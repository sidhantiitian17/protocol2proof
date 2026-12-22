"""The home graph follows draft identifiers and the actual visit schedule."""
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fastapi.testclient import TestClient

from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.study_drafts import DraftDesk
from protocol2proof.study_graph import study_graph
from test_study_drafts import STUDY, write_kit


class StudyGraph(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        kit = Path(folder.name) / "kit.zip"
        write_kit(kit)
        catalog = StudyCatalog(kit)
        self.client = TestClient(create_app(catalog=catalog))
        self.view = DraftDesk(catalog).view(STUDY, "1.0")

    def get(self, study=STUDY, version="1.0", **params):
        return self.client.get("/api/study-draft/graph", params=dict(study=study, version=version, **params))

    def test_graph_and_schedule(self):
        g = self.get().json()
        nodes = {n["id"]: n for n in g["nodes"]}
        self.assertEqual(len(nodes), len(g["nodes"]))
        self.assertTrue(all(n["change"] is None for n in nodes.values()))
        self.assertEqual(Counter(n["kind"] for n in nodes.values()), Counter(g["totals"]))
        self.assertFalse(g["truncated"])
        children = defaultdict(set)
        for e in g["edges"]:
            self.assertIn(e["from"], nodes)
            self.assertIn(e["to"], nodes)
            children[e["from"]].add(e["to"])
        self.assertEqual(sum(map(len, children.values())), len(g["edges"]))
        activities = [i for i in self.view["items"] if not i.get("kind")]
        self.assertEqual({n["id"]: n["state"] for n in nodes.values() if n["kind"] == "activity"},
                         {"activity:" + i["key"]: i["state"] for i in activities})
        tables = self.view["tables"]
        for kind, table in (("form", "Forms"), ("visit", "Visits"), ("endpoint", "Endpoints"), ("field", "Fields")):
            self.assertEqual(g["totals"][kind], len(tables[table][1]))
        for form in tables["Form_by_Visit"][1]:
            fid = "form:" + form["FormOID"]
            self.assertEqual({k for k in children[fid] if k.startswith("field:")},
                             {f'field:{r["FormOID"]}:{r["FieldOID"]}' for r in tables["Fields"][1]
                              if r["FormOID"] == form["FormOID"]})
            for visit in tables["Visits"][1]:
                at = children["visit:" + visit["USDM Encounter ID"]]
                self.assertEqual(any(fid in children[a] for a in at), bool(form.get(visit["FolderOID"])), fid)
        self.assertIn("activity:ACT-01", children["endpoint:EP-1"])
        self.assertIn("sdtm:MK:MKORRES", children["field:QGRIP:GRIPVAL"])
        self.assertIn("report:REP-9", children["dmp:MR-1"])
        self.assertNotIn("report:MR-1", children["dmp:MR-1"])

    def test_explicit_field_targets(self):
        fields = self.view["tables"]["Fields"][1]
        before = study_graph(STUDY, "1.0", self.view)["totals"]["sdtm"]

        def field(oid, domain, variable, status="Entered locally"):
            fields.append({"FormOID": "NEW", "FieldOID": oid, "Variable Status": status,
                           "SDTM Target Domain": domain, "SDTM Target Variable": variable})

        field("AI", "ZZ", "ZZTEST", "AI-suggested, not reviewed")
        field("SHARED", "ZZ", "ZZTEST")
        field("LOCAL", "YY", "YYTEST")
        field("LIBRARY", "MK", "MKORRES", "AI-suggested")
        field("HALF", "ZZ", "")
        field("MISSING", "PENDING", "ZZTEST")
        graph = study_graph(STUDY, "1.0", self.view)
        nodes = {n["id"]: n for n in graph["nodes"]}
        self.assertEqual(graph["totals"]["sdtm"], before + 2)
        self.assertEqual(set(graph["groups"]["sdtm"]), {k for k in nodes if k.startswith("sdtm:")})
        self.assertTrue(nodes["sdtm:ZZ:ZZTEST"]["ai"])
        self.assertFalse(nodes["sdtm:YY:YYTEST"]["ai"])
        self.assertFalse(nodes["sdtm:MK:MKORRES"]["ai"])
        self.assertEqual(nodes["sdtm:ZZ:ZZTEST"]["detail"],
                         {"Domain": "ZZ", "Variable": "ZZTEST", "Status": "Suggested target, needs review"})
        self.assertCountEqual([(e["from"], e["to"]) for e in graph["edges"] if e["from"].startswith("field:NEW:")],
                              [("field:NEW:AI", "sdtm:ZZ:ZZTEST"), ("field:NEW:SHARED", "sdtm:ZZ:ZZTEST"),
                               ("field:NEW:LOCAL", "sdtm:YY:YYTEST"), ("field:NEW:LIBRARY", "sdtm:MK:MKORRES")])

    def test_unresolved_library_target(self):
        graph = study_graph(STUDY, "1.0", self.view)
        target = next(n for n in graph["nodes"] if n["id"] == "sdtm:MK:MKSTAT")
        self.assertFalse(target["ai"])
        self.assertEqual(target["detail"]["Status"], "Suggested target, needs review")

    def test_changes_and_unplaced(self):
        graph = self.get(version="2.0", since="1.0").json()
        marks = {n["id"]: n["change"] for n in graph["nodes"] if n["change"]}
        self.assertEqual(marks, {"activity:ACT-01": "changed"})
        self.assertEqual([c["area"] for c in graph["unplaced"]], ["Eligibility"])

    def test_ai_annotations_and_truncation(self):
        fields = self.view["tables"]["Fields"][1]
        fields[0].update({"Variable Status": "AI-suggested, not reviewed", "AI Confidence": "high", "AI Reason": "Units match"})
        fields.extend(dict(fields[0], FieldOID=str(n)) for n in range(220))
        graph = study_graph(STUDY, "1.0", self.view)
        self.assertTrue(graph["truncated"])
        first = next(n for n in graph["nodes"] if n["kind"] == "field")
        self.assertTrue(first["ai"])
        self.assertEqual(first["detail"]["AI reason"], "Units match")
        self.assertEqual(graph["totals"]["field"], len(fields))

    def test_unavailable_and_unknown(self):
        self.assertEqual(self.get("missing").status_code, 404)
        unavailable = self.get("lantern", "1")
        self.assertEqual(unavailable.status_code, 409)
        self.assertIn("participant library", unavailable.json()["detail"])
