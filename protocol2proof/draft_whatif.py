"""Pure, source-pinned local planning previews. No persisted version or review authority."""
from copy import deepcopy
from .recall_dev import canonical,digest
import re

EXT = "https://nest3.0/usdm-ext/"
MAX_OPEN = 6
MARK = "-W"
KINDS = {"visit": "Change a visit's day or window", "endpoint": "Move an endpoint to another visit", "activity": "Add or remove an activity at a visit",
         "participants": "Change the planned number of participants"}


class WhatIfRefused(ValueError):
    """The message is safe to show."""


def _whole(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise WhatIfRefused(f"{what} must be a whole number from {low} to {high}.")
    return value


def _pick(rows, id_, what):
    found = [r for r in rows if r.get("id") == id_]
    if len(found) != 1:
        raise WhatIfRefused(f"Choose {what} from this version.")
    return found[0]


def _set_ext(obj, name, value):
    for e in obj.setdefault("extensionAttributes", []):
        if e.get("url") == EXT + name:
            e["valueString"] = value
            return
    obj["extensionAttributes"].append({"id": f"{obj['id']}-{name}", "url": EXT + name, "valueString": value})


def _get_ext(obj, name):
    matches=[e for e in obj.get("extensionAttributes",[]) if e.get("url")==EXT+name]
    if len(matches)>1 or name in obj:
        raise WhatIfRefused("Duplicate or alternative representations require individual review.")
    return matches[0].get("valueString") if matches else None


def _label(encounter):
    return encounter.get("label") or encounter.get("name")


def _timing(design, encounter):
    key=encounter.get("scheduledAtId")
    if not key:
        raise WhatIfRefused("This visit has no planned day in the protocol, so its timing cannot be changed.")
    if sum(x.get("scheduledAtId")==key for x in design["encounters"])!=1:
        raise WhatIfRefused("Shared or ambiguous visit timing.")
    return _pick([t for tl in design["scheduleTimelines"] for t in tl.get("timings", [])],key,"a unique timing")


ANCHOR = {"value", "type", "relativeToFrom", "relativeFromScheduledInstanceId", "relativeToScheduledInstanceId"}


def _length(text):
    m = re.fullmatch(r"P(\d+)([DW])", text or "")
    return int(m[1]) * (7 if m[2] == "W" else 1) if m else None


def _anchored(design, encounter, timing, nominal, day):
    """The timing's new duration when the visit moves to ``day``; None when the timing holds only a window.

    A visit may move only when its nominal day, its anchor visit and its duration say the same thing.
    """
    if not any(timing.get(k) not in (None, "", []) for k in ANCHOR | {"valueLabel"}):
        return None
    unclear = WhatIfRefused("This visit's timing cannot be read as a simple distance from one other visit.")
    if any(timing.get(k) in (None, "", []) for k in ANCHOR):
        raise unclear
    instances = {i["id"]: i for tl in design["scheduleTimelines"] for i in tl.get("instances", [])}
    here, there = (instances.get(timing[k]) for k in ("relativeFromScheduledInstanceId", "relativeToScheduledInstanceId"))
    kind = str((timing["type"] or {}).get("decode") if isinstance(timing["type"], dict) else "").lower()
    if not here or not there or here.get("encounterId") != encounter["id"]:
        raise unclear
    if day != nominal and any(t is not timing and t.get("relativeToScheduledInstanceId") == here["id"]
                              for tl in design["scheduleTimelines"] for t in tl.get("timings", [])):
        raise WhatIfRefused("Other visits are timed from this one, so only its window can be changed.")
    if day == nominal:
        return timing["value"]
    if here is there or kind not in ("after", "before"):
        raise WhatIfRefused("This is the study's reference day, so only its window can be changed.")
    anchor = _get_ext(_pick(design["encounters"], there.get("encounterId"), "an anchor visit"), "nominalStudyDay")
    if not re.fullmatch(r"-?\d+", anchor or ""):
        raise unclear
    zero = any(_get_ext(e, "nominalStudyDay") == "0" for e in design["encounters"])
    # Without a Day 0, Day -1 is the day before Day 1.
    place = lambda d: d if zero or d < 0 else d - 1
    if not zero and day == 0:
        raise WhatIfRefused("This study has no Day 0.")
    gap = lambda d: (place(d) - place(int(anchor))) * (1 if kind == "after" else -1)
    if gap(nominal) != _length(timing["value"]):
        raise unclear
    if gap(day) < 0:
        raise WhatIfRefused("The visit cannot move past the visit it is timed from.")
    return f"P{gap(day)}D"


def _visit(design, body):
    e = _pick(design["encounters"], body.get("id"), "a visit")
    t, nominal = _timing(design, e), _get_ext(e, "nominalStudyDay")
    _instance(design,e["id"])
    description=" ".join(str(e.get(k,"")) for k in ("label","name","description","type","encounterType","extensionAttributes"))
    if re.search(r"unscheduled|event[- ](?:driven|based|triggered)|early termination|as needed",description,re.I):
        raise WhatIfRefused("Event-based visits cannot be assigned a fixed day.")
    if any(k not in {"id","name","label","instanceType","windowLower","windowUpper","windowLabel","valueLabel",*ANCHOR} and v not in (None,"",[]) for k,v in t.items()):
        raise WhatIfRefused("Only standalone nominal days with simple windows can be previewed.")
    if not t or not re.fullmatch(r"-?\d+", nominal or ""):
        raise WhatIfRefused(f"{_label(e)} has no fixed day, so its window cannot be changed.")
    day, before, after = _whole(body.get("day"), -999, 9999, "Study day"), _whole(body.get("before"), 0, 365, "Days before"), _whole(body.get("after"), 0, 365, "Days after")
    fixed = all(t.get(k) in (None, "") for k in ("windowLower", "windowUpper"))       # a day with no window
    window = lambda key: 0 if fixed else _length(t.get(key))
    if any(window(k) is None for k in ("windowLower","windowUpper")):
        raise WhatIfRefused("Both source windows must be explicit whole days or weeks.")
    if (day, before, after) == (int(nominal), window("windowLower"), window("windowUpper")):
        raise WhatIfRefused("These are the protocol's own values. Change at least one.")
    duration = _anchored(design, e, t, int(nominal), day)
    _set_ext(e, "nominalStudyDay", str(day))
    if _get_ext(e, "nominalStudyWeek") is not None and day != int(nominal):
        e["extensionAttributes"] = [x for x in e["extensionAttributes"] if x.get("url") != EXT + "nominalStudyWeek"]
    if duration is not None:
        t["value"], t["valueLabel"] = duration, f"Day {day}"
    t["windowLower"], t["windowUpper"] = f"P{before}D", f"P{after}D"
    text = f"Day {day}" + (f" ± {before} days" if before == after and before else "" if not before + after else f" −{before} / +{after} days")
    repeats = re.search(r", then every .*$", e.get("description") or "")
    text += repeats[0] if repeats else ""
    e["description"] = t["windowLabel"] = text
    return f"{_label(e)}: {text}"


def _instance(design, encounter_id):
    found = [i for tl in design["scheduleTimelines"] for i in tl.get("instances", []) if i.get("encounterId") == encounter_id]
    if len(found)!=1:
        raise WhatIfRefused("Choose a visit with exactly one schedule occurrence.")
    instance=found[0]
    ids={i["id"] for tl in design["scheduleTimelines"] for i in tl.get("instances",[])}
    # Every USDM visit names its epoch and the visit that follows it. Neither is a condition.
    ordinary={"epochId","timelineExitId"}|({"defaultConditionId"} if instance.get("defaultConditionId") in ids else set())
    if instance.get("instanceType","ScheduledActivityInstance")!="ScheduledActivityInstance" or any(
        k not in {"id","instanceType","encounterId","activityIds","name","label"}|ordinary and val not in (None,"",[])
        for k,val in instance.items()
    ):
        raise WhatIfRefused("Only an unqualified schedule occurrence can be edited.")
    return found


def _endpoint(design, body):
    ends = [e for o in design.get("objectives", []) for e in o.get("endpoints", [])]
    e, visit = _pick(ends, body.get("id"), "an endpoint"), _pick(design["encounters"], body.get("visit"), "a visit")
    seen = [x.strip() for x in (_get_ext(e, "assessedAtEncounterIds") or "").split(";") if x.strip()]
    if not seen:
        raise WhatIfRefused("The protocol does not say at which visit this endpoint is assessed.")
    for x in seen:
        _pick(design["encounters"],x,"the source visit")
    if visit["id"] in seen:
        raise WhatIfRefused("The endpoint is already assessed at that visit.")
    old = _get_ext(e, "analysisTimepoint")
    short = re.search(r"\b(?:Week|Month|Day|Year) -?\d+\b", _label(visit) or "")
    new = short[0] if short else _label(visit)
    # The first visit is the baseline when there is more than one. Only the last one moves.
    _set_ext(e, "assessedAtEncounterIds", ";".join([*(x for x in seen[:-1] if x != visit["id"]), visit["id"]]))
    _set_ext(e, "analysisTimepoint", new)
    if old:
        e["text"] = re.sub(rf"\b{re.escape(old)}\b", lambda _: new, e.get("text") or "")
    measured = [x.strip() for x in (_get_ext(e,"measuredByActivityIds") or "").split(";") if x.strip()]
    scheduled = _instance(design,visit["id"])[0].get("activityIds",[])
    if not measured or any(a not in scheduled for a in measured):
        raise WhatIfRefused("Required measures must already be scheduled at the target visit.")
    return f"{e['id']} moves from {old or 'its timepoint'} to {new}; activity schedules unchanged."


def _activity(design, body):
    a, visit = _pick(design["activities"], body.get("id"), "an activity"), _pick(design["encounters"], body.get("visit"), "a visit")
    instances = _instance(design, visit["id"])
    there = [i for i in instances if a["id"] in i.get("activityIds", [])]
    if body.get("change") == "add":
        if there:
            raise WhatIfRefused("The activity is already done at that visit.")
        instances[0].setdefault("activityIds", []).append(a["id"])
        return f"{a['name']} added at {_label(visit)}"
    if body.get("change") == "remove":
        if not there:
            raise WhatIfRefused("The activity is not done at that visit.")
        if any(a["id"] in [v.strip() for v in (_get_ext(e,"measuredByActivityIds") or "").split(";")] for o in design.get("objectives",[]) for e in o.get("endpoints",[])):
            raise WhatIfRefused("Endpoint-linked activities cannot be removed in this preview.")
        for i in there:
            i["activityIds"] = [x for x in i["activityIds"] if x != a["id"]]
        return f"{a['name']} removed from {_label(visit)}"
    raise WhatIfRefused("Choose add or remove.")


def _participants(design, body):
    quantity = (design.get("population") or {}).get("plannedEnrollmentNumber")
    if not isinstance(quantity, dict) or "value" not in quantity:
        raise WhatIfRefused("This protocol gives no planned number of participants.")
    count = _whole(body.get("count"), 1, 1_000_000, "Participants")
    if count == quantity["value"]:
        raise WhatIfRefused("That is the protocol's own number.")
    old, quantity["value"] = quantity["value"], count
    return f"Planned participants: {int(old)} to {count}"


def _changed(doc, version, body):
    """A changed copy of the protocol and one sentence that says what changed."""
    if not isinstance(body, dict) or body.get("kind") not in KINDS:
        raise WhatIfRefused("Choose what to change.")
    doc = deepcopy(doc)
    ver = doc["study"]["versions"][0]
    if ver["versionIdentifier"] != version:
        raise WhatIfRefused("The version does not match its file.")
    text = {"visit": _visit, "endpoint": _endpoint, "activity": _activity, "participants": _participants}[body["kind"]](ver["studyDesigns"][0], body)
    return doc, text



def preview(doc, study, version, body, *, source_sha256):
    """Internal pure result. HTTP callers must omit document; no approval/export."""
    pin=digest(canonical(doc))
    versions=doc["study"]["versions"]
    if pin!=source_sha256 or len(versions)!=1 or len(versions[0].get("studyDesigns",[]))!=1:
        raise WhatIfRefused("Source changed or design is ambiguous.")
    from .ingest import load_protocol
    ledger=load_protocol(doc)
    if (str(ledger["study_id"]),str(ledger["version"]))!=(study,version):
        raise WhatIfRefused("Source study or version does not match.")
    if not isinstance(body,dict):raise WhatIfRefused("Expected a single change.")
    keys={"participants":{"count"},"visit":{"id","day","before","after"},"endpoint":{"id","visit"},"activity":{"id","visit","change"}}
    kind=body.get("kind")
    if not isinstance(kind,str) or kind not in keys or set(body)!=(keys[kind]|{"kind"}):
        raise WhatIfRefused("Unknown or ambiguous change parameters.")
    updated,change=_changed(doc,version,body)
    return {"study":study,"version":version,"change":change[:400],"source_sha256":pin,"document":updated,
            "preview_sha256":digest(canonical([pin,body,updated])),"hypothetical":True}


def options(doc):
    versions=doc["study"]["versions"]
    if len(versions)!=1 or len(versions[0]["studyDesigns"])!=1:
        raise WhatIfRefused("Exactly one version and design required.")
    d=versions[0]["studyDesigns"][0]
    def choices(rows):
        return [{"id":r["id"],"label":str(r.get("label") or r.get("name") or r["id"])[:120]} for r in rows[:500]]
    return {"source_sha256":digest(canonical(doc)), "kinds":KINDS.copy(),"visits":choices(d.get("encounters",[])),
            "activities":choices(d.get("activities",[])),"endpoints":[{"id":e["id"],"label":str(e.get("text") or e.get("label") or e["id"])[:160]} for o in d.get("objectives",[]) for e in o.get("endpoints",[])]}
