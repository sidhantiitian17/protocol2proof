"""Review-only study rules resolved from an operator-pinned, structured sponsor source.

The caller supplies records *from verified bytes*, catalogue entries, and a freshly
materialized usage row plus its normalized protocol obligation. Digests are identity,
not authentication. Never infer instructions from prose or execute patient actions.
"""
from copy import deepcopy
from datetime import date
from math import isfinite
from operator import eq, ge, gt, le, lt
import re

OPS = {"<":lt,"<=":le,"=":eq,">=":ge,">":gt}
SCOPE = {"encounter_id","condition","population","timing","measure","unit","acquisition"}
FIELDS = {"id","study_id","version","obligation_id","mapping_id","item_id","report_id",
          "null_report_reason","source_revision","source_ref","item_ref","report_ref",
          "reviewer_role","scope","threshold"}


def _text(x):
    return isinstance(x,str) and bool(x.strip())


def _number(x):
    return type(x) is int or (type(x) is float and isfinite(x))


def _need(ok):
    if not ok:
        raise ValueError("Missing or conflicting scoped DMP rule evidence")


def _has_ref(ref,record,key):
    return _text(ref) and isinstance(record.get(key),list) and ref in record[key]


def compile_rule(rule_record, reviewed_usage_row, *, study_id, version, build_id, source_pin, item, report):
    r=rule_record
    u=reviewed_usage_row
    _need(all(isinstance(x,dict) for x in (r,u,source_pin,item)))
    _need((set(r)==FIELDS or set(r)==FIELDS|{"day_window"}) and all(_text(r[k]) for k in FIELDS-{"scope","threshold","report_id","report_ref","null_report_reason"}))
    _need(all(_text(source_pin.get(k)) for k in ("id","authority","revision","sha256"))
          and re.fullmatch("[0-9a-f]{64}",source_pin["sha256"]))
    _need((r["study_id"],r["version"],r["source_revision"])==(study_id,version,source_pin["revision"]))
    _need(isinstance(build_id,str) and re.fullmatch("[0-9a-f]{64}",build_id))
    a=u.get("attestation")
    _need(isinstance(a,dict) and a.get("build_id")==build_id and _text(u.get("review_key"))
          and a.get("review_key")==u["review_key"] and u.get("state") in ("evidence_checked","documented_no_map"))
    ob=u.get("obligation"); s=r["scope"]; anchor=u.get("anchor")
    _need(isinstance(ob,dict) and isinstance(anchor,dict) and isinstance(s,dict) and set(s)==SCOPE)
    _need(all(_text(s[k]) for k in SCOPE-{"condition","acquisition"})
          and (s["condition"] is None or _text(s["condition"])))
    _need(r["obligation_id"]==u.get("obligation_id")==ob.get("id") and r["mapping_id"]==u.get("mapping_id"))
    _need(_has_ref(r["source_ref"],ob,"evidence") and _has_ref(r["source_ref"],u,"source_evidence")
          and r["item_id"]==item.get("id") and _has_ref(r["item_ref"],item,"evidence"))
    _need(all(k in ob and k in anchor and s[k]==ob[k]==anchor[k] for k in ("encounter_id","condition")))
    _need(s["measure"]==ob.get("concept") and s["unit"]==ob.get("unit"))
    for src in (ob,item):
        for key in ("population","timing","unit","condition","encounter_id"):
            _need(src.get(key) is None or src[key]==s[key])
    _need(item.get("concept") is None or item["concept"]==s["measure"])
    ac=s["acquisition"];channel=u.get("channel")
    _need(channel in ("EDC","vendor") and isinstance(ac,dict))
    axes={"channel","form_oid","field_oid"} if channel=="EDC" else {"channel","dta_id","vendor_code"}
    _need(set(ac)==axes and all(_text(ac[k]) and ac[k]==u.get(k) for k in axes))
    _need("report_id" in item and r["report_id"]==item["report_id"])
    if r["report_id"] is None:
        _need(report is None and r["report_ref"] is None and r["null_report_reason"]=="not_required")
    else:
        _need(_text(r["report_id"]) and r["null_report_reason"] is None and isinstance(report,dict)
              and report.get("id")==r["report_id"] and _has_ref(r["report_ref"],report,"evidence"))
    t=r["threshold"]
    if t is not None:
        _need(isinstance(t,dict) and set(t)=={"operator","value"} and isinstance(t["operator"],str)
              and t["operator"] in OPS and _number(t["value"]))
        _need(item.get("threshold") is None or (_number(item["threshold"]) and item["threshold"]==t["value"]))
        ctx=item.get("threshold_context")
        if ctx is not None:
            _need(isinstance(ctx,dict) and all(ctx.get(k)==v for k,v in
                  (("operator",t["operator"]),("population",s["population"]),("time_window",s["timing"]))))
    row=dict(rule_id=r["id"],study_id=study_id,version=version,build_id=build_id,
             obligation_id=r["obligation_id"],mapping_id=r["mapping_id"],item_id=r["item_id"],
             report_id=r["report_id"],null_report_reason=r["null_report_reason"],
             source_pin=deepcopy(source_pin),source_ref=r["source_ref"],item_ref=r["item_ref"],
             report_ref=r["report_ref"],reviewer_role=r["reviewer_role"],scope=deepcopy(s),
             threshold=deepcopy(t),review_key=u["review_key"],review_status="local_reviewed_draft",
             clinical_signoff=False,attestation=deepcopy(a))
    if "day_window" in r:
        w=r["day_window"]
        _need(_valid_day_window(w))
        _need(all("day_window" not in src or src["day_window"]==w for src in (ob,item)))
        row["day_window"]=deepcopy(w)
    return dict(dmp=[row],edit_checks=[dict(deepcopy(row),action="manual_review_only")] if t else [],
                reports=[dict(deepcopy(row),label=report.get("label"))] if report else [])


def _valid_day_window(w):
    return (isinstance(w,dict) and set(w)=={"anchor_id","min_day","max_day"}
            and _text(w["anchor_id"]) and type(w["min_day"]) is int and type(w["max_day"]) is int
            and w["min_day"]<=w["max_day"])


def _in_calendar_window(window, evidence):
    if (not _valid_day_window(window) or not isinstance(evidence,dict)
        or set(evidence)!={"anchor_id","anchor_date","observed_date"} or evidence["anchor_id"]!=window["anchor_id"]):
        return False
    days=(evidence["anchor_date"],evidence["observed_date"])
    if not all(isinstance(d,str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",d) for d in days):
        return False
    try:
        anchor,observed=map(date.fromisoformat,days)
    except ValueError:
        return False
    return window["min_day"] <= (observed-anchor).days <= window["max_day"]


def evaluate_check(check, observation):
    """Apply a compiled data-review comparator on an explicitly matching synthetic observation."""
    identity={"study_id","version","obligation_id","mapping_id"}
    if isinstance(check,dict) and "day_window" in check:
        if not isinstance(observation,dict) or not _in_calendar_window(check["day_window"],observation.get("time_evidence")):
            return "not_evaluable"
        observation={k:v for k,v in observation.items() if k!="time_evidence"}
    if not (isinstance(check,dict) and check.get("action")=="manual_review_only" and
            isinstance(observation,dict) and set(observation)==SCOPE|identity|{"value"}):
        return "not_evaluable"
    if any(not _text(check.get(k)) or check[k]!=observation[k] for k in identity):
        return "not_evaluable"
    if check.get("scope")!={k:observation[k] for k in SCOPE}:
        return "not_evaluable"
    threshold=check.get("threshold")
    if not isinstance(threshold,dict) or not _number(observation["value"]) or not _number(threshold.get("value")):
        return "not_evaluable"
    op=threshold.get("operator")
    if not isinstance(op,str) or op not in OPS:return "not_evaluable"
    return "manual_review" if OPS[op](observation["value"],threshold["value"]) else "within_rule"
