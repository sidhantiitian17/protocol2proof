"""Synthetic quickstart controls; no installation or provider traffic."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import judge_setup


class QuickstartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".env.example").write_text("P2P_PROVIDER=offline\n")
        (self.root / "requirements.txt").write_text("example==1.2.3\n")
        self.python = judge_setup.venv_python(self.root)

    def bootstrap(self):
        self.python.parent.mkdir(parents=True, exist_ok=True)
        self.python.touch()
        (self.root / ".venv" / "pyvenv.cfg").touch()

    def test_setup_creates_private_template_and_reuses_existing_env(self):
        def fake_run(cmd, **kwargs):
            if "venv" in cmd:
                self.bootstrap()
            return subprocess.CompletedProcess(cmd, 0)
        with patch.object(judge_setup.subprocess, "run", side_effect=fake_run) as run:
            self.assertEqual(judge_setup.main([], root=self.root), 0)
            env = self.root / ".env"
            self.assertEqual(env.read_bytes(), (self.root / ".env.example").read_bytes())
            if os.name == "posix":
                self.assertEqual(env.stat().st_mode & 0o777, 0o600)
            env.write_text("P2P_PROVIDER=offline\n# already edited")
            self.assertEqual(judge_setup.main([], root=self.root), 0)
            self.assertTrue(env.read_text().endswith("# already edited"))
            self.assertEqual(sum("venv" in c.args[0] for c in run.call_args_list), 1)
            self.assertEqual(sum("pip" in c.args[0] for c in run.call_args_list), 2)

    def test_start_forwards_only_intended_flags_without_install_or_key(self):
        self.bootstrap()
        (self.root / ".env").write_text("P2P_API_KEY=synthetic-private-key")
        with patch.dict(os.environ, {"P2P_API_KEY": "synthetic-ambient-key"}), patch.object(
                judge_setup.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(judge_setup.main(["start", "--kit", "sample.zip", "--allow-model-egress"], root=self.root), 0)
            actual = run.call_args
            self.assertEqual(actual.args[0], [str(self.python), "-m", "protocol2proof", "start", "--kit", "sample.zip", "--allow-model-egress"])
            self.assertEqual(actual.kwargs["cwd"], self.root)
            self.assertNotIn("P2P_API_KEY", actual.kwargs["env"])

    def test_port_is_only_forwarded_when_starting(self):
        self.bootstrap()
        with patch.object(judge_setup.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            for arguments in (["--port", "9000"], ["start", "--port", "0"],
                              ["start", "--port", "65536"], ["start", "--port", "oops"]):
                with self.assertRaises(SystemExit) as exc:
                    judge_setup.main(arguments, root=self.root)
                self.assertNotEqual(exc.exception.code, 0)
            run.assert_not_called()
            self.assertEqual(judge_setup.main(["start", "--offline", "--port", "9000"], root=self.root), 0)
            self.assertEqual(run.call_args.args[0][-3:], ["--offline", "--port", "9000"])

    def test_refuses_bad_paths_and_missing_runtime(self):
        with patch.object(judge_setup.subprocess, "run") as run:
            self.assertEqual(judge_setup.main(["start"], root=self.root), 1)
            (self.root / ".env").mkdir()
            self.assertEqual(judge_setup.main([], root=self.root), 1)
            run.assert_not_called()

    def test_install_proxy_is_not_forwarded_to_runtime(self):
        self.bootstrap()
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://proxy.example:3128", "NO_PROXY": "localhost",
                                     "PIP_INDEX_URL": "https://untrusted.example", "P2P_API_KEY": "synthetic-key"}), patch.object(
                judge_setup.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(judge_setup.main([], root=self.root), 0)
            install = run.call_args
            self.assertEqual(install.kwargs["env"]["HTTPS_PROXY"], "http://proxy.example:3128")
            self.assertEqual(install.kwargs["env"]["NO_PROXY"], "localhost")
            self.assertNotIn("PIP_INDEX_URL", install.kwargs["env"])
            self.assertNotIn("P2P_API_KEY", install.kwargs["env"])
            self.assertIn("https://pypi.org/simple", install.args[0])
            self.assertEqual(judge_setup.main(["start"], root=self.root), 0)
            self.assertNotIn("HTTPS_PROXY", run.call_args.kwargs["env"])
            self.assertNotIn("NO_PROXY", run.call_args.kwargs["env"])

    def test_failed_dependency_install_keeps_existing_credentials_private(self):
        self.bootstrap()
        env = self.root / ".env"
        original = "P2P_API_KEY=synthetic-private-key"
        env.write_text(original)
        from io import StringIO
        from contextlib import redirect_stderr
        stderr = StringIO()
        with redirect_stderr(stderr), patch.object(judge_setup.subprocess, "run", side_effect=
                subprocess.CalledProcessError(1, ["pip"], stderr="synthetic-secret")):
            self.assertEqual(judge_setup.main([], root=self.root), 1)
        self.assertEqual(env.read_text(), original)
        self.assertIn("pinned dependencies", stderr.getvalue())
        self.assertNotIn("synthetic-secret", stderr.getvalue())
        self.assertNotIn("synthetic-private-key", stderr.getvalue())

    def test_refuses_symlinked_env(self):
        target = self.root / "private"
        target.write_text("leave alone")
        try:
            (self.root / ".env").symlink_to(target)
        except OSError:
            self.skipTest("symlink unavailable")
        with patch.object(judge_setup.subprocess, "run") as run:
            self.assertEqual(judge_setup.main([], root=self.root), 1)
            run.assert_not_called()
        self.assertEqual(target.read_text(), "leave alone")
