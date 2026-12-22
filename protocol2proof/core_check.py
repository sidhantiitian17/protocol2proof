"""Run the published CDISC CORE engine on a trial design download and sort what it says.

The engine is not a dependency. Clone https://github.com/cdisc-org/cdisc-rules-engine, install it in its own
Python 3.12 environment, and pass both paths. Example:

    python -m protocol2proof.core_check trial-design.zip --engine ~/cdisc-rules-engine --python ~/core/bin/python
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

# Rules that need more than five trial design datasets. They say nothing about the draft.
SCOPE = {"CORE-000510": "expects split dataset names", "CORE-000581": "needs subject data (DM)", "CORE-000739": "needs subject data (EX)",
         "CORE-002056": "expects every trial design domain", "CORE-002084": "needs Define-XML"}
EXPECTED = {f"{d}.json" for d in ("ta", "te", "tv", "ti", "ts")}


def _long_text_only(rule, report):
    """True when a rule objects only to TSVAL1 or TSVAL2, the usual columns for summary text over 200 characters."""
    details = [d for d in report.get("Issue_Details", []) if d["core_id"] == rule]
    names = [re.findall(r"[A-Z][A-Z0-9]*", str(d.get("values"))) for d in details]
    if rule in ("CORE-000550", "CORE-001082"):
        return bool(names) and all(n and re.fullmatch(r"TSVAL[1-9]", n[0]) for n in names)
    if rule == "CORE-000852":                                    # order found, then order expected
        return bool(names) and all(all(re.fullmatch(r"TSVAL[1-9]", w) for w, c in Counter(n).items() if c == 1) for n in names)
    return False


def summarise(report):
    """Split rules into passed, findings, out of scope, not run and could not run."""
    rules = report["Rules_Report"]
    counts = Counter(r["status"] for r in rules)
    unknown = sorted(set(counts) - {"SUCCESS", "SKIPPED", "EXECUTION ERROR", "ISSUE REPORTED"})
    findings, scope, long_text = [], [], []
    for r in rules:
        if r["status"] == "ISSUE REPORTED":
            issues = [i for i in report["Issue_Summary"] if i["core_id"] == r["core_id"]]
            row = {"rule": r["core_id"], "message": r["message"], "datasets": sorted({i["dataset"] for i in issues})}
            if r["core_id"] in SCOPE:
                scope.append({**row, "why": SCOPE[r["core_id"]]})
            elif _long_text_only(r["core_id"], report):
                long_text.append(row)
            else:
                row["examples"] = [f"{d['variables']}: {d['values']}"[:300] for d in report.get("Issue_Details", []) if d["core_id"] == r["core_id"]][:3]
                findings.append(row)
    return {"passed": counts["SUCCESS"], "findings": findings, "about_long_text_columns_only": long_text, "out_of_scope": scope, "not_applicable": counts["SKIPPED"],
            "could_not_run": sorted(r["core_id"] for r in rules if r["status"] == "EXECUTION ERROR"), "unrecognised_status": unknown}


def run(archive, engine, python, terminology, version="3-4"):
    engine = Path(engine).resolve()
    if not (engine / "core.py").is_file():
        raise SystemExit(f"No core.py in {engine}")
    with TemporaryDirectory() as tmp:
        data = Path(tmp) / "data"
        data.mkdir()
        with ZipFile(archive) as z:
            for name in z.namelist():
                if name not in EXPECTED:
                    raise SystemExit(f"Unexpected file in the download: {name}")
                (data / name).write_bytes(z.read(name))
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
    got = run(a.archive, a.engine, a.python, a.terminology, a.version)
    print(json.dumps(got, indent=2, ensure_ascii=False))
    return 1 if got["findings"] or got["unrecognised_status"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
