"""Validate pinned blind-review artifacts and score activity/form agreement privately.

No reference workbook, matcher, network, or clinical approval path is used.
Hashes establish byte identity; identity, chronology and independence attestations
are not authenticated by this software. No expert result is inferred from tests.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata

from .activity_packet import _SCOPES, _review
from .recall_dev import canonical, digest

TIER_RULES = {
    "BC": frozenset({"bc_fields", "bc_new", "bc_lab", "bc_bundle"}),
    "CITED": frozenset({"cited_new", "cited_name", "cited_section"}),
    "NAME": frozenset({"name_contains"}),
    "CLASS": frozenset({"class_name_conflict", "class_intervention", "class_procedure"}),
    "PENDING": frozenset({"pending_tie", "pending_background", "pending_unresolved"}),
}
_ABSTAINING_TIERS = {
    "no-bc-plus": frozenset({"PENDING"}),
    "no-bc-auto": frozenset({"PENDING","CLASS"}),
}
_DEMOTION_TIERS = frozenset({"CITED", "NAME"})
PARTS = ("packet", "manifest", "prediction", "reviewer_a", "reviewer_b", "adjudication")
_MAX_BYTES = 16 * 1024 * 1024
_CLINICAL_NOTE = "Activity-to-form agreement only; no patient applicability, visit assignment, or clinical approval."
_NOVEL_ROLES = frozenset({"new_only", "mixed"})
_GENERIC_NEW = frozenset({"new", "new form", "a new form", "novel", "unknown", "unsure", "none", "tbd"})
_ANSWER_FIELDS = {"key", "decision", "library_forms", "new_form_titles"}


def _unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON property")
    return obj


def _no_constant(name):
    raise ValueError("invalid JSON constant")


def _read_json(raw):
    if not isinstance(raw, bytes) or len(raw)>_MAX_BYTES:
        raise ValueError("invalid or oversized private artifact")
    value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_no_constant)
    if not isinstance(value, dict):
        raise ValueError("each artifact must be a JSON object")
    return value


def _pinned(raw, pin):
    if (not isinstance(raw,bytes) or len(raw)>_MAX_BYTES or not isinstance(pin,str)
        or not re.fullmatch(r"[a-f0-9]{64}",pin) or digest(raw)!=pin):
        raise ValueError("artifact digest mismatch")
    return _read_json(raw)


def _text(value):
    return isinstance(value,str) and bool(value.strip())


def _ids(values):
    if not isinstance(values,list) or any(not _text(x) or x!=x.strip() for x in values):
        raise ValueError("invalid identifier list")
    if len(set(values))!=len(values):
        raise ValueError("identifier reused")
    return set(values)


def _packet_index(packet, manifest, sha):
    if (packet.get("schema")!="private-activity-review/1" or
        manifest.get("schema")!="private-activity-review-manifest/1" or
        sha!=manifest.get("packet_sha256") or digest(canonical(packet))!=sha or
        packet.get("clinical_approval") is not False or packet.get("reviewer_status")!="pending" or
        manifest.get("review_status")!="pending" or not packet.get("prior_exposure")):
        raise ValueError("unbound or invalid neutral packet")
    for k in ("source_manifest","catalogue_sha256","prior_exposure","baseline_activity_count","amendment_activity_count"):
        if packet[k]!=manifest[k]:
            raise ValueError("packet disagrees with its manifest")
    if digest(canonical(packet["catalogue"]))!=packet["catalogue_sha256"]:
        raise ValueError("catalogue digest mismatch")
    catalogue = _ids([r["id"] for r in packet["catalogue"]])
    by_key = {}
    scoped = Counter()
    for r in packet["activities"]:
        study,version,design,local,cohort = (r[k] for k in ("study","version","design_id","source_activity_id","cohort"))
        if not all(map(_text, (study,version,design,local))) or cohort not in ("baseline","amendment"):
            raise ValueError("invalid source scope")
        if (r["key"]!=digest(canonical([study, version, design, local])) or r["key"] in by_key):
            raise ValueError("duplicate or invalid packet identity")
        by_key[r["key"]]=cohort
        scoped[(study,version,cohort)]+=1
    if not by_key:
        raise ValueError("cannot score an empty packet")
    registered = {}
    for r in packet["source_manifest"]:
        key = r["study"],r["version"],r["cohort"]
        if (key in registered or type(r["activities"]) is not int or r["activities"]<1 or
                not isinstance(r["source_sha256"],str) or not re.fullmatch(r"[a-f0-9]{64}",r["source_sha256"])):
            raise ValueError("invalid source manifest record")
        registered[key]=r["activities"]
    if (dict(scoped)!=registered or len({(s,v) for s,v,c in registered})!=len(registered)
            or len({s for s,_,c in registered if c=="baseline"})!=sum(c=="baseline" for _,_,c in registered)):
        raise ValueError("reference cohort coverage differs from the packet")
    for name in ("baseline","amendment"):
        if type(packet[f"{name}_activity_count"]) is not int or sum(c==name for c in by_key.values())!=packet[f"{name}_activity_count"]:
            raise ValueError("cohort denominator changed")
    return by_key,catalogue


def _title(value):
    return " ".join(unicodedata.normalize("NFC",value).casefold().split())


def _answer(row, catalogue, *, reviewer=False):
    fields = _ANSWER_FIELDS | ({"rationale","evidence"} if reviewer else set())
    if set(row)!=fields or row["decision"] not in _SCOPES:
        raise ValueError("invalid activity decision shape")
    state=row["decision"]
    used=_ids(row["library_forms"])
    raw_new=_ids(row["new_form_titles"])
    new={_title(v) for v in raw_new}
    has_new_role = state in _NOVEL_ROLES
    if (not used<=catalogue or len(new)!=len(raw_new) or
        bool(used)!=(state in ("library_only","mixed")) or
        any(t in _GENERIC_NEW or t.startswith(("new:","proposed-form-")) for t in new) or
        (bool(new) and not has_new_role) or (reviewer and has_new_role and not new)):
        raise ValueError("invalid or reused role/form identity")
    if reviewer:
        rationale = row["rationale"]
        if (not _text(rationale) or len(re.findall(r"\b\w{2,}\b",rationale))<3 or
            _title(rationale) in {"to be determined","not yet reviewed","needs review later"}):
            raise ValueError("substantive cited decision rationale required")
    return state, frozenset(used), frozenset(new)


def _index_answers(rows, universe, catalogue, *, reviewer=False, partial=False):
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
        raise ValueError("answers must be an array of decisions")
    keys=_ids([r.get("key") for r in rows])
    if not keys<=universe or not partial and keys!=universe:
        raise ValueError("label universe incomplete or unknown")
    return {row["key"]:_answer(row,catalogue,reviewer=reviewer) for row in rows}


def _predictions(pred,sha,keys,catalogue):
    if (set(pred)!={"schema","packet_sha256","prediction_origin","answers"} or
        pred["schema"]!="blind-activity-prediction/1" or pred["packet_sha256"]!=sha or
        pred["prediction_origin"]!="source_only_attested"):
        raise ValueError("prediction must be source-only and bound to the packet")
    return _index_answers(pred["answers"],keys,catalogue)


def _review_votes(packet,review,keys,catalogue):
    if set(review)!={"schema","packet_sha256","reviewer_id","signed_at","attests_independent_review","answers"}:
        raise ValueError("invalid review envelope")
    answers=_index_answers(review["answers"],keys,catalogue,reviewer=True)
    who,_ = _review(packet,review)
    return who,answers


def _adjudicated(packet, artifact, needed, catalogue, backing_review):
    if (set(artifact)!={"schema","packet_sha256","reviewer_id","signed_at","attests_independent_review","answers"} or
            artifact.get("schema")!="blind-activity-adjudication/1" or
            artifact.get("packet_sha256")!=digest(canonical(packet))):
        raise ValueError("invalid adjudication envelope")
    answers=_index_answers(artifact["answers"],needed,catalogue,reviewer=True,partial=True)
    if (not answers and artifact["reviewer_id"] is None and artifact["signed_at"] is None
        and artifact["attests_independent_review"] is False):
        return None, {}
    _id,_=_review(packet,dict(artifact,schema="private-activity-review-response/1",
                             answers=artifact["answers"]+[r for r in backing_review["answers"] if r["key"] not in answers]))
    return _id,answers


def _link_metrics(p,g):
    return {"tp":len(p&g),"fp":len(p-g),"fn":len(g-p),
            "precision":len(p&g)/len(p) if p else None,"recall":len(p&g)/len(g) if g else None}


def _profile(keys, predictions, rater_a, rater_b, needed, adjudicated, complete):
    final={k:adjudicated[k] if k in adjudicated else rater_a[k] for k in keys if k not in needed or k in adjudicated}
    determined={k for k in final if final[k][0]!="undetermined"}
    positive={k for k in determined if final[k][0]!="no_crf"}
    negative=determined-positive
    p=lambda ix: {(k,form) for k in determined for form in predictions[k][ix]}
    g=lambda ix: {(k,form) for k in determined for form in final[k][ix]}
    return dict(
        activities=len(keys), rater_agreements=sum(rater_a[k]==rater_b[k] for k in keys),
        rater_disagreements=sum(rater_a[k]!=rater_b[k] for k in keys),
        rater_undetermined={n:sum(v[k][0]=="undetermined" for k in keys)
                            for n,v in (("first",rater_a),("second",rater_b))},
        adjudicated=len(keys&adjudicated.keys()),missing_adjudications=len(keys&needed-adjudicated.keys()),
        determined=len(determined), positive=len(positive), explicit_negatives=len(negative),
        undetermined=len(final)-len(determined),
        predictions_on_undetermined=sum(predictions[k][0] not in {"undetermined","no_crf"}
                                        for k in final.keys()-determined),
        negative_calls_on_undetermined=sum(predictions[k][0]=="no_crf" for k in final.keys()-determined),
        prediction_abstentions=sum(predictions[k][0]=="undetermined" for k in keys),
        exact_positive_sets=sum(final[k]==predictions[k] for k in positive) if complete else None,
        exact_negative_sets=sum(predictions[k][0]=="no_crf" for k in negative) if complete else None,
        library_links=_link_metrics(p(1),g(1)) if complete else None,
        new_links=_link_metrics(p(2),g(2)) if complete else None,
        unnamed_new_predictions=sum(predictions[k][0] in _NOVEL_ROLES and not predictions[k][2] for k in keys),
        new_category=_link_metrics({k for k in determined if predictions[k][0] in _NOVEL_ROLES},
                                   {k for k in determined if final[k][0] in _NOVEL_ROLES}) if complete else None,
    )


def _tier_provenance(sidecar, pred, pins, universe):
    if (set(sidecar)!={"schema","packet_sha256","prediction_sha256","profile","rows"} or
        sidecar["schema"]!="blind-activity-provenance/1" or sidecar["profile"] not in _ABSTAINING_TIERS or
        sidecar["packet_sha256"]!=pins["packet"] or sidecar["prediction_sha256"]!=pins["prediction"]):
        raise ValueError("source provenance must bind to the exact packet and prediction")
    rows=sidecar["rows"]
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
        raise ValueError("provenance must be an array")
    if _ids([r.get("key") for r in rows])!=universe:
        raise ValueError("provenance denominator does not match the packet")
    answer_rows={r["key"]:r for r in pred["answers"]}
    by_key={}
    for record in rows:
        if set(record)!={"key","tier","rule","decision_sha256"}:
            raise ValueError("unexpected provenance attributes")
        key,tier,rule=record["key"],record["tier"],record["rule"]
        if (tier not in TIER_RULES or rule not in TIER_RULES[tier] or
            record["decision_sha256"]!=digest(canonical(answer_rows[key])) or
            (tier in _ABSTAINING_TIERS[sidecar["profile"]])!=(answer_rows[key]["decision"]=="undetermined")):
            raise ValueError("unregistered rule, tier, pending state, or decision identity")
        by_key[key]=(tier,rule)
    return by_key


def _outcome(prediction, gold):
    if prediction[0]=="undetermined":
        return "missed_by_abstention"
    if prediction==gold:
        return "exact_correct"
    if (prediction[0] in _NOVEL_ROLES and not prediction[2] and gold[0] in _NOVEL_ROLES
        and prediction[1]==gold[1]):
        return "category_new_only"
    if (prediction[0] not in {"no_crf","undetermined"} and gold[0]!="no_crf"
        and prediction[1]<=gold[1] and prediction[2]<=gold[2]
        and (prediction[0] not in _NOVEL_ROLES or gold[0] in _NOVEL_ROLES)):
        return "partial_positive"
    return "wrong_recommendations"


_TIER_OUTCOMES=("exact_correct","category_new_only","partial_positive","wrong_recommendations","missed_by_abstention")


def _tier_profile(keys, labels, predictions, rater_a, rater_b, needed, adjudicated, complete):
    def counts(selected):
        adjusted={k:adjudicated[k] if k in adjudicated else rater_a[k]
                  for k in selected if k not in needed or k in adjudicated}
        scored={k for k in adjusted if adjusted[k][0]!="undetermined"}
        measures=Counter(_outcome(predictions[k],adjusted[k]) for k in scored) if complete else {}
        return dict(frozen_rows=len(selected),determined=len(scored),
                    rater_disagreements=sum(rater_a[k]!=rater_b[k] for k in selected),
                    review_pending=len(selected)-len(adjusted),gold_undetermined=len(adjusted)-len(scored),
                    prediction_unsure=sum(predictions[k][0]=="undetermined" for k in selected),
                    explicit_negative_calls=sum(predictions[k][0]=="no_crf" for k in selected),
                    **{m:measures.get(m,0) if complete else None for m in _TIER_OUTCOMES})
    return dict(activities=len(keys),
                tiers={t:counts({k for k in keys if labels[k][0]==t}) for t in TIER_RULES},
                rules={r:counts({k for k in keys if labels[k]==(t,r)})
                       for t,rs in sorted(TIER_RULES.items()) for r in sorted(rs)})


def _promotion_gate(cohorts, complete):
    """Frozen software-only gate: no post-label downgrades or edits to predictions."""
    rows=[(tier,rule,[c["tier_audit"]["rules"][rule] for c in cohorts.values()])
          for tier,rules in sorted(TIER_RULES.items()) for rule in sorted(rules)]
    def total(x,name):
        return sum(v[name] or 0 for v in x)
    demotions=[dict(rule=r,tier=t,wrong_recommendations=total(rs,"wrong_recommendations"),
                    frozen_rows=total(rs,"frozen_rows"))
               for t,r,rs in rows if t in _DEMOTION_TIERS and total(rs,"wrong_recommendations")]
    all_counts=[rec for _,_,rs in rows for rec in rs]
    pending=total(all_counts,"review_pending")
    undetermined=total(all_counts,"gold_undetermined")
    exact=total(all_counts,"exact_correct") if complete else None
    frozen=total(all_counts,"frozen_rows")
    return dict(policy="blind-tier-promotion/1",
                promotion_eligible=complete and not undetermined and exact==frozen,
                frozen_rows=frozen,exact_correct=exact,review_pending=pending,gold_undetermined=undetermined,
                mandatory_demotion_rules=demotions if complete else None,
                demotion_destination="CLASS_OR_MANUAL_IN_A_NEW_FROZEN_RUN")


def score_bundle(artifacts: dict[str,bytes], expected_sha256: dict[str,str]) -> dict:
    """Accept all six exact byte pins or refuse; emit aggregates only."""
    return _score(artifacts,expected_sha256)


def score_provenance_bundle(artifacts: dict[str,bytes], expected_sha256: dict[str,str],
                            provenance: bytes, provenance_sha256: str) -> dict:
    """Separate optional source-tier audit; exact frozen prediction is not rewritten."""
    sidecar=_pinned(provenance,provenance_sha256)
    return _score(artifacts,expected_sha256,sidecar=sidecar,sidecar_pin=provenance_sha256)


def _score(artifacts, expected_sha256, *, sidecar=None, sidecar_pin=None):
    if set(artifacts)!=set(PARTS) or set(expected_sha256)!=set(PARTS):
        raise ValueError("six distinct private artifacts and pins required")
    try:
        data={name:_pinned(artifacts[name],expected_sha256[name]) for name in PARTS}
        key_scope,catalogue=_packet_index(data["packet"],data["manifest"],expected_sha256["packet"])
        keys=set(key_scope)
        predicted=_predictions(data["prediction"],expected_sha256["packet"],keys,catalogue)
        tier_labels=_tier_provenance(sidecar,data["prediction"],expected_sha256,keys) if sidecar is not None else None
        a_key,first=_review_votes(data["packet"],data["reviewer_a"],keys,catalogue)
        b_key,second=_review_votes(data["packet"],data["reviewer_b"],keys,catalogue)
        needed={k for k in keys if first[k]!=second[k] or first[k][0]=="undetermined"}
        adj_key,adj=_adjudicated(data["packet"],data["adjudication"],needed,catalogue,data["reviewer_a"])
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("malformed private artifact") from error
    if a_key==b_key or adj_key in {a_key,b_key}:
        raise ValueError("review and adjudication require independent declared identities")
    complete = needed==set(adj)
    cohorts = {}
    for cohort in ("baseline","amendment"):
        local={k for k,v in key_scope.items() if v==cohort}
        profile=_profile(local,predicted,first,second,needed,adj,complete)
        if tier_labels is not None:
            profile["tier_audit"]=_tier_profile(local,tier_labels,predicted,first,second,needed,adj,complete)
        cohorts[cohort]=profile
    out=dict(schema="private-blind-activity-scores/1",
        software_gate_passed=complete,clinical_approval=False,reviewer_identity_verified=False,
        prediction_sealing_time_verified=False,authority=_CLINICAL_NOTE,artifact_sha256=dict(expected_sha256),
        cohorts=cohorts)
    if sidecar is not None:
        out.update(provenance_sha256=sidecar_pin,provenance_profile=sidecar["profile"],
                   provenance_gate=_promotion_gate(cohorts,complete))
    return out


def _read_file(path):
    with path.open("rb") as f:
        return f.read(_MAX_BYTES+1)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in PARTS:
        ap.add_argument("--"+name.replace("_","-"),type=Path,required=True)
        ap.add_argument("--"+name.replace("_","-")+"-sha256",required=True)
    ap.add_argument("--provenance",type=Path)
    ap.add_argument("--provenance-sha256")
    args=ap.parse_args()
    if bool(args.provenance)!=bool(args.provenance_sha256):
        ap.error("use both provenance and provenance-sha256")
    try:
        raw={n:_read_file(getattr(args,n)) for n in PARTS}
        pins={n:getattr(args,n+"_sha256") for n in PARTS}
        report=(score_provenance_bundle(raw,pins,_read_file(args.provenance),args.provenance_sha256)
                if args.provenance else score_bundle(raw,pins))
    except (OSError, ValueError) as error:
        ap.error("private artifact validation failed ("+type(error).__name__+")")
    print(json.dumps(report,sort_keys=True,allow_nan=False))
    return 0 if (report["software_gate_passed"] and
                 (not args.provenance or report["provenance_gate"]["promotion_eligible"])) else 1


if __name__=="__main__":
    raise SystemExit(main())
