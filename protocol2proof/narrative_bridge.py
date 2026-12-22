"""Local operator-authored, citation-replayed narrative to compiler draft preview.

Nothing in this module approves an obligation, claims population applicability,
persists a review decision or changes the selected study catalogue.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from .narrative import MAX_BYTES, NarrativeError, intake
from .service import compile_study

SPAN_KEYS = {"unit_id", "locator", "quote_sha256", "start", "end", "text"}
ROLES = ("activity","concept","visit")
# This small surface checks that the operator selected the right roles, not just
# that each string occurred somewhere in the document. Other grammar stays on hold.
DECLARATION = re.compile(
    r"^(?:the )?(?:site|investigators?|participants?|study team|research team|sponsor|coordinators?) "
    r"(?:must|shall) (?P<activity>(?:record|collect|complete|document|report|perform|assess|measure|review|submit) "
    r"(?P<concept>[^.:;!?]+?)) at (?P<visit>[^.:;!?]+?)[.]?$", re.I)
HEADER = {"study_id":re.compile(r"^(?:study id|protocol id):\s*(?P<value>[A-Za-z0-9_-]{1,80})$",re.I),
          "version":re.compile(r"^(?:protocol )?version:\s*(?P<value>[A-Za-z0-9._-]{1,32})$",re.I)}


def _digest(data) -> str:
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()


def _keys(obj, expected):
    if type(obj) is not dict or obj.keys() != expected:
        raise NarrativeError("invalid_narrative_mapping_shape")


def _verified(span, units):
    _keys(span, SPAN_KEYS)
    uid = span["unit_id"]
    unit = units.get(uid) if isinstance(uid,str) else None
    if (not unit or unit["locator"]!=span["locator"] or unit["quote_sha256"]!=span["quote_sha256"]
            or type(span["start"]) is not int or type(span["end"]) is not int
            or not 0 <= span["start"] < span["end"] <= len(unit["quote"])
            or span["end"]-span["start"] > 512 or unit["quote"][span["start"]:span["end"]] != span["text"]):
        raise NarrativeError("narrative_span_does_not_replay")
    return unit


def _selected_header(kind, span, units):
    unit = _verified(span,units)
    match = HEADER[kind].fullmatch(unit["quote"])
    if not match or match.span("value") != (span["start"], span["end"]):
        raise NarrativeError("unbound_study_or_version_header")
    return span["text"]


def preview(raw: bytes, format: str, proposal: dict) -> dict:
    """Replay a local author's exact study/version and clause selections, then compile a dry-run."""
    _keys(proposal, {"schema","source_sha256","study_id","version","items"})
    if proposal["schema"] != "protocol2proof.narrative-mapping.v1" or not isinstance(proposal["source_sha256"],str):
        raise NarrativeError("invalid_narrative_mapping_schema")
    reading = intake(raw, format, expected_sha256=proposal["source_sha256"])
    units = {u["id"]:u for u in reading["units"]}
    study_id = _selected_header("study_id",proposal["study_id"],units)
    version = _selected_header("version",proposal["version"],units)
    selections = proposal["items"]
    if not isinstance(selections,list) or not 0<len(selections)<=100:
        raise NarrativeError("invalid_mapping_count")
    out = {"schema":"protocol2proof.narrative-preview.v1","source_sha256":reading["source_sha256"],
           "proposal_sha256":_digest(proposal),"status":"scope_review_required",
           "clinical_approval":False,"authenticated_reviewer":False,
           "scope":"operator_authored_selected_clauses_only","population_status":"unassessed",
           "structured_protocol":None,"compiled":None,"source_links":[],"issues":[],
           "unused_unit_count":len(units),"source_format":format}
    for role,pattern in HEADER.items():
        values={hit.group("value") for u in units.values() if (hit:=pattern.fullmatch(u["quote"]))}
        if len(values)>1:
            out["issues"].append({"reason":f"conflicting_{role}_headers"})
    if reading["issues"]:
        out["issues"].append({"reason":"document_coverage_requires_review"})
    authored=[]
    seen=set()
    seen_cells=set()
    for i,item in enumerate(selections,1):
        _keys(item,set(ROLES))
        selected = {role:_verified(item[role],units) for role in ROLES}
        unit = selected["activity"]
        if unit["id"] in seen:
            raise NarrativeError("duplicate_clause_selection")
        seen.add(unit["id"])
        match = DECLARATION.fullmatch(unit["quote"])
        if (unit["decision"] != "candidate" or unit["context_anchor_id"] is not None or not match
                or any(selected[role]["id"]!=unit["id"] or match.span(role)!=(item[role]["start"],item[role]["end"])
                       for role in ROLES)):
            out["issues"].append({"item":i,"locator":unit["locator"],"reason":"scope_or_role_not_verified"})
            continue
        # Preserve distinct source concepts/occurrences instead of merging duplicate
        # names across two different clauses. Ambiguous duplicates require the operator.
        axis = tuple(item[k]["text"].casefold() for k in ("concept","visit"))
        if axis in seen_cells:
            out["issues"].append({"item":i,"locator":unit["locator"],"reason":"repeated_selection_axis"})
            continue
        seen_cells.add(axis)
        authored.append((item,unit))
    out["unused_unit_count"] = len(set(units) - seen - {proposal["study_id"]["unit_id"],proposal["version"]["unit_id"]})
    if out["unused_unit_count"]:
        # An unselected paragraph might narrow a row above/below it. A locator
        # alone cannot rule that out. Never compile the rest as unconditional.
        out["issues"].append({"reason":"unmapped_document_context"})
    if out["issues"]:
        return out
    concepts, acts, visits, insts, links = [], [], {}, [], {}
    for item,unit in authored:
        key=unit["id"]; act_id=f"activity-{key}"
        cid=f"concept-{key}"; vid="visit-"+_digest(item["visit"]["text"])
        concepts.append({"id":cid,"name":item["concept"]["text"]})
        acts.append({"id":act_id,"name":item["activity"]["text"],"biomedicalConceptIds":[cid]})
        visits[vid]={"id":vid,"label":item["visit"]["text"]}
        insts.append({"id":"occurrence-"+key,"encounterId":vid,"activityIds":[act_id]})
        links[act_id]={"unit_id":key,"locator":unit["locator"],"quote_sha256":unit["quote_sha256"],
                       "role_spans":item,"context_anchor_id":unit["context_anchor_id"],
                       "population_status":"unassessed"}
    design={"id":"operator-draft","activities":acts,"encounters":list(visits.values()),
            "scheduleTimelines":[{"id":"operator-draft","instances":insts}]}
    protocol={"study":{"id":study_id,"versions":[{"studyIdentifiers":[{"text":study_id}],
              "versionIdentifier":version,"studyDesigns":[design],"biomedicalConcepts":concepts}]}}
    # No sponsor library, thresholds, visit dates, form assignments, population
    # defaults, vendor or SDTM codes are invented to fill missing evidence.
    compiled=compile_study(protocol,{})
    obs=compiled["study"]["obligations"]
    if len(obs)!=len(authored) or set(o["activity_id"] for o in obs)!=set(links):
        raise NarrativeError("compiled_obligation_identity_mismatch")
    for ob in obs:
        out["source_links"].append({**links[ob["activity_id"]],"obligation_id":ob["id"]})
    out.update(status="compiled_pending_review",structured_protocol=protocol,compiled=compiled)
    return out


def _no_duplicate_keys(pairs):
    result={}
    for k,v in pairs:
        if k in result:
            raise NarrativeError("duplicate_proposal_property")
        result[k]=v
    return result


def main():
    parser=argparse.ArgumentParser(description="Compile an explicitly mapped local narrative draft, never sign off.")
    parser.add_argument("source",type=Path);parser.add_argument("--proposal",required=True,type=Path)
    args=parser.parse_args()
    try:
        with args.source.open("rb") as f: raw=f.read(MAX_BYTES+1)
        with args.proposal.open("rb") as f: data=f.read(512*1024+1)
        if len(data)>512*1024: raise NarrativeError("proposal_size_limit")
        result=preview(raw,args.source.suffix[1:].lower(),json.loads(data,object_pairs_hook=_no_duplicate_keys))
        print(json.dumps(result,ensure_ascii=True,sort_keys=True))
        return 0 if result["status"]=="compiled_pending_review" else 1
    except (OSError,ValueError,RecursionError) as err:
        print(str(err) if isinstance(err,NarrativeError) else "invalid_source_or_mapping",file=sys.stderr)
        return 2

if __name__=="__main__":
    raise SystemExit(main())
