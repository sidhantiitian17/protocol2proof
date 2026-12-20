"""Local pipeline orchestration. An evidence issue is data, not a passing result."""
import json
import re
from functools import lru_cache, partial
from pathlib import Path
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


def _production_stages(library):
    from .ingest import load_protocol
    from .collection import build_collection
    from .downstream import build_downstream
    from .review import verify, compare
    return Stages(load_protocol, build_collection, build_downstream, partial(verify, library=library), compare)


def compile_study(payload, library, *, stages=None):
    """Compile one nested protocol using a normalized local library, never issue approvals."""
    ops = stages or _production_stages(library)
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
    result = compile_study(demo.protocol(version), library, stages=ops)
    if version == 2:
        prior = compile_study(demo.protocol(1), library, stages=ops)
        def envelope(r):
            return {"ledger":r["study"], "artifacts":{k:r["artifacts"][k] for k in FAMILIES}}
        result["comparison"] = ops.compare(envelope(prior), envelope(result))
    return result


_PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
_SOURCE = re.compile(r"([A-Z]{2,12}-[0-9]{2,8})_USDM_v4_Protocol_V([0-9]+\.[0-9]+)((?:_Amendment[0-9]+)?)\.json")
_MAX_MEMBER = 32 * 1024 * 1024


def _library_from_zip(path):
    from .library import load_library_zip
    return load_library_zip(path)


def _reconcile_docx(raw, ledger):
    from .reconcile import compare_docx
    return compare_docx(raw, ledger)


def _envelope(result, library):
    return {"ledger":result["study"], "artifacts":{k:result["artifacts"][k] for k in FAMILIES},
            "library":library}


def _version_sort(v):
    return tuple(int(token) for token in v.split("."))


class StudyCatalog:
    """Only synthetic studies or server-allowlisted entries of one operator-selected participant ZIP.

    No client file paths, arbitrary archive member reads, archive extraction, or remote URLs.
    Restart the server after replacing the operator's kit.
    """
    def __init__(self, kit=None, *, library_reader=_library_from_zip, reconciler=_reconcile_docx):
        self._kit = Path(kit) if kit else None
        self._library_reader, self._reconcile = library_reader, reconciler
        self._members = {}
        self._private_library = None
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
        self._inputs=lru_cache(maxsize=12)(self._read_inputs)
        self._compiled=lru_cache(maxsize=12)(self._compile)

    def _signature(self):
        st=self._kit.stat()
        return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns

    def _unchanged(self):
        if self._kit and self._identity!=self._signature():
            raise ValueError("The local kit changed. Restart to select a fresh snapshot.")

    def list(self):
        studies={"lantern":["1","2"],"orbit":["1"]}
        for study,version in self._members:
            studies.setdefault(study,[]).append(version)
        return {"default_study":"lantern","studies":[
            {"id":s, "label":{"lantern":"Lantern","orbit":"Orbit"}.get(s,s),
             "source":"synthetic" if s in {"lantern","orbit"} else "private_participant_kit",
             "versions":sorted(versions,key=_version_sort)}
            for s,versions in studies.items()]}

    def _read_inputs(self, study, version):
        if study=="lantern" and version in {"1","2"}:
            return demo.protocol(int(version)),demo.library(),None
        if study=="orbit" and version=="1":
            return demo.other_protocol(),demo.library(),None
        names=self._members[study,version]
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
            payload, doc = json.loads(read(names[0])),read(names[1])
        if self._private_library is None:
            self._private_library=self._library_reader(self._kit)
        self._unchanged()
        return payload,self._private_library,doc

    def _compile(self,study,version):
        payload,library,doc=self._inputs(study,version)
        out=compile_study(payload,library)
        if (study,version) in self._members and (str(out["study"]["study_id"])!=study or
            str(out["study"]["version"])!=version):
            raise ValueError("Private filename does not match the study identity inside it")
        out["reconciliation"] = self._reconcile(doc,out["study"]) if doc else {"status":"not_provided"}
        out["library_diagnostics"]=library.get("diagnostics",[])
        out["readiness"] = _draft_readiness(out)
        return out

    def view(self,study,version):
        self._unchanged()
        out=self._compiled(study,version)
        versions=next(s["versions"] for s in self.list()["studies"] if s["id"]==study)
        i=versions.index(version)
        if not i: return out
        return {**out,"comparison":self.compare(study,versions[i-1],study,version)}

    def build(self,study,version):
        self._unchanged()
        return _envelope(self._compiled(study,version),self._inputs(study,version)[1])

    def compare(self,study,version,other_study,other_version):
        from .review import compare
        return compare(self.build(study,version),self.build(other_study,other_version))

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
    catalog=StudyCatalog(os.environ.get("P2P_LOCAL_KIT"))
    selected=("lantern",str(args.demo)) if args.demo else (args.study,args.version)
    if args.list:
        print(json.dumps(catalog.list(),indent=2))
    elif args.xlsx:
        from .export import build_workbook
        output=build_workbook(catalog.view(*selected),mode="draft")
        with args.xlsx.open("xb") as f: f.write(output)
    else:
        print(json.dumps(catalog.view(*selected),indent=2,ensure_ascii=False))
