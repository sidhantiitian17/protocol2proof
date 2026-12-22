"""Project the complete draft inventory and its explicit activity traces for the home page."""
from collections import Counter, defaultdict
from urllib.parse import quote

from .draft_design import endpoint_links
from .draft_lineage_scoped import lineage_graph
from .draft_new_forms import PENDING, SDTM_PAIR


OUTPUTS = ("field", "check", "sdtm", "vendor", "dmp", "report")
KINDS = ("visit", "endpoint", "activity", "form", *OUTPUTS)
ALIASES = {"edit_check": "check", "sdtm_target": "sdtm", "dmp_item": "dmp", "vendor_test": "vendor"}
VENDOR_KEY = ("DTAID", "ConceptName", "Specimen", "VendorTestCode", "ReportedUnit", "Source Activity IDs")


def _mark_changes(nodes, changes):
    areas = {"Visits": "visit", "Endpoints": "endpoint", "Activities": "activity"}
    by_label = defaultdict(list)
    for node in nodes:
        by_label[node["kind"], node["label"]].append(node)
    unplaced = []
    for fact in changes:
        matches = by_label[areas.get(fact["area"]), fact["what"]]
        if len(matches) != 1 or fact["change"] not in ("changed", "modified", "added"):
            unplaced.append(fact)
        else:
            matches[0]["change"] = "added" if fact["change"] == "added" else "changed"
            matches[0].setdefault("changes", []).append(fact)
    return unplaced


def study_graph(study, version, view, *, since=None, changes=()):
    nodes, identities = [], defaultdict(list)
    groups = {kind: [] for kind in OUTPUTS}

    def rows(name):
        return view["tables"].get(name, ([], []))[1]

    def add(kind, parts, label, detail, *, state=None, ai=False):
        key = (kind, *(str(x or "") for x in parts))
        uid = ":".join(quote(x, safe="") for x in key)
        if identities[key]:
            uid += f"#{len(identities[key]) + 1}"
        identities[key].append(uid)
        nodes.append(dict(id=uid, kind=kind, label=label or "Unnamed " + kind, state=state, ai=ai,
                          detail={k: v for k, v in detail.items() if v not in (None, "")}, change=None))
        if kind in groups:
            groups[kind].append(uid)
        return nodes[-1]

    activities = [i for i in view["items"] if not i.get("kind")]
    for r in rows("Visits"):
        before, after = r.get("WindowBefore(days)"), r.get("WindowAfter(days)")
        window = r.get("Timing (protocol)")
        if before is not None and after is not None:
            window = f"{before} days before to {after} days after"
        add("visit", [r["USDM Encounter ID"]], r["Visit"], {"Day": r.get("TargetDay"), "Window": window})
    for r in rows("Endpoints"):
        add("endpoint", [r["Endpoint ID"]], r["Endpoint"], {"Level": r.get("Level"), "Timepoint": r.get("Timepoint"),
                                                          "Visits": r.get("Visits")})
    reasons = defaultdict(list)
    for i in activities:
        add("activity", [i["key"]], i["activity"], {}, state=i["state"])
        reason = {"BC": "Based on the fields the protocol needs", "NAME": "Form name appears in the activity",
                  "CITED": "The protocol names the form"}.get(i["tier"], "Based on the activity type")
        for link in view["lineage"]:
            if link["Activity ID"] == i["key"]:
                chosen = link["Rationale"] == "Chosen by the reviewer"
                reasons[link["FormOID"]].append("Chosen by the reviewer" if chosen else reason)
    for r in rows("Forms"):
        add("form", [r["FormOID"]], r["FormName"], {"Form": r["Classification"],
            "Why matched": ". ".join(dict.fromkeys(reasons[r["FormOID"]])), "Log form": r.get("IsLog")})
    for r in rows("Fields"):
        target = ".".join(str(r[k]) for k in ("SDTM Target Domain", "SDTM Target Variable") if r.get(k))
        add("field", [r["FormOID"], r.get("FieldOID")], r.get("Question Text") or r.get("Short Question Text"),
            {"Question": r.get("Question Text"), "Data type": r.get("Data Type"), "CDASH variable": r.get("CDASH Variable"),
             "SDTM target": target, "AI confidence": r.get("AI Confidence"), "AI reason": r.get("AI Reason")},
            ai=str(r.get("Variable Status")).startswith("AI-suggested"))
    cases = Counter(r["Check ID"] for r in rows("TestCases"))
    for r in rows("EditChecks"):
        rule = r.get("Condition / Logic (Plain English)")
        add("check", [r["Check ID"]], rule, {"Rule": rule, "Message to site": r.get("Query / Message Text"),
                                              "Test cases": cases[r["Check ID"]]})
    targets = {}
    for r in rows("SDTM_Variables"):
        targets[r["Domain"], r["Variable"]] = add("sdtm", [r["Domain"], r["Variable"]], r.get("Label / Description") or r["Variable"],
            {"Domain": r["Domain"], "Variable": r["Variable"], "Role": r.get("Role")})
    vendors = {r["DTAID"]: r["Vendor data"] for r in rows("DTA_Summary")}
    for r in rows("DTA_Concepts"):
        add("vendor", [r.get(k) for k in VENDOR_KEY], r.get("ConceptName"),
            {"Vendor": vendors.get(r["DTAID"]), "Specimen": r.get("Specimen"), "Unit": r.get("ReportedUnit")})
    for r in rows("DMP_Items"):
        add("dmp", [r["ItemID"]], r.get("Data Review Check") or r.get("Type"),
            {"Type": r.get("Type"), "Reviewer": r.get("Role"), "Frequency": r.get("Suggested frequency")})
    for r in rows("ReviewReports"):
        add("report", [r["ReportID"]], r.get("Report"), {"Purpose": r.get("Purpose"), "Frequency": r.get("Frequency")})

    def resolve(ref):
        kind, *parts = ref[2:]
        matches = identities[ALIASES.get(kind, kind), *(str(x or "") for x in parts)]
        return matches[0] if len(matches) == 1 else None

    edges, truncated = {}, False
    for item in activities:
        trace = lineage_graph(study, version, view, activity_id=item["key"])
        truncated |= trace["truncated"]
        for edge in trace["edges"]:
            kind = edge["kind"]
            if kind in ("occurrence", "test_case"):
                continue
            source, target = edge["source"], edge["target"]
            if kind == "visit":
                # The occurrence key starts with the activity that scheduled it.
                source = [study, version, "activity", source[3]]
            if kind in ("visit", "endpoint"):
                source, target = target, source
            a, b = resolve(source), resolve(target)
            if a and b:
                edges[a, b] = {"from": a, "to": b}

    # Scoped lineage only links exact library rows. Keep explicit draft targets visible too.
    for r in rows("Fields"):
        pair = tuple(str(r.get(k) or "").strip() for k in SDTM_PAIR)
        if not all(pair) or PENDING in pair:
            continue
        domain, variable = pair
        if pair not in targets:
            targets[pair] = add("sdtm", pair, f"{domain}.{variable}",
                                {"Domain": domain, "Variable": variable, "Status": "Suggested target, needs review"},
                                ai=str(r.get("Variable Status")).startswith("AI-suggested"))
        target = targets[pair]
        if r.get("Target Resolution") == PENDING:
            target["detail"]["Status"] = "Suggested target, needs review"
        a = resolve([study, version, "field", r["FormOID"], r.get("FieldOID")])
        b = resolve([study, version, "sdtm", *pair])
        if a and b:
            edges[a, b] = {"from": a, "to": b}

    if all(k in view["tables"] for k in ("Endpoints", "Forms", "DMP_Items", "ReviewReports")):
        for (name, item), found in endpoint_links(view["tables"]).items():
            b = resolve([study, version, "dmp" if name == "DMP_Items" else "report", item])
            for e in found:
                a = resolve([study, version, "endpoint", e])
                if a and b:
                    edges[a, b] = {"from": a, "to": b}

    # Whole-study plan rows can reference reports without belonging to an activity.
    for r in rows("DMP_Items"):
        if r.get("ReportID") and r.get("ItemID"):
            a = resolve([study, version, "dmp", r["ItemID"]])
            b = resolve([study, version, "report", r["ReportID"]])
            if a and b:
                edges[a, b] = {"from": a, "to": b}

    counts = Counter(n["kind"] for n in nodes)
    return dict(study=study, version=version, since=since, nodes=nodes, edges=list(edges.values()), groups=groups,
                totals={k: counts[k] for k in KINDS}, truncated=truncated,
                unplaced=_mark_changes(nodes, changes) if since is not None else [])
