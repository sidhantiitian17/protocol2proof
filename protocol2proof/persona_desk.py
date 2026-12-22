"""Read-only PS-03 task projections. A persona selects tasks, never permissions."""
from copy import deepcopy
from hashlib import sha256
import json

PERSONAS = {
    "clinical-data-manager": ("Clinical Data Manager", "Resolve form, visit and edit-check design gaps.",
                              ("ecrf","collation","edit_checks")),
    "clinical-medical-experts": ("Clinical & Medical Experts", "Read the protocol basis for each scheduled, conditional assessment.",
                                 ("protocol_obligation",)),
    "central-monitor": ("Central Monitor", "Trace monitoring checks and report coverage to planned vendor transfers.",
                        ("dta","dmp","reports")),
    "statistician": ("Statistician", "Inspect collection-to-standard lineage, value-level qualifiers and missing targets.",
                     ("cdash","sdtm")),
    "trial-leads": ("Trial Leads", "Compare family readiness and amendment impact before assigning follow-up.",
                    ("family_readiness",)),
}
FACTS = {
    "ecrf": ("form_oid","field_oid","encounter_id","condition","cdash_variable","route"),
    "collation": ("form_oid","axes","visits","is_log","log_usage_status"),
    "edit_checks": ("kind","encounter_id","condition","lower_day","upper_day","review_reason"),
    "protocol_obligation": ("concept","unit","specimen","encounter_id","visit_label","condition","population",
                            "target_day","window_before","window_after","route","design_id","timeline_id"),
    "dta": ("concept","vendor_code","vendor_test_id","encounter_id","unit","specimen","review_reason"),
    "dmp": ("item_id","report_id","report_link_status","threshold","unit","threshold_unit","review_reason"),
    "reports": ("report_id","label","review_reason"),
    "cdash": ("form_oid","field_oid","cdash_variable","sdtm_target","condition","domain"),
    "sdtm": ("declared_domain","mapping_id","sdtm_target","target_where","origin","method","source_row_ids","condition"),
}


def _hash(obj):
    return sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _task(family,row):
    medical=family=="protocol_obligation"
    attention = ((row.get("population") is None or row.get("condition") is not None) if medical
                 else row.get("classification") not in ("Reused","Modified","New") or
                 any(row.get(k) for k in ("unresolved","uncertain","ambiguities")))
    return dict(family=family,id=row["id"],requires_attention=bool(attention),
                obligation_ids=[row["id"]] if medical else list(row["obligation_ids"]),
                citations=list(row["evidence"]), facts={k:deepcopy(row.get(k)) for k in FACTS[family]})


def _family_cards(view):
    families=((view.get("comparison") or {}).get("family_impact") or {}).get("families",{})
    cards=[]
    for family,unresolved in sorted(view["readiness"]["unresolved_by_family"].items()):
        rows=view["artifacts"][family]
        impact=families.get(family)
        changed=(sum(r["status"]!="unchanged" for r in impact["rows"]) if impact is not None else None)
        refs=sorted({ref for r in rows for ref in r["evidence"]})
        cards.append(dict(id=family,family="family_readiness",requires_attention=bool(unresolved or changed),
                          citations=refs[:8],obligation_ids=[],facts=dict(draft_rows=len(rows),unresolved=unresolved,
                          amendment_changed=changed,source_citation_count=len(refs))))
    return cards


def persona_desk(catalog, study: str, version: str, persona: str, *, focus: str="all",
                 encounter_id: str|None=None, comparison_version: str|None=None, offset: int=0, limit: int=30, expected_view_sha256: str|None=None) -> dict:
    """Return a bounded task window; never select raw documents, edit a draft or attest."""
    if persona not in PERSONAS or focus not in ("all","attention"):
        raise ValueError("Unknown task perspective or focus")
    if type(offset)!=int or offset<0 or type(limit)!=int or not 1<=limit<=100:
        raise ValueError("Invalid task page")
    if comparison_version is not None and (persona!="trial-leads" or not isinstance(comparison_version,str)
                                            or not comparison_version or comparison_version==version):
        raise ValueError("A distinct comparison version is available only for Trial Leads")
    view=catalog.current_view(study,version)
    if comparison_version is not None:
        # A hosted caller must authorize both selected revisions independently.
        view={**view,"comparison":catalog.compare(study,comparison_version,study,version)}
    label,question,families=PERSONAS[persona]
    if persona=="trial-leads":
        tasks=_family_cards(view)
    elif persona=="clinical-medical-experts":
        tasks=[_task("protocol_obligation",r) for r in view["study"]["obligations"]]
    else:
        tasks=[_task(f,r) for f in families for r in view["artifacts"][f]]
    if encounter_id is not None:
        if not isinstance(encounter_id,str) or not encounter_id or persona=="trial-leads":
            raise ValueError("Encounter selection is unavailable for this view")
        applicable={o["id"] for o in view["study"]["obligations"] if o.get("encounter_id")==encounter_id}
        if not applicable:
            raise ValueError("Unknown encounter in the selected study version")
        tasks=[r for r in tasks if any(oid in applicable for oid in r["obligation_ids"])]
    tasks.sort(key=lambda r:(not r["requires_attention"],r["family"],r["id"]))
    selected=[r for r in tasks if focus=="all" or r["requires_attention"]]
    source=view["source_binding"]; ledger=view["study"]
    config=dict(schema="p2p-persona-desk-v1",persona=persona,focus=focus,encounter_id=encounter_id,comparison_version=comparison_version,families=list(families))
    identity=dict(study_id=ledger["study_id"],version=ledger["version"],source_binding=source,
                  config_sha256=_hash(config),tasks_sha256=_hash(selected))
    pin=_hash(identity)
    if expected_view_sha256 is not None and expected_view_sha256!=pin:
        raise ValueError("Stale persona task view")
    return dict(**identity,view_sha256=pin,config=config,label=label,question=question,offset=offset,
                scope_note=("Rows touching the selected encounter; multi-visit rows retain full scope."
                            if encounter_id is not None else "Selected study version; no encounter filter."),
                total=len(selected),attention_count=sum(r["requires_attention"] for r in tasks),
                rows=selected[offset:offset+limit],read_only=True,authorization_role=False,clinical_signoff=False)
