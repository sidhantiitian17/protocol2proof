"""Publish only the synthetic runner's numeric observations. Not a conformance decision."""
import json
import re
from pathlib import Path

DOMAINS = {"TA", "TE", "TV", "TI", "TS"}
CASES = {"baseline": "PASSED", "mutation": "FINDING"}
COUNTERS = ("passed", "findings", "issue_records", "scope_skips", "prerequisite_skips",
            "unclassified_skips", "execution_errors", "unhandled", "missing")
REASONS = {"fixture_prepare_failed", "engine_process_failed", "engine_status_missing",
           "engine_status_invalid", "report_missing", "report_invalid", "report_size_exceeded",
           "fixture_evidence_invalid"}
MAX_ROWS = 4000
def _count(n):
    return type(n) is int and 0 <= n <= 10**9

def _case(r):
    case = r["case"]
    if r.get("status") != "REPORT_OBSERVED":
        return dict(case=case, status="INCOMPLETE", reason=r.get("reason") if r.get("reason") in REASONS else "no_verified_report",
                    summary=None)
    s = r.get("summary")
    if not isinstance(s, dict) or not isinstance(s.get("domains"), dict) or set(s["domains"]) != DOMAINS:
        raise ValueError
    totals = {k:s.get(k) for k in ("expected_rule_count", "unique_provided_rules", "unique_applied_rules")}
    if any(not _count(v) for k,v in totals.items() if k != "expected_rule_count" or v is not None):
        raise ValueError
    by_domain = {}
    for d, values in sorted(s["domains"].items()):
        if not isinstance(values, dict) or not {"passed","findings","execution_errors"} <= values.keys():
            raise ValueError
        by_domain[d] = {k:values[k] for k in COUNTERS if k in values}
        if not all(map(_count, by_domain[d].values())): raise ValueError
    raw, source = r.get("raw_sha256"), r.get("input_sha256")
    if not all(isinstance(x,str) and re.fullmatch("[a-f0-9]{64}", x) for x in (raw,source)): raise ValueError
    state=s.get("verdict"); coverage=s.get("coverage")
    if state not in {"PASS","FAIL","INCOMPLETE"} or coverage not in {"INCOMPLETE","OBSERVED_ONLY","PINNED_RULE_SET_OBSERVED"}: raise ValueError
    return dict(case=case,status="REPORT_OBSERVED",target=r.get("target") if r.get("target") in {"PASSED","FINDING"} else "NOT_ESTABLISHED",
                raw_sha256=raw,input_sha256=source,summary={**totals,"domains":by_domain,"verdict":state,"coverage":coverage},
                report_consistent=s.get("report_errors")=={})

def present(stream, process_exit, output):
    cases, controls, valid = {}, [], True
    for n,line in enumerate(stream):
        if n >= MAX_ROWS or len(line)>262144:
            valid=False;break
        try:
            row = json.loads(line)
            if not isinstance(row, dict):continue
            if row.get("case") in CASES and "status" in row:
                key=row["case"]; valid &= key not in cases; cases[key]=_case(row)
            if "mutation_control" in row:
                controls.append(row["mutation_control"]=="PREDECLARED_TA_RULE_DETECTED" and row.get("not_clinical_validation") is True)
        except json.JSONDecodeError:continue  # ignore non-JSON process log, never echo
        except (TypeError, ValueError, RecursionError):valid=False
    for key in CASES:
        print(json.dumps(cases.get(key, {"case":key,"status":"INCOMPLETE","summary":None,"reason":"no_verified_report"}),sort_keys=True),file=output)
    ok = (process_exit==0 and valid and controls==[True] and set(cases)==set(CASES)
          and all(r.get("report_consistent") and r.get("target")==CASES[k] and r["summary"]["expected_rule_count"]==562
                  and r["summary"]["unique_provided_rules"]==562 and r["summary"]["unique_applied_rules"]>0 for k,r in cases.items()))
    print(json.dumps({"mutation_control":"PREDECLARED_TA_RULE_DETECTED" if ok else "INCONCLUSIVE","not_clinical_validation":True}),file=output)
    return 0 if ok else 3

if __name__=="__main__":
    import sys
    path=Path(sys.argv[1]); rc=int(sys.argv[2])
    if not path.is_file() or path.stat().st_size>4<<20:
        raise SystemExit(present((),3,sys.stdout))
    with path.open(encoding="utf8",errors="replace") as f:
        raise SystemExit(present(f,rc,sys.stdout))
