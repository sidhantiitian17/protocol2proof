"""Run CDISC CORE on a study's trial design datasets, apart from the synthetic control. Local use only.

    python -m protocol2proof.core_study trial-design.zip --engine ~/cdisc-rules-engine --python ~/core/bin/python

The input is the app's trial design download. The engine (Verisian CORE v1.0.0) reads XPORT v5, which holds plain ASCII
and 200 characters, so the few other characters are written out and longer text is cut. Both are listed in the result.
A finding is never removed or downgraded; each one says what kind of input would settle it.
"""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .core_check import validate_members
from .core_sql_report import CT as TERMINOLOGY, summarise_pinned
from .xpt_bridge import convert_archive

PLAIN = {"–": "-", "−": "-", "—": "-", "±": "+/-", "≥": ">=", "≤": "<=", "×": "x", "µ": "u", "μ": "u", "°": " deg ", "’": "'", "“": '"', "”": '"', "²": "2", "ö": "o", "ü": "u", "ä": "a", "é": "e", "\u00a0": " "}
OWN = "a change to the trial design"
# What each rule needs that a five-domain trial design does not have. "Trial design" findings are the draft's own to fix.
NEEDS = {"CORE-000172": "subject data (DM)", "CORE-000581": "subject data (DM)", "CORE-000739": "subject data (EX)", "CORE-002084": "a Define-XML file",
         "CORE-002056": "TD and TM, which apply only to some studies",
         "CORE-000737": "trial summary values the draft leaves out", "CORE-002085": "a study start date, known once the study runs"}
SPLIT = {"CORE-000550", "CORE-000852", "CORE-001082"}     # all three name TSVAL1, where SDTM puts summary text past 200 characters


def prepare(raw):
    """The same archive in characters XPORT can hold, with everything that had to change."""
    changed, cut, out, tables, widened = Counter(), [], BytesIO(), {}, []
    with ZipFile(BytesIO(raw)) as source, ZipFile(out, "w", ZIP_DEFLATED) as target:
        validate_members(source.namelist())
        for name in source.namelist():
            data = json.loads(source.read(name))
            names = [c["name"] for c in data["columns"]]
            for row in data["rows"]:
                for n, value in enumerate(row):
                    if not isinstance(value, str):
                        continue
                    changed.update(c for c in value if c in PLAIN)
                    text = " ".join("".join(PLAIN.get(c, c) for c in value).split())
                    if len(text) > 200:
                        cut.append({"dataset": data["name"], "variable": names[n], "characters": len(text)})
                        text = text[:200].strip()
                    row[n] = text
            tables[name] = data
        longest = Counter()
        for data in tables.values():
            for n, column in enumerate(data["columns"]):
                if column["dataType"] == "string":
                    longest[column["name"]] = max([1, longest[column["name"]], *(len(r[n]) for r in data["rows"])])
        for name, data in tables.items():
            for column in data["columns"]:
                if column["dataType"] == "string":
                    column["length"] = longest[column["name"]]
            # In rows of 80 bytes or fewer, readers take blanks for file padding and drop the last row. A wider last column prevents it.
            width = sum(c.get("length", 8) for c in data["columns"])
            last = [c for c in data["columns"] if c["dataType"] == "string"][-1]
            if width <= 80:
                widened.append(data["name"])
                last["length"] += 88 - width
            target.writestr(name, json.dumps(data))
    return out.getvalue(), {"characters_written_out": dict(changed), "text_over_200_characters": cut, "datasets_widened": widened}


def explain(report, summary, widened=()):
    """One line per rule with a finding: where, what it says, and what would settle it."""
    def needs(rule, domains):
        found = [e for r in rules if isinstance(r,dict) and r.get("id") == rule and isinstance(r.get("results"),list) for x in r["results"] if isinstance(x,dict) and isinstance(x.get("errors"),list) for e in x["errors"]]
        if rule in SPLIT and "TSVAL1" in json.dumps(found) and all(d == "TS" for d in domains):
            return "a decision on TSVAL1, which SDTM uses for summary text past 200 characters"
        if rule == "CORE-002061" and set(domains) <= set(widened):
            return "nothing in the study: this run widened the column to keep the last row readable"
        return NEEDS.get(rule, OWN)

    rules = report.get("results_data") if isinstance(report, dict) else None
    text = {r["id"]: r.get("message") for r in rules if isinstance(r,dict) and isinstance(r.get("id"),str)} if isinstance(rules,list) else {}
    by_rule = {}
    for f in summary["findings"]:
        row = by_rule.setdefault(f["rule"], {"rule": f["rule"], "message": text.get(f["rule"]), "datasets": [], "records": 0,
                                             "needs": None})
        row["datasets"].append(f["domain"])
        row["records"] += f["issue_records"]
    for row in by_rule.values():
        row["needs"] = needs(row["rule"], row["datasets"])
    return sorted(by_rule.values(), key=lambda r: r["rule"] or "")


def engine_command(engine, python, data, out):
    command = [str(python), "core.py", "validate", "-mem", "-s", "sdtmig", "-v", "3-4", "-ct", TERMINOLOGY, "-ft", "xpt", "-rr", "-of", "JSON", "-d", str(data), "-o", str(out)]
    if shutil.which("bwrap"):                      # the engine is third-party code: no network, nothing writable but its folder
        command = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--bind", str(out.parent), str(out.parent), "--unshare-net", "--die-with-parent", *command]
    return command


def run(raw, engine, python, timeout=300):
    converted, changes = prepare(raw)
    files, receipt = convert_archive(converted)
    with TemporaryDirectory(prefix="p2p-core-") as name:
        folder = Path(name)
        (folder / "xpt").mkdir()
        (folder / "tmp").mkdir(mode=0o700)
        for file, data in files.items():
            (folder / "xpt" / file).write_bytes(data)
        done = subprocess.run(engine_command(engine, python, folder / "xpt", folder / "core"), cwd=engine, capture_output=True, timeout=timeout,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(folder / "tmp"), "TMPDIR": str(folder / "tmp"), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"})
        report = folder / "core.json"
        if done.returncode or not report.is_file():
            raise RuntimeError("CORE did not finish: " + done.stderr.decode("utf-8", "replace")[-800:])
        report = json.loads(report.read_bytes())
    summary = summarise_pinned(report, {Path(d["source_filename"]).stem.upper(): d["rows"] for d in receipt["datasets"]})
    rows = explain(report, summary, changes["datasets_widened"])
    return {"verdict": summary["verdict"], "coverage": summary["coverage"], "report_errors": summary["report_errors"], "rules_in_report": summary["unique_provided_rules"],
            "expected_rule_count": summary["expected_rule_count"], "missing_expected_rules": summary["missing_expected_rules"],
            "unexpected_rules": summary["unexpected_rules"], "rules_applied": summary["unique_applied_rules"], "domains": summary["domains"], "findings": rows,
            "conversion": changes,
            "scope": "Five trial design datasets only. Not full study conformance: there is no subject data and no Define-XML."}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("archive", type=Path)
    p.add_argument("--engine", type=Path, required=True)
    p.add_argument("--python", default=sys.executable)
    a = p.parse_args(argv)
    got = run(a.archive.read_bytes(), a.engine.resolve(), a.python)
    print(json.dumps(got, indent=2, ensure_ascii=False))
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[got["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
