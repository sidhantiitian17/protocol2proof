"""Local pipeline orchestration. An evidence issue is data, not a passing result."""
import json
from hashlib import sha256
from inspect import signature
import re
from functools import lru_cache, partial
from pathlib import Path
from threading import Lock
from zipfile import ZipFile
from dataclasses import dataclass
from typing import Callable
from . import demo

FAMILIES = ("ecrf","cdash","collation","dta","edit_checks","dmp","reports","sdtm")


@dataclass(frozen=True)
class Stages:
    ingest: Callable
    collection: Callable
    downstream: Callable
    verify: Callable
    compare: Callable


def _production_stages(library, source_payload=None):
    from .ingest import load_protocol
    from .collection import build_collection
    from .downstream import build_downstream
    from .review import verify, compare
    kwargs = {"library":library}
    if source_payload is not None and "source_payload" in signature(verify).parameters:
        kwargs["source_payload"] = source_payload
    return Stages(load_protocol, build_collection, build_downstream, partial(verify, **kwargs), compare)


def compile_study(payload, library, *, stages=None):
    """Compile one nested protocol using a normalized local library, never issue approvals."""
    ops = stages or _production_stages(library, payload)
    return _compile_ledger(ops.ingest(payload), library, ops)


def _compile_ledger(ledger, library, ops):
    collection = ops.collection(ledger, library)
    downstream = ops.downstream(ledger, collection, library)
    artifacts = {k: list(collection.get(k, [])) + list(downstream.get(k, [])) for k in FAMILIES}
    artifacts["warnings"] = [w for group in (ledger, collection, downstream)
                             for w in group.get("warnings", [])]
    verification = ops.verify(ledger, {k:artifacts[k] for k in FAMILIES})
    result = {"study":ledger, "artifacts":artifacts, "verification":verification, "comparison":None}
    result["readiness"] = _draft_readiness(result)
    return result


def _draft_readiness(compiled):
    """Keep a shape/evidence check distinct from M11 coverage and human sign-off."""
    issues = compiled["verification"].get("issues", [])
    unresolved = {family: sum(1 for r in compiled["artifacts"][family]
                      if r.get("classification") not in {"Reused","Modified","New"}
                      or r.get("unresolved") or r.get("uncertain") or r.get("ambiguities"))
                  for family in FAMILIES}
    reconciliation = compiled.get("reconciliation") or {}
    m11 = reconciliation.get("readiness", reconciliation.get("status", "not_provided"))
    blockers = ["HUMAN_REVIEW_REQUIRED"]
    if not compiled["verification"].get("ok"):
        blockers.append("STRUCTURAL_OR_EVIDENCE_ISSUES")
    if sum(unresolved.values()):
        blockers.append("UNRESOLVED_DRAFT_ROWS")
    if m11 != "schedule_cells_match":
        blockers.append("M11_NOT_PROVIDED" if m11 == "not_provided" else "M11_COVERAGE_REQUIRES_REVIEW")
    if compiled["artifacts"].get("warnings"):
        blockers.append("GENERATION_WARNINGS")
    blockers.extend(compiled.get("source_binding",{}).get("blockers",[]))
    if compiled.get("library_diagnostics"):
        blockers.append("LIBRARY_DIAGNOSTICS")
    return {"status":"draft_review_required", "structural_ok":bool(compiled["verification"].get("ok")),
            "structural_issue_count":len(issues), "m11":m11,
            "m11_unevaluated_cells":reconciliation.get("counts",{}).get("unevaluated"),
            "unresolved_rows":sum(unresolved.values()), "unresolved_by_family":unresolved,
            "blockers":blockers, "scope":"Generated draft, not clinical or submission approval."}


def compile_demo(version=1, *, stages=None):
    library = demo.library()
    ops = stages or _production_stages(library)
    result = compile_study(demo.protocol(version), library, stages=stages)
    if version == 2:
        prior = compile_study(demo.protocol(1), library, stages=stages)
        def envelope(r):
            return {"ledger":r["study"], "artifacts":{k:r["artifacts"][k] for k in FAMILIES}}
        result["comparison"] = ops.compare(envelope(prior), envelope(result))
    return result


_PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
_SOURCE = re.compile(r"([A-Z]{2,12}-[0-9]{2,8})_USDM_v4_Protocol_V([0-9]+\.[0-9]+)((?:_Amendment[0-9]+)?)\.json")
_MAX_MEMBER = 32 * 1024 * 1024


def configured_crosswalk(environ):
    """Operator-only inputs: package pins are checked against a separately selected registry.

    Registry supplies inline UTF-8 JSON documents. It cannot name files/URLs for
    the process to follow. No HTTP endpoint can install a new trust source.
    """
    pkg, registry = (environ.get(k) for k in ("P2P_CROSSWALK_PACKAGE","P2P_CROSSWALK_REGISTRY"))
    if not pkg and not registry: return {}
    if not pkg or not registry: raise ValueError("Configure both crosswalk package and registry")
    p, r = Path(pkg), Path(registry)
    if p.resolve()==r.resolve(): raise ValueError("Use separate operator package and registry files")
    def read(path,cap):
        if path.suffix.lower()!=".json" or path.is_symlink() or not path.is_file():
            raise ValueError("Expected a local JSON file")
        with path.open("rb") as stream: raw=stream.read(cap+1)
        if len(raw)>cap: raise ValueError("Operator JSON exceeds size limit")
        def unique(pairs):
            obj={}
            for k,v in pairs:
                if k in obj: raise ValueError("Ambiguous duplicate property in operator JSON")
                obj[k]=v
            return obj
        obj=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(obj,dict): raise ValueError("Expected JSON object")
        return obj
    package, entries=read(p,128*1024),read(r,32*1024*1024)
    ident=package.get("study_id"),package.get("version")
    if not all(isinstance(k,str) and k.strip() for k in ident) or len(entries)!=5:
        raise ValueError("Incomplete operator crosswalk configuration")
    pinned={}
    for key, entry in entries.items():
        if not isinstance(entry,dict) or not isinstance(entry.get("data_utf8"),str) or "data" in entry:
            raise ValueError("Registry entries need inline data_utf8")
        raw=entry["data_utf8"].encode()
        if len(raw)>4*1024*1024: raise ValueError("Crosswalk source exceeds limit")
        pinned[key]={**{k:v for k,v in entry.items() if k!="data_utf8"},"data":raw}
    return {ident:(package,pinned)}


def _library_from_zip(path):
    from .library import load_library_zip
    return load_library_zip(path)


def _reconcile_docx(raw, ledger):
    from .reconcile import compare_docx
    return compare_docx(raw, ledger)


def _envelope(result, library):
    return {"ledger":result["study"], "artifacts":{k:result["artifacts"][k] for k in FAMILIES},
            "library":library,"source_binding":result.get("source_binding",{}),
            "raw_evidence_issues":[i for i in result.get("verification",{}).get("issues",[])
                                   if i["code"] in {"SOURCE_VALUE_MISMATCH","SOURCE_OWNER_MISMATCH","DANGLING_PROTOCOL_POINTER"}]}


def _version_sort(v):
    return tuple(int(token) for token in v.split("."))


class StudyCatalog:
    """Only synthetic studies or server-allowlisted entries of one operator-selected participant ZIP.

    No client file paths, arbitrary archive member reads, archive extraction, or remote URLs.
    Restart the server after replacing the operator's kit.
    """
    def __init__(self, kit=None, *, library_reader=_library_from_zip, reconciler=_reconcile_docx, crosswalk_inputs=None, rule_inputs=None):
        self._kit = Path(kit) if kit else None
        self._library_reader, self._reconcile = library_reader, reconciler
        self._members = {}
        self.uploads, self.upload_lock = {}, Lock()       # opened this session, never written to disk
        self.document_receipts = {}
        self._private_library = None
        self._crosswalk_inputs = dict(crosswalk_inputs or {})
        from copy import deepcopy
        self._rule_inputs = deepcopy(rule_inputs or {})
        from . import workbook_tutorial
        tutorial_crosswalk,tutorial_rules=workbook_tutorial.inputs()
        if workbook_tutorial.KEY in self._crosswalk_inputs or workbook_tutorial.KEY in self._rule_inputs:
            raise ValueError("Reserved synthetic workbook study identity")
        self._crosswalk_inputs[workbook_tutorial.KEY]=tutorial_crosswalk
        self._rule_inputs[workbook_tutorial.KEY]=tutorial_rules
        self._crosswalk_cache = lru_cache(maxsize=12)(self._evaluate_crosswalk)
        if self._kit:
            self._identity=self._signature()
            with ZipFile(self._kit) as archive:
                names = archive.namelist()
                if len(names)>10_000:
                    raise ValueError("Too many archive entries")
                from collections import Counter
                counts=Counter(n for n in names if n.startswith(_PREFIX))
                for name in counts:
                    match=_SOURCE.fullmatch(name[len(_PREFIX):])
                    if not match: continue
                    study, version, amend=match.groups()
                    doc=f"{_PREFIX}{study}_Protocol_V{version}{amend}_ICH-M11.docx"
                    if counts[name]!=1 or counts[doc]>1 or (study,version) in self._members:
                        raise ValueError("Ambiguous protocol or companion document")
                    self._members[study,version]=(name,doc if counts[doc] else None)
            if not self._members: raise ValueError("No allowlisted participant study protocols found")
        # Per-catalog caches: bounded cardinality, no persistence or shared private study state.
        self._occurrence_graph=lru_cache(maxsize=12)(self._read_occurrence_graph)
        self._inputs=lru_cache(maxsize=12)(self._read_inputs)
        self._compiled=lru_cache(maxsize=12)(self._compile)

    def _signature(self):
        st=self._kit.stat()
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns

    def _unchanged(self):
        if self._kit and self._identity!=self._signature():
            raise ValueError("The local kit changed. Restart to select a fresh snapshot.")

    def register(self,study,version,payload,digest):
        self.uploads[study,version]=(payload,digest)
        self._members={**self._members,(study,version):(None,None)}

    def unregister(self,study,version):
        self.uploads.pop((study,version),None)
        self.document_receipts.pop((study,version),None)
        self._members={k:v for k,v in self._members.items() if k!=(study,version)}
        for cache in (self._occurrence_graph,self._inputs,self._compiled,self._crosswalk_cache): cache.cache_clear()

    def list(self):
        supplied={s for s,v in self._members if (s,v) not in self.uploads}
        studies={"lantern":["1","2"],"orbit":["1"],"lantern-workbook":["1"]}
        for study,version in self._members:
            studies.setdefault(study,[]).append(version)
        return {"default_study":"lantern","studies":[
            {"id":s, "label":{"lantern":"Lantern","orbit":"Orbit","lantern-workbook":"Lantern · Eight-family tutorial"}.get(s,s),
             "source":"synthetic" if s in {"lantern","orbit","lantern-workbook"} else "private_participant_kit" if s in supplied else "opened_this_session",
             "version_sources":{v:("opened_this_session" if (s,v) in self.uploads else "private_participant_kit" if (s,v) in self._members else "synthetic") for v in versions},
             "versions":sorted(versions,key=_version_sort)}
            for s,versions in studies.items()]}

    def _read_inputs(self, study, version):
        if study=="lantern" and version in {"1","2"}:
            return demo.protocol(int(version)),demo.library(),None,None
        if study=="lantern-workbook" and version=="1":
            return demo.protocol(study_id="SYNTH-LANTERN-WORKBOOK"),demo.library(),None,None
        if study=="orbit" and version=="1":
            return demo.other_protocol(),demo.library(),None,None
        names=self._members[study,version]
        if (study,version) in self.uploads:
            payload,raw_sha=self.uploads[study,version]
            if self._private_library is None:
                self._private_library=self._library_reader(self._kit)
            self._unchanged()
            return payload,self._private_library,None,raw_sha
        with ZipFile(self._kit) as archive:
            def read(name):
                if not name: return None
                info=archive.getinfo(name)
                if info.file_size>_MAX_MEMBER or info.flag_bits & 1:
                    raise ValueError("Unsupported private protocol member")
                with archive.open(info) as f:
                    raw=f.read(_MAX_MEMBER+1)
                if len(raw)>_MAX_MEMBER: raise ValueError("Protocol member exceeds limit")
                return raw
            raw,doc=read(names[0]),read(names[1])
            payload=json.loads(raw)
        if self._private_library is None:
            self._private_library=self._library_reader(self._kit)
        self._unchanged()
        return payload,self._private_library,doc,sha256(raw).hexdigest()

    def _compile(self,study,version):
        payload,library,doc,raw_sha=self._inputs(study,version)
        out=compile_study(payload,library)
        if (study,version) in self._members and (str(out["study"]["study_id"])!=study or
            str(out["study"]["version"])!=version):
            raise ValueError("Private filename does not match the study identity inside it")
        out["reconciliation"] = self._reconcile(doc,out["study"]) if doc else {"status":"not_provided"}
        recon=out["reconciliation"]
        digest=lambda obj:sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        severe={"IDENTITY_MISMATCH","IDENTITY_UNVERIFIED","MISSING_IN_LEDGER","EXTRA_IN_LEDGER"}
        blockers=sorted({i["code"] for i in recon.get("issues",[]) if i.get("code") in severe})
        scope="conflicting_companion" if blockers else ("protocol_and_m11_draft" if doc and recon.get("readiness")=="schedule_cells_match" else "usdm_only_draft")
        out["source_binding"]={"protocol_sha256":raw_sha or digest(payload),
            "protocol_hash_basis":"original_bytes" if raw_sha else "canonical_synthetic_json",
            "companion_sha256":sha256(doc).hexdigest() if doc else None,"reconciliation_sha256":digest(recon),
            "scope":scope,"blockers":blockers}
        out["library_diagnostics"]=library.get("diagnostics",[])
        out["readiness"] = _draft_readiness(out)
        return out

    def current_view(self,study,version):
        """Only the selected version; do not compile or compare previous sources."""
        self._unchanged()
        return self._compiled(study,version)

    def view(self,study,version,*,include_previous=True):
        out=self.current_view(study,version)
        if not include_previous: return out
        versions=next(s["versions"] for s in self.list()["studies"] if s["id"]==study)
        i=versions.index(version)
        if not i: return out
        return {**out,"comparison":self.compare(study,versions[i-1],study,version)}

    def build(self,study,version):
        self._unchanged()
        return _envelope(self._compiled(study,version),self._inputs(study,version)[1])

    def _read_occurrence_graph(self,study,version):
        from .occurrence_scope import build_occurrence_graph
        payload,_,_,raw_sha=self._inputs(study,version)
        graph=build_occurrence_graph(payload)
        if (study,version) in self._members and (graph["study_id"],graph["version"])!=(study,version):
            raise ValueError("Private filename does not match the study identity inside it")
        # Keep original byte identity distinct from canonical JSON identity.
        graph["protocol_sha256"]=raw_sha or graph["source_sha256"]
        graph["protocol_hash_basis"]="original_bytes" if raw_sha else "canonical_synthetic_json"
        return graph

    def occurrence_graph(self,study,version):
        self._unchanged()
        return self._occurrence_graph(study,version)

    def dmp_candidates(self, study, version):
        """Catalogue reading list only: never part of the build or export."""
        from .dmp_candidates import review_candidates
        self._unchanged()
        return review_candidates(self._compiled(study,version)["study"],self._inputs(study,version)[1])

    def crosswalk(self, study, version):
        self._unchanged()
        return self._crosswalk_cache(study, version)

    def _evaluate_crosswalk(self, study, version):
        build = self.build(study, version)
        ledger = build["ledger"]
        key = ledger["study_id"], ledger["version"]
        if key in self._crosswalk_inputs:
            package, registry = self._crosswalk_inputs[key]
        elif study=="lantern" and version=="1":
            from .crosswalk import synthetic_crosswalk
            package, registry = synthetic_crosswalk()
        else:
            return {"scope":"not_configured", "counts":{}, "rows":[], "build_id":None, "blockers":[]}
        from .crosswalk import evaluate_crosswalk
        evaluated=evaluate_crosswalk(ledger,package,registry,occurrence_graph=self.occurrence_graph(study,version))
        # Never mix acquisition candidates or status flags into generated / approved artifacts.
        public={k:v for k,v in evaluated.items() if k!="library"}
        def digest(v):
            return sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        from .reviewed_rule_export import parse_source
        pin,_=parse_source(self._rule_inputs.get(key),*key)
        if pin:
            public["source_manifest"]={**public["source_manifest"],"downstream_rules":pin}
        bid=digest({"design":build,"package":package,"evaluation":public})
        return {**public,"scope":"synthetic_example" if public["synthetic"] else "operator_pinned",
                "blockers":build["source_binding"].get("blockers", []),"build_id":bid,
                "rows":[{**row,"review_key":digest([bid,row])} for row in public["rows"]]}

    def reviewed_sponsor_draft(self,study,version,view,build_id):
        from .sponsor_usage import materialize
        from .reviewed_rule_export import parse_source, project
        draft=materialize(view,build_id)
        build=self.build(study,version)
        key=(build["ledger"]["study_id"],build["ledger"]["version"])
        pin,rules=parse_source(self._rule_inputs.get(key),*key)
        if key!=(draft["study_id"],draft["version"]) or pin!=draft["source_manifest"].get("downstream_rules"):
            raise ValueError("Rule pin or study changed")
        return project(draft,pin,rules,build["ledger"],build["library"])

    def compare(self,study,version,other_study,other_version):
        from .review import compare
        before, after = self.build(study,version), self.build(other_study,other_version)
        result = compare(before,after)
        result["comparison_kind"] = "cross_study" if study != other_study else "within_study"
        if study != other_study:
            from .study_comparison import compare_profiles
            result["study_profile_comparison"] = compare_profiles(before,after)
        if study == other_study and version != other_version:
            from .selective_window import audit_window_patch
            result["selective_window_audit"] = audit_window_patch(before,after)
            from .family_impact import audit_families
            result["family_impact"] = audit_families(before,after)
        return result

    def source(self,study,version,pointer):
        ledger=self.build(study,version)["ledger"]
        if not pointer.startswith("/") or not any(pointer in r["evidence"] for r in ledger["obligations"]):
            raise KeyError("not a cited pointer")
        value=self._inputs(study,version)[0]
        for part in pointer[1:].split("/"):
            part=part.replace("~1","/").replace("~0","~")
            value=value[int(part)] if isinstance(value,list) else value[part]
        return {"pointer":pointer,"value":value}

    def question(self,study,version,text):
        """Exact, case-insensitive entity lookup; never guesses a protocol answer."""
        term=" ".join(text.casefold().split())
        rows=[r for r in self.build(study,version)["ledger"]["obligations"] if term and
              any(term==str(r.get(k) or "").casefold() for k in ("id","activity_id","concept","test_code","visit_label"))]
        return {"status":"supported" if rows else "unsupported",
                "answer":f"{len(rows)} matching source obligation(s)." if rows else
                         "No exact concept, visit label, identifier or test code matched the ledger.",
                "evidence":list(dict.fromkeys(e for r in rows for e in r["evidence"])),
                "rows":rows}


if __name__ == "__main__":
    import argparse,os
    parser=argparse.ArgumentParser(description="Compile a private or synthetic protocol locally")
    parser.add_argument("--demo",type=int,choices=(1,2))
    parser.add_argument("--study",default="lantern")
    parser.add_argument("--version",default="1")
    parser.add_argument("--list",action="store_true")
    parser.add_argument("--xlsx",type=Path,help="Write draft-only 8-sheet workbook")
    args=parser.parse_args()
    catalog=StudyCatalog(os.environ.get("P2P_LOCAL_KIT"),crosswalk_inputs=configured_crosswalk(os.environ))
    selected=("lantern",str(args.demo)) if args.demo else (args.study,args.version)
    if args.list:
        print(json.dumps(catalog.list(),indent=2))
    elif args.xlsx:
        from .export import build_workbook
        output=build_workbook(catalog.view(*selected),mode="draft")
        with args.xlsx.open("xb") as f: f.write(output)
    else:
        print(json.dumps(catalog.view(*selected),indent=2,ensure_ascii=False))
