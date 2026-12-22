import io,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
class PinnedSchemaAcquisition(unittest.TestCase):
    def test_rejects_wrong_bytes_before_publishing_any_grammar(self):
        from protocol2proof.fetch_define_schemas import fetch
        with tempfile.TemporaryDirectory() as tmp,patch("protocol2proof.fetch_define_schemas.urlopen",side_effect=lambda *a,**kw:io.BytesIO(b"wrong")):
            out=Path(tmp)/"xsd"
            with self.assertRaisesRegex(ValueError,"digest"):fetch(out)
            self.assertFalse(out.exists())
