"""Replay a visit-window amendment against a full rebuild. No approvals or clinical claims."""
from hashlib import sha256
from json import dumps

from .downstream import _check


# This lists the complete inputs of downstream._check, including the source
# pointers that appear on its exported row. Unknown compiler changes are caught
# by comparison with a separately rebuilt row set, not by assuming this list.
_INPUTS = ("id", "encounter_id", "condition", "target_day", "window_before", "window_after", "evidence")


def _bytes(value):
    return dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()


def _index(values, identifier):
    result = {}
    for value in values:
        key = identifier(value)
        if not isinstance(key, str) or not key or key in result:
            raise ValueError("Missing or ambiguous amendment identity")
        result[key] = value
    return result


def _only_obligation(row):
    refs = row.get("obligation_ids")
    if not isinstance(refs, list) or len(refs) != 1:
        raise ValueError("Window check must bind exactly one obligation")
    return refs[0]


def audit_window_patch(before, after):
    """Reuse only matching inputs; generate changed rows from the *target ledger*, never target artifacts.

    Parity compares ordered output bytes with the existing normal compiler. It
    covers only the visit-window family, not the clinical meaning or review state.
    """
    left, right = before["ledger"], after["ledger"]
    if not left.get("study_id") or left["study_id"] != right.get("study_id"):
        raise ValueError("An amendment must belong to one study")
    old = _index(left["obligations"], lambda o: o["id"])
    new = _index(right["obligations"], lambda o: o["id"])
    prior = _index(before["artifacts"]["edit_checks"], _only_obligation)
    if prior.keys() != old.keys():
        raise ValueError("Baseline window checks do not cover the baseline obligations")
    patch, modes = [], {"reused": [], "regenerated": [], "added": [], "removed": sorted(old.keys()-new.keys())}
    for key, ob in new.items():
        if key not in old:
            mode = "added"
        elif _bytes([ob.get(f) for f in _INPUTS]) == _bytes([old[key].get(f) for f in _INPUTS]):
            mode = "reused"
        else:
            mode = "regenerated"
        patch.append(prior[key] if mode == "reused" else _check(ob))
        modes[mode].append(key)
    replay = sha256(_bytes(patch)).hexdigest()
    reference = sha256(_bytes(after["artifacts"]["edit_checks"])).hexdigest()
    return {"family": "edit_checks", "unit": "one visit-window draft per obligation",
            "counts": {k:len(v) for k,v in modes.items()}, "obligation_ids": modes,
            "full_sha256": reference, "patch_sha256": replay, "parity": replay == reference,
            "clinical_validation": False, "approval_effect": "none"}
