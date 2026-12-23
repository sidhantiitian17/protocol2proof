"""The AI core with a fake Codex. No network, no model, synthetic study only."""
import json
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from protocol2proof import __main__ as launch, ai_core
from protocol2proof.ai_core import Codex, CoreFailed, check_target, supported
from protocol2proof.api import create_app
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, write_kit

P = {"study": STUDY, "version": "1.0"}


class FakeCodex:
    """Stands in for subprocess.run and answers every task in a plausible way."""
    def __init__(self, change=None, events=(), code=0):
        self.change, self.events, self.code, self.calls = change or (lambda task, a: a), events, code, []

    def __call__(self, command, *, input, cwd, env, **_):
        body = json.loads(input)
        self.calls.append((command, body, env))
        task, given = body["task"], body["input"]
        if task == "map_fields":
            answer = {"forms": [{"id": f["id"], "form_domain": "QS", "is_log": "yes", "log_reason": "Repeats outside visits.", "fields": [
                {"id": x["id"], "cdash": "QSORRES", "domain": "QS", "variable": "QSORRES", "test_code": "T1", "confidence": "high", "reason": "A result."}
                for x in f["fields"]]} for f in given["forms"]]}
        elif task == "design_forms":
            answer = {"forms": [{"id": f["id"], "fields": [{"question": "Did it happen?", "type": "yes/no", "choices": []}]} for f in given["forms"]]}
        elif task == "test_cases":
            answer = {"checks": [{"id": c["id"], "cases": [{"name": f"Case {n}", "given": f"value {n}", "expected": e}
                      for n, e in enumerate((c["allowed"] or ["1"])[:2], 1)]} for c in given["checks"]]}
        elif task == "shorten_text":
            answer = {"criteria": [{"id": c["id"], "text": c["text"][:150]} for c in given["criteria"]]}
        else:
            answer = {"answer": [{"text": given["passages"][0]["title"], "sources": [given["passages"][0]["id"]]}], "missing": ""}
        (Path(cwd) / "answer.json").write_text(json.dumps(self.change(task, answer)))
        lines = [{"type": "item.completed", "item": {"type": "agent_message"}}, *self.events, {"type": "turn.completed", "usage": {"input_tokens": 5}}]
        return CompletedProcess(command, self.code, "\n".join(map(json.dumps, lines)).encode(), b"")


class Call(unittest.TestCase):
    def test_every_call_is_locked_down(self):
        fake = FakeCodex()
        with patch.dict("os.environ", {"OPENAI_API_KEY": "secret", "P2P_REVIEW_DB": "/x"}):
            Codex(runner=fake, codex_home="/login").ask("test_cases", "S", {"checks": []})
        command, _, env = fake.calls[0]
        text = " ".join(command)
        for part in ("-m gpt-6.3-astra", "-s read-only", "--ephemeral", "--ignore-user-config", 'web_search="disabled"', "--disable apps",
                     "--disable shell_tool", "--disable plugins", "model_instructions_file=", "--output-schema"):
            self.assertIn(part, text)
        self.assertNotIn("bypass", text)
        self.assertEqual(env["CODEX_HOME"], "/login")
        self.assertFalse({"OPENAI_API_KEY", "P2P_REVIEW_DB"} & set(env))

    def test_an_answer_that_used_a_tool_is_discarded(self):
        for kind in ("command_execution", "mcp_tool_call", "web_search", "file_change", "something_new"):
            with self.assertRaisesRegex(CoreFailed, "tool"):
                Codex(runner=FakeCodex(events=[{"type": "item.started", "item": {"type": kind}}])).ask("test_cases", "S", {"checks": []})

    def test_failures_are_reported_without_detail(self):
        def missing(*a, **k): raise FileNotFoundError
        def slow(*a, **k): raise TimeoutExpired("codex", 1)
        for runner in (missing, slow, FakeCodex(code=1), FakeCodex(change=lambda t, a: {"other": 1})):
            with self.assertRaises(CoreFailed):
                Codex(runner=runner).ask("test_cases", "S", {"checks": []})

    def test_the_same_question_is_asked_once_and_kept_on_disk(self):
        with TemporaryDirectory() as d:
            fake = FakeCodex()
            for client in (Codex(runner=fake, cache=d), Codex(runner=fake, cache=d)):
                client.ask("test_cases", "S", {"checks": []})
                client.ask("test_cases", "S", {"checks": []})
            self.assertEqual(len(fake.calls), 1)


class Checks(unittest.TestCase):
    def test_targets(self):
        lib = {"QS": ["QSORRES"]}
        self.assertEqual(check_target("QS", "QSORRES", lib), "in the library")
        self.assertIn("check against SDTMIG", check_target("QS", "QSEVAL", lib))
        self.assertIn("check against SDTMIG", check_target("SUPPCE", "CESAEFL", lib))
        for bad in (("QS", "LBORRES"), ("QS", "QS"), ("SUPPQUAL", "QSX"), ("QS", "TOOLONGNAME"), ("QS", "qsorres"), ("", "")):
            self.assertIsNone(check_target(*bad, lib))

    def test_a_sentence_needs_real_sources_that_hold_its_numbers(self):
        p = {"S1": {"title": "Week 26", "text": "Day 183 ± 5 days", "source": "ENC-07"}}
        self.assertTrue(supported({"text": "Week 26 is Day 183.", "sources": ["S1"]}, p))
        for text, sources in (("Day 190.", ["S1"]), ("Week 26.", ["S9"]), ("Week 26.", []), ("", ["S1"])):
            self.assertFalse(supported({"text": text, "sources": sources}, p))


class App(unittest.TestCase):
    def client(self, fake=None):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        write_kit(Path(tmp.name) / "kit.zip")
        catalog = StudyCatalog(Path(tmp.name) / "kit.zip")
        if fake:
            catalog.ai_client = Codex(runner=fake)
        return TestClient(create_app(catalog=catalog))

    def build(self, c):
        r = c.post("/api/study-draft/ai", params=P, json={})
        self.assertEqual(r.status_code, 200, r.text)
        for _ in range(200):
            j = c.get("/api/study-draft/ai", params=P).json()
            if j["state"] != "running":
                return j
            time.sleep(.05)
        self.fail("The build did not end")

    def rows(self, c, table):
        t = c.get("/api/study-draft", params=P).json()["tables"][table]
        return [dict(zip(t["columns"], r)) for r in t["rows"]]

    def test_off_unless_launched_with_it(self):
        c = self.client()
        self.assertEqual(c.get("/api/study-draft/ai", params=P).json(), {"available": False})
        self.assertEqual(c.post("/api/study-draft/ai", params=P, json={}).status_code, 409)

    def test_a_build_fills_new_fields_and_says_who_did(self):
        c = self.client(FakeCodex())
        self.assertEqual(self.build(c)["state"], "done")
        new = [r for r in self.rows(c, "Fields") if r["Classification"] == "New"]
        self.assertTrue(new)
        for r in new:
            self.assertEqual((r["SDTM Target Domain"], r["SDTM Target Variable"], r["AI Confidence"]), ("QS", "QSORRES", "high"))
            self.assertIn("AI-suggested, not reviewed", r["Variable Status"])
        self.assertTrue(all(r["IsLog"] == "Yes" for r in self.rows(c, "Forms") if r["Classification"] == "New"))
        items = c.get("/api/study-draft", params=P).json()["items"]
        self.assertTrue(all(i["state"] == "suggested" for i in items))          # the model approves nothing
        self.assertFalse(c.get("/api/study-draft/values", params=P).json()["reviewed_values"])
        self.assertEqual(c.get("/api/study-draft.xlsx", params={**P, "scope": "reviewed"}).status_code, 409)

    def test_a_person_s_value_is_never_replaced(self):
        c = self.client(FakeCodex())
        v = c.get("/api/study-draft/values", params=P).json()
        mine = next(x for x in v["values"] if x["field"] == "SDTM Target Variable")
        r = c.post("/api/study-draft/values", params=P, json={"revision": v["revision"], "reviewer": "Ana", "values": [{"key": mine["key"], "basis": mine["basis"], "value": "QSSTAT"}]})
        self.assertEqual(r.status_code, 200, r.text)
        self.build(c)
        after = next(x for x in c.get("/api/study-draft/values", params=P).json()["values"] if x["key"] == mine["key"])
        self.assertEqual((after["value"], after["entered"]["reviewer"]), ("QSSTAT", "Ana"))

    def test_unusable_targets_are_refused_and_listed(self):
        def bad(task, a):
            for f in a.get("forms", []) if task == "map_fields" else []:
                for x in f["fields"]:
                    x.update(domain="QS", variable="LBORRES")
            return a
        c = self.client(FakeCodex(bad))
        self.assertTrue(self.build(c)["steps"][1]["refused"])
        self.assertTrue(all(r["SDTM Target Variable"] == "PENDING" for r in self.rows(c, "Fields") if r["Classification"] == "New"))

    def test_a_failing_model_leaves_the_draft_usable(self):
        c = self.client(FakeCodex(code=1))
        self.assertEqual(self.build(c)["state"], "partial")
        self.assertTrue(self.rows(c, "Forms"))

    def test_refusal_note_cannot_reintroduce_rejected_model_statement(self):
        unsupported = "The synthetic investigational dose is 1.75 mg."
        def wrong(task, answer):
            if task == "ask":
                return {"answer": [{"text": unsupported, "sources": ["S1"]}], "missing": unsupported}
            return answer
        c = self.client(FakeCodex(wrong))
        got = c.post("/api/study-draft/ask", params=P, json={"question": "Which forms are collected at Week 4?"}).json()
        self.assertEqual((got["mode"], got["sentences"], got["removed"]), ("search", [], 1))
        self.assertNotIn(unsupported, got["note"])
        self.assertTrue(got["passages"])

    def test_answers_keep_only_supported_sentences(self):
        def more(task, a):
            return {**a, "answer": a["answer"] + [{"text": "The limit is 98765.", "sources": ["S1"]}]} if task == "ask" else a
        c = self.client(FakeCodex(more))
        got = c.post("/api/study-draft/ask", params=P, json={"question": "Which forms are collected at Week 4?"}).json()
        self.assertEqual((got["mode"], len(got["sentences"]), got["removed"]), ("answer", 1, 1))
        self.assertEqual(c.post("/api/study-draft/ask", params=P, json={"question": ""}).status_code, 400)
        fake_off = c.post("/api/study-draft/ask", params=P, json={"question": "Week 4", "mode": "local"}).json()
        self.assertEqual(fake_off["mode"], "search")


class Launcher(unittest.TestCase):
    def test_ai_is_an_explicit_choice(self):
        # The developer's own .env must not decide this test.
        with patch("protocol2proof.judge_config.load", return_value=None), patch("subprocess.run") as run, patch("shutil.which", return_value="/bin/codex"), patch.dict("os.environ", {"OPENAI_API_KEY": "x", "CODEX_HOME": "/login"}):
            run.return_value.returncode = 0
            launch.main(["start"])
            self.assertNotIn("/bin/codex", run.call_args[0][0])
            launch.main(["start", "--ai", "codex"])
            self.assertIn("/bin/codex", run.call_args[0][0])
            self.assertNotIn("OPENAI_API_KEY", run.call_args[1]["env"])
        with patch("protocol2proof.judge_config.load", return_value=None), patch("shutil.which", return_value=None), self.assertRaises(SystemExit):
            launch.main(["start", "--ai", "codex"])


if __name__ == "__main__":
    unittest.main()
