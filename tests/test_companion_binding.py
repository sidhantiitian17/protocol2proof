"""Synthetic local participant kit. No actual organizer or sponsor data."""
import io,json,tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from docx import Document
from fastapi.testclient import TestClient
from protocol2proof import demo
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from protocol2proof.workflow import ReviewStore


class CompanionBinding(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=ReviewStore(); self.addCleanup(self.store.close)
    def kit(self,name,version="1.0",suffix="",indent=None):
        kit=Path(self.tmp.name)/(name+".zip")
        document=Document(); table=document.add_table(rows=0,cols=2)
        for k,v in [("Item","Entry"),("Sponsor Protocol Identifier:","DEMO-123"),("Version Number:",version)]:
            cells=table.add_row().cells;cells[0].text=k;cells[1].text=v
        document.add_paragraph("Synthetic appendix "+suffix)
        raw=io.BytesIO();document.save(raw)
        with ZipFile(kit,"w") as z:
            prefix="Protocols/Protocols/NEST3.0_Digital_Protocols/DEMO-123_"
            z.writestr(prefix+"USDM_v4_Protocol_V1.0.json",json.dumps(demo.protocol(study_id="DEMO-123"),indent=indent))
            z.writestr(prefix+"Protocol_V1.0_ICH-M11.docx",raw.getvalue())
        return StudyCatalog(kit,library_reader=lambda _:demo.library())
    def test_wrong_companion_identity_refuses_review_even_for_clean_edc_row(self):
        with TestClient(create_app(catalog=self.kit("wrong","2.0"),store=self.store)) as client:
            scope={"study":"DEMO-123","version":"1.0"}
            view=client.get("/api/study",params=scope).json()
            self.assertIn("IDENTITY_MISMATCH",[i["code"] for i in view["reconciliation"]["issues"]])
            q=client.get("/api/queue",params=scope).json()
            row=next(r for r in q["rows"] if r["family"]=="ecrf")
            body={k:row[k] for k in ("family","row_id","expected_token")}
            body.update(build_id=q["build_id"],reviewer="Local label",reason="Fixture",decision="accept")
            self.assertEqual(409,client.post("/api/decision",params=scope,json=body).status_code)
            self.assertEqual("conflicting_companion",view["source_binding"]["scope"])
            self.assertEqual([],client.get("/api/history",params=scope).json()["history"])
    def test_changed_companion_text_or_raw_source_is_a_distinct_review_build(self):
        cat1=self.kit("original")
        cat2=self.kit("different",suffix="REVISED")
        cat3=self.kit("source",indent=2)
        qs=[self.store.queue(cat.build("DEMO-123","1.0")) for cat in (cat1,cat2,cat3)]
        self.assertEqual(3,len({q["build_id"] for q in qs}))
        self.assertNotEqual(cat1.view("DEMO-123","1.0")["source_binding"]["protocol_sha256"],
                            cat3.view("DEMO-123","1.0")["source_binding"]["protocol_sha256"])
        self.assertNotEqual(qs[0]["rows"][0]["expected_token"],qs[1]["rows"][0]["expected_token"])

    def test_changed_companion_invalidates_existing_evidence_approval(self):
        cat1=self.kit("before");cat2=self.kit("after",suffix="second edition")
        initial=cat1.build("DEMO-123","1.0");updated=cat2.build("DEMO-123","1.0")
        q=self.store.queue(initial);r=next(x for x in q["rows"] if x["family"]=="ecrf" and not x["blockers"])
        decision={k:r[k] for k in ("family","row_id","expected_token")}
        decision.update(build_id=q["build_id"],reviewer="Reviewer",reason="USDM draft only",decision="accept")
        self.store.decide(initial,**decision)
        self.assertEqual([],self.store.history(updated))
        with self.assertRaisesRegex(ValueError,"STALE_BUILD"): self.store.decide(updated,**decision)
        impact=self.store.amend(initial,updated)
        self.assertEqual([r["row_id"]],[s["row_id"] for s in impact["stale"]])
        self.assertEqual([],impact["preserved"])
