"""Scoped sponsor usage. A reviewer's local attestation is not independent signoff."""
from copy import deepcopy

KEYS=("design_id","timeline_id","instance_id","encounter_id","condition","condition_scopes")


def anchor(ob):
    return {k:deepcopy(ob.get(k)) for k in KEYS}


def declared_members(mappings):
    if not 2 <= len(mappings) <= 64:
        return None
    group=mappings[0].get("link_set")
    if (not isinstance(group,dict) or (set(group)!={"id","members"} and not (set(group)=={"id","members","mode"} and group["mode"]=="mixed_channels"))
        or not isinstance(group["id"],str) or not group["id"].strip()
        or not isinstance(group["members"],list) or len(group["members"])!=len(mappings)
        or any(m.get("link_set")!=group for m in mappings)):
        return None
    members={}
    for entry in group["members"]:
        if not isinstance(entry,dict) or set(entry)!={"mapping_id","component_id","acquisition_id","target"}:
            return None
        if any(not isinstance(entry[k],str) or not entry[k].strip()
               for k in ("mapping_id","component_id","acquisition_id")):
            return None
        members[entry["mapping_id"]]=entry
    return members if members.keys()=={m["id"] for m in mappings} else None


def valid_usage(usage,ob,graph=None):
    if isinstance(usage,dict) and "occurrence_scope" in usage:
        predicate=usage["occurrence_scope"]
        if not (isinstance(graph,dict) and isinstance(predicate,dict) and
                set(predicate)=={"source_sha256","equals"}):
            return False
        from .occurrence_scope import check_occurrence_scope
        if not check_occurrence_scope(graph,ob["id"],predicate["equals"],predicate["source_sha256"]):
            return False
        usage={k:v for k,v in usage.items() if k!="occurrence_scope"}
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
    def attested(r):
        a=r.get("local_attestation") or {}
        return a.get("build_id")==build_id and a.get("review_key")==r["review_key"]
    reviewed={(r["obligation_id"],r["mapping_id"]) for r in view["rows"]
              if attested(r) and reviewable(r)}
    for r in view["rows"]:
        # Keys and attestations are computed server-side. Never read these values from a client.
        event=r.get("local_attestation")
        if not (event and event["build_id"]==build_id and event["review_key"]==r["review_key"]
                and reviewable(r) and r.get("usage_fields")): continue
        if any((r["obligation_id"],mid) not in reviewed for mid in r.get("link_set_members",())):
            continue
        rows.append({"link_set_id":r.get("link_set_id")} | {k:deepcopy(r[k]) for k in ("obligation_id","channel","component_id","mapping_id",
                    "decision_id","state","reason","target","source_evidence","evidence","review_key")} |
                    deepcopy(r["usage_fields"]) | {"attestation":deepcopy(event)})
    return dict(build_id=build_id,study_id=view["study_id"],version=view["version"],
                source_manifest=deepcopy(view["source_manifest"]),scope=view["scope"],
                draft_only=True,clinical_signoff=False,rows=rows)
