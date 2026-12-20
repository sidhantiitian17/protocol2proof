"""Evidence-linked collection proposals; never auto-approve or convert values."""

from hashlib import sha256
from json import dumps
from unicodedata import normalize


def _id(prefix, *parts):
    encoded = dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()
    return f"{prefix}-{sha256(encoded).hexdigest()[:20]}"


def _label(value):
    return " ".join(str(value or "").split()).casefold()


def _code(value):
    return "" if _label(value) in {"c17649", "unknown", "n/a"} else _label(value)


def _unit(value):
    # SI prefixes are case-sensitive (m is not M); never infer a conversion.
    return normalize("NFC", str(value or "").strip())


def _evidence(row):
    vals = row.get("evidence") or []
    return sorted({x.strip() for x in vals if isinstance(x, str) and x.strip()}) if isinstance(vals, list) else []


def _match(ob, items):
    """Apply compatibility gates before ranking. Scores never override a clinical conflict."""
    concept = _code(ob.get("concept"))
    empty = (None, None, [], None)
    if not concept or not _evidence(ob):
        return (*empty[:3], "Missing obligation concept or source evidence")
    if not items:
        return (*empty[:3], "Missing collection-library evidence")
    matches, incomplete = [], []
    for item in items:
        if _code(item.get("concept")) != concept:
            continue
        route = _label(item.get("route"))
        if route == "vendor":
            continue
        gaps = route not in {"edc", "both"} or not _evidence(item)
        for key in ("domain", "test_code", "specimen"):
            left, right = _code(ob.get(key)), _code(item.get(key))
            if left and right and left != right:
                break
            if (left and not right) or (key == "specimen" and right and not left):
                gaps = True
        else:
            if not all(item.get(key) for key in ("id", "form_oid", "field_oid")):
                gaps = True
            required, supplied = _unit(ob.get("unit")), _unit(item.get("unit"))
            if bool(required) != bool(supplied):
                gaps = True
            if gaps:
                incomplete.append(str(item.get("id") or "(unnamed)"))
            else:
                matches.append((int(required != supplied), item))
    if matches:
        rank = min(x for x, _ in matches)
        best = [item for x, item in matches if x == rank]
        ids = sorted(str(i["id"]) for i in best)
        if len(best) != 1:
            return None, None, ids, "Multiple equally compatible library items"
        return ("Modified" if rank else "Reused", best[0], ids,
                "Unit differs: review before collection; no conversion applied" if rank
                else "Compatible concept, collection context, and source evidence")
    if incomplete:
        return None, None, sorted(incomplete), "Missing source evidence or clinical qualifiers"
    return "New", None, [], "No compatible item in supplied collection library; draft only"


def _project(out, study, ob, items):
    classification, item, candidates, reason = _match(ob, items)
    c = item or {}
    shared = {key: c.get(key) for key in ("form_oid", "field_oid", "question",
              "cdash_variable", "sdtm_target", "is_log", "library_level")}
    if classification == "New":
        # These are local proposal identities, not sponsor or standards OIDs.
        shared["form_oid"] = _id("draft-form", study, ob.get("domain"), ob.get("concept"))
        shared["field_oid"] = _id("draft-field", study, ob.get("concept"), ob.get("specimen"),
                                  ob.get("unit"), ob.get("test_code"))
    shared.update(classification=classification, review_state="pending", obligation_ids=[ob["id"]],
                  evidence=sorted(set(_evidence(ob) + _evidence(c))), reason=reason,
                  concept=ob.get("concept"), unit=ob.get("unit"), specimen=ob.get("specimen"),
                  domain=ob.get("domain"), test_code=ob.get("test_code"), library_unit=c.get("unit"),
                  route=ob.get("route"), library_id=c.get("id"), candidate_ids=candidates)
    if classification is None:
        out["warnings"].append(f"{ob['id']}: {reason}")
    for name in ("ecrf", "cdash"):
        out[name].append(dict(shared, id=_id(name, study, ob["id"])))
    if shared["form_oid"]:
        out["collation"].append(dict(shared,id=_id("collation", study, ob["id"])))


def build_collection(ledger: dict, library: dict) -> dict:
    """Produce one reviewable shared match per obligation, projected into collection views."""
    out = {"ecrf": [], "cdash": [], "collation": [], "warnings": []}
    for ob in ledger.get("obligations") or []:
        route = _label(ob.get("route"))
        if route in {"edc", "both"}:
            _project(out, ledger.get("study_id"), ob, library.get("collection") or [])
        elif route != "vendor":
            out["warnings"].append(f"{ob.get('id')}: unknown collection route; pending route review")
    return out
