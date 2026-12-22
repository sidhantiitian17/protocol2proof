"""Read-only evidence packets. Sharing a packet is never a shared review decision."""
from collections import Counter
import re
from .crosswalk_prep import _hash
from .ingest import _identity
from .property_fields import field_index, property_fields

def select(obj,keys):
    return {k:obj.get(k) for k in keys.split()}

def grouped_queue(ledger,library,*,protocol_sha256):
    """Recompute from server inputs; no client-provided IDs, scores, or evidence packets."""
    if not isinstance(protocol_sha256,str) or not re.fullmatch("[0-9a-f]{64}",protocol_sha256):
        raise ValueError("Original protocol digest required for field packets")
    study,version=ledger["study_id"],ledger["version"]
    idx=field_index(library,ledger);seen=set();groups={};denom=hinted=edges=0
    for ob in ledger["obligations"]:
        oid=ob["id"]
        identity=tuple(ob.get(k) for k in ("design_id","timeline_id","instance_id","activity_id","concept_id"))
        if oid!=_identity(study,*identity) or oid in seen: raise ValueError("Unbound or duplicate obligation identity")
        seen.add(oid)
        if ob.get("route") not in ("EDC","both"): continue
        denom+=1; potential=property_fields(ob,library,idx)
        # Pointers alone (e.g. synthetic fixture shorthand) are not independent library provenance.
        candidates=[c for c in potential if c["evidence"] and all(r.get("source_sha256") for r in c["evidence"])]
        hinted+=bool(candidates);edges+=len(candidates)
        property_counts=Counter(c["property_id"] for c in candidates)
        for c in candidates:
            alternatives=sorted(v["component_sha256"] for v in candidates if v["property_id"]==c["property_id"])
            scope=select(ob,"design_id timeline_id activity_id concept_id route source domain specimen unit test_code condition condition_scopes")
            evidence=select(c,"property_id property_label property_evidence component_sha256 form_oid field_oid field_label evidence basis rank_score")
            group_id=_hash([study,version,protocol_sha256,scope,evidence,alternatives])
            g=groups.setdefault(group_id,dict(group_id=group_id,study_id=study,version=version,
                protocol_sha256=protocol_sha256,library_sha256=sorted({r["source_sha256"] for r in c["evidence"]}),
                scope=scope,candidate=evidence,priority="ambiguous" if property_counts[c["property_id"]]>1 else "unambiguous_hint",
                competing_components=[x for x in alternatives if x!=c["component_sha256"]],importable=False,occurrences=[]))
            g["occurrences"].append(select(ob,"id instance_id encounter_id visit_label condition target_day window_before window_after evidence")|{"obligation_sha256":_hash(ob)})
    for g in groups.values():g["occurrences"].sort(key=lambda x:(x["visit_label"] or "",x["id"]))
    rows=sorted(groups.values(),key=lambda g:(g["priority"]!="ambiguous",-g["candidate"]["rank_score"],g["group_id"]))
    return dict(schema="protocol2proof.field-review-queue.v1",scope="read_only_dictionary_hints",study_id=study,
        version=version,protocol_sha256=protocol_sha256,edc_obligations=denom,with_packet=hinted,without_packet=denom-hinted,
        candidate_occurrences=edges,group_count=len(rows),rows=rows)
