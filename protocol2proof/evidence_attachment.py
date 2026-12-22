"""Read an explicitly selected, independently pinned local result; disclose aggregates only."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

from .blind_validation import digest

LIMIT = 16 * 1024 * 1024


def require(test):
    if not test:
        raise ValueError("Local evaluation has invalid scope, provenance or counts")


def pin(value):
    return isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value) is not None


def unique_pairs(items):
    out=dict(items)
    require(len(out)==len(items))
    return out


def read_selected(path, expected):
    require(pin(expected))
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as handle:
        info=os.fstat(handle.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size<=LIMIT)
        raw=handle.read(LIMIT+1)
    require(len(raw)<=LIMIT and sha256(raw).hexdigest()==expected)
    return json.loads(raw,object_pairs_hook=unique_pairs)


def selection(base, manifest, result):
    from .selection_metrics import score_manifest
    reconstructed=score_manifest(manifest,digest(manifest))
    require(digest(reconstructed)==digest(result))
    rows=[row for row in reconstructed["studies"] if (row["study"],row["version"])==(base["study_id"],base["version"])]
    require(len(rows)==1)
    row=rows[0]
    out={key:[row[key]["numerator"],row[key]["denominator"]] for key in ("reference_precision","reference_recall","coverage")}
    return {**out,"reference_misses":row["reference_misses"],"evaluation_mode":"partial_reference",
            "limit":"Compared with a partial reference. A cited pending item is not an adjudicated abstention."}


def adjudication(base, packet, result):
    from .candidate_adjudication import RESPONSES
    require(packet["schema"]=="blind-cell-packet/1" and result["schema"]=="adjudicated-cells/1" and
            digest(packet)==result["pack_sha256"] and type(result["expert_verified"]) is int and
            result["expert_verified"]==0 and result["clinical_signoff"] is False)
    require(result["evaluation_mode"] in {"synthetic","self_attested_private"} and
            all(pin(p) for p in result["ballot_pins"]) and len(set(result["ballot_pins"]))==len(result["ballot_pins"])==2
            and pin(result["judgment_sha256"]))
    source=base["study_id"],base["version"],base["source_sha256"]
    items=packet["items"]
    require(60<=len(items)<=100 and all((i["study"],i["version"],i["source_sha256"])==source for i in items))
    ids={i["item"] for i in items}
    rows=result["rows"]
    require(type(result["selected"]) is int and result["selected"]==len(items)==len(ids)==len(rows) and
            ids=={r["item"] for r in rows} and
            all(r["decision"] in RESPONSES and r["resolution"] in {"third_adjudication","rater_agreement"} for r in rows))
    counts=Counter(r["decision"] for r in rows)
    disagreements=sum(r["resolution"]=="third_adjudication" for r in rows)
    require(type(result["disagreements"]) is int and result["disagreements"]==disagreements)
    mode="synthetic" if base["source_kind"]=="synthetic" else result["evaluation_mode"]
    return dict(selected=len(items),disagreements=disagreements,decisions={k:counts[k] for k in RESPONSES},
                evaluation_mode=mode,limit="Packet and result counts checked; ballots and reviewer independence not authenticated.")


def project(base, entry):
    from . import selection_metrics,candidate_adjudication
    require(set(entry)=={"manifest","report","run","run_sha256"})
    manifest,result,run=(entry[k] for k in ("manifest","report","run"))
    require(set(run)=={"producer","producer_sha256","input_sha256","output_sha256"} and digest(run)==entry["run_sha256"])
    choices={"candidate_adjudication":(candidate_adjudication,adjudication),"selection_metrics":(selection_metrics,selection)}
    require(run["producer"] in choices)
    module,fn=choices[run["producer"]]
    require(run["producer_sha256"]==sha256(Path(module.__file__).read_bytes()).hexdigest() and
            run["input_sha256"]==digest(manifest) and run["output_sha256"]==digest(result))
    return {**fn(base,manifest,result),**run,"run_sha256":entry["run_sha256"],"authority":"owner_asserted_scope",
            "clinical_signoff":False,"expert_verified":0}


def attach_local(base, environ):
    path,expected=(environ.get(k) for k in ("P2P_EVALUATION_BUNDLE","P2P_EVALUATION_SHA256"))
    if path is None and expected is None:
        return base
    try:
        require(bool(path) and pin(expected))
        cfg=read_selected(path,expected)
        require(set(cfg)=={"schema","study_id","version","protocol_sha256","ladder_base_sha256","authority","evidence"}
                and cfg["schema"]=="local-evaluation-binding/1" and cfg["authority"]=="owner_asserted_scope")
        require((cfg["study_id"],cfg["version"],cfg["protocol_sha256"],cfg["ladder_base_sha256"])==
                (base["study_id"],base["version"],base["source_sha256"],base["record_sha256"]))
        require(isinstance(cfg["evidence"],list) and 1<=len(cfg["evidence"])<=2)
        rows=[project(base,e) for e in cfg["evidence"]]
        require(len({r["producer"] for r in rows})==len(rows))
    except (OSError,UnicodeError,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
        raise ValueError("Owner-selected evidence could not be verified for this study version") from exc
    record={k:v for k,v in base.items() if k!="record_sha256"}
    record.update(linked_evaluations=rows,owner_bundle_sha256=expected,base_record_sha256=base["record_sha256"])
    return {**record,"record_sha256":digest(record)}
