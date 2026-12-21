"""Read-only replay of reviewed data-management rules on synthetic observations.

A current catalog and operator review store, never request-supplied rule objects,
are the sources of executable definitions. Findings are data-review flags only.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re

from .dmp_rules import SCOPE, evaluate_check

STATUSES = ("manual_review", "within_rule", "not_evaluable")


def digest(doc):
    return sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


PLAN_FIELDS = {"schema", "study_id", "version", "build_id", "expected"}
OBS_FIELDS = SCOPE | {"study_id", "version", "obligation_id", "mapping_id", "value", "time_evidence"}
MAX_CASES = 4096


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _keys(obj, keys):
    return isinstance(obj, dict) and set(obj) == keys


def _id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", value)


def _index(rows, payload):
    require(isinstance(rows,list) and len(rows)<=MAX_CASES, "invalid or excessive case inventory")
    out = {}
    for row in rows:
        require(_keys(row, {"case_id", payload}) and _id(row["case_id"]) and row["case_id"] not in out,
                "invalid or duplicate case identity")
        out[row["case_id"]] = row[payload]
    return out


def _inputs(plan, plan_pin, observations, obs_pin):
    require(_keys(plan, PLAN_FIELDS) and plan["schema"]=="p2p-dmp-plan-v1" and digest(plan)==plan_pin,
            "unknown or changed execution plan")
    require(_keys(observations, {"schema", "plan_sha256", "rows"})
            and observations["schema"]=="p2p-synthetic-observations-v1"
            and observations["plan_sha256"]==plan_pin and digest(observations)==obs_pin,
            "unknown or changed synthetic observation set")
    expected = _index(plan["expected"], "rule_id")
    require(bool(expected) and all(_id(r) for r in expected.values()), "empty or invalid plan")
    cases = _index(observations["rows"], "observation")
    require(cases.keys()<=expected.keys(), "unexpected observation outside plan")
    for obs in cases.values():
        require(isinstance(obs,dict) and obs.keys()<=OBS_FIELDS, "unknown observation fields")
    return expected, cases


def run_batch(catalog, store, study: str, version: str, *, plan: dict, plan_sha256: str,
              observations: dict, observations_sha256: str) -> dict:
    expected, by_case = _inputs(plan,plan_sha256,observations,observations_sha256)
    view = store.crosswalk_view(catalog.crosswalk(study, version))
    draft = catalog.reviewed_sponsor_draft(study, version, view, plan["build_id"])
    require((plan["study_id"], plan["version"])==(draft["study_id"], draft["version"]),
            "plan does not describe the current study revision")
    inventory = {r["rule_id"] for r in draft["downstream"]["dmp"] + draft["unresolved_rules"]}
    require(set(expected.values())==inventory, "plan must account for every pinned rule and no others")
    checks = {r["rule_id"]: r for r in draft["downstream"]["edit_checks"]}
    report_by_rule = {r["rule_id"]: r["report_id"] for r in draft["downstream"]["reports"]}
    counts = defaultdict(Counter)
    results = []
    for cid, rid in sorted(expected.items()):
        check = checks.get(rid)
        if check is None:
            status, reason = "not_evaluable", "no_reviewed_executable_rule"
        elif cid not in by_case:
            status, reason = "not_evaluable", "missing_observation"
        else:
            status = evaluate_check(check, by_case[cid])
            reason = "scope_or_value_unusable" if status == "not_evaluable" else "applied_cited_rule"
        report = report_by_rule.get(rid)
        if report is not None:
            counts[report][status] += 1
        results.append(dict(case_id=cid, rule_id=rid, report_id=report, status=status, reason=reason))
    reports = [dict(report_id=k,expected=sum(c.values()),**{s:c[s] for s in STATUSES})
               for k,c in sorted(counts.items())]
    trace_keys = ("rule_id","obligation_id","mapping_id","item_id","report_id","source_ref",
                  "item_ref","report_ref","review_key")
    trace = [dict({k: r[k] for k in trace_keys}, source_sha256=r["rule_source_sha256"],
                  window_mode="calendar_days_inclusive" if "day_window" in r else "label_only")
             for r in sorted(draft["downstream"]["dmp"], key=lambda row:row["rule_id"])]
    return dict(schema="p2p-dmp-run-v1", study_id=draft["study_id"], version=draft["version"],
                build_id=draft["build_id"], plan_sha256=plan_sha256, observations_sha256=observations_sha256,
                source_pin=draft["source_manifest"].get("downstream_rules"), rule_trace=trace, results=results, reports=reports,
                status="incomplete" if any(r["status"]=="not_evaluable" for r in results) else "evaluated",
                clinical_signoff=False, purpose="synthetic_data_review_only")


def tutorial_report(catalog, store, build_id: str) -> dict:
    """Run on fixed fictional observations; does NOT create or alter review decisions."""
    rule = "fictional-comfort-review"
    plan = dict(schema="p2p-dmp-plan-v1", study_id="SYNTH-LANTERN-WORKBOOK", version="1.0", build_id=build_id,
                expected=[dict(case_id=k,rule_id=rule) for k in ("above","boundary","below","wrong-unit","missing")])
    # Authored source fixture, not populated from the compiled rule or its predictions.
    base = dict(study_id="SYNTH-LANTERN-WORKBOOK", version="1.0",
                obligation_id="obl-236f99aaa98249ed3b19b13db209c0918c00a1ce35bfcdefd837b4c899241505",
                mapping_id="map-s-intake", encounter_id="intake", condition=None, measure="Comfort score",
                unit="points", population="tutorial cohort only", timing="at intake",
                acquisition=dict(channel="EDC", form_oid="SYN.QS", field_oid="SYN.COMFORT"))
    observed = [("boundary",91,"points"), ("above",92,"points"), ("below",90,"points"), ("wrong-unit",95,"days")]
    obs = dict(schema="p2p-synthetic-observations-v1",plan_sha256=digest(plan),
               rows=[dict(case_id=k,observation=dict(base,value=v,unit=u)) for k,v,u in observed])
    return run_batch(catalog,store,"lantern-workbook","1",plan=plan,plan_sha256=digest(plan),
                     observations=obs,observations_sha256=digest(obs))


def _demo():
    from .service import StudyCatalog
    from .sponsor_usage import reviewable
    from .workflow import ReviewStore
    # Isolated, synthetic-only and in-memory. Never touches operator decisions.
    catalog, store = StudyCatalog(), ReviewStore()
    try:
        view = catalog.crosswalk("lantern-workbook","1")
        for row in view["rows"]:
            if reviewable(row):
                store.attest_crosswalk(view, build_id=view["build_id"], review_key=row["review_key"],
                                       reviewer="Simulation", reason="Explicit synthetic CLI tutorial", attest=True)
        return tutorial_report(catalog,store,view["build_id"]) | {"review_mode":"simulated_tutorial_only"}
    finally:
        store.close()


def _read_json(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj)==len(pairs),"duplicate JSON key")
        return obj
    with path.open("rb") as fp:
        raw = fp.read(4*1024*1024+1)
    require(len(raw)<=4*1024*1024,"input exceeds 4 MiB")
    return json.loads(raw, object_pairs_hook=unique)


def main(argv=None):
    import argparse
    import os
    from pathlib import Path
    from .reviewed_rule_export import configured_rule_inputs
    from .service import StudyCatalog, configured_crosswalk
    from .workflow import ReviewStore
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--demo",action="store_true")
    for name in ("study","version","plan-sha256","observations-sha256"):
        p.add_argument("--"+name)
    for name in ("review-db","plan","observations"):
        p.add_argument("--"+name,type=Path)
    args=p.parse_args(argv)
    specified=[v is not None for k,v in vars(args).items() if k!="demo"]
    if args.demo:
        if any(specified): p.error("--demo cannot use external inputs")
        result=_demo()
    else:
        if not all(specified): p.error("provide all study, review DB, plan, observation, and digest arguments")
        if not args.review_db.is_file(): p.error("existing local decision database required")
        try:
            catalog=StudyCatalog(os.environ.get("P2P_LOCAL_KIT"),crosswalk_inputs=configured_crosswalk(os.environ),
                                 rule_inputs=configured_rule_inputs(os.environ))
            plan, obs = _read_json(args.plan), _read_json(args.observations)
            store=ReviewStore(str(args.review_db))
            try:
                result=run_batch(catalog,store,args.study,args.version,plan=plan,plan_sha256=args.plan_sha256,
                                 observations=obs,observations_sha256=args.observations_sha256)
            finally:
                store.close()
        except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
            p.error(f"input or review context refused ({type(exc).__name__})")
    print(json.dumps(result,sort_keys=True,ensure_ascii=False,allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
