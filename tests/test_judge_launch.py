"""Credential handoff stays in a private pipe; a kit requires a separate local opt-in."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from protocol2proof import __main__ as launch

KEY = "judge-fixture-dummy-1234567890"
CONFIG = f"P2P_PROVIDER=openai\nP2P_MODEL=gpt-4.1-mini\nP2P_API_KEY={KEY}\nP2P_SEND_EXCERPTS=yes\n"


class JudgeLaunch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(contextlib.chdir(self.tmp.name))
        Path(".env").write_text(CONFIG)

    def test_child_receives_only_chosen_credential_in_pipe(self):
        with patch("subprocess.run") as run, patch.dict(os.environ, {"OTHER_SECRET":"secret"}):
            run.return_value.returncode = 0
            launch.main(["start"])
        argv, kw = run.call_args.args[0], run.call_args.kwargs
        self.assertIn("judge-api", argv)
        self.assertNotIn(KEY, str((argv, kw["env"])))
        self.assertNotIn("OTHER_SECRET", kw["env"])
        self.assertEqual(json.loads(kw["input"]), {"provider":"openai","model":"gpt-4.1-mini","key":KEY})

    def test_private_kit_requires_separate_consent(self):
        Path("example.zip").touch()
        with patch("subprocess.run") as run, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                launch.main(["start", "--kit", "example.zip"])
            run.assert_not_called()
            launch.main(["start", "--kit", "example.zip", "--allow-model-egress"])
            self.assertIn("judge-api", run.call_args.args[0])
