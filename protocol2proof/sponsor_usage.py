"""Scoped sponsor usage. A reviewer's local attestation is not independent signoff."""
from copy import deepcopy

KEYS=("design_id","timeline_id","instance_id","encounter_id","condition","condition_scopes")


def anchor(ob):
    return {k:deepcopy(ob.get(k)) for k in KEYS}


def valid_usage(usage,ob):
    return (isinstance(usage,dict) and set(usage)=={"anchor","scheduled","log"}
            and usage["anchor"]==anchor(ob) and all(isinstance(ob.get(k),str) and ob[k] for k in KEYS[:3])
            and type(usage["scheduled"]) is bool and type(usage["log"]) is bool
            and (usage["scheduled"] or usage["log"])
            and (not usage["scheduled"] or bool(ob.get("encounter_id"))))


def reviewable(row):
    return (row.get("state")=="evidence_checked" or
            (row.get("state")=="documented_no_map" and row.get("channel")=="EDC"
             and row.get("target") is None and bool(row.get("usage_fields"))))


def materialize(view,build_id):
    from .workflow import WorkflowError
    if view.get("build_id")!=build_id or not build_id: raise WorkflowError("STALE_BUILD")
    if view.get("blockers"): raise WorkflowError("BLOCKED_EVIDENCE")
    rows=[]
    for r in view["rows"]:
        # Keys and attestations are computed server-side. Never read these values from a client.
        event=r.get("local_attestation")
        if not (event and event["build_id"]==build_id and event["review_key"]==r["review_key"]
                and reviewable(r) and r.get("usage_fields")): continue
        rows.append({k:deepcopy(r[k]) for k in ("obligation_id","channel","component_id","mapping_id",
                    "decision_id","state","reason","target","source_evidence","evidence","review_key")} |
                    deepcopy(r["usage_fields"]) | {"attestation":deepcopy(event)})
    return dict(build_id=build_id,study_id=view["study_id"],version=view["version"],
                source_manifest=deepcopy(view["source_manifest"]),scope=view["scope"],
                draft_only=True,clinical_signoff=False,rows=rows)
