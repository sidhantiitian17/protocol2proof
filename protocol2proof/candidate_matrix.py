"""Review-only form x encounter suggestions. Never promotes a sponsor field or usage approval."""
from collections import defaultdict
from functools import lru_cache
import re
from .candidate_scope import permits_edc_review, supplemental_axes, supplemental_route_refs
from .joint_activity import index_titles, companion, plain_scheduled_scope
from .source_identity import candidate_identity, _qualified_shape
from .candidates import excluded_activity, alternatives_in_scope, sourced_aliases
from .collection import _compatible_proposal, _evidence
from .scope_schema import study_scope_matches, supported_scope_keys

# These are retrieval operating points, not clinical thresholds. Do not tune on a held-out study.
MIN_SCORE = 78
MIN_MARGIN = 5
_GENERIC = set("form study trial assessment review test result data status information subject participant visit record details part measurement clinical safety collection sample interval".split())


@lru_cache(maxsize=8192)
def _tokens(value):
    raw = re.findall(r"[a-z0-9]+", (value or "").casefold())
    return tuple((w.replace("isation", "ization")[:-1] if len(w)>3 and w.endswith("s") and not w.endswith("ss")
                  else w.replace("isation","ization")) for w in raw)


def _contains(a,b):
    return bool(b) and any(a[i:i+len(b)]==b for i in range(len(a)-len(b)+1))


def _score(ob,row):
    title = _tokens(row.get("form_name"))
    keys = [k for w in re.split(r"[;|]",row.get("form_keywords") or "") if (k:=_tokens(w))]
    aliases = sourced_aliases(ob)
    queries = [(x, []) for x in (ob.get("activity_name"),ob.get("concept"))]
    queries += [(a["label"],a["evidence"]) for a in aliases]
    best = (0,"",[])
    for raw,refs in queries:
        q = _tokens(raw)
        if not q: continue
        meaningful=set(title)-_GENERIC
        hits={k for k in keys if set(k)-_GENERIC and _contains(q,k)}
        # Remove only generic study/participant framing. For administration alone the
        # protocol phrases "trial intervention" / "study treatment" describe the same role.
        trim=lambda v:tuple(w for w in v if w not in {"study","trial","participant","subject"})
        primary=_tokens(str(raw or "").split("(")[0])
        x,y=trim(primary),trim(title)
        if "administration" in x and "administration" in y:
            x=tuple("treatment" if w=="intervention" else w for w in x)
        if q==title and meaningful: score,basis=100,"exact catalogue title"
        elif meaningful and _contains(q,title): score,basis=92,"whole catalogue title in source"
        elif x and y and (x==y or (len(y)>=2 and _contains(x,y))) and set(y)-_GENERIC:
            score,basis=89,"catalogue title after removal of study/subject framing"
        elif any(len(k)>=3 and q[:len(k)]==k and set(q[len(k):]) <= {"detail","assessment","review"} for k in hits):
            score,basis=98,"complete specific catalogue keyword plus operational suffix"
        elif any(k==q for k in hits): score,basis=88,"whole source label equals catalogue keyword"
        elif any(len(k)>=2 for k in hits): score,basis=81,"complete multiword catalogue keyword"
        elif len(hits)>=2 and set.union(*(set(k) for k in hits))-_GENERIC: score,basis=78,"two different explicit catalogue keywords"
        else: continue
        if score>best[0]: best=score,basis,refs
    return best


def build_candidate_matrix(ledger, library, collection=None):
    """Frozen v0.8 selector contract; rejected candidates never enter the returned rows."""
    return _build(ledger,library,None)


def build_candidate_decision_trace(ledger, library):
    """Witnesses to actual selection refusals, not clinical labels or predictions."""
    if not all(isinstance(ledger.get(k),str) and ledger[k].strip() for k in ("study_id","version")):
        raise ValueError("decision trace requires a study/version")
    trace = defaultdict(list)
    selected = _build(ledger,library,trace)
    emitted = {(r["form_oid"],r["encounter_id"]) for r in selected["rows"]}
    from .form_considerations import append_decision_witnesses
    append_decision_witnesses(trace,emitted,ledger,library)
    rows = [{"form_oid":oid,"encounter_id":axis,"clinical_signoff":False,
             "witnesses":trace[oid,axis]}
            for oid,axis in sorted(trace.keys()-emitted)]
    return {"schema":"candidate-decision-trace/1","study_id":ledger["study_id"],"version":ledger["version"],
            "review_only":True,"clinical_signoff":False,"rows":rows}


def _record_refusal(trace, ob, choice, axis, code, contenders):
    score,oid,basis,alias_refs,item,_ = choice
    catalogue=_evidence(item)
    source=_evidence(ob)
    route=_evidence({"evidence":ob.get("route_evidence")})
    if not (catalogue and source and route and isinstance(axis,str) and axis.strip()): return
    scopes=ob.get("condition_scopes") or []
    refs=source+route+supplemental_route_refs(ob)+list(alias_refs)+_evidence({"evidence":ob.get("description_evidence")})
    refs.extend(ref for sc in scopes if isinstance(sc,dict) for ref in _evidence(sc))
    reason={"AMBIGUOUS_FORM_IDENTITY":"Multiple compatible source-supported form identities fall inside the selector margin.",
            "LOG_USAGE_NOT_EVIDENCED":"The matched catalogue form supports logging; the selector found no qualifying protocol log use."}[code]
    witness={k:ob.get(k) for k in ("design_id","timeline_id","instance_id","activity_id","concept_id","condition")}
    witness.update(reason_code=code,reason=reason,obligation_id=ob["id"],condition_scopes=scopes,
                   score=score,identity_basis=basis,source_evidence=sorted(set(refs)),
                   catalogue_evidence=catalogue,source_encounter_id=ob.get("encounter_id"),
                   contenders=[{"form_oid":c[1],"score":c[0],"catalogue_evidence":_evidence(c[4])} for c in contenders])
    if witness not in trace[oid,axis]:
        trace[oid,axis].append(witness)


def _axes(ob,f,fields,event,scope_text):
    log=f.get("is_log") is True
    # Longitudinal medication/exposure or event tracking with dated/ongoing entries is not a
    # new form per scheduled assessment. Historical/baseline collections remain distinct.
    words=set(_tokens(ob.get("activity_name")))|set(_tokens(ob.get("concept")))
    domain=(f.get("form_domain") or "").upper()
    ongo=[x for x in fields if str(x.get("cdash_variable") or "").endswith("ONGO") and _compatible_proposal(ob,x)]
    longitudinal=log and bool(ongo) and ((domain=="AE" and {"adverse","event"}<=words)
                                         or (domain=="CM" and bool(words&{"medication","therapy"})))
    history=log and bool(ongo) and "history" in words
    repeated=bool(re.search(r"\b(?:ongoing (?:log|record)|continuously recorded|record(?:ed)? (?:each|every) (?:dose|episode|event))\b",scope_text,re.I))
    active_log=log and (event or longitudinal or history or repeated)
    axes=(["LOGS"] if active_log else [])+([ob["encounter_id"]] if ob.get("encounter_id") and not event and not longitudinal else [])
    return list(dict.fromkeys([*axes,*supplemental_axes(ob,f)])),ongo


def _build(ledger, library, trace):
    """Read original normalized study/catalogue, never reference labels or exports. No cartesian expansion.

    LOGS is explicitly a *hypothesis* from a matched catalogue's IsLog, not sponsor-approved applicability.
    Multiple observations are merged only as display cells; each retains its own evidence and conditions.
    The optional prebuilt collection argument is reserved; it cannot change source-based scores.
    """
    by_form=defaultdict(list)
    for x in library.get("collection",[]):
        if x.get("form_oid") and supported_scope_keys(x) and study_scope_matches(x,ledger):
            by_form[x["form_oid"]].append(x)
    title_index=index_titles(by_form)
    # Cache only literal text matching, never scoped output.
    scores={}
    cells={}
    for ob in ledger.get("obligations",[]):
        if not permits_edc_review(ob): continue
        if not all(ob.get(k) for k in ("id","design_id","activity_id","evidence")): continue
        if excluded_activity(ob) or alternatives_in_scope(ob): continue
        scope_text=(ob.get("description") or "")+" "+(ob.get("condition") or "")
        if re.search(r"\b(?:not|never|without|instead of|neither)\b",
                     " ".join([ob.get("activity_name") or "",ob.get("concept") or "",scope_text]),re.I): continue
        event=bool(re.search(r"\bevent[- ]driven\b|\bcompleted (?:whenever|for (?:every|any))\b",scope_text,re.I))
        # A source missing an encounter isn't affirmative evidence that an entry is event-driven.
        if not ob.get("encounter_id") and not event: continue
        if event and not (ob.get("description_evidence") or ob.get("condition_scopes")): continue
        if not (ob.get("timeline_id") and ob.get("instance_id")):
            anchors={ob["activity_id"],ob.get("concept_id")}-{None}
            anchored=any(anchors.intersection(c.get("applies_to") or []) and c.get("text")==ob.get("condition")
                         and c.get("evidence") for c in (ob.get("condition_scopes") or []) if isinstance(c,dict))
            if not event or ob.get("encounter_id") or not anchored: continue
        choices=[]; eligible=[]
        alias_key=tuple((a['label'],tuple(a['evidence'])) for a in sourced_aliases(ob))
        for oid,fields in by_form.items():
            f=next((f for f in fields if _compatible_proposal(ob,f) and permits_edc_review(ob,f)),None)
            if not f: continue
            eligible.append(f)
            key=(f.get("form_name"),f.get("form_keywords"),ob.get("activity_name"),ob.get("concept"),alias_key)
            if key not in scores: scores[key]=_score(ob,f)
            s,why,refs=scores[key]
            if s>=MIN_SCORE:choices.append((s,oid,why,refs,f,fields))
        if not choices:
            identity_rows=list(eligible)
            basic_labels=[ob.get(k) for k in ("concept","activity_name") if ob.get(k)]
            # Representatives suffice for metadata identical across a form, but
            # a qualifier may be evidenced by a *different* catalogue field.
            for representative in eligible:
                if any(_qualified_shape(label,representative["form_name"]) for label in basic_labels):
                    identity_rows.extend(f for f in by_form[representative["form_oid"]] if f is not representative
                                         and _compatible_proposal(ob,f) and permits_edc_review(ob,f))
            h=candidate_identity(ob,identity_rows)
            if (h and h.get("source_identity",{}).get("kind")=="catalogue_qualified_title"
                    and (event or not plain_scheduled_scope(ob))):
                h=None
            if h:
                oid=h["form_oid"];f=next(f for f in eligible if f["form_oid"]==oid)
                choices.append((MIN_SCORE,oid,h["rank_basis"],(h.get("query_support") or [])+(h.get("evidence") or []),f,by_form[oid]))
            # Typed-property pairs and a shared qualifier (including an
            # apparently unique catalogue keyword) cannot establish which
            # analyte was scheduled. Preserve them in form_considerations,
            # not as selected form x encounter cells.
        choices.sort(key=lambda c:(-c[0],c[1]))
        if not choices: continue
        if len(choices)>1 and choices[0][0]-choices[1][0]<MIN_MARGIN:
            if trace is not None:
                tied=[x for x in choices if choices[0][0]-x[0]<MIN_MARGIN]
                for x in tied:
                    axes,_=_axes(ob,x[4],x[5],event,scope_text)
                    for axis in axes:
                        _record_refusal(trace,ob,x,axis,"AMBIGUOUS_FORM_IDENTITY",tied)
            continue
        s,oid,why,refs,f,fields=choices[0]
        axes,ongo=_axes(ob,f,fields,event,scope_text)
        if trace is not None and f.get("is_log") is True and "LOGS" not in axes:
            _record_refusal(trace,ob,choices[0],"LOGS","LOG_USAGE_NOT_EVIDENCED",[choices[0]])
        slots=[(axis,oid,why,f,refs,ongo,{}) for axis in axes]
        # This is an ACTIVITY-level, scheduled review hint, independent of the
        # concept/domain that anchored the selected primary. No implicit LOGS,
        # field mapping, or field/visit authorization for either form.
        other=companion(ob,f,title_index) if not event and ob.get("encounter_id") in axes else None
        if other:
            second,clause=other
            slots.append((ob["encounter_id"],second["form_oid"],"second exact catalogue title in conjunctive scheduled activity",
                          second,[],[],{"identity_scope":"activity_clause_only","source_clause":clause}))
        for axis,oid,why,f,refs,ongo,extra in slots:
            r=cells.setdefault((oid,axis),dict(form_oid=oid,encounter_id=axis,review_state="pending",
                clinical_signoff=False,obligation_ids=set(),evidence=set(),witnesses=[]))
            ids=_evidence(ob)+_evidence(f)+ob["route_evidence"]+refs+[ref for x in (ongo if axis=="LOGS" else []) for ref in _evidence(x)]
            ids+=supplemental_route_refs(ob)+supplemental_axes(ob,f).get(axis,[])
            r["evidence"].update(ids);r["obligation_ids"].add(ob["id"])
            r["witnesses"].append(dict(obligation_id=ob["id"],activity_id=ob["activity_id"],
                instance_id=ob.get("instance_id"),condition=ob.get("condition"),condition_scopes=ob.get("condition_scopes") or [],
                score=(100 if extra.get("identity_scope")=="activity_clause_only" else s),identity_basis=why,usage_basis="source event/longitudinal usage and catalogue log capability; unconfirmed" if axis=="LOGS"
                else "protocol instance lists this activity in this encounter; form usage unconfirmed",evidence=sorted(set(ids)),**extra))
    return dict(schema="candidate-matrix/1",study_id=ledger.get("study_id"),version=ledger.get("version"),review_only=True,clinical_signoff=False,rows=[
        dict(cells[k],evidence=sorted(cells[k]["evidence"]),obligation_ids=sorted(cells[k]["obligation_ids"])) for k in sorted(cells)])
