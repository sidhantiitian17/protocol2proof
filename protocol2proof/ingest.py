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


def _refs(obj, key, parent):
    ids = obj.get(key, [])
    if not isinstance(ids, list) or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError(f"{parent}/{key}: expected array of nonempty identifiers")
    if len(ids) != len(set(ids)):
        raise ValueError(f"{parent}/{key}: duplicate reference")
    return ids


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
    if (edc or vendor) and re.search(r":|\b(if|unless|except|either|or|not|no|without|excluding|excluded|never|neither|nor)\b", source, re.I):
        return "unknown"
    if vendor and not edc and re.search(r"\b(site|local)\b", source, re.I):
        return "unknown"
    return "both" if edc and vendor else "EDC" if edc else "vendor" if vendor else "unknown"


def _integer(value):
    return int(value) if re.fullmatch(r"-?\d+", str(value)) else None


def _identity(*keys):
    serial = json.dumps(keys, ensure_ascii=False, separators=(",", ":"))
    return "obl-" + hashlib.sha256(serial.encode()).hexdigest()


def _label(obj):
    return obj.get("label") or obj.get("name")


def _duration(value):
    match = re.fullmatch(r"P(\d+)D", str(value))
    return int(match[1]) if match else None


def _timing(instance_id, enc, ep, instances, encounters, timings, notes):
    """Use named study days first. A duration is never itself a study day."""
    nominal = _integer(_ext(enc, "nominalStudyDay"))
    ref = enc.get("scheduledAtId")
    linked = [(t, path) for t, path in timings.values()
              if t.get("relativeFromScheduledInstanceId") == instance_id]
    if ref is not None:
        linked = [(t, path) for t, path in linked if t["id"] == ref]
    if len(linked) != 1:
        if ref or linked:
            notes.append(f"{ep}: missing or ambiguous timing")
        return nominal, None, None, []
    timing, path = linked[0]
    evidence = [path]
    label = re.fullmatch(r"Day\s+([+-]?\d+)", str(timing.get("valueLabel")), re.I)
    labelled = int(label[1]) if label else None
    # Compare independently available sources. A display label is not an override
    # for a computable anchor relationship (nor is a nominal-day extension).
    anchor, anchor_path = instances.get(timing.get("relativeToScheduledInstanceId"), ({}, None))
    anchor_enc, anchor_ep = encounters.get(anchor.get("encounterId"), ({}, None))
    day = _integer(_ext(anchor_enc, "nominalStudyDay"))
    direction = (timing.get("type") or {}).get("decode", "").casefold()
    interval = _duration(timing.get("value"))
    days = {n for n in (nominal, labelled) if n is not None}
    if day is not None and interval is not None and direction in {"before", "after"}:
        derived = day + interval * (1 if direction == "after" else -1)
        # Do not assume the numbering convention through day zero.
        if day == 0 or day * derived > 0:
            days.add(derived)
            evidence.extend([anchor_path, anchor_ep])
    target = next(iter(days)) if len(days) == 1 else None
    if len(days) > 1:
        notes.append(f"{path}: conflicting named or relative study days")
    if not days:
        notes.append(f"{path}: relative day lacks an unambiguous study-day anchor")
    return target, _duration(timing.get("windowLower")), _duration(timing.get("windowUpper")), evidence


def _schedule(design, dp, activities, encounters, warnings):
    scheduled = set()
    for tid, (timeline, tp) in _index(design, "scheduleTimelines", dp).items():
        instances = _index(timeline, "instances", tp)
        timings = _index(timeline, "timings", tp)
        for iid, (instance, ip) in instances.items():
            eid = instance.get("encounterId")
            enc, ep = encounters.get(eid, ({}, None))
            if eid and not ep:
                warnings.append(f"{ip}: unresolved encounter {eid}")
            timing = _timing(iid, enc, ep, instances, encounters, timings, warnings)
            for aid in _refs(instance, "activityIds", ip):
                scheduled.add(aid)
                yield tid, iid, ip, aid, eid, enc, ep, timing
    # A defined log or other activity may never appear on a scheduled instance.
    # Preserve it for review, but never turn absence of a link into a visit.
    for aid in sorted(activities.keys() - scheduled):
        yield None, None, None, aid, None, {}, None, (None, None, None, [])


def load_protocol(payload: dict) -> dict:
    """Normalize a single version, without guessing unknown dates, domains or routes."""
    study = payload.get("study") if isinstance(payload, dict) else None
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
    conditions = [(c, p, _refs(c, "appliesToIds", p))
                  for c, p in _index(version, "conditions", vp).values()]
    linked_targets = set()
    rows, warnings = [], []
    for design_id, (design, dp) in _index(version, "studyDesigns", vp).items():
        activities = _index(design, "activities", dp)
        encounters = _index(design, "encounters", dp)
        for timeline_id, instance_id, ip, aid, eid, enc, ep, timing in _schedule(
                design, dp, activities, encounters, warnings):
            act, ap = activities.get(aid, ({}, None))
            if not ap:
                warnings.append(f"{ip}: unresolved activity {aid}")
            source = _ext(act, "dataSource")
            route = _route(source)
            if route == "unknown":
                warnings.append(f"{ap or ip}: unknown route; needs source review")
            for cid in _refs(act, "biomedicalConceptIds", ap) or [None]:
                concept, cp = concepts.get(cid, ({}, None))
                if cid and not cp:
                    warnings.append(f"{ap}: unresolved biomedical concept {cid}")
                targets = {aid, eid, instance_id, cid} - {None}
                linked_targets.update(targets)
                linked = [(c, p) for c, p, ref_ids in conditions if targets.intersection(ref_ids)]
                rows.append(dict(
                    id=_identity(study_id, design_id, timeline_id, instance_id, aid, cid),
                    activity_id=aid, activity_name=_label(act), concept_id=cid,
                    concept=_label(concept) if cid else _label(act),
                    description=act.get("description"), source=source, route=route,
                    encounter_id=eid, visit_label=_label(enc),
                    target_day=timing[0], window_before=timing[1], window_after=timing[2],
                    timing_description=enc.get("description"),
                    condition="; ".join(c["text"] for c, _ in linked if c.get("text")) or None,
                    specimen=_ext(concept, "specimen"), unit=_ext(concept, "protocolUnit"),
                    domain=_ext(concept, "targetSdtmDomain"), test_code=_ext(concept, "proposedTestCode"),
                    evidence=[p for p in (ip, ap, ep, cp, *timing[3], *(p for _, p in linked)) if p]))
    for c, path, ref_ids in conditions:
        if not ref_ids or not c.get("text"):
            warnings.append(f"{path}: condition scope or text missing; manual review required")
        for ref in sorted(set(ref_ids) - linked_targets):
            warnings.append(f"{path}: condition target not linked to obligation: {ref}")
    if not rows:
        raise ValueError(f"{vp}: no activity obligations found")
    return {"study_id": study_id, "version": str(version_id), "obligations": rows,
            "warnings": list(dict.fromkeys(warnings))}
