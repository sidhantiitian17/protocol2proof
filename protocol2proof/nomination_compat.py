"""Prashast's supplied research matcher, standalone deterministic compatibility port.

This module does not authorize sponsor mappings or consume clinical study labels during
prediction. Its deliberately permissive hypotheses are evaluated separately from the
guarded review profiles. Catalogue bindings are explicit, hash-pinned private inputs.
"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
from .recall_dev import _Kit, _design, _schedule, StudyScope, freeze, digest, parse_cohort
from .recall_alignment import score_forms
from .collection import _id
from .no_bc_diagnostic import Resolver, sources, words, load_routes
from .recall_dev import canonical


def read_recipe(raw,pin):
    if len(raw)>65536 or digest(raw)!=pin: raise ValueError("diagnostic recipe size/digest mismatch")
    def unique(pairs):
        if len(pairs)!=len(dict(pairs)): raise ValueError("duplicate recipe key")
        return dict(pairs)
    cfg=json.loads(raw,object_pairs_hook=unique)
    if (not isinstance(cfg,dict) or set(cfg)!={"schema","collection_form","exposure_form","log_only","citation"}
            or cfg["schema"]!="diagnostic-recipe/1" or not isinstance(cfg["log_only"],dict)
            or not all(isinstance(x,str) and x.strip()==x and x for x in
                       [cfg["collection_form"],cfg["exposure_form"],cfg["citation"],*cfg["log_only"],*cfg["log_only"].values()])):
        raise ValueError("malformed diagnostic recipe")
    return cfg

def research_decider(forms, recipe, *, guards=True, disabled=(), field_min=0.6):
    """Fit text weights solely to catalogue; source label choices and rankings are hypotheses."""
    if set(disabled)-{"field_coverage","lesion_bundle","lab_route"}: raise ValueError("invalid ablation")
    if not 0<field_min<=1:raise ValueError("invalid field threshold")
    for oid in [recipe.get("collection_form"),recipe.get("exposure_form"),*recipe.get("log_only",{})]:
        if oid is not None and oid not in forms:raise ValueError("unknown catalogue binding")
    if not forms or any(o.startswith(("NEW:", "proposed-form-")) for o in forms):
        raise ValueError("missing catalogue or reserved hypothesis identifier")
    collection = recipe.get("collection_form")
    if collection and (forms[collection].get("domain") != "LB" or not
            re.search(r"\b(?:sample|specimen) collection\b", forms[collection]["name"], re.I)):
        raise ValueError("collection recipe requires a sample/specimen collection form, not a result form")
    exposure = recipe.get("exposure_form")
    if exposure and forms[exposure].get("domain") != "EX":
        raise ValueError("exposure fallback requires an exposure-domain form")
    if any(not forms[o]["is_log"] for o in recipe.get("log_only",{})):raise ValueError("log rule on non-log catalogue form")
    flags=({"fields"} if "field_coverage" in disabled else set())|({"bundle"} if "lesion_bundle" in disabled else set())
    if not guards:flags.add("guards")
    CFG=dict(field_min=field_min,disabled=flags,
         spelling={'haem':'hem','randomis':'randomiz','tumour':'tumor','oestr':'estr','oedema':'edema'},
 phrases={'trial intervention':'study treatment','trial disposition':'subject disposition',
          'women of childbearing':'wocbp','systemic anticancer':'anticancer'})
    STOP=set('and the with for record assessment data review details event both arms trial study participant participants or of in to a an at on date was were is any'.split())
    def norm(s):
        s=(s or '').lower()
        for k,v in {**CFG['spelling'],**CFG['phrases']}.items(): s=s.replace(k,v)
        return s
    def toks(s):
        out=[]
        for t in re.findall(r'[a-z0-9]+',norm(s)):
            if len(t)<2 or t in STOP: continue
            out.append(t[:-1] if t.endswith('s') and len(t)>4 and not t.endswith('ss') else t)
        return out
    def ext(obj):
        # Do not treat arbitrary lookalike extension namespaces as study metadata.
        attrs={}
        for e in obj.get("extensionAttributes",[]):
            url=e.get("url",""); prefix="https://nest3.0/usdm-ext/"
            if url.startswith(prefix):
                key=url[len(prefix):]
                if key in attrs:raise ValueError("ambiguous protocol extension")
                attrs[key]=e.get("valueString")
        return attrs
    F={o:{"FormOID":o,"FormName":f["name"],"Primary SDTM Domain":f.get("domain") or "",
          "Keywords":f.get("keywords") or "","Description":f.get("description") or ""}
       for o,f in forms.items()}
    Q=defaultdict(set)
    for oid,f in forms.items():
        for field in f.get("fields",[]):
            for value in (field.get("question"),field.get("short_question")):
                if value:Q[oid].add(" ".join(toks(value)))
    def vec(f):
        c=Counter()
        for t in toks(f['FormName']): c[t]+=3
        for t in toks(f['Keywords']): c[t]+=2
        for t in toks(f['Description']): c[t]+=1
        return c
    V={o:vec(f) for o,f in F.items()};df=Counter(t for v in V.values() for t in v)
    idf=lambda t:math.log(1+len(V)/df[t]) if t in df else 0
    def text(q,o):
        v=V[o];nrm=math.sqrt(sum((w*idf(t))**2 for t,w in v.items()))
        return sum(v[t]*idf(t)**2 for t in set(q) if t in v)/nrm if nrm else 0.0
    def coverage(bc,o):
        ps=[' '.join(toks(p['name'])) for p in bc['properties']]
        def hit(p):
            a=set(p.split())
            return any(p==q or (a and len(a&set(q.split()))/len(a|set(q.split()))>=.6) for q in Q[o])
        return sum(map(hit,ps))/max(1,len(ps))
    def match(a,B):
        x=ext(a);name=a['name'];q=toks(re.sub(r'\([^)]*\)','',name));qa=toks(name)
        bcs=[B[b] for b in a.get('biomedicalConceptIds',[]) if b in B]
        if bcs:
            dom={ext(b).get('targetSdtmDomain') for b in bcs}
            if dom=={'LB'} and all(ext(b).get('proposedTestCode') for b in bcs) and 'laborator' in (x.get('dataSource') or '').lower() and 'lab_route' not in disabled and recipe.get('collection_form'):
                return [recipe['collection_form']],'declared laboratory tests -> configured sample-collection hypothesis only'
            cov=sorted(((max(coverage(b,o) for b in bcs)+.001*text(qa,o),o) for o in F),reverse=True)
            if 'fields' not in CFG['disabled'] and cov[0][0]>=CFG['field_min']: base=cov[0][1];why=f'BC fields {cov[0][0]:.2f}'
            elif 'fields' in CFG['disabled']:
                c=[o for o in F if F[o]['Primary SDTM Domain'] in dom] or list(F);base=max(c,key=lambda o:text(qa,o));why='text+domain'
            else: return ['NEW:'+a['id']],f'no library form covers BC fields (best {cov[0][1]} {cov[0][0]:.2f})'
        else:
            cand=list(F);n=norm(name);why='text'
            if 'guards' not in CFG['disabled']:
                # G1 interventions can only land on exposure/accountability forms
                if 'intervention' in (x.get('category') or '').lower():
                    cand=[o for o in F if F[o]['Primary SDTM Domain'] in (('DA',) if 'dispens' in n and 'infusion' not in n and 'cycle' not in n else ('EX',))]
                    why='text within intervention domains'
                # G2 suspected/clinical event detail pages can only land on event forms
                elif re.search(r'\bevent details\b',n):
                    cand=[o for o in F if F[o]['Primary SDTM Domain'] in('AE','CE')];why='text within event domains'
                # G3 temporal contradiction: post-study therapy is never a "prior/history" form
                if 'subsequent' in n:
                    cand=[o for o in cand if not re.search(r'prior|history',norm(F[o]['FormName']))]
                    if 'therapy' in n: return ['NEW:'+a['id']],'only prior-therapy forms match a subsequent-therapy activity'
            sc=lambda o:text(q,o)+.3*text(qa,o)+.2*text(toks(x.get('category')),o)
            if not cand: return ['NEW:'+a['id']],'no eligible catalogue form'
            base=max(cand,key=sc)
            if sc(base)==0 and why.startswith('text within int') and recipe.get('exposure_form'): base=recipe['exposure_form'];why='configured exposure fallback (no specific match)'
        # bundle: lesion identification+measurement under one named criterion -> its TU/TR forms
        crit=re.search(r'recist 1\.1|lugano|cheson',norm(name+' '+' '.join(b['name'] for b in bcs)))
        if 'bundle' not in CFG['disabled'] and crit and 'lesion' in norm(name):
            fam=[o for o in F if F[o]['Primary SDTM Domain'] in('TU','TR') and crit[0] in norm(F[o]['Keywords'])]
            if fam: return fam,'lesion bundle '+crit[0]
        return [base],why
    return match

CONCEPT_WITHOUT_FIELDS = "the protocol names the concept but not its fields; choose the form"


def _bare_concepts(activity, concepts):
    """Concepts that are only named. Without fields there is nothing to compare with a library form."""
    return not any(concepts[b].get("properties") for b in activity["biomedicalConceptIds"])


def _name_only(found):
    """Class rules read a missing concept as a sign of a routine procedure. Here a concept exists, so only a name or citation counts."""
    if found["tier"] in ("CITED", "NAME"):
        return found
    return {**found, "tier": "PENDING", "forms": [], "why": CONCEPT_WITHOUT_FIELDS}


def _named_laboratory_tests(activity, concepts):
    """Every concept has a specimen and unit in the laboratory table, and the protocol routes them to a laboratory."""
    fact = lambda row, name: next((e.get("valueString") for e in row.get("extensionAttributes", [])
                                   if e.get("url") == f"https://nest3.0/usdm-ext/{name}"), None)
    return ("laborator" in (fact(activity, "dataSource") or "").lower() and
            all(fact(concepts[b], "specimen") and fact(concepts[b], "protocolUnit") for b in activity["biomedicalConceptIds"]))


def diagnostic_activity_report(doc, forms, recipe, *, scope, routes, include_class):
    """Return every source activity, including pending and non-emitted proposals; no reference I/O."""
    design = _design(scope, doc)
    _schedule(scope, doc)  # Reject dangling references and duplicate activity or encounter IDs.
    citations = sources(doc)
    resolver = Resolver(forms, routes, citations)
    bs = doc["study"]["versions"][0].get("biomedicalConcepts", [])
    concepts = {b["id"]: b for b in bs}
    if len(bs) != len(concepts): raise ValueError("duplicate concept ID")
    bc = research_decider(forms, recipe)
    decisions = []
    used = set()
    for ix, a in enumerate(design["activities"]):
        aid = a["id"]
        if a.get("biomedicalConceptIds"):
            if not set(a["biomedicalConceptIds"]) <= set(concepts): raise ValueError("dangling concept")
            if not _bare_concepts(a, concepts):
                oids, why = bc(a, concepts)
            elif recipe.get("collection_form") and _named_laboratory_tests(a, concepts):
                oids, why = [recipe["collection_form"]], "named laboratory tests with specimen and unit -> sample-collection hypothesis only"
            else:
                oids = None
            r = _name_only(resolver.resolve(a)) if oids is None else dict(tier="BC", forms=oids, why=why, alternatives=[], citation=None,
                     qualified=False, clinical_signoff=False)
        else:
            r = resolver.resolve(a)
        r.update(activity_id=aid, study=scope.study, version=scope.version,
                 source_activity=f"/study/versions/0/studyDesigns/0/activities/{ix}",
                 emitted_forms=r["forms"] if r["tier"] in ("BC","CITED","NAME") or
                    (r["tier"]=="CLASS" and include_class) else [])
        used.update(r["emitted_forms"]); r["decision_sha256"] = digest(canonical(r))
        decisions.append(r)
    orphans = []
    for c in citations:
        bound = resolver.by_name(words(c["phrase"]))
        if len(bound)==1 and bound[0] not in used:
            orphans.append(dict(form=bound[0], citation=c, qualified=False,
                                warning="Unassigned narrative mention; no cells emitted"))
    return decisions, orphans


def hypotheses(doc,forms,recipe,*,scope,guards=True,disabled=(),field_min=0.6, _decisions=None):
    """One draft form × possible encounter grid, never an approved form or action."""
    d=_design(scope,doc); sch,_=_schedule(scope,doc)
    bs=doc["study"]["versions"][0].get("biomedicalConcepts",[])
    concepts={b["id"]:b for b in bs}
    if len(bs)!=len(concepts): raise ValueError("ambiguous concept IDs")
    source_pointer="/study/versions/0/studyDesigns/0"
    decider=research_decider(forms,recipe,guards=guards,disabled=disabled,field_min=field_min)
    out={}
    for index,activity in enumerate(d["activities"]):
        aid=activity["id"]; bcs=activity.get("biomedicalConceptIds",[])
        if not set(bcs)<=set(concepts):raise ValueError("dangling biomedical concept")
        if _decisions is None:
            winners,why=decider(activity,concepts)
            witness={}
        else:
            decision=_decisions[aid]
            winners,why=decision["emitted_forms"],decision["why"]
            witness=dict(decision_sha256=decision["decision_sha256"],tier=decision["tier"],
                         citation=decision["citation"],qualified=False)
        for winner in winners:
            new=winner.startswith("NEW:")
            oid=_id("proposed-form",scope.study,scope.version,d["id"],aid) if new else winner
            if new and oid in forms:raise ValueError("generated/canonical ID collision")
            r=out.setdefault(oid,dict(id=oid,kind="proposed_new" if new else "library",activities=set(),cells=set(),pending=set(),
                        study=scope.study,version=scope.version,provenance=[],clinical_signoff=False,
                        authority="diagnostic_candidate_only",domain=None if new else forms[oid].get("domain")))
            domains={e["valueString"] for b in bcs for e in concepts[b].get("extensionAttributes",[])
                     if e.get("url")=="https://nest3.0/usdm-ext/targetSdtmDomain" and isinstance(e.get("valueString"),str)}
            if new and len(domains)==1:r["domain"]=next(iter(domains)); r["domain_source"]="protocol_declared_not_reference_confirmed"
            visits=set() if oid in recipe.get("log_only",{}) else sch[aid]
            nom=set(visits)
            if new:r["pending"].add("LOGS")
            elif forms[oid]["is_log"]:nom.add("LOGS")
            r["activities"].add(aid);r["cells"].update(nom)
            r["provenance"].append(dict(activity_id=aid,reason=why,
                source_activity=f"{source_pointer}/activities/{index}",emitted=sorted(nom),**witness))
    for r in out.values():
        for k in ("activities","cells","pending"):r[k]=sorted(r[k])
    return [out[k] for k in sorted(out)]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("kit",type=Path);ap.add_argument("--recipe",type=Path,required=True)
    ap.add_argument("--recipe-sha256",required=True)
    ap.add_argument("--predict",metavar="STUDY");ap.add_argument("--version",default="1.0")
    ap.add_argument("--cohort",type=Path);ap.add_argument("--cohort-sha256")
    ap.add_argument("--profile",choices=("v1","v2","no-bc-auto","no-bc-plus"),default="v2")
    ap.add_argument("--routes",type=Path);ap.add_argument("--routes-sha256")
    ap.add_argument("--without",action="append",choices=("field_coverage","lesion_bundle","lab_route"),default=[])
    args=ap.parse_args()
    if bool(args.predict)==bool(args.cohort) or bool(args.cohort)!=bool(args.cohort_sha256):
        ap.error("use source-only --predict, or evaluation --cohort + --cohort-sha256")
    nobc=args.profile.startswith("no-bc-");routes=None
    if bool(args.routes)!=nobc or bool(args.routes_sha256)!=nobc or (nobc and args.without):
        ap.error("no-BC profiles require a pinned routes file and do not accept v1/v2 ablations")
    if nobc:
        with args.routes.open("rb") as f:routes=load_routes(f.read(65537),args.routes_sha256)
    with args.recipe.open("rb") as f: recipe=read_recipe(f.read(65537),args.recipe_sha256)
    kit=_Kit(args.kit);forms=kit.library();opts=dict(guards=args.profile!="v1",disabled=args.without)
    report=dict(profile=args.profile,disabled=args.without,recipe_sha256=args.recipe_sha256,
                authority="Diagnostic development nominations only, NOT sponsor or independent clinical approval.")
    def propose(scope):
        doc=kit.source(scope)
        if not nobc:
            return hypotheses(doc,forms,recipe,scope=scope,**opts),{}
        decisions,orphans=diagnostic_activity_report(doc,forms,recipe,scope=scope,routes=routes,
                                                      include_class=args.profile=="no-bc-plus")
        rows=hypotheses(doc,forms,recipe,scope=scope,**opts,_decisions={r["activity_id"]:r for r in decisions})
        return rows,dict(activity_decisions=decisions,orphans=orphans,
                         decisions_sha256=digest(canonical(decisions)))
    if nobc: report["routes_sha256"]=args.routes_sha256
    if args.predict:
        scope=StudyScope(args.predict,args.version)
        rows,extras=propose(scope);report.update(extras)
        report.update(study=scope.study,version=scope.version,hypotheses=rows,prediction_sha256=freeze(rows)[1])
    else:
        with args.cohort.open("rb") as f: cohort,_=parse_cohort(f.read(65537),args.cohort_sha256)
        prepared={s.scope:freeze(propose(s.scope)[0]) for s in cohort}
        # Both prediction sets have now been frozen; only NOW open either evaluation workbook.
        results={}
        for s in cohort:
            scope=s.scope;raw,pin=prepared[scope]; gold=kit.reference(s,forms)
            results[scope.study]=dict(prediction_sha256=pin,reference_sha256=s.reference_sha256,
                         scores=score_forms(json.loads(raw),gold,study=scope.study,version=scope.version))
        report.update(studies=results,cohort_sha256=args.cohort_sha256)
    print(json.dumps(report,sort_keys=True,allow_nan=False))

if __name__=="__main__":main()
