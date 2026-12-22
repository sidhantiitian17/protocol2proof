"""Aggressive, explicitly research-only activity/form nominations, never export or approval.

Source: concepts, schedule and metadata in one selected protocol and an independent
catalogue. No reference inputs. Ranked or coverage-based identity is a hypothesis.
"""
from collections import Counter, defaultdict
from math import log, sqrt
import re

from .candidate_scope import permits_edc_review, supplemental_route_refs
from .candidates import alternatives_in_scope, editions
from .collection import _id
from .ingest import _ext, _route, load_protocol
from .recall_matcher import _blocked_scope, _domain, _log_policy, _row_values, _source_graph
from .recall_v2 import _catalogue_fields, _same_type, conditionally_scoped

_COMPONENTS = frozenset({"field_coverage", "lesion_bundle", "lab_route"})
_STOP = frozenset(
    "and the with for record assessment data review details event both arms trial study participant participants "
    "or of in to a an at on date was were is any what did were are which enter form check testing safety".split()
)
_SPELLING = {"haematology":"hematology","haematological":"hematological","tumour":"tumor",
             "tumours":"tumors","randomisation":"randomization","oedema":"edema","haemoglobin":"hemoglobin"}
_SCOPE = re.compile(r"\b(?:no|not|never|without|omit\w*|exclud\w*|instead|versus|vs|either|"
                    r"cancel\w*|discontinued|optional|rather than)\b",re.I)
_EVENT = re.compile(r"\bevent[- ]driven\b|\bcompleted (?:whenever|for (?:every|any))\b",re.I)
_CRITERION = re.compile(r"(?<![\w-])(recist|lugano|cheson)\s*(?:v(?:ersion)?\s*)?(\d+\.\d+|\d{4})\b",re.I)
_ALTERNATIVE_CRITERION = re.compile(r"\b(?:irecist|mrecist|who criteria)\b",re.I)
_VENDOR_LAB = re.compile(r"\b(?:central|external|reference|vendor)\b[^;.]{0,64}\blaborator(?:y|ies)\b",re.I)
_KNOWN_IMAGING = re.compile(r"site imaging\s*;\s*bicr \(external\)",re.I)
_LAB_RESULT = re.compile(r"\b(?:concentration|test results?|analyte values?|assay values?|measurement results?)\b",re.I)
_SCOPED_SUBJECT = (re.compile(r"\b(?:pediatric|paediatric|child(?:ren)?|adolescent)\b",re.I),
                   re.compile(r"\b(?:adult|adults|geriatric)\b",re.I))
_LAB_FORM = re.compile(r"^(?:(?:lab|laboratory) )?(?:sample|specimen) collection(?: tracking| log| details)?$",re.I)
_ADVANCED_THERAPY = re.compile(r"\b(?:gene therapy|gene transfer|cell therapy|oncolytic|viral vector|gene edit\w*)\b",re.I)
_LATE_THERAPY = re.compile(r"\b(?:subsequent|post-study|post-treatment)\b",re.I)
_PRIOR = re.compile(r"\b(?:prior|previous|histor(?:y|ical)|pretreatment|pre-treatment)\b",re.I)


def _words(text):
    out=[]
    for term in re.findall(r"[^\W_]+",(text or "").casefold()):
        term = _SPELLING.get(term,term)
        if len(term)<2 or term in _STOP: continue
        if term.endswith("s") and len(term)>4 and not term.endswith(("ss","is")):term=term[:-1]
        out.append(term)
    return out


def _vectors(catalogue):
    vectors={}
    for oid,row in catalogue.items():
        vector=Counter()
        descriptors = row.get("description") or ""
        if _SCOPE.search(descriptors):
            descriptors=""
        for text,w in ((row["name"],3),(" ".join(sorted(row["keyword_keys"])),2),(descriptors,1)):
            for token in _words(text):vector[token]+=w
        vectors[oid]=vector
    df=Counter(k for v in vectors.values() for k in v)
    idf={w:log(1+len(vectors)/n) for w,n in df.items()}
    norms={oid:sqrt(sum((n*idf[t])**2 for t,n in v.items())) for oid,v in vectors.items()}
    def score(tokens,oid):
        v=vectors[oid]; n=norms[oid]
        return sum(v[t]*idf[t]**2 for t in set(tokens) if t in v)/n if n else 0.0
    return score


def _criterion(values):
    return {(family.casefold(),version) for value in values if isinstance(value,str)
            for family,version in _CRITERION.findall(value)}


def _family(label, groups, forms):
    if not re.search(r"\blesions?\b",label,re.I) or _ALTERNATIVE_CRITERION.search(label):
        return []
    source = _criterion([label] + [bc.get("name") for bc in groups])
    if len(source)!=1: return []
    chosen=[]
    for oid,f in forms.items():
        combined = " ".join((f["name"],str(f.get("keywords") or ""),f.get("description") or ""))
        # Only names/keywords establish version; prose may coexist with competing criteria.
        tagged = _criterion([f["name"],str(f.get("keywords") or "")])
        if tagged==source and not _ALTERNATIVE_CRITERION.search(combined) and f["domain_key"] in {"tu","tr"}:
            chosen.append(oid)
    return chosen if {forms[o]["domain_key"] for o in chosen}=={"tu","tr"} else []


def _compatible(label, form, known_domain):
    domain=form["domain_key"]
    if (form.get("route")=="vendor" or _SCOPE.search(form["name"]) or
            (known_domain and known_domain!=domain)):
        return False
    left,right=editions(label),editions(form["name"])
    left_subject={i for i,p in enumerate(_SCOPED_SUBJECT) if p.search(label)}
    right_subject={i for i,p in enumerate(_SCOPED_SUBJECT) if p.search(form["name"])}
    return (not (left and right and left!=right)
            and not (left_subject and right_subject and left_subject.isdisjoint(right_subject))
            and not (_ADVANCED_THERAPY.search(form["name"]) and not _ADVANCED_THERAPY.search(label))
            and not (_LATE_THERAPY.search(label) and _PRIOR.search(form["name"])))


def _property_witnesses(group, form):
    fields=_catalogue_fields(form)
    props = [(i,p) for i,p in enumerate(group.get("properties",[])) if p.get("isEnabled") is True]
    generic={"name","value","number","type","status","result","test","parameter","time","reason","unit"}
    annotated=[]
    for i,p in props:
        names=[set(_words(p.get(k))) for k in ("name","label") if p.get(k) and not _SCOPE.search(p[k])]
        names=[words for words in names if words and not words<=generic]
        if not names or not p.get("id"): continue
        matches=[]
        for f,aliases in fields:
            if not _same_type(p,f): continue
            comparisons=[(a,set(_words(a))) for a in aliases]
            selected=sorted({raw for raw,q in comparisons if q and
                             any(len(label & q)/len(label | q)>=.6 for label in names)})
            if selected:
                matches.append((f,selected))
        if len(matches)==1:
            f,aliases=matches[0]
            annotated.append(dict(property_id=p["id"],property_index=i,field_oid=f["id"],
                                  matched_question_aliases=aliases,field_evidence=sorted(f["evidence"])))
    multiplicity=Counter(w["field_oid"] for w in annotated)
    votes=[w for w in annotated if multiplicity[w["field_oid"]]==1]
    return (len(votes)/len(props) if props else 0),votes


def _query(activity, groups, catalogue, rate, enabled):
    label=activity["name"]
    category = _ext(activity,"category") or ""
    route = _ext(activity,"dataSource") or ""
    bc_domains=[_domain(_ext(c,"targetSdtmDomain")) for c in groups]
    domainset=set(bc_domains) - {""}
    domain_hint=_domain(_ext(activity,"targetSdtmDomain"))
    if domain_hint:domainset.add(domain_hint)
    known_domain=next(iter(domainset),None) if len(domainset)==1 else None
    contradictory = len(domainset)>1
    bc_uncertain = not known_domain or "" in bc_domains
    typed_only = bool(groups) and "field_coverage" in enabled
    if ("lab_route" in enabled and domainset=={"lb"} and groups and not bc_uncertain
            and _route(route) in {"vendor","both"} and _VENDOR_LAB.search(route) and all(
        _ext(c,"proposedTestCode") for c in groups
    )):
        destinations=[oid for oid,f in catalogue.items() if f["domain_key"]=="lb"
                      and f.get("route")!="vendor" and _LAB_FORM.fullmatch(f["name"])
                      and not any(_LAB_RESULT.search(q) for q in [*(f.get("questions") or []),
                          *(field.get(k) or "" for field in f.get("fields") or []
                            for k in ("question","short_question"))])]
        if destinations:
            pending = len(destinations)!=1
            return ([(oid,"research_lab_collection_hypothesis" if not pending else "research_lab_collection_pending",pending,[])
                     for oid in destinations], None, known_domain)
    if "lesion_bundle" in enabled and not contradictory and (not known_domain or known_domain in {"tu","tr"}):
        family = _family(label, groups, {o:f for o,f in catalogue.items() if _compatible(label,f,None)})
        if family:
            basis="research_lesion_bundle_known_imaging" if _KNOWN_IMAGING.fullmatch(route.strip()) else "research_lesion_bundle"
            return ([(oid,basis,False,[]) for oid in family], None, known_domain)
    if contradictory or (typed_only and bc_uncertain):
        return [], "research_domain_scope_pending", None
    q = _words(re.sub(r"\([^)]*\)","",label))
    qa = _words(label)
    extras = _words(category)
    names = _words(" ".join(c.get("name","") for c in groups))
    ranks=[]; rejected=[]
    for oid,f in catalogue.items():
        tf=rate(q,oid)+.3*rate(qa,oid)+.2*rate(extras,oid)+.25*rate(names,oid)
        cov,fields=0,[]
        if typed_only:
            if known_domain!=f["domain_key"]:continue
            coverage=[]
            for bc in groups:
                score,wits=_property_witnesses(bc,f)
                if score<.6 or len(wits)<2:break
                coverage.append((score,[{**w,"concept_id":bc["id"]} for w in wits]))
            if len(coverage)!=len(groups):continue
            fields=[w for _,ws in coverage for w in ws]
            if len({w["field_oid"] for w in fields})!=len(fields):continue
            cov=min(v[0] for v in coverage)
        elif tf<=0 or rate(qa + names,oid)<=0:continue
        if not _compatible(label,f,known_domain):
            rejected.append((oid,"research_catalogue_scope_conflict",True,fields,tf));continue
        ranks.append((cov,tf,oid,fields))
    if not ranks:
        # Specific competing modality/scope evidence merits a review, but not
        # a long list of contradicted lexical forms or a positive assignment.
        if rejected:
            maximum=max(r[-1] for r in rejected)
            return [r[:-1] for r in rejected if r[-1]>=.95*maximum],None,known_domain
        return [],None,known_domain
    best_cov=max(r[0] for r in ranks)
    if best_cov:
        options=[r for r in ranks if r[0]==best_cov]
    else:
        best=max(r[1] for r in ranks)
        options=[r for r in ranks if r[1]>=.95*best]
    return [(oid,"research_field_coverage" if best_cov else "research_weighted_text",
             len(options)!=1,fields) for _,_,oid,fields in options],None,known_domain


def nominate(document, forms, *, study, version, log_only=(), disabled=()):
    if not isinstance(disabled,(list,tuple,set,frozenset)) or any(
        not isinstance(d,str) or d not in _COMPONENTS for d in disabled
    ):
        raise ValueError("unknown research ablation")
    enabled = _COMPONENTS-set(disabled)
    ledger=load_protocol(document)
    if (study,str(version))!=(ledger["study_id"],ledger["version"]):
        raise ValueError("selected source identity mismatch")
    catalogue=_row_values(forms); rate=_vectors(catalogue); logs=_log_policy(log_only,catalogue)
    acts, encs, instances, epochs=_source_graph(document)
    v,=document["study"]["versions"]
    concepts={b["id"]:b for b in v.get("biomedicalConcepts",[])}
    selected={};staged={}
    def record(oid,kind,f,ob,cells,pending,why,fields=()):
        row=selected.setdefault(oid,dict(id=oid,kind=kind,name=f["name"],domain=f.get("domain"),
            study=study,version=str(version),review_only=True,clinical_signoff=False,
            research_nomination=True,activities=set(),cells=set(),pending=set(),provenance=[]))
        if kind!="proposed_new" or cells: row["activities"].add(ob["activity_id"])
        row["cells"].update(cells);row["pending"].update(pending)
        row["provenance"].append(dict(**{k:ob[k] for k in ("design_id","timeline_id","instance_id","activity_id",
            "encounter_id","concept_id","condition_scopes")},basis=why,emitted=sorted(cells),pending=sorted(pending),
            field_witnesses=list(fields),evidence=sorted(set(ob["evidence"] + ob["route_evidence"]+
                supplemental_route_refs(ob)+list(f.get("evidence",()))+([logs[oid]] if oid in logs else [])))))
    for ob in ledger["obligations"]:
        did,aid,eid=(ob[k] for k in ("design_id","activity_id","encounter_id"))
        key=did,aid; a=acts[key]
        text=" ".join(ob.get(k) or "" for k in ("activity_name","concept","description","condition"))
        if _SCOPE.search(text) or alternatives_in_scope(ob):continue
        if key not in staged:
            groups=[concepts[b] for b in a.get("biomedicalConceptIds",[]) if b in concepts]
            staged[key]=_query(a,groups,catalogue,rate,enabled)
        hits,review_pending,declared_domain=staged[key];e=encs.get((did,eid))
        inst=instances.get((did,ob["timeline_id"],ob["instance_id"]))
        has_occurrence = e is not None and inst is not None
        unsupported=_blocked_scope(ob,a,e or {},inst or {},instances,epochs) or conditionally_scoped(ob)
        scheduled={eid} if has_occurrence and not _EVENT.search(text) else set()
        route_ok=permits_edc_review(ob)
        if not hits and nontrivial(a["name"]) and scheduled:
            f=dict(name=a["name"],domain=declared_domain)
            route_pending=not route_ok
            is_pending = bool(review_pending) or unsupported or route_pending
            record(_id("proposed-form",study,str(version),did,aid),"proposed_new",f,ob,
                   set() if is_pending else scheduled, scheduled | {"LOGS"} if is_pending else {"LOGS"},
                   review_pending or ("research_route_pending" if route_pending else
                   "research_unsupported_scope" if unsupported else "research_unmatched_new_hypothesis"))
        for oid,why,pending,fields in hits:
            f=catalogue[oid]
            lab=why.startswith("research_lab_collection")
            special_route=why in {"research_lab_collection_hypothesis","research_lesion_bundle_known_imaging"}
            if not lab and route_ok and not permits_edc_review(ob,{"form_name":f["name"],"specimen":f.get("specimen")}):
                pending=True
            axes=scheduled if oid not in logs else set()
            if f["is_log"] and not lab and (eid is None or e is not None): axes=axes | {"LOGS"}
            if not axes:continue
            blocked = pending or unsupported or (not route_ok and not special_route)
            record(oid,"library",f,ob,set() if blocked else axes,axes if blocked else set(),
                   "research_unsupported_scope" if unsupported else "research_route_pending" if not route_ok and not special_route else why,fields)
    for row in selected.values():
        row["pending"] -= row["cells"]
        for axis in ("activities","pending","cells"):row[axis]=sorted(row[axis])
    return [selected[k] for k in sorted(selected)]


def nontrivial(label):
    return bool(_words(label)) and len(" ".join(_words(label)))>=5
