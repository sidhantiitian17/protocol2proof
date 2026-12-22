"""Project approved rows only from current, independently pinned review snapshots.

Caller supplies authenticated snapshots from its authority boundary; byte hashes
bind those snapshots but do not authenticate a reviewer or confer clinical signoff.
"""
from copy import deepcopy
from .ingest import load_protocol
from .review import FAMILIES
from .workflow import _assess, _envelope, _hash


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _activity_reviews(snapshot, ledger, source, pin):
    if (_hash(snapshot)!=pin or snapshot.get("schema")!="decision-snapshot/1" or
        (snapshot.get("study"),snapshot.get("version"),snapshot.get("source_sha256"))!=
        (ledger["study_id"],ledger["version"],ledger["protocol_canonical_sha256"])):
        raise ValueError("decision snapshot is not bound to current protocol")
    refs={}
    for j,design in enumerate(source["study"]["versions"][0]["studyDesigns"]):
        for i,activity in enumerate(design["activities"]):
            aid=activity["id"]
            if aid in refs:
                raise ValueError("duplicate activity identity across source designs")
            refs[aid]={f"/study/versions/0/studyDesigns/{j}/activities/{i}"}
    for row in ledger["obligations"]:
        refs.setdefault(row["activity_id"],set()).update(row["evidence"])
    approvals={}
    for row in snapshot["decisions"]:
        aid=row.get("activity_id")
        forms=row.get("forms")
        state=row.get("state")
        if (aid not in refs or aid in approvals or not isinstance(forms,list) or
            not all(map(_text,forms)) or len(forms)!=len(set(forms)) or
            state not in ("approved","rejected","pending")):
            raise ValueError("invalid activity decision")
        approvals[aid]=None
        if state=="approved":
            citations=row.get("source_refs")
            if (not all(_text(row.get(k)) for k in ("reviewer","reason","proposal_sha256")) or
                type(row.get("revision")) is not int or row["revision"]<1 or
                not isinstance(citations,list) or not citations or not set(citations)<=refs[aid]):
                raise ValueError("approval is missing a scoped authenticated decision record")
            approvals[aid]=set(forms)
    return approvals


def _row_reviews(snapshot, pin, build_id, assessed):
    if (_hash(snapshot)!=pin or snapshot.get("schema")!="artifact-row-snapshot/1"
        or snapshot.get("build_id")!=build_id):
        raise ValueError("row approval snapshot is stale or unbound")
    authorized=set()
    for row in snapshot["rows"]:
        key=row.get("family"),row.get("row_id")
        if (key in authorized or key not in assessed or not _text(row.get("reviewer")) or
            row.get("binding")!=assessed[key]["binding"]):
            raise ValueError("duplicated or unbound row approval")
        authorized.add(key)
    return authorized


def generate_reviewed_artifacts(source, build, snapshot, *, snapshot_sha256,
                                row_approvals, row_approvals_sha256):
    """Return eight reviewed design families plus unresolved work, never draft rows.

    The current build and each snapshot are bound independently. Form approval is
    necessary for eCRF/CDASH but cannot approve other families or an item by itself.
    """
    current=load_protocol(source)
    env=_envelope(build);ledger=env["ledger"]
    if ledger!=current:
        raise ValueError("build must use the freshly ingested current protocol")
    forms=_activity_reviews(snapshot,current,source,snapshot_sha256)
    build_id=_hash(env)
    assessed=_assess(env,build_id)
    authorized=_row_reviews(row_approvals,row_approvals_sha256,build_id,assessed)
    obligations={r["id"]:r for r in ledger["obligations"]}
    allowed=set()
    deferred={}
    for key,item in assessed.items():
        row=item["preview"]
        family=key[0]
        if key not in authorized:
            deferred[key]="ROW_REVIEW_REQUIRED"
        elif item["blockers"] or row.get("proposal_only") or row.get("contains_proposals"):
            deferred[key]="ROW_EVIDENCE_UNRESOLVED"
        elif any(r not in obligations for r in row.get("obligation_ids",[])):
            deferred[key]="ROW_EVIDENCE_UNRESOLVED"
        elif any(forms.get(obligations[r]["activity_id"]) is None for r in row.get("obligation_ids",[])):
            deferred[key]="ACTIVITY_REVIEW_REQUIRED"
        elif family in {"ecrf","cdash"} and not all(
            row.get("form_oid") in forms[obligations[r]["activity_id"]]
            for r in row.get("obligation_ids",[])
        ):
            deferred[key]="FORM_REVIEW_REQUIRED"
        elif family in {"ecrf","cdash"} and not row.get("obligation_ids"):
            deferred[key]="ROW_EVIDENCE_UNRESOLVED"
        else:
            allowed.add(key)
    # A projection must retain all its originally bound contributors, not a
    # convenient filtered subset. Iterate so any transitive removal propagates.
    while True:
        blocked={k for k in allowed if any(tuple(c) not in allowed for c in assessed[k]["contributors"])}
        if not blocked:break
        allowed-=blocked
        deferred.update({k:"UPSTREAM_ROW_REVIEW_REQUIRED" for k in blocked})
    out={k:[] for k in FAMILIES}
    for key in sorted(allowed):
        row=deepcopy(assessed[key]["preview"])
        row["review_state"]="approved_design_snapshot"
        out[key[0]].append(row)
    from .reviewed_links import derive
    links=derive(source,current,env["library"],snapshot,forms)
    return dict(reviewed_links=links,schema="reviewed-design/1",study=ledger["study_id"],version=ledger["version"],
                build_id=build_id,source_sha256=ledger["protocol_canonical_sha256"],
                decision_snapshot_sha256=snapshot_sha256,row_approvals_sha256=row_approvals_sha256,
                clinical_approval=False,artifacts=out,unresolved=[
                    dict(family=k[0],row_id=k[1],code=v) for k,v in sorted(deferred.items())])
