"""Make a reviewable obligation ledger from a single-version USDM study document.

Only explicit identifiers and schedule links establish relationships. Coordinates in
evidence are JSON Pointers into the input object; no clinical records are stored.
"""
import hashlib
import json
import re
from .provenance import witnesses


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


# Controlled noun phrases may describe who enters EDC data. Free prose, policy changes,
# unrecognized roles and any unparsed residue must not turn into a destination.
_ROLE = (r"(?:(?:local|site|trained|accredited|blinded|occupational|physical|speech and language) )*"
         r"(?:rater|reader|technician|clinician|investigator|physiotherapist|therapist|dietitian|microscopist)s?")
_SPECIALTY = r"(?:internal|nuclear|general|emergency|family) medicine"
_LOCAL = r"local(?: (?:read|[a-z]+(?: laboratory)? report|ophthalmologist|radiology|neurophysiology|point-of-care test))?"
_REPORT = r"(?:accredited|local) (?:genetic|pathology|histology|clinical) laboratory report"
_DESCRIPTOR = rf"(?:{_ROLE}|{_SPECIALTY}|{_LOCAL}|{_REPORT}|site-administered|participant-completed(?: tablet)?|participant device, site entry)"
_EDC_ATOM = re.compile(rf"edc(?:\s*\({_DESCRIPTOR}(?: / {_DESCRIPTOR})*\))?")
_VENDOR_ATOM = re.compile(r"(?:external vendor|vendor|external|irt|(?:central|external|regional reference|reference|genotyping|immunology|core echocardiography|central dosimetry core) laborator(?:y|ies)|central over-read|clinical events committee|bicr)(?: \(external\))?")


def _route_atom(value):
    if _EDC_ATOM.fullmatch(value):
        return "EDC"
    if _VENDOR_ATOM.fullmatch(value):
        return "vendor"
    return None


def _route(source):
    """Recognize complete, affirmative declarations. Unparsed prose stays visible for human review."""
    if not isinstance(source, str):
        return "unknown"
    text = " ".join(source.casefold().split())
    if text in {"site / edc", "edc / local laboratory"}:
        return "EDC"
    contrasted = re.split(r" (?:instead of|rather than) ",text)
    if len(contrasted) == 2:
        left,right = map(_route_atom,contrasted)
        return left if left and right and left != right else "unknown"
    parts = re.split(r"\s*(?:[;/+]|\band\b)\s*(?![^()]*\))",text)
    routes = {_route_atom(part) for part in parts}
    if None in routes or not routes:
        return "unknown"
    return "both" if len(routes) == 2 else routes.pop()


def _routed_specimen(source, specimen):
    """Bounded '<qualifier>: <route>' list. Match only the protocol's entire explicit specimen."""
    if not isinstance(source,str) or not isinstance(specimen,str) or ":" not in source:
        return None
    clauses={}
    for clause in source.split(";"):
        parts=clause.split(":")
        if len(parts)!=2:
            return None
        key=" ".join(parts[0].casefold().split())
        route=_route(parts[1]); raw_label=parts[0].strip()
        if (key in clauses or not re.fullmatch(r"[A-Za-z][A-Za-z -]{0,48}",raw_label) or
                route=="unknown"):
            return None
        clauses[key]=route
    return clauses.get(" ".join(specimen.casefold().split()))


def _extension_ref(obj,key,parent):
    for i,a in enumerate(obj.get("extensionAttributes",[])):
        if a.get("url") == f"https://nest3.0/usdm-ext/{key}":
            return f"{parent}/extensionAttributes/{i}/valueString"
    return None


ACTIVITY_FACETS = (("activity_category","category"),("m11_section","m11Section"))
CONCEPT_FACETS = (("panel","panel"),("fasting_required","fastingRequired"))


def _declared_facets(obj, parent, fields):
    """Carry literal protocol annotations, never infer an applicability edge."""
    grouped = {}
    for attr, ref in _items(obj, "extensionAttributes", parent):
        for key, suffix in fields:
            if attr.get("url") == f"https://nest3.0/usdm-ext/{suffix}":
                grouped.setdefault(key, []).append((attr, ref))
    facets = {}
    for key, rows in grouped.items():
        if len(rows) != 1:
            facets[key] = {"status": "ambiguous", "evidence": [r for _, r in rows]}
            continue
        attr, ref = rows[0]
        value = attr.get("valueString")
        if (not isinstance(value,str) or not value.strip() or
                {k for k, v in attr.items() if k.startswith("value") and v is not None} != {"valueString"}):
            facets[key] = {"status":"invalid", "evidence":[ref]}
        else:
            facets[key] = {"status":"declared", "value":value, "evidence":[ref + "/valueString"]}
    return facets


def _integer(value):
    return int(value) if re.fullmatch(r"-?\d+", str(value)) else None


def _identity(*keys):
    serial = json.dumps(keys, ensure_ascii=False, separators=(",", ":"))
    return "obl-" + hashlib.sha256(serial.encode()).hexdigest()


def _label(obj):
    return obj.get("label") or obj.get("name")


def _source_code(obj, pointer):
    """Identity is always namespaced; placeholder codes are retained but never usable for joins."""
    if not isinstance(obj, dict):
        return None
    if "standardCode" in obj:
        return _source_code(obj["standardCode"], pointer + "/standardCode")
    code, system = obj.get("code"), obj.get("codeSystem")
    if not isinstance(code, str):
        return None
    return dict(code=code, system=system, version=obj.get("codeSystemVersion"), label=obj.get("decode"),
                usable=bool(isinstance(system,str) and system.strip() and
                            code.strip().casefold() not in {"","c17649","unknown","unk","n/a"}),
                evidence=[pointer])


def _concept_metadata(concept, cp):
    synonyms = concept.get("synonyms", [])
    if not isinstance(synonyms, list):
        raise ValueError(f"{cp}/synonyms: expected array")
    aliases=[dict(label=syn,evidence=[f"{cp}/synonyms/{i}"]) for i,syn in enumerate(synonyms)
             if isinstance(syn,str) and syn.strip()]
    properties=[]
    for prop, ptr in _items(concept,"properties",cp):
        responses=[dict(name=r.get("name"),label=r.get("label"),enabled=r.get("isEnabled"),
                        code=_source_code(r.get("code"), rp+"/code"),evidence=[rp])
                   for r,rp in _items(prop,"responseCodes",ptr)]
        properties.append(dict(id=prop.get("id"),name=prop.get("name"),label=prop.get("label"),
                        datatype=prop.get("datatype"),required=prop.get("isRequired"),enabled=prop.get("isEnabled"),
                        code=_source_code(prop.get("code"),ptr+"/code"),response_codes=responses,evidence=[ptr]))
    return dict(concept_synonyms=aliases,concept_properties=properties,
                concept_code=_source_code(concept.get("code"),f"{cp}/code"))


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


def _study_identity(study, version, vp, selector):
    """Identifiers belong to issuing organizations; array position is not authority."""
    records = []
    organizations = _index(version, "organizations", vp)
    ids_seen = set()
    for item, path in _items(version, "studyIdentifiers", vp):
        text, scope, ident = item.get("text"), item.get("scopeId"), item.get("id")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{path}/text: missing study identifier")
        evidence = [path]
        if ident is not None:
            if not isinstance(ident, str) or not ident.strip() or ident in ids_seen:
                raise ValueError(f"{path}/id: missing or duplicate identifier id")
            ids_seen.add(ident)
        if scope is not None:
            if not isinstance(scope, str) or scope not in organizations:
                raise ValueError(f"{path}/scopeId: unresolved organization")
            evidence.append(organizations[scope][1])
        records.append(dict(id=ident, text=text, scope_id=scope, evidence=evidence))
    if selector is not None:
        if not (isinstance(selector, tuple) and len(selector) == 2 and
                all(isinstance(s, str) and s.strip() for s in selector)):
            raise ValueError("study_identifier requires (organization id, identifier text)")
        matches = [r for r in records if (r["scope_id"], r["text"]) == selector]
        if len(matches) != 1:
            raise ValueError("study_identifier does not select exactly one scoped identifier")
        selected = matches[0]
    elif len(records) > 1:
        raise ValueError("ambiguous studyIdentifiers: select exact (organization id, identifier text)")
    elif records:
        selected = records[0]
    else:
        value = study.get("id")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("study identifier and versionIdentifier are required")
        selected = dict(id=None, text=value, scope_id=None, evidence=["/study/id"])
    return dict(selected=selected, identifiers=records, version_evidence=[vp+"/versionIdentifier"])


def load_protocol(payload: dict, *, study_identifier: tuple[str, str] | None = None) -> dict:
    """Normalize a single version, without guessing unknown dates, domains or routes."""
    study = payload.get("study") if isinstance(payload, dict) else None
    if not isinstance(study, dict):
        raise ValueError("/study: expected object")
    versions = list(_items(study, "versions", "/study"))
    if len(versions) != 1:
        raise ValueError("/study/versions: select exactly one version")
    version, vp = versions[0]
    identity = _study_identity(study, version, vp, study_identifier)
    study_id = identity["selected"]["text"]
    version_id = version.get("versionIdentifier")
    if not study_id or not version_id:
        raise ValueError("study identifier and versionIdentifier are required")
    concepts = _index(version, "biomedicalConcepts", vp)
    metadata = {cid: _concept_metadata(obj, path) for cid,(obj,path) in concepts.items()}
    concept_facets = {cid: _declared_facets(obj, path, CONCEPT_FACETS)
                      for cid,(obj,path) in concepts.items()}
    conditions = [(c, p, _refs(c, "appliesToIds", p))
                  for c, p in _index(version, "conditions", vp).values()]
    from .scope_schema import unsupported_applicability
    requires_occurrence_graph=any(c.get("contextIds") for c,_,_ in conditions)
    linked_targets = set()
    rows, warnings = [], []
    for design_id, (design, dp) in _index(version, "studyDesigns", vp).items():
        activities = _index(design, "activities", dp)
        activity_facets = {aid: _declared_facets(obj, path, ACTIVITY_FACETS)
                           for aid,(obj,path) in activities.items()}
        encounters = _index(design, "encounters", dp)
        # Bare normalized obligations are insufficient to discharge these raw
        # occurrence qualifiers at the lower-level sponsor importer.
        def declared(rows):
            return any(unsupported_applicability(k) or k=="defaultConditionId" for obj,_ in rows for k in obj)
        requires_occurrence_graph |= (declared(activities.values()) or declared(encounters.values()) or
                any(declared(_items(tl,"instances",tp)) for tl,tp in _items(design,"scheduleTimelines",dp)))
        for timeline_id, instance_id, ip, aid, eid, enc, ep, timing in _schedule(
                design, dp, activities, encounters, warnings):
            act, ap = activities.get(aid, ({}, None))
            if not ap:
                warnings.append(f"{ip}: unresolved activity {aid}")
            source = _ext(act, "dataSource")
            default_route = _route(source)
            for cid in _refs(act, "biomedicalConceptIds", ap) or [None]:
                concept, cp = concepts.get(cid, ({}, None))
                if cid and not cp:
                    warnings.append(f"{ap}: unresolved biomedical concept {cid}")
                specimen=_ext(concept,"specimen")
                scoped_route=_routed_specimen(source,specimen) if default_route=="unknown" else None
                route=scoped_route or default_route
                route_refs=[ref for ref in [_extension_ref(act,"dataSource",ap),
                           _extension_ref(concept,"specimen",cp) if scoped_route else None] if ref]
                if route=="unknown":
                    warnings.append(f"{cp or ap or ip}: unknown route; needs source review")
                targets = {aid, eid, instance_id, cid} - {None}
                linked_targets.update(targets)
                linked = [(c, p) for c, p, ref_ids in conditions if targets.intersection(ref_ids)]
                desc_refs=[ap+"/description"] if ap and isinstance(act.get("description"),str) and act["description"].strip() else []
                facets = {**activity_facets.get(aid,{}), **concept_facets.get(cid,{})}
                rows.append(dict(
                    id=_identity(study_id, design_id, timeline_id, instance_id, aid, cid),
                    design_id=design_id,timeline_id=timeline_id,instance_id=instance_id,
                    **({"source_facets":facets} if facets else {}),
                    condition_scopes=[dict(id=c.get("id"),text=c.get("text"),applies_to=list(c.get("appliesToIds") or []),
                                           context_ids=_refs(c,"contextIds",p),evidence=[p]) for c,p in linked],
                    **metadata.get(cid,dict(concept_synonyms=[],concept_code=None,concept_properties=[])),
                    activity_id=aid, activity_name=_label(act), concept_id=cid,
                    concept=_label(concept) if cid else _label(act),
                    description_evidence=desc_refs, description=act.get("description"), source=source, route=route, route_evidence=route_refs,
                    encounter_id=eid, visit_label=_label(enc),
                    target_day=timing[0], window_before=timing[1], window_after=timing[2],
                    timing_description=enc.get("description"),
                    condition="; ".join(c["text"] for c, _ in linked if c.get("text")) or None,
                    specimen=_ext(concept, "specimen"), unit=_ext(concept, "protocolUnit"),
                    domain=_ext(concept, "targetSdtmDomain"), test_code=_ext(concept, "proposedTestCode"),
                    evidence=[p for p in (ip, ap, ep, cp, *desc_refs, *timing[3], *(p for _, p in linked)) if p]))
    for c, path, ref_ids in conditions:
        if not ref_ids or not c.get("text"):
            warnings.append(f"{path}: condition scope or text missing; manual review required")
        for ref in sorted(set(ref_ids) - linked_targets):
            warnings.append(f"{path}: condition target not linked to obligation: {ref}")
    if not rows:
        raise ValueError(f"{vp}: no activity obligations found")
    return {"study_id": study_id, "study_identity": identity, "version": str(version_id), "obligations": rows,
            "requires_occurrence_graph":bool(requires_occurrence_graph),
            "protocol_canonical_sha256":hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),
                ensure_ascii=False,allow_nan=False).encode()).hexdigest(),
            "warnings": list(dict.fromkeys(warnings)), "source_coordinates": witnesses(payload,[*rows, identity])}
