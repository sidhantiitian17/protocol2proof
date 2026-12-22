import unittest
from io import BytesIO
from openpyxl import load_workbook
from protocol2proof import value_sheet as m
class Sheet(unittest.TestCase):
    def test_roundtrip(self):
        v={"value_scope":["S","1","source"],"value_revision":0,"history":[],"gaps":[dict(key="k",label="L",field="F",basis="B")]}
        def book(val):
            b=load_workbook(BytesIO(m.template(v)));b.active.cell(3,5,val)
            f=BytesIO();b.save(f);return f.getvalue()
        self.assertEqual(m.read(book("hello"),v),[dict(key="k",basis="B",value="hello")])
        with self.assertRaises(ValueError):m.read(book("=1"),v)
        with self.assertRaises(ValueError):m.read(book("hello"),{**v,"value_revision":1})
    def test_http_select_stale_and_replay(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from protocol2proof.study_drafts import DraftDesk
        from protocol2proof.service import StudyCatalog
        from test_study_drafts import write_kit,STUDY
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as tmp:
            kit=Path(tmp)/"s.zip";write_kit(kit);desk=DraftDesk(StudyCatalog(kit));app=FastAPI()
            async def body(r,*a,**kw):return await r.body()
            async def js(r):return await r.json()
            m.attach_sheet(app,desk,js,body)
            c=TestClient(app);q=dict(study=STUDY,version="1.0");prefix="/api/study-draft/value-sheet"
            b=load_workbook(BytesIO(c.get(prefix+".xlsx",params=q).content));s=b.active
            selected=[]
            for row in list(s.rows)[2:]:
                if row[0].value.endswith(("Vendor name","DTA version")):
                    row[4].value="Demo";selected.append(row[0].value)
            self.assertGreaterEqual(len(selected),2)
            buf=BytesIO();b.save(buf)
            def preview():
                r=c.post(prefix+"/preview",params=q,content=buf.getvalue(),headers={"Content-Type":m.MIME});self.assertEqual(r.status_code,200,r.text);return r.json()["stage"]
            def save(tok,keys):return c.post(prefix+"/save",params=q,json=dict(stage=tok,selected=keys,reviewer="Local",confirm_local=True))
            t,u=preview(),preview()
            self.assertEqual(save(t,["unknown"]).status_code,400)
            self.assertEqual(desk.values.history(STUDY,"1.0"),[])
            self.assertEqual(save(t,selected[:1]).json()["recorded"],1)
            self.assertEqual(save(t,selected[:1]).status_code,409)
            self.assertEqual(save(u,selected[1:]).status_code,409)
            self.assertEqual([h["key"] for h in desk.values.history(STUDY,"1.0")],selected[:1])
