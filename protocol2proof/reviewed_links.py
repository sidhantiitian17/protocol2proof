"""Regenerate reviewed design links separately from approved executable metadata.

Absence of a strict compiler row does not erase an explicit current activity/form
decision. Conversely that decision does not authorize a field, visit or transfer.
"""
from collections import defaultdict
from .workflow import _hash


def derive(source, ledger, catalogue, snapshot, selected):
    catalogue_refs=defaultdict(set)
    for field in catalogue.get("collection",[]):
        if field.get("form_oid"):
            catalogue_refs[field["form_oid"]].update(
                ref for ref in field.get("evidence",[]) if isinstance(ref,str) and ref)
    decisions={row["activity_id"]:row for row in snapshot["decisions"]}
    design_rows=[];schedules=[];unresolved=[]
    for di,design in enumerate(source["study"]["versions"][0]["studyDesigns"]):
        encounters={x["id"]:x for x in design.get("encounters",[])}
        for ai,activity in enumerate(design["activities"]):
            aid=activity["id"]
            ap=f"/study/versions/0/studyDesigns/{di}/activities/{ai}"
            for form in sorted(selected.get(aid) or ()):
                if not catalogue_refs.get(form):
                    unresolved.append(dict(activity_id=aid,form_oid=form,code="CATALOGUE_FORM_EVIDENCE_REQUIRED"))
                    continue
                dec=decisions[aid]
                key=_hash([ledger["study_id"],ledger["version"],design["id"],aid,form])
                design_rows.append(dict(id=key,activity_id=aid,activity_name=activity.get("name"),
                        form_oid=form,status="reviewed_activity_form_design",field_mapping="pending_separate_review",
                        approved_field_count=0,source_refs=sorted(set([ap]+dec["source_refs"])),
                        catalogue_refs=sorted(catalogue_refs[form]),reviewer=dec["reviewer"],
                        reason=dec["reason"],revision=dec["revision"],proposal_sha256=dec["proposal_sha256"]))
                # Preserve distinct occurrences and conditions. Joining only on
                # Activity ID and visit label alone would silently collapse separate arms.
                grouped=defaultdict(list)
                for row in ledger["obligations"]:
                    if (row["design_id"]==design["id"] and row["activity_id"]==aid and
                        row["instance_id"] and row["encounter_id"] in encounters):
                        grouped[(row["timeline_id"],row["instance_id"],row["encounter_id"])].append(row)
                if not grouped:unresolved.append(dict(activity_id=aid,form_oid=form,code="NO_BOUND_SCHEDULE"))
                for (timeline,instance,eid),obs in sorted(grouped.items()):
                    scopes={_hash(c):c for row in obs for c in row.get("condition_scopes",[])}
                    schedules.append(dict(id=_hash([key,timeline,instance,eid]),reviewed_link_id=key,
                        activity_id=aid,form_oid=form,timeline_id=timeline,instance_id=instance,encounter_id=eid,
                        visit_label=obs[0].get("visit_label"),status="source_scheduled_candidate",
                        cell_approved=False,applicability="pending_separate_review",condition_scopes=[
                            scopes[k] for k in sorted(scopes)],obligation_ids=sorted({row["id"] for row in obs}),
                        source_refs=sorted({p for row in obs for p in row["evidence"]})))
    return dict(schema="reviewed-activity-form-design/1",clinical_signoff=False,
                crf_rows=design_rows,schedule_rows=schedules,unresolved=unresolved)
