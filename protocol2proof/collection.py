"""Propose collection artifacts; generated rows are not approved study metadata."""

from hashlib import sha256
from json import dumps


def _id(prefix, *parts):
    encoded = dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{prefix}-{sha256(encoded).hexdigest()[:20]}"


def _project(outputs, ob, candidate):
    shared = {k: candidate.get(k) for k in ("form_oid", "field_oid", "question",
              "cdash_variable", "sdtm_target", "is_log", "library_level")}
    shared.update(classification="Reused", review_state="pending",
                  obligation_ids=[ob["id"]], evidence=sorted(set(ob["evidence"] + candidate["evidence"])),
                  concept=ob.get("concept"), route=ob.get("route"), library_id=candidate["id"])
    for name in ("ecrf", "cdash", "collation"):
        outputs[name].append(dict(shared, id=_id(name, ob["id"], candidate["id"])))


def build_collection(ledger: dict, library: dict) -> dict:
    outputs = {"ecrf": [], "cdash": [], "collation": [], "warnings": []}
    for ob in ledger["obligations"]:
        for candidate in library["collection"]:
            if ob["concept"] == candidate["concept"]:
                _project(outputs, ob, candidate)
    return outputs
