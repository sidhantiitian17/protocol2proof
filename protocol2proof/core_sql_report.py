"""Interpret Verisian CORE v1.0.0 raw JSON for five trial-design datasets only."""
from collections import Counter
from hashlib import sha256
from .core_sdtmig_34_roster import IDS as _ROSTER
import re

_DOMAINS=frozenset({"TA","TE","TV","TI","TS"})
_STATES=("passed","findings","issue_records","scope_skips","prerequisite_skips",
         "unclassified_skips","execution_errors","unhandled","missing")
_SCOPE_SKIP=re.compile(r"Rule skipped - doesn't apply to domain(?: for rule id=(?P<rule>[^,]+), dataset=(?P<dataset>[^\s]+))?",re.I)


# Public rule IDs only, not rule definitions. Upstream commit and origin: docs/CORE.md.
ROSTER_SHA = "bc478f1f7873f4e219492a7f09c656a2769a361ca599db27cdbb1b33b9ccd241"
CT = "sdtmct-2025-09-26"


def official_roster():
    payload = _ROSTER.encode("ascii")
    if sha256(payload).hexdigest() != ROSTER_SHA:
        raise ValueError("independent CORE 1.0.0 SDTMIG 3.4 roster integrity check failed")
    return frozenset(payload.decode("ascii").splitlines())


def summarise_pinned(report, expected):
    """Only this 1.0.0 / SDTMIG 3.4 / CT 2025-09-26 profile is pinned."""
    return summarise_sql(report, expected, version="3-4", terminology=CT,
                         expected_rule_ids=official_roster())


def _domain(value):
    if not isinstance(value,str):
        return None
    match=re.fullmatch(r"(TA|TE|TV|TI|TS)(?:\.(?:XPT|SAS7BDAT))?",value.upper())
    return match[1] if match else None


def _rule_code(value):
    return value if isinstance(value,str) and re.fullmatch(r"(CORE|CUSTOM|FDA|CDISC)-[A-Z0-9-]{1,32}",value) else None


def _skip_note(item, row):
    """CORE 1.0.0 repeats a skipped result inside its own ``errors`` list, with an empty ``errors`` of its own.
    That says "skipped" twice; it is not a finding. Anything else in the list still counts as a contradiction."""
    return (isinstance(item,dict) and set(item)=={"executionStatus","dataset","domain","variables","message","errors"}
            and item["executionStatus"]=="skipped" and item["errors"]==[] and item["variables"]==[]
            and _domain(item["dataset"]) is not None and _domain(item["dataset"])==_domain(row.get("dataset"))
            and (item["domain"] is None or _domain(item["domain"])==_domain(item["dataset"]))
            and (row.get("domain") is None or _domain(row["domain"])==_domain(row.get("dataset")))
            and isinstance(item["message"],str) and item["message"] in ("Rule skipped",row.get("message")))


def metadata_problem(report, version="3-4", terminology=CT):
    meta=report.get("Conformance_Details") if isinstance(report,dict) else None
    if (not isinstance(meta,dict) or meta.get("CORE_Engine_Version")!="1.0.0" or meta.get("Standard")!="SDTMIG"
        or meta.get("Version")!="V"+version.replace("-",".")):
        return "ENGINE_OR_STANDARD_MISMATCH"
    elif terminology is not None and (
        not isinstance(meta.get("CT_Version"),str) or
        {v.strip() for v in meta["CT_Version"].split(",")} != {terminology}
    ):
        return "TERMINOLOGY_MISMATCH"
    return None


def summarise_sql(report: dict, expected: dict[str,int], *, version="3-4", terminology=None, expected_rule_ids=None) -> dict:
    """Count raw dataset results; this is not proof of full SDTM conformance.

    expected comes from separately inspected, pinned input datasets, not report fields.
    No source path, messages, issue values, or subject identifiers are emitted.
    """
    if set(expected)!=_DOMAINS or any(type(n) is not int or n<1 for n in expected.values()):
        raise ValueError("expected positive record counts for exactly TA, TE, TV, TI and TS")
    if not isinstance(version,str) or not re.fullmatch(r"3[-.][234]",version):
        raise ValueError("expected a supported SDTMIG version")
    if expected_rule_ids is not None:
        if (not isinstance(expected_rule_ids,(set,frozenset,list,tuple)) or not expected_rule_ids or
            not all(_rule_code(r) for r in expected_rule_ids) or len(set(expected_rule_ids))!=len(expected_rule_ids)):
            raise ValueError("expected an independent nonempty set of distinct CORE rule IDs")
        expected_rule_ids=set(expected_rule_ids)
    problems=Counter()
    counts={d:Counter() for d in sorted(_DOMAINS)}
    findings=[]
    if not isinstance(report,dict):
        report={}
    profile_problem=metadata_problem(report,version,terminology)
    if profile_problem:
        problems[profile_problem]+=1
    datasets=report.get("Dataset_Details")
    observed={}
    for r in datasets if isinstance(datasets,list) else []:
        d=_domain(r.get("filename")) if isinstance(r,dict) else None
        if not d or d in observed or type(r.get("length")) is not int:
            problems["INVALID_DATASET_INVENTORY"]+=1
            continue
        observed[d]=r["length"]
    if observed!=expected:
        problems["DATASET_INVENTORY_MISMATCH"]+=1
    rules=report.get("results_data")
    if not isinstance(rules,list) or not rules:
        rules=[]
        problems["NO_RULE_EVIDENCE"]+=1
    notes=0
    seen_rules=set()
    applied_rules=set()
    for rule in rules:
        rid=_rule_code(rule.get("id")) if isinstance(rule,dict) else None
        if not rid or rid in seen_rules:
            problems["UNKNOWN_OR_DUPLICATE_RULE"]+=1
        if rid:
            seen_rules.add(rid)
        items=rule.get("results") if isinstance(rule,dict) else None
        present=set()
        if not isinstance(items,list) or not items:
            problems["MISSING_RULE_RESULTS"]+=1
            items=[]
        # Upstream utilities/utils.py get_execution_status: success means
        # empty result list OR any dataset executionStatus==success.
        derived="success" if not items or any(
            isinstance(row,dict) and row.get("executionStatus")=="success" for row in items
        ) else "skipped"
        if not isinstance(rule,dict) or rule.get("execution_status")!=derived:
            problems["RULE_EXECUTION_STATUS_MISMATCH"]+=1
        for item in items:
            d=_domain(item.get("dataset")) if isinstance(item,dict) else None
            if not d:
                problems["UNHANDLED_DATASET_RESULT"]+=1
            elif d in present:
                problems["DUPLICATE_DATASET_RESULT"]+=1
            if d:
                present.add(d)
            status=item.get("executionStatus") if isinstance(item,dict) else None
            issues=item.get("errors") if isinstance(item,dict) else None
            if status=="skipped" and isinstance(issues,list) and issues and all(_skip_note(i,item) for i in issues):
                notes+=len(issues)
                issues=[]
            if status=="skipped" and not isinstance(issues,list):
                problems["INVALID_SKIP_PAYLOAD"]+=1
            issue_count=len(issues) if isinstance(issues,list) else 0
            if issue_count and status in ("skipped","execution_error"):
                problems["ERROR_PAYLOAD_ON_UNEXECUTED_RESULT"]+=1
            if d and rid and status in ("success","issue_reported") and isinstance(issues,list):
                applied_rules.add(rid)
            if issue_count and status in ("success","issue_reported"):
                findings.append({"rule":rid,"domain":d,"issue_records":issue_count})
                if d:
                    counts[d]["findings"]+=1;counts[d]["issue_records"]+=issue_count
            if d is None:
                continue
            if status=="success" and isinstance(issues,list):
                if not issue_count:counts[d]["passed"]+=1
            elif status=="issue_reported" and issue_count:
                pass
            elif status=="execution_error":
                counts[d]["execution_errors"]+=1
            elif status=="skipped":
                message=item.get("message")
                scope_match=_SCOPE_SKIP.fullmatch(message) if isinstance(message,str) else None
                if scope_match:
                    claimed=scope_match.groupdict()
                    if claimed["rule"] is not None and (
                        claimed["rule"]!=rid or _domain(claimed["dataset"])!=d
                    ):
                        problems["SCOPE_SKIP_IDENTITY_MISMATCH"]+=1
                        counts[d]["unclassified_skips"]+=1
                    else:
                        counts[d]["scope_skips"]+=1
                elif isinstance(message,str) and message.casefold().startswith("not applicable: requires"):
                    counts[d]["prerequisite_skips"]+=1
                else:
                    counts[d]["unclassified_skips"]+=1
            else:
                counts[d]["unhandled"]+=1
        for omitted in _DOMAINS-present:
            counts[omitted]["missing"]+=1
    missing_expected=None if expected_rule_ids is None else sorted(expected_rule_ids-seen_rules)
    unexpected=None if expected_rule_ids is None else sorted(seen_rules-expected_rule_ids)
    incomplete=bool(problems or missing_expected or unexpected)
    for c in counts.values():
        incomplete |= bool(not c["passed"] and not c["findings"] or any(
            c[k] for k in ("prerequisite_skips","unclassified_skips","execution_errors","unhandled","missing")))
    return dict(verdict="FAIL" if findings else "INCOMPLETE" if incomplete or expected_rule_ids is None else "PASS",
                coverage="INCOMPLETE" if incomplete else "OBSERVED_ONLY" if expected_rule_ids is None else "PINNED_RULE_SET_OBSERVED",
                report_errors=dict(sorted(problems.items())),missing_expected_rules=missing_expected,unexpected_rules=unexpected,
                expected_rule_count=None if expected_rule_ids is None else len(expected_rule_ids),
                unique_provided_rules=len(seen_rules),unique_applied_rules=len(applied_rules),
                domains={d:{k:c[k] for k in _STATES} for d,c in counts.items()},
                findings=findings,rule_reports=len(rules),repeated_skip_notes=notes,
                scope="Exact five trial-design datasets only; not full conformance or clinical approval.")
