"""Make a reviewable obligation ledger from a single-version USDM study document.

Only explicit identifiers and schedule links establish relationships. Coordinates in
evidence are JSON Pointers into the input object; no clinical records are stored.
"""
import hashlib
import json
import re


def _items(obj, key, parent):
    items = obj.get(key, [])
    if not isinstance(items, list):
        raise ValueError(f"{parent}/{key}: expected array")
    for num, item in enumerate(items):
        path = f"{parent}/{key}/{num}"
        if not isinstance(item, dict):
            raise ValueError(f"{path}: expected object")
        yield item, path


def _index(obj, key, parent):
    index = {}
    for item, path in _items(obj, key, parent):
        ident = item.get("id")
        if not isinstance(ident, str) or not ident or ident in index:
            raise ValueError(f"{path}: missing or duplicate id")
        index[ident] = item, path
    return index


def _ext(obj, name):
    """Recognize only the declared extension namespace, not arbitrary URL suffixes."""
    matches = [a.get("valueString") for a in obj.get("extensionAttributes", [])
               if a.get("url") == f"https://nest3.0/usdm-ext/{name}"]
    return matches[0] if len(matches) == 1 else None


def _route(source):
    if not isinstance(source, str):
        return "unknown"
    edc = re.search(r"\bEDC\b", source, re.I)
    vendor = re.search(r"\b(vendor|external|IRT|central laboratory|central over-read)\b",
                       source, re.I)
    return "both" if edc and vendor else "EDC" if edc else "vendor" if vendor else "unknown"


def _integer(value):
    return int(value) if re.fullmatch(r"-?\d+", str(value)) else None


def _identity(*keys):
    serial = json.dumps(keys, ensure_ascii=False, separators=(",", ":"))
    return "obl-" + hashlib.sha256(serial.encode()).hexdigest()


def _label(obj):
    return obj.get("label") or obj.get("name")


def load_protocol(payload: dict) -> dict:
    """Normalize a single version, without guessing unknown dates, domains or routes."""
    study = payload.get("study")
    if not isinstance(study, dict):
        raise ValueError("/study: expected object")
    versions = list(_items(study, "versions", "/study"))
    if len(versions) != 1:
        raise ValueError("/study/versions: select exactly one version")
    version, vp = versions[0]
    identifiers = {s["text"] for s, _ in _items(version, "studyIdentifiers", vp) if s.get("text")}
    study_id = next(iter(identifiers)) if len(identifiers) == 1 else study.get("id")
    version_id = version.get("versionIdentifier")
    if not study_id or not version_id:
        raise ValueError("study identifier and versionIdentifier are required")
    concepts = _index(version, "biomedicalConcepts", vp)
    conditions = list(_items(version, "conditions", vp))
    rows, warnings = [], []
    for design_id, (design, dp) in _index(version, "studyDesigns", vp).items():
        activities = _index(design, "activities", dp)
        encounters = _index(design, "encounters", dp)
        for timeline_id, (timeline, tp) in _index(design, "scheduleTimelines", dp).items():
            for instance_id, (instance, ip) in _index(timeline, "instances", tp).items():
                eid = instance.get("encounterId")
                enc, ep = encounters.get(eid, ({}, None))
                if eid and not ep:
                    warnings.append(f"{ip}: unresolved encounter {eid}")
                for aid in instance.get("activityIds", []):
                    act, ap = activities.get(aid, ({}, None))
                    if not ap:
                        warnings.append(f"{ip}: unresolved activity {aid}")
                    for cid in act.get("biomedicalConceptIds", []) or [None]:
                        concept, cp = concepts.get(cid, ({}, None))
                        if cid and not cp:
                            warnings.append(f"{ap}: unresolved biomedical concept {cid}")
                        linked = [(c, p) for c, p in conditions if set(c.get("appliesToIds", []))
                                  .intersection({aid, eid, instance_id, cid} - {None})]
                        source = _ext(act, "dataSource")
                        rows.append(dict(
                            id=_identity(study_id, design_id, timeline_id, instance_id, aid, cid),
                            activity_id=aid, activity_name=_label(act), concept_id=cid,
                            concept=_label(concept) if cid else _label(act),
                            description=act.get("description"), source=source, route=_route(source),
                            encounter_id=eid, visit_label=_label(enc),
                            target_day=_integer(_ext(enc, "nominalStudyDay")),
                            window_before=None, window_after=None,
                            condition="; ".join(c["text"] for c, _ in linked if c.get("text")) or None,
                            specimen=_ext(concept, "specimen"), unit=_ext(concept, "protocolUnit"),
                            domain=_ext(concept, "targetSdtmDomain"), test_code=_ext(concept, "proposedTestCode"),
                            evidence=[p for p in (ip, ap, ep, cp, *(p for _, p in linked)) if p]))
    return {"study_id": study_id, "version": str(version_id), "obligations": rows,
            "warnings": list(dict.fromkeys(warnings))}
