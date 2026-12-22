"""Source-bound form fingerprints. They can recommend a form, never select a data item."""
from .scope_schema import collectable_role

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
        if domain!=_phrase(c.get("form_domain")) or not collectable_role(c): continue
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
                 collectable_role(r) and _phrase(r.get("form_domain"))==_phrase(ob.get("domain")) and
                 kind and _TYPES.get(_phrase(r.get("data_type_raw")))==kind and
                 label and _phrase(r.get("concept"))==label and scope_matches(ob,r)]
        if len(matched)!=1: return False
        i,j=p["id"],matched[0]["field_oid"]
        if i in used_ids or j in used_fields or label in used_labels: return False
        used_ids.add(i); used_fields.add(j); used_labels.add(label)
    return True


# These terms recur across forms and do not establish a particular clinical concept.
_WEAK = _ADMIN | frozenset("therapy medication drug medical health procedure treatment examination measurement baseline clinical study protocol disease safety follow history activity event specimen status severity abnormal response patient concentration test screening sample exposure normal outcome local prior central additional efficacy pharmacology parameter reference range normal upper lower limit limits value values numeric results units serum plasma high low standard minimum maximum lower upper threshold qualitative quantitative finding".split())


def typed_review_identity(ob, compatible_field_rows, form_identity_rows=None):
    """Review only: two independent witnesses, neither alone is sufficient.

    Caller supplies all scope-compatible fields or a field-signature index hit set
    AND all eligible form representatives. Alias uniqueness is never inferred from
    the narrower property hit set. No reference labels, generated IDs, field
    assignment, clinical approval or inferred encounter are accepted as inputs.
    """
    from .candidates import _catalogue_phrases, _word_sequence, alternatives_in_scope
    from .source_identity import _CONTRAST
    from .collection import _compatible_proposal

    domain=_phrase(ob.get("domain"))
    if (not domain or domain in {"c17649","unknown","n a"} or _phrase(ob.get("route")) not in {"edc","both"}
            or not ob.get("evidence") or alternatives_in_scope(ob)): return None
    names=[ob.get(k) or "" for k in ("concept","activity_name")]
    if any(_CONTRAST.search(v) for v in names + [ob.get("condition") or "",ob.get("description") or ""]):
        return None
    keys={w for v in names for w in _word_sequence(v) if w.isalpha() and len(w)>=5 and w not in _WEAK}
    props={sig:p for sig,p in _properties(ob).items() if sig[1] not in {"date","time","datetime"}}
    if not keys or not props: return None
    rows=list(compatible_field_rows)
    def compatible(r):
        return _phrase(r.get("form_domain"))==domain and _compatible_proposal(ob,r)
    owners=defaultdict(set); keyword_refs=defaultdict(set)
    for r in rows if form_identity_rows is None else form_identity_rows:
        if not compatible(r): continue
        for text in _catalogue_phrases("",r.get("form_keywords")):
            seq=_word_sequence(text)
            if len(seq)==1 and seq[0] in keys:
                owners[seq[0]].add(r["form_oid"])
                keyword_refs[seq[0],r["form_oid"]].update(r["evidence"])
    forms=defaultdict(set)
    for kw,ids in owners.items():
        if len(ids)==1: forms[next(iter(ids))].add(kw)
    if not forms: return None
    hits=defaultdict(lambda:defaultdict(list))
    for r in rows:
        oid=r.get("form_oid")
        if oid not in forms or not compatible(r) or not r.get("field_oid") or not r.get("id"):continue
        sig=(_phrase(r.get("concept")), _TYPES.get(_phrase(r.get("data_type_raw"))))
        cell=(r.get("field_metadata_evidence") or {}).get("data_type_raw")
        if sig in props and isinstance(cell,str) and cell and set(_word_sequence(sig[0]))-_WEAK:
            hits[oid][sig].append((r,cell))
    # A matching acquisition method, population or sample state is not the
    # measured target. Preserve every meaningful SOURCE-CONCEPT token, and
    # require a distinct literal identity anchor in the form TITLE. A token
    # in some other catalogue keyword is not interchangeable with that title.
    primary=set(_word_sequence(ob.get("concept"))) - {"a","an","the","of","and","assessment","measurement","record","detail"}
    winners={}
    for oid,signatures in hits.items():
        for sig,entries in signatures.items():
            kws=forms[oid]-set(_word_sequence(sig[0]))  # no double counting one echoed concept
            if len(entries)!=1 or not kws:continue
            r,cell=entries[0];prop=props[sig]
            title=set(_word_sequence(r["form_name"]))
            kws={kw for kw in kws if primary<=title|{kw} and (primary & title)-_WEAK-{kw}}
            if not kws:continue
            kw=min(kws)
            w=dict(property_id=prop["id"],property_evidence=sorted(prop["evidence"]),field_oid=r["field_oid"],
                   library_id=r["id"],field_evidence=sorted(r["evidence"]),datatype_evidence=cell)
            winners.setdefault(oid,[]).append((kw,w,r))
    if len(winners)!=1:return None
    oid,proofs=next(iter(winners.items()))
    proofs.sort(key=lambda t:(t[0],t[1]["property_id"],t[1]["library_id"]))
    kw,_,row=proofs[0];ws=[w for k,w,r in proofs if k==kw]
    return dict(form_oid=oid,form_name=row["form_name"],clinical_signoff=False,review_only=True,
                rank_basis="unique same-domain catalogue keyword and independent typed property; form review only",
                shared_terms=[kw],keyword_witness=dict(keyword=kw,source_evidence=sorted(ob["evidence"]),
                    catalogue_evidence=sorted(keyword_refs[kw,oid])), property_witnesses=ws,
                evidence=sorted(row["evidence"]),
                query_support=sorted(set(ob["evidence"])|{ref for w in ws for ref in w["property_evidence"]}))
