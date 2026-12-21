import copy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from protocol2proof import sealed_holdout as holdout

PACK = Path(__file__).parent / "fixtures" / "holdout" / "alderglass"
PIN = "a4aa56817c8ac388e3e34b755e30fb9ff21f4836e5a68a6c0d2fc2f630918fe6"


class SealedHoldout(unittest.TestCase):
    def test_witnesses_and_receipts_independent_of_expected_answers(self):
        result = holdout.run(PACK, PIN)
        self.assertEqual(result["status"], "PASS", result["failed"])
        self.assertEqual(len(result["checks"]), 28)
        self.assertEqual(len(result["observed"]["versions"]), 2)
        self.assertEqual(result["observed"]["review"]["recorded_events"], 1)
        self.assertFalse(result["clinically_validated"])
        self.assertEqual(result["manifest_sha256"], PIN)

    def test_oracle_mismatch_is_scored_not_tuned(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "pack"
            shutil.copytree(PACK, p)
            orig = holdout.run(p, PIN)
            data = json.loads((p / "oracle.json").read_text())
            data["versions"][1]["fields"] = []
            old = sha256((p / "oracle.json").read_bytes()).hexdigest()
            raw = json.dumps(data).encode()
            (p / "oracle.json").write_bytes(raw)
            with self.assertRaises(ValueError):
                holdout.run(p, PIN)
            m = (p / "MANIFEST.sha256").read_text().replace(old, sha256(raw).hexdigest())
            (p / "MANIFEST.sha256").write_text(m)
            new = holdout.run(p, sha256(m.encode()).hexdigest())
            self.assertEqual(new["observed"], orig["observed"])
            self.assertEqual(new["failed"], ["2.0:fields"])
            self.assertEqual(new["status"], "FAIL")

    def test_incomplete_corrupted_or_wrong_scope_cannot_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "pack"; shutil.copytree(PACK, p)
            with self.assertRaises(ValueError):
                holdout.run(p, "0" * 64)
            (p / "protocol-2.json").write_text("{}")
            with self.assertRaises(ValueError):
                holdout.run(p, PIN)
        expected=json.loads((PACK / "oracle.json").read_bytes())
        observed=holdout.run(PACK,PIN)["observed"]
        for bad in (dict(expected,versions=[]),dict(expected,export={}),dict(expected,amendment={})):
            with self.assertRaises(ValueError):
                holdout.score(observed,bad)
        observed=copy.deepcopy(observed); observed["export"]["matching_family_rows"]=False
        self.assertIn("export:matching_family_rows",holdout.score(observed,expected)["failed"])

class SeparatedRunnerAndScorer(unittest.TestCase):
    def test_two_roles_exchange_only_committed_predictions(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            runner=base/"runner"; runner.mkdir()
            scorer=base/"scorer"; scorer.mkdir()
            for name in ("protocol-1.json","protocol-2.json","catalog.json","MANIFEST.sha256"):
                shutil.copy(PACK/name,runner/name)
            for name in ("MANIFEST.sha256","oracle.json"):
                shutil.copy(PACK/name,scorer/name)
            submission=holdout.predict(runner,PIN)
            digest=sha256(submission).hexdigest()
            result=holdout.grade(scorer,PIN,submission,digest)
            self.assertEqual(result["status"],"PASS")
            self.assertEqual(result["prediction_sha256"],digest)
            with self.assertRaisesRegex(ValueError,"prediction digest"):
                holdout.grade(scorer,PIN,submission+b" ",digest)
            changed=json.loads(submission)
            changed["manifest_sha256"]="0"*64
            raw=json.dumps(changed).encode()
            with self.assertRaisesRegex(ValueError,"submission identity"):
                holdout.grade(scorer,PIN,raw,sha256(raw).hexdigest())
