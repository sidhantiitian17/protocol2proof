"""The judge's local API settings never execute or copy secrets to the environment."""
import os
from pathlib import Path
import tempfile
import unittest
from protocol2proof.judge_config import Config, load


class JudgeConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / ".env"

    def config(self, contents):
        self.file.write_text(contents, encoding="utf-8")
        return load(self.file)

    def test_missing_and_example_are_offline(self):
        self.assertIsNone(load(self.file))
        self.assertIsNone(load(Path(__file__).resolve().parent.parent / ".env.example"))

    def test_provider_config_with_quotes_and_crlf(self):
        for provider in ("openai", "anthropic", "google"):
            before = os.environ.copy()
            with self.subTest(provider=provider):
                cfg = self.config(f'# Optional API settings\r\nP2P_PROVIDER={provider}\r\nP2P_MODEL="model-1.2"\r\nP2P_API_KEY=\'synthetic-test-credential\'\r\nP2P_SEND_EXCERPTS=yes\r\n')
                self.assertEqual(cfg, Config(provider, "model-1.2", "synthetic-test-credential"))
                self.assertNotIn(cfg.key, repr(cfg))
                self.assertEqual(before, os.environ.copy())

    def test_cloud_requires_explicit_consent_and_key(self):
        prefix = "P2P_PROVIDER=openai\nP2P_MODEL=gpt-4.1-mini\n"
        for tail in ("", "P2P_API_KEY=synthetic-secret\n", "P2P_API_KEY=\nP2P_SEND_EXCERPTS=yes\n",
                     "P2P_API_KEY=replace-me\nP2P_SEND_EXCERPTS=yes\n",
                     "P2P_API_KEY=your-api-key\nP2P_SEND_EXCERPTS=yes\n",
                     "P2P_API_KEY=YOUR_API_KEY_HERE\nP2P_SEND_EXCERPTS=yes\n"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                self.config(prefix + tail)

    def test_bad_values_are_rejected_without_secret_echo(self):
        for contents in (
            "P2P_PROVIDER=offline\nUNKNOWN=synthetic-secret\n",
            "P2P_PROVIDER=offline\nP2P_PROVIDER=offline\n",
            "P2P_PROVIDER=offline\nP2P_API_KEY=$(echo synthetic-secret)\n",
            "P2P_PROVIDER=openai\nP2P_MODEL=https://bad.example/model\nP2P_API_KEY=synthetic-secret\nP2P_SEND_EXCERPTS=yes\n",
            "P2P_PROVIDER='unterminated\n",
            "P2P_PROVIDER=offline\nP2P_API_KEY=\x00synthetic-secret\n",
            "P2P_PROVIDER=offline\nP2P_SEND_EXCERPTS=yes\n",
        ):
            with self.subTest(contents=contents), self.assertRaises(ValueError) as exc:
                self.config(contents)
            self.assertNotIn("synthetic-secret", str(exc.exception))

    def test_refuses_oversize_and_symlink(self):
        with self.assertRaises(ValueError):
            self.config("#" * 65537)
        target = self.file.with_name("target")
        target.write_text("P2P_PROVIDER=offline")
        self.file.unlink()
        try:
            self.file.symlink_to(target)
        except OSError:
            self.skipTest("symlink unavailable")
        with self.assertRaises(ValueError):
            load(self.file)
