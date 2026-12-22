"""Offline participant-sample evaluation; not a sponsor export or clinical approval."""
import argparse
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from openpyxl import load_workbook
from .library import _read_workbook, _bounded, MAX_ARCHIVE, MAX_BOOK, MAX_XML

@dataclass(frozen=True)
class StudyScope:
    study: str
    version: str

# Explicit developer-sample data boundary. Never search a directory of reference workbooks.
@dataclass(frozen=True)
class Sample:
    scope: StudyScope
    positive_cells: int
    reference_sha256: str

def parse_cohort(raw,pin):
    if len(raw)>64*1024 or digest(raw)!=pin:raise ValueError("cohort configuration size/digest mismatch")
    def obj(items):
        if len(dict(items))!=len(items):raise ValueError("duplicate cohort key")
        return dict(items)
    value=json.loads(raw,object_pairs_hook=obj)
    if set(value)!={"studies","oracle_log_only"} or not isinstance(value["studies"],list) or len(value["studies"])!=2:
        raise ValueError("two explicitly registered public participant samples required")
    rows=[]
    for row in value["studies"]:
        if (not isinstance(row,dict) or set(row)!={"study","version","positive_cells","reference_sha256"} or
            not isinstance(row["study"],str) or not re.fullmatch(r"[A-Z]{2,12}-[0-9]{2,8}",row["study"]) or
            not isinstance(row["version"],str) or not re.fullmatch(r"[0-9]+\.[0-9]+",row["version"]) or
            type(row["positive_cells"])!=int or not 0<row["positive_cells"]<=1_200_000 or
            not isinstance(row["reference_sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",row["reference_sha256"])):
            raise ValueError("invalid study/version/denominator/reference pin")
        rows.append(Sample(StudyScope(row["study"],row["version"]),row["positive_cells"],row["reference_sha256"]))
    if rows[0].scope.study==rows[1].scope.study:raise ValueError("study isolation requires distinct study IDs")
    logs=value["oracle_log_only"]
    if (not isinstance(logs,list) or not all(isinstance(v,str) and v and v==v.strip() for v in logs)
            or len(set(logs))!=len(logs)):raise ValueError("invalid diagnostic-only log policy")
    return rows,logs
LIB = "Library/Library/Library_eCRF_Specification.xlsx"
def digest(raw): return sha256(raw).hexdigest()
def canonical(x): return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False,ensure_ascii=False,
    default=lambda v:sorted(v) if isinstance(v,(set,frozenset)) else (_ for _ in ()).throw(TypeError(type(v).__name__))).encode()
def freeze(rows):
    raw=canonical(sorted(rows,key=lambda r:r["id"]))
    return raw,digest(raw)

def _design(scope,doc):
    study=doc["study"]; vs=study["versions"]
    if (study["name"]!=scope.study or len(vs)!=1 or vs[0]["versionIdentifier"]!=scope.version
            or len(vs[0]["studyDesigns"])!=1): raise ValueError("unexpected study/version/design")
    return vs[0]["studyDesigns"][0]

def _schedule(scope,doc):
    d=_design(scope,doc)
    acts={a["id"]:a for a in d["activities"]}; encs={e["id"] for e in d["encounters"]}
    if len(acts)!=len(d["activities"]) or len(encs)!=len(d["encounters"]): raise ValueError("duplicate source identity")
    schedule=defaultdict(set)
    for tl in d["scheduleTimelines"]:
        for inst in tl.get("instances",[]):
            e=inst.get("encounterId")
            if e is None: continue
            if e not in encs: raise ValueError("unknown encounter")
            for a in inst.get("activityIds",[]):
                if a not in acts: raise ValueError("unknown activity")
                schedule[a].add(e)
    return schedule,acts

def parse_reference(scope,visits,matrix,library):
    vh,*vrows=visits
    fi,ei=vh.index("FolderOID"),vh.index("USDM Encounter ID")
    mapped={}; encountered=set()
    for r in vrows:
        k,e=r[fi],r[ei]
        if not k: raise ValueError("empty folder")
        if k in mapped or (k!="LOGS" and (not e or e in encountered)):raise ValueError("ambiguous visit identity")
        mapped[k]="LOGS" if k=="LOGS" and not e else e
        if k=="LOGS" and e:raise ValueError("invalid LOGS visit")
        encountered.add(e)
    h,*rows=matrix
    if h[:2]!=("FormOID","FormName") and list(h[:2])!=["FormOID","FormName"]:raise ValueError("invalid form header")
    if h[-2:]!=("LOGS","Source Activity IDs") and list(h[-2:])!=["LOGS","Source Activity IDs"]:raise ValueError("invalid footer columns")
    folders=list(h[2:-1]);mapped.setdefault("LOGS","LOGS")
    if not set(folders)<=set(mapped) or len(set(folders))!=len(folders):raise ValueError("invalid matrix folders")
    out=[];seen=set()
    for r in rows:
        oid=r[0]
        if not isinstance(oid,str) or not oid.strip() or oid in seen or len(r)!=len(h):raise ValueError("duplicate/malformed reference form")
        seen.add(oid)
        if any(x not in (None,"","X") for x in r[2:-1]): raise ValueError("unknown matrix mark")
        aids=[a.strip() for a in re.split("[;,]",r[-1] or "") if a.strip()]
        if len(set(aids))!=len(aids): raise ValueError("duplicate source activity")
        out.append(dict(study=scope.study,version=scope.version,id=oid,kind="library" if oid in library else "new",
                        activities=sorted(aids),cells=[mapped[k] for k,x in zip(folders,r[2:-1]) if x=="X"]))
    return out

def reconstruct(scope,doc,refs,library,*,log_only=()):
    schedule,acts=_schedule(scope,doc)
    gold=set(); scheduled=set(); with_rules=set()
    for r in refs:
        oid=r["id"];ids=r["activities"]
        if not set(ids)<=set(acts):raise ValueError("reference link absent in protocol")
        ens=set().union(*(schedule[a] for a in ids))
        gold|={(oid,e) for e in r["cells"]};scheduled|={(oid,e) for e in ens}
        lg=library.get(oid,{}).get("is_log") is True
        if not (lg and oid in log_only):with_rules|={(oid,e) for e in ens}
        if lg:with_rules.add((oid,"LOGS"))
    def counts(p,g):return dict(tp=len(p&g),fp=len(p-g),fn=len(g-p))
    return dict(schedule_only=counts(scheduled,{c for c in gold if c[1]!="LOGS"}),with_log_rules=counts(with_rules,gold),
            source="reference OIDs + activity links + folder crosswalk; not predictive",library_cells=sum(f in library for f,e in gold),
            new_cells=sum(f not in library for f,e in gold),total=len(gold))

def fit_policy(train,target,doc,refs,forms):
    """Transfer exact source activity names only. Never transfer a study-local activity ID or New OID."""
    if train.study==target.study:raise ValueError("training and target studies overlap")
    sched,acts=_schedule(train,doc); links=defaultdict(set); candidates=defaultdict(set); log_only=[]
    source_sig=digest(canonical(refs))
    for r in refs:
        if r.get("study")!=train.study or r.get("version")!=train.version:raise ValueError("foreign training row")
        if not set(r["activities"])<=set(acts):raise ValueError("unknown training activity")
        member=r["id"] if r["kind"]=="library" and r["id"] in forms else None
        for a in r["activities"]: links[a].add(member)
        if member and forms[member]["is_log"] and set(r["cells"])=={"LOGS"} and any(sched[a] for a in r["activities"]):
            log_only.append(member)
    for a,activity in acts.items():
        # If an activity is not represented, or includes unknown/New forms, do not teach a truncated bundle.
        candidates[activity["name"]].add(tuple(sorted(links[a])) if links[a] and None not in links[a] else ())
    bundles={}
    for name,sets in candidates.items():
        if len(sets)!=1 or not next(iter(sets)):continue
        bundles[name]={"members":list(next(iter(sets))),"citation":f"training-sample:{train.study}/{train.version}:{source_sig}"}
    return dict(bundles=bundles,log_only=sorted(set(log_only)))

def linkage_measures(pred,ref):
    """No top-one 'benefit' from emitting an entire bundle. Denominators are different units."""
    def edges(rows):
        return {(a,r["id"]) for r in rows if r["kind"]=="library" for a in r["activities"]}
    p=set()
    for r in pred:
        if r["kind"]!="library":continue
        if "provenance" in r:
            p.update((w["activity_id"],r["id"]) for w in r["provenance"] if w.get("emitted"))
        elif r.get("cells",True):  # precomputed emitted edges when provenance is unavailable
            p.update((a,r["id"]) for a in r["activities"])
    g=edges(ref);hit=p&g
    expected={a:{f for k,f in g if k==a} for a,_ in g}
    emitted={a:{f for k,f in p if k==a} for a in expected}
    single={a for a in expected if len(expected[a])==1}
    multi=set(expected)-single
    return dict(reference_library_rows=sum(r["kind"]=="library" for r in ref),
                rows_with_correct_edge=len({f for a,f in hit}),
                edges=dict(tp=len(hit),fp=len(p-g),fn=len(g-p)),
                single_choice_exact=dict(correct=sum(emitted[a]==expected[a] for a in single),eligible_activities=len(single)),
                bundle_exact=dict(correct=sum(emitted[a]==expected[a] for a in multi),eligible_activities=len(multi)))

def run_fold(scope,build,target):
    from .recall_alignment import score_forms
    # Freeze predictions before the caller can open this fold's evaluation labels.
    raw,sha=freeze(build()); refs=target()
    pred=json.loads(raw)
    return dict(prediction_sha256=sha,scores=score_forms(pred,refs,study=scope.study,version=scope.version),
                linkage=linkage_measures(pred,refs))

def validate_new_witnesses(scope,doc,rows):
    """A local-ID match alone cannot establish a source-grounded novel form/visit proposal."""
    d=_design(scope,doc); prefix="/study/versions/0/studyDesigns/0/"
    activity_paths={r["id"]:prefix+f"activities/{i}" for i,r in enumerate(d["activities"])}
    graph={(t["id"],inst["id"]):(inst,prefix+f"scheduleTimelines/{j}/instances/{k}")
           for j,t in enumerate(d["scheduleTimelines"]) for k,inst in enumerate(t["instances"])}
    for row in rows:
        if row["kind"]!="proposed_new":continue
        proven_a=set();proven_e=set()
        for w in row["provenance"]:
            aid,eid=w.get("activity_id"),w.get("encounter_id");edges=set(w.get("emitted",[]))
            if not edges:continue
            hit=graph.get((w.get("timeline_id"),w.get("instance_id")))
            evidence=set(w.get("evidence",[]))
            if (w.get("design_id")!=d["id"] or aid not in activity_paths or not hit or eid!=hit[0].get("encounterId")
                    or aid not in hit[0].get("activityIds",[]) or edges!={eid} or eid=="LOGS"
                    or activity_paths[aid] not in evidence or hit[1] not in evidence):
                raise ValueError("New form/visit lacks source-grounded, scoped provenance")
            proven_a.add(aid);proven_e.add(eid)
        if set(row["activities"])!=proven_a or set(row["cells"])!=proven_e:
            raise ValueError("claimed New form/visit differs from its source witnesses")
    return rows

def combine_review(base,experimental):
    """Do not count a missing lexical hit as a New form if another reviewed route found the activity."""
    by_id={r["id"]:deepcopy(r) for r in base}
    known={a for r in base if r["kind"]=="library" and r["cells"] for a in r["activities"]}
    for r in experimental:
        if r["kind"]=="proposed_new" and known.intersection(r["activities"]):continue
        if r["id"] not in by_id:
            by_id[r["id"]]=deepcopy(r);continue
        entry=by_id[r["id"]]
        if entry["kind"]!=r["kind"]:raise ValueError("form kind collision")
        entry["activities"]=sorted(set(entry["activities"])|set(r["activities"]))
        entry["cells"]=sorted(set(entry["cells"])|set(r["cells"]))
        entry["pending"]=sorted((set(entry.get("pending",[]))|set(r.get("pending",[])))-set(entry["cells"]))
        entry["provenance"].extend(r.get("provenance",[]))
    return [by_id[k] for k in sorted(by_id)]

def baseline_review(scope,doc,normalized):
    from .candidate_matrix import build_candidate_matrix
    from .ingest import load_protocol
    rows=build_candidate_matrix(load_protocol(doc),normalized)["rows"]
    out={}
    for cell in rows:
        oid=cell["form_oid"]
        row=out.setdefault(oid,dict(id=oid,kind="library",study=scope.study,version=scope.version,
                            activities=set(),cells=[],pending=[],provenance=[],review_only=True,clinical_signoff=False))
        row["cells"].append(cell["encounter_id"])
        row["activities"].update(w["activity_id"] for w in cell["witnesses"])
        row["provenance"].extend(dict(w,emitted=[cell["encounter_id"]]) for w in cell["witnesses"])
    for r in out.values():r["activities"]=sorted(r["activities"]);r["cells"].sort()
    return [out[k] for k in sorted(out)]

class _Kit:
    def __init__(self,path):
        self.path=Path(path)
        if self.path.stat().st_size>MAX_ARCHIVE:raise ValueError("kit exceeds limit")
    def _raw(self,name,limit):
        with ZipFile(self.path) as z:
            if len(z.infolist())>2048 or z.namelist().count(name)!=1:raise ValueError("missing/duplicate member or archive limit")
            info=z.getinfo(name)
            if info.flag_bits&1 or info.file_size>limit:raise ValueError("unsupported member")
            with z.open(info) as f:return _bounded(f,limit)
    def library(self):
        warnings=[];raw=self._raw(LIB,MAX_BOOK); forms={}
        table=_read_workbook(raw,LIB,{"Forms":("FormOID","FormName","Primary SDTM Domain","Keywords","IsLog"),
                                "Fields":("FormOID","Question Text")},warnings)
        for sheet,r,cite in table:
            if sheet=="Forms":
                oid=r["FormOID"]
                if oid in forms or r["IsLog"] not in ("Yes","No"):raise ValueError("invalid library form")
                forms[oid]=dict(name=r["FormName"],keywords=r.get("Keywords",""),domain=r.get("Primary SDTM Domain"),
                                description=r.get("Description",""),is_log=r["IsLog"]=="Yes",questions=[],fields=[],evidence=[cite])
            else:
                if r["FormOID"] not in forms:raise ValueError("orphan field")
                if r.get("Question Text"):forms[r["FormOID"]]["questions"].append(r["Question Text"])
                forms[r["FormOID"]]["fields"].append(dict(id=r.get("FieldOID"),question=r.get("Question Text"),
                    short_question=r.get("Short Question Text"),datatype=r.get("Data Type"),
                    domain=r.get("SDTM Target Domain"),role=("derived_read_only" if
                    "derived" in str(r.get("Annotation","")).casefold() or "read-only" in str(r.get("Annotation","")).casefold()
                    else "unspecified"),evidence=[cite]))
        if warnings:raise ValueError("missing/malformed library table")
        return forms
    def selection_library(self):
        # This selector consumes only eCRF forms, fields and catalogue annotations.
        from .library import _normalize
        return _normalize([("eCRF_Specification",LIB,self._raw(LIB,MAX_BOOK))])
    def source(self,s):
        if (not re.fullmatch(r"[A-Z]{2,12}-[0-9]{2,8}",s.study) or
            not re.fullmatch(r"[0-9]+\.[0-9]+",s.version)):raise ValueError("invalid study/version")
        # only explicitly named protocol members, including known amendment exports
        with ZipFile(self.path) as z:
            prefix=f"Protocols/Protocols/NEST3.0_Digital_Protocols/{s.study}_USDM_v4_Protocol_V{s.version}"
            pattern=re.compile(re.escape(prefix)+r"(?:_Amendment[0-9]+)?\.json")
            names=[n for n in z.namelist() if pattern.fullmatch(n)]
        if len(names)!=1:raise ValueError("missing/ambiguous source protocol")
        raw=self._raw(names[0],16*1024*1024)
        doc=json.loads(raw);_design(s,doc);return doc
    def reference(self,sample,forms):
        s=sample.scope
        raw=self._raw(f"Collation Lists/Collation Lists/{s.study}_Collation_List.xlsx",MAX_BOOK)
        if digest(raw)!=sample.reference_sha256:raise ValueError("sample bytes differ from registered participant reference")
        with ZipFile(BytesIO(raw)) as parts:
            members=parts.infolist()
            if (len(members)>256 or len({p.filename for p in members})!=len(members) or
                sum(p.file_size for p in members)>16*1024*1024):raise ValueError("invalid workbook")
            for p in members:
                key=p.filename.lower()
                if p.file_size>MAX_XML or "vbaproject" in key or "externallinks" in key:raise ValueError("unexpected workbook part")
                if key.endswith((".xml",".rels")):
                    data=parts.read(p).lower()
                    if b"<!doctype" in data or b"<!entity" in data:raise ValueError("unexpected XML declaration")
        wb=load_workbook(BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            if any((wb[t].max_row or 0)>12000 or (wb[t].max_column or 0)>100 for t in ("Visits","Form_by_Visit")):raise ValueError("large reference")
            result=parse_reference(s,list(wb["Visits"].values),list(wb["Form_by_Visit"].values),forms)
        finally:wb.close()
        if sum(len(r["cells"]) for r in result)!=sample.positive_cells:raise ValueError("frozen reference denominator changed")
        return result

V2_COMPONENTS=frozenset({"field_coverage","lab_route","lesion_bundle"})

def parse_matcher_mode(guarded,research):
    if guarded and research:raise ValueError("research nominations and guarded review are separate profiles")
    return "research_nominations" if research else ("guarded_field_review_v2" if guarded else "v0.14_review")

def matcher_settings(v2,without):
    excluded=frozenset(without)
    if excluded - V2_COMPONENTS or (excluded and not v2):raise ValueError("v2 ablations require --matcher-v2 and a known component")
    return {"v2":True,"v2_components":V2_COMPONENTS-excluded} if v2 else {}

def parse_research_policy(raw,pin):
    if len(raw)>64*1024 or digest(raw)!=pin:raise ValueError("research policy size/digest mismatch")
    def unique(items):
        if len(items)!=len(dict(items)):raise ValueError("duplicate policy key")
        return dict(items)
    policy=json.loads(raw,object_pairs_hook=unique)
    if (not isinstance(policy,dict) or set(policy)!={"profile","log_only"} or
            policy["profile"]!="research-review-policy/1" or not isinstance(policy["log_only"],dict)):
        raise ValueError("wrong research policy schema")
    logs=policy["log_only"]
    if not all(isinstance(v,str) and bool(v.strip()) and v==v.strip() for row in logs.items() for v in row):
        raise ValueError("every log-only assertion needs an OID and a source citation")
    return logs

def evaluate(path,cohort,oracle_logs,*,settings=None,research=False,disabled=(),research_log_only=None):
    from .recall_matcher import predict
    kit=_Kit(path); forms=kit.library(); normalized=kit.selection_library(); report={}
    for index,target_sample in enumerate(cohort):
        train_sample=cohort[1-index]; target=target_sample.scope;train=train_sample.scope;targetdoc=kit.source(target)
        base=[] if research else baseline_review(target,targetdoc,normalized)
        def infer(config):
            return validate_new_witnesses(target,targetdoc,combine_review(base,predict(targetdoc,forms,study=target.study,version=target.version,**(settings or {}),**config)))
        def training_only():
            config=fit_policy(train,target,kit.source(train),kit.reference(train_sample,forms),forms)
            return infer(config)
        source_sha=digest(canonical(targetdoc)); lib_sha=digest(canonical(forms))
        # Source-only first, then each fold gets a fresh fit with its other-study labels only.
        target_reader=lambda:kit.reference(target_sample,forms)
        if research:
            from .research_nominations import nominate
            def research_build():
                # Experimental review hypotheses, never completed sponsor mappings.
                rows=nominate(targetdoc,forms,study=target.study,version=target.version,disabled=disabled,log_only=research_log_only or {})
                return validate_new_witnesses(target,targetdoc,rows)
            modes={"research_nominations_source_only":run_fold(target,research_build,target_reader)}
        else:
            modes={"baseline_source_review":run_fold(target,lambda:base,target_reader),
                   "source_only":run_fold(target,lambda:infer({}),target_reader),
                   "leave_one_study_out":run_fold(target,training_only,target_reader)}
        refs=target_reader()
        # Config from user's diagnosis, used ONLY as a reference-conditioned diagnostic.
        report[target.study]=dict(version=target.version,train=train.study,reference_sha256=target_sample.reference_sha256,source_sha256=source_sha,library_sha256=lib_sha,
            folds=modes,oracle=reconstruct(target,targetdoc,refs,forms,log_only=oracle_logs))
    return dict(studies=report,scope="retrospective participant development samples; not an unseen-study clinical result; expert review pending")

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("kit",type=Path)
    ap.add_argument("--predict",metavar="STUDY",help="write local source-only review proposals; no reference reader")
    ap.add_argument("--research-nominations",action="store_true",help="non-authoritative research profile; no production decisions or reference-trained config")
    ap.add_argument("--research-policy",type=Path,help="optional operator log-only hypotheses, never inferred from the target")
    ap.add_argument("--research-policy-sha256",help="expected digest of separate private research policy")
    ap.add_argument("--matcher-v2",action="store_true",help="use guarded v2 source evidence; off by default")
    ap.add_argument("--without",action="append",choices=sorted(V2_COMPONENTS),default=[],help="v2 ablation, repeatable")
    ap.add_argument("--version",default="1.0",help="versionIdentifier for --predict")
    ap.add_argument("--cohort",type=Path,help="private pre-registered public-sample configuration (evaluation only)")
    ap.add_argument("--cohort-sha256",help="pre-registered SHA-256 of the private configuration")
    args=ap.parse_args()
    try:
        mode=parse_matcher_mode(args.matcher_v2,args.research_nominations)
        settings=matcher_settings(args.matcher_v2,args.without) if not args.research_nominations else {}
    except ValueError as ex:ap.error(str(ex))
    policy={}
    if args.research_policy or args.research_policy_sha256:
        if not (args.research_nominations and args.research_policy and args.research_policy_sha256):
            ap.error("research policy requires --research-nominations and both policy path and digest")
        with args.research_policy.open("rb") as f:policy=parse_research_policy(_bounded(f,64*1024),args.research_policy_sha256)
    if args.predict and (args.cohort or args.cohort_sha256):
        ap.error("source prediction never takes a reference cohort")
    if args.predict:
        from .recall_matcher import predict
        kit=_Kit(args.kit); scope=StudyScope(args.predict,args.version); doc=kit.source(scope)
        if args.research_nominations:
            from .research_nominations import nominate
            rows=nominate(doc,kit.library(),study=scope.study,version=scope.version,disabled=args.without,log_only=policy)
        else:
            rows=combine_review(baseline_review(scope,doc,kit.selection_library()),
                                predict(doc,kit.library(),study=scope.study,version=scope.version,**settings))
        validate_new_witnesses(scope,doc,rows)
        result={"scope":"private research suggestions only; expert review pending","study":scope.study,
                "version":scope.version,"rows":rows,"prediction_sha256":freeze(rows)[1]}
    else:
        if not args.cohort or not args.cohort_sha256:ap.error("evaluation requires --cohort and --cohort-sha256")
        with args.cohort.open("rb") as f: raw=_bounded(f,64*1024)
        cohort,logs=parse_cohort(raw,args.cohort_sha256);result=evaluate(args.kit,cohort,logs,settings=settings,research=args.research_nominations,disabled=args.without,research_log_only=policy)
        result["cohort_sha256"]=args.cohort_sha256
    result["requested_matcher"]=mode
    if args.research_nominations:
        result["disabled_components"]=args.without
        result["research_policy_sha256"]=args.research_policy_sha256
        result["external_log_policy_applied"]=bool(policy)
    if args.matcher_v2:result["enabled_components"]=sorted(settings["v2_components"])
    print(json.dumps(result,sort_keys=True,indent=2,allow_nan=False))

if __name__=="__main__":main()
