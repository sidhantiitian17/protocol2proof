"""Hypothetical protocol changes. Each one makes a full what-if version that is drafted like any other.

The protocol file is never touched. A what-if version lives in memory, is named after its base ("1.0-W1"),
and its decisions never count for a real version.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import re

EXT = "https://nest3.0/usdm-ext/"
MAX_OPEN = 6
MARK = "-W"
KINDS = {"visit": "Change a visit's day or window", "endpoint": "Move an endpoint to another visit", "activity": "Add or remove an activity at a visit",
         "participants": "Change the planned number of participants"}


class WhatIfRefused(ValueError):
    """The message is safe to show."""


def is_whatif(version):
    return MARK in version


def base_of(version):
    return version.split(MARK)[0]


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
    return next((e.get("valueString") for e in obj.get("extensionAttributes", []) if e.get("url") == EXT + name), None)


def _label(encounter):
    return encounter.get("label") or encounter.get("name")


def _timing(design, encounter):
    return next((t for tl in design["scheduleTimelines"] for t in tl.get("timings", []) if t["id"] == encounter.get("scheduledAtId")), None)


def _visit(design, body):
    e = _pick(design["encounters"], body.get("id"), "a visit")
    t, nominal = _timing(design, e), _get_ext(e, "nominalStudyDay")
    if not t or not re.fullmatch(r"-?\d+", nominal or ""):
        raise WhatIfRefused(f"{_label(e)} has no fixed day, so its window cannot be changed.")
    day, before, after = _whole(body.get("day"), -999, 9999, "Study day"), _whole(body.get("before"), 0, 365, "Days before"), _whole(body.get("after"), 0, 365, "Days after")
    window = lambda key: (lambda m: int(m[1]) * (7 if m[2] == "W" else 1) if m else None)(re.fullmatch(r"P(\d+)([DW])", t.get(key) or ""))
    if (day, before, after) == (int(nominal), window("windowLower"), window("windowUpper")):
        raise WhatIfRefused("These are the protocol's own values. Change at least one.")
    _set_ext(e, "nominalStudyDay", str(day))
    t["windowLower"], t["windowUpper"] = f"P{before}D", f"P{after}D"
    text = f"Day {day}" + (f" ± {before} days" if before == after and before else "" if not before + after else f" −{before} / +{after} days")
    e["description"] = t["windowLabel"] = text
    return f"{_label(e)}: {text}"


def _instance(design, encounter_id):
    found = [i for tl in design["scheduleTimelines"] for i in tl.get("instances", []) if i.get("encounterId") == encounter_id]
    if not found:
        raise WhatIfRefused("That visit is not in the schedule.")
    return found


def _endpoint(design, body):
    ends = [e for o in design.get("objectives", []) for e in o.get("endpoints", [])]
    e, visit = _pick(ends, body.get("id"), "an endpoint"), _pick(design["encounters"], body.get("visit"), "a visit")
    seen = [x.strip() for x in (_get_ext(e, "assessedAtEncounterIds") or "").split(";") if x.strip()]
    if seen and seen[-1] == visit["id"]:
        raise WhatIfRefused("The endpoint is already assessed at that visit.")
    old = _get_ext(e, "analysisTimepoint")
    short = re.search(r"\b(?:Week|Month|Day|Year) -?\d+\b", _label(visit) or "")
    new = short[0] if short else _label(visit)
    # The first visit is the baseline when there is more than one. Only the last one moves.
    _set_ext(e, "assessedAtEncounterIds", ";".join([*(x for x in seen[:-1] if x != visit["id"]), visit["id"]]))
    _set_ext(e, "analysisTimepoint", new)
    if old:
        e["text"] = re.sub(rf"\b{re.escape(old)}\b", lambda _: new, e.get("text") or "")
    added = []
    known = {a["id"]: a["name"] for a in design["activities"]}
    instances = _instance(design, visit["id"])
    for a in filter(None, (x.strip() for x in (_get_ext(e, "measuredByActivityIds") or "").split(";"))):
        if a in known and not any(a in i.get("activityIds", []) for i in instances):
            instances[0].setdefault("activityIds", []).append(a)
            added.append(known[a])
    return f"{e['id']} moves from {old or 'its timepoint'} to {new}" + (f"; {', '.join(added)} added at {_label(visit)}" if added else "")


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


def changed(doc, version, name, body):
    """A changed copy of the protocol and one sentence that says what changed."""
    if not isinstance(body, dict) or body.get("kind") not in KINDS:
        raise WhatIfRefused("Choose what to change.")
    doc = deepcopy(doc)
    ver = doc["study"]["versions"][0]
    if ver["versionIdentifier"] != version:
        raise WhatIfRefused("The version does not match its file.")
    text = {"visit": _visit, "endpoint": _endpoint, "activity": _activity, "participants": _participants}[body["kind"]](ver["studyDesigns"][0], body)
    ver["versionIdentifier"] = name
    return doc, text


def create(catalog, study, version, body, check):
    """Open a what-if version. It can start from another one, so changes can be combined."""
    with catalog.upload_lock:
        if (study, version) not in catalog._members:
            raise KeyError(version)
        if len(catalog.whatifs) >= MAX_OPEN:
            raise WhatIfRefused(f"{MAX_OPEN} what-if versions are open. Close one first.")
        earlier = [c["change"] for c in (catalog.whatifs.get((study, version)),) if c]
        catalog.whatif_count += 1
        name = f"{base_of(version)}{MARK}{catalog.whatif_count}"
        doc, text = changed(catalog._inputs(study, version)[0], version, name, body)
        catalog.whatifs[study, name] = {"change": "; ".join([*earlier, text]), "since": datetime.now(timezone.utc).isoformat(timespec="microseconds")}
        catalog.register(study, name, doc, sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest())
        try:
            check(study, name)
        except Exception:
            remove(catalog, study, name)
            raise
    return {"study": study, "version": name, "change": catalog.whatifs[study, name]["change"]}


def remove(catalog, study, version):
    if (study, version) not in catalog.whatifs:
        raise KeyError(version)
    del catalog.whatifs[study, version]
    catalog.unregister(study, version)


def visible(history, study, version, whatifs):
    """A real version ignores what-if decisions. A what-if sees real ones and its own since it was opened."""
    own = whatifs.get((study, version))
    return [h for h in history if not is_whatif(h["version"]) or (own and h["version"] == version and h["ts"] >= own["since"][:len(h["ts"].split('+')[0])])]
