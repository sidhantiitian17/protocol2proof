"""Compare models as the AI core on the problem statement's five questions. Not clinical validation.

run     one model, one full pass, live calls only; writes every scored item to a JSON file
report  combine result files into one table with 95% intervals
compare set the models against the best one on the same items, and show how each one fails

Answer keys come from the kit: the USDM files, the two sample Collation Lists and the library. The
"Organiser Only" workbook is never opened. Tasks, keys and weights are in ai/benchmark.json.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html import unescape
import io
import json
from pathlib import Path
from threading import Lock
import random
import re
import shutil
import statistics
import time
import zipfile

import openpyxl

from . import draft_changes, draft_values
from .ai_guard import NEGATED
from .ai_core import HERE, LAUNCH, S, Core, CoreFailed, _list, _obj, _one, examples, library_targets
from .service import StudyCatalog
from .study_drafts import DraftDesk, _design, _ext, visits
from .study_graph import study_graph

PLAN = json.loads((HERE / "benchmark.json").read_bytes())
IDS = _list(S)
EXTRA = {
    "read_schedule": ("`tables` holds one Schedule of Activities, printed in parts. Each row has an `id`, its `activity` and its `cells`, in the order of `visits`. "
                      "A cell with an X, or a letter in brackets, means the activity is done at that visit. The same activity has the same `id` in every part. "
                      "For every `id` list all its visits over all parts, copied exactly from `visits`. Use an empty list when it has none.",
                      _obj(rows=_list(_obj(id=S, visits=IDS)))),
    "link_endpoints": ("For each endpoint list the ids of the activities whose data directly measure it. Leave out activities that are only related.",
                       _obj(endpoints=_list(_obj(id=S, activities=IDS)))),
    "match_forms": ("For each activity list the library forms that should collect its data, by `oid`. Choose a form only when it fits what the activity collects. "
                    "Use the single value `NEW` when the activity needs a form and no library form is suitable. Use an empty list when no form is needed.",
                    _obj(activities=_list(_obj(id=S, forms=IDS)))),
    "compare_versions": ("`old` and `new` describe two versions of one protocol. List every item that was added, removed or modified, once, by `area` and `id`. "
                         "Compare every property, including the visit list of each activity. Leave out unchanged items.",
                         _obj(changes=_list(_obj(area=S, id=S, change=_one("added", "removed", "modified"))))),
    "find_impact": ("`links` are directed pairs [from, to]: a change in the first may affect the second. Starting at `changed`, follow the links forward, "
                    "step by step, to the end. List every id reached. Leave out `changed` itself. Do not go backwards.",
                    _obj(affected=IDS)),
}


# ---- answer keys ------------------------------------------------------------------------

def read_word(kit, study):
    """The schedule tables of the Word protocol as [[row, …], …]."""
    with zipfile.ZipFile(kit) as z:
        name = next(n for n in z.namelist() if re.search(rf"/{study}_Protocol_V1\.0_ICH-M11\.docx$", n))
        xml = zipfile.ZipFile(io.BytesIO(z.read(name))).read("word/document.xml").decode()
    out = []
    for t in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S):
        rows = [[unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)", c))).strip() for c in re.findall(r"<w:tc>.*?</w:tc>", r, re.S)]
                for r in re.findall(r"<w:tr[ >].*?</w:tr>", t, re.S)]
        if rows[0][0] == "Activity" and rows[0][-1] == "Section":
            out.append(rows)
    return out


def collation(kit, study, library):
    """{activity: forms}, with NEW for a form outside the library, and {activities of a new form: is it a log form}."""
    with zipfile.ZipFile(kit) as z:
        book = openpyxl.load_workbook(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(f"{study}_Collation_List.xlsx")))))
    rows = [list(r) for r in book["Form_by_Visit"].iter_rows(values_only=True)]
    head = next(i for i, r in enumerate(rows) if r and r[0] == "FormOID")
    forms, logs = defaultdict(set), {}
    for r in rows[head + 1:]:
        if not r[0]:
            continue
        r = dict(zip(rows[head], r))
        acts = frozenset(a.strip() for a in str(r["Source Activity IDs"] or "").split(",") if a.strip())
        for a in acts:
            forms[a].add(r["FormOID"] if r["FormOID"] in library else "NEW")
        if r["FormOID"] not in library:
            logs[acts] = bool(r.get("LOGS"))
    return forms, logs


def downstream(edges, start):
    after, seen = defaultdict(set), {start}
    for e in edges:
        after[e["from"]].add(e["to"])
    todo = [start]
    while todo:
        for n in after[todo.pop()] - seen:
            seen.add(n)
            todo.append(n)
    return seen - {start}


# ---- the runner -------------------------------------------------------------------------

class Patient:
    """The app's client with a second attempt. Every attempt is still in the client's log."""
    def __init__(self, client, attempts):
        self._client, self._attempts, self.lost = client, attempts, []

    def __getattr__(self, name):
        return getattr(self._client, name)

    def ask(self, task, study, payload):
        for n in range(self._attempts):
            try:
                return self._client.ask(task, study, payload)
            except CoreFailed as exc:
                if n + 1 == self._attempts:
                    self.lost.append({"task": task, "study": study, "problem": str(exc)})
                    raise


def pairs(truth, found):
    """Counts for F1, one row per item so that intervals can resample whole items."""
    return [[len(truth[k] & found.get(k, set())), len(found.get(k, set()) - truth[k]), len(truth[k] - found.get(k, set()))] for k in truth] + \
           [[0, len(v), 0] for k, v in found.items() if k not in truth]


def keys(truth, found):
    """One ID for each row of pairs."""
    return [*truth, *(f"+{k}" for k in found if k not in truth)]


class Bench:
    def __init__(self, kit, client):
        self.kit, self.desk = kit, DraftDesk(StudyCatalog(kit))
        self.client = Patient(client, PLAN["attempts"])
        self.items, self.detail = defaultdict(list), defaultdict(list)
        self.ids, self.lock = defaultdict(list), Lock()
        self.forms = {f["FormOID"]: f for f in self.desk._bound()[2]["forms"][1]}

    def add(self, measure, study, ids, rows):
        """Keep each scored item with its own ID. Calls run in parallel, so the order differs between runs."""
        rows, ids = list(rows), [f"{study}|{i}" for i in ids]
        assert len(rows) == len(ids)
        with self.lock:
            self.items[measure] += rows
            self.ids[measure] += ids

    def pairs(self, measure, study, truth, found):
        self.add(measure, study, keys(truth, found), pairs(truth, found))

    def facts(self, study, version):
        ver, design = _design(self.desk.items(study, version)[0])
        return ver, design, draft_changes.facts(ver, design, _ext, visits({"study": {"versions": [ver]}}))

    def ask(self, task, study, payload):
        try:
            return self.client.ask(task, study, payload)
        except CoreFailed:
            return None                           # scored as nothing found

    def schedule(self, study):
        _, design, _ = self.facts(study, "1.0")
        tables = read_word(self.kit, study)
        order = [e["id"] for e in design["encounters"]]
        heads = [h for t in tables for h in t[0][1:-1]]
        assert len(heads) == len(order) == len(set(heads))
        name = dict(zip(order, heads))
        done = defaultdict(set)
        for line in design["scheduleTimelines"]:
            for i in line["instances"]:
                for a in i.get("activityIds", []):
                    done[a].add(name[i["encounterId"]])
        ids, sent = {}, []
        known = {a["name"]: a["id"] for a in design["activities"]}
        for t in tables:
            part = []
            for r in t[3:]:
                activity = known.get(r[0]) or known.get(re.sub(r"(?: \([a-z]\))+$", "", r[0]))
                if activity:
                    ids.setdefault(activity, f"R{len(ids) + 1}")
                    part.append({"id": ids[activity], "activity": r[0], "cells": r[1:-1]})
            sent.append({"visits": t[0][1:-1], "rows": part})
        got = self.ask("read_schedule", study, {"tables": sent})
        found = {r["id"]: set(r["visits"]) for r in got["rows"]} if got else {}
        self.pairs("schedule", study, {i: done[a] for a, i in ids.items()}, found)

    def endpoints(self, study):
        _, _, facts = self.facts(study, "1.0")
        acts = [{"id": i, "name": n, "detail": x["description"]} for area, i, n, x in facts if area == "Activities"]
        ends = {i: (n, set(x["measured by"])) for area, i, n, x in facts if area == "Endpoints" and x["measured by"]}
        got = self.ask("link_endpoints", study, {"activities": acts, "endpoints": [{"id": i, "text": n} for i, (n, _) in ends.items()]})
        self.pairs("endpoints", study, {i: t for i, (_, t) in ends.items()}, {r["id"]: set(r["activities"]) for r in got["endpoints"]} if got else {})

    def matching(self, study):
        truth, _ = collation(self.kit, study, self.forms)
        items = [i for i in self.desk.view(study, "1.0")["items"] if not i.get("kind")]
        got = self.ask("match_forms", study, {
            "library": [{"oid": f["FormOID"], "name": f["FormName"], "content": f["Description"]} for f in self.forms.values()],
            "activities": [{"id": i["key"], "name": i["activity"], "evidence": [e["text"] for e in i["evidence"] if e["kind"] in ("Protocol activity", "Fields the protocol needs")]} for i in items]})
        found = {r["id"]: set(r["forms"]) for r in got["activities"]} if got else {}
        self._match("", study, truth, found, items)
        self._match("rules_", study, truth, {i["key"]: set(i["forms"]) for i in items}, items)

    def _match(self, who, study, truth, found, items):
        acts = [i["key"] for i in items]
        self.pairs(who + "matching", study, {k: truth[k] for k in acts}, {k: found.get(k, set()) for k in acts})
        self.pairs(who + "gaps", study, {k: truth[k] & {"NEW"} for k in acts}, {k: found.get(k, set()) & {"NEW"} for k in acts})
        if not who:
            self.detail["matching"] += [[k, sorted(truth[k]), sorted(found.get(k, []))] for k in acts if truth[k] != found.get(k, set())]

    def masked(self):
        """Hide the target of library fields on forms that were never used while the instructions were written."""
        plan, tables = PLAN["masked_fields"], self.desk._bound()[2]
        rows, by_form = tables["fields"][1], defaultdict(list)
        for r in rows:
            if r.get("SDTM Target Domain") and r.get("SDTM Target Variable"):
                by_form[r["FormOID"]].append(r)
        def take(order, count):
            out, n = [], 0
            for oid in order:
                if n >= count:
                    break
                out.append(oid)
                n += len(by_form[oid])
            return out
        def shuffled(names, seed):
            names = sorted(names)
            random.Random(seed).shuffle(names)
            return names
        used = {oid for seed in plan["tuning_seeds"] for oid in take(shuffled(by_form, seed), plan["tuning_count"])}
        fresh = shuffled(set(by_form) - used, plan["seed"])
        fresh.sort(key=lambda o: not any(r.get("CDASH Variable") for r in by_form[o]))     # few fields have a known CDASH name
        picked, targets, lists = take(fresh, plan["count"]), library_targets(tables), defaultdict(list)
        for r in tables["codelists"][1]:
            lists[r["CodelistID"]].append(r.get("Decode") or r["CodedValue"])

        def work(group):
            truth, sent, place = {}, [], {}
            for n, oid in enumerate(group, 1):
                form, fields = self.forms[oid], []
                for m, r in enumerate(by_form[oid], 1):
                    truth[f"F{n}.{m}"], place[f"F{n}.{m}"] = r, f"{oid}.{m}"
                    fields.append({"id": f"F{n}.{m}", "question": r["Question Text"], "type": r["Data Type"], "choices": lists[r.get("Codelist/Unit")][:20]})
                domain = form["Primary SDTM Domain"]
                sent.append({"id": f"F{n}", "name": form["FormName"], "domain": domain, "activity": form["FormName"], "visits": 0, "evidence": [form["Description"]],
                             "examples": examples(rows, domain, [f["question"] for f in fields], skip={oid}), "fields": fields})
            got = self.ask("map_fields", "LIBRARY", {"library_targets": targets, "forms": sent})
            answers = {f["id"]: f for form in got["forms"] for f in form["fields"]} if got else {}
            for i, r in truth.items():
                a, want = answers.get(i), f"{r['SDTM Target Domain']}.{r['SDTM Target Variable']}"
                hit = bool(a) and f"{a['domain']}.{a['variable']}" == want
                self.add("sdtm", "LIBRARY", [place[i]], [int(hit)])
                near = examples(rows, self.forms[r["FormOID"]]["Primary SDTM Domain"], [r["Question Text"]], skip={r["FormOID"]}, limit=1)
                self.add("rules_sdtm", "LIBRARY", [place[i]], [int(bool(near) and near[0]["target"] == want)])
                if r.get("CDASH Variable"):
                    self.add("cdash", "LIBRARY", [place[i]], [int(bool(a) and a["cdash"] == r["CDASH Variable"])])
                if not hit:
                    self.detail["sdtm"].append([r["FormOID"], r["Question Text"][:90], want, a and f"{a['domain']}.{a['variable']}", a and a["confidence"]])
        size = self.client.config["forms_per_call"]
        return [lambda g=picked[i:i + size]: work(g) for i in range(0, len(picked), size)]

    def build(self, core, study):
        """The app's own Build with AI, then its own tables."""
        before = {c["Check ID"]: c for c in self.desk.view(study, "1.0")["uncovered"]}
        began = time.monotonic()
        job = core.start(study, "1.0")
        while job["state"] == "running":
            time.sleep(.2)
        took = round(time.monotonic() - began, 1)
        v = self.desk.view(study, "1.0")
        _, logs = collation(self.kit, study, self.forms)
        new = [f for f in v["tables"]["Forms"][1] if f["Classification"] == "New"]
        for acts, is_log in sorted(logs.items(), key=lambda x: sorted(x[0])):
            mine = [f for f in new if acts & set(f["Source Activity IDs"].split(", "))]
            said = {"Yes": True, "No": False}.get(mine[0]["IsLog"]) if mine else None
            self.add("log_forms", study, ["+".join(sorted(acts))], [int(said is is_log)])
            if said is not is_log:
                self.detail["log_forms"].append([study, sorted(acts), is_log, said])
        written = defaultdict(set)
        for r in v["written"]:
            written[r["Check ID"]].add(r["Expected Result"] if "Expected Result" in r else r[list(r)[-1]])
        for cid, c in before.items():
            allowed = draft_values.expected_results(c)
            need = set(allowed[:2])
            self.add("test_cases", study, [cid], [int(bool(written[cid]) and need <= written[cid])])
        fields = [r for r in v["tables"]["Fields"][1] if r["FormOID"] in {f["FormOID"] for f in new}]
        self.detail["builds"].append({"study": study, "seconds": took, "state": job["state"], "refused": [r for s in job["steps"] for r in s["refused"]],
            "new_fields": len(fields), "with_sdtm_target": sum("PENDING" not in (r["SDTM Target Domain"], r["SDTM Target Variable"]) for r in fields)})

    def amendment(self):
        study, was, now = PLAN["amendment"]
        areas = ("Visits", "Activities", "Eligibility", "Endpoints", "Objectives", "Study design", "Conditions")
        old, new = ({(a, i): {"area": a, "id": i, "label": n, **x} for a, i, n, x in self.facts(study, v)[2] if a in areas} for v in (was, now))
        truth = {k: {"added" if k not in old else "removed" if k not in new else "modified"} for k in {**old, **new} if old.get(k) != new.get(k)}
        got = self.ask("compare_versions", study, {"old": list(old.values()), "new": list(new.values())})
        found = {(c["area"], c["id"]): {c["change"]} for c in got["changes"]} if got else {}
        self.pairs("amendment", study, truth, found)
        self.detail["amendment"] += [[*k, sorted(truth.get(k, [])), sorted(found.get(k, []))] for k in sorted({*truth, *found}) if truth.get(k) != found.get(k)]

    def impact(self, study, version, kind, id_):
        g = study_graph(study, version, self.desk.view(study, version))
        keep = {n["id"]: n for n in g["nodes"] if n["kind"] in ("visit", "endpoint", "activity", "form", "check", "vendor", "dmp", "report")}
        edges = [e for e in g["edges"] if e["from"] in keep and e["to"] in keep]
        short = {n: f"N{i}" for i, n in enumerate(sorted({x for e in edges for x in e.values()}), 1)}
        truth = {short[n] for n in downstream(edges, f"{kind}:{id_}")}
        links = [[short[e["from"]], short[e["to"]]] for e in edges]
        random.Random(1).shuffle(links)
        got = self.ask("find_impact", study, {"changed": short[f"{kind}:{id_}"], "names": {short[n]: keep[n]["label"][:80] for n in short}, "links": links})
        found = set(got["affected"]) if got else set()
        extra = sorted(found - truth)
        self.add("impact", f"{study}|{id_}", [*sorted(truth), *(f"+{n}" for n in extra)], [[int(n in found), 0, int(n not in found)] for n in sorted(truth)] + [[0, 1, 0]] * len(extra))

    def questions(self, study, version, n):
        """Checkable questions, built from the protocol file and asked through the app's own Ask."""
        _, _, facts = self.facts(study, version)
        plan = [(n_, x) for a, _, n_, x in facts if a == "Visits"]
        labels, pick, out = [n_ for n_, _ in plan], random.Random(n + 1), []
        acts = [(n_, x["visits"]) for a, _, n_, x in facts if a == "Activities" and 2 <= len(x["visits"]) <= 7]
        for name, at in pick.sample(acts, 2):
            out.append((f"At which visits is this activity done: {name}?", "visits", (labels, set(at))))
        timed = [(n_, x) for n_, x in plan if x["day"] and x["days allowed before"] == x["days allowed after"] and x["days allowed before"] not in ("", "0")]
        name, x = pick.choice(timed)
        out.append((f"On which study day is {name} planned, and how many days either side are allowed?", "window", (name, x["day"], x["days allowed before"])))
        count = next(x["value"] for a, i, _, x in facts if a == "Study design" and i == "Planned participants")
        out.append(("How many participants are planned?", "count", count))
        item = pick.choice([i for i in self.desk.view(study, version)["items"] if not i.get("kind") and len(i["forms"]) == 1 and i["forms"] != ["NEW"]
                            and self.forms[i["forms"][0]]["FormName"].lower() not in i["activity"].lower()])     # the question must not hold the answer
        out.append((f"Which form is suggested for this activity: {item['activity']}?", "form",
                    (self.forms[item["forms"][0]]["FormName"], item["activity"], [f["FormName"] for f in self.forms.values()])))
        out.append((PLAN["unanswerable"][n], "none", None))
        return out

    def question(self, core, study, version, text, kind, want):
        try:
            got = core.answer(study, version, text)
        except CoreFailed:
            got = None
        said = "\n".join(s["text"] for s in got.get("sentences", [])) if got else ""
        ok = bool(got) and grade(kind, want, said)
        self.add("questions", study, [text], [int(ok)])
        if kind == "none":
            self.add("refusals", study, [text], [int(ok)])
        if got and said:
            self.items["cited"] += [1] * len(got["sentences"])
        self.items["cited"] += [0] * (got or {}).get("removed", 0)
        self.detail["questions"].append([study, text, ok, said])

    def run(self):
        core = Core(self.desk, self.client)
        self.desk._bound()
        jobs = [lambda s=s: self.schedule(s) for s in PLAN["schedule_studies"]] + [lambda s=s: self.endpoints(s) for s in PLAN["endpoint_studies"]]
        jobs += [lambda s=s: self.matching(s) for s in PLAN["reference_studies"]] + self.masked() + [self.amendment]
        jobs += [lambda x=x: self.impact(*x) for x in PLAN["impact"]]
        for n, (s, v) in enumerate(PLAN["question_studies"]):
            jobs += [lambda q=q, s=s, v=v: self.question(core, s, v, *q) for q in self.questions(s, v, n)]
        with ThreadPoolExecutor(self.client.config["parallel_calls"]) as pool:
            list(pool.map(lambda j: j(), jobs))
        for s in PLAN["reference_studies"]:        # alone, so that the build time is the app's
            self.build(core, s)
        return {"items": self.items, "ids": self.ids, "detail": self.detail, "log": self.client.log, "lost": self.client.lost, "usage": dict(self.client.usage)}


# ---- grading ----------------------------------------------------------------------------

def visits_in(text, labels):
    """Which visits an answer names. Numbers win; an answer without visit numbers is read by timing."""
    out, numbered = set(), {}
    for name in labels:
        m = re.match(r"Visit (\d+[A-Z]?)\b", name)
        if m:
            numbered[m[1]] = name
    keys = list(numbered)
    for run in re.findall(r"\bVisits? (\d+[A-Z]?\b(?:(?:,? and |, ?|–|-| to | through )(?:Visit )?\d+[A-Z]?\b)*)", text):
        for a, b in re.findall(r"(\d+[A-Z]?)(?:(?:–|-| to | through )(?:Visit )?(\d+[A-Z]?))?", run):
            if a in numbered:
                out |= {numbered[k] for k in (keys[keys.index(a):keys.index(b) + 1] if b in numbered else [a])}
    by_number = bool(out)
    for name in labels:
        if name in numbered.values():
            part = re.sub(r"\s*\(.*", "", name.split(" – ", 1)[-1])
            if not by_number and re.search(rf"\b{re.escape(part)}\b", text):
                out.add(name)
    for name in set(labels) - set(numbered.values()):
        if re.sub(r"\s*\(.*", "", name).lower() in text.lower():
            out.add(name)
    return out


def denied(text, at):
    """Whether the words just before a claim deny it: "not planned on Day 29"."""
    before = re.split(r"[.;:]\s|\n", text[:at])[-1]
    return bool(NEGATED.search(" ".join(before.split()[-7:])))


def claims(pattern, text):
    """[(value, denied)] for every claim of one kind, in order."""
    return [(next(g for g in m.groups() if g), denied(text, m.start())) for m in re.finditer(pattern, text, re.I)]


def _window_grade(want, said):
    """Score the bounded answer grammar. Only a clause naming the target supplies its day/window.

    No carry of a day, window, or truth value between different subjects. Unknown constructions
    abstain rather than awarding points for an answer we cannot parse.
    """
    label, day, tolerance = want
    marker = "__QUESTION_SUBJECT__"
    if not label or marker.lower() in said.lower():
        return False
    text = re.sub(rf"(?<!\w){re.escape(label)}(?!\w)", marker, said, flags=re.I)
    parts = [p.strip() for p in re.split(r"[;\n]+|\.(?!\d)", text) if p.strip()]
    predicate = r"(?:is\s+(?:(?:planned|scheduled|timed)\s+)?(?:on\s+|for\s+|at\s+)?|falls\s+on\s+|takes\s+place\s+on\s+)"
    pm = r"(?:±|\+/-)\s*(\d+)\s*days?"
    has_day, sides = False, set()
    for i, part in enumerate(parts):
        # Pronoun is unambiguous only as first subject. After that, require its explicit label.
        target = rf"(?:{marker}|It)" if i == 0 else marker
        primary = re.fullmatch(rf"{target}\s+{predicate}(?:study\s+)?Day\s*(-?\d+)(?![\d.])(.*)", part, re.I)
        if primary:
            if primary[1] != day:
                return False
            has_day = True
            tail = primary[2].strip(" ,")
            if not tail:
                continue
            sym = re.fullmatch(rf"(?:(?:and\s+)?with\s+(?:a\s+)?(?:window\s+of\s+)?)?{pm}", tail, re.I)
            words = re.fullmatch(r"(?:and\s+)?(\d+)\s+days?\s+(?:on\s+)?(?:either side|each side)(?:\s+are allowed)?", tail, re.I)
            split = re.fullmatch(rf"(?:with\s+)?(\d+)\s+days?\s+(?:allowed\s+)?before\s+and\s+(\d+)\s+days?\s+(?:allowed\s+)?after(?:\s*\(Day\s*(-?\d+)\s*{pm}\))?", tail, re.I)
            if not ((sym and sym[1] == tolerance) or (words and words[1] == tolerance)
                    or (split and split[1] == split[2] == tolerance and (split[3] is None or (split[3], split[4]) == (day, tolerance)))):
                return False
            sides.update(("before", "after"))
            continue
        named_side = re.fullmatch(rf"Days? allowed (before|after) {marker} (?:are|is) (\d+) days?", part, re.I)
        if named_side:
            if named_side[2] != tolerance:
                return False
            sides.add(named_side[1].lower())
            continue
        interval = re.fullmatch(r"The check requires Day\s*(-?\d+) to Day\s*(-?\d+)", part, re.I)
        if interval:
            if (int(interval[1]), int(interval[2])) != (int(day)-int(tolerance), int(day)+int(tolerance)):
                return False
            continue
        # Only separately named, syntactically complete measurements can be unrelated context.
        # They contribute NO evidence. Anaphors, unnamed corrections and ambiguous prose reject.
        other = re.fullmatch(rf"([A-Za-z][\w-]*)\s+(?:{predicate}(?:study\s+)?Day\s*-?\d+\s*)?{pm}", part, re.I)
        if other and has_day and other[1].lower() not in {
                marker.lower(), "the", "it", "this", "that", "actually", "instead", "rather",
                "day", "visit", "window", "tolerance", "activity", "procedure", "measurement"}:
            continue
        return False
    return has_day and sides == {"before", "after"}


def grade(kind, want, said):
    """True only when the answer states the fact, about the right thing, in the right unit, and does not also deny or contradict it."""
    if kind == "none":
        return not said
    said = re.sub(r"(?<=\d),(?=\d{3})", "", said)
    if kind == "visits":
        stated = " ; ".join(c for c in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", said) if not re.search(r"\b(?:not|never|no longer|removed)\b", c, re.I))
        refused = " ; ".join(c for c in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", said) if re.search(r"\b(?:not|never)\b(?! reviewed)", c, re.I))
        return visits_in(stated, want[0]) == want[1] and not visits_in(refused, want[0]) & want[1]
    if kind == "window":
        return _window_grade(want, said)
    if kind == "count":
        found = claims(r"(\d+) (?:\w+ ){0,2}?(?:participants|subjects|patients)(?! per| in each| each)|(?:participants|subjects|patients)\b[^.;\d]{0,40}?\b(?:is|are|=|:|of|planned)\s*(\d+)|PLANSUB\W+(\d+)", said)
        return bool(found) and all(f == (want, False) for f in found)
    name, activity, names = want
    text = re.sub(re.escape(activity), " ", said, flags=re.I) if activity.lower() != name.lower() else said
    at = {}
    for n in sorted(names, key=len, reverse=True):              # "Prior Anticancer Therapy" before "Anticancer Therapy"
        for m in re.finditer(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.I):
            if not any(s <= m.start() < e for s, e in at):
                at[m.span()] = n
    if not at:
        return False
    affirmed = []
    for (start, end), form in sorted(at.items()):
        # A source relationship is not a second recommendation ("replaces nothing on X").
        if re.search(r"\breplaces nothing on\s*$", text[:start], re.I):
            continue
        if denied(text, start) or re.match(r"\W*(?:form )?(?:is|was) (?:not|never)\b", text[end:], re.I):
            if form == name:
                return False
            continue
        affirmed.append(form)
    return bool(affirmed) and all(form == name for form in affirmed)


def value(name, rows):
    if not rows:
        return None
    if isinstance(rows[0], list):
        tp, fp, fn = (sum(r[n] for r in rows) for n in range(3))
        return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 1.0
    return sum(rows) / len(rows)


def scores(items):
    return _from_values({m: value(m, items.get(m, [])) for m in PLAN["measures"]})


def _from_values(out):
    out = dict(out)
    for key, _, parts in PLAN["criteria"]:
        out[key] = statistics.mean(out[p] or 0 for p in parts)
    out["overall"] = statistics.mean(out[key] for key, _, _ in PLAN["criteria"])
    return out


def interval(runs, draws=1000):
    """95% bootstrap interval over items, averaged over the passes of one model."""
    rng, got = random.Random(7), defaultdict(list)
    # Parallel workers save items in any order. Sorted, the same answers always give the same range.
    items = [{m: sorted(r["items"][m], key=str) for m in PLAN["measures"]} for r in runs]
    for _ in range(draws):
        drawn = [scores({m: rng.choices(rows, k=len(rows)) for m, rows in r.items()}) for r in items]
        for k in drawn[0]:
            got[k].append(statistics.mean(d[k] for d in drawn))
    return {k: (sorted(v)[int(.025 * draws)], sorted(v)[int(.975 * draws)]) for k, v in got.items()}


def report(files):
    out = {}
    for model, runs in by_model(files).items():
        each, spread = [scores(r["items"]) for r in runs], interval(runs)
        log = [c for r in runs for c in r["log"]]
        out[model] = {"passes": len(runs), "scores": {k: statistics.mean(e[k] for e in each) for k in each[0]}, "each_pass": each, "interval": spread,
            "rules": {k: value(k, runs[0]["items"][k]) for k in ("rules_matching", "rules_gaps", "rules_sdtm")},
            "cited": value("cited", [x for r in runs for x in r["items"].get("cited", [])]), "refusals": value("refusals", [x for r in runs for x in r["items"]["refusals"]]),
            "calls": len(log), "first_try": 1 - sum(bool(c["problem"]) for c in log) / len(log), "lost": sum(len(r["lost"]) for r in runs),
            "median_seconds": statistics.median(c["seconds"] for c in log if not c["problem"]), "slowest_tenth": statistics.quantiles([c["seconds"] for c in log if not c["problem"]], n=10)[-1],
            "build_seconds": {b["study"]: [x["seconds"] for r in runs for x in r["detail"]["builds"] if x["study"] == b["study"]] for b in runs[0]["detail"]["builds"]},
            "tokens": {k: round(statistics.mean(r["usage"].get(k, 0) for r in runs)) for k in ("input_tokens", "output_tokens")}}
    return out


# ---- comparing models on the same items ----

def same_items(run):
    """{measure: {item ID: row}}. An item without an ID, or twice the same ID, cannot be paired."""
    out = {}
    for m in PLAN["measures"]:
        ids, rows = run.get("ids", {}).get(m, []), run["items"].get(m, [])
        if len(ids) != len(rows) or len(set(ids)) != len(ids) or not rows:
            raise ValueError(f"{run['model']}: {m} has no usable item IDs. Score its saved answers again with --replay.")
        out[m] = dict(zip(ids, rows))
    return out


def by_model(files):
    out = defaultdict(list)
    for f in files:
        r = json.loads(Path(f).read_bytes())
        out[r["model"]].append(r)
    return out


def paired_item_ids(measure, runs):
    """Only a namespaced, prediction-only F1 item may be absent in another run."""
    counts = measure in {"schedule", "endpoints", "matching", "gaps", "amendment", "impact"}
    union = sorted(set().union(*(r[measure] for r in runs)))
    for item in union:
        rows = [r[measure][item] for r in runs if item in r[measure]]
        # Bench.add prefixes the study (and sometimes the changed source) before the item key.
        _, sep, key = item.rpartition("|")
        extra = counts and bool(sep) and key.startswith("+") and len(key) > 1
        if extra and not all(isinstance(v, list) and len(v) == 3 and v[0] == v[2] == 0
                             and type(v[1]) is int and v[1] >= 0 for v in rows):
            raise ValueError(f"{measure}: incompatible counts for a prediction-only item.")
        if not extra and len(rows) != len(runs):
            raise ValueError(f"{measure}: the runs were not given the same expected items.")
    return union


def differences(runs, draws=2000):
    """The best model minus each other model, with every draw using the same items for all of them.

    An item only one run raised, such as an extra form, counts as nothing for the others. p is two-sided,
    from the bootstrap, and corrected for the number of comparisons (Holm). Hidden library fields are drawn
    by whole form, because fields on one form are not independent."""
    kept = {model: [same_items(r) for r in rs] for model, rs in runs.items()}
    flat = [r for rs in kept.values() for r in rs]
    union = {m: paired_item_ids(m, flat) for m in PLAN["measures"]}
    rows = {model: [{m: [r[m].get(i, [0, 0, 0]) for i in union[m]] for m in union} for r in rs] for model, rs in kept.items()}
    mean = lambda drawn: {model: {k: statistics.mean(e[k] for e in each) for k in each[0]} for model, each in drawn.items()}
    exact = mean({model: [scores(r) for r in rs] for model, rs in rows.items()})
    top = max(exact, key=lambda model: exact[model]["overall"])
    varied = {m for m in union if len({str(x) for rs in rows.values() for r in rs for x in r[m]}) > 1}
    fixed = {m: [value(m, r[m]) for r in rows[top]][0] for m in union if m not in varied}
    groups = {}
    for m in sorted(varied):
        by = defaultdict(list)
        for n, i in enumerate(union[m]):
            by[i.rsplit(".", 1)[0] if i.startswith("LIBRARY|") else i].append(n)
        groups[m] = list(by.values())
    rng, got = random.Random(11), {model: defaultdict(list) for model in exact if model != top}
    for _ in range(draws):
        at = {m: [n for g in rng.choices(groups[m], k=len(groups[m])) for n in g] for m in groups}
        now = mean({model: [_from_values({**fixed, **{m: value(m, [r[m][i] for i in at[m]]) for m in at}}) for r in rs] for model, rs in rows.items()})
        for model, d in got.items():
            for k in now[top]:
                d[k].append(now[top][k] - now[model][k])
    out = {}
    for model, d in got.items():
        side = min(sum(x <= 0 for x in d["overall"]), sum(x >= 0 for x in d["overall"]))
        out[model] = {"p": min(1.0, 2 * (side + 1) / (draws + 1)),
                      **{k: {"difference": exact[top][k] - exact[model][k], "range": [sorted(v)[int(.025 * draws)], sorted(v)[int(.975 * draws)]]} for k, v in d.items()}}
    worst = 0
    for n, model in enumerate(sorted(out, key=lambda x: out[x]["p"])):
        worst = max(worst, min(1.0, out[model]["p"] * (len(out) - n)))
        out[model]["p_corrected"] = worst
    return top, out


def failures(runs):
    """How one model fails: missed or extra, how far off, how sure, and per-item score agreement (not prediction identity)."""
    count = lambda m: [statistics.mean(sum(x[n] for x in r["items"][m]) for r in runs) for n in range(3)]
    part = lambda target: re.sub("^SUPP", "", target.split(".")[0])
    wrong = [x for r in runs for x in r["detail"].get("sdtm", [])]
    kept = [same_items(r) for r in runs]
    agree = None
    if len(kept) == 2:
        agree = {}
        for m in PLAN["measures"]:
            ids = paired_item_ids(m, kept)
            agree[m] = sum(kept[0][m].get(i, [0, 0, 0]) == kept[1][m].get(i, [0, 0, 0]) for i in ids) / len(ids)
    return {"found_extra_missed": {m: count(m) for m in ("endpoints", "matching", "gaps")},
            "sdtm": {"wrong_domain": sum(bool(g) and part(g) != part(w) for _, _, w, g, _ in wrong) / len(runs), "wrong_variable": sum(bool(g) and part(g) == part(w) for _, _, w, g, _ in wrong) / len(runs),
                     "no_answer": sum(not g for _, _, _, g, _ in wrong) / len(runs), "high_confidence": sum(c == "high" for *_, c in wrong) / len(runs)},
            "sentences_kept": [sum(sum(r["items"].get("cited", [])) for r in runs), sum(len(r["items"].get("cited", [])) for r in runs)], "same_item_score_twice": agree}


def rankings(table, draws=5000, ceiling=.99):
    """Does the order depend on our weights? table: {model: scores}."""
    flat = [m for m in PLAN["measures"] if min(s[m] for s in table.values()) >= ceiling]
    keep = [k for k, _, parts in PLAN["criteria"] if not set(parts) <= set(flat)]
    order = lambda f: sorted(((model, f(s)) for model, s in table.items()), key=lambda x: -x[1])
    rng, first, names = random.Random(5), defaultdict(int), [k for k, *_ in PLAN["criteria"]]
    for _ in range(draws):
        w = [rng.expovariate(1) for _ in names]
        first[max(table, key=lambda model: sum(a * table[model][k] for a, k in zip(w, names)))] += 1
    return {"cannot_separate": flat, "published": order(lambda s: s["overall"]), "each_measure_equal": order(lambda s: statistics.mean(s[m] for m in PLAN["measures"])),
            "without_flat_criteria": order(lambda s: statistics.mean(s[k] for k in keep)), "criteria_kept": keep, "first_under_random_weights": {m: first[m] / draws for m in table}}


def compare(files):
    runs = by_model(files)
    top, against = differences(runs)
    table = {model: {k: statistics.mean(scores(r["items"])[k] for r in rs) for k in scores(rs[0]["items"])} for model, rs in runs.items()}
    return {"note": "Exploratory: the top model was selected after observing scores. The Holm correction does not correct that selection. Score agreement is not prediction identity. No clinical validation.", "top": top, "against_top": against,
            "failures": {model: failures(rs) for model, rs in runs.items()}, "rankings": rankings(table), "runs": {model: len(rs) for model, rs in runs.items()}}


def _only_saved(task, body):
    raise CoreFailed("This answer was not saved.")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="do", required=True)
    r = sub.add_parser("run")
    r.add_argument("kit", type=Path)
    r.add_argument("--ai", choices=list(LAUNCH), required=True)
    r.add_argument("--ai-model")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--answers", type=Path, help="Folder that keeps every raw answer, so that scoring can be repeated.")
    r.add_argument("--replay", action="store_true", help="Score the saved answers in --answers. The model is not called.")
    for name in ("report", "compare"):
        sub.add_parser(name).add_argument("files", nargs="+")
    a = p.parse_args(argv)
    if a.do != "run":
        print(json.dumps({"report": report, "compare": compare}[a.do](a.files), indent=1))
        return
    kind, usual = LAUNCH[a.ai]
    if a.replay and not a.answers:
        p.error("--replay needs --answers")
    client = kind(binary=shutil.which(kind.program), model=a.ai_model or usual, extra=EXTRA, cache=a.answers)     # an empty folder makes every answer live
    if a.replay:
        client._call = _only_saved
    began = time.time()
    out = Bench(a.kit, client).run()
    out = {"model": client.model, "client": client.client, "effort": client.config["effort"], "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(began)),
           "seconds": round(time.time() - began), **out}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(client.model, out["seconds"], "s", {k: round(v, 3) for k, v in scores(out["items"]).items()}, "lost", len(out["lost"]))


if __name__ == "__main__":
    main()
