"""Legacy Dataset-JSON adapter for a compatible CDISC Pandas engine. Not the CORE SQL SDTMIG route.

The engine is not a dependency. Clone https://github.com/cdisc-org/cdisc-rules-engine, install it in its own
Python 3.12 environment, and pass both paths. Example:

    python -m protocol2proof.core_check trial-design.zip --engine ~/cdisc-rules-engine --python ~/core/bin/python
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

# Rules that need more than five trial design datasets. They say nothing about the draft.
SCOPE = {"CORE-000510": "expects split dataset names", "CORE-000581": "needs subject data (DM)", "CORE-000739": "needs subject data (EX)",
         "CORE-002056": "expects every trial design domain", "CORE-002084": "needs Define-XML"}
EXPECTED = {f"{d}.json" for d in ("ta", "te", "tv", "ti", "ts")}


def validate_members(names):
    if len(names) != len(EXPECTED) or set(names) != EXPECTED:
        raise ValueError("Exactly five nonduplicate TA, TE, TV, TI and TS Dataset-JSON files are required")


def summarise(report):
    """Report engine observations; never downgrade a reported finding by rule name."""
    statuses = {"SUCCESS", "SKIPPED", "EXECUTION ERROR", "ISSUE REPORTED"}
    errors, findings, scope = [], [], []
    if not isinstance(report, dict):
        report = {}
    rules = report.get("Rules_Report")
    if not isinstance(rules, list) or not rules:
        errors.append("No rule execution evidence")
        rules = []
    sections = {}
    for name in ("Issue_Summary", "Issue_Details"):
        rows = report.get(name, [])
        if not isinstance(rows, list):
            errors.append("Malformed " + name)
            rows = []
        sections[name] = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("core_id"), str) or not row["core_id"].strip():
                errors.append("Malformed " + name + " row")
            else:
                sections[name].append(row)
    counts, seen = Counter(), Counter()
    could_not_run, issued = [], set()
    for r in rules:
        if (not isinstance(r, dict) or not isinstance(r.get("core_id"), str) or not r["core_id"].strip()
                or not isinstance(r.get("status"), str) or not r["status"].strip()):
            errors.append("Malformed rule row")
            continue
        rule, status = r["core_id"], r["status"]
        seen[rule] += 1
        counts[status] += 1
        if status == "EXECUTION ERROR":
            could_not_run.append(rule)
        elif status == "ISSUE REPORTED":
            issued.add(rule)
            row = _finding(rule, r.get("message"), sections)
            findings.append(row)
            if rule in SCOPE:
                scope.append({**row, "why": SCOPE[rule], "effect": "context only; retained as a finding"})
    for rule in sorted(set(d["core_id"] for rows in sections.values() for d in rows)-issued):
        errors.append("Finding without matching rule status: " + rule)
        findings.append(_finding(rule, "Issue metadata without matching reported issue", sections))
    duplicated = sorted(rule for rule,n in seen.items() if n>1)
    unknown = sorted(set(counts)-statuses)
    incomplete = bool(errors or duplicated or unknown or could_not_run or counts["SKIPPED"] or not (counts["SUCCESS"] or counts["ISSUE REPORTED"]))
    verdict = "FAIL" if findings else "INCOMPLETE" if incomplete else "PASS"
    return {"verdict": verdict, "coverage": "INCOMPLETE" if incomplete else "OBSERVED",
            "scope": "Reported rule outcomes for five trial-design domains only; not a conformance certificate.",
            "passed": counts["SUCCESS"], "findings": findings, "about_long_text_columns_only": [],
            "out_of_scope": scope, "not_applicable": counts["SKIPPED"], "could_not_run": sorted(could_not_run),
            "unrecognised_status": unknown, "duplicate_rules": duplicated, "report_errors": errors}


def _finding(rule, message, sections):
    return {"rule": rule, "message": str(message or "Engine issue reported"),
            "datasets": sorted({i["dataset"] for i in sections["Issue_Summary"]
                                if i["core_id"]==rule and isinstance(i.get("dataset"),str)}),
            "examples": [f"{d.get('variables')}: {d.get('values')}"[:300]
                         for d in sections["Issue_Details"] if d["core_id"]==rule][:3]}

def run(archive, engine, python, terminology, version="3-4"):
    engine = Path(engine).resolve()
    if not (engine / "core.py").is_file():
        raise SystemExit(f"No core.py in {engine}")
    with TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        data.mkdir()
        with ZipFile(archive) as z:
            validate_members(z.namelist())
            for member in z.infolist():
                if member.flag_bits & 1 or member.file_size > 16*1024*1024:
                    raise ValueError("Unsupported or oversized Dataset-JSON member")
                raw = z.read(member)
                dataset = json.loads(raw)
                domain = member.filename.split(".")[0].upper()
                if (not isinstance(dataset, dict) or dataset.get("name") != domain
                        or not isinstance(dataset.get("rows"), list) or not dataset["rows"]
                        or type(dataset.get("records")) is not int or dataset["records"] != len(dataset["rows"])):
                    raise ValueError(f"Missing or inconsistent {domain} data")
                (data / member.filename).write_bytes(raw)
        out = Path(tmp) / "report"
        done = subprocess.run([str(python), "core.py", "validate", "-s", "sdtmig", "-v", version, "-d", str(data), "-ft", "json", "-ct", terminology,
                               "-o", str(out), "-of", "JSON", "-p", "disabled"], cwd=engine, capture_output=True, text=True)
        report = out.with_suffix(".json")
        if done.returncode or not report.is_file():
            raise SystemExit("The engine did not finish:\n" + (done.stderr or done.stdout)[-2000:])
        return summarise(json.loads(report.read_text(encoding="utf-8")))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("archive")
    p.add_argument("--engine", required=True, help="folder with a cdisc-rules-engine checkout")
    p.add_argument("--python", default=sys.executable, help="Python that has the engine installed")
    p.add_argument("--terminology", default="sdtmct-2025-09-26")
    p.add_argument("--version", default="3-4", help="SDTMIG version")
    a = p.parse_args(argv)
    try:
        got = run(a.archive, a.engine, a.python, a.terminology, a.version)
    except (OSError, ValueError, BadZipFile, SystemExit) as error:
        got = summarise({})
        got["report_errors"].append(str(error))
    print(json.dumps(got, indent=2, ensure_ascii=False))
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[got["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
