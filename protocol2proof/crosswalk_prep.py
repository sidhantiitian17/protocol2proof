"""Prepare acquisition and target evidence for human review; never import or approve it."""
from .scope_schema import collectable_role

from collections import Counter, defaultdict
from hashlib import sha256
import json
import re

from .crosswalk import SCOPE
from .scope_schema import supported_scope_keys, study_scope_matches
from .provenance import scope_matches
from .candidates import excluded_activity, alternatives_in_scope

def _hash(obj):
    return sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def _label(s):
    return " ".join(s.casefold().split()) if isinstance(s,str) else ""

def _meaningful(value):
    return _label(value) not in {"","c17649","unk","unknown","n/a","na","unspecified","other"}

def _refs(row, files):
    refs=[]
    for ptr in row.get("evidence") or ():
        if not isinstance(ptr,str): continue
        name,sep,location=ptr.partition("#")
        if sep and location and re.fullmatch("[0-9a-f]{64}",str(files.get(name,""))):
            refs.append({"pointer":ptr,"source_sha256":files[name]})
        elif ptr.startswith("fixture:") and not files:
            refs.append({"pointer":ptr,"source_sha256":None})
    return refs

def _select(row,keys):
    return {k:row.get(k) for k in keys}

# Units and coded values are case sensitive. No unit conversion, synonym expansion,
# text extraction from freeform where-clauses, or inference of study-level authority.
_SCOPE = ("unit","specimen","domain","test_code","encounter_id","condition","target_day",
          "activity_id","concept_id","design_id","timeline_id","instance_id","visit_label")
def _compatible(ob,r):
    if not supported_scope_keys(r) or not scope_matches(ob,r): return False
    for k in _SCOPE:
        val=r.get(k)
        if val is not None and ob.get(k) is not None and val!=ob[k]: return False
        if k not in ("unit","specimen","test_code","domain") and val is not None and ob.get(k) is None:
            return False
    return True

def _where_matches(r,ob):
    d,c=ob.get("domain"),ob.get("test_code")
    return isinstance(d,str) and isinstance(c,str) and re.fullmatch(
        r'\s*'+re.escape(d)+r'TESTCD\s+(?:EQ|=)\s+"'+re.escape(c)+r'"\s*',str(r.get("where") or "")) is not None

def _indexes(lib,ledger):
    """Index once per study, keep separate typed source families."""
    indexes={key:defaultdict(list) for key in ("EDC","vendor","vendor_code","target","domain")}
    for channel,family in (("EDC","collection"),("vendor","vendor_tests")):
        for r in lib.get(family,()):
            if not study_scope_matches(r,ledger): continue
            if channel=="EDC" and not all(r.get(k) for k in ("form_oid","field_oid")): continue
            if channel=="vendor" and not all(r.get(k) for k in ("dta_id","vendor_code")): continue
            if not r.get("id"): continue
            name=_label(r.get("concept"))
            if _meaningful(name): indexes[channel][name].append(r)
            if channel=="vendor" and _meaningful(r.get("test_code")): indexes["vendor_code"][r["test_code"]].append(r)
    for r in lib.get("sdtm",()):
        if not study_scope_matches(r,ledger): continue
        if r.get("domain") and r.get("variable"):
            indexes["target"][(r["domain"],r["variable"])].append(r)
            indexes["domain"][r["domain"]].append(r)
    return indexes

def _target_rows(channel,component,ob,idx,files):
    if channel=="EDC":
        raw=component.get("sdtm_target") or ""
        if not isinstance(raw,str) or raw.count(".")!=1: return []
        d,v=raw.split(".")
        rows=idx["target"].get((d,v),()) if d==ob.get("domain") else ()
    else:
        rows=idx["domain"].get(ob.get("domain"),())
    out=[]
    for r in rows:
        if not _compatible(ob,r): continue
        if (channel=="vendor" or r.get("where")) and not _where_matches(r,ob): continue
        evidence=_refs(r,files)
        if evidence:
            out.append(dict(target=r["domain"]+"."+r["variable"],where=r.get("where"),label=r.get("label"),
                            evidence=evidence,basis="dictionary_metadata_only"))
    return sorted(out,key=lambda r:(r["target"],r["where"] or "",r["evidence"][0]["pointer"]))

def _components(channel,ob,idx,files):
    name=_label(ob.get("concept"))
    named=idx[channel].get(name,())
    coded=(idx["vendor_code"].get(ob.get("test_code"),()) if channel=="vendor" else ())
    # A registration may appear in both indices. Distinct source rows must not collapse.
    pool={id(r):r for r in (*named,*coded)}
    found=[]
    keys=(("form_oid","field_oid","question","cdash_variable","sdtm_target","data_type_raw","codelist_unit_raw")
          if channel=="EDC" else ("dta_id","vendor_code","test_code","source","specimen","unit","domain"))
    for r in pool.values():
        evidence=_refs(r,files)
        if not evidence or not _compatible(ob,r): continue
        if channel=="EDC" and not collectable_role(r): continue
        if r.get("domain") and ob.get("domain")!=r["domain"]: continue
        matches=[]
        if name and name==_label(r.get("concept")): matches.append("exact_concept_label")
        if channel=="vendor" and _meaningful(ob.get("test_code")) and ob["test_code"]==r.get("test_code"):
            matches.append("registered_test_code")
        if not matches: continue
        missing=[k for k in ("source","specimen","unit","domain","test_code")
                 if not ob.get(k) or not r.get(k) or ob.get(k)!=r.get(k)]
        if "exact_concept_label" not in matches: missing.append("concept")
        found.append(dict(component_id=r["id"],component_sha256=_hash(r),
              kind="form_item" if channel=="EDC" else "registered_assay",metadata=_select(r,keys),
              concept_label=r.get("concept"),basis=matches,unconfirmed=missing,evidence=evidence,
              targets=_target_rows(channel,r,ob,idx,files)))
    return sorted(found,key=lambda c:(-len(c["basis"]),len(c["unconfirmed"]),str(c["component_id"]),c["component_sha256"]))

def prepare_crosswalk(ledger,library):
    """JSON-ready study-specific queues. A dictionary match is not a reviewed chain.

    Cited workbook rows must resolve to a digest in the normalized library file manifest.
    Synthetic fixture citations are permitted only for a library without a file manifest.
    Up to five acquisition candidates shown; exact count retained separately.
    """
    from .property_fields import field_index, property_fields
    fields=field_index(library,ledger)
    idx=_indexes(library,ledger); files=library.get("files",{}); rows=[]; seen=set(); counts=Counter()
    for ob in ledger["obligations"]:
        if not ob.get("id") or ob["id"] in seen: raise ValueError("Missing or duplicate obligation identity")
        seen.add(ob["id"])
        channels={"both":("EDC","vendor"),"EDC":("EDC",),"vendor":("vendor",)}.get(ob.get("route"),("unknown",))
        for channel in channels:
            missing=["RELEASED_MAPPING_SPEC","PINNED_STANDARDS_AND_CT","AUTHORIZED_REVIEW"]
            cited=[v for v in ob.get("evidence") or () if isinstance(v,str) and v.strip()]
            if channel=="unknown": missing.append("RESOLVE_ROUTE")
            if not cited: missing.append("CITE_OBLIGATION")
            if excluded_activity(ob) or alternatives_in_scope(ob): missing.append("RESOLVE_ACTIVITY_SCOPE")
            candidates=(_components(channel,ob,idx,files) if len(missing)==3 else [])
            state="ambiguous" if len(candidates)>1 else ("candidate" if candidates else "unresolved")
            if not candidates: missing.append("IDENTIFY_ACQUISITION")
            if len(candidates)>1: missing.append("DISAMBIGUATE_ACQUISITION")
            if not any(c["targets"] for c in candidates): missing.append("IDENTIFY_SDTM_TARGET")
            counts[state]+=1
            counts["rows_with_target_hints"]+=bool(any(c["targets"] for c in candidates))
            rows.append(dict(obligation_id=ob["id"],channel=channel,state=state,scope=_select(ob,SCOPE),
                        protocol_canonical_sha256=ledger.get("protocol_canonical_sha256"),
                        obligation_sha256=_hash(ob),evidence=cited,candidate_count=len(candidates),
                        candidates=candidates[:5],missing=missing,
                        property_field_candidates=property_fields(ob,library,fields) if channel=="EDC" else []))
    return dict(schema="protocol2proof.crosswalk-prep.v1",study_id=ledger["study_id"],version=ledger["version"],
                scope="candidate_preparation_only",counts={k:counts[k] for k in ("candidate","ambiguous","unresolved",
                "rows_with_target_hints")}|{"rows":len(rows),"evidence_checked":0,"sme_accepted":0}, rows=rows)

def browse_form_fields(library,form_oid,*,query="",ledger=None):
    """Read fields of one selected form. A form proposal is not a field mapping."""
    if not isinstance(form_oid,str) or not form_oid.strip() or not isinstance(query,str):
        raise ValueError("Expected form OID and text query")
    keys=("form_oid","field_oid","concept","question","cdash_variable","sdtm_target",
          "data_type_raw","codelist_unit_raw","field_metadata_evidence","acquisition_role")
    refs=library.get("files",{})
    rows=[]
    for r in library.get("collection",()):
        if not study_scope_matches(r,ledger or {}): continue
        if r.get("form_oid")!=form_oid or not r.get("id") or not r.get("field_oid"): continue
        cited=_refs(r,refs)
        if cited:
            rows.append(dict(component_id=r["id"],component_sha256=_hash(r),evidence=cited,**_select(r,keys)))
    q=_label(query)
    visible=[r for r in rows if not q or any(q in _label(r.get(k)) for k in
                     ("field_oid","concept","question","cdash_variable","sdtm_target"))]
    return dict(scope="dictionary_only",form_oid=form_oid,field_count=len(rows),matched_count=len(visible),
                rows=sorted(visible,key=lambda r:(r["field_oid"],r["component_sha256"])))


def _cell(lib, row, column, value):
    pointer=row.get("source_cells",{}).get(column)
    refs=_refs({"evidence":[pointer]},lib.get("files",{}))
    return {"value":value,"evidence":refs}


def _vocabulary(lib,family,list_id,pointer):
    """A raw unit, unknown ID, uncited term, or ambiguous code is not a codelist."""
    terms=[];codes=set();valid=True
    declared_at=_refs({"evidence":[pointer]},lib.get("files",{}))
    records=lib.get("terminology",{}).get(family,{}).get(list_id,[]) if isinstance(list_id,str) else []
    for row in records:
        code,decode=row.get("code"),row.get("decode")
        evidence=_refs(row,lib.get("files",{}))
        key=(type(code).__name__,code)
        if type(code) not in (int,float,str) or code=="" or not isinstance(decode,str) or not decode.strip() or not evidence or key in codes:
            valid=False
        codes.add(key)
        terms.append(dict(code=code,decode=decode,evidence=evidence))
    return dict(declaration=list_id,declared_at=declared_at,terms=terms,
                state=("resolved" if declared_at and terms and valid else "not_resolved"))


def _compare_lists(source,target):
    if source["state"]!="resolved" or target["state"]!="resolved":
        return "not_comparable"
    def pairs(vocab):
        return {(type(r["code"]).__name__,r["code"],r["decode"]) for r in vocab["terms"]}
    return "identical_value_pairs_only" if pairs(source)==pairs(target) else "value_pairs_differ"


def field_evidence_packet(library,form_oid,field_oid,*,ledger=None):
    """Source-bound dictionary packet, not a mapping or an assertion of applicability."""
    fields=[r for r in library.get("collection",()) if (r.get("form_oid"),r.get("field_oid"))==(form_oid,field_oid)]
    if len(fields)!=1 or not study_scope_matches(fields[0],ledger or {}): raise ValueError("Field not found or not unique")
    r=fields[0]
    source=_vocabulary(library,"collection",r.get("codelist_unit_raw"),
                       r.get("field_metadata_evidence",{}).get("codelist_unit_raw"))
    targets=[]
    for x in library.get("sdtm",()):
        if not study_scope_matches(x,ledger or {}): continue
        if not (x.get("domain") and x.get("variable") and r.get("sdtm_target")==x["domain"]+"."+x["variable"]): continue
        target=_vocabulary(library,"sdtm",x.get("terminology_raw"),x.get("source_cells",{}).get("Controlled Terminology"))
        targets.append(dict(variable=r["sdtm_target"],where=x.get("where"),where_evidence=_cell(library,x,"Where Condition",x.get("where"))["evidence"],
                            applicability="not_evaluated",origin_method=_cell(library,x,"Origin / Source / Method / Comment",x.get("origin_method_text")),
                            evidence=_refs(x,library.get("files",{})),terminology=target,comparison=_compare_lists(source,target)))
    return dict(schema="protocol2proof.field-dictionary-evidence.v1",scope="dictionary_only",importable=False,sme_accepted=False,
                form_oid=form_oid,field_oid=field_oid,component_sha256=_hash(r),evidence=_refs(r,library.get("files",{})),
                acquisition_role=r.get("acquisition_role","unspecified"),annotation=_cell(library,r,"Annotation",r.get("annotation_raw")),
                collection_note=_cell(library,r,"Collection rule / note",r.get("collection_note_raw")),source_list=source,targets=targets,
                missing=["STUDY_SPECIFIC_APPLICABILITY","RELEASED_MAPPING_SPEC","AUTHORIZED_REVIEW"])


def draft_request(dossier,obligation_id,channel,*,candidate_sha256=None):
    """Export a blank authority/evidence request, NOT an importable mapping or decision."""
    if dossier.get("scope")!="candidate_preparation_only": raise ValueError("Expected preparation dossier")
    row=next((r for r in dossier["rows"] if (r["obligation_id"],r["channel"])==(obligation_id,channel)),None)
    if row is None: raise ValueError("Unknown obligation and channel")
    selected=None
    if candidate_sha256 is not None:
        matches=[c for c in row["candidates"] if c["component_sha256"]==candidate_sha256]
        if len(matches)!=1: raise ValueError("Unknown, stale, or ambiguous candidate")
        selected=matches[0]
    needed=("component_release_ref","released_mapping_ref","sdtm_target","origin","method",
            "where_or_not_applicable","sdtmig_version","cdashig_version","ct_version","decision_ref")
    return dict(schema="protocol2proof.evidence-request.v1",status="draft_evidence_request",
                importable=False,study_id=dossier["study_id"],version=dossier["version"],
                obligation_id=obligation_id,channel=channel,scope=row["scope"],
                protocol_canonical_sha256=row.get("protocol_canonical_sha256"),
                obligation_sha256=row["obligation_sha256"],protocol_evidence=row["evidence"],
                selected_candidate={k:v for k,v in selected.items() if k!="targets"} if selected else None,
                dictionary_hints=selected["targets"] if selected else [],missing=row["missing"],
                to_supply=dict.fromkeys(needed))


def main(argv=None):
    """Print to stdout only; the operator decides where to save private preparation data."""
    import argparse
    from .service import StudyCatalog
    from . import demo
    from .ingest import load_protocol
    parser=argparse.ArgumentParser(description="Local crosswalk preparation. Outputs can contain private study metadata.")
    parser.add_argument("--kit",help="participant archive on this computer; omit for the synthetic fixture")
    parser.add_argument("--study",default="lantern"); parser.add_argument("--version",default="1")
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--field",nargs=2,metavar=("FORM_OID","FIELD_OID"),help="inspect source and target dictionaries without approving a mapping")
    modes.add_argument("--form",help="browse an exact catalog form OID")
    modes.add_argument("--request",nargs=2,metavar=("OBLIGATION_ID","CHANNEL"),help="prepare one blank evidence request")
    modes.add_argument("--summary",action="store_true",help="emit counts only")
    parser.add_argument("--contains",default="",help="optional field-directory text filter with --form")
    parser.add_argument("--candidate-sha",help="select one exact candidate with --request")
    args=parser.parse_args(argv)
    if args.contains and not args.form: parser.error("--contains requires --form")
    if args.candidate_sha and not args.request: parser.error("--candidate-sha requires --request")
    if args.kit or (args.study,args.version)!=("lantern","1"):
        envelope=StudyCatalog(args.kit).build(args.study,args.version)
        ledger,lib=envelope["ledger"],envelope["library"]
    else:
        ledger,lib=load_protocol(demo.protocol()),demo.library()
    if args.field: out=field_evidence_packet(lib,*args.field,ledger=ledger)
    elif args.form: out=browse_form_fields(lib,args.form,query=args.contains,ledger=ledger)
    else:
        out=prepare_crosswalk(ledger,lib)
        if args.request: out=draft_request(out,*args.request,candidate_sha256=args.candidate_sha)
        elif args.summary: out={k:v for k,v in out.items() if k!="rows"}
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
