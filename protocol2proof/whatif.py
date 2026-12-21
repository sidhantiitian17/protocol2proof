"""Non-persistent counterfactual over one normalized, fixed encounter."""
from copy import deepcopy
import re
from .service import _compile_ledger, _production_stages, _envelope
from .workflow import PERSONA


def preview_window(base, body, history=()):
    keys={"encounter_id","window_before","window_after"}
    if not isinstance(body,dict) or set(body)!=keys:
        raise ValueError("Invalid scenario fields")
    encounter=body["encounter_id"]
    before,after=body["window_before"],body["window_after"]
    if not isinstance(encounter,str) or not 1<=len(encounter)<=128 or any(
           type(n) is not int or not 0<=n<=365 for n in (before,after)):
        raise ValueError("Invalid window")
    ledger=deepcopy(base["ledger"])
    selected=[o for o in ledger["obligations"] if o.get("encounter_id")==encounter]
    # Encounter identifiers are local to a design. Equal day/window values in
    # different designs do not establish that the user selected both designs.
    design_pointer = re.compile(r"^(/study/versions/\d+/studyDesigns/\d+)/")
    scopes = [{match[1] for p in row["evidence"] if (match := design_pointer.match(p))}
              for row in selected]
    if selected and (any(len(scope) != 1 for scope in scopes) or len(set.union(*scopes)) != 1):
        raise ValueError("Select an encounter from a single study design")
    timing={tuple(o.get(k) for k in ("target_day","window_before","window_after")) for o in selected}
    if len(timing)!=1 or any(type(v) is not int for v in next(iter(timing),())):
        raise ValueError("Encounter does not have one fixed supported window")
    day,old_before,old_after=timing.pop()
    if (before,after)==(old_before,old_after):
        raise ValueError("No window change")
    note=f"hypothetical:window:{encounter}:{before}:{after}"
    ids={o["id"] for o in selected}
    for o in selected:
        o.update(window_before=before,window_after=after,evidence=[*o.get("evidence",[]),note])
    ops=_production_stages(base["library"])
    build=_compile_ledger(ledger,base["library"],ops)
    from .family_impact import audit_families
    target=_envelope(build,base["library"])
    delta=ops.compare(base,target)
    impact=audit_families(base,target,history)
    affected=[r for group in ("modified","removed","added","unchanged") for r in delta[group]
              if group!="unchanged" or r["source_status"]!="source_unchanged"]
    saved={(r["family"],r["row_id"]) for r in history}
    return {"family_impact":impact,"hypothetical":True,"persisted":False,"scope":"Scenario only; not a protocol amendment or approval.",
            "change":{**body,"target_day":day,"original_before":old_before,"original_after":old_after,"evidence":note},
            "changes":delta["counts"],"affected_rows":affected,"affected_teams":sorted({PERSONA[r["family"]] for r in affected}),
            "review_indicators":[{"family":r["family"],"id":r["id"],"status":"would_require_re_review"}
                                 for r in affected if (r["family"],r["id"]) in saved],
            "changed_checks":[r for r in build["artifacts"]["edit_checks"] if ids.intersection(r["obligation_ids"])],
            "verification":build["verification"]}
