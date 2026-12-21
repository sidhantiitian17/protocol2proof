"""Source-bound form fingerprints. They can recommend a form, never select a data item."""
import re
from collections import defaultdict
from .candidates import _phrase, _TYPES

# Operational properties recur across many forms even when the local catalogue is sparse.
_ADMIN = frozenset("date time visit assessment status performed collected recorded done reason identifier participant subject form number consent missing study required signature completed collection sample result unit method test specified other".split())


def direct_title(ob, row):
    """Only the whole inflected multiword title, not an arbitrary mention or substring."""
    title=tuple(_phrase(row.get("form_name")).split())
    if len(title)<2 or not set(title)-_ADMIN: return False
    for name in (ob.get("concept"),ob.get("activity_name")):
        seq=tuple(_phrase(name).split())
        if seq and seq[-1] in {"assessment","review","measurement"}: seq=seq[:-1]
        if seq==title: return True
        if seq and seq[:-1]==title[:-1] and (title[-1]==seq[-1]+"s" or seq[-1]==title[-1]+"s"):
            return True
    return False


def _properties(ob):
    grouped=defaultdict(list)
    for p in ob.get("concept_properties") or ():
        if not isinstance(p,dict) or p.get("enabled") is not True or not p.get("id") or not p.get("evidence"): continue
        label=_phrase(p.get("label"))
        if len(label.split())<2 or not set(label.split())-_ADMIN: continue
        if label.startswith(("date of ","time of ","reason ","was ","were ","did ","is ","are ")): continue
        kind=_TYPES.get(_phrase(p.get("datatype")))
        if kind: grouped[label,kind].append(p)
    return {k:v[0] for k,v in grouped.items() if len(v)==1}


def fingerprint(ob, compatible_rows):
    domain=_phrase(ob.get("domain")); props=_properties(ob)
    if not domain or len(props)<2: return None,None
    hits=defaultdict(list)
    for c in compatible_rows:
        if domain!=_phrase(c.get("form_domain")) or c.get("acquisition_role")=="derived_read_only": continue
        sig=(_phrase(c.get("concept")),_TYPES.get(_phrase(c.get("data_type_raw"))))
        cell=(c.get("field_metadata_evidence") or {}).get("data_type_raw")
        if sig in props and c.get("id") and c.get("field_oid") and cell: hits[sig].append((c,cell))
    forms=defaultdict(list)
    for sig,rows in hits.items():
        if len(rows)!=1: continue  # both a unique form and an unambiguous original field row
        c,cell=rows[0];p=props[sig]
        forms[c["form_oid"]].append((c,dict(property_id=p["id"],property_evidence=sorted(p["evidence"]),
            field_oid=c["field_oid"],library_id=c["id"],field_evidence=sorted(c["evidence"]),datatype_evidence=cell)))
    winners=[pairs for pairs in forms.values() if len({p["property_id"] for c,p in pairs})>=2 and
             len({p["field_oid"] for c,p in pairs})>=2]
    if len(winners)!=1: return None,None
    pairs=sorted(winners[0],key=lambda x:(x[1]["property_id"],x[1]["field_oid"]))
    c=pairs[0][0];w=[v for _,v in pairs]
    hint=dict(form_oid=c["form_oid"],form_name=c["form_name"],
              rank_basis="unique collection of same-domain typed source properties; form proposal only",
              shared_terms=[],property_witnesses=w,evidence=sorted(c["evidence"]),
              query_support=sorted({r for v in w for r in v["property_evidence"]}))
    suggestion=dict(c,evidence=sorted({r for v in w for r in v["field_evidence"]}))
    return hint,suggestion


def valid_witnesses(hint,ob,records):
    """Check each recorded source -> catalogue edge, not just membership in the same form."""
    from .provenance import scope_matches
    witnesses=hint.get("property_witnesses")
    if not isinstance(witnesses,list) or len(witnesses)<2: return False
    used_ids,used_fields,used_labels=set(),set(),set()
    for w in witnesses:
        if not isinstance(w,dict): return False
        props=[p for p in ob.get("concept_properties") or [] if isinstance(p,dict) and
               p.get("id")==w.get("property_id") and p.get("enabled") is True and p.get("evidence") and
               sorted(p["evidence"])==w.get("property_evidence")]
        if len(props)!=1: return False
        p=props[0];label=_phrase(p.get("label"));kind=_TYPES.get(_phrase(p.get("datatype")))
        form=hint.get("form_oid")
        matched=[r for refs,cell,r in records.get(form,[]) if refs and cell and
                 r.get("id")==w.get("library_id") and r.get("field_oid")==w.get("field_oid") and
                 sorted(refs)==w.get("field_evidence") and cell==w.get("datatype_evidence") and
                 r.get("acquisition_role")!="derived_read_only" and _phrase(r.get("form_domain"))==_phrase(ob.get("domain")) and
                 kind and _TYPES.get(_phrase(r.get("data_type_raw")))==kind and
                 label and _phrase(r.get("concept"))==label and scope_matches(ob,r)]
        if len(matched)!=1: return False
        i,j=p["id"],matched[0]["field_oid"]
        if i in used_ids or j in used_fields or label in used_labels: return False
        used_ids.add(i); used_fields.add(j); used_labels.add(label)
    return True
