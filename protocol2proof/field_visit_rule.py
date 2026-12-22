"""Conservative gate for explicit item-level exclusive collection instructions.

This is a veto, never a source of sponsor form applicability. Only isolated screening
clauses have a supported interpretation; ambiguous or unsupported restrictions
cannot be applied safely without scope review.
"""
from functools import lru_cache
import re

_SCREENING_ONLY = re.compile(
    r"(?:collect(?:ed)? (?:only (?:at|during) screening|(?:at|during) screening only)"
    r"|only collect(?:ed)? (?:this item )?(?:at|during) screening|(?:at )?screening only)\.?"
)
_PHASE = re.compile(r"\b(?:screening|baseline|visits?|follow[ -]?up|days?|weeks?|months?|cycles?|epochs?|termination|admission|discharge)\b")
_COLLECTION = re.compile(r"\b(?:collect(?:ed|ion)?|record(?:ed)?|administer(?:ed)?)\b")
_NEGATIVE = re.compile(r"\b(?:(?:do|must|should|shall) not|never) (?:collect|record|administer)\b"
                       r"|\b(?:not|never) (?:collected|recorded|administered)\b")

@lru_cache(maxsize=1024)
def _rule(text):
    note=" ".join(text.casefold().split())
    if _SCREENING_ONLY.fullmatch(note):
        return "screening"
    # A reason-for-missing field is required *when the measurement was not made*.
    # That is not an instruction forbidding collection of this field.
    if re.fullmatch(r"required if not (?:collected|recorded|administered)\.?",note):
        return None
    if _NEGATIVE.search(note) or (re.search(r"\bonly\b",note) and
                                  (_PHASE.search(note) or _COLLECTION.search(note))):
        return "unsupported"
    return None

def field_visit_rule(row):
    note=row.get("collection_note_raw")
    return _rule(note) if isinstance(note,str) else None

def is_screening(ob):
    label=ob.get("visit_label")
    return bool(ob.get("encounter_id") and ob.get("evidence") and isinstance(label,str)
                and re.fullmatch(r"(?:visit\s+\d+\s*[:–—-]\s*)?screening(?:\s+visit)?",
                                 label.strip(),re.I))

def rule_citation(row):
    cells=row.get("source_cells")
    pointer=cells.get("Collection rule / note") if isinstance(cells,dict) else None
    return pointer if isinstance(pointer,str) and pointer.strip() else None

def visit_compatible(ob,row):
    rule=field_visit_rule(row)
    return rule is None or bool(rule=="screening" and rule_citation(row) and is_screening(ob))
