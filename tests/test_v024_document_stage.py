"""Draft-only parser results appear only after the exact local preview is confirmed."""
import unittest, hashlib
from unittest.mock import patch
from protocol2proof.document_stage import DocumentStage,StageRefused

class StageTests(unittest.TestCase):
    def test_confirm_scope_exact_bytes_immutable_one_use(self):
        from test_study_drafts import protocol
        p=protocol("3.0")
        stage=DocumentStage()
        raw=b"fixture";out=stage.preview(raw,lambda _: (p,{"warnings":[]}))
        keys=("preview_id","study","version","source_sha256")
        cmd={**{k:out[k] for k in keys},"confirm":True};seen=[]
        for bad in [{**cmd,"version":"1"},{**cmd,"source_sha256":"0"*64},{**cmd,"confirm":1}]:
            with self.assertRaises(StageRefused):stage.confirm(bad,lambda *args:seen.append(args))
        self.assertFalse(seen)
        self.assertEqual(cmd["source_sha256"],hashlib.sha256(raw).hexdigest())
        stage.confirm(cmd,lambda *args:seen.append(args))
        with self.assertRaises(StageRefused):stage.confirm(cmd,lambda *args:seen.append(args))
        self.assertEqual(len(seen),1)

class DocumentEntry(unittest.TestCase):
    def test_actual_document_and_source_receipt_not_json_attestation(self):
        import tempfile
        from pathlib import Path
        from io import BytesIO
        from openpyxl import load_workbook
        from fastapi.testclient import TestClient
        from test_v024_document import word,tables
        from test_study_drafts import write_kit
        from protocol2proof.api import create_app
        from protocol2proof.service import StudyCatalog
        from protocol2proof.draft_document import read_document
        raw=word(tables())
        with tempfile.TemporaryDirectory() as directory:
            kit=Path(directory)/"kit.zip";write_kit(kit)
            client=lambda:TestClient(create_app(catalog=StudyCatalog(kit)))
            c=client()
            p=c.post('/api/study-draft/document/preview',content=raw,headers={'content-type':'application/octet-stream'})
            self.assertEqual(p.status_code,200,p.text);data=p.json()
            args={k:data[k] for k in ('study','version')}
            endpoint='/api/study-draft'
            self.assertNotIn(data['study'],[x['id'] for x in c.get('/api/studies').json()['studies']])
            command={k:data[k] for k in (*args,'source_sha256','preview_id')}
            r=c.post(endpoint+'/document/confirm',json={**command,'confirm':True})
            self.assertEqual(r.status_code,200,r.text)
            result=c.get(endpoint,params=args).json()
            self.assertEqual(result['confirmed_document_sha256'],hashlib.sha256(raw).hexdigest())
            self.assertFalse(result['clinical_signoff'])
            row=next(i for i in result['items'] if i['key']=='A1')
            self.assertEqual(row['forms'],[]);self.assertFalse(row['bulk_ok'])
            draft=c.get(endpoint+'.xlsx',params=args)
            self.assertEqual(draft.status_code,200,draft.text[:20] if draft.status_code!=200 else '')
            book=load_workbook(BytesIO(draft.content),read_only=True)
            self.assertEqual(dict(list(book['README'].values)[1:])['Local document SHA-256'],data['source_sha256'])
            book.close()
            self.assertEqual(c.get(endpoint+'.xlsx',params={**args,'scope':'reviewed'}).status_code,409)
            other=client()
            untrusted,_=read_document(raw)
            r=other.post(endpoint+'/protocol',json=untrusted)
            if r.status_code==200:
                self.assertIsNone(other.get(endpoint,params=args).json()['confirmed_document_sha256'])
            else:self.assertIn(r.status_code,(400,409))
