"""A review reading list. Matching a phrase does not establish study applicability.

Only the pre-existing input records below are examined. Do not feed these results
into the workflow compiler, approval store, threshold checker or blinded scorer.
"""
from collections import Counter, defaultdict
import re


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _words(value):
    return " ".join(value.casefold().split()) if _text(value) else ""


def _evidence(row):
    refs = row.get("evidence")
    return list(refs) if isinstance(refs, list) and refs and all(map(_text, refs)) else []


def _unique_records(rows):
    identified = [r for r in rows if isinstance(r, dict) and _text(r.get("id"))]
    counts = Counter(r["id"] for r in identified)
    return {r["id"]: r for r in identified if counts[r["id"]]==1 and _evidence(r)}


def _report_reference(rid, reports):
    if rid is None or rid == "":
        return dict(id=None, status="not_specified", label=None, evidence=[])
    rec = reports.get(rid) if _text(rid) else None
    return dict(id=rid if _text(rid) else None, status="catalogue_reference" if rec else "unresolved",
                label=rec.get("label") if rec else None, evidence=_evidence(rec) if rec else [])


def review_candidates(ledger: dict, library: dict) -> dict:
    """Return grouped evidence for human triage, not executable rules or report assignments."""
    records = library.get("dmp", [])
    eligible = defaultdict(list)
    for row in _unique_records(records).values():
        domain = row.get("domain")
        if _text(domain) and re.fullmatch("[A-Z]{2}",domain) and _text(row.get("review_text")):
            eligible[domain].append((row,_words(row["review_text"])))
    reports = _unique_records(library.get("reports", []))
    obligations = ledger["obligations"]
    grouped = defaultdict(list)
    for ob in obligations:
        if not all(_text(ob.get(k)) for k in ("id","concept_id","activity_id","domain","concept")) or not _evidence(ob):
            continue
        key = (ob.get("design_id") or "", ob["activity_id"], ob["concept_id"], ob["domain"], ob["concept"])
        grouped[key].append(dict(id=ob["id"],encounter_id=ob.get("encounter_id"),evidence=_evidence(ob)))
    groups = []
    for (design,activity,concept_id,domain,concept), members in sorted(grouped.items()):
        phrase = _words(concept)
        # A two-word full label limits spurious matches on isolated generic nouns.
        if len(re.findall(r"[^\W\d_]+",phrase))<2:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)")
        candidates = [
            dict(item_id=r["id"],review_text=r["review_text"],item_evidence=_evidence(r),
                 threshold_text=r.get("threshold_text"),report=_report_reference(r.get("report_id"),reports))
            for r,text in eligible.get(domain, []) if pattern.search(text)]
        if candidates:
            groups.append(dict(design_id=design,activity_id=activity,concept_id=concept_id,
                               domain=domain,concept=concept,obligations=sorted(members,key=lambda x:x["id"]),
                               candidates=sorted(candidates,key=lambda x:x["item_id"])))
    counts = dict(catalogue_items=len(records),obligations=len(obligations),
                  obligations_with_candidates=sum(len(g["obligations"]) for g in groups),
                  groups_with_candidates=len(groups),candidate_pairs=sum(len(g["candidates"]) for g in groups))
    return dict(study_id=ledger["study_id"],version=ledger["version"],status="review_only",counts=counts,groups=groups)
