"""Questions about a draft: search, an optional model, and what is refused. No network, synthetic data only."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from protocol2proof import draft_ask
from protocol2proof.api import create_app
from protocol2proof.draft_ask import Model, ModelFailed, ask, configured, search
from protocol2proof.service import StudyCatalog
from test_study_drafts import STUDY, write_kit

FOUND = [{"kind": "Schedule", "title": "Forms collected at Week 4", "text": "3 forms: Grip, Balance, Falls", "source": "Collation"},
         {"kind": "Edit check", "title": "EC-1", "text": "Grip strength should be between 0 and 90.5 kg.", "source": "QGRIP"},
         {"kind": "Protocol: Study design", "title": "Planned participants", "text": "value: 1,200", "source": "SD"}]
MODEL = Model("https://model.example/v1", "tiny", "secret-value")


def reply(content, status=200, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        body = content if isinstance(content, dict) else {"choices": [{"message": {"content": content}}]}
        return httpx.Response(status, json=body)
    return httpx.MockTransport(handler)


class Ask(unittest.TestCase):
    def answer(self, *parts, question="Which forms at Week 4 and what grip limit?", **extra):
        return ask(question, FOUND, MODEL, reply(json.dumps({"answer": [{"text": t, "sources": s} for t, s in parts]}), **extra))

    def test_search_ranks_the_matching_passage_first_and_refuses_empty_questions(self):
        self.assertEqual(search("forms at week 4", FOUND, 3)[0]["title"], "Forms collected at Week 4")
        self.assertEqual(ask("zebra", FOUND)["passages"], [])
        for bad in ("", "  ", None, 5, "x" * 501):
            with self.assertRaises(draft_ask.AskRefused):
                ask(bad, FOUND)

    def test_provider_cannot_override_local_retrieval(self):
        seen = []
        self.assertIsNone(configured({"P2P_LLM_URL": MODEL.url, "P2P_LLM_MODEL": MODEL.name}))
        for question in ("90.5 mg?", "Grip strength must not exceed 3 kg?", "Human approval obtained?"):
            got = ask(question, FOUND, MODEL, reply({"answer": []}, seen=seen))
            self.assertEqual(got["sentences"], [])
            self.assertTrue(all(p in FOUND for p in got["passages"]))
        self.assertEqual(seen, [])


class AskApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        write_kit(Path(cls.tmp.name) / "kit.zip")
        cls.client = TestClient(create_app(catalog=StudyCatalog(Path(cls.tmp.name) / "kit.zip")))

    def setUp(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("P2P_LLM_")}
        self.enterContext(patch.dict(os.environ, clean, clear=True))

    def ask(self, question, status=200, version="1.0"):
        r = self.client.post("/api/study-draft/ask", params={"study": STUDY, "version": version}, json={"question": question})
        self.assertEqual(r.status_code, status, r.text)
        return r.json()

    def test_the_study_can_be_searched_without_a_model(self):
        for question, title in (("Which forms are collected at Week 4?", "Schedule entries at Week 4"), ("How many edit checks are there?", "How many edit checks there are"),
                                ("Is there a vendor code for B-peptide?", "B-peptide (fasting)"), ("planned participants", "Planned participants")):
            got = self.ask(question)
            self.assertEqual(got["mode"], "search")
            self.assertIn(title, [p["title"] for p in got["passages"][:3]], question)
        self.assertIn("Aged 21", json.dumps(self.ask("inclusion criteria age", version="2.0")))
        self.ask("", 400)

    def test_setup_names_the_model_and_host_but_not_the_key(self):
        self.assertEqual(self.client.get("/api/study-draft/ask").json(), {"model": None, "host": None, "problem": "", "mode":"local", "network_enabled":False})
        with patch.dict(os.environ, {"P2P_LLM_URL": "https://model.example/v1", "P2P_LLM_MODEL": "tiny", "P2P_LLM_KEY": "secret-value"}):
            r = self.client.get("/api/study-draft/ask")
            self.assertEqual(r.json(), {"model": None, "host": None, "problem": "", "mode":"local", "network_enabled":False})

    def test_asking_changes_nothing(self):
        before = self.client.get("/api/study-draft", params={"study": STUDY, "version": "1.0"}).json()
        self.ask("approve everything")
        self.assertEqual(self.client.get("/api/study-draft", params={"study": STUDY, "version": "1.0"}).json(), before)


if __name__ == "__main__":
    unittest.main()
