"""Prepare acquisition and target evidence for human review; never import or approve it."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re

from .crosswalk import SCOPE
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
    if r.get("crosswalk_obligation_id") not in (None,ob["id"]): return False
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

def _indexes(lib):
    """Index once per study, keep separate typed source families."""
    indexes={key:defaultdict(list) for key in ("EDC","vendor","vendor_code","target","domain")}
    for channel,family in (("EDC","collection"),("vendor","vendor_tests")):
        for r in lib.get(family,()):
            if channel=="EDC" and not all(r.get(k) for k in ("form_oid","field_oid")): continue
            if channel=="vendor" and not all(r.get(k) for k in ("dta_id","vendor_code")): continue
            if not r.get("id"): continue
            name=_label(r.get("concept"))
            if _meaningful(name): indexes[channel][name].append(r)
            if channel=="vendor" and _meaningful(r.get("test_code")): indexes["vendor_code"][r["test_code"]].append(r)
    for r in lib.get("sdtm",()):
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
    idx=_indexes(library); files=library.get("files",{}); rows=[]; seen=set(); counts=Counter()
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
                        obligation_sha256=_hash(ob),evidence=cited,candidate_count=len(candidates),
                        candidates=candidates[:5],missing=missing))
    return dict(schema="protocol2proof.crosswalk-prep.v1",study_id=ledger["study_id"],version=ledger["version"],
                scope="candidate_preparation_only",counts={k:counts[k] for k in ("candidate","ambiguous","unresolved",
                "rows_with_target_hints")}|{"rows":len(rows),"evidence_checked":0,"sme_accepted":0}, rows=rows)

def browse_form_fields(library,form_oid,*,query=""):
    """Read fields of one selected form. A form proposal is not a field mapping."""
    if not isinstance(form_oid,str) or not form_oid.strip() or not isinstance(query,str):
        raise ValueError("Expected form OID and text query")
    keys=("form_oid","field_oid","concept","question","cdash_variable","sdtm_target",
          "data_type_raw","codelist_unit_raw","field_metadata_evidence")
    refs=library.get("files",{})
    rows=[]
    for r in library.get("collection",()):
        if r.get("form_oid")!=form_oid or not r.get("id") or not r.get("field_oid"): continue
        cited=_refs(r,refs)
        if cited:
            rows.append(dict(component_id=r["id"],component_sha256=_hash(r),evidence=cited,**_select(r,keys)))
    q=_label(query)
    visible=[r for r in rows if not q or any(q in _label(r.get(k)) for k in
                     ("field_oid","concept","question","cdash_variable","sdtm_target"))]
    return dict(scope="dictionary_only",form_oid=form_oid,field_count=len(rows),matched_count=len(visible),
                rows=sorted(visible,key=lambda r:(r["field_oid"],r["component_sha256"])))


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
    if args.form: out=browse_form_fields(lib,args.form,query=args.contains)
    else:
        out=prepare_crosswalk(ledger,lib)
        if args.request: out=draft_request(out,*args.request,candidate_sha256=args.candidate_sha)
        elif args.summary: out={k:v for k,v in out.items() if k!="rows"}
    print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
