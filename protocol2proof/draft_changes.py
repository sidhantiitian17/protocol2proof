"""What differs between two protocol versions, and which outputs and teams that touches.

Facts are paired by source identity, never by similar text or row position.
"""
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from html import unescape
import re

from . import draft_design
from .recall_dev import canonical

AREAS = ("Visits", "Activities", "Eligibility", "Endpoints", "Objectives", "Study design", "Conditions", "Protocol text")
# Columns that follow from position, IDs or review, and so do not show that a row's meaning changed.
IGNORED = {"Review State", "Source Activity IDs", "Selected Because", "USDM Encounter ID", "FolderOID", "VISITNUM", "VisitNumber",
           "TIVERS", "Endpoint ID", "Activity IDs", "Notes", "TSSEQ"}
ROW_KEYS = {"Forms": ("FormOID",), "Fields": ("FormOID", "FieldOID"), "Visits": ("Visit",), "Form_by_Visit": ("FormOID",),
            "Endpoints": ("Endpoint",), "SDTM_TV": ("VISIT",), "SDTM_TI": ("IETESTCD",), "SDTM_TS": ("TSPARMCD",),
            "DTA_Summary": ("DTAID",), "DTA_Concepts": ("DTAID", "ConceptName"), "DTA_Visit_Map": ("DTAID", "SponsorVisit"),
            "DTA_Study": ("DTAID", "Attribute"), "DMP_Items": ("ItemID",)}


# ---- protocol facts ---------------------------------------------------------------------

def _decode(value):
    return ((value or {}).get("standardCode") or value or {}).get("decode")


def refs(value):
    return sorted(set(value if isinstance(value, list) else (v.strip() for v in str(value or "").split(";") if v.strip())))


def facts(version, design, ext, plan):
    """Each fact as (area, id, label, {aspect: text, or a list of visits})."""
    out, label = [], {v["USDM Encounter ID"]: v["Visit"] for v in plan}
    add = lambda area, id_, name, **aspects: out.append((area, id_, name, {k.replace("_", " "): "" if v is None else v if isinstance(v, list) else str(v) for k, v in aspects.items()}))
    for v in plan:
        add("Visits", v["USDM Encounter ID"], v["Visit"], day=v["TargetDay"], days_allowed_before=v["WindowBefore(days)"],
            days_allowed_after=v["WindowAfter(days)"], timing=v["Timing (protocol)"])
    seen = defaultdict(set)
    for tl in design["scheduleTimelines"]:
        for inst in tl.get("instances", []):
            for a in inst.get("activityIds", []) if inst.get("encounterId") else ():
                seen[a].add(inst["encounterId"])
    for a in design["activities"]:
        add("Activities", a["id"], a["name"], visits=[v["Visit"] for v in plan if v["USDM Encounter ID"] in seen[a["id"]]],
            data_source=ext(a).get("dataSource"), description=a.get("description"))
    text = {c["id"]: c.get("text") for c in version.get("eligibilityCriterionItems", [])}
    for c in design.get("eligibilityCriteria", []):
        add("Eligibility", c["id"], c.get("name") or c.get("identifier") or c["id"], text=text.get(c.get("criterionItemId")))
    for o in design.get("objectives", []):
        add("Objectives", o["id"], o.get("text") or o["id"], level=_decode(o.get("level")))
        for e in o.get("endpoints", []):
            seen_at = [x.strip() for x in str(ext(e).get("assessedAtEncounterIds") or "").split(";") if x.strip()]
            add("Endpoints", e["id"], e.get("text") or e["id"], level=_decode(e.get("level")), timepoint=ext(e).get("analysisTimepoint"),
                visits=sorted(seen_at), objective=o["id"], measured_by=refs(ext(e).get("measuredByActivityIds") or e.get("measuredByActivityIds")))
    pop = design.get("population") or {}
    age = pop.get("plannedAge") or {}
    years = lambda q: f"{q['value']} {_decode(q.get('unit')) or ''}".strip() if q else None
    for name, value in (("Planned participants", (pop.get("plannedEnrollmentNumber") or {}).get("value")),
                        ("Minimum age", years(age.get("minValue"))), ("Maximum age", years(age.get("maxValue"))),
                        ("Sex", ", ".join(sorted(str(_decode(s)) for s in pop.get("plannedSex") or []))),
                        ("Phase", _decode(design.get("studyPhase"))), ("Blinding", _decode(design.get("blindingSchema"))),
                        ("Design model", _decode(design.get("model")))):
        if value not in (None, ""):
            add("Study design", name, name, value=value)
    for a in design.get("arms", []):
        add("Study design", a["id"], f"Arm: {a['name']}", description=a.get("description"))
    for c in version.get("conditions", []):
        add("Conditions", c["id"], c.get("text") or c["id"], applies_to=refs(c.get("appliesToIds")))
    for n in version.get("narrativeContentItems", []):
        add("Protocol text", n["id"], n["name"], text=" ".join(unescape(re.sub(r"<[^>]+>", " ", n.get("text") or "")).split()))
    return out


def excerpt(before, after, words=6, limit=60):
    """The stretch of two texts that differs, with a few words either side."""
    a, b = before.split(), after.split()
    spans = [o for o in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not spans:
        return before, after

    def cut(tokens, start, end):
        start, stop = max(0, start - words), min(len(tokens), end + words)
        shown = min(stop, start + limit)
        return ("… " if start else "") + " ".join(tokens[start:shown]) + (" …" if shown < len(tokens) else "")
    return cut(a, spans[0][1], spans[-1][2]), cut(b, spans[0][3], spans[-1][4])


def compare(old, new, *, include_unchanged=False):
    """Match only unique source IDs within their own fact type."""
    out = []
    for area in AREAS:
        left, right = [f for f in old if f[0] == area], [f for f in new if f[0] == area]
        pairs = []
        for rows in (left, right):
            ids = [row[1] for row in rows]
            if not all(isinstance(k, str) and k.strip() for k in ids) or len(set(ids)) != len(ids):
                raise ValueError("Unresolved or duplicate protocol identity: " + area)
        for at in (1,):
            index = defaultdict(list)
            for f in left:
                index[f[at]].append(f)
            for f in list(right):
                if index[f[at]]:
                    match = index[f[at]].pop(0)
                    pairs.append((match, f))
                    left.remove(match)
                    right.remove(f)
        for a, b in pairs:
            start=len(out)
            aspects = [("wording", a[2], b[2])] if a[2] != b[2] else []
            aspects += [(k, a[3].get(k, ""), b[3].get(k, "")) for k in sorted(a[3].keys() | b[3].keys()) if a[3].get(k, "") != b[3].get(k, "")]
            for aspect, x, y in aspects:
                if isinstance(x, list) or isinstance(y, list):                          # say which visits left and which joined
                    x, y = (", ".join(v for v in p if v not in q) for p, q in ((x, y), (y, x)))
                    if not x and not y:
                        continue                                 # the same visits in another order
                else:
                    x, y = excerpt(x, y)
                out.append({"area": area, "what": b[2], "change": "modified" if include_unchanged else "changed", "aspect": aspect, "before": x, "after": y})
            if include_unchanged and len(out)==start:
                out.append({"area":area, "what":b[2], "change":"unchanged", "aspect":"", "before":"", "after":""})
        for change, rows in (("added", right), ("removed", left)):
            for f in rows:
                note = "; ".join(f"{k}: {', '.join(v) if isinstance(v, list) else excerpt('', v)[1]}" for k, v in f[3].items() if v)
                out.append({"area": area, "what": f[2], "change": change, "aspect": "", "before": note if change == "removed" else "",
                            "after": note if change == "added" else ""})
    return out


# ---- outputs ----------------------------------------------------------------------------

def _rows(name, tables):
    """Rows with positional columns removed, so inserting one visit does not mark every later row."""
    visits = tables["Visits"][1]
    folders = {r["FolderOID"]: r["USDM Encounter ID"] for r in visits}
    if not all(folders) or not all(folders.values()) or len(folders) != len(visits) or len(set(folders.values())) != len(visits):
        raise ValueError("Unresolved or duplicate visit identity")
    for r in tables[name][1]:
        row = {k: v for k, v in r.items() if k not in IGNORED and v is not None and k not in folders}
        if name == "Form_by_Visit":
            row["visits"] = sorted((v, r[k]) for k, v in folders.items() if r.get(k))
        for k in ("Check ID", "ItemID"):
            if str(row.get(k, "")).startswith("STUDY-"):
                del row[k]
        yield row


def output_changes(old, new, teams):
    out = []
    for name in new:
        a, b = (Counter(map(canonical, _rows(name, t))) for t in (old, new))
        kept = a & b
        gone, came, keys = [_restore(name, t, c - kept) for t, c in ((old, a), (new, b))] + [ROW_KEYS.get(name)]
        changed = 0
        if keys:
            ident = lambda r: tuple(r.get(k) for k in keys)
            original, revised = (Counter(map(ident, _rows(name,t))) for t in (old,new))
            changed = sum(1 for k in set(map(ident,gone)) & set(map(ident,came))
                          if all(x not in (None, "") for x in k) and original[k] == revised[k] == 1)
        if gone or came:
            out.append({"output": name, "team": teams.get(name, ""), "added": len(came) - changed, "removed": len(gone) - changed, "changed": changed})
    return out


def look_again(tables, edit, teams):
    """Review items and reports that keep their wording but depend on an endpoint the change touches."""
    kind, id_ = edit.get("kind"), edit.get("id")
    visit = next((r["Visit"] for r in tables["Visits"][1] if r["USDM Encounter ID"] == id_), None) if kind == "visit" else None
    touched = {id_} if kind == "endpoint" else {r["Endpoint ID"] for r in tables["Endpoints"][1] if visit and visit in str(r["Visits"]).split(", ")}
    text = {("DMP_Items", r["ItemID"]): r.get("Data Review Check") for r in tables["DMP_Items"][1]}
    text |= {("ReviewReports", r["ReportID"]): r.get("Report") for r in tables["ReviewReports"][1]}
    return [{"output": name, "team": teams.get(name, ""), "id": item, "text": str(text[name, item] or "")[:200], "endpoints": sorted(touched & set(found))}
            for (name, item), found in draft_design.endpoint_links(tables).items() if touched & set(found) and not item.startswith("STUDY-")]


def _restore(name, tables, wanted):
    wanted, out = Counter(wanted), []
    for row in _rows(name, tables):
        key = canonical(row)
        if wanted[key]:
            wanted[key] -= 1
            out.append(row)
    return out


def review_again(old_items, new_items):
    """Items whose own inputs differ, whether or not anyone approved them yet."""
    before = {i["key"]: i for i in old_items}
    out = []
    for i in new_items:
        was = before.get(i["key"])
        changed = ["new"] if was is None else [k for k, v in i["parts"].items()
                   if k not in {"protocol_version", "protocol_source"} and was["parts"].get(k) != v]
        if "study_output" in changed and len(changed)>1:
            changed.remove("study_output")  # give the more informative changed component(s)
        if changed:
            out.append({"key": i["key"], "activity": i["activity"], "changed": changed})
    return out


# ---- dependants -------------------------------------------------------------------------

def subjects(items, plan):
    """Things a person can ask about: endpoints, visits and activities."""
    ends = [e for i in items for e in i.get("endpoints", ())]
    return [{"kind": "endpoint", "id": e["Endpoint ID"], "label": f"{e['Endpoint ID']}: {e['Endpoint']}"} for e in ends] + \
        [{"kind": "visit", "id": v["USDM Encounter ID"], "label": v["Visit"]} for v in plan] + \
        [{"kind": "activity", "id": i["key"], "label": i["activity"]} for i in items if not i.get("kind")]


def dependants(kind, id_, items, tables, lineage, teams, library_rows):
    """Output rows that follow from one endpoint, visit or activity in the current draft."""
    ends = {e["Endpoint ID"]: e for i in items for e in i.get("endpoints", ())}
    plan = {r["USDM Encounter ID"]: r for r in tables["Visits"][1]}
    has = lambda column, wanted: lambda r: bool(set(str(r.get(column) or "").split(", ")) & wanted)
    found = {}
    if kind == "visit":
        visit = plan[id_]                                        # KeyError -> 404
        name, folder = visit["Visit"], visit["FolderOID"]
        checks = {r["Check ID"] for r in tables["EditChecks"][1] if r.get("Source Activity IDs") == id_}
        rules = {"Visits": lambda r: r["USDM Encounter ID"] == id_, "Form_by_Visit": lambda r: bool(r.get(folder)),
                 "EditChecks": lambda r: r["Check ID"] in checks, "TestCases": lambda r: r["Check ID"] in checks,
                 "SDTM_TV": lambda r: r["VISIT"] == name, "DTA_Visit_Map": lambda r: r["SponsorVisit"] == name,
                 "Endpoints": lambda r: name in ends[r["Endpoint ID"]]["visits"]}
    else:
        if kind == "endpoint":
            acts = set(ends[id_]["activities"])
        elif kind == "activity" and any(i["key"] == id_ and not i.get("kind") for i in items):
            acts = {id_}
        else:
            raise KeyError(id_)
        forms = {r["FormOID"] for r in lineage if r["Activity ID"] in acts}
        on_form = lambda r: r.get("FormOID") in forms
        rules = {"Forms": on_form, "Fields": on_form, "Form_by_Visit": on_form,
                 "Endpoints": (lambda r: r["Endpoint ID"] == id_) if kind == "endpoint" else has("Activity IDs", acts),
                 "DTA_Concepts": has("Source Activity IDs", acts)}
        found = library_rows(forms)
        ids = {r["Check ID"] for r in found.get("EditChecks", ())}
        rules["TestCases"] = lambda r: r["Check ID"] in ids
        critical = {f"measures {e}" for e in ([id_] if kind == "endpoint" else [k for k, v in ends.items() if set(v["activities"]) & acts])}
        named = {i for (t, i), e in draft_design.endpoint_links(tables).items() if t == "DMP_Items" and kind == "endpoint" and id_ in e}
        first = [r for r in tables["DMP_Items"][1] if r.get("Selected Because") in critical or r["ItemID"] in named]
        found["DMP_Items"] = first + [r for r in found.get("DMP_Items", []) if r not in first]
    for output, rule in rules.items():
        found[output] = [r for r in tables[output][1] if rule(r)]
    return [{"output": n, "team": teams.get(n, ""), "rows": len(found[n]), "examples": [_label(r) for r in found[n][:3]]} for n in tables if found.get(n)]


def _label(row):
    for k in ("FormName", "Question Text", "Endpoint", "Condition / Logic (Plain English)", "Case", "Data Review Check", "Report", "ConceptName",
              "Label / Description", "Visit", "VISIT", "SponsorVisit", "Template", "Description"):
        if row.get(k):
            return str(row[k])[:120]
    return ""
