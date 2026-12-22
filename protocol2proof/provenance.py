"""Local evidence coordinates. A position is not an entity, and neither is an approval."""
import hashlib
import json
import re


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def _resolve(raw,pointer):
    node, address = raw, []
    for part in pointer[1:].split("/"):
        if re.search(r"~(?![01])",part): raise ValueError("Invalid pointer escape")
        key = part.replace("~1","/").replace("~0","~")
        if isinstance(node,dict):
            node=node[key]
            address.append(("key",key))
        elif isinstance(node,list) and re.fullmatch(r"0|[1-9][0-9]*",key) and len(key)<=len(str(len(node))):
            node=node[int(key)]
            ident = node.get("id") if isinstance(node,dict) else None
            # Never erase an ordinal unless the selected source object actually has an identity.
            address.append(("id",ident) if isinstance(ident,str) and ident else ("index",key))
        else: raise ValueError("Unresolved pointer")
    return address,node


def evidence_refs(value):
    if isinstance(value,dict):
        for key,v in value.items():
            if key in {"evidence","route_evidence"} and isinstance(v,list):
                yield from (s for s in v if isinstance(s,str) and s.startswith("/"))
            else: yield from evidence_refs(v)
    elif isinstance(value,list):
        for v in value: yield from evidence_refs(v)


def witness(raw,ref):
    try: address,node=_resolve(raw,ref)
    except (IndexError, KeyError, TypeError, ValueError): return None
    return _hash([address,node])


def witnesses(raw,obligations):
    return {p:witness(raw,p) for p in sorted(set(evidence_refs(obligations)))}


def semantic_snapshot(ob, index):
    """Only rewrite a citation for which an exact owner+value witness exists."""
    def normalized(node):
        if isinstance(node,list): return [normalized(v) for v in node]
        if isinstance(node,dict):
            return {k:(sorted(index.get(p) or p for p in v) if
                       k in {"evidence","route_evidence"} and isinstance(v,list) and
                       all(isinstance(p,str) for p in v) else normalized(v)) for k,v in node.items()}
        return node
    return _hash(normalized(ob))


def owner_issues(ob,raw,index,cache):
    for ref in set(evidence_refs(ob)):
        if ref not in cache:
            cache[ref]=witness(raw,ref)
        if ref in index and index[ref]!=cache[ref]:
            yield ref
            continue
        if ref not in (ob.get("evidence") or []): continue
        kind=ref.rsplit("/",2)[-2] if ref.count("/")>=2 else ""
        field={"activities":"activity_id","biomedicalConcepts":"concept_id"}.get(kind)
        if field:
            try: _,obj=_resolve(raw,ref)
            except (IndexError,KeyError,TypeError,ValueError): continue
            if not isinstance(obj,dict) or obj.get("id")!=ob.get(field):
                yield ref


def value_issues(ob,raw):
    """Compare direct declared facts with the selected objects, not another derived row."""
    from .ingest import _declared_facets, ACTIVITY_FACETS, CONCEPT_FACETS
    expected_facets = {}
    first_owner = None
    for ref in ob.get("evidence",[]):
        if not isinstance(ref,str) or not ref.startswith("/"): continue
        kind=ref.rsplit("/",2)[-2] if ref.count("/")>=2 else ""
        if kind not in {"activities","biomedicalConcepts","encounters"}: continue
        try: _,obj=_resolve(raw,ref)
        except (IndexError,KeyError,TypeError,ValueError): continue
        if not isinstance(obj,dict): continue
        label=obj.get("label") or obj.get("name")
        if kind=="activities" and obj.get("id")==ob.get("activity_id"):
            facts={"activity_name":label,"description":obj.get("description")}
            exts={"source":"dataSource"}
            expected_facets.update(_declared_facets(obj,ref,ACTIVITY_FACETS))
            first_owner = first_owner or ref
        elif kind=="biomedicalConcepts" and obj.get("id")==ob.get("concept_id"):
            facts={"concept":label}
            expected_facets.update(_declared_facets(obj,ref,CONCEPT_FACETS))
            first_owner = first_owner or ref
            exts={"unit":"protocolUnit","specimen":"specimen","test_code":"proposedTestCode","domain":"targetSdtmDomain"}
        elif kind=="encounters" and obj.get("id")==ob.get("encounter_id"):
            facts={"visit_label":label,"timing_description":obj.get("description")}; exts={}
        else: continue
        for field,suffix in exts.items():
            values=[a.get("valueString") for a in obj.get("extensionAttributes",[])
                    if isinstance(a,dict) and a.get("url")=="https://nest3.0/usdm-ext/"+suffix]
            facts[field]=values[0] if len(values)==1 else None
        for field,expected in facts.items():
            if ob.get(field)!=expected: yield ref,field

    if ob.get("source_facets",{}) != expected_facets:
        yield first_owner or "/study", "source_facets"


def scope_matches(ob,item):
    """Verify the cited field against this obligation, independent of candidate ranking."""
    from .scope_schema import supported_scope_keys
    from .field_visit_rule import visit_compatible
    if not supported_scope_keys(item) or not visit_compatible(ob,item): return False
    exact={"activity_id","concept_id","encounter_id","design_id","timeline_id","instance_id"}
    for k in (*exact,"visit_label","condition","target_day","crosswalk_obligation_id"):
        value=item.get(k)
        if k not in item: continue
        if value is None: return False
        target=ob.get("id" if k=="crosswalk_obligation_id" else k)
        if k in {"condition","visit_label"} and isinstance(target,str) and isinstance(value,str):
            if " ".join(target.split()).casefold()==" ".join(value.split()).casefold(): continue
        if type(target)!=type(value) or target!=value or value=="": return False
    if "encounter_ids" in item:
        allowed=item["encounter_ids"]
        if not isinstance(allowed,list) or not all(isinstance(v,str) and v.strip() for v in allowed) or ob.get("encounter_id") not in allowed:
            return False
    return True
