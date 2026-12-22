"""Only the smoke-test server uses this synthetic catalogue. Production inputs stay unchanged."""
from hashlib import sha256
import json
from pathlib import Path
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog

SOURCE = Path(__file__).parent / "browser_fixtures" / "orbit-review.json"

class BrowserCatalog(StudyCatalog):
    def _read_inputs(self,study,version):
        payload,library,companion,digest=super()._read_inputs(study,version)
        if (study,version)==("orbit","1"):
            raw=SOURCE.read_bytes()
            library={"files":{SOURCE.name:sha256(raw).hexdigest()},**{
                family:[{**row,"evidence":[f"{SOURCE.name}#/{family}/{n}"]}
                        for n,row in enumerate(rows)]
                for family,rows in json.loads(raw).items()
            }}
        return payload,library,companion,digest

def fixture_app():
    return create_app(catalog=BrowserCatalog())
