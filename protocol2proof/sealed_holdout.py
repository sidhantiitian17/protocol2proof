"""Two-version synthetic release exercise, not clinical validation or a secret test set."""
import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from openpyxl import load_workbook
from .export import SHEETS, build_workbook
from .review import compare
from .service import FAMILIES, compile_study, _envelope
from .workflow import ReviewStore, WorkflowError

_INPUTS = ("protocol-1.json", "protocol-2.json", "catalog.json", "oracle.json")
_VERSION = ("schedule", "fields", "collation", "vendor", "report_ids", "sdtm_targets", "numeric_thresholds")
_PARTS = {
    "amendment": ("added_schedule","removed_schedule","dta_membership_changed","collation_modified"),
    "review": ("attempt","unresolved_accept","old_token_on_amendment","simulated_decision","recorded_events"),
    "export": ("families","nonempty","matching_family_rows","clinical_status","mode"),
}


def _read(root, name, limit=1024*1024):
    # Only fixed local filenames; do not open named links or read beyond cap.
    path=root / name
    if path.is_symlink() or not path.is_file(): raise ValueError("Missing or linked pack member.")
    with path.open("rb") as file: raw=file.read(limit+1)
    if len(raw)>limit: raise ValueError("Oversized pack member.")
    return raw


def _manifest(root, pin):
    manifest=_read(root, "MANIFEST.sha256", 1024)
    if sha256(manifest).hexdigest()!=pin: raise ValueError("Wrong manifest digest.")
    entries={}
    for line in manifest.decode("ascii").splitlines():
        m=re.fullmatch(r"([0-9a-f]{64})  ([a-z0-9.-]+)", line)
        if not m or m[2] in entries or m[2] not in _INPUTS: raise ValueError("Bad manifest.")
        entries[m[2]]=m[1]
    if set(entries)!=set(_INPUTS): raise ValueError("Incomplete manifest.")
    return entries


def _input(root,name,pins):
    raw=_read(root,name)
    if sha256(raw).hexdigest()!=pins[name]: raise ValueError(f"Wrong digest for {name}.")
    return json.loads(raw)


def _rows(book,sheet):
    raw=iter(book[sheet].values); headers=next(raw)
    if len(set(headers))!=len(headers): raise ValueError("Duplicate workbook column.")
    return [dict(zip(headers,r,strict=True)) for r in raw]


def _literal(value):
    if isinstance(value,(list,dict)):
        return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    return value


def _workbook(build, history):
    raw=build_workbook(build, review_history=history)
    with closing(load_workbook(BytesIO(raw),read_only=True)) as book:
        rows={f:_rows(book,s) for f,s in SHEETS.items() if s in book}
        equal=set(rows)==set(FAMILIES)
        for f,exported in rows.items():
            produced=build["artifacts"][f]
            # Compare the entire exported row including nested values against compiler output.
            equal &= len(produced)==len(exported)
            for want,got in zip(produced,exported):
                equal &= (set(want)<=set(got) and
                          all(got[k]==_literal(want.get(k)) for k in got))
        meta=dict(book["Manifest"].values)
        decisions=_rows(book,"Decisions")
        equal &= [tuple(r.get(k) for k in ("row_id","decision","reviewer")) for r in decisions]==[
            tuple(r.get(k) for k in ("row_id","decision","reviewer")) for r in history]
    return rows, {"families":list(rows),"nonempty":all(rows.values()),"matching_family_rows":equal,
                  "clinical_status":meta.get("clinical_status"),"mode":meta.get("mode")}


def _cells(rows,obs,cols):
    return sorted([obs[oid]["activity_id"],obs[oid]["encounter_id"],*[row[c] for c in cols]]
                  for row in rows for oid in json.loads(row["obligation_ids"]))


def _facts(build,rows):
    obs={o["id"]:o for o in build["study"]["obligations"]}
    c=[(r["form_oid"],slot["encounter_id"]) for r in rows["collation"] for slot in json.loads(r["visits"])]
    return {
        "version":build["study"]["version"],
        "schedule":sorted([o["activity_id"],o["encounter_id"]] for o in obs.values()),
        "fields":_cells(rows["ecrf"],obs,("form_oid","field_oid")),
        "collation":sorted([*x] for x in c),
        "vendor":_cells(rows["dta"],obs,("vendor_code","condition")),
        "report_ids":sorted(r["report_id"] for r in rows["reports"] if r.get("report_id") is not None),
        "sdtm_targets":sorted(r["sdtm_target"] for r in rows["sdtm"] if r.get("sdtm_target") is not None),
        "numeric_thresholds":sorted(r["threshold"] for r in rows["dmp"] if r.get("threshold") is not None),
    }


def _attempt(store, build, action, decision):
    try: return store.decide(build, **action, decision=decision)["decision"]
    except WorkflowError as e: return e.code


def _exercise_review(before,after):
    with closing(ReviewStore()) as store:
        queue=store.queue(before)
        choices=[r for r in queue["rows"] if r["family"]=="dta" and r["preview"].get("vendor_code") is None]
        # Exercise all missing vendor codes, never use the oracle to pick the row.
        attempts=[]; accepts=[]; stale=[]; rejected=[]
        source={o["id"]:o for o in before["study"]["obligations"]}
        for row in choices:
            ob=source[row["preview"]["obligation_ids"][0]]
            attempts.append([ob["activity_id"],ob["encounter_id"]])
            action={k:row[k] for k in ("family","row_id","expected_token")}
            action.update(build_id=queue["build_id"], reviewer="synthetic-script",
                          reason="Synthetic fixture: registration lacks a unique vendor code.")
            accepts.append(_attempt(store,before,action,"accept"))
            stale.append(_attempt(store,after,action,"reject"))
            rejected.append(_attempt(store,before,action,"reject"))
        history=[store.history(before),store.history(after)]
    def single(values):
        return values[0] if len(values)==1 else values
    return ({"attempt":single(attempts),"unresolved_accept":single(accepts),
             "old_token_on_amendment":single(stale),"simulated_decision":single(rejected),
             "recorded_events":sum(map(len, history))},history)


def observe(protocols, catalog):
    """Compile and exercise artifacts without access to oracle contents or grading."""
    builds=[compile_study(p,catalog) for p in protocols]
    for b in builds: b["library"]=catalog
    before,after=builds
    review,history=_exercise_review(before,after)
    books=[_workbook(b,h) for b,h in zip(builds,history,strict=True)]
    facts=[_facts(b,rows) for b,(rows,_) in zip(builds,books,strict=True)]
    diff=compare(_envelope(before,catalog),_envelope(after,catalog))
    schedules=[Counter(map(tuple,v["schedule"])) for v in facts]
    added=schedules[1]-schedules[0]; removed=schedules[0]-schedules[1]
    exp={k:v if v==books[1][1][k] else [v,books[1][1][k]] for k,v in books[0][1].items()}
    return {"versions":facts,"review":review,"export":exp,
            "amendment":{"added_schedule":[list(x) for x in sorted(added.elements())],
            "removed_schedule":[list(x) for x in sorted(removed.elements())],
            "dta_membership_changed":any(r["family"]=="dta" for r in diff["added"]+diff["removed"]),
            "collation_modified":any(r["family"]=="collation" for r in diff["modified"])}}


def score(observed,oracle):
    if oracle.get("schema")!="p2p.holdout.oracle.v1" or set(oracle)!={"schema","notes","versions",*_PARTS}:
        raise ValueError("Incomplete or unknown oracle format.")
    versions=oracle["versions"]
    if len(versions)!=2 or len(observed["versions"])!=2 or len({v["version"] for v in versions})!=2:
        raise ValueError("Expected two distinct frozen versions.")
    checks={}
    def match(group,expected,actual,keys):
        if set(expected)!=set(keys): raise ValueError(f"Incomplete or unexpected assertions: {group}")
        for k in keys:
            # Preserve exact JSON types, multiplicity and list order; False is not 0.
            checks[f"{group}:{k}"]=(k in actual and json.dumps(expected[k],sort_keys=True)==json.dumps(actual[k],sort_keys=True))
    for expected,actual in zip(versions,observed["versions"],strict=True):
        if expected.get("version")!=actual.get("version"): raise ValueError("Wrong study revision.")
        match(expected["version"],{k:v for k,v in expected.items() if k!="version"},actual,_VERSION)
    for group,keys in _PARTS.items(): match(group,oracle[group],observed[group],keys)
    failed=[k for k,v in checks.items() if not v]
    return {"status":"FAIL" if failed else "PASS","failed":failed,"checks":checks}


def predict(root: Path, manifest_sha256: str) -> bytes:
    """Can run without oracle.json. Pin these exact bytes out of band before revealing scores."""
    pins=_manifest(root,manifest_sha256)
    inputs=[_input(root,f"protocol-{i}.json",pins) for i in (1,2)]
    observed=observe(inputs,_input(root,"catalog.json",pins))
    packet={"schema":"p2p.holdout.prediction.v1","manifest_sha256":manifest_sha256,"observed":observed}
    return (json.dumps(packet,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()


def grade(root: Path, manifest_sha256: str, submission: bytes, prediction_sha256: str) -> dict:
    """A separate scorer only needs oracle, manifest and the precommitted prediction."""
    pins=_manifest(root,manifest_sha256)
    if len(submission)>1024*1024 or sha256(submission).hexdigest()!=prediction_sha256:
        raise ValueError("Wrong prediction digest or oversized submission.")
    packet=json.loads(submission)
    if not isinstance(packet,dict) or set(packet)!={"schema","manifest_sha256","observed"} or (
        packet["schema"]!="p2p.holdout.prediction.v1" or packet["manifest_sha256"]!=manifest_sha256
    ): raise ValueError("Wrong submission identity.")
    verdict=score(packet["observed"],_input(root,"oracle.json",pins))
    return {**verdict,"manifest_sha256":manifest_sha256,"prediction_sha256":prediction_sha256,
            "observed":packet["observed"],"clinically_validated":False,"scope":"Synthetic design regression only."}


def run(root: Path, manifest_sha256: str) -> dict:
    submission=predict(root,manifest_sha256)
    return grade(root,manifest_sha256,submission,sha256(submission).hexdigest())


def main():
    import sys
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pack",type=Path); p.add_argument("--manifest-sha256",required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--predict",action="store_true",help="Write only exact prediction bytes to stdout")
    mode.add_argument("--grade",type=Path,help="Path to prediction; also requires independent --prediction-sha256")
    p.add_argument("--prediction-sha256")
    a=p.parse_args()
    if bool(a.grade)!=bool(a.prediction_sha256): p.error("--grade and --prediction-sha256 must be used together")
    try:
        if a.predict:
            sys.stdout.buffer.write(predict(a.pack,a.manifest_sha256))
            return 0
        if a.grade:
            raw=_read(a.grade.parent,a.grade.name)
            result=grade(a.pack,a.manifest_sha256,raw,a.prediction_sha256)
        else:
            result=run(a.pack,a.manifest_sha256)
    except (ValueError,KeyError,OSError,TypeError,IndexError) as exc:
        p.exit(2, f"Invalid holdout input or output: {exc}\n")
    print(json.dumps(result,sort_keys=True,indent=2,ensure_ascii=False))
    return 0 if result["status"]=="PASS" else 1

if __name__=="__main__": raise SystemExit(main())
