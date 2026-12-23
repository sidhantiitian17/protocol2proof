"""Opt-in direct provider HTTPS transport. No executable tools, disk cache or ambient credentials.

API request contracts: developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create,
platform.claude.com/docs/en/api/messages/create, ai.google.dev/api/generate-content.
"""
import json
import re
import time

import httpx

from .ai_core import Codex, CoreFailed, fits

# Fixed origins; no API base setting, custom URL, redirect, proxy, or credential in URL.
HOSTS = {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google"}
LIMIT = 2_000_000
TOKENS = 8192
WAITS = (2, 5)    # seconds before asking a busy server again
PROBLEMS = {400: "The provider rejected the request. Check the key, and that this model supports structured output.",
            401: "The provider refused the API key.", 403: "The provider refused the API key, or it may not use this model.",
            404: "The provider does not offer this model to your account. Check P2P_MODEL.",
            429: "The provider's usage limit is reached. Wait a minute and try again, or check your plan."}
UNUSABLE = "The provider answered, but the reply was incomplete or not in the required format. Try another model."
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def unique_keys(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("Duplicate JSON key")
        out[k] = v
    return out


def parse(data):
    return json.loads(data, object_pairs_hook=unique_keys)


class JudgeClient(Codex):
    """Satisfy Core's task interface without inheriting its subprocess execution path."""
    client = "direct API"

    def __init__(self, provider, model, key, *, transport=None):
        if (provider not in HOSTS or not isinstance(model, str) or not MODEL_RE.fullmatch(model)
                or not isinstance(key, str) or not key or len(key) > 4096
                or not all(33 <= ord(ch) <= 126 for ch in key) or key in model):
            raise ValueError("Invalid API provider configuration.")
        super().__init__(model=model)
        self.provider, self.host = provider, HOSTS[provider]
        self._api_key, self._transport = key, transport

    def _request(self, task, body):
        instructions, schema = self.instructions[task], self.schemas[task]
        if self.provider == "openai":
            return ("https://api.openai.com/v1/chat/completions", {"Authorization": "Bearer " + self._api_key},
                    {"model": self.model, "store": False, "max_completion_tokens": TOKENS,
                     "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": body}],
                     "response_format": {"type": "json_schema", "json_schema": {"name": "draft", "schema": schema, "strict": True}}})
        if self.provider == "anthropic":
            return ("https://api.anthropic.com/v1/messages", {"x-api-key": self._api_key, "anthropic-version": "2023-06-01"},
                    {"model": self.model, "max_tokens": TOKENS, "system": instructions,
                     "messages": [{"role": "user", "content": body}],
                     "output_config": {"format": {"type": "json_schema", "schema": schema}}})
        return ("https://generativelanguage.googleapis.com/v1beta/models/" + self.model + ":generateContent",
                {"x-goog-api-key": self._api_key},
                {"systemInstruction": {"parts": [{"text": instructions}]}, "contents": [{"role": "user", "parts": [{"text": body}]}],
                 "generationConfig": {"maxOutputTokens": TOKENS, "responseMimeType": "application/json", "responseJsonSchema": schema}})

    def _output(self, response):
        if self.provider == "openai":
            choice, = response["choices"]
            msg = choice["message"]
            if choice["finish_reason"] != "stop" or msg.get("refusal") or msg.get("tool_calls") or msg.get("function_call"):
                raise ValueError()
            return msg["content"]
        if self.provider == "anthropic":
            if response["stop_reason"] != "end_turn":
                raise ValueError()
            *thoughts, block = response["content"]
            for thought in thoughts:
                if thought["type"] == "thinking":
                    if (not set(thought) <= {"type", "thinking", "signature"}
                            or not isinstance(thought.get("signature"), str)
                            or not isinstance(thought.get("thinking", ""), str)):
                        raise ValueError()
                elif thought["type"] == "redacted_thinking":
                    if set(thought) != {"type", "data"} or not isinstance(thought["data"], str):
                        raise ValueError()
                else:
                    raise ValueError()
            if block["type"] != "text" or set(block) != {"type", "text"}:
                raise ValueError()
            return block["text"]
        candidate, = response["candidates"]
        if candidate["finishReason"] != "STOP":
            raise ValueError()
        *thoughts, part = candidate["content"]["parts"]
        allowed = {"text", "thought", "thoughtSignature"}
        for thought in thoughts:
            if (not set(thought) <= allowed or thought.get("thought") is not True
                    or not isinstance(thought.get("text", ""), str)
                    or not isinstance(thought.get("thoughtSignature", ""), str)):
                raise ValueError()
        if (not set(part) <= allowed or part.get("thought", False) is not False
                or not isinstance(part.get("thoughtSignature", ""), str)):
            raise ValueError()
        return part["text"]

    def _contains_key(self, value):
        # Search parsed strings, including JSON-escaped quotes and backslashes.
        if isinstance(value, str):
            return self._api_key in value
        if isinstance(value, dict):
            return any(self._contains_key(k) or self._contains_key(v) for k, v in value.items())
        if isinstance(value, list):
            return any(self._contains_key(v) for v in value)
        return False

    @staticmethod
    def _send(client, url, headers, payload):
        """The open reply. A server error (5xx) is tried again; a refused key, a limit or a bad request is not."""
        for wait in (*WAITS, None):
            reply = client.send(client.build_request("POST", url, headers=headers, json=payload), stream=True)
            if reply.status_code < 500 or wait is None:
                return reply
            reply.close()
            time.sleep(wait)

    def _call(self, task, body):
        # Avoid logging provider error text (which could contain private protocol data or credentials).
        problem = "The API model could not complete the request. Check setup, model availability and usage limits."
        try:
            if len(body) > LIMIT or self._contains_key(parse(body)):
                raise ValueError()
            url, headers, payload = self._request(task, body.decode("utf-8"))
            if self._contains_key(payload):
                raise ValueError()
            with httpx.Client(transport=self._transport, trust_env=False, follow_redirects=False,
                              timeout=self.config["timeout_seconds"]) as client:
                reply = self._send(client, url, headers, payload)
                try:
                    if reply.status_code != 200:
                        # Only our own wording: the provider's text could hold study excerpts or credentials.
                        raise CoreFailed(PROBLEMS.get(reply.status_code, "The provider is not available right now. Try again later."
                                                      if reply.status_code >= 500 else problem))
                    problem = UNUSABLE
                    size, parts, began = 0, [], time.monotonic()
                    for part in reply.iter_bytes():
                        size += len(part)
                        if size > LIMIT or time.monotonic() - began > self.config["timeout_seconds"]:
                            raise ValueError()
                        parts.append(part)
                finally:
                    reply.close()
            result = parse(b"".join(parts))
            # Refuse a provider response echoing an API key, even when JSON-escaped.
            if self._contains_key(result):
                raise ValueError()
            answer = parse(self._output(result))
            if not fits(answer, self.schemas[task]) or self._contains_key(answer):
                raise ValueError()
        except httpx.HTTPError:
            raise CoreFailed("The provider could not be reached, or took too long. Check the internet connection.") from None
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
            raise CoreFailed(problem) from None
        with self._lock:
            self.usage["calls"] += 1
        return answer
