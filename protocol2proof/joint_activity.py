"""Review-only sibling form for a scheduled activity explicitly naming two forms.

The parent activity's schedule is shared. A biomedical concept under that activity
is not shared: an explicitly named companion is *not* a mapping of that concept.
"""
import re
from collections import defaultdict
from .collection import _compatible_proposal

def _literal(text):
    return " ".join(text.casefold().split()) if isinstance(text, str) else ""

def index_titles(by_form):
    titles = defaultdict(dict)
    for oid, fields in by_form.items():
        for field in fields:
            titles[_literal(field.get("form_name"))].setdefault(oid, []).append(field)
    return titles

_DISQUALIFIER = re.compile(
    r"\b(?:if|unless|only|except|not|never|no|without|instead|previously|optional|versus|or|"
    r"either|rather|excluding|otherwise|when|whereas|possible|may|might|suspected)\b", re.I)

_METADATA = re.compile(
    r"(?:(?:safety|efficacy|baseline characteristics|administrative|trial intervention|eligibility|exploratory)\.\s*)?"
    r"data source:\s*(?:edc|site / edc)\.?", re.I)
# Closed metadata grammar, not a general-purpose scope parser. Never infer
# unconditional use from arbitrary narrative or from a missing population resolver.
_INVENTORY = re.compile(
    r"including (?:body |sample )?(?:weight|height|temperature|pulse rate|blood pressure)"
    r"(?: and (?:body )?(?:weight|height|temperature|pulse rate|blood pressure))?"
    r"(?: for body surface area)?", re.I)

def plain_scheduled_scope(ob):
    """Non-selecting helper for *new* review channels; no role for free prose."""
    if ob.get("condition") or ob.get("condition_scopes"):return False
    desc=(ob.get("description") or "").strip()
    return not desc or bool(_METADATA.fullmatch(desc))

def companion(ob, head, index):
    """Require two separately named specific titles and an independently selected primary."""
    if (str(ob.get("route","")).casefold()!="edc" or not ob.get("encounter_id")
            or not ob.get("instance_id") or not ob.get("timeline_id") or not ob.get("concept_id")
            or not ob.get("route_evidence") or not ob.get("evidence")):
        return None
    if ob.get("condition") or ob.get("condition_scopes"):return None
    desc=(ob.get("description") or "").strip()
    if desc and not (_METADATA.fullmatch(desc) or desc.casefold() in (
            "both forms are collected at this visit.", "both forms are collected at this visit")):
        return None
    label = ob.get("activity_name") or ""
    if not re.search(r"\band\b",label,re.I) or _DISQUALIFIER.search(label): return None
    # A parenthetical list introduced by "including" qualifies the collection.
    # Never split names *inside* a qualifier or interpret aliases as two forms.
    qualification=re.search(r"\s*\(([^()]+)\)\s*$",label)
    if qualification:
        if not _INVENTORY.fullmatch(qualification[1]): return None
        label=label[:qualification.start()]

    parts = [s.strip() for s in re.split(r"\s+and\s+",label,flags=re.I)]
    if len(parts)!=2 or any(len(_literal(s).split())<2 for s in parts): return None
    anchor = _literal(ob.get("concept"))
    if sum(_literal(s)==anchor for s in parts)!=1 or anchor!=_literal(head.get("form_name")): return None
    if set(index.get(anchor,{}))!={head["form_oid"]}:return None
    other = next(s for s in parts if _literal(s)!=anchor)
    groups = index.get(_literal(other),{})
    if len(groups)!=1 or head["form_oid"] in groups:return None
    # Do not transfer the primary concept's domain/specimen/analyte to its
    # sibling. Nor may the sibling bind a differently restricted catalogue row.
    sibling = dict(ob, concept=other, concept_id=None, domain=None, unit=None, specimen=None, test_code=None)
    for row in next(iter(groups.values())):
        if (any(row.get(k) not in (None,"") for k in (
                 "domain","unit","specimen","test_code","purpose","modality","timing","condition",
                 "concept_id","crosswalk_obligation_id")) or not _compatible_proposal(sibling,row)):
            continue
        return row,other
    return None
