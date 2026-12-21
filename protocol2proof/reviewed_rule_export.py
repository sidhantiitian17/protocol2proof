"""Operator-pinned rule sources only; no inference from a catalogue's mere existence."""
from collections import Counter
from hashlib import sha256
import json

FAMILIES = ("edit_checks", "dmp", "reports")


def parse_source(configured, study_id, version):
    if configured is None:
        return None, []
    pin, raw = configured
    if (not isinstance(pin, dict) or set(pin) != {"id", "authority", "revision", "sha256"}
        or not all(isinstance(v, str) and v.strip() for v in pin.values())
        or not isinstance(raw, bytes) or len(raw) > 4*1024*1024 or sha256(raw).hexdigest()!=pin["sha256"]):
        raise ValueError("Invalid rule source pin")
    def unique(pairs):
        out = dict(pairs)
        if len(out) != len(pairs):
            raise ValueError("Duplicate rule source key")
        return out
    doc=json.loads(raw,object_pairs_hook=unique)
    if (not isinstance(doc,dict) or set(doc)!={"study_id","version","revision","rules"}
        or (doc["study_id"],doc["version"],doc["revision"])!=(study_id,version,pin["revision"])
        or not isinstance(doc["rules"],list) or len(doc["rules"])>5000
        or any(not isinstance(r,dict) or not isinstance(r.get("id"),str) or not r["id"].strip() for r in doc["rules"])
        or len({r["id"] for r in doc["rules"]})!=len(doc["rules"])):
        raise ValueError("Invalid rule source identity or inventory")
    return dict(pin),doc["rules"]


def project(draft, pin, rules, ledger, library):
    projected={k:[] for k in FAMILIES}
    unresolved=[]
    if not pin:
        return {**draft,"downstream":projected,"unresolved_rules":[]}
    from .dmp_rules import compile_rule
    def unique_index(rows):
        counts=Counter(r["id"] for r in rows if isinstance(r,dict) and isinstance(r.get("id"),str))
        return {r["id"]:r for r in rows if isinstance(r,dict) and isinstance(r.get("id"),str) and counts[r["id"]]==1}
    obs=unique_index(ledger["obligations"])
    items=unique_index(library.get("dmp",[]))
    reports=unique_index(library.get("reports",[]))
    usage={(r["mapping_id"],r["obligation_id"]):r for r in draft["rows"]}
    for rule in rules:
        try:
            row=usage[(rule["mapping_id"],rule["obligation_id"])]
            result=compile_rule(rule,dict(row,obligation=obs[row["obligation_id"]]),study_id=draft["study_id"],
                                version=draft["version"],build_id=draft["build_id"],source_pin=pin,
                                item=items[rule["item_id"]], report=reports[rule["report_id"]] if rule.get("report_id") is not None else None)
        except (KeyError, ValueError, TypeError):
            unresolved.append({"rule_id":rule["id"],"status":"unresolved","reason":"Missing reviewed mapping, unique catalogue row or verified scope."})
            continue
        for key in FAMILIES:
            for record in result[key]:
                projected[key].append({**record,"obligation_id":row["obligation_id"],"mapping_id":row["mapping_id"],
                    "rule_id":rule["id"],"rule_source_sha256":pin["sha256"],"review_key":row["review_key"],
                    "source_evidence":row["source_evidence"],"attestation":row["attestation"],
                    "build_id":draft["build_id"],"review_status":"local_reviewed_draft","clinical_signoff":False})
    return {**draft,"downstream":projected,"unresolved_rules":unresolved}


def configured_rule_inputs(environ):
    """Two local operator-selected files; no paths, URLs or wider grants from HTTP."""
    from pathlib import Path
    a,b=(environ.get(k) for k in ("P2P_RULE_PIN","P2P_RULE_SOURCE"))
    if not a and not b:
        return {}
    if not a or not b or Path(a).resolve()==Path(b).resolve():
        raise ValueError("Rule source and external pin are both required")
    def bounded(path,limit):
        with Path(path).open("rb") as handle:
            value=handle.read(limit+1)
        if len(value)>limit:
            raise ValueError("Oversized operator rule input")
        return value
    pin_doc=json.loads(bounded(a,8192))
    if not isinstance(pin_doc,dict) or set(pin_doc)!={"study_id","version","source"}:
        raise ValueError("Invalid operator rule pin")
    key=pin_doc["study_id"],pin_doc["version"]
    if not all(isinstance(axis,str) and axis.strip() for axis in key):
        raise ValueError("Missing study or version")
    src=pin_doc["source"],bounded(b,4*1024*1024)
    parse_source(src,*key)
    return {key:src}
