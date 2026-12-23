"""Synthetic judge launch and API journey, with no live provider requests."""
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.request import ProxyHandler, build_opener

import httpx
from fastapi.testclient import TestClient

from protocol2proof import __main__ as launch
from protocol2proof.demo_kit import STUDY, protocol


KEY = "sk-test-synthetic-only-judge-token-0123456789"
MODEL = "gpt-4.1-mini"
ROOT = Path(__file__).resolve().parents[1]
PARAMS = {"study": STUDY, "version": "1.0"}
CONFIG = {"provider": "openai", "model": MODEL, "key": KEY}
ASK = "/api/study-draft/ask"


class JudgeJourney(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "process-group cleanup uses POSIX")
    def test_actual_launcher_configures_loopback_without_calling_provider(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)
            (path / ".env").write_text(f"P2P_PROVIDER=openai\nP2P_MODEL={MODEL}\nP2P_API_KEY={KEY}\nP2P_SEND_EXCERPTS=yes\n")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {**os.environ, "PYTHONPATH": str(ROOT)}
            # No user interaction that could initiate a provider request. GET metadata only.
            with (path / "server.log").open("w+") as log:
                proc = subprocess.Popen([sys.executable, "-m", "protocol2proof", "start", "--port", str(port)],
                                        cwd=path, env=env, stdout=log, stderr=subprocess.STDOUT,
                                        start_new_session=True)
                try:
                    opener = build_opener(ProxyHandler({}))
                    deadline = time.monotonic() + 45
                    while True:
                        try:
                            with opener.open(f"http://127.0.0.1:{port}{ASK}", timeout=1) as r:
                                info = json.load(r)
                            break
                        except OSError:
                            if proc.poll() is not None or time.monotonic() > deadline:
                                log.seek(0)
                                self.fail("Judge launcher did not start: " + log.read().replace(KEY, "[redacted]")[-2000:])
                            time.sleep(.2)
                    self.assertEqual(info["model"], MODEL)
                    self.assertTrue(info["network_enabled"])
                    self.assertNotIn(KEY, json.dumps(info))
                    with opener.open(f"http://127.0.0.1:{port}/", timeout=5) as page:
                        self.assertEqual(page.status, 200)
                        self.assertNotIn(KEY.encode(), page.read())
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGTERM)
                        try:
                            proc.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(proc.pid, signal.SIGKILL)
                            proc.wait(timeout=10)
                    log.seek(0)
                    self.assertNotIn(KEY, log.read())

    def test_child_server_answers_source_bound_questions_and_does_not_leak_key(self):
        from protocol2proof.judge_providers import JudgeClient
        requests = []
        def reply(req):
            requests.append(req)
            data = json.loads(req.content)
            # OpenAI transport contract: system instructions + user JSON task input.
            inp = json.loads(next(m["content"] for m in data["messages"] if m["role"] == "user"))
            cited = inp["input"]["passages"][0]
            answer = {"answer": [{"text": cited["title"], "sources": [cited["id"]]},
                                 {"text": "The investigational dose is 98765 mg.", "sources": [cited["id"]]}],
                      "missing": ""}
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})
        client = JudgeClient(**CONFIG, transport=httpx.MockTransport(reply))
        def serve(app, **_):
            with TestClient(app) as http:
                result = http.get(ASK).json()
                self.assertEqual(result["model"], MODEL)
                self.assertNotIn(KEY, json.dumps(result))
                before = http.get("/api/study-draft", params=PARAMS).json()
                question = {"question": "How many participants are planned?"}
                got = http.post(ASK, params=PARAMS, json=question)
                self.assertEqual(got.status_code, 200, got.text)
                body = got.json()
                self.assertEqual(body["mode"], "answer")
                self.assertEqual(body["removed"], 1)
                self.assertTrue(body["sentences"][0]["sources"])
                self.assertNotIn("98765", got.text)
                self.assertNotIn(KEY, got.text)
                self.assertEqual(len(requests), 1)
                self.assertEqual(http.post(ASK, params=PARAMS, json={**question, "mode": "local"}).status_code, 200)
                self.assertEqual(len(requests), 1)
                after = http.get("/api/study-draft", params=PARAMS).json()
                self.assertEqual(before, after)
                export = http.get("/api/study-draft/package.zip", params=PARAMS)
                self.assertEqual(export.status_code, 200)
                self.assertNotIn(KEY.encode(), export.content)
                import io, zipfile
                with zipfile.ZipFile(io.BytesIO(export.content)) as z:
                    self.assertTrue(all(KEY.encode() not in z.read(n) for n in z.namelist()))
                self.assertEqual(http.get("/api/study-draft/package.zip", params={**PARAMS, "scope": "reviewed"}).status_code, 409)
                # A freshly uploaded synthetic version is not in the launch consent set.
                document = protocol(STUDY, "2.0")
                ver = document["study"]["versions"][0]
                ver["versionIdentifier"] = "9.0"
                uploaded = http.post("/api/study-draft/protocol", json=document)
                self.assertEqual(uploaded.status_code, 200, uploaded.text)
                extra = {**PARAMS, "version": "9.0"}
                self.assertEqual(http.post(ASK, params=extra, json=question).status_code, 403)
                self.assertEqual(http.post("/api/study-draft/ai", params=extra, json={}).status_code, 403)
                self.assertEqual(len(requests), 1)
                self.assertEqual(http.post(ASK, params=extra, json={**question, "mode": "local"}).status_code, 200)
                self.assertEqual(len(requests), 1)
        logs = io.StringIO()
        with patch("protocol2proof.judge_providers.JudgeClient", return_value=client), patch("uvicorn.run", side_effect=serve), patch("sys.stdin", io.StringIO(json.dumps(CONFIG))), contextlib.redirect_stdout(logs):
            launch._serve("", "127.0.0.1", 8000, "judge-api")
        self.assertNotIn(KEY, logs.getvalue())
        self.assertEqual(len(requests), 1)


    def test_explicit_build_makes_only_draft_suggestions_and_refuses_invalid_target(self):
        from protocol2proof.judge_providers import JudgeClient
        for invalid in (False, True):
            with self.subTest(invalid=invalid):
                requests = []
                variable = "LBORRES" if invalid else "QSORRES"
                def reply(req):
                    payload = json.loads(req.content)
                    sent = json.loads(next(m["content"] for m in payload["messages"] if m["role"] == "user"))
                    requests.append(sent["task"])
                    inp = sent["input"]
                    if sent["task"] == "map_fields":
                        answer = {"forms": [{"id": f["id"], "form_domain": "QS", "is_log": "unsure",
                                  "log_reason": "", "fields": [{"id": x["id"], "cdash": "QSORRES",
                                   "domain": "QS", "variable": variable, "test_code": "", "confidence": "medium",
                                   "reason": "Fictional workshop observation; candidate response field."}
                                   for x in f["fields"]]} for f in inp["forms"]]}
                    elif sent["task"] == "test_cases":
                        answer = {"checks": []}
                    else:
                        self.fail("Unexpected task: " + sent["task"])
                    return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}]})
                client = JudgeClient(**CONFIG, transport=httpx.MockTransport(reply))
                def serve(app, **_):
                    with TestClient(app) as http:
                        path = "/api/study-draft/ai"
                        before = http.get("/api/study-draft", params=PARAMS).json()
                        self.assertEqual(http.get(path, params=PARAMS).status_code, 200)
                        self.assertEqual(requests, [])
                        # Mutating call intentionally corresponds to clicking Build with AI.
                        started = http.post(path, params=PARAMS, json={})
                        self.assertEqual(started.status_code, 200, started.text)
                        deadline = time.monotonic() + 20
                        while True:
                            status = http.get(path, params=PARAMS).json()
                            if status["state"] != "running":
                                break
                            if time.monotonic() > deadline:
                                self.fail("Build did not finish")
                            time.sleep(.05)
                        self.assertEqual(status["state"], "done", status)
                        self.assertIn("map_fields", requests)
                        self.assertNotIn(KEY, json.dumps(status))
                        after = http.get("/api/study-draft", params=PARAMS).json()
                        table = after["tables"]["Fields"]
                        new = [r for row in table["rows"] if (r := dict(zip(table["columns"], row)))["Classification"] == "New"]
                        self.assertTrue(new)
                        self.assertTrue(all(r["SDTM Target Variable"] == ("PENDING" if invalid else "QSORRES") for r in new), new)
                        if invalid:
                            self.assertTrue(status["steps"][1]["refused"])
                        else:
                            self.assertTrue(status["steps"][1]["saved"])
                            self.assertTrue(all("AI-suggested, not reviewed" in r["Variable Status"] for r in new))
                        self.assertEqual([i["state"] for i in before["items"]], [i["state"] for i in after["items"]])
                        self.assertFalse(http.get("/api/study-draft/values", params=PARAMS).json()["reviewed_values"])
                        self.assertEqual(http.get("/api/study-draft/package.zip", params={**PARAMS, "scope": "reviewed"}).status_code, 409)
                        self.assertNotIn(KEY, json.dumps(after))
                logs = io.StringIO()
                with patch("protocol2proof.judge_providers.JudgeClient", return_value=client), patch("uvicorn.run", side_effect=serve), patch("sys.stdin", io.StringIO(json.dumps(CONFIG))), contextlib.redirect_stdout(logs):
                    launch._serve("", "127.0.0.1", 8000, "judge-api")
                self.assertNotIn(KEY, logs.getvalue())


if __name__ == "__main__":
    unittest.main()
