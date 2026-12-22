"""Read-only amendment diagnostics. Neither row reuse nor parity confers an approval."""
from collections import Counter
from .review import _digest, dependencies_for
from .provenance import evidence_refs
from .service import FAMILIES
from .collection import build_collection
from .downstream import build_downstream

_STATES=("added","removed","content_changed","dependency_changed","unchanged","unknown")

def _index(rows):
    indexed={}
    for row in rows:
        rid=row.get("id")
        if not isinstance(rid,str) or not rid or rid in indexed:
            raise ValueError("Missing or duplicate amendment row identity")
        indexed[rid]=row
    return indexed

def _dependency(build,family,row):
    if row is None: return None
    try:
        deps=dependencies_for(build,family,row)
    except ValueError:
        return None
    coords=build["ledger"].get("source_coordinates") or {}
    # Raw protocol object witnesses catch changes in a linked object that did not
    # alter the normalized output. This is conservative; a review is not carried.
    refs=sorted(set(evidence_refs(deps["source"])))
    if any(not coords.get(k) for k in refs): return None
    if build.get("source_binding",{}).get("blockers") or build.get("raw_evidence_issues"): return None
    return _digest([deps,[(k,coords[k]) for k in refs]])

def audit_families(before,after,history=()):
    """Compare outputs by stable family/row keys and verify against a fresh full generation.

    No subset compiler is claimed. Missing dependency witnesses make stability unknown;
    draft rows and read-only review impacts are not clinical reference labels.
    """
    if not before["ledger"].get("study_id") or before["ledger"]["study_id"]!=after["ledger"].get("study_id"):
        raise ValueError("Amendment requires the same study")
    collection=build_collection(after["ledger"],after["library"])
    downstream=build_downstream(after["ledger"],collection,after["library"])
    saved={(v["family"],v["row_id"]) for v in history}
    families={}
    for f in FAMILIES:
        left,right=_index(before["artifacts"][f]),_index(after["artifacts"][f])
        rebuilt=list(collection.get(f,[]))+list(downstream.get(f,[]))
        ref=_digest(rebuilt); target=_digest(after["artifacts"][f])
        rows=[]
        for k in sorted(left.keys()|right.keys()):
            a,b=left.get(k),right.get(k)
            ac,bc=(_digest(v) if v is not None else None for v in (a,b))
            ad,bd=_dependency(before,f,a),_dependency(after,f,b)
            ds="unknown" if ad is None or bd is None else "changed" if ad!=bd else "unchanged"
            state=("added" if a is None else "removed" if b is None else "content_changed" if ac!=bc
                   else "dependency_changed" if ds=="changed" else ds)
            rows.append(dict(id=k,status=state,dependency_state=ds,old_content_sha256=ac,new_content_sha256=bc,
                             old_dependency_sha256=ad,new_dependency_sha256=bd,
                             requires_review=(f,k) in saved and (state!="unchanged" or ref!=target)))
        counts=Counter(r["status"] for r in rows)
        families[f]=dict(rows=rows,counts={k:counts[k] for k in _STATES},full_sha256=ref,
                         target_sha256=target,parity=ref==target)
    return dict(families=families,full_rebuild_parity=all(v["parity"] for v in families.values()),
                basis="Full draft regeneration from normalized target inputs; parity measures compiler consistency, not clinical correctness.",
                approval_transfer=False)

def sponsor_review_impact(before,after):
    """Read-only, exact-build invalidation for local sponsor overlay attestations.

    No matching package for the new version means unknown, not a deleted mapping.
    A new build pin requires re-attestation even if the semantic payload is unchanged.
    """
    from collections import defaultdict
    by_id=defaultdict(list)
    def identity(row):
        return (row.get("obligation_id"),row.get("mapping_id"),row.get("component_id"),row.get("channel"))
    def payload(row):
        return _digest({k:v for k,v in row.items() if k not in {"review_key","local_attestation","review_status"}})
    for row in after.get("rows",[]): by_id[identity(row)].append(row)
    impacts=[]
    for old in before.get("rows",[]):
        event=old.get("local_attestation")
        if not event: continue
        if not before.get("build_id") or event.get("build_id")!=before["build_id"] or not old.get("review_key") or event.get("review_key")!=old["review_key"]:
            raise ValueError("Invalid baseline attestation binding")
        peers=by_id[identity(old)]
        new=peers[0] if len(peers)==1 else None
        state=("unknown" if not after.get("build_id") or after.get("blockers") or len(peers)>1 else
               "removed" if new is None else "changed" if payload(new)!=payload(old) else "unchanged")
        impacts.append(dict(obligation_id=old["obligation_id"],mapping_id=old.get("mapping_id"),component_id=old.get("component_id"),
            status=state,old_content_sha256=payload(old),new_content_sha256=payload(new) if new else None,
            requires_new_attestation=(state!="unchanged" or before["build_id"]!=after.get("build_id")
                                      or old.get("review_key")!=new.get("review_key"))))
    return dict(rows=impacts,old_build_id=before.get("build_id"),new_build_id=after.get("build_id"),
                old_manifest=before.get("source_manifest"),new_manifest=after.get("source_manifest"),approval_transfer=False)
