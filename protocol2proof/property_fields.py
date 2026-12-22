"""Retrieve child-property/item pairs for a reviewer. This module cannot create a crosswalk."""
from .scope_schema import collectable_role

from collections import Counter, defaultdict
import re
from .candidates import _phrase, _TYPES, sourced_aliases, excluded_activity, alternatives_in_scope
from .semantic_forms import _ADMIN
from .scope_schema import study_scope_matches

def exact(label):
    """Do not erase +/- signs, comparison operators, slash or units while matching."""
    return " ".join(label.casefold().strip().removesuffix("?").split()) if isinstance(label,str) else ""

def informative(label):
    words=_phrase(label).split()
    return len(words)>=2 and bool(set(words)-_ADMIN) and not _phrase(label).startswith(
        ("date of ","time of ","reason ","is ","was ","did ","were ","are "))

def field_index(library,ledger):
    from .crosswalk_prep import _refs, _hash
    items=library.get("collection",()); idx=defaultdict(list); files=library.get("files",{})
    key=lambda r:(r.get("form_oid"),r.get("field_oid"))
    in_study=[r for r in items if study_scope_matches(r,ledger)]
    counts=Counter(map(key,in_study))
    for r in in_study:
        f,i=key(r);typ=_TYPES.get(_phrase(r.get("data_type_raw")))
        if not (f and i and r.get("id") and counts[(f,i)]==1 and typ): continue
        if str(r.get("route") or "").casefold() not in ("both","edc") or not collectable_role(r): continue
        refs=_refs(r,files); meta=r.get("field_metadata_evidence",{})
        dtype=_refs({"evidence":[meta.get("data_type_raw")]},files)
        if not refs or not dtype: continue
        labels=[(r.get("concept"),"short label",[])];question=(r.get("source_cells") or {}).get("Question Text")
        qref=_refs({"evidence":[question]},files)
        if qref: labels.append((r.get("question"),"question text",qref))
        for lab,basis,ptr in labels:
            if informative(lab):
                idx[(exact(lab),typ)].append((r,basis,refs+dtype+ptr,_hash(r)))
    return idx

def _context(ob,r):
    title=exact(r.get("form_name"));keys={exact(k) for k in re.split(r"[;,|]",r.get("form_keywords") or "")}
    labels=[("concept",ob.get("concept")),("activity",ob.get("activity_name"))]
    labels += [("cited concept synonym",a["label"]) for a in sourced_aliases(ob)]
    for role,label in labels:
        v=exact(label)
        if informative(label) and (v==title or v in keys):
            return role+" matches full form title or declared alias"
    return None

def _constraints(p,r,ob,lib):
    """Only compare exact declarations. Do not interpret a codelist ID as a unit."""
    from .crosswalk_prep import _vocabulary
    why=[]
    for k in ("specimen","unit","test_code"):
        if r.get(k) is not None and p.get(k) is None and ob.get(k) is None: return None
        vals=[v for v in (p.get(k),ob.get(k),r.get(k)) if v is not None]
        if vals and any(v!=vals[0] for v in vals): return None
        if r.get(k) is not None and len(vals)>1: why.append("matching "+k)
    raw=r.get("codelist_unit_raw")
    if raw and (_TYPES.get(_phrase(p.get("datatype"))) in {"integer","real"}) and (p.get("unit") or ob.get("unit")):
        if raw!=(p.get("unit") or ob.get("unit")): return None
        why.append("matching declared unit")
    if p.get("response_codes") or _TYPES.get(_phrase(p.get("datatype")))=="codelist":
        responses=[x for x in p.get("response_codes",[]) if x.get("enabled") is True]
        if not responses: return None
        source=set()
        for x in responses:
            c=x.get("code") or {}
            if not (c.get("usable") and c.get("evidence") and c.get("code") and c.get("label")): return None
            source.add((c["code"],c["label"]))
        ref=r.get("field_metadata_evidence",{}).get("codelist_unit_raw")
        vs=_vocabulary(lib,"collection",raw,ref)
        if vs["state"]!="resolved" or source!={(v["code"],v["decode"]) for v in vs["terms"]}: return None
        why.append("matching declared code/decode pairs")
    return why

def property_fields(ob,lib,index):
    from .crosswalk_prep import _compatible
    if ob.get("route") not in ("EDC","both") or not ob.get("domain") or not ob.get("evidence") or excluded_activity(ob) or alternatives_in_scope(ob): return []
    props=[p for p in ob.get("concept_properties",[]) if isinstance(p,dict)]
    ids=Counter(p.get("id") for p in props); edges={}
    for p in props:
        pid=p.get("id")
        if not pid or ids[pid]!=1 or p.get("enabled") is not True or not p.get("evidence"): continue
        names=[(p.get("label"),"property label"),(p.get("name"),"declared property name")]
        for n,where in names:
            if not informative(n): continue
            for r,matched,evidence,digest in index.get((exact(n),_TYPES.get(_phrase(p.get("datatype")))),()):
                if _phrase(r.get("form_domain"))!=_phrase(ob["domain"]) or not _compatible(ob,r): continue
                if r.get("domain") and _phrase(r["domain"])!=_phrase(ob["domain"]): continue
                why=_constraints(p,r,ob,lib)
                if why is None: continue
                key=pid,r["form_oid"],r["field_oid"]
                if key in edges: continue
                context=_context(ob,r)
                edges[key]=(context,dict(property_id=pid,property_label=p.get("label"),property_evidence=p["evidence"],
                    form_oid=r["form_oid"],field_oid=r["field_oid"],field_label=r.get("concept"),
                    component_id=r["id"],component_sha256=digest,evidence=evidence,
                    rank_score=4+2*bool(context)+len(why),basis=[where+" exactly matches "+matched,
                        "compatible datatype","matching domain"]+why,importable=False))
    # The same child must not corroborate itself; tied form fingerprints are not corroboration.
    claims=Counter((f,i) for p,f,i in edges)
    edges={key:edge for key,edge in edges.items() if claims[key[1:]]==1}
    pairs=defaultdict(list)
    for (p,f,i),(_,e) in edges.items(): pairs[f].append((p,i,_phrase(e["property_label"])))
    strong=[f for f,a in pairs.items() if all(len({v[j] for v in a})>=2 for j in range(3))]
    out=[]
    for (p,f,i),(ctx,e) in edges.items():
        if not ctx and strong!=[f]: continue
        e["basis"].append(ctx or "two distinct same-domain typed properties corroborate one form")
        out.append(e)
    return sorted(out,key=lambda e:(-e["rank_score"],e["property_id"],e["form_oid"],e["field_oid"]))
