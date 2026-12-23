"""Fixed target discrimination, separate from absolute engine verdict and remaining coverage."""
from hashlib import sha256

ROSTER_SHA = "bc478f1f7873f4e219492a7f09c656a2769a361ca599db27cdbb1b33b9ccd241"
RULE = "CORE-000173"


def pinned_roster(raw):
    rules = raw.get("results_data") if isinstance(raw,dict) else None
    if not isinstance(rules,list):
        return None
    ids = [r["id"] for r in rules if isinstance(r,dict) and isinstance(r.get("id"),str)]
    roster = len(ids)==len(rules)==562 and sha256(("\n".join(sorted(ids))+"\n").encode()).hexdigest()==ROSTER_SHA
    return set(ids) if roster else None


def target(raw):
    if not pinned_roster(raw):
        return "NOT_ESTABLISHED"
    rules=raw["results_data"]
    hits = [i for r in rules if isinstance(r,dict) and r.get("id")==RULE
            if isinstance(r.get("results"),list) for i in r["results"] if isinstance(i,dict) and isinstance(i.get("dataset"),str) and i["dataset"].upper() in ("TA","TA.XPT")]
    if len(hits)!=1 or not isinstance(hits[0].get("errors"),list):
        return "NOT_ESTABLISHED"
    hit = hits[0]
    if hit.get("executionStatus")=="success" and not hit["errors"]:
        return "PASSED"
    if hit.get("executionStatus") in ("success","issue_reported") and hit["errors"]:
        return "FINDING"
    return "NOT_ESTABLISHED"


def compare(a,b,base_target="NOT_ESTABLISHED",mut_target="NOT_ESTABLISHED"):
    seen = lambda s:{(r["rule"],r["domain"]) for r in s["findings"]}
    changed=sorted(seen(b)-seen(a))
    observed=(not a["report_errors"] and not b["report_errors"] and base_target=="PASSED"
              and mut_target=="FINDING" and (RULE,"TA") in changed)
    return dict(mutation_control="PREDECLARED_TA_RULE_DETECTED" if observed else "INCONCLUSIVE",
                baseline_target=base_target,mutation_target=mut_target,
                baseline_verdict=a["verdict"],mutation_verdict=b["verdict"],
                baseline_coverage=a["coverage"],mutation_coverage=b["coverage"],
                new_finding_pairs=changed,not_clinical_validation=True)


def verify_case(root,case):
    """Recompute one authored archive, receipt and exact XPT bytes."""
    import json
    from .synthetic_sql_proof import fixture_archive
    from .xpt_bridge import convert_archive
    expected_names={name+".xpt" for name in ("ta","te","tv","ti","ts")}
    work=root/case
    raw=fixture_archive(case)
    if (work/"dataset-json.zip").read_bytes()!=raw:
        raise ValueError("source fixture mismatch")
    expected,manifest=convert_archive(raw)
    if set(expected)!=expected_names or {p.name for p in (work/"xpt").iterdir()}!=expected_names:
        raise ValueError("XPT inventory mismatch")
    if json.loads((work/"manifest.json").read_bytes())!=manifest:
        raise ValueError("conversion receipt mismatch")
    for name,data in expected.items():
        path=work/"xpt"/name
        if path.is_symlink() or path.stat().st_size!=len(data) or path.read_bytes()!=data:
            raise ValueError("XPT contents mismatch")
    return {name:sha256(data).hexdigest() for name,data in sorted(expected.items())}


def _single_delta(a,b):
    return set(a)==set(b)=={d+".xpt" for d in ("ta","te","tv","ti","ts")} and {
        n for n in a if a[n]!=b[n]
    }=={"ta.xpt"}


def verify_inputs(root):
    digests={case:verify_case(root,case) for case in ("baseline","mutation")}
    if not _single_delta(digests["baseline"],digests["mutation"]):
        raise ValueError("one-domain fixture delta was not preserved")
    return digests


def _incomplete(case,reason):
    return dict(case=case,status="INCOMPLETE",reason=reason,summary=None,target="NOT_ESTABLISHED")


def collect_case(root,name):
    import json
    from pathlib import Path
    from .core_sql_report import summarise_sql
    from .synthetic_sql_proof import fixture_archive
    from io import BytesIO
    from zipfile import ZipFile
    work=root/name
    try:
        with (work/"engine.status").open("rb") as handle:
            status=handle.read(64)
    except OSError:
        return _incomplete(name,"engine_status_missing")
    if status in {b"engine_process_failed",b"fixture_prepare_failed"}:
        return _incomplete(name,status.decode("ascii"))
    if status!=b"completed":
        return _incomplete(name,"engine_status_invalid")
    reports=list((work/"report").glob("*.json"))
    if not reports:
        return _incomplete(name,"report_missing")
    if len(reports)!=1 or reports[0].is_symlink():
        return _incomplete(name,"report_invalid")
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):
            raise ValueError("duplicate report key")
        return obj
    try:
        pins=verify_case(root,name)
    except (ValueError,OSError,RecursionError,TypeError,KeyError):
        return _incomplete(name,"fixture_evidence_invalid")
    try:
        with reports[0].open("rb") as handle:
            data=handle.read(64*1024*1024+1)
        if len(data)>64*1024*1024:
            return _incomplete(name,"report_size_exceeded")
        raw=json.loads(data,object_pairs_hook=unique)
        source=fixture_archive(name)
        with ZipFile(BytesIO(source)) as z:
            expected={Path(n).stem.upper():json.loads(z.read(n))["records"] for n in z.namelist()}
        summary=summarise_sql(raw,expected,version="3-4",terminology="sdtmct-2025-09-26",expected_rule_ids=pinned_roster(raw))
        return dict(case=name,status="REPORT_OBSERVED",raw_sha256=sha256(data).hexdigest(),summary=summary,
                    input_sha256=sha256(source).hexdigest(),xpt_sha256=pins,target=target(raw))
    except (ValueError,OSError,RecursionError,TypeError,KeyError):
        return _incomplete(name,"report_invalid")


def main(root):
    import json
    a,b=(collect_case(root,name) for name in ("baseline","mutation"))
    for case in (a,b):
        print(json.dumps(case))
    if a["summary"] is None or b["summary"] is None:
        result=dict(mutation_control="INCONCLUSIVE",reason="both_case_reports_required",
                    baseline_status=a["status"],mutation_status=b["status"],not_clinical_validation=True)
    elif not _single_delta(a["xpt_sha256"],b["xpt_sha256"]):
        result=dict(mutation_control="INCONCLUSIVE",reason="fixture_delta_invalid",not_clinical_validation=True)
    else:
        result=compare(a["summary"],b["summary"],a["target"],b["target"])
    print(json.dumps(result))
    return 0 if result["mutation_control"]=="PREDECLARED_TA_RULE_DETECTED" else 3


if __name__=="__main__":
    from pathlib import Path
    raise SystemExit(main(Path("/tmp/job")))
