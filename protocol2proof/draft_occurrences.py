"""Occurrence-specific source witnesses for the reviewable draft, never eligibility decisions."""
from collections import defaultdict
from hashlib import sha256
import json

from .scope_schema import unsupported_applicability


def _json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def provisional_oid(prefix, *identifiers):
    """Local provisional namespace; full, length-delimited source identity, never a sponsor OID."""
    if not all(isinstance(s, str) and s.strip() for s in identifiers):
        raise ValueError("Missing source identity for a provisional identifier.")
    return prefix + sha256(_json(identifiers).encode()).hexdigest().upper()


def _sorted(rows):
    return sorted(rows, key=_json)


def _scope(obj):
    return {key: val for key, val in obj.items() if unsupported_applicability(key)
            or key in {"conditionIds", "conditionId", "eligibilityCriteriaIds"}
            or (key == "extensionAttributes" and any(
                unsupported_applicability(e.get("url", "").split("/")[-1])
                for e in val if isinstance(e, dict)))}


def _index(rows):
    out = {}
    for row in rows:
        key = row.get("id")
        if not isinstance(key, str) or not key.strip() or key in out:
            raise ValueError("Missing or duplicate schedule source identifier.")
        out[key] = row
    return out


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def activity_occurrences(ver, design):
    activities = _index(design["activities"])
    encounters = _index(design["encounters"])
    timeline_index = _index(design["scheduleTimelines"])
    conditions = list(_index(ver.get("conditions", [])).values())
    population = design.get("population") or {}
    context = {k: _index(design.get(k, [])) for k in ("arms", "epochs", "studyCells")}
    context["cohorts"] = _index(population.get("cohorts", []))
    out = defaultdict(list)
    for tid, tl in timeline_index.items():
        instances = _index(tl.get("instances", []))
        timings = _index(tl.get("timings", []))
        for iid, inst in instances.items():
            eid = inst.get("encounterId")
            enc = encounters.get(eid, {})
            if eid and not enc:
                raise ValueError("Missing encounter referenced by a scheduled instance.")
            for aid in inst.get("activityIds", []):
                if aid not in activities or inst["activityIds"].count(aid) != 1:
                    raise ValueError("Invalid or duplicated scheduled activity reference.")
                a = activities[aid]
                target_ids = {aid, iid, tid, design.get("id"), eid, *a.get("biomedicalConceptIds", [])} - {None}
                scopes = {k: s for k, obj in (("activity", a), ("timeline", tl), ("instance", inst), ("encounter", enc))
                          if (s := _scope(obj))}
                ids = set(_strings(scopes))
                cells = [r for r in context["studyCells"].values() if
                         r.get("id") in ids or r.get("epochId") in ids or r.get("armId") in ids]
                ids.update(x for r in cells for x in (r.get("epochId"), r.get("armId")) if x)
                qualifiers = {r["id"] for r in conditions if (set(r.get("appliesToIds", [])) & (target_ids | ids)
                              or r["id"] in ids)}
                matches = _sorted(c for c in conditions if c["id"] in qualifiers)
                ids.update(x for c in matches for x in c.get("contextIds", []))
                # Keep source wording and explicit restrictions. Design population is context,
                # never evidence that each of its cohorts or arms applies to this activity.
                bound_context = {k: _sorted(r for n, r in idx.items() if n in ids)
                                 for k, idx in context.items() if k != "studyCells"}
                bound_context["studyCells"] = _sorted(cells)
                relative = _sorted(t for t in timings.values() if t.get("id") == enc.get("scheduledAtId")
                                  or iid in (t.get("relativeFromScheduledInstanceId"), t.get("relativeToScheduledInstanceId")))
                anchors = {x for t in relative for x in (t.get("relativeFromScheduledInstanceId"), t.get("relativeToScheduledInstanceId")) if x and x != iid}
                out[aid].append({"timeline_id":tid, "instance_id":iid, "encounter_id":eid,
                    "conditions":matches, "scope":scopes, "context":bound_context,
                    "timings":relative, "anchors":{x:{k:v for k,v in instances.get(x,{}).items() if k!="activityIds"} for x in sorted(anchors)},
                    "instance":{k:v for k,v in inst.items() if k!="activityIds"}, "encounter":enc,
                    "conditional":bool(matches or any(k != "epochId" for source in scopes.values() for k in source))})
    return {key: _sorted(rows) for key, rows in out.items()}


def population_basis(design):
    pop = design.get("population") or {}
    return {**pop, "cohorts": _sorted(pop.get("cohorts", []))}
