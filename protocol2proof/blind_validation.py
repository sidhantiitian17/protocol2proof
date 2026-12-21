"""Private pilot scoring. Supplied reviewer metadata is not human authentication.

Freeze the FULL edge universe and blinded reference digests outside this process before
revealing predictions. The evaluator cannot establish when they were frozen, blinding
in practice, reviewer credentials, population coverage, or regulatory validity.
"""
import argparse
from collections import Counter
import hashlib
import json
import re
from pathlib import Path


STATES = ("required","optional","not_applicable","insufficient_evidence")
EDGE = ("obligation_id","item_id","report_id")


def digest(value):
    raw = json.dumps(value, sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _text(value):
    return isinstance(value,str) and bool(value.strip())


def _edge(row):
    if (not isinstance(row,dict) or not all(k in row for k in EDGE)
        or not _text(row["obligation_id"]) or not _text(row["item_id"])
        or not (row["report_id"] is None or _text(row["report_id"]))):
        raise ValueError("Invalid DMP edge")
    return tuple(row[k] for k in EDGE)


def _index(rows):
    if not isinstance(rows,list):
        raise ValueError("Expected explicit edge list")
    result = {_edge(r):r for r in rows}
    if len(rows)!=len(result):
        raise ValueError("Duplicate reference or prediction")
    return result


def _validate_label(row, adjudicator):
    votes = row.get("votes")
    if (row.get("status") not in STATES or type(row.get("critical")) is not bool or
        not isinstance(row.get("evidence"),list) or not row["evidence"] or
        not all(_text(p) for p in row["evidence"]) or
        not isinstance(votes,list) or len(votes)!=2 or not all(isinstance(v,dict) for v in votes) or
        any(not _text(v.get("reviewer")) or v.get("status") not in STATES for v in votes) or
        len({v["reviewer"].strip().casefold() for v in votes}|{adjudicator.strip().casefold()})!=3):
        raise ValueError("Invalid independent votes, reason or evidence")
    if any(v["status"]!=row["status"] for v in votes) and not _text(row.get("adjudication_reason")):
        raise ValueError("Disagreement requires independent adjudication rationale")


def evaluate(universe, labels, predictions, *, universe_sha256, labels_sha256):
    """Score one pre-scoped study/version. Null ReportID is an explicit no-report edge."""
    if (not isinstance(universe,dict) or not isinstance(labels,dict) or
        digest(universe)!=universe_sha256 or digest(labels)!=labels_sha256 or
        labels.get("universe_sha256")!=universe_sha256 or
        universe.get("schema")!="p2p-dmp-universe-1" or labels.get("schema")!="p2p-blinded-dmp-1"):
        raise ValueError("Unpinned, changed or unsupported reference")
    if (not all(_text(universe.get(k)) and universe[k]==labels.get(k) for k in ("study_id","version","source_sha256")) or
        not re.fullmatch(r"[0-9a-f]{64}",universe["source_sha256"]) or
        labels.get("origin") not in ("synthetic_fixture","independently_adjudicated") or
        not _text(labels.get("adjudicator"))):
        raise ValueError("Unmatched study, version, source or reference origin")
    frozen, gold, pred = _index(universe.get("edges")),_index(labels.get("labels")),_index(predictions)
    if not frozen or frozen.keys()!=gold.keys():
        raise ValueError("Reference labels must cover every preregistered edge")
    for row in gold.values(): _validate_label(row,labels["adjudicator"])
    sets = {status:{k for k,v in gold.items() if v["status"]==status} for status in STATES}
    req=sets["required"]; planned=set(pred)
    tp=len(req&planned); fp=len(sets["not_applicable"]&planned)
    crit=sum(gold[e]["critical"] for e in req-planned)
    optional=len(sets["optional"]&planned); unknown=len(sets["insufficient_evidence"]&planned)
    outside=len(planned-gold.keys())
    precision = tp/(tp+fp) if tp+fp else None
    recall = tp/len(req) if req else None
    if crit:
        verdict="STOP"
    elif outside or unknown or recall is None or precision is None:
        verdict="INCONCLUSIVE"
    elif recall < .90 or precision < .95:
        verdict="BELOW_PILOT_TARGET"
    else:
        verdict="SYNTHETIC_PASS" if labels["origin"]=="synthetic_fixture" else "EDGE_SET_TARGET_MET"
    return {"study_id":universe["study_id"],"version":universe["version"],"source_sha256":universe["source_sha256"],
            "universe_sha256":universe_sha256,"labels_sha256":labels_sha256,"reference_origin":labels["origin"],
            "label_denominators":{s:len(sets[s]) for s in STATES},"required_tp":tp,"required_fn":len(req)-tp,
            "not_applicable_fp":fp,"optional_emitted":optional,"unknown_emitted":unknown,"unlabelled_predictions":outside,
            "known_precision":precision,"required_recall":recall,"critical_misses":crit,"verdict":verdict,
            "clinical_signoff":False,"scope":"DMP item/report applicability edges only; thresholds, clinical quality and reviewer time not scored."}


def predictions_from_artifacts(artifacts):
    reports={(r.get("report_id"),o) for r in artifacts.get("reports",[]) for o in r["obligation_ids"]}
    matched={(r.get("report_id"),o) for r in artifacts.get("dmp",[]) if r.get("item_id") and
             r.get("report_link_status")=="matched" for o in r["obligation_ids"]}
    if reports - matched:
        raise ValueError("Output contains a report without a matching DMP edge")
    result=[]
    for row in artifacts.get("dmp",[]):
        item,rid,status=row.get("item_id"),row.get("report_id"),row.get("report_link_status")
        if not _text(item):
            continue
        for ob in row["obligation_ids"]:
            if (status=="matched" and _text(rid) and (rid,ob) in reports) or (status=="not_required" and rid is None):
                result.append(dict(obligation_id=ob,item_id=item,report_id=rid))
    return result


def evaluate_source(universe,labels,source_bytes,library,*,universe_sha256,labels_sha256):
    """Compile the very source whose exact byte hash the independent reference names."""
    from .service import compile_study
    if hashlib.sha256(source_bytes).hexdigest()!=universe.get("source_sha256"):
        raise ValueError("Source bytes do not match the frozen reference")
    library_sha=digest(library)
    pin=universe.get("library_sha256")
    if (pin is not None or labels.get("origin")=="independently_adjudicated") and pin!=library_sha:
        raise ValueError("Missing or different frozen catalogue digest")
    build=compile_study(json.loads(source_bytes),library)
    if any(build["study"].get(k)!=universe.get(k) for k in ("study_id","version")):
        raise ValueError("Source study/version do not match the reference")
    score=evaluate(universe,labels,predictions_from_artifacts(build["artifacts"]),
                    universe_sha256=universe_sha256,labels_sha256=labels_sha256)
    if score["verdict"]=="EDGE_SET_TARGET_MET":
        score["verdict"]="NAMED_PILOT_TARGET_MET"
    return {**score, "library_sha256":library_sha}


def main():
    parser=argparse.ArgumentParser(description="Evaluate one privately pre-registered DMP applicability pilot.")
    for word in ("universe","labels","protocol","library"): parser.add_argument("--"+word,type=Path,required=True)
    for word in ("universe-sha256","labels-sha256"): parser.add_argument("--"+word,required=True)
    ns=parser.parse_args()
    result=evaluate_source(json.loads(ns.universe.read_bytes()),json.loads(ns.labels.read_bytes()),ns.protocol.read_bytes(),
                           json.loads(ns.library.read_bytes()),universe_sha256=ns.universe_sha256,labels_sha256=ns.labels_sha256)
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0 if result["verdict"] in ("SYNTHETIC_PASS","NAMED_PILOT_TARGET_MET") else 1


if __name__ == "__main__":
    raise SystemExit(main())
