"""Read-only, occurrence-level evidence acquisition map. Never a clinical sign-off."""
from collections import Counter, defaultdict
from .dmp_scope import resolve_link
from .scope_schema import study_scope_matches
from .review import COLLECTION, FAMILIES, ROUTES

# One independent source request can support several generated outputs.
REQUESTS = {
    "acquisition_route": ("Study operations", "Versioned acquisition plan: activity/concept, occurrence and collection channel."),
    "capture_item": ("Sponsor EDC standards", "Study library version, form/item OIDs, acquisition channel and applicable occurrence."),
    "cdash_variable": ("Sponsor collection standards", "Approved collection item to CDASH variable, value type, units and codelist."),
    "visit_form_usage": ("Study operations", "Form OID to encounter or log axis, activity, session, predicate and population scope."),
    "vendor_registration": ("Vendor data manager", "Signed transfer specification, analyte/test ID, specimen, unit, applicable visits and channel."),
    "check_spec": ("Study data manager", "Study-specific rule with source, trigger, comparator, unit, anchor, population and exceptions."),
    "dmp_applicability": ("Study data manager", "Versioned DMP item to protocol occurrence and applicable population/condition with evidence."),
    "report_link": ("Study reporting owner", "Explicit DMP item to ReportID and output specification, or documented nonrequirement."),
    "target_mapping": ("Sponsor SDTM standards", "Collection/vendor source row to variable and value-level where, origin, method and terminology."),
}
FAMILY_REQUEST = dict(ecrf="capture_item",cdash="cdash_variable",collation="visit_form_usage",dta="vendor_registration",
                      edit_checks="check_spec",dmp="dmp_applicability",reports="report_link",sdtm="target_mapping")


def _candidate_present(f, rows):
    """A draft with a concrete mapping is still only a draft, never 'validated'."""
    keys={"ecrf":("library_id","field_oid"),"cdash":("library_id","cdash_variable"),
          "collation":("form_oid",),"dta":("vendor_test_id","vendor_code"),
          "sdtm":("mapping_id","sdtm_target"),"dmp":("item_id",),"reports":("report_id",)}
    if f=="edit_checks":
        return any(r.get("lower_day") is not None and r.get("upper_day") is not None for r in rows)
    return any(all(r.get(k) for k in keys[f]) and r.get("classification") in {"Reused","Modified"}
               and not r.get("proposal_only") and not r.get("contains_proposals") for r in rows)


def compile_gaps(build, graph, matrix):
    ledger=build["ledger"]; ids=[o["id"] for o in ledger["obligations"]]
    study,version=ledger["study_id"],ledger["version"]
    pin=build["source_binding"]["protocol_sha256"]
    if not pin or any((r["study_id"],r["version"])!=(study,version) for r in (graph,matrix)) or (
            graph["protocol_sha256"]!=pin or set(ids)!=set(graph["occurrences"]) or len(set(ids))!=len(ids)):
        raise ValueError("Inconsistent study/version/occurrence source snapshot")
    indexed=defaultdict(list); hypotheses=Counter()
    for f in FAMILIES:
        for row in build["artifacts"][f]:
            for oid in set(row["obligation_ids"]): indexed[oid,f].append(row)
    for row in matrix["rows"]:
        hypotheses.update(set(row["obligation_ids"]))
    dmp_index=defaultdict(list)
    for item in build["library"].get("dmp",()):
        if study_scope_matches(item,ledger): dmp_index[item.get("id")].append(item)
    def waived(row,ob):
        items=dmp_index.get(row.get("item_id"),())
        if len(items)!=1 or row.get("report_id") or items[0].get("report_id"): return False
        link=resolve_link(items[0],ob,study,version)
        return (row.get("report_link_status")=="not_required" and link is not None and
                link.get("null_report_reason")=="not_required" and
                set(link.get("evidence",()))==set(row.get("applicability_evidence",())))
    rows=[]; requested=defaultdict(list); tally=defaultdict(Counter)
    for ob in sorted(ledger["obligations"], key=lambda x:x["id"]):
        oid=ob["id"]; route=ROUTES.get(str(ob.get("route")).lower()) if ob.get("route_evidence") else None
        occ=graph["occurrences"][oid]; asks=set(); families={}
        for f in sorted(FAMILIES):
            artifacts=indexed[oid,f]
            if f in COLLECTION|{"dta"} and route is None:
                state="unknown_route"; asks.add("acquisition_route")
            elif f in COLLECTION|{"dta"} and f not in route:
                state="outside_declared_route"
            elif f=="reports":
                dmp=indexed[oid,"dmp"]
                if dmp and all(waived(r,ob) for r in dmp) and not artifacts:
                    state="explicitly_not_required"
                elif dmp and all(r.get("report_link_status")=="matched" or waived(r,ob) for r in dmp) and (
                    _candidate_present(f,artifacts) and
                    {r.get("report_id") for r in dmp if r.get("report_link_status")=="matched"}==
                    {r.get("report_id") for r in artifacts}):
                    state="draft_link_only"
                else:
                    state="unknown"
            elif _candidate_present(f,artifacts):
                state="draft_link_only"
            elif artifacts:
                state="unresolved_draft"
            else:
                state="missing_artifact"
            families[f]=state; tally[f][state]+=1
            if state in ("unknown","unresolved_draft","missing_artifact"):
                asks.add(FAMILY_REQUEST[f])
        for req in asks: requested[req].append(oid)
        rows.append(dict(obligation_id=oid,families=families,route=ob.get("route"),candidate_cells=hypotheses[oid],
                         scope_facts=sorted(occ["facts"]),unresolved_scope=occ["unresolved_scope"],
                         condition_ids=[c["id"] for c in occ["conditions"]],request_ids=sorted(asks)))
    requests=[dict(request_id=k,authority=REQUESTS[k][0],minimum_evidence=REQUESTS[k][1],
                   obligation_ids=v,occurrence_count=len(v)) for k,v in sorted(requested.items(),key=lambda x:(-len(x[1]),x[0]))]
    return dict(schema="evidence-gaps/1",study_id=study,version=version,protocol_sha256=pin,
                library_files=build["library"].get("files",{}),clinical_signoff=False,importable=False,
                review_only=True,occurrence_count=len(ids),candidate_cell_count=len(matrix["rows"]),
                by_family={k:dict(v) for k,v in sorted(tally.items())},rows=rows,requests=requests)
