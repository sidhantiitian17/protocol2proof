"""How protocol elements lead to outputs, as a map to walk in both directions and as one record per artifact."""
from collections import defaultdict
import re

from .draft_changes import ROW_KEYS, _rows
from .recall_dev import canonical

RECORDS = ("Artifact", "Artifact ID", "Name", "Protocol Source", "Protocol Section", "Library Origin", "Classification", "Change Status")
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

ARTIFACTS = {  # output: (artifact name, ID columns, label column, node kind)
    "Forms": ("eCRF form", ("FormOID",), "FormName", "Form"), "Fields": ("eCRF field", ("FormOID", "FieldOID"), "Question Text", "Field"),
    "Visits": ("Visit", ("FolderOID",), "Visit", None), "EditChecks": ("Edit check", ("Check ID",), "Condition / Logic (Plain English)", "Edit check"),
    "DMP_Items": ("DMP item", ("ItemID",), "Data Review Check", "Review item"), "ReviewReports": ("Review report", ("ReportID",), "Report", "Report"),
    "DTA_Concepts": ("Vendor test", ("DTAID", "ConceptName"), "ConceptName", "Vendor test"), "SDTM_Datasets": ("SDTM dataset", ("Dataset",), "Description", "SDTM dataset"),
    "SDTM_Variables": ("SDTM variable", ("Domain", "Variable"), "Label / Description", "SDTM variable"),
    "SDTM_TV": ("Trial design visit", ("VISITNUM",), "VISIT", "Trial design"), "SDTM_TI": ("Trial design criterion", ("IETESTCD",), "IETEST", None)}


def _statuses(name, tables, before):
    """Unchanged, added or modified against the version before, when one is open."""
    if before is None:
        return ["No earlier version open"] * len(tables[name][1])
    key = lambda r: tuple(r.get(k) for k in ROW_KEYS.get(name, ()))
    old = list(_rows(name, before))
    same, keys = {canonical(r) for r in old}, {key(r) for r in old} if name in ROW_KEYS else set()
    return ["Unchanged" if canonical(r) in same else "Modified" if key(r) in keys else "Added" for r in _rows(name, tables)]


def records(view, activities, sections, before=None):
    nodes, down = build(view, activities, sections)
    up = defaultdict(set)
    for a, targets in down.items():
        for b in targets:
            up[b].add(a)

    def sources(start):
        """Nearest protocol elements: stop at the first one on each path."""
        found, seen, queue = set(), set(), [start]
        while queue:
            for n in up.get(queue.pop(), ()):
                if n not in seen:
                    seen.add(n)
                    if nodes[n]["kind"] in SOURCES:
                        found.add(nodes[n]["code"])
                    else:
                        queue.append(n)
        return sorted(found)
    out = []
    for name, (artifact, ids, label, kind) in ARTIFACTS.items():
        for r, status in zip(view["tables"][name][1], _statuses(name, view["tables"], before), strict=True):
            code = ".".join(str(r.get(i)) for i in ids)
            node = f"{kind}:{'TV.' + code if kind == 'Trial design' else code}"
            origin = [r["USDM Encounter ID"]] if name == "Visits" else [re.sub(r"^(IN|EX)(\d+)$", r"\1-\2", code)] if name == "SDTM_TI" else sources(node) if node in nodes else []
            level = r.get("LibraryLevel") or r.get("Library Level")
            new = r.get("Classification") == "New" or level == "Study"
            out.append(dict(zip(RECORDS, (artifact, code, str(r.get(label) or "")[:200], ", ".join(origin) or "Applies to the whole study",
                ", ".join(sorted({sections[a] for a in origin if sections.get(a)})), "New for this study" if new else
                " ".join(filter(None, (code if name in ("Forms", "EditChecks", "DMP_Items", "ReviewReports") else str(r.get("FormOID") or ""), str(level or ""), "library", str(r.get("Version") or "")))) if level or name.startswith("SDTM_D") or name == "SDTM_Variables" else "Protocol",
                r.get("Classification") or ("New" if new else ""), status))))
    return out
