"""Review-only form x encounter suggestions. Never promotes a sponsor field or usage approval."""
from collections import defaultdict
from functools import lru_cache
import re
from .source_identity import candidate_identity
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
    """Read original normalized study/catalogue, never reference labels or exports. No cartesian expansion.

    LOGS is explicitly a *hypothesis* from a matched catalogue's IsLog, not sponsor-approved applicability.
    Multiple observations are merged only as display cells; each retains its own evidence and conditions.
    The optional prebuilt collection argument is reserved; it cannot change source-based scores.
    """
    by_form=defaultdict(list)
    for x in library.get("collection",[]):
        if x.get("form_oid") and supported_scope_keys(x) and study_scope_matches(x,ledger):
            by_form[x["form_oid"]].append(x)
    # Cache only literal text matching, never scoped output.
    scores={}
    cells={}
    for ob in ledger.get("obligations",[]):
        route=(ob.get("route") or "").casefold()
        source=ob.get("source") or ""
        explicit_site=route=="unknown" and re.fullmatch(
            r"\s*EDC\s*\(\s*(?:local|site|investigator)\s+(?:read|capture|assessment)\s*[,;]\s*"
            r"(?:central|external)\s+(?:over[- ]?read|review|adjudication)\s*\)\s*",source,re.I)
        if (route not in ("edc","both") and not explicit_site) or not ob.get("route_evidence"): continue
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
            f=next((f for f in fields if _compatible_proposal(ob,f)),None)
            if not f: continue
            eligible.append(f)
            key=(f.get("form_name"),f.get("form_keywords"),ob.get("activity_name"),ob.get("concept"),alias_key)
            if key not in scores: scores[key]=_score(ob,f)
            s,why,refs=scores[key]
            if s>=MIN_SCORE:choices.append((s,oid,why,refs,f,fields))
        if not choices:
            h=candidate_identity(ob,eligible)
            if h:
                oid=h["form_oid"];f=next(f for f in eligible if f["form_oid"]==oid)
                choices.append((MIN_SCORE,oid,h["rank_basis"],h.get("query_support") or [],f,by_form[oid]))
        choices.sort(key=lambda c:(-c[0],c[1]))
        if not choices or (len(choices)>1 and choices[0][0]-choices[1][0]<MIN_MARGIN): continue
        s,oid,why,refs,f,fields=choices[0]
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
        for axis in axes:
            r=cells.setdefault((oid,axis),dict(form_oid=oid,encounter_id=axis,review_state="pending",
                clinical_signoff=False,obligation_ids=set(),evidence=set(),witnesses=[]))
            ids=_evidence(ob)+_evidence(f)+ob["route_evidence"]+refs+[ref for x in (ongo if axis=="LOGS" else []) for ref in _evidence(x)]
            r["evidence"].update(ids);r["obligation_ids"].add(ob["id"])
            r["witnesses"].append(dict(obligation_id=ob["id"],activity_id=ob["activity_id"],
                instance_id=ob.get("instance_id"),condition=ob.get("condition"),condition_scopes=ob.get("condition_scopes") or [],
                score=s,identity_basis=why,usage_basis="source event/longitudinal usage and catalogue log capability; unconfirmed" if axis=="LOGS"
                else "protocol instance lists this activity in this encounter; form usage unconfirmed",evidence=sorted(set(ids))))
    return dict(schema="candidate-matrix/1",study_id=ledger.get("study_id"),version=ledger.get("version"),review_only=True,clinical_signoff=False,rows=[
        dict(cells[k],evidence=sorted(cells[k]["evidence"]),obligation_ids=sorted(cells[k]["obligation_ids"])) for k in sorted(cells)])
