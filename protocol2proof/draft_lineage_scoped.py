"""Read-only graph for one activity in an already selected local draft."""
from collections import Counter
import re


def lineage_graph(study, version, view, *, activity_id, scope="draft"):
    if scope not in {"draft", "reviewed"} or not study or not version or not activity_id:
        raise ValueError("Invalid graph scope")
    items = [r for r in view["items"] if r["key"] == activity_id]
    if len(items) != 1:
        raise KeyError(activity_id)
    tables = view["tables"]
    rows = lambda key: tables.get(key, ([], []))[1]
    key = lambda *parts: [study, version, *parts]
    result = {"study": study, "version": version, "activity_id": activity_id, "scope": scope,
              "review_authority": "local_rehearsal", "clinical_signoff": False,
              "state": items[0]["state"], "supported": ["activity", "form", "occurrence", "field", "sdtm_target"],
              "edges": [], "gaps": [], "truncated": False}
    def emit(kind, source, target, evidence):
        if len(result["edges"]) < 200:
            result["edges"].append(dict(kind=kind, source=source, target=target, evidence=evidence))
        else:
            result["truncated"] = True
    def gap(detail):
        if detail not in result["gaps"]:
            if len(result["gaps"]) < 40:
                result["gaps"].append(detail)
            else:
                result["truncated"] = True
    if scope == "reviewed" and result["state"] != "approved":
        gap("No current local approval for this activity.")
        return result
    targets = Counter((r.get("Domain"),r.get("Variable")) for r in rows("SDTM_Variables"))
    fields = Counter((r.get("FormOID"),r.get("FieldOID")) for r in rows("Fields"))
    visits = Counter(r.get("USDM Encounter ID") for r in rows("Visits"))
    for link in view["lineage"]:
        if link.get("Activity ID") != activity_id or (scope=="reviewed" and link.get("Review State")!="Approved"):
            continue
        oid = link.get("FormOID")
        if not oid:
            gap("Missing form identity.")
            continue
        form = key("form",oid)
        emit("form",key("activity",activity_id),form,{"source":link.get("Protocol Source"),"state":link.get("Review State")})
        for r in rows("Occurrences"):
            if (r.get("Activity ID"),r.get("FormOID")) != (activity_id,oid):
                continue
            identity=[r.get(k) for k in ("Timeline ID","Instance ID","Encounter ID")]
            if not all(identity):
                gap("An occurrence has incomplete source identity.")
                continue
            emit("occurrence",form,key("occurrence",activity_id,oid,*identity),{k:r.get(k) for k in ("Applicability","Conditions","Source scope")})
            if visits[identity[-1]] == 1:
                emit("visit",key("occurrence",activity_id,oid,*identity),key("visit",identity[-1]),{"basis":"USDM Encounter ID"})
            else:
                gap("Encounter identity absent or ambiguous in the Visits table.")
        for r in rows("Fields"):
            if r.get("FormOID") != oid:
                continue
            fid=r.get("FieldOID")
            if not fid or fields[oid,fid]!=1:
                gap("Absent or ambiguous field identity.")
                continue
            field=key("field",oid,fid)
            emit("field",form,field,{"basis":"Form catalogue membership only; no activity-specific measurement established."})
            domain,var=r.get("SDTM Target Domain"),r.get("SDTM Target Variable")
            if domain and var and targets[domain,var]==1 and r.get("Target Resolution")=="Exact library row; not approved":
                emit("sdtm_target",field,key("sdtm_target",domain,var),{"basis":r["Target Resolution"]})
            else:
                gap(f"{oid}.{fid}: no unique resolved library target.")
    # Only literal, source-carried references. Domain, title and table order are not origins.
    activity = key("activity", activity_id)
    def tokens(value):
        return {s.strip() for s in re.split("[;,]", str(value or "")) if s.strip()}
    def unique(table, cols):
        entries = [(tuple(str(r.get(c) or "") for c in cols), r) for r in rows(table)]
        counts = Counter(k for k,_ in entries)
        for identity,r in entries:
            if not identity[0] or counts[identity] != 1:
                gap(f"{table}: incomplete or ambiguous identity; edge withheld.")
                continue
            yield identity,r
    forms = {r["FormOID"] for r in view["lineage"] if r.get("Activity ID")==activity_id and
             (scope!="reviewed" or r.get("Review State")=="Approved") and r.get("FormOID")}
    checks = set()
    for (cid,),r in unique("EditChecks",["Check ID"]):
        oid=r.get("CRF Form OID")
        if oid in forms:
            checks.add(cid)
            emit("edit_check",key("form",oid),key("edit_check",cid),{"basis":"CRF Form OID; library association only"})
    for (cid,case),r in unique("TestCases",["Check ID","Case"]):
        if cid in checks and case:
            emit("test_case",key("edit_check",cid),key("test_case",cid,case),{"basis":"Check ID"})
    ends=set()
    for (eid,),r in unique("Endpoints",["Endpoint ID"]):
        if activity_id in tokens(r.get("Activity IDs")):
            ends.add(eid)
            emit("endpoint",activity,key("endpoint",eid),{"basis":"Activity IDs","state":r.get("Review State")})
    reports={ident[0] for ident,_ in unique("ReviewReports",["ReportID"])}
    for (iid,),r in unique("DMP_Items",["ItemID"]):
        for eid in ends:
            if r.get("Selected Because")==f"measures {eid}":
                emit("dmp_item",key("endpoint",eid),key("dmp_item",iid),{"basis":"Explicit endpoint selection"})
                rid=r.get("ReportID")
                if rid in reports: emit("report",key("dmp_item",iid),key("report",rid),{"basis":"ReportID"})
                elif rid: gap("Referenced report is absent or ambiguous.")
    for identity,r in unique("DTA_Concepts",["DTAID","ConceptName","Specimen","VendorTestCode","ReportedUnit","Source Activity IDs"]):
        if activity_id in tokens(r.get("Source Activity IDs")) and identity[1]:
            emit("vendor_test",activity,key("vendor_test",*identity),{"basis":"Source Activity IDs; not independent route confirmation",
                 "classification":r.get("Classification"),"state":r.get("Review State")})
    result["supported"] += ["visit","edit_check","test_case","endpoint","dmp_item","report","vendor_test"]
    result["coverage"] = {n: ("explicit keys only" if n in {"Forms","Fields","Visits","Occurrences","SDTM_Variables","EditChecks",
                         "TestCases","Endpoints","DMP_Items","ReviewReports","DTA_Concepts"} else "origin not traced")
                         for n in tables}
    if not result["edges"]:
        gap("No explicit source-to-form link.")
    return result

def lineage_records(study, version, view, *, scope="draft", limit=1500):
    """Bounded workbook preview. Footer counts not-inspected activities explicitly."""
    import json
    if not 1 <= limit <= 1500:
        raise ValueError("Invalid lineage preview limit")
    records = []
    activities = [r["key"] for r in view["items"] if not r.get("kind")]
    if len(set(activities)) != len(activities):
        raise ValueError("Ambiguous activity identity")
    inspected = 0
    partial = False
    for activity in activities:
        if len(records) >= limit:
            break
        graph = lineage_graph(study,version,view,activity_id=activity,scope=scope)
        inspected += 1
        for row in [*graph["edges"], *({"kind":"gap","source":[],"target":[],"evidence":{"reason":g}} for g in graph["gaps"])]:
            if len(records) >= limit:
                partial = True
                break
            records.append({"Study":study,"Version":version,"Scope":scope,"Activity":activity,"Review state":graph["state"],
                            "Kind":row["kind"], **{k.title():json.dumps(row[k],ensure_ascii=False,sort_keys=True) for k in ("source","target","evidence")}})
        partial |= graph["truncated"]
    tables_with_keys = {"Forms","Fields","Visits","Occurrences","SDTM_Variables","EditChecks","TestCases","Endpoints","DMP_Items","ReviewReports","DTA_Concepts"}
    untraced = {n:len(rs) for n,(_,rs) in view["tables"].items() if n not in tables_with_keys}
    for name,count in untraced.items():
        if len(records) >= limit:
            partial = True
            break
        records.append({"Study":study,"Version":version,"Scope":scope,"Activity":"","Review state":"Unknown",
                        "Kind":"untraced artifact","Source":"","Target":name,
                        "Evidence":f"{count} output rows; no activity origin is established by this graph."})
    return records, {"untraced_artifact_counts":untraced,"activities_total":len(activities),"activities_inspected":inspected,"records_shown":len(records),
                     "truncated":bool(partial or inspected < len(activities)), "coverage":"Explicit supported edges only; not a complete lineage certificate."}
