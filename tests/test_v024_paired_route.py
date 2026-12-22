from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import unittest
from fastapi.testclient import TestClient
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from test_paired_document import word,register


class PairedRoute(unittest.TestCase):
    def test_confirmation_acknowledges_existing_selected_bytes_only(self):
        with TemporaryDirectory() as directory:
            kit=Path(directory)/"kit.zip";raw=word("Registered fixture")
            with ZipFile(kit,"w") as z:register(z,"TEST-123",raw)
            catalog=StudyCatalog(kit);c=TestClient(create_app(catalog=catalog))
            base='/api/study-draft/document'
            p=c.post(base+'/preview',content=raw,headers={'content-type':'application/octet-stream'})
            self.assertEqual(p.status_code,200,p.text);p=p.json()
            self.assertFalse(p['report']['standalone_word_reconstruction'])
            self.assertFalse(p['report']['cover_identity_verified'])
            cmd={k:p[k] for k in ('preview_id','study','version','source_sha256')}
            wrong=c.post(base+'/confirm',json={**cmd,"study":"WRONG-123","confirm":True})
            self.assertEqual(wrong.status_code,409)
            r=c.post(base+'/confirm',json={**cmd,"confirm":True});self.assertEqual(r.status_code,200,r.text)
            self.assertFalse(r.json()['added']);self.assertFalse(r.json()['attestation']['review_state_changed'])
            self.assertEqual(r.json()['attestation']['scope'],'registered_bytes_only')
            self.assertEqual(c.post(base+'/confirm',json={**cmd,"confirm":True}).status_code,409)
            self.assertFalse(catalog.uploads);self.assertFalse(catalog.document_receipts)
