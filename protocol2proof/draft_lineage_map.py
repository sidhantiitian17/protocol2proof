"""How protocol elements lead to outputs, as a map to walk in both directions."""
from collections import defaultdict
import re


ORDER = ("Endpoint", "Visit", "Activity", "Form", "Field", "Edit check", "Review item", "Report", "Vendor test", "Vendor transfer", "SDTM dataset", "SDTM variable", "Trial design")
SOURCES = {"Endpoint", "Visit", "Activity"}
SHOWN = 8


def _split(text):
    return [x.strip() for x in str(text or "").split(",") if x.strip()]


def build(view, activities, sections):
    """Nodes and directed edges, from the protocol towards outputs. Every edge is a link the draft itself used."""
    t = {k: rows for k, (_, rows) in view["tables"].items()}
    nodes, down = {}, defaultdict(set)

    def node(kind, id_, label, **more):
        nodes.setdefault(f"{kind}:{id_}", {"id": f"{kind}:{id_}", "kind": kind, "code": str(id_), "label": str(label or id_), **more})
        return f"{kind}:{id_}"

    def link(a, b):
        if a in nodes and b in nodes and a != b:
            down[a].add(b)
    for r in t["Visits"]:
        node("Visit", r["USDM Encounter ID"], r["Visit"], detail=r["Timing (protocol)"])
    for a, name in activities.items():
        node("Activity", a, name, detail=f"Protocol section {sections[a]}" if sections.get(a) else "")
    ends = {e["Endpoint ID"]: e for i in view["items"] for e in i.get("endpoints", ())}
    for id_, e in ends.items():
        n = node("Endpoint", id_, e["Endpoint"], detail=e["Level"])
        for a in e["activities"]:
            link(n, f"Activity:{a}")
    for i in view["items"]:
        for enc in i["encounters"]:
            link(f"Visit:{enc}", f"Activity:{i['key']}")
    for r in t["Forms"]:
        n = node("Form", r["FormOID"], r["FormName"], detail=f"{r['Classification']}, {str(r['Review State']).lower()}")
        for a in _split(r["Source Activity IDs"]):
            link(f"Activity:{a}", n)
    for r in t["Fields"]:
        n = node("Field", f"{r['FormOID']}.{r['FieldOID']}", r["Question Text"], detail=r["Classification"])
        link(f"Form:{r['FormOID']}", n)
        domain, variable = r.get("SDTM Target Domain"), r.get("SDTM Target Variable")
        if domain and variable and "PENDING" not in (domain, variable):
            v = node("SDTM variable", f"{domain}.{variable}", f"{domain}.{variable}")
            link(n, v)
            link(v, node("SDTM dataset", domain, next((d["Description"] for d in t["SDTM_Datasets"] if d["Dataset"] == domain), domain)))
    for r in t["EditChecks"]:
        n = node("Edit check", r["Check ID"], r.get("Condition / Logic (Plain English)"), detail=r["Classification"])
        for s in _split(r.get("Source Activity IDs")):
            link(f"Visit:{s}", n)
        link(f"Form:{r['CRF Form OID']}", n)
    by_domain, by_name = defaultdict(list), {}
    for r in t["Forms"]:
        by_domain[r.get("Primary SDTM Domain")].append(r["FormOID"])
        by_domain[r["FormOID"]].append(r["FormOID"])
        by_name[r["FormName"]] = r["FormOID"]
    for r in t["SDTM_Variables"]:
        code = f"{r['Domain']}.{r['Variable']}"
        if f"SDTM variable:{code}" in nodes:
            continue
        # Assigned and derived variables have no field of their own: they follow from the forms their origin names, or from the domain's forms.
        n = node("SDTM variable", code, code)
        named = [o for o in re.findall(r"\b([A-Z0-9]{2,8})\.[A-Z0-9]+", str(r.get("Origin / Source / Method / Comment") or "")) if f"Form:{o}" in nodes]
        for oid in named or by_domain[r["Domain"]]:
            link(f"Form:{oid}", n)
        link(n, f"SDTM dataset:{r['Domain']}")
    for r in t["DMP_Items"]:
        n = node("Review item", r["ItemID"], r.get("Data Review Check"), detail=r.get("Type"))
        because = str(r.get("Selected Because") or "")
        if because.startswith("measures "):
            link(f"Endpoint:{because[9:]}", n)
            for name, oid in by_name.items():
                if f"every {name} record" in str(r.get("Data Review Check")):
                    link(f"Form:{oid}", n)
        elif because.endswith(" represented") and because.startswith("Library candidate: "):
            for oid in by_domain[because[19:-12]]:
                link(f"Form:{oid}", n)
        if r.get("ReportID"):
            report = next((x for x in t["ReviewReports"] if x["ReportID"] == r["ReportID"]), None)
            if report:
                link(n, node("Report", r["ReportID"], report.get("Report")))
    for r in t["DTA_Summary"]:
        node("Vendor transfer", r["DTAID"], r["Vendor data"], detail=r["How often"])
    for r in t["DTA_Concepts"]:
        n = node("Vendor test", f"{r['DTAID']}.{r['ConceptName']}", r["ConceptName"], detail=r["Classification"])
        link(n, f"Vendor transfer:{r['DTAID']}")
        for a in _split(r.get("Source Activity IDs")):
            link(f"Activity:{a}", n)
    for r in t["DTA_Visit_Map"]:
        for a in _split(str(r.get("Notes") or "").removeprefix("Activities: ")):
            link(f"Activity:{a}", f"Vendor transfer:{r['DTAID']}")
    for r, enc in zip(t["SDTM_TV"], (v["USDM Encounter ID"] for v in t["Visits"])):
        link(f"Visit:{enc}", node("Trial design", f"TV.{r['VISITNUM']}", f"Trial visit {r['VISITNUM']}: {r['VISIT']}"))
    return nodes, down


def focus(nodes, down, id_, shown=SHOWN):
    """One element with everything it comes from and everything that follows from it, grouped by kind."""
    here = nodes[id_]                                            # an unknown element raises KeyError
    up = defaultdict(set)
    for a, targets in down.items():
        for b in targets:
            up[b].add(a)

    def reach(edges):
        seen, queue = {}, [(id_, 0)]
        while queue:
            at, depth = queue.pop(0)
            for n in edges.get(at, ()):
                if n not in seen:
                    seen[n] = depth + 1
                    queue.append((n, depth + 1))
        return seen

    def groups(found):
        kinds = defaultdict(list)
        for n, depth in found.items():
            kinds[nodes[n]["kind"]].append((depth, n))
        return [{"kind": k, "total": len(kinds[k]), "nodes": [{**nodes[n], "direct": d == 1} for d, n in sorted(kinds[k])[:shown]]} for k in ORDER if k in kinds]
    return {"focus": here, "from": groups(reach(up)), "to": groups(reach(down))}


# ---- one record per artifact ------------------------------------------------------------
