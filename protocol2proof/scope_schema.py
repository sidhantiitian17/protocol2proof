"""Recognized scope keys for normalized downstream catalogues.

An explicit but unsupported scope is not an unrestricted catalogue record.
The importer is responsible for translating raw sponsor columns into this schema.
"""
import re


_APPLICABILITY_DIMENSIONS = frozenset({"arm","arms","cohort","cohorts","population","populations","epoch","epochs","participant","participants","subject","subjects"})


def unsupported_applicability(key):
    """These qualifiers have no implemented normalized resolver. Presence (even null)
    is distinct from absence. Accept snake/camel case and common workbook headers."""
    if not isinstance(key,str):
        return False
    separated=re.sub(r"([a-z0-9])([A-Z])",r"\1 \2",key)
    tokens=re.findall(r"[a-z0-9]+",separated.lower())
    return any(t in _APPLICABILITY_DIMENSIONS or
               re.fullmatch(r"(?:arm|cohort|population|epoch)ids?",t) for t in tokens)


def supported_scope_keys(record):
    supported = {"encounter_id", "encounter_ids", "visit_label", "activity_id", "concept_id",
                 "timeline_id", "instance_id", "design_id", "target_day", "condition",
                 "crosswalk_obligation_id"}
    if not isinstance(record,dict): return False
    for key in record:
        if not isinstance(key, str) or unsupported_applicability(key):
            return False
        if key in supported:
            continue
        if ("scope" in key.split("_") or "restrictions" in key.split("_") or
                re.fullmatch(r"(?:encounter|visit|activity|concept|timeline|instance|design|obligation)_ids?",key)):
            return False
    return True


def study_scope_matches(record, ledger):
    """A reusable catalogue may be unscoped; explicit study applicability is never guessed.

    On normalized catalogue rows, version and study_version designate study scope.
    A dictionary release/version should use release_version or a source revision.
    """
    if not isinstance(record, dict) or not isinstance(ledger, dict):
        return False
    constraints = {"study_id": "study_id", "version": "version", "study_version": "version"}
    for key, value in record.items():
        if unsupported_applicability(key): return False
        if key in constraints:
            if not isinstance(value, str) or not value.strip() or value != ledger.get(constraints[key]):
                return False
        elif isinstance(key,str) and (key in {"versions","study","protocol","version_scope"}
             or key.startswith(("study_","protocol_"))):
            return False
    return True


def collectable_role(record):
    """Only normalized catalogue roles are admissible. Unknown explicit roles abstain.
    Source dictionaries emit unspecified for ordinary fields and derived_read_only
    for computations. Omission is supported for legacy normalized catalogues.
    """
    return "acquisition_role" not in record or record["acquisition_role"] == "unspecified"
