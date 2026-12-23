"""The study package: one workbook for each deliverable, in the layout its library uses, with short readable IDs.

This layer only presents a draft. It decides no mapping and fills no value; anything undecided stays in Open items.
"""
from io import BytesIO
from collections import defaultdict
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .draft_design import endpoint_links
from .export import _write_line

PENDING = "PENDING"
OBJECTIVES = (("primary", "3.1"), ("secondary", "3.2"), ("exploratory", "3.3"))      # ICH M11 sections
LONG = re.compile(r"N[A-Z][0-9A-F]{64}")
SMALL = {"and", "or", "of", "the", "for", "to", "in", "at", "with", "by", "a", "an", "on"}
WHY = ("Classification", "Match Score", "Rationale", "Review State")
TRIAL = ("SDTM_TA", "SDTM_TE", "SDTM_TV", "SDTM_TI", "SDTM_TS")
# sheet in the delivered workbook, table in the draft, identifying columns
KEYS = {"Forms": ("FormOID",), "Fields": ("FormOID", "FieldOID"), "EditChecks": ("Check ID",), "DMP_Items": ("ItemID",),
        "ReviewReports": ("ReportID",), "SDTM_Variables": ("Domain", "Variable", "Where Condition"), "DTA_Concepts": ("DTAID", "ConceptName")}
ARTIFACT = {"Forms": "eCRF form", "Fields": "eCRF field", "EditChecks": "Edit check", "DMP_Items": "DMP item", "ReviewReports": "Review report",
            "SDTM_Variables": "SDTM variable", "DTA_Concepts": "Vendor test"}


# ---- readable identifiers ----

def folder(label, used):
    """A visit code read from the visit's own label: SCR, C1D1, WK36Q12, EOT."""
    text = re.sub(r"^\s*visits?\s+[\d.x]+\s*[–-]\s*", "", str(label), flags=re.I)
    rules = ((r"\bscreening\b", lambda m: "SCR"), (r"\bearly termination\b", lambda m: "ET"), (r"\bunscheduled\b", lambda m: "UNS"),
             (r"\bend[- ]of[- ]treatment\b", lambda m: "EOT"), (r"\bend[- ]of[- ]study\b", lambda m: "EOS"),
             (r"\bsafety follow-?up\b", lambda m: "SFU"), (r"\blong-term follow-?up\b", lambda m: "LTFU"),
             (r"\bsurvival follow-?up\b", lambda m: "SURV"),
             (r"\bcycle (\d+)(?: to cycle \d+)? day (\d+)", lambda m: f"C{m[1]}D{m[2]}"), (r"\bweeks? (\d+)", lambda m: f"WK{m[1]}"),
             (r"\bmonths? (\d+)", lambda m: f"M{m[1]}"), (r"\b(\d+) months of age\b", lambda m: f"AGE{m[1]}M"),
             (r"\bday (-?\d+)", lambda m: "D" + m[1].replace("-", "M")))
    found = [(m.start(), make(m)) for pattern, make in rules if (m := re.search(pattern, text, re.I))]
    code = min(found)[1] if found else "".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", text))[:6].upper() or "V"
    if (m := re.search(r"\bevery (\d+) (week|month)s\b", text, re.I)) and re.match(r"C\d|WK|M\d", code):
        unit = m[2][0].upper()
        code += f"Q{m[1]}" + ("" if (unit, code[0]) in (("W", "W"), ("M", "M")) else unit)
    if re.search(r"\bpost-dose\b", text, re.I) and code.startswith("D"):
        code += "PD"
    return _unique(code, used)


def _unique(code, used):
    out, n = code, 2
    while out in used:
        out, n = f"{code}_{n}", n + 1
    used.add(out)
    return out


def form_code(name, used):
    """DTSQ for a named questionnaire, initials for a long name, shortened words for a short one."""
    marked = re.search(r"\(([A-Z][A-Za-z0-9-]*[A-Z0-9][A-Za-z0-9-]*)\)", name)
    words = [w for w in re.findall(r"[A-Za-z0-9]+", re.sub(r"\(.*?\)", " ", name)) if w.lower() not in SMALL]
    scale = re.match(r"([A-Z]{3,}(?:-[A-Z0-9]+)?) scores?$", name)          # "KCCQ-12 scores" is known as KCCQ12
    if marked or scale:
        code = re.sub(r"[^A-Z0-9]", "", (scale or marked)[1].upper())
    elif len(words) > 2:
        code = "".join(w[0] for w in words)
    else:
        code = "".join(w[:8 // max(1, len(words))] for w in words)
    code = re.sub(r"^[^A-Z]+", "", code.upper())[:8] or "FORM"
    out, n = code, 2
    while out in used:
        out, n = f"{code[:7]}{n}", n + 1
    used.add(out)
    return out


def short_ids(tables, taken=()):
    """Every long generated identifier in the draft and the short one that replaces it."""
    used, names = set(taken), {}
    for r in tables["Forms"][1]:
        if not LONG.fullmatch(str(r["FormOID"])):
            used.add(r["FormOID"])
    for r in tables["Forms"][1]:
        if LONG.fullmatch(str(r["FormOID"])):
            names[r["FormOID"]] = form_code(r["FormName"], used)
    count, lists = {}, {str(r["CodelistID"]) for r in tables["Codelists"][1]}
    for r in tables["Fields"][1]:
        if LONG.fullmatch(str(r["FieldOID"])):
            form = names.get(r["FormOID"], r["FormOID"])
            count[form] = count.get(form, 0) + 1
            names[r["FieldOID"]] = f"{form}{count[form]:02}"
        listed = str(r.get("Codelist/Unit") or "")
        if listed in lists and LONG.fullmatch(listed) and listed not in names:
            names[listed] = f"{names.get(r['FieldOID'], r['FieldOID'])}CL"
    return names


def renamed(value, names):
    return LONG.sub(lambda m: names.get(m[0], m[0]), value) if isinstance(value, str) else value


# ---- tables ----

def _domains(text):
    return set(re.findall(r"\b[A-Z]{2}\b", str(text or "")))


def prepare(tables, lineage, library):
    """Enrich rows using internal IDs; human-readable aliases are presentation, never identity."""
    names = short_ids(tables, {r["FormOID"] for r in library["forms"][1]})
    out = {k: (list(c), [dict(r) for r in rows]) for k, (c, rows) in tables.items()}
    links = {}
    for r in lineage:
        links.setdefault(r["FormOID"], []).append(r)
    forms = {r["FormOID"]: r for r in out["Forms"][1]}
    candidates = {r["FormOID"]: f"{r['Library candidate']}: {r['Why']}" for r in out.get("New_Forms", ((), ()))[1]}

    def why(form):
        found = [r for r in links.get(form, []) if r.get("Match Score") is not None]
        best = max(found, key=lambda r: r["Match Score"], default=None)
        return (best["Match Score"], best["Rationale"]) if best else (None, "Added by a study rule or a reviewer")

    for r in forms.values():
        score, text = why(r["FormOID"])
        fresh = r["Classification"] == "New"
        r["Match Score"], r["Rationale"] = (None, "No library form covers this protocol activity") if fresh else (score, text)
        r["Library Candidate"] = candidates.get(r["FormOID"], "Review") if fresh else ""
        r["_reason"] = f"Part of form {r['FormName']}"
    for name in ("Fields", "EditChecks"):
        for r in out[name][1]:
            form = forms.get(r.get("FormOID") or r.get("CRF Form OID"))
            fresh = r.get("Classification") == "New"
            r["Match Score"] = None if fresh or not form else form["Match Score"]
            r["Rationale"] = ("Written from the protocol" if fresh else form["_reason"] if form else "Applies to the whole study")
            r.setdefault("Review State", form["Review State"] if form else "Suggested")
            r["Classification"] = r.get("Classification") or "Reused"
    by_domain = {}
    for r in forms.values():
        by_domain.setdefault(r.get("Primary SDTM Domain"), []).append(r)
    for name, column in (("DMP_Items", "PrimaryDomain"), ("ReviewReports", "Data source"), ("SDTM_Datasets", "Dataset"), ("SDTM_Variables", "Domain")):
        for r in out[name][1]:
            used = [f for d in sorted(_domains(r.get(column))) for f in by_domain.get(d, [])]
            fresh = r.get("LibraryLevel") == "Study"
            r["Classification"] = "New" if fresh else "Reused"
            r["Match Score"] = None if fresh else max((f["Match Score"] for f in used if f["Match Score"] is not None), default=None)
            r["Rationale"] = r.get("Selected Because") or (f"Uses data from {', '.join(f['FormName'] for f in used[:4])}" if used else "Study-wide library item")
            r.setdefault("Review State", "Suggested")
            r["_activities"] = sorted({x["Activity ID"] for f in used for x in links.get(f["FormOID"], [])})
    measures = {r["Endpoint ID"]: _ids(r["Activity IDs"]) for r in out["Endpoints"][1]}
    linked = endpoint_links(out)
    for name, key in (("DMP_Items", "ItemID"), ("ReviewReports", "ReportID")):
        for r in out[name][1]:
            r["_endpoints"] = linked.get((name, r[key]), [])
            r["Endpoint IDs"] = ", ".join(r["_endpoints"])
            if r["_endpoints"] and r["Classification"] == "New":           # written for that endpoint, so only its activities
                r["_activities"] = sorted({a for e in r["_endpoints"] for a in measures.get(e, ())})
    _new_targets(out, library)
    for r in out["DTA_Concepts"][1]:
        r["Match Score"] = {"Reused": 1.0}.get(r["Classification"])
    cases = {}
    for r in out["TestCases"][1]:
        cases.setdefault(r["Check ID"], []).append(f"{r['Case']}: {r['Input']} → {r['Expected Result']}")
    for r in out["EditChecks"][1]:
        form = forms.get(r.get("CRF Form OID"))
        r["Source"] = r.get("Source Activity IDs") or (form or {}).get("Source Activity IDs")
        r["Test cases"] = "\n".join(cases.get(r["Check ID"], []))
    return out, lineage, names


def _ids(text):
    return [x.strip() for x in str(text or "").split(",") if x.strip()]


def _new_targets(out, library):
    """SDTM metadata for the variables and codelists that only new fields use."""
    columns, rows = out["SDTM_Variables"]
    have = {(r["Domain"], r["Variable"]) for r in rows}
    known = {}
    for r in library["variables"][1]:
        known.setdefault((r["Domain"], r["Variable"]), r)
    datasets = {r["Dataset"] for r in out["SDTM_Datasets"][1]}
    for f in out["Fields"][1]:
        pair = f.get("SDTM Target Domain"), f.get("SDTM Target Variable")
        if f["Classification"] != "New" or not all(pair) or PENDING in pair or pair in have:
            continue
        have.add(pair)
        rows.append({**{"Domain": pair[0], "Variable": pair[1], "Label / Description": f["Short Question Text"], "Type": f["Data Type"]},
                     **known.get(pair, {}), "Classification": "Reused" if pair in known else "New", "Review State": f["Review State"],
                     "Rationale": f"Target of the new field {f['FieldOID']}", "_activities": str(f.get("Source Activity IDs") or "").split(", ")})
        if pair[0] not in datasets:
            datasets.add(pair[0])
            found = next((r for r in library["datasets"][1] if r["Dataset"] == pair[0]), None)
            out["SDTM_Datasets"][1].append({**(found or {"Dataset": pair[0], "Description": PENDING}), "Classification": "Reused" if found else "New",
                                            "Rationale": f"Holds the new field {f['FieldOID']}", "Review State": f["Review State"]})
    fresh = {f["Codelist/Unit"]: f["Short Question Text"] for f in out["Fields"][1] if f["Classification"] == "New" and f.get("Codelist/Unit")}
    listed = {r["CodelistID"] for r in out["SDTM_Codelists"][1]}
    for r in out["Codelists"][1]:
        if not r.get("CodelistName"):
            r["CodelistName"] = fresh.get(r["CodelistID"])
        if r["CodelistID"] in fresh and f"CL.{r['CodelistID']}" not in listed:
            out["SDTM_Codelists"][1].append({"CodelistID": f"CL.{r['CodelistID']}", "Name": r["CodelistName"], "Data Type": "text",
                "Term (Submission Value)": r.get("CodedValue"), "Decoded Value": r.get("Decode"), "Order": r.get("Order")})


def collation(out):
    """The Collation List exactly as the sample lists lay it out, with conditions on their own sheet."""
    used, codes, visits = {"LOGS"}, {}, []
    for r in out["Visits"][1]:
        codes[r["FolderOID"]] = folder(r["Visit"], used)
        row = {**r, "FolderOID": codes[r["FolderOID"]]}
        if row["FolderOID"] == "ET":                                       # the sample lists' word for a visit with no planned day
            row["Type"] = "Unscheduled"
        elif row["Type"] == "Scheduled" and re.search(r"\bweeks \d+, \d+", str(r["Visit"]), re.I):
            row["Type"] = "Repeating"
        known = [row[c] is not None for c in ("WindowBefore(days)", "WindowAfter(days)")]
        row["Window Source"] = ("Stated in the protocol" if all(known) else "Partly stated in the protocol" if any(known) else
                                "No fixed day" if row["TargetDay"] is None else "Not stated in the protocol")      # unknown stays blank, never 0
        visits.append(row)
    encounter = {r["USDM Encounter ID"]: r["FolderOID"] for r in visits}
    visits.append({"FolderOID": "LOGS", "Visit": "Log forms (all visits)", "Type": "Log", "Timing (protocol)": "Entered any time during the trial"})
    columns = ["FormOID", "FormName", *codes.values(), "LOGS", "Source Activity IDs"]
    matrix = [{"FormOID": r["FormOID"], "FormName": r["FormName"], "Source Activity IDs": r["Source Activity IDs"],
               **{new: r[old] for old, new in [*codes.items(), ("LOGS", "LOGS")] if r.get(old) and r[old] != PENDING}} for r in out["Form_by_Visit"][1]]
    names = {r["FormOID"]: r["FormName"] for r in out["Forms"][1]}
    conditions, occurrences = {}, []
    for r in out["Occurrences"][1]:
        visit = encounter.get(r["Encounter ID"])
        occurrences.append({**r, "FormName": names.get(r["FormOID"]), "FolderOID": visit})
        texts = [c.get("text") or c.get("name") or c.get("id") or "" for c in json.loads(r["Conditions"] or "[]")]
        if r["Applicability"].startswith("Conditional") and not any(texts):
            texts = [f"Scope in the protocol file: {r['Source scope']}"]              # conditional without a written condition
        for text in filter(None, texts):
            conditions.setdefault((r["FormOID"], r["Activity ID"], text), []).append(visit)
    rows = [{"FormOID": f, "FormName": names.get(f), "Activity ID": a, "Condition": text, "Visits": ", ".join(dict.fromkeys(v for v in found if v))}
            for (f, a, text), found in conditions.items()]
    undecided = [r["FormName"] for r in out["Form_by_Visit"][1] if r.get("LOGS") == PENDING]
    return visits, columns, matrix, rows, undecided, occurrences


def _source(row):
    return frozenset(_ids(row.get("Source Activity IDs") or row.get("Source")))


_UNCERTAIN = object()


def _match_versions(previous, current, identity):
    """Match each current row once. An unresolved many-to-many relation is never guessed."""
    left, right = defaultdict(list), defaultdict(list)
    for rows, bins in ((previous, left), (current, right)):
        for row in rows:
            bins[identity(row)].append(row)
    paired = {}
    for key, group in right.items():
        prior = left[key]
        if len(group) == len(prior) == 1:
            paired[id(group[0])] = prior[0]
            continue
        lsrc, rsrc = defaultdict(list), defaultdict(list)
        for rows, bins in ((prior, lsrc), (group, rsrc)):
            for row in rows:
                bins[_source(row)].append(row)
        matched = set()
        for src, rows in rsrc.items():
            if len(rows) == len(lsrc[src]) == 1:
                paired[id(rows[0])] = lsrc[src][0]
                matched.add(id(lsrc[src][0]))
        remaining_old = [r for r in prior if id(r) not in matched]
        remaining_new = [r for r in group if id(r) not in paired]
        for row in remaining_new:
            # A unique remainder can represent a moved source; identical duplicates cannot.
            paired[id(row)] = (None if not remaining_old else remaining_old[0]
                               if len(remaining_old) == len(remaining_new) == 1 else _UNCERTAIN)
    return paired


def trace(out, activities, before=None, rules=None):
    """One lineage row for each component: where it came from, which library, and what changed since the last version.

    rules: both versions drafted by the rules alone. Changes are read from these, so AI wording never looks like an amendment."""
    rows = []
    ends = {r["Endpoint ID"]: r for r in out["Endpoints"][1]}
    section = {e: next((n for word, n in OBJECTIVES if word in str(r["Level"]).lower()), "3") for e, r in ends.items()}
    base, current = rules if rules and before is not None else (before, out)
    previous_ends = {r["Endpoint ID"]: r for r in base["Endpoints"][1]} if base is not None else {}
    current_ends = {r["Endpoint ID"]: r for r in current["Endpoints"][1]}
    moved = {e for e in current_ends.keys() | previous_ends.keys()
             if any(previous_ends.get(e, {}).get(c) != current_ends.get(e, {}).get(c)
                    for c in ("Endpoint", "Timepoint", "Visits", "Activity IDs"))}
    for name, keys in KEYS.items():
        def numbered(r):
            return name == "EditChecks" and str(r.get("Check ID", "")).startswith("STUDY-")
        def ident(r):
            if numbered(r):
                return ("study-content", *(str(r.get(c)) for c in current[name][0]
                         if c not in (*keys, "Source", "Source Activity IDs", *WHY)))
            return ("id", *(r.get(k) for k in keys))
        previous = _match_versions(base[name][1], current[name][1], ident) if base is not None else {}
        plain = (_match_versions(current[name][1], out[name][1], ident) if current is not out else None)
        for r in out[name][1]:
            acts = r.get("_activities") or _ids(r.get("Source Activity IDs") or r.get("Source"))
            named = r.get("_endpoints") or []
            found = [*named, *acts]
            served = named if "_endpoints" in r else [e for e, x in ends.items() if set(_ids(x["Activity IDs"])) & set(acts)]
            key = tuple(r.get(k) for k in keys)
            now = r if plain is None else plain[id(r)]
            was = previous.get(id(now))
            comparable = now is not None and now is not _UNCERTAIN and was is not _UNCERTAIN
            same = comparable and was is not None and _source(was) == _source(now) and all(
                was.get(c) == now.get(c) for c in current[name][0]
                if c not in ("Source", "Source Activity IDs", *(keys if numbered(r) else ()), *WHY))
            if same:
                # Derived lineage is available on prepared packages; raw callers may omit it.
                same = all(set(was[c]) == set(now[c]) for c in ("_activities", "_endpoints") if c in was and c in now)
            affected = [e for e in (now.get("_endpoints", ()) if comparable else ()) if e in moved]
            level = r.get("LibraryLevel") or r.get("Library Level")
            rows.append({"Artifact": ARTIFACT[name], "Artifact ID": ".".join(str(k) for k in key if k and k != PENDING),
                "Protocol source": ", ".join(found) or "Study-wide", "Section": ", ".join(sorted({section.get(a) or activities.get(a) or ("Schedule of Activities" if a.startswith("ENC") else "Eligibility criteria" if a[:3] in ("IN-", "EX-") else "")
                                      for a in found} - {""}, key=lambda s: [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"[.]", s)])),
                "Endpoints": ", ".join(served), "Affected if": f"{', '.join(named)} changes" if named else "",
                "Library origin": "Created for this study" if r["Classification"] == "New" else " ".join(str(x) for x in ("Library:", r.get("FormOID") or r.get("CRF Form OID") or key[0], r.get("Version"), f"({level})" if level else "") if x),
                "Classification": r["Classification"],
                "Change status": "First version" if base is None else "Not compared" if not comparable else "Added" if was is None else "Changed" if not same else f"Affected: {', '.join(affected)} changed" if affected else "Unchanged",
                "Review State": r.get("Review State")})
    return rows


# ---- workbooks ----

def _book(title, about, sheets):
    book = Workbook()
    book.remove(book.active)
    sheet = book.create_sheet("README")
    for n, line in enumerate((title, *about), 1):
        _write_line(sheet, n, (line,))
        sheet.cell(n, 1).alignment = Alignment(wrap_text=True, vertical="top")
    sheet.cell(1, 1).font = Font(name="Calibri", size=14, bold=True)
    sheet.column_dimensions["A"].width = 110
    for name, columns, rows in sheets:
        sheet = book.create_sheet(name)
        _write_line(sheet, 1, columns)
        for n, row in enumerate(rows, 2):
            _write_line(sheet, n, (row.get(k) for k in columns))
        for n, column in enumerate(columns, 1):
            cell = sheet.cell(1, n)
            cell.font, cell.fill = Font(name="Calibri", bold=True, color="FFFFFF"), PatternFill("solid", fgColor="101418")
            longest = max((len(line) for r in rows[:300] for line in str(r.get(column) or "").split("\n")), default=0)
            width = min(60, max(len(column) + 3, longest + 2))
            sheet.column_dimensions[get_column_letter(n)].width = width
            for r in range(2, len(rows) + 2):
                sheet.cell(r, n).alignment = Alignment(wrap_text=longest > 58, vertical="top", horizontal="center" if longest == 1 else None)
        sheet.freeze_panes = "C2" if name == "Form_by_Visit" else "B2"
        if rows:
            sheet.auto_filter.ref = sheet.dimensions
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _with(columns, *more):
    drop = {"Applicability", "Selected Because"}
    return [*(c for c in columns if c not in drop and c not in more), *more]


def package(study, version, tables, lineage, open_items, library, *, activities, before=None, rules=None, history=(), quality=(), note=None, reviewed=False):
    """The whole study package as a zip of workbooks."""
    out, links, names = prepare(tables, lineage, library)
    old = prepare(*before, library)[0] if before else None
    plain = [prepare(*r, library)[0] for r in rules] if before and rules else None
    # Compare canonical rows first. Aliases can move even when the component did not.
    def display(rows):
        return [{k: renamed(v, names) for k, v in row.items()} for row in rows]
    artifact_rows = display(trace(out, activities, old, plain))
    out = {k: (cols, display(rows)) for k, (cols, rows) in out.items()}
    links = display(links)
    visits, columns, matrix, conditions, undecided, occurrences = collation(out)
    state = note or ("Reviewed mappings only." if reviewed else "Draft. Rows marked Suggested have not been approved by a reviewer.")
    head = [f"{study} | Protocol version {version}", state, "PENDING marks a value a person must supply; see the Open Items workbook.",
            "Independent expert review has not been done. Not for clinical or regulatory use."]
    t = lambda name: out[name]
    kinds = {r["DTAID"] for r in t("DTA_Study")[1]}
    types = library.get("dta_types", ([], []))
    items = [{**{k: renamed(v, names) for k, v in o.items()}} for o in open_items]
    items += [{"Item": "Form_by_Visit", "Activity": name, "Issue": "Decide whether this new form is a log form", "Blocks reviewed export": "No"} for name in undecided]
    seen = set()
    items = [o for o in items if not (key := tuple(map(str, o.values()))) in seen and not seen.add(key)]
    sheet = lambda title, name, *more: (title, _with(t(name)[0], *more), t(name)[1])
    extra = lambda title, name: [sheet(title, name)] if t(name)[1] else []        # only when the study has new forms
    out.update({k: out.get(k, ([], [])) for k in ("New_Form_Proposals", "New_SDTM_Metadata")})
    books = {
        "Collation_List": ("Collation List: Form-by-Visit Matrix", ["X = form expected at that visit. CONDITIONAL = expected only when the condition holds. MIXED = expected for one activity and conditional for another. LOGS = log form that can be entered at any time.",
            "A blank window means the protocol states none; Window Source says why. It never means 0 days.",
            "Conditions lists the forms that apply only to some participants. Occurrences lists every scheduled use with its exact timeline, instance and encounter ID from the protocol file."],
            [("Visits", [*t("Visits")[0], "Window Source"], visits), ("Form_by_Visit", columns, matrix),
             ("Conditions", ["FormOID", "FormName", "Activity ID", "Condition", "Visits"], conditions),
             ("Occurrences", ["FormOID", "FormName", "Activity ID", "FolderOID", "Timeline ID", "Instance ID", "Encounter ID", "Applicability", "Conditions", "Source scope", "Review State"], occurrences)]),
        "eCRF_Specification": ("eCRF Specification", ["Match Score is the score of the library form match, from 0 to 1. New components have none."],
            [sheet("Forms", "Forms", *WHY, "Library Candidate"), sheet("Fields", "Fields", *WHY), sheet("Codelists", "Codelists")]),
        "CDASH_Metadata": ("CDASH Metadata", [], [("Form_Templates", ["Form", "FieldOID", "CDASH Variable", "Question Text", "Field Name", "Data Type",
            "Codelist", "SDTM Target", "Core", "LibraryLevel", *WHY], _cdash(out)), *extra("New_Form_Proposals", "New_Form_Proposals")]),
        "Edit_Check_Specification": ("Edit Check Specification", ["Each test case reads: case: input → expected result."],
            [sheet("EditChecks", "EditChecks", "Source", "Test cases", *WHY), sheet("TestCases", "TestCases")]),
        "Data_Management_Plan": ("Data Management Plan", [], [sheet("DMP_Items", "DMP_Items", "Endpoint IDs", *WHY), sheet("Endpoints", "Endpoints")]),
        "Report_List": ("Data Review Report List", [], [sheet("ReviewReports", "ReviewReports", "Endpoint IDs", *WHY)]),
        "Data_Transfer_Agreement": ("Data Transfer Agreement", ["Start with Reader_View. The numbered sheets hold the detail."],
            [sheet("Reader_View", "DTA_Summary"), sheet("1_Study_Selection", "DTA_Study"),
             ("2_DTA_Data_Type", types[0], [r for r in types[1] if r["DTAID"] in kinds]),
             sheet("3_Biomedical_Concepts", "DTA_Concepts", *WHY), sheet("5_Visit_Timepoint_Map", "DTA_Visit_Map"),
             sheet("6_Transfer_Requirements", "DTA_Requirements"), sheet("6a_Transfer_Variables", "DTA_Variables"),
             sheet("6b_Reconciliation", "DTA_Reconciliation"), sheet("6c_Unit_Conversions", "DTA_Conversions")]),
        "SDTM_Metadata": ("SDTM Metadata", [], [sheet("Datasets", "SDTM_Datasets", *WHY), sheet("Variables", "SDTM_Variables", *WHY),
            sheet("Codelists", "SDTM_Codelists"), *extra("New_Variables", "New_SDTM_Metadata"), *(sheet(n[5:], n) for n in TRIAL)]),
        "Lineage": ("Lineage", ["Artifacts inventories current components, not removed rows. Endpoints lists the endpoints its activities measure. Affected if names an endpoint the item depends on. Change status compares both protocol versions as the rules alone draft them, so AI wording is not shown as a change; Not compared means the deterministic match was absent or ambiguous. Form_Matches explains each activity-to-form match. ID_Map gives the internal ID behind each short ID of a new component."],
            [("Artifacts", ["Artifact", "Artifact ID", "Protocol source", "Section", "Endpoints", "Affected if", "Library origin", "Classification", "Change status", "Review State"],
              artifact_rows),
             ("Form_Matches", ["FormOID", "Activity ID", "Activity", "Classification", "Match Score", "Rationale", "Evidence", "Protocol Source", "Review State",
              "Reviewer", "Reason"], links), ("ID_Map", ["Short ID", "Internal ID"], [{"Short ID": v, "Internal ID": k} for k, v in names.items()])]),
        "Open_Items": ("Open Items", ["Everything that still needs a person."],
            [("Open_Items", ["Item", "Activity", "Issue", "Blocks reviewed export"], items),
             ("Automatic_Checks", list(quality[0]) if quality else ["Rule"], list(quality)),
             ("Decisions", ["ts", "key", "action", "forms", "new_name", "modification", "reviewer", "reason"], list(history))]),
    }
    buffer = BytesIO()
    prefix = ("HYPOTHETICAL_" if note else "") + re.sub(r"[^A-Za-z0-9_.-]", "-", f"{study}_V{version}")
    with ZipFile(buffer, "w", ZIP_DEFLATED) as z:
        for name, (title, about, sheets) in books.items():
            z.writestr(ZipInfo(f"{prefix}_{name}.xlsx", (2026, 1, 1, 0, 0, 0)), _book(f"{study} – {title}", [*head, *about], sheets), ZIP_DEFLATED)
    return buffer.getvalue()


def _cdash(out):
    names = {r["FormOID"]: r["FormName"] for r in out["Forms"][1]}
    for r in out["Fields"][1]:
        target = [r.get("SDTM Target Domain"), r.get("SDTM Target Variable")]
        extra = {"Form": names.get(r["FormOID"], r["FormOID"]), "Field Name": r.get("Short Question Text"), "Codelist": r.get("Codelist/Unit"),
                     "SDTM Target": ".".join(target) if all(target) and PENDING not in target else PENDING}
        r["_cdash"] = {**r, **extra}
    return [r.pop("_cdash") for r in out["Fields"][1]]
