"""The model behind the draft: a logged-in command line client, called without tools, answering fixed tasks.

The rules engine still matches activities to forms. The model fills what the rules leave open, and
every answer goes through the same checks as a value typed by a person. Nothing it returns is an approval.
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock, Semaphore, Thread
import time
from urllib.request import ProxyHandler, Request, build_opener

from . import ai_guard, draft_ask, draft_values
from .draft_new_forms import PENDING
from .recall_dev import canonical, digest

HERE = Path(__file__).with_name("ai")
AUTHOR = "AI core"
QUIET = {"agent_message", "reasoning"}      # any other event means the model tried to act
GENERAL = {"VISIT", "VISITNUM", "VISITDY", "EPOCH", "USUBJID", "SUBJID", "SITEID", "STUDYID"}
S, B = {"type": "string"}, {"type": "boolean"}


class CoreFailed(RuntimeError):
    """The model could not be used. The message is safe to show."""


def _obj(**p):
    return {"type": "object", "additionalProperties": False, "required": list(p), "properties": p}


def _list(item):
    return {"type": "array", "items": item}


def _one(*values):
    return {"type": "string", "enum": list(values)}


CONFIDENCE = _one("high", "medium", "low")
SCHEMAS = {
    "map_fields": _obj(forms=_list(_obj(id=S, form_domain=S, is_log=_one("yes", "no", "unsure"), log_reason=S, fields=_list(_obj(
        id=S, cdash=S, domain=S, variable=S, test_code=S, confidence=CONFIDENCE, reason=S))))),
    "design_forms": _obj(forms=_list(_obj(id=S, fields=_list(_obj(question=S, type=_one(*draft_values.TYPES), choices=_list(S)))))),
    "test_cases": _obj(checks=_list(_obj(id=S, cases=_list(_obj(name=S, given=S, expected=S))))),
    "shorten_text": _obj(criteria=_list(_obj(id=S, text=S))),
    "ask": _obj(answer=_list(_obj(text=S, sources=_list(S))), missing=S),
}


def load_config(path=None):
    config = json.loads(Path(path or HERE / "config.json").read_bytes())
    if config.get("schema") != "ai-core/1" or config.get("provider") not in PROVIDERS:
        raise ValueError("Unsupported AI core configuration.")
    return config


# ---- the call ---------------------------------------------------------------------------

class Codex:
    """One locked-down ``codex exec`` per call: our instructions, no tools, an empty folder, a fixed schema."""
    host, client, program, largest = "OpenAI", "Codex", "codex", None

    def __init__(self, config=None, *, binary=None, codex_home=None, home=None, model=None, cache=None, runner=subprocess.run, extra=None):
        """``extra`` adds tasks as {name: (instructions, schema)}; the benchmark uses it."""
        self.config, self.codex_home, self.home = dict(config or load_config()), codex_home, home
        self.binary = binary or self.program
        if model:
            self.config["model"] = model
        # Each call gets the shared rules and its own task, not the other tasks.
        shared, *parts = re.split(r"(?m)^# Task: ", (HERE / "INSTRUCTIONS.md").read_text("utf-8"))
        self.instructions = {p.split("\n", 1)[0].strip(): f"{shared}# Task: {p}" for p in parts}
        if set(self.instructions) != set(SCHEMAS):
            raise ValueError("INSTRUCTIONS.md must describe exactly the tasks the app sends.")
        self.schemas = dict(SCHEMAS)
        for name, (text, schema) in (extra or {}).items():
            self.instructions[name], self.schemas[name] = f"{shared}# Task: {name}\n{text}", schema
        self.cache = Path(cache) if cache else None
        self._run, self._memory, self._lock = runner, {}, Lock()
        self._slots = Semaphore(self.config["parallel_calls"])
        self.usage, self.log = Counter(), []

    @property
    def model(self):
        return self.config["model"]

    def effort(self, task):
        return self.config["effort"].get(task, "medium")

    def command(self, task, folder):
        out = [self.binary, "exec", "-m", self.model, "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
               "--ignore-user-config", "--ignore-rules", "--json", "--color", "never", "-C", str(folder),
               "--output-schema", str(folder / "schema.json"), "-o", str(folder / "answer.json")]
        for feature in self.config["disabled_features"]:
            out += ["--disable", feature]
        for setting in ('approval_policy="never"', 'web_search="disabled"', "project_doc_max_bytes=0",
                        f'model_reasoning_effort="{self.effort(task)}"',
                        f"model_instructions_file={json.dumps(str(folder / 'instructions.md'))}"):
            out += ["-c", setting]
        return [*out, "-"]

    def environment(self):
        # Provider keys and app settings stay behind; Codex reads its own login from CODEX_HOME.
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "SYSTEMROOT", "SSL_CERT_FILE", "HTTPS_PROXY", "NO_PROXY") if k in os.environ}
        if self.home:
            env["HOME"] = str(self.home)
        if self.codex_home:
            env["CODEX_HOME"] = str(self.codex_home)
        return env

    def prompt(self, task, body):
        return body                               # the instructions travel in their own file

    def ask(self, task, study, payload):
        body = canonical({"task": task, "study": study, "input": payload})
        key = digest(canonical([self.model, self.effort(task), self.instructions[task], self.schemas[task], body.decode()]))
        with self._lock:
            if key in self._memory:
                self.usage["reused"] += 1
                return self._memory[key]
        saved = self.cache and self.cache / f"{key}.json"
        if saved and saved.is_file():
            answer = json.loads(saved.read_bytes())
            self.usage["reused"] += 1
        else:
            with self._slots:
                began, before = time.monotonic(), None
                try:
                    answer = self._call(task, body)
                except CoreFailed as exc:
                    before = str(exc)
                    raise
                finally:
                    with self._lock:
                        self.log.append({"task": task, "seconds": round(time.monotonic() - began, 2), "problem": before})
            if saved:
                self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
                saved.write_bytes(canonical(answer))
        with self._lock:
            self._memory[key] = answer
        return answer

    def _call(self, task, body):
        sent = self.prompt(task, body)
        if self.largest and len(sent) > self.largest:
            raise CoreFailed(f"The request is too long for {self.client}.")
        with TemporaryDirectory(prefix="p2p-ai-") as name:
            folder = Path(name)
            (folder / "schema.json").write_text(json.dumps(self.schemas[task]))
            (folder / "instructions.md").write_text(self.instructions[task], "utf-8")
            try:
                done = self._run(self.command(task, folder), input=sent, capture_output=True, cwd=folder,
                                 env=self.environment(), timeout=self.config["timeout_seconds"])
            except FileNotFoundError as exc:
                raise CoreFailed(f"{self.client} is not installed, or not on the path.") from exc
            except subprocess.TimeoutExpired as exc:
                raise CoreFailed("The model did not answer in time. Try again.") from exc
            self._inspect(done.stdout)
            if done.returncode:
                raise CoreFailed(f"{self.client} could not complete the request. Check its login and your usage limit.")
            try:
                answer = self._read(done.stdout, folder)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise CoreFailed("The model's answer was not usable.") from exc
        if not fits(answer, self.schemas[task]):
            raise CoreFailed("The model's answer did not have the expected shape.")
        with self._lock:
            self.usage["calls"] += 1
        return answer

    def _read(self, stdout, folder):
        return json.loads((folder / "answer.json").read_bytes())

    def _count(self, sent, received):
        with self._lock:
            self.usage["input_tokens"] += sent or 0
            self.usage["output_tokens"] += received or 0

    def _inspect(self, stdout):
        for event in _events(stdout):
            if str(event.get("type", "")).startswith("item."):
                kind = (event.get("item") or {}).get("type")
                if kind not in QUIET and kind != "error":
                    raise CoreFailed(USED_A_TOOL)
            used = event.get("usage") or {}
            self._count(used.get("input_tokens"), used.get("output_tokens"))


class Antigravity(Codex):
    """``agy`` has no switch that removes its tools. Its permission rules deny files and commands, and the event
    log shows the rest (web search), so an answer that used any tool is discarded."""
    host, client, program = "Google", "Antigravity", "agy"
    largest = 180_000                             # it silently shortens standard input above about 190 kB
    SETTINGS = {"toolPermission": "strict", "permissions": {"allow": [], "deny": ["command(*)", "write_file(*)", "read_file(*)", "read_url(*)", "mcp(*)"]}}
    STEPS = {"user_input", "agent_response", "finish", "error_message"}      # an error, such as a used-up quota, is not a tool

    def command(self, task, folder):
        return [self.binary, "--model", f"{self.model}-{self.effort(task)}", "--sandbox", "--no-server", "--new-project",
                "--settings", json.dumps(self.SETTINGS), "--output-format", "stream-json"]

    def prompt(self, task, body):
        # Not --json-schema: that adds a second turn which can replace a complete answer with an empty list.
        # The schema goes into the prompt, and ``fits`` checks the reply as for every client.
        schema = json.dumps(self.schemas[task])
        return f"{self.instructions[task]}\n\n# Answer\nReply with only one JSON object that fits this JSON Schema:\n{schema}\n\n# Input\n".encode() + body

    def _inspect(self, stdout):
        for event in _events(stdout):
            step = event.get("step_update") or {}
            if event.get("event") == "step_update" and step.get("step_type") not in self.STEPS:
                raise CoreFailed(USED_A_TOOL)
            if event.get("event") == "result":
                used = event["result"].get("usage") or {}
                self._count(used.get("input_tokens"), used.get("output_tokens"))

    def _read(self, stdout, folder):
        result = next((e["result"] for e in reversed(_events(stdout)) if e.get("event") == "result"), {})
        if result.get("status") != "SUCCESS":
            raise ValueError
        text = result["response"].strip()
        return json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text))


class Claude(Codex):
    """``claude -p`` with no tools, no user settings, hooks, plugins or MCP servers."""
    host, client, program = "Anthropic", "Claude", "claude"

    def command(self, task, folder):
        return [self.binary, "-p", "--model", self.model, "--effort", self.effort(task), "--tools", "", "--strict-mcp-config",
                "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
                "--system-prompt", self.instructions[task], "--json-schema", json.dumps(self.schemas[task]),
                "--output-format", "json"]

    def _inspect(self, stdout):
        for event in _events(stdout):
            used = event.get("usage") or {}
            self._count(sum(used.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")), used.get("output_tokens"))

    def _read(self, stdout, folder):
        result = json.loads(stdout)
        if result["is_error"]:
            raise ValueError
        return result["structured_output"]


class Local(Codex):
    """A model on this computer behind an OpenAI-style server such as llama.cpp's ``llama-server``. Nothing leaves the machine."""
    host, client, program = "This computer", "local model server", "llama-server"
    URL = "http://127.0.0.1:8080"
    SAMPLING = {"temperature": 1.0, "top_p": 0.95, "top_k": 64}           # MedGemma 2's model card; a fixed seed keeps runs repeatable

    def _call(self, task, body):
        url = os.environ.get("P2P_LOCAL_AI", self.URL)
        if not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost|\[::1\]):\d{1,5}", url):
            raise CoreFailed("The local model server must be on this computer.")
        schema = self.schemas[task]
        sent = {"model": self.model, **self.SAMPLING, "max_tokens": 4000, "chat_template_kwargs": {"enable_thinking": False},
                "seed": 1 + sum(bool(c["problem"]) for c in self.log),                 # a failed answer is not simply repeated
                "messages": [{"role": "user", "content": Antigravity.prompt(self, task, body).decode()}],
                "response_format": {"type": "json_schema", "json_schema": {"name": task, "strict": True, "schema": schema}}}
        request = Request(url + "/v1/chat/completions", json.dumps(sent).encode(), {"Content-Type": "application/json"})
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=max(1800, self.config["timeout_seconds"])) as reply:      # a small computer is slow, not broken
                got = json.loads(reply.read())
            answer = json.loads(got["choices"][0]["message"]["content"])
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise CoreFailed("The local model gave no usable answer. Check that its server is running.") from exc
        self._count((got.get("usage") or {}).get("prompt_tokens"), (got.get("usage") or {}).get("completion_tokens"))
        if not fits(answer, schema):
            raise CoreFailed("The model's answer did not have the expected shape.")
        with self._lock:
            self.usage["calls"] += 1
        return answer


PROVIDERS = {"codex-cli": Codex, "antigravity-cli": Antigravity, "claude-cli": Claude, "local-server": Local}
LAUNCH = {"codex": (Codex, None), "antigravity": (Antigravity, "gemini-4-hydrogen"), "claude": (Claude, "claude-sonnet-5-6"), "local": (Local, "medgemma-2-e4b-it")}   # and the model used unless one is named
USED_A_TOOL = "The model tried to use a tool. Its answer was discarded."


def _events(stdout):
    out = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            out.append(event)
    return out


def fits(value, schema):
    """The part of JSON schema our tasks use. Not every client enforces the schema itself."""
    kind = schema["type"]
    if kind == "object":
        return isinstance(value, dict) and set(value) == set(schema["properties"]) and all(fits(value[k], x) for k, x in schema["properties"].items())
    if kind == "array":
        return isinstance(value, list) and all(fits(x, schema["items"]) for x in value)
    if kind == "boolean":
        return isinstance(value, bool)
    return isinstance(value, str) and value in schema.get("enum", [value])


# ---- what the model is given --------------------------------------------------------------

def library_targets(tables):
    out = defaultdict(set)
    for r in tables["variables"][1]:
        out[r["Domain"]].add(r["Variable"])
    for r in tables["fields"][1]:
        if r.get("SDTM Target Domain") and r.get("SDTM Target Variable"):
            out[r["SDTM Target Domain"]].add(r["SDTM Target Variable"])
    return {k: sorted(v) for k, v in sorted(out.items())}


def _tokens(text):
    return set(re.findall(r"[a-z]{3,}", str(text).lower())) - {"the", "and", "what", "was", "for", "with", "this", "form", "date"}


def examples(rows, domain, questions, *, skip=(), limit=14):
    """Library fields closest to these questions. ``skip`` leaves forms out, for testing."""
    want, ranked = _tokens(" ".join(questions)), []
    for n, r in enumerate(rows):
        if r["FormOID"] in skip or not r.get("SDTM Target Variable"):
            continue
        near = len(want & _tokens(r["Question Text"])) + 2 * (r["SDTM Target Domain"] == domain)
        if near:
            ranked.append((-near, n))
    out, seen = [], Counter()
    for _, n in sorted(ranked):
        r = rows[n]
        target = f"{r['SDTM Target Domain']}.{r['SDTM Target Variable']}"
        if seen[target] < 2:
            seen[target] += 1
            out.append({"question": r["Question Text"], "type": r["Data Type"], "cdash": r.get("CDASH Variable") or "", "target": target})
        if len(out) == limit:
            break
    return out


def _chunks(rows, size):
    return [rows[i:i + size] for i in range(0, len(rows), size)]


# ---- checks on what comes back ------------------------------------------------------------

def check_target(domain, variable, targets):
    """Where the pair comes from, or None. A None pair is never stored."""
    if not re.fullmatch(draft_values.FORMAT["SDTM Target Domain"][0], domain) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,7}", variable):
        return None
    if variable in targets.get(domain, ()):
        return "in the library"
    if domain.startswith("SUPP") or variable in GENERAL or (variable.startswith(domain) and len(variable) > 2):
        return "not in the library, check against SDTMIG"
    return None


NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def problem_with(sentence, passages):
    """Why a sentence cannot be shown, or "". Its sources must hold its numbers, with the same units, and not say the opposite."""
    text, cited = sentence.get("text", "").strip(), sentence.get("sources") or []
    if not text or not cited or any(c not in passages for c in cited):
        return "no source"
    held = "\n".join("\n".join((passages[c]["title"], passages[c]["text"], passages[c]["source"])) for c in cited)
    if set(NUMBER.findall(text)) - set(NUMBER.findall(held)):
        return "a number its sources do not hold"
    if ai_guard.unit_changed(text, held) or ai_guard.point_changed(text, held):
        return "a number with another unit than its sources"
    if ai_guard.negation_flipped(text, held):
        return "the opposite of its sources"
    if ai_guard.invented_names(text, held):
        return "a name its sources do not hold"
    if not ai_guard.bound_statement(text, [passages[c] for c in cited]):
        return "no cited passage supports this complete statement"
    return ""


def supported(sentence, passages):
    return not problem_with(sentence, passages)


def short_problems(full, short):
    """Why a short form cannot replace the full text. An empty list means it fits and keeps every condition."""
    if not 0 < len(short) <= 200 or len(short) >= len(full):
        return ["it is longer than 200 characters" if len(short) > 200 else "it is not a shorter text"]
    return [f"it adds {x}" for x in ai_guard.added(full, short)] + [f"it leaves out {x}" for x in ai_guard.lost_conditions(full, short)]


def shortened(full, short):
    return not short_problems(full, short)


# ---- operating the draft -------------------------------------------------------------------

class Core:
    """Runs the whole build for one study version, and answers questions about it."""
    def __init__(self, desk, client):
        self.desk, self.client = desk, client
        self._jobs, self._lock = {}, Lock()

    def about(self):
        local = isinstance(self.client, Local)
        host = "this computer. Nothing is sent out" if local else f"{self.client.host}, through the local {self.client.client} login"
        if self.client.client == "direct API":
            host = self.client.host + " (direct API; judge account)"
        return {"model": self.client.model, "host": host, "problem": "", "mode": "ai", "network_enabled": not local}

    # Values are written one at a time through the validator a person's entries use.
    def _save(self, study, version, entries, extra=()):
        saved, refused = 0, []
        with self._lock:
            v = self.desk.view(study, version)
            rows = []
            open_keys = {g["key"] for g in v["gaps"] if g["state"] == "open"}
            open_keys |= {f["key"] for f in v["designs"] if not f["fields"]} | {draft_values.case_key(c["Check ID"]) for c in v["uncovered"]}
            cased = {draft_values.case_key(r["Check ID"]) for r in v["written"]}
            for e in entries:
                if e["key"] not in open_keys or e["key"] in cased:
                    continue                      # a person answered first
                try:
                    _, ok = draft_values.check_values({"reviewer": self.author, "values": [e]}, v["gaps"], v["uncovered"], v["designs"], scope=v["value_scope"])
                    rows += ok
                except draft_values.ValueRefused as exc:
                    refused.append(str(exc))
            saved = len(rows)
            rows += [(k, json.dumps(x, ensure_ascii=False), b) for k, x, b in extra]
            if rows:
                self.desk.values.add(study, version, self.author, rows, expected_revision=v["value_revision"])
        return saved, refused

    @property
    def author(self):
        return f"{AUTHOR} ({self.client.model})"

    def _evidence(self, study, version, item):
        found = [p for p in self.desk.passages(study, version) if p["kind"].startswith("Protocol")]
        near = draft_ask.search(item["activity"], found, 8)
        return [e["text"] for e in item["evidence"]][:6] + [f"{p['title']}: {p['text']}" for p in near]

    def _owner(self, v, oid):
        keys = next(r["Source Activity IDs"] for r in v["tables"]["Forms"][1] if r["FormOID"] == oid).split(", ")
        return next(i for i in v["items"] if i["key"] == keys[0])

    def design(self, study, version):
        v = self.desk.view(study, version)
        empty = [f for f in v["designs"] if not f["fields"]]
        ids = {f"D{n}": f for n, f in enumerate(empty, 1)}

        def work(group):
            got = self.client.ask("design_forms", study, {"types": list(draft_values.TYPES), "forms": [
                {"id": i, "name": f["name"], "evidence": self._evidence(study, version, self._owner(v, f["form"]))} for i, f in group]})
            return self._save(study, version, [{"key": ids[f["id"]]["key"], "basis": ids[f["id"]]["basis"],
                "fields": [[x["question"], x["type"], x["choices"] if x["type"] == "choice" else []] for x in f["fields"]]}
                for f in got["forms"] if f["id"] in ids and f["fields"]])
        return [lambda g=g: work(g) for g in _chunks(list(ids.items()), self.client.config["forms_per_call"])]

    def fields(self, study, version):
        v = self.desk.view(study, version)
        tables = self.desk._bound()[2]
        targets = library_targets(tables)
        gaps = {g["key"]: g for g in v["gaps"] if g["state"] == "open"}
        known = {(r.get("CDASH Variable"), r.get("SDTM Target Domain"), r.get("SDTM Target Variable")) for r in tables["fields"][1]}
        lists = defaultdict(list)
        for r in v["tables"]["Codelists"][1]:
            lists[r["CodelistID"]].append(r.get("Decode") or r["CodedValue"])
        rows = defaultdict(list)
        for r in v["tables"]["Fields"][1]:
            if r["Classification"] == "New":
                rows[r["FormOID"]].append(r)
        forms = [r for r in v["tables"]["Forms"][1] if r["FormOID"] in rows and (
            any(f"Fields|{r['FormOID']}|{f['FieldOID']}|SDTM Target Variable" in gaps for f in rows[r["FormOID"]]))]
        numbered = {f"F{n}": r for n, r in enumerate(forms, 1)}

        def work(group):
            sent, index = [], {}
            for fid, form in group:
                fs = {f"{fid}.{n}": r for n, r in enumerate(rows[form["FormOID"]], 1)}
                index[fid] = fs
                item = self._owner(v, form["FormOID"])
                domain = next((r["Source Domain Nomination"] for r in fs.values() if r["Source Domain Nomination"] != PENDING), "")
                sent.append({"id": fid, "name": form["FormName"], "domain": domain, "activity": item["activity"],
                    "visits": len(item["encounters"]), "evidence": self._evidence(study, version, item)[:8],
                    "examples": examples(tables["fields"][1], domain, [r["Question Text"] for r in fs.values()]),
                    "fields": [{"id": i, "question": r["Question Text"], "type": r["Data Type"], "choices": lists.get(r.get("Codelist/Unit"), [])[:20]} for i, r in fs.items()]})
            got = self.client.ask("map_fields", study, {"library_targets": targets, "forms": sent})
            entries, extra, dropped = [], [], []
            for answer in got["forms"]:
                form = numbered.get(answer["id"]) if answer["id"] in index else None
                if not form:
                    continue
                oid = form["FormOID"]
                if form["Primary SDTM Domain"] == PENDING and (g := gaps.get(f"Forms|{oid}|Primary SDTM Domain")) and answer["form_domain"] in targets:
                    entries.append({"key": g["key"], "basis": g["basis"], "value": answer["form_domain"]})
                if answer["is_log"] != "unsure":
                    extra.append((f"LOG|{oid}", {"is_log": answer["is_log"], "reason": answer["log_reason"][:300]}, log_basis(v["value_scope"], form)))
                for f in answer["fields"]:
                    row = index[answer["id"]].get(f["id"])
                    if not row:
                        continue
                    where = check_target(f["domain"], f["variable"], targets)
                    if not where:
                        dropped.append(f"{row['Question Text'][:80]}: {f['domain']}.{f['variable']} is not a usable SDTM target")
                        continue
                    cdash = f["cdash"]
                    if cdash and not ai_guard.cdash_related(cdash, f["domain"], f["variable"], known):
                        dropped.append(f"{row['Question Text'][:80]}: CDASH {cdash} does not collect {f['domain']}.{f['variable']}")
                        cdash = ""
                    values = {"SDTM Target Domain": f["domain"], "SDTM Target Variable": f["variable"], "CDASH Variable": cdash}
                    base = f"Fields|{oid}|{row['FieldOID']}|"
                    for column, value in values.items():
                        if value and (g := gaps.get(base + column)):
                            entries.append({"key": g["key"], "basis": g["basis"], "value": value})
                    code = f["test_code"] if re.fullmatch(r"[A-Z][A-Z0-9_]{0,7}", f["test_code"]) else ""
                    if g := gaps.get(base + "SDTM Target Variable"):
                        extra.append((f"WHY|{oid}|{row['FieldOID']}", {"test_code": code, "confidence": f["confidence"], "check": where,
                            "reason": f["reason"][:300], "target": f"{f['domain']}.{f['variable']}"}, g["basis"]))
            saved, refused = self._save(study, version, entries, extra)
            return saved, refused + dropped
        return [lambda g=g: work(g) for g in _chunks(list(numbered.items()), self.client.config["forms_per_call"])]

    def cases(self, study, version):
        v = self.desk.view(study, version)
        done = {r["Check ID"] for r in v["written"]}
        todo = {f"C{n}": c for n, c in enumerate((c for c in v["uncovered"] if c["Check ID"] not in done), 1)}

        def work(group):
            got = self.client.ask("test_cases", study, {"checks": [{"id": i, "kind": c.get("Check Category / Type"), "form": c.get("CDISC Domain / CRF"),
                "rule": c.get("Condition / Logic (Plain English)"), "message": c.get("Query / Message Text"), "allowed": draft_values.expected_results(c)} for i, c in group]})
            sent = dict(group)
            return self._save(study, version, [{"key": draft_values.case_key(sent[a["id"]]["Check ID"]),
                "basis": draft_values.check_basis(sent[a["id"]], scope=v["value_scope"]),
                "cases": [[c["name"], c["given"], c["expected"]] for c in a["cases"]]} for a in got["checks"] if a["id"] in sent and a["cases"]])
        return [lambda g=g: work(g) for g in _chunks(list(todo.items()), self.client.config["checks_per_call"])]

    def criteria(self, study, version):
        v = self.desk.view(study, version)
        full = {r["IETESTCD"]: r["IETEST"] for r in v["tables"]["SDTM_TI"][1]}
        todo = {g["ident"][0]: g for g in v["gaps"] if g["table"] == "SDTM_TI" and g["state"] == "open"}

        def work():
            good, wrong = {}, {}
            for attempt in range(2):                          # one more try, told what was wrong
                ask = [{"id": i, "text": full[i], **({"problems": wrong[i]} if i in wrong else {})} for i in todo if i not in good]
                if not ask:
                    break
                for a in self.client.ask("shorten_text", study, {"limit": 200, "criteria": ask})["criteria"]:
                    if a["id"] in todo and a["id"] not in good:
                        text = " ".join(a["text"].split())
                        if found := short_problems(full[a["id"]], text):
                            wrong[a["id"]] = found
                        else:
                            good[a["id"]] = text
            saved, refused = self._save(study, version, [{"key": todo[i]["key"], "basis": todo[i]["basis"], "value": text} for i, text in good.items()])
            return saved, refused + [f"{i}: the short form was refused because {'; '.join(p)}. Shorten it by hand." for i, p in wrong.items() if i not in good]
        return [work] if todo else []

    STEPS = (("design", "Designing forms the protocol names without fields"), ("fields", "Mapping new fields to CDASH and SDTM"),
             ("cases", "Writing edit check test cases"), ("criteria", "Shortening long eligibility text"))

    def start(self, study, version):
        self.desk.view(study, version)            # unknown studies fail here, before a job exists
        with self._lock:
            job = self._jobs.get((study, version))
            if job and job["state"] == "running":
                return job
            job = self._jobs[study, version] = {"state": "running", "problem": "", "model": self.client.model,
                "steps": [{"name": label, "done": 0, "total": None, "saved": 0, "refused": []} for _, label in self.STEPS]}
        Thread(target=self._work, args=(study, version, job), daemon=True).start()
        return job

    def _work(self, study, version, job):
        try:
            with ThreadPoolExecutor(self.client.config["parallel_calls"]) as pool:
                for step, (name, _) in zip(job["steps"], self.STEPS):
                    parts = getattr(self, name)(study, version)
                    step["total"] = len(parts)
                    for f in as_completed([pool.submit(p) for p in parts]):
                        try:
                            saved, refused = f.result()
                            step["saved"] += saved
                            step["refused"] += refused
                        except CoreFailed as exc:
                            job["problem"] = str(exc)
                        step["done"] += 1
            job["state"] = "partial" if job["problem"] else "done"
        except Exception as exc:                  # the page must learn that the job ended
            job.update(state="failed", problem=f"The build stopped ({type(exc).__name__}). Values already saved are kept.")

    def status(self, study, version):
        return self._jobs.get((study, version)) or {"state": "idle", "problem": "", "model": self.client.model, "steps": []}

    def answer(self, study, version, question):
        found = self.desk.passages(study, version)
        local = draft_ask.ask(question, found)    # refuses empty and oversized questions
        owned = defaultdict(list)
        for output, team in self.desk._bound()[0]["teams"].items():
            owned[team].append(draft_ask.COUNTED.get(output, output.replace("_", " ")))
        teams = [{"kind": "Team", "title": f"Outputs owned by the team {team}", "text": f"Changes to these outputs affect {team}: {', '.join(names)}.",
                          "source": "draft rules"} for team, names in owned.items()]
        chosen = draft_ask.search(question, found, self.client.config["ask_passages"], per_kind=12, strict=False)
        if not chosen:
            return local
        if re.search(r"team|affect|impact|change|who|responsib", question, re.I):
            chosen += teams
        sent = {f"S{n}": p for n, p in enumerate(chosen, 1)}
        got = self.client.ask("ask", study, {"question": question, "passages": [{"id": i, "kind": p["kind"], "title": p["title"], "text": p["text"]} for i, p in sent.items()]})
        kept = [s for s in got["answer"] if supported(s, sent)]
        removed = len(got["answer"]) - len(kept)
        order = list(dict.fromkeys(c for s in kept for c in s["sources"]))
        number = {c: n for n, c in enumerate(order, 1)}
        if not kept:
            return {**local, "removed": removed, "note": "The model found no supported answer. " + local["note"]}
        return {"mode": "answer", "model": self.client.model, "removed": removed, "note": "",
                "sentences": [{"text": s["text"], "sources": [number[c] for c in s["sources"]]} for s in kept], "passages": [sent[c] for c in order]}


# ---- showing suggestions in the draft --------------------------------------------------------

def log_basis(scope, form):
    return digest(canonical([scope, "LOG", form["FormOID"], form["FormName"], form["Source Activity IDs"]]))


def annotate(tables, supplied, gaps, scope):
    """Show the model's reasons and log suggestions in the draft. Never called for a reviewed export."""
    known = draft_values.latest(supplied)
    ai = {k: h for k, h in known.items() if h["reviewer"].startswith(AUTHOR)}
    if not ai:
        return tables, []
    out, notes = {k: (c, list(r)) for k, (c, r) in tables.items()}, []
    by_key = {g["key"]: g for g in gaps}
    columns, fields = out["Fields"]
    more = ("AI Test Code", "AI Confidence", "AI Reason")
    for n, r in enumerate(fields):
        why, g = ai.get(f"WHY|{r['FormOID']}|{r['FieldOID']}"), by_key.get(f"Fields|{r['FormOID']}|{r['FieldOID']}|SDTM Target Variable")
        if not why or not g or g["state"] != "filled" or why["basis"] != g["basis"] or not str((g["entered"] or {}).get("reviewer")).startswith(AUTHOR):
            continue
        x = json.loads(why["value"])
        fields[n] = {**r, "Variable Status": f"AI-suggested, not reviewed; target {x['check']}", "AI Test Code": x["test_code"], "AI Confidence": x["confidence"], "AI Reason": x["reason"]}
    out["Fields"] = [*columns, *(c for c in more if c not in columns)], fields
    grid = {r["FormOID"]: n for n, r in enumerate(out["Form_by_Visit"][1])}
    for n, r in enumerate(out["Forms"][1]):
        hint = ai.get(f"LOG|{r['FormOID']}")
        if r.get("IsLog") != PENDING or not hint or hint["basis"] != log_basis(scope, r):
            continue
        x = json.loads(hint["value"])
        yes = x["is_log"] == "yes"
        out["Forms"][1][n] = {**r, "IsLog": "Yes" if yes else "No"}
        at = grid[r["FormOID"]]
        out["Form_by_Visit"][1][at] = {**out["Form_by_Visit"][1][at], "LOGS": "X" if yes else None}
        notes.append((r["FormOID"], r["FormName"], f"AI suggests {'a log form' if yes else 'one entry per visit'}: {x['reason']} Confirm when you approve the form."))
    return out, notes
