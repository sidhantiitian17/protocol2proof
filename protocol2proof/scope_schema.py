"""Recognized scope keys for normalized downstream catalogues.

An explicit but unsupported scope is not an unrestricted catalogue record.
The importer is responsible for translating raw sponsor columns into this schema.
"""
import re


def supported_scope_keys(record):
    supported = {"encounter_id", "encounter_ids", "visit_label", "activity_id", "concept_id",
                 "timeline_id", "instance_id", "design_id", "target_day", "condition",
                 "crosswalk_obligation_id"}
    for key in record:
        if not isinstance(key, str):
            return False
        if key in supported:
            continue
        if ("scope" in key.split("_") or "restrictions" in key.split("_") or
                re.fullmatch(r"(?:encounter|visit|activity|concept|timeline|instance|design|obligation)_ids?",key)):
            return False
    return True
