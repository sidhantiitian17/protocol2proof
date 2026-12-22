"""Independent bounded raw-document witness. Never derive a visit from a duration alone."""
import re
from collections import defaultdict

FIELDS = ("target_day","window_before","window_after")
NS="https://nest3.0/usdm-ext/nominalStudyDay"

def _objects(owner,key):
    return [v for v in owner.get(key,[]) if isinstance(v,dict)]

def _one(records, key, value):
    matches=[v for v in records if value is not None and v.get(key)==value]
    return matches[0] if len(matches)==1 else {}

def _nominal(enc):
    values=[x.get("valueString") for x in _objects(enc,"extensionAttributes") if x.get("url")==NS]
    if len(values)==1 and re.fullmatch(r"-?[0-9]+",str(values[0])):
        return int(values[0])
    return None

def _days(value):
    if not isinstance(value,str) or not re.fullmatch(r"P[0-9]+D",value):
        return None
    return int(value[1:-1])

def _tuple(enc, timing, instances, encounters):
    named=_nominal(enc)
    if not timing:
        return named,None,None
    label=re.fullmatch(r"Day\s+([+-]?[0-9]+)",str(timing.get("valueLabel")),re.I)
    readings={n for n in (named,int(label[1]) if label else None) if n is not None}
    anchor=_one(instances,"id",timing.get("relativeToScheduledInstanceId"))
    start=_nominal(_one(encounters,"id",anchor.get("encounterId")))
    span=_days(timing.get("value"))
    direction=str((timing.get("type") or {}).get("decode","")).casefold()
    if start is not None and span is not None and direction in {"before","after"}:
        endpoint=start-span if direction=="before" else start+span
        # Across day zero, a protocol's convention is necessary.
        if start==0 or (min(start,endpoint)>0 or max(start,endpoint)<0):
            readings.add(endpoint)
    return (next(iter(readings)) if len(readings)==1 else None,
            _days(timing.get("windowLower")), _days(timing.get("windowUpper")))

def raw_index(raw):
    """Key by actual design/timeline/instance/encounter/activity relation, not supplied citations."""
    rows=defaultdict(list)
    versions=_objects(raw.get("study",{}),"versions")
    if len(versions)!=1:
        return {}
    for di,design in enumerate(_objects(versions[0],"studyDesigns")):
        encounters=_objects(design,"encounters")
        for ti,timeline in enumerate(_objects(design,"scheduleTimelines")):
            instances=_objects(timeline,"instances")
            rules=_objects(timeline,"timings")
            path=f"/study/versions/0/studyDesigns/{di}/scheduleTimelines/{ti}"
            for ii,instance in enumerate(instances):
                enc=_one(encounters,"id",instance.get("encounterId"))
                matches=[(n,r) for n,r in enumerate(rules)
                         if r.get("relativeFromScheduledInstanceId")==instance.get("id")
                         and (enc.get("scheduledAtId") is None or r.get("id")==enc["scheduledAtId"])]
                rule_i,rule = matches[0] if len(matches)==1 else (None,{})
                ref=(f"{path}/timings/{rule_i}" if rule else f"{path}/instances/{ii}")
                values=_tuple(enc,rule,instances,encounters)
                for activity in instance.get("activityIds",[]):
                    key=(design.get("id"),timeline.get("id"),instance.get("id"),enc.get("id"),activity)
                    rows[key].append((ref,values))
    return {k:v[0] for k,v in rows.items() if len(v)==1}

def compare(index,ob):
    key=tuple(ob.get(k) for k in ("design_id","timeline_id","instance_id","encounter_id","activity_id"))
    ref,values=index.get(key,("/study/versions",(None,None,None)))
    errors=[field for field,wanted in zip(FIELDS,values) if
            type(ob.get(field))!=type(wanted) or ob.get(field)!=wanted]
    status=("mismatch" if errors else "verified" if all(x is not None for x in values)
            else "partial" if any(x is not None for x in values) else "not_evaluated")
    return status,ref,errors
