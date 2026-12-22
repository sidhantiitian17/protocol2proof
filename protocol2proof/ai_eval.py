"""How accurate is the AI core? Hide known answers, ask, compare. Not clinical validation.

fields: library fields whose SDTM target is known. The target, field identifier and form's own rows are withheld.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import shutil

from .ai_core import Codex, examples, library_targets
from .service import StudyCatalog
from .study_drafts import DraftDesk


def masked_fields(desk, client, count, seed):
    tables = desk._bound()[2]
    rows, forms = tables["fields"][1], {f["FormOID"]: f for f in tables["forms"][1]}
    lists = {}
    for r in tables["codelists"][1]:
        lists.setdefault(r["CodelistID"], []).append(r.get("Decode") or r["CodedValue"])
    by_form = {}
    for r in rows:
        if r.get("SDTM Target Domain") and r.get("SDTM Target Variable"):
            by_form.setdefault(r["FormOID"], []).append(r)
    order = sorted(by_form)
    random.Random(seed).shuffle(order)
    picked, total = [], 0
    for oid in order:
        if total >= count:
            break
        picked.append(oid)
        total += len(by_form[oid])
    targets = library_targets(tables)

    def work(group):
        truth, sent = {}, []
        for n, oid in enumerate(group, 1):
            form, fields = forms[oid], []
            for m, r in enumerate(by_form[oid], 1):
                truth[f"F{n}.{m}"] = r
                fields.append({"id": f"F{n}.{m}", "question": r["Question Text"], "type": r["Data Type"], "choices": lists.get(r.get("Codelist/Unit"), [])[:20]})
            domain = form["Primary SDTM Domain"]
            sent.append({"id": f"F{n}", "name": form["FormName"], "domain": domain, "activity": form["FormName"], "visits": 0, "evidence": [form["Description"]],
                         "examples": examples(rows, domain, [f["question"] for f in fields], skip={oid}), "fields": fields})
        got = client.ask("map_fields", "LIBRARY", {"library_targets": targets, "forms": sent})
        answers = {f["id"]: f for form in got["forms"] for f in form["fields"]}
        return [(r, answers.get(i)) for i, r in truth.items()]
    size = client.config["forms_per_call"]
    with ThreadPoolExecutor(client.config["parallel_calls"]) as pool:
        pairs = [p for part in pool.map(work, [picked[i:i + size] for i in range(0, len(picked), size)]) for p in part]
    def nearest(r):
        """No model: copy the target of the most similar field on another form."""
        got = examples(rows, forms[r["FormOID"]]["Primary SDTM Domain"], [r["Question Text"]], skip={r["FormOID"]}, limit=1)
        return bool(got) and got[0]["target"] == f"{r['SDTM Target Domain']}.{r['SDTM Target Variable']}"
    hit = lambda r, a: bool(a) and (a["domain"], a["variable"]) == (r["SDTM Target Domain"], r["SDTM Target Variable"])
    level = {}
    for r, a in pairs:
        if a:
            got = level.setdefault(a["confidence"], [0, 0])
            got[0] += hit(r, a)
            got[1] += 1
    known = [(r, a) for r, a in pairs if r.get("CDASH Variable")]
    return {"forms": len(picked), "fields": len(pairs), "seed": seed,
            "domain_correct": sum(bool(a) and a["domain"] == r["SDTM Target Domain"] for r, a in pairs),
            "domain_and_variable_correct": sum(hit(r, a) for r, a in pairs), "without_a_model_correct": sum(nearest(r) for r, _ in pairs), "by_confidence": level,
            "cdash_known": len(known), "cdash_correct": sum(bool(a) and a["cdash"] == r["CDASH Variable"] for r, a in known),
            "misses": [{"form": r["FormOID"], "question": r["Question Text"][:90], "library": f"{r['SDTM Target Domain']}.{r['SDTM Target Variable']}",
                        "model": f"{a['domain']}.{a['variable']}" if a else None, "confidence": a and a["confidence"]} for r, a in pairs if not hit(r, a)]}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kit", type=Path)
    p.add_argument("--fields", type=int, default=120)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--cache", type=Path)
    a = p.parse_args(argv)
    client = Codex(binary=shutil.which("codex") or "codex", cache=a.cache)
    out = masked_fields(DraftDesk(StudyCatalog(a.kit)), client, a.fields, a.seed)
    print(json.dumps({"model": client.model, **out, "usage": dict(client.usage)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
