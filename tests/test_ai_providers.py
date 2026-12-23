"""The other AI core clients and the benchmark's scoring, with fake command line clients."""
import json
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from protocol2proof import benchmark
from protocol2proof.ai_core import LAUNCH, Antigravity, Claude, Codex, CoreFailed, fits, SCHEMAS

GOOD = {"checks": []}


def agy(*steps, answer=GOOD, status="SUCCESS"):
    events = [{"event": "step_update", "step_update": {"step_type": s}} for s in ("user_input", "agent_response", *steps, "finish")]
    events.append({"event": "result", "result": {"status": status, "response": f"```json\n{json.dumps(answer)}\n```\n", "usage": {"input_tokens": 7, "output_tokens": 2}}})
    return "\n".join(map(json.dumps, events)).encode()


def claude(answer=GOOD, error=False):
    return json.dumps({"type": "result", "is_error": error, "structured_output": answer, "usage": {"input_tokens": 3, "cache_read_input_tokens": 4, "output_tokens": 2}}).encode()


class Providers(unittest.TestCase):
    def ask(self, kind, stdout, code=0, payload=None):
        seen = []
        def run(command, **k):
            seen.append((command, k))
            return CompletedProcess(command, code, stdout, b"")
        client = kind(runner=run, model="m", home="/home/x")
        with patch.dict("os.environ", {"GEMINI_API_KEY": "secret", "ANTHROPIC_API_KEY": "secret"}):
            return client.ask("test_cases", "S", payload or {"checks": []}), client, seen

    def test_antigravity_is_denied_files_and_commands(self):
        got, client, [(command, k)] = self.ask(Antigravity, agy())
        self.assertEqual((got, client.usage["input_tokens"], client.usage["calls"]), (GOOD, 7, 1))
        rules = json.loads(command[command.index("--settings") + 1])
        self.assertEqual((rules["toolPermission"], rules["permissions"]["allow"]), ("strict", []))
        self.assertTrue({"command(*)", "write_file(*)", "read_file(*)", "mcp(*)"} <= set(rules["permissions"]["deny"]))
        self.assertIn("m-low", command)
        self.assertNotIn("--dangerously-skip-permissions", command)
        self.assertNotIn("--json-schema", command)             # its second turn can empty a complete answer
        self.assertIn(b"# Task: test_cases", k["input"])
        self.assertIn(json.dumps(SCHEMAS["test_cases"]).encode(), k["input"])      # otherwise its answers can come back empty
        self.assertNotIn("GEMINI_API_KEY", k["env"])

    def test_antigravity_answers_that_used_a_tool_are_discarded(self):
        for step in ("tool", "something_new"):
            with self.assertRaisesRegex(CoreFailed, "tool"):
                self.ask(Antigravity, agy(step))

    def test_a_used_up_quota_is_not_reported_as_a_tool(self):
        with self.assertRaisesRegex(CoreFailed, "usage limit"):
            self.ask(Antigravity, agy("error_message", status="ERROR"), code=3)

    def test_antigravity_never_sends_a_request_it_would_cut_short(self):
        with self.assertRaisesRegex(CoreFailed, "too long"):
            self.ask(Antigravity, agy(), payload={"checks": ["x" * Antigravity.largest]})

    def test_claude_has_no_tools_or_personal_settings(self):
        got, client, [(command, k)] = self.ask(Claude, claude())
        self.assertEqual((got, client.usage["input_tokens"]), (GOOD, 7))
        self.assertEqual((command[command.index("--tools") + 1], command[command.index("--setting-sources") + 1]), ("", ""))
        self.assertIn("--strict-mcp-config", command)
        self.assertNotIn("ANTHROPIC_API_KEY", k["env"])

    def test_bad_answers_are_refused_for_every_client(self):
        for kind, out in ((Antigravity, agy(status="ERROR")), (Antigravity, agy(answer={"other": 1})), (Antigravity, b""),
                          (Claude, claude(error=True)), (Claude, claude(answer={"checks": [{"id": 1}]})), (Claude, b"not json")):
            with self.assertRaises(CoreFailed):
                self.ask(kind, out)
        with self.assertRaises(CoreFailed):
            self.ask(Claude, claude(), code=1)

    def test_every_attempt_is_logged(self):
        client = Claude(runner=lambda c, **k: CompletedProcess(c, 1, b"", b""))
        with self.assertRaises(CoreFailed):
            benchmark.Patient(client, 2).ask("test_cases", "S", {"checks": []})
        self.assertEqual([bool(x["problem"]) for x in client.log], [True, True])

    def test_shape_check(self):
        self.assertTrue(fits({"answer": [{"text": "a", "sources": ["S1"]}], "missing": ""}, SCHEMAS["ask"]))
        self.assertFalse(fits({"answer": [{"text": "a", "sources": "S1"}], "missing": ""}, SCHEMAS["ask"]))
        self.assertEqual(set(LAUNCH), {"codex", "antigravity", "claude", "local"})
        self.assertIs(LAUNCH["codex"][0], Codex)


class Scoring(unittest.TestCase):
    LABELS = ["Visit 1 – Screening", "Visit 2 – Day 1", "Visit 2A – Week 1 (check)", "Visit 3 – Week 4", "Early Termination (ET)"]

    def test_visits_named_in_an_answer(self):
        for text, want in (("Visits 1, 2 and 3", {0, 1, 3}), ("Visits 1–3", {0, 1, 2, 3}), ("Visit 2A and Early Termination (ET)", {2, 4}), ("Week 4 and Screening", {0, 3}), ("None", set())):
            self.assertEqual(benchmark.visits_in(text, self.LABELS), {self.LABELS[i] for i in want}, text)

    def test_grades(self):
        self.assertTrue(benchmark.grade("count", "4600", "4,600 participants are planned"))
        self.assertFalse(benchmark.grade("count", "4600", "4,600 samples are planned"))
        self.assertTrue(benchmark.grade("none", None, ""))
        self.assertFalse(benchmark.grade("none", None, "It costs 5"))

    def test_f1_counts_missing_and_extra_items(self):
        rows = benchmark.pairs({"a": {1, 2}, "b": {3}}, {"a": {1}, "c": {9}})
        self.assertEqual(rows, [[1, 0, 1], [0, 0, 1], [0, 1, 0]])
        self.assertAlmostEqual(benchmark.value("x", rows), 2 / 5)

    def test_impact_follows_direction_only(self):
        edges = [{"from": a, "to": b} for a, b in (("v", "a"), ("a", "f"), ("w", "a"), ("f", "c"))]
        self.assertEqual(benchmark.downstream(edges, "v"), {"a", "f", "c"})

    def test_every_criterion_uses_defined_measures(self):
        self.assertEqual({m for _, _, parts in benchmark.PLAN["criteria"] for m in parts}, set(benchmark.PLAN["measures"]))


if __name__ == "__main__":
    unittest.main()
