"""One ZIP with a workbook for each deliverable, in the layout of the matching library or sample file.

The workbooks hold the same rows as the full draft. Two things are changed for people who read them: a visit folder
gets a readable name such as WK8, and a new form gets a short provisional code. Each README lists both.
"""
from io import BytesIO
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from openpyxl import Workbook

from .draft_proposals import short_code
from .export import _add_sheet

PENDING = "PENDING"
PROVISIONAL = re.compile(r"\bN[FI][0-9A-F]{64}")
COLLATION = ("FolderOID", "Visit", "TargetDay", "WindowBefore(days)", "WindowAfter(days)", "Type", "USDM Encounter ID", "Timing (protocol)")
FILES = {  # file: {sheet: output}, named as in the library
    "eCRF_Specification": {"Forms": "Forms", "Fields": "Fields", "Codelists": "Codelists", "New_Forms": "New_Forms"},
    "Edit_Check_Specification": {"EditChecks": "EditChecks", "TestCases": "TestCases"},
    "Data_Management_Plan": {"DMP_Items": "DMP_Items", "Endpoints": "Endpoints"},
    "Report_List": {"ReviewReports": "ReviewReports"},
    "Data_Transfer_Agreement": {"Reviewer_View": "DTA_Summary", "1_Study_Selection": "DTA_Study", "3_Biomedical_Concepts": "DTA_Concepts",
                                "5_Visit_Timepoint_Map": "DTA_Visit_Map", "6_Transfer_Requirements": "DTA_Requirements", "6a_Transfer_Variables": "DTA_Variables",
                                "6b_Reconciliation": "DTA_Reconciliation", "6c_Unit_Conversions": "DTA_Conversions"},
    "CDASH_Metadata": {"Form_Templates": "Form_Templates", "New_Form_Proposals": "New_Form_Proposals"},
    "SDTM_Metadata": {"Datasets": "SDTM_Datasets", "Variables": "SDTM_Variables", "Codelists": "SDTM_Codelists", "New_Variables": "New_SDTM_Metadata",
                      **{d: f"SDTM_{d}" for d in ("TA", "TE", "TV", "TI", "TS")}},
}


def folder_codes(visits):
    """Short visit folder names read from the visit label. A label that gives none, or repeats one, keeps its number."""
    found = []
    for v in visits:
        label = re.sub(r"^Visits? [\w.]+\s*[–-]\s*", "", str(v["Visit"]))
        cycle = re.match(r"Cycle (\d+) Day (\d+)\b", label, re.I)
        when = re.match(r"(Week|Month|Day|Year)\s+(-?\d+)\b", label, re.I)
        age = re.match(r"(\d+) months? of age", label, re.I)
        name = next((code for pattern, code in ((r"\bearly termination\b", "ET"), (r"\bunscheduled\b", "UNS")) if re.search(pattern, label, re.I)), None)
        if name is None and cycle:
            name = f"C{cycle[1]}D{cycle[2]}"
        elif name is None and when:
            after = "PD" if re.match(r"\s+post-dose\b", label[when.end():], re.I) else ""
            name = {"week": "WK", "month": "M", "day": "D", "year": "Y"}[when[1].lower()] + when[2].replace("-", "N") + after
        elif name is None and age:
            name = f"M{age[1]}"
        elif name is None:
            name = next((code for pattern, code in ((r"^screening\b", "SCR"), (r"^baseline\b", "BL"), (r"end of treatment", "EOT"), (r"\bclose-?out|end of (?:study|trial)", "EOS"),
                         (r"^long-term follow", "LTFU"), (r"^safety follow", "SFU"), (r"follow-?up", "FU")) if re.search(pattern, label, re.I)), None)
        found.append(name)
    return {v["FolderOID"]: n if n and found.count(n) == 1 else v["FolderOID"] for v, n in zip(visits, found)}


def codes(tables):
    """Readable provisional codes for new forms and their fields, the same in every file."""
    out, taken = {}, {r["FormOID"] for r in tables["Forms"][1] if r.get("Classification") != "New"}
    for f in tables["Forms"][1]:
        if f.get("Classification") == "New":
            code = short_code(f["FormName"], taken)
            taken.add(code)
            out[f["FormOID"]] = code
            for n, r in enumerate((r for r in tables["Fields"][1] if r["FormOID"] == f["FormOID"]), 1):
                out[r["FieldOID"]] = f"{code}{n:02}"
    return out


def _named(rows, names):
    swap = lambda v: PROVISIONAL.sub(lambda m: names.get(m[0], m[0]), v) if isinstance(v, str) else v
    return [{k: swap(v) for k, v in r.items()} for r in rows]


def with_proposals(tables):
    """New fields shown with their proposed variables, each marked as a proposal. For the draft files only."""
    given = {(r["FormOID"], r["FieldOID"]): r for r in tables["New_Form_Proposals"][1]}
    columns, rows = tables["Fields"]
    out = []
    for r in rows:
        p = given.get((r["FormOID"], r["FieldOID"]))
        if p:
            r = dict(r)
            open_ = [k for k in ("CDASH Variable", "SDTM Target Domain", "SDTM Target Variable") if r.get(k) == PENDING]
            for k, source in zip(("CDASH Variable", "SDTM Target Domain", "SDTM Target Variable"), ("Proposed CDASH Variable", "Proposed SDTM Domain", "Proposed SDTM Variable")):
                if k in open_:
                    r[k] = p[source]
            if open_:
                r["Variable Status"] = p["Status"]
        out.append(r)
    return {**tables, "Fields": (columns, out)}


def collation(tables, names):
    """The layout of the supplied sample Collation Lists: README, Visits and Form_by_Visit."""
    folders = folder_codes(tables["Visits"][1])
    visits = []
    for v in tables["Visits"][1]:
        row = {**v, "FolderOID": folders[v["FolderOID"]]}
        if v["Type"] == "Scheduled" and v["TargetDay"] is not None:
            # A fixed day with no tolerance in the protocol has a window of zero days.
            row = {**row, **{k: 0 for k in ("WindowBefore(days)", "WindowAfter(days)") if v[k] is None}}
        visits.append(row)
    visits.append({"FolderOID": "LOGS", "Visit": "Log forms (all visits)", "Type": "Log", "Timing (protocol)": "Entered any time during the trial"})
    grid = [{("LOGS" if k == "LOGS" else folders.get(k, k)): v for k, v in r.items()} for r in _named(tables["Form_by_Visit"][1], names)]
    head = ("FormOID", "FormName", *folders.values(), "LOGS", "Source Activity IDs", "Classification", "Review State")
    return {"Visits": (COLLATION, visits), "Form_by_Visit": (head, grid)}


def _workbook(title, facts, sheets):
    book = Workbook()
    book.remove(book.active)
    _add_sheet(book, "README", ("Item", "Value"), [{"Item": k, "Value": v} for k, v in {"Title": title, **facts}.items()])
    for name, (columns, rows) in sheets.items():
        _add_sheet(book, name, columns, rows)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def build(study, version, view, lineage, *, reviewed, source):
    tables = view["tables"]
    names = codes(tables)
    shown = tables if reviewed else with_proposals(tables)
    limits = ("Local rehearsal. Only items approved here, by a self-declared name. " if reviewed else "Draft. It includes suggestions that no one has approved. ") + \
        "Independent expert review has not been done. Not for clinical or regulatory use."
    facts = {"Study": study, "Protocol version": version, "Status": limits, "Source": source,
             "New form codes": "; ".join(f"{names[r['FormOID']]} = {r['FormName']}" for r in tables["Forms"][1] if r["FormOID"] in names) or "None",
             "PENDING": "A person must supply this value."}
    folders = folder_codes(tables["Visits"][1])
    files = {"Collation_List": _workbook(f"{study} – Collation List: Form-by-Visit Matrix", {**facts, "Purpose": "Visit structure, visit windows and the forms expected at each visit",
        "Sheets": "Visits: one row for each visit folder. Form_by_Visit: X = expected at that visit; CONDITIONAL or MIXED = expected only under a protocol condition; LOGS = entered at any time"},
        collation(tables, names))}
    for name, sheets in FILES.items():
        files[name] = _workbook(f"{study} – {name.replace('_', ' ')}", facts, {sheet: (shown[key][0], _named(shown[key][1], names)) for sheet, key in sheets.items()})
    files["Lineage_and_Open_Items"] = _workbook(f"{study} – Lineage and open items", facts, {
        "Lineage": (lineage[0], _named(lineage[1], names)),
        "Open_Items": (("Item", "Activity", "Issue", "Blocks reviewed export"), _named(view["open"], names)),
        "Automatic_Checks": (tuple(view["quality"][0]), view["quality"]) if view["quality"] else (("Rule",), []),
        "Codes": (("Short code", "Full provisional ID"), [{"Short code": v, "Full provisional ID": k} for k, v in names.items()] +
                  [{"Short code": v, "Full provisional ID": k} for k, v in folders.items() if v != k])})
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for name, raw in files.items():
            info = ZipInfo(f"{study}_{name}.xlsx", (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, raw)
    return out.getvalue()
