"""Regression checks using only the independently authored synthetic PR kit."""
from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
import unittest
from openpyxl import load_workbook
from test_study_drafts import write_kit,library,STUDY
from protocol2proof.service import StudyCatalog
from protocol2proof.study_drafts import DraftDesk,MappingStore,check_decisions

class VersionedHistory(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.store=MappingStore()
        self.desk=self.open("baseline",library())
    def open(self,name,books):
        path=self.root/(name+".zip");write_kit(path,books)
        return DraftDesk(StudyCatalog(path),self.store)
    def item(self,desk,version):
        return next(i for i in desk.view(STUDY,version)["items"] if i["key"]=="ACT-02")
    def decide(self,desk,version,action="approve"):
        i=self.item(desk,version)
        entry=dict(key=i["key"],action=action,dep_hash=i["dep_hash"])
        if action=="approve": entry["forms"]=["QGRIP"]
        req={"reviewer":"Synthetic","reason":"Reviewed override","items":[entry]}
        ds=check_decisions(req,desk.view(STUDY,version)["items"],desk._bound()[1]);ds[0]["parts"]={**ds[0]["parts"],"selected_dependencies":desk.selected_pin(ds[0]["forms"])}
        self.store.add(STUDY,version,ds)
    def test_no_backward_or_forward_auto_authority(self):
        self.decide(self.desk,"1.0")
        self.assertNotEqual(self.item(self.desk,"2.0")["state"],"approved")
        self.assertEqual(self.item(self.desk,"2.0")["amendment_review"],"eligible_for_reconfirmation")
        self.assertEqual(self.item(self.desk,"1.0")["amendment_review"],"no_prior_decision")
        self.decide(self.desk,"2.0","reject")
        self.assertEqual(self.item(self.desk,"1.0")["state"],"approved")
    def test_override_field_and_downstream_change_revoke_even_same_version(self):
        self.decide(self.desk,"1.0")
        for sheet,book,column in [('Fields','eCRF_Specification',3),('Codelists','eCRF_Specification',3),('ReviewReports','Report_List',2)]:
            books=library();w=load_workbook(BytesIO(books[book]));ws=w[sheet]
            cell=ws.cell(2,column);cell.value='changed on purpose'
            output=BytesIO();w.save(output);books[book]=output.getvalue()
            self.assertEqual(self.item(self.open(sheet,books),"1.0")["state"],"stale",sheet)

    def test_revision_and_unrelated_form(self):
        from fastapi import HTTPException
        i=self.item(self.desk,"1.0")
        self.decide(self.desk,"1.0")
        req=dict(reviewer="Synthetic",reason="Different opinion",items=[dict(key=i["key"],action="reject",dep_hash=i["dep_hash"])])
        with self.assertRaises(HTTPException):
            check_decisions(req,self.desk.view(STUDY,"1.0")["items"],self.desk._bound()[1])
        books=library();w=load_workbook(BytesIO(books["eCRF_Specification"]))
        for r in w["Fields"].iter_rows(min_row=2):
            if r[0].value=="QCYC":r[2].value="Unrelated field label changed"
        o=BytesIO();w.save(o);books["eCRF_Specification"]=o.getvalue()
        self.assertEqual(self.item(self.open("irrelevant",books),"1.0")["state"],"approved")

    def test_pin_is_pure_and_open_revision_remains_current(self):
        from protocol2proof.study_drafts import canonical
        i=self.item(self.desk,"1.0")
        tables=self.desk._bound()[2]
        snapshot=canonical(tables)
        pin=self.desk.selected_pin(["QGRIP"])
        self.assertEqual(snapshot,canonical(tables))
        self.assertEqual(pin,self.desk.selected_pin(["QGRIP"]))
        self.assertEqual(i["dep_hash"],self.item(self.desk,"1.0")["dep_hash"])

    def test_unpinned_legacy_approve_is_stale_and_not_emitted(self):
        i=next(x for x in self.desk.items(STUDY,"1.0")[1] if x["key"]=="ACT-01")
        self.store.add(STUDY,"1.0",[dict(key=i["key"],action="approve",forms=["QGRIP"],
            new_name="",new_log="",reviewer="Synthetic",reason="",bulk=False,
            dep_hash=i["dep_hash"],parts=i["parts"])])
        view=self.desk.view(STUDY,"1.0",reviewed=True)
        self.assertEqual(next(x for x in view["items"] if x["key"]==i["key"])["state"],"stale")
        self.assertEqual(view["tables"]["Forms"][1],[])
