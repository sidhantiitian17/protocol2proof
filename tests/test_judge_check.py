"""The one-question API check: same path as Ask, simulated replies, nothing secret printed."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import httpx

import judge_setup
from protocol2proof import __main__ as launch
from protocol2proof.judge_config import Config
from protocol2proof.judge_providers import UNUSABLE
from test_judge_providers import envelope

KEY = "synthetic-check-credential"


def run(reply, provider="google"):
    seen, out = [], io.StringIO()
    def handle(request):
        seen.append(json.loads(request.content))
        if isinstance(reply, Exception):
            raise reply
        return reply
    with contextlib.redirect_stdout(out):
        code = launch.check(Config(provider, "model-1", KEY), transport=httpx.MockTransport(handle))
    return code, out.getvalue(), seen


def said(text, sources):
    return httpx.Response(200, json=envelope("google", json.dumps({"answer": [{"text": text, "sources": sources}], "missing": ""})))


class Check(unittest.TestCase):
    def setUp(self):
        paused = patch("protocol2proof.judge_providers.time.sleep")
        self.sleep = paused.start()
        self.addCleanup(paused.stop)

    def test_only_a_busy_server_is_asked_again_and_at_most_twice(self):
        for replies, calls, code in (([503, 200], 2, 0), ([500, 503, 200], 3, 0), ([503] * 5, 3, 1), ([429, 200], 1, 1), ([401, 200], 1, 1), ([400, 200], 1, 1)):
            with self.subTest(replies=replies):
                left, seen = list(replies), []
                def handle(request):
                    seen.append(request)
                    status = left.pop(0)
                    return said("x", ["S1"]) if status == 200 else httpx.Response(status)
                with contextlib.redirect_stdout(io.StringIO()):
                    got = launch.check(Config("google", "model-1", KEY), transport=httpx.MockTransport(handle))
                self.assertEqual((got, len(seen)), (code, calls))

    def test_one_question_about_the_invented_study_only(self):
        code, out, seen = run(said("Nothing here is supported on Day 999.", ["S1"]))
        self.assertEqual((code, len(seen)), (0, 1))
        self.assertIn(launch.QUESTION, json.dumps(seen[0]))
        self.assertIn("API call: works", out)
        self.assertIn("1 sentences removed", out)

    def test_a_supported_sentence_is_shown_with_its_source(self):
        body = json.loads(run(said("x", ["S1"]))[2][0]["contents"][0]["parts"][0]["text"])
        p = next(p for p in body["input"]["passages"] if p["text"].endswith(".") and len(p["text"]) > 12)
        code, out, _ = run(said(p["text"], [p["id"]]))
        self.assertEqual(code, 0)
        self.assertIn("Answer: " + p["text"], out)
        self.assertIn(p["title"], out)

    def test_each_failure_names_its_cause_and_never_the_key_or_provider_text(self):
        for reply, words in ((httpx.Response(400, text=KEY + " private"), "rejected the request"), (httpx.Response(401, text=KEY + " private"), "refused the API key"),
                             (httpx.Response(403, text=KEY + " private"), "refused the API key"), (httpx.Response(404, text=KEY + " private"), "P2P_MODEL"),
                             (httpx.Response(429, text=KEY + " private"), "usage limit"), (httpx.Response(503, text=KEY + " private"), "not available right now"),
                             (httpx.Response(200, text=KEY + " private"), UNUSABLE), (httpx.ConnectError(KEY + " private"), "could not be reached")):
            with self.subTest(words=words):
                code, out, _ = run(reply)
                self.assertEqual(code, 1)
                self.assertIn(words, out)
                self.assertNotIn(KEY, out)
                self.assertNotIn("private", out)

    def test_check_needs_a_provider_and_takes_no_kit(self):
        with tempfile.TemporaryDirectory() as td, patch.object(launch.Path, "cwd", return_value=Path(td)), contextlib.redirect_stderr(io.StringIO()):
            for arguments in (["check"], ["check", "--kit", "x.zip"], ["check", "--offline"]):
                with self.assertRaises(SystemExit):
                    launch.main(arguments)

    def test_setup_script_forwards_check_without_flags_or_key(self):
        with patch.object(judge_setup, "_runtime"), patch.object(judge_setup, "_kind", return_value=None), \
                patch.dict("os.environ", {"P2P_API_KEY": KEY}), patch.object(judge_setup.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as called:
            self.assertEqual(judge_setup.main(["check"], root=Path("/x")), 0)
        self.assertEqual(called.call_args.args[0][1:], ["-m", "protocol2proof", "check"])
        self.assertNotIn(KEY, repr(called.call_args))
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            judge_setup.main(["check", "--port", "9000"], root=Path("/x"))


if __name__ == "__main__":
    unittest.main()
