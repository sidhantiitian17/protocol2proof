"""Bounded natural-language ledger lookup and read-only evidence graph.

Inputs must be server-compiled StudyCatalog.build results, never client snapshots.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re

from .review import FAMILIES

DIGEST = re.compile(r"[a-f0-9]{64}")
INTENTS = {
    "forms_at_visit": re.compile(r"which draft forms are linked to (.+)", re.I),
    "at_visit": re.compile(r"(?:what (?:is collected|is scheduled)|which activities are scheduled) at (.+)", re.I),
    "visits_for_concept": re.compile(r"(?:when|at which visits) is (.+) collected", re.I),
    "outputs_for_obligation": re.compile(r"(?:which draft outputs depend on|show draft outputs for) (.+)", re.I),
}
LIMIT_ROWS = 200
LIMIT_NODES = 60_000
LIMIT_EDGES = 200_000


class UnsupportedEvidence(ValueError):
    pass


def _head(build: dict, expected: str | None, expected_build: str | None) -> dict:
    ledger = build["ledger"]
    binding = build["source_binding"]
    pin = binding.get("protocol_sha256")
    # A protocol alone does not identify drafts built with a different library.
    build_digest = hashlib.sha256(json.dumps(
        {"ledger":ledger,"artifacts":build["artifacts"],"library":build["library"],"source_binding":binding},
        ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False
    ).encode()).hexdigest()
    if not isinstance(pin, str) or DIGEST.fullmatch(pin) is None:
        status = "evidence_unavailable"
    elif expected is not None and expected != pin:
        status = "stale_source"
    elif expected_build is not None and expected_build != build_digest:
        status = "stale_build"
    elif binding.get("blockers") or build.get("raw_evidence_issues"):
        status = "evidence_unavailable"
    else:
        status = "supported"
    return {"status": status, "study": ledger["study_id"], "version": ledger["version"],
            "source_sha256": pin, "build_sha256":build_digest,"clinical_approval": False, "scope": "compiled_draft_only"}


def _citations(obligation: dict, index: dict) -> list[dict]:
    refs = obligation.get("evidence", [])
    if not isinstance(refs, list) or not refs:
        raise UnsupportedEvidence()
    found = []
    for pointer in sorted(set(refs)):
        digest = index.get(pointer)
        if not isinstance(pointer, str) or not pointer.startswith("/") or not isinstance(digest, str) or not DIGEST.fullmatch(digest):
            raise UnsupportedEvidence()
        found.append({"pointer": pointer, "witness_sha256": digest})
    return found


def _key(value: str | None) -> str:
    return " ".join(str(value or "").casefold().split())


def _occurrence(row: dict, coordinates: dict) -> dict:
    return {"obligation_id": row["id"], "activity_id": row.get("activity_id"),
            "activity": row.get("activity_name"), "concept": row.get("concept"),
            "concept_id": row.get("concept_id"), "encounter_id": row.get("encounter_id"),
            "visit_label": row.get("visit_label"), "condition": row.get("condition"),
            "condition_scopes": row.get("condition_scopes",[]),
            "target_day":row.get("target_day"),"window_before":row.get("window_before"),
            "window_after":row.get("window_after"),"population_status":"not_established_by_this_query",
            "timeline_id": row.get("timeline_id"), "instance_id": row.get("instance_id"),
            "citations": _citations(row, coordinates)}


def _catalogue_source(build: dict, draft: dict) -> dict:
    """A compiled catalogue-row digest is not a publisher signature."""
    wanted = draft.get("library_id")
    matches = [r for r in build["library"].get("collection",[]) if wanted and r.get("id")==wanted]
    if len(matches) != 1:
        raise UnsupportedEvidence()
    item = matches[0]
    refs = item.get("evidence")
    if (item.get("form_oid") != draft.get("form_oid") or item.get("field_oid") != draft.get("field_oid")
            or not isinstance(refs,list) or not refs or not all(isinstance(r,str) and r for r in refs)
            or not set(refs) <= set(draft.get("evidence",[]))):
        raise UnsupportedEvidence()
    digest = hashlib.sha256(json.dumps(item,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    return {"item_id":wanted,"compiled_item_sha256":digest,"declared_refs":sorted(set(refs)),
            "source_kind":"compiled_catalogue_item_not_clinical_approval"}


def _answer_rows(build: dict, intent: str, argument: str) -> tuple[str, list]:
    ledger = build["ledger"]
    all_rows = ledger["obligations"]
    coordinates = ledger["source_coordinates"]
    if intent == "outputs_for_obligation":
        obligations = [row for row in all_rows if row["id"] == argument]
        if len(obligations) != 1:
            return ("ambiguous" if obligations else "not_found"), []
        citations = _citations(obligations[0], coordinates)
        rows = [{"family": family, "row_id": row["id"], "obligation_id": argument, "citations": citations}
                for family in sorted(FAMILIES) for row in build["artifacts"][family]
                if argument in row["obligation_ids"]]
    else:
        # Exact within scoped ledger. Do not substitute a similarly named analyte,
        # select one of two same-labeled visits, or treat absence as a clinical fact.
        if intent in ("at_visit", "forms_at_visit"):
            key = "visit_label"
            identity = ("design_id", "encounter_id")
        else:
            key = "concept"
            identity = ("concept_id",)
        records = [r for r in all_rows if _key(r.get(key)) == _key(argument)]
        if any(not all(r.get(k) for k in identity) for r in records):
            return "evidence_unavailable", []
        if len({tuple(r[k] for k in identity) for r in records}) > 1:
            return "ambiguous", []
        if len(records) > LIMIT_ROWS:
            return "too_many_results", []
        rows = [_occurrence(r, coordinates) for r in records]
        if intent == "forms_at_visit":
            refs = {r["obligation_id"]: r for r in rows}
            rows = [{"family":"ecrf", "row_id":draft["id"], "form_oid":draft["form_oid"],
                     "field_oid":draft.get("field_oid"), "classification":draft["classification"],
                     **refs[oid], "catalogue_source":_catalogue_source(build,draft)}
                    for draft in build["artifacts"]["ecrf"]
                    for oid in draft["obligation_ids"] if oid in refs and draft.get("form_oid")]
    if len(rows) > LIMIT_ROWS:
        return "too_many_results", []
    return ("supported" if rows else "not_found"), rows


def answer(build: dict, question: str, *, expected_sha256: str | None = None, expected_build_sha256: str | None = None) -> dict:
    """Read four published intent families. No arbitrary text generation or writes."""
    out = {**_head(build, expected_sha256, expected_build_sha256), "intent": None, "rows": []}
    if out["status"] != "supported":
        return out
    if not isinstance(question, str) or not 0 < len(question) <= 250 or any(ord(c)<32 for c in question):
        return {**out, "status":"unsupported"}
    phrase = " ".join(question.strip().removesuffix("?").strip().split())
    for intent, grammar in INTENTS.items():
        match = grammar.fullmatch(phrase)
        if match:
            try:
                status, rows = _answer_rows(build, intent, match[1])
            except UnsupportedEvidence:
                status, rows = "evidence_unavailable", []
            return {**out, "status":status, "intent":intent, "rows":rows}
    return {**out, "status":"unsupported"}


def _id(parts) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def lineage(build: dict, *, expected_sha256: str | None = None, expected_build_sha256: str | None = None) -> dict:
    """Export the actual obligation -> source / draft row -> obligation graph.

    These edges encode what the draft compiler used, not sponsor approval.
    """
    head = {**_head(build, expected_sha256, expected_build_sha256), "schema":"protocol2proof.lineage.v1", "nodes":[], "edges":[]}
    if head["status"] != "supported":
        return head
    nodes, edges, obligations, row_ids = {}, set(), {}, set()
    ledger = build["ledger"]

    def add_node(kind, key, **metadata):
        uid = _id([head["build_sha256"], head["source_sha256"], head["study"],head["version"],kind,key])
        nodes.setdefault(uid, {"id":uid, "type":kind, **metadata})
        if len(nodes) > LIMIT_NODES:
            raise UnsupportedEvidence()
        return uid

    def add_edge(origin, rel, target):
        edges.add((origin, rel, target))
        if len(edges) > LIMIT_EDGES:
            raise UnsupportedEvidence()

    try:
        for row in ledger["obligations"]:
            rid = row["id"]
            if not rid or rid in obligations:
                raise UnsupportedEvidence()
            uid = add_node("obligation",rid,obligation_id=rid)
            obligations[rid] = uid
            for citation in _citations(row,ledger["source_coordinates"]):
                target = add_node("source_coordinate",citation["pointer"],**citation)
                add_edge(uid, "cites", target)

        for family in sorted(FAMILIES):
            for row in build["artifacts"][family]:
                rid = row["id"]
                if not rid or (family,rid) in row_ids:
                    raise UnsupportedEvidence()
                row_ids.add((family,rid))
                uid = add_node("draft_row", [family,rid], family=family, row_id=rid)
                if family in {"ecrf","cdash"} and row.get("library_id"):
                    catalogue = _catalogue_source(build,row)
                    cid = add_node("catalogue_item",catalogue["item_id"],**catalogue)
                    add_edge(uid,"selected_catalogue_item",cid)
                    for ref in catalogue["declared_refs"]:
                        link = add_node("declared_library_reference",ref,reference=ref)
                        add_edge(cid,"declares_library_reference",link)
                for obid in row["obligation_ids"]:
                    if obid not in obligations:
                        raise UnsupportedEvidence()
                    add_edge(uid, "derived_from", obligations[obid])
    except (UnsupportedEvidence, KeyError, TypeError):
        return {**head, "status":"evidence_unavailable"}
    return {**head, "nodes":[nodes[i] for i in sorted(nodes)],
            "edges":[{"from":a, "relationship":r, "to":b} for a,r,b in sorted(edges)]}


def main() -> int:
    from .service import StudyCatalog
    parser = argparse.ArgumentParser(description="Read source-grounded draft QA or lineage JSON.")
    parser.add_argument("--study", default="lantern")
    parser.add_argument("--version", default="1")
    parser.add_argument("--sha256")
    sub = parser.add_subparsers(dest="command",required=True)
    sub.add_parser("ask").add_argument("question")
    sub.add_parser("lineage")
    args = parser.parse_args()
    build = StudyCatalog(os.environ.get("P2P_LOCAL_KIT")).build(args.study,args.version)
    result = answer(build,args.question,expected_sha256=args.sha256) if args.command=="ask" else lineage(build,expected_sha256=args.sha256)
    print(json.dumps(result,ensure_ascii=True,sort_keys=True))
    return 0 if result["status"]=="supported" else 2


if __name__ == "__main__":
    raise SystemExit(main())
