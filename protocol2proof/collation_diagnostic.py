"""Exact form/occurrence/condition agreement for pinned offline diagnostics.

Normalization is a separate reference-custodian responsibility. No blank cells,
fuzzy alignment, reference-trained aliases, or clinical approvals are inferred.
"""
import argparse
import json
from pathlib import Path
import re

from .blind_activity_scoring import _pinned

_SCOPE = ("study","version","source_sha256")
_FIELDS = {"design_id","activity_id","form_oid","axis","encounter_id","occurrence_id","condition_ids","state"}


def _id(value):
    return isinstance(value,str) and 0<len(value)<=256 and value.strip()==value and not any(ord(c)<32 for c in value)


def _cells(doc, scope, role):
    if (set(doc)!={"schema","role","cells",*_SCOPE} or doc["schema"]!="collation-cells/1"
        or doc["role"]!=role or tuple(doc[k] for k in _SCOPE)!=scope or not isinstance(doc["cells"],list)):
        raise ValueError("document scope or shape mismatch")
    seen=set();positive=set();pending=set()
    for row in doc["cells"]:
        if not isinstance(row,dict) or set(row)!=_FIELDS:
            raise ValueError("invalid cell shape")
        if not all(_id(row[k]) for k in ("design_id","activity_id","form_oid")):
            raise ValueError("blank or invalid cell identity")
        axis,visit,inst=row["axis"],row["encounter_id"],row["occurrence_id"]
        if not ((axis=="logs" and visit is None and inst is None) or
                (axis=="scheduled" and _id(visit) and _id(inst) and visit!="LOGS")):
            raise ValueError("invalid or ambiguous occurrence axis")
        cond=row["condition_ids"]
        if not isinstance(cond,list) or not all(map(_id,cond)) or len(set(cond))!=len(cond):
            raise ValueError("invalid or duplicated condition identity")
        if row["state"]=="positive" and (row["form_oid"].casefold() in {"new","unknown","pending"} or
                row["form_oid"].casefold().startswith(("new:","proposed-form-"))):
            raise ValueError("a provisional identity cannot be credited as an official form")
        key=(row["design_id"],row["activity_id"],row["form_oid"],axis,visit,inst,tuple(sorted(cond)))
        if key in seen or row["state"] not in (("positive","pending") if role=="prediction" else ("positive",)):
            raise ValueError("duplicate or nondecisive reference cell")
        seen.add(key)
        (positive if row["state"]=="positive" else pending).add(key)
    return positive,pending


def score_collation(prediction_bytes,reference_bytes,receipt_bytes,*,prediction_sha256,receipt_sha256,expected_source_sha256):
    """Score one registered scope. Digest pins identify bytes, not independent judgment."""
    receipt=_pinned(receipt_bytes,receipt_sha256)
    if (set(receipt)!={"schema","reference_sha256","positive_count",*_SCOPE}
        or receipt["schema"]!="collation-reference-receipt/1" or not _id(receipt["study"])
        or not _id(receipt["version"]) or not isinstance(expected_source_sha256,str)
        or not re.fullmatch("[a-f0-9]{64}",expected_source_sha256)
        or receipt["source_sha256"]!=expected_source_sha256
        or type(receipt["positive_count"]) is not int or receipt["positive_count"]<0):
        raise ValueError("invalid reference receipt or wrong source pin")
    scope=tuple(receipt[k] for k in _SCOPE)
    truth,_=_cells(_pinned(reference_bytes,receipt["reference_sha256"]),scope,"reference")
    if len(truth)!=receipt["positive_count"]:
        raise ValueError("reference denominator mismatch")
    predicted,pending=_cells(_pinned(prediction_bytes,prediction_sha256),scope,"prediction")
    tp=len(predicted&truth)
    return dict(schema="collation-diagnostic-score/1",study=scope[0],version=scope[1],source_sha256=scope[2],
                reference_sha256=receipt["reference_sha256"],receipt_sha256=receipt_sha256,
                status="scored" if truth else "not_scored_no_reference_positives",
                prediction_sha256=prediction_sha256,reference_count=len(truth),predicted=len(predicted),
                tp=tp,fp=len(predicted-truth),fn=len(truth-predicted),pending=len(pending),
                pending_reference_positive=len(pending&truth),
                precision=tp/len(predicted) if predicted and truth else None,
                recall=tp/len(truth) if truth else None,
                expert_review="pending",clinical_approval=False,independence_verified=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("prediction","reference","receipt"):parser.add_argument("--"+key,required=True,type=Path)
    for key in ("prediction","receipt","source"):parser.add_argument("--"+key+"-sha256",required=True)
    a=parser.parse_args()
    def read(p):
        with p.open("rb") as f:return f.read(16*1024*1024+1)
    try:
        result=score_collation(read(a.prediction),read(a.reference),read(a.receipt),prediction_sha256=a.prediction_sha256,
                                receipt_sha256=a.receipt_sha256,expected_source_sha256=a.source_sha256)
    except (OSError,ValueError,RecursionError):
        parser.error("diagnostic artifact or lock validation failed")
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":main()
