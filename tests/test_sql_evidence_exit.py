from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from protocol2proof.synthetic_sql_proof import main


class ExitEvidence(unittest.TestCase):
    def test_empty_external_report_must_not_yield_success_exit(self):
        with TemporaryDirectory() as tmp:
            fixture = Path(tmp, "raw.json")
            fixture.write_text("{}")
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["summarise", "baseline", str(fixture)])
            self.assertEqual(json.loads(output.getvalue())["summary"]["verdict"], "INCOMPLETE")
            self.assertEqual(code, 2)
