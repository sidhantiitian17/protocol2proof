import json
import unittest
from unittest.mock import patch
import httpx

from protocol2proof.ai_core import CoreFailed
from protocol2proof.judge_providers import JudgeClient

KEY = "fake-unit-test-key"
MODEL = "example-model"
ANSWER = {"answer": [], "missing": "No evidence"}


def envelope(provider, text):
    if provider == "openai":
        return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}
    if provider == "anthropic":
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}
    return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}


class Provider(unittest.TestCase):
    def test_fixed_endpoint_header_schema_and_answer(self):
        for provider, address, header in [
            ("openai", "https://api.openai.com/v1/chat/completions", "authorization"),
            ("anthropic", "https://api.anthropic.com/v1/messages", "x-api-key"),
            ("google", "https://generativelanguage.googleapis.com/v1beta/models/example-model:generateContent", "x-goog-api-key"),
        ]:
            def handle(request):
                self.assertEqual(str(request.url), address)
                self.assertEqual(request.method, "POST")
                self.assertEqual(request.headers[header], "Bearer " + KEY if provider == "openai" else KEY)
                body = request.content.decode()
                self.assertNotIn(KEY, body)
                self.assertIn("json_schema" if provider != "google" else "responseJsonSchema", body)
                self.assertIn("synthetic question", body)
                return httpx.Response(200, json=envelope(provider, json.dumps(ANSWER)))
            with self.subTest(provider=provider), patch.dict("os.environ", {"HTTPS_PROXY": "https://untrusted.example"}):
                client = JudgeClient(provider, MODEL, KEY, transport=httpx.MockTransport(handle))
                self.assertEqual(client.ask("ask", "synthetic", {"question": "synthetic question"}), ANSWER)
                self.assertNotIn(KEY, repr(client))
                self.assertEqual(client.usage["calls"], 1)
                self.assertNotIn(KEY, repr(client.log))

    def test_refusals_do_not_reveal_secret_or_follow_redirect(self):
        for provider in ("openai", "anthropic", "google"):
            for reply in (httpx.Response(302, headers={"location": "https://untrusted.example"}),
                          httpx.Response(401, text=KEY),
                          httpx.Response(200, json=envelope(provider, json.dumps({"answer": [], "missing": KEY}))),
                          httpx.Response(200, json=envelope(provider, '{"answer":[]}')),
                          httpx.Response(200, json=envelope(provider, '{"answer":[], "missing":"x","missing":"y"}'))):
                seen = []
                def handle(req):
                    seen.append(req)
                    return reply
                c = JudgeClient(provider, MODEL, KEY, transport=httpx.MockTransport(handle))
                with self.assertRaises(CoreFailed) as exc:
                    c.ask("ask", "synthetic", {})
                self.assertNotIn(KEY, str(exc.exception))
                self.assertNotIn(KEY, repr(c.log))
                self.assertEqual(len(seen), 1)

    def test_model_path_and_empty_key_refused(self):
        for provider, model, key in (("google", "../evil", KEY), ("openai", MODEL, ""),
                                     ("anthropic", MODEL, KEY + "\n"), ("other", MODEL, KEY)):
            with self.assertRaises(ValueError):
                JudgeClient(provider, model, key)

    def test_escaped_key_echo_is_rejected(self):
        key = 'fake"\\key'
        c = JudgeClient("openai", MODEL, key, transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=envelope("openai", json.dumps({"answer": [], "missing": key})))))
        with self.assertRaises(CoreFailed):
            c.ask("ask", "synthetic", {})

    def test_reasoning_metadata_is_not_an_answer(self):
        answer = json.dumps(ANSWER)
        good = {
            "anthropic": {"stop_reason": "end_turn", "content": [
                {"type": "thinking", "thinking": "private thought", "signature": "opaque"},
                {"type": "redacted_thinking", "data": "opaque"},
                {"type": "text", "text": answer}]},
            "google": {"candidates": [{"finishReason": "STOP", "content": {"parts": [
                {"thought": True, "text": "private thought"}, {"text": answer, "thoughtSignature": "opaque"}]}}]},
        }
        for provider, response in good.items():
            with self.subTest(provider=provider):
                c = JudgeClient(provider, MODEL, KEY, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=response)))
                self.assertEqual(c.ask("ask", "synthetic", {}), ANSWER)
                self.assertNotIn("private thought", repr(c._memory))
                self.assertNotIn("opaque", repr(c._memory))
        wrong = {
            "anthropic": [
                {"stop_reason": "end_turn", "content": [{"type": "tool_use", "name": "execute"}, {"type": "text", "text": answer}]},
                {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": answer, "signature": "opaque"}]},
                {"stop_reason": "end_turn", "content": [{"type": "text", "text": answer}, {"type": "thinking", "thinking": "late thought"}]},
                {"stop_reason": "end_turn", "content": [{"type": "text", "text": answer}, {"type": "text", "text": answer}]},
            ],
            "google": [
                {"candidates": [{"finishReason": "STOP", "content": {"parts": parts}}]} for parts in (
                    [{"text": answer, "functionCall": {"name": "execute"}}],
                    [{"thought": True, "text": answer}],
                    [{"thought": True, "text": "thinking", "functionCall": {}}, {"text": answer}],
                    [{"text": answer}, {"thought": True, "text": "late thought"}],
                    [{"text": answer}, {"text": answer}],
                )
            ],
        }
        for provider, responses in wrong.items():
            for response in responses:
                with self.subTest(provider=provider, response=response), self.assertRaises(CoreFailed):
                    c = JudgeClient(provider, MODEL, KEY, transport=httpx.MockTransport(lambda r: httpx.Response(200, json=response)))
                    c.ask("ask", "synthetic", {})
