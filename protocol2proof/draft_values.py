"""Values a person supplies: vendor names and codes, variables for new forms, limits, short texts and test cases.

A gap is a cell the protocol and library leave open. A supplied value fills that cell only. It is kept with
the name of whoever entered it, and is asked for again when the row it belongs to changes.
"""
from datetime import datetime, timezone
import json
import re
import sqlite3
from threading import Lock

from .draft_design import CASES
from .draft_new_forms import SDTM_PAIR, field_authority, field_value_authority, standard_cdash_name
from .recall_dev import canonical, digest

PENDING = "PENDING"
MAX_ENTRIES = 200
MAX_CASES = 12
VALUES = ("Group", "Row", "Field", "Value", "Entered by", "Entered (UTC)", "Protocol version", "Status")
VARIABLE = (r"[A-Z][A-Z0-9_]{0,7}", "up to 8 capital letters, digits or underscores, starting with a letter")
SLOT = re.compile(r"<(Vendor name|DTA version|date)>")
# table: (columns that name the row, columns a person may fill)
OPEN = {
    "Fields": (("FormOID", "FieldOID"), ("CDASH Variable", "SDTM Target Domain", "SDTM Target Variable")),
    "Forms": (("FormOID",), ("Primary SDTM Domain",)),
    "DTA_Concepts": (("DTAID", "ConceptName"), ("ConceptID", "VendorTestCode")),
    "DTA_Visit_Map": (("DTAID", "SponsorVisit"), ("ProviderVisitCode",)),
}
FORMAT = {"CDASH Variable": (r"[A-Z][A-Z0-9_]{0,15}", "up to 16 capital letters, digits or underscores"),
          "SDTM Target Variable": VARIABLE, "VendorTestCode": (r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}", "a code without spaces"),
          "SDTM Target Domain": (r"(?:SUPP)?[A-Z]{2}", "two capital letters, or SUPP and two capital letters"), "Primary SDTM Domain": (r"[A-Z]{2}", "two capital letters"),
          "date": (r"\d{4}-\d{2}-\d{2}", "a date as YYYY-MM-DD")}
# Trial summary parameters the protocol file does not hold.
SUMMARY = {"SSTDTC": ("Study Start Date", FORMAT["date"]), "SDTMVER": ("SDTM Version", (r"\d+\.\d+", "a version such as 2.0")),
           "SDTIGVER": ("SDTM IG Version", (r"\d+\.\d+", "a version such as 3.4"))}
# Position, review and other people's answers do not change what a value was entered for.
UNSTABLE = {"Review State", "VisitNumber", "VISITNUM", "TIVERS", "Notes", "Source Activity IDs", "Classification"}


class ValueRefused(ValueError):
    """The message is safe to show."""


def _group(table, row, names):
    if table.startswith("DTA_"):
        return f"Vendor transfer: {names['transfer'].get(row['DTAID'], row['DTAID'])}"
    if table in ("Fields", "Forms"):
        return f"New form: {names['form'].get(row['FormOID'], row['FormOID'])}"
    return {"DMP_Items": "Data management plan", "SDTM_TI": "SDTM trial design", "SDTM_TS": "SDTM trial design"}[table]


def gaps(tables, *, scope=()):
    """Every open cell, with a key that does not depend on row order."""
    out = []
    names = {"transfer": {r["DTAID"]: r["Vendor data"] for r in tables["DTA_Summary"][1]},
             "form": {r["FormOID"]: r["FormName"] for r in tables["Forms"][1]}}

    def add(table, ident, column, row, label, *, field=None, current=None, limit=200, rule=None, key=None):
        basis = [scope,table,ident,column,row]
        out.append({"key": key or "|".join([table, *map(str, ident), column]), "group": _group(table, row, names), "label": label,
                    "field": field or column, "current": current, "max": limit, "format": rule[1] if rule else "", "rule": rule and rule[0],
                    "basis": digest(canonical(basis)), "table": table, "ident": list(ident), "column": column})
    for table, (ident, columns) in OPEN.items():
        for row in tables[table][1]:
            for column in columns:
                if row.get(column) == PENDING:
                    label = row.get("Question Text") or row.get("ConceptName") or row.get("SponsorVisit") or row.get("FormName")
                    add(table, _key_of(table,row), column, row, label, rule=FORMAT.get(column))
    for table in ("DTA_Study", "DTA_Requirements"):
        seen = set()
        for row in tables[table][1]:
            for slot in SLOT.findall(str(row.get("Value") or "")):
                key = f"DTA|{row['DTAID']}|{slot}"
                if key not in seen and not any(g["key"] == key for g in out):
                    seen.add(key)
                    # One answer fills the slot everywhere in that transfer.
                    add(table, [row["DTAID"]], "Value", {"DTAID": row["DTAID"], "slot": slot}, "This transfer", field=slot[0].upper() + slot[1:],
                        rule=FORMAT.get(slot), key=key)
    for row in tables["DMP_Items"][1]:
        study = str(row["ItemID"]).startswith("STUDY-")
        for column in ("Role", "Suggested frequency") if study else ("Threshold/Range",):
            value = row.get(column)
            if (study and value == PENDING) or (not study and re.search(r"set per study", str(value or ""), re.I)):
                # Study items are numbered by position, so their wording names them.
                add("DMP_Items", [row["Data Review Check"] + "|" + str(row.get("Additional considerations")) if study else row["ItemID"]], column,
                    row, row["Data Review Check"], current=None if study else value)
    for row in tables["SDTM_TI"][1]:
        if len(str(row.get("IETEST") or "")) > 200:
            add("SDTM_TI", [row["IETESTCD"]], "IETEST", row, f"{row['IETESTCD']}: {row['IETEST']}", field="Short text (200 characters at most)")
    have = {r["TSPARMCD"] for r in tables["SDTM_TS"][1]}
    for code, (label, rule) in SUMMARY.items():
        if have and code not in have:
            add("SDTM_TS", [code], "TSVAL", {"TSPARMCD": code}, "Trial summary", field=label, rule=rule, key="TS|" + code)
    keys = [g["key"] for g in out]
    if len(keys) != len(set(keys)):
        raise ValueRefused("Ambiguous duplicate value rows; no value was applied.")
    return out


def _key_of(table, row):
    if table == "DMP_Items":
        return [row["Data Review Check"] + "|" + str(row.get("Additional considerations"))] if str(row["ItemID"]).startswith("STUDY-") else [row["ItemID"]]
    if table in ("DTA_Concepts", "DTA_Visit_Map"):
        return [*[row[k] for k in OPEN[table][0]],digest(canonical(row))]
    return [row["IETESTCD"]] if table == "SDTM_TI" else [row[k] for k in OPEN[table][0]]


def latest(history):
    out = {}
    for h in history:
        out[h["key"]] = h
    return {k: h for k, h in out.items() if h["value"] != ""}


def status(found, history):
    """Attach the supplied value to each gap. A value entered for a row that has since changed must be confirmed."""
    known = latest(history)
    for g in found:
        h = known.get(g["key"])
        g["value"] = h["value"] if h else ""
        g["entered"] = {k: h[k] for k in ("reviewer", "ts", "version")} if h else None
        g["state"] = "open" if not h else "filled" if h["basis"] == g["basis"] else "confirm"
    return found


def withhold_unverified_targets(tables, gaps, pair_counts):
    """Account for reviewed-but-unverifiable entries without labeling them in use."""
    new = {(r["FormOID"],r["FieldOID"]) for r in tables["Fields"][1] if r.get("Classification")=="New"}
    paired = {}
    for g in gaps:
        ident = tuple(g["ident"])
        if g["table"]!="Fields" or ident not in new or g["state"]!="filled":
            continue
        paired.setdefault(ident, {})[g["column"]] = g
    for pair in paired.values():
        key = tuple(pair.get(col, {}).get("value") for col in SDTM_PAIR)
        cdash = pair.pop("CDASH Variable", None)
        if cdash and not standard_cdash_name(cdash["value"], key, pair_counts):
            cdash["state"] = "withheld"
        if pair_counts.get(key,0)!=1:
            for gap in pair.values():
                gap["state"] = "withheld"


def apply(tables, found, *, reviewed_export=False, pair_counts=None):
    """Return tables with confirmed values in place. Inputs are left untouched."""
    out = {k: (c, list(rows)) for k, (c, rows) in tables.items()}
    slots, cells, summary = {}, {}, {}
    for g in found:
        if g["state"] == "filled":
            if g["key"].startswith("DTA|"):
                _, dta, slot = g["key"].split("|")
                slots[dta, slot] = g["value"]
            elif g["key"].startswith("TS|"):
                summary[g["key"][3:]] = g["value"]
            else:
                cells[g["table"], canonical(g["ident"]), g["column"]] = g["value"]
    for table in {t for t, _, _ in cells}:
        rows = out[table][1]
        columns = {c for t, _, c in cells if t == table}
        for n, row in enumerate(rows):
            new = {c: cells[table, canonical(_key_of(table, row)), c] for c in columns if (table, canonical(_key_of(table, row)), c) in cells}
            if new and table == "Fields" and row.get("Classification") == "New":
                new = field_value_authority(new, reviewed_export=reviewed_export, pair_counts=pair_counts or {})
            if new and table == "SDTM_TI":                  # SDTM holds 200 characters; the protocol's wording stays beside it
                who = next(g["entered"]["reviewer"] for g in found if g["table"] == table and g["ident"] == _key_of(table, row))
                new |= {"Full Text": row["IETEST"], "Short Text By": who + (", not reviewed" if who.startswith("AI core") else "")}
            if new:
                rows[n] = {**row, **new}
        if table == "SDTM_TI":
            out[table] = [*out[table][0], *(c for c in ("Full Text", "Short Text By") if c not in out[table][0])], rows
    if slots:
        fill = lambda text, dta: SLOT.sub(lambda m: slots.get((dta, m[1]), m[0]), text)
        for table in ("DTA_Study", "DTA_Requirements"):
            rows = out[table][1]
            for n, row in enumerate(rows):
                rows[n] = {k: fill(v, row["DTAID"]) if isinstance(v, str) else v for k, v in row.items()}
    if summary:
        first = out["SDTM_TS"][1][0]
        same = {k: first.get(k) for k in ("STUDYID", "DOMAIN", "Review State")}
        out["SDTM_TS"][1].extend({**same, "TSSEQ": 1, "TSPARMCD": c, "TSPARM": SUMMARY[c][0], "TSVAL": v} for c, v in summary.items())
    _refresh_cards(out, slots)
    return out


def _refresh_cards(tables, slots):
    """The plain summary must not keep asking for something that has been supplied."""
    rows = tables["DTA_Summary"][1]
    open_visits = {r["DTAID"] for r in tables["DTA_Visit_Map"][1] if r["ProviderVisitCode"] == PENDING}
    coded = {(r["DTAID"], str(r["ConceptName"])) for r in tables["DTA_Concepts"][1] if PENDING not in (r["VendorTestCode"], r["ConceptID"])}
    incomplete = {(r["DTAID"], str(r["ConceptName"])) for r in tables["DTA_Concepts"][1]
                  if any(not str(r.get(k) or "").strip() or r[k] == PENDING for k in ("VendorTestCode","ConceptID"))}
    coded -= incomplete
    for n, row in enumerate(rows):
        dta, notes = row["DTAID"], []
        for note in filter(None, str(row.get("Needs attention") or "").split(" | ")):
            if note.startswith("Still to agree with the vendor: "):
                left = [s for s in note.split(": ", 1)[1].split(", ") if (dta, s) not in slots]
                note = "Still to agree with the vendor: " + ", ".join(left) if left else ""
            elif note == "The vendor's own visit codes are needed" and dta not in open_visits:
                note = ""
            elif "no library test code" in note and (dta, note.split(": ", 1)[0]) in coded:
                note = ""
            if note:
                notes.append(note)
        rows[n] = {**row, "Needs attention": " | ".join(notes)}


def supplied_rows(found):
    return [dict(zip(VALUES, (g["group"], g["label"], g["field"], g["value"], g["entered"]["reviewer"], g["entered"]["ts"], g["entered"]["version"],
                              "In use" if g["state"] == "filled" else "Withheld: unverified target" if g["state"]=="withheld" else "Confirm for this version"))) for g in found if g["value"]]


# ---- test cases written by a person ------------------------------------------------------

def case_key(check):
    return "CASES|" + check


def written_cases(checks, history, *, scope=()):
    """Cases a person wrote, kept only while the check still says what it said."""
    known, out, done = latest(history), [], set()
    for c in checks:
        h = known.get(case_key(c["Check ID"]))
        if h and h["basis"] == check_basis(c,scope=scope):
            done.add(c["Check ID"])
            out += [dict(zip(CASES, (c["Check ID"], *case))) for case in json.loads(h["value"])]
    return out, done


def check_basis(check, *, scope=()):
    return digest(canonical([scope,check]))


# ---- fields for a new form the protocol does not describe ---------------------------------

TYPES = {"text": "text", "number": "float", "whole number": "integer", "date": "date", "yes/no": "codelist", "choice": "codelist"}


def form_key(oid):
    return "FORM|" + oid


def design_forms(tables, history, *, scope=()):
    """Fill new forms that have no protocol fields from a person's design. Returns tables and the forms concerned."""
    have = {r["FormOID"] for r in tables["Fields"][1]}
    empty = [r for r in tables["Forms"][1] if r["Classification"] == "New" and r["FormOID"] not in have]
    known, fields, lists = latest(history), list(tables["Fields"][1]), list(tables["Codelists"][1])
    forms = []
    for f in empty:
        oid, h = f["FormOID"], known.get(form_key(f["FormOID"]))
        basis = digest(canonical([scope,f]))
        if h and h["basis"] != basis: h = None
        design = json.loads(h["value"]) if h else []
        forms.append({"key": form_key(oid), "form": oid, "name": f["FormName"], "basis": basis, "fields": design,
                      "entered": {k: h[k] for k in ("reviewer", "ts", "version")} if h else None})
        for n, (question, kind, options) in enumerate(design, 1):
            field = f"{oid}{n:02}"
            for order, choice in enumerate(["Yes", "No"] if kind == "yes/no" else options, 1):
                lists.append({"CodelistID": field + "_CL", "CodedValue": choice.upper(), "Decode": choice, "Order": order})
            fields.append({"FormOID": oid, "FieldOID": field, "Question Text": question, "Short Question Text": question, "CDASH Variable": PENDING,
                "Data Type": TYPES[kind], "Codelist/Unit": field + "_CL" if TYPES[kind] == "codelist" else None,
                "LibraryLevel": "Study", **{k: f.get(k) for k in ("Classification", "Review State", "Source Activity IDs")},
                **field_authority("Locally authored field design; not a protocol property")})
    return {**tables, "Fields": (tables["Fields"][0], fields), "Codelists": (tables["Codelists"][0], lists)}, forms


def _fields(rows):
    if rows == []:
        return ""
    if not isinstance(rows, list) or len(rows) > 60 or not all(isinstance(r, list) and len(r) == 3 for r in rows):
        raise ValueRefused("Enter up to 60 fields, each with a question, a type and its choices.")
    out = []
    for question, kind, options in rows:
        question = _line(question, 200, "Question")
        if not question or not isinstance(kind,str) or kind not in TYPES or not isinstance(options, list) or len(options) > 50:
            raise ValueRefused("Each field needs a question and a type.")
        options = [_line(o, 200, "Choice") for o in options]
        if (len(options)<2 if kind=="choice" else bool(options)) or not all(options) or len({o.upper() for o in options}) != len(options):
            raise ValueRefused(f"{question[:80]}: a choice field needs at least two different choices; other types take none.")
        out.append([question, kind, options])
    return json.dumps(out, ensure_ascii=False)


# ---- storage and input ------------------------------------------------------------------

class ValueStore:
    """Append-only, like the decision log. The latest entry for a key is the one in use."""
    def __init__(self, path=":memory:"):
        self._lock = Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute("""CREATE TABLE IF NOT EXISTS draft_values (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL,
                study TEXT NOT NULL, version TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, basis TEXT NOT NULL, reviewer TEXT NOT NULL)""")
            for verb in ("UPDATE", "DELETE"):
                self._db.execute(f"CREATE TRIGGER IF NOT EXISTS values_no_{verb.lower()} BEFORE {verb} ON draft_values "
                                 "BEGIN SELECT RAISE(ABORT, 'supplied values are append-only'); END")

    def history(self, study, version):
        with self._lock:
            return [dict(r) for r in self._db.execute("SELECT * FROM draft_values WHERE study=? AND version=? ORDER BY id", (study,version))]

    def add(self, study, version, reviewer, entries, *, expected_revision):
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._db:
            self._db.execute("BEGIN IMMEDIATE")
            revision = self._db.execute("SELECT COALESCE(MAX(id),0) FROM draft_values WHERE study=? AND version=?", (study,version)).fetchone()[0]
            if type(expected_revision) is not int or expected_revision != revision:
                raise ValueRefused("The review changed. Reload before saving.")
            self._db.executemany("INSERT INTO draft_values (ts,study,version,key,value,basis,reviewer) VALUES (?,?,?,?,?,?,?)",
                                 [(ts, study, version, k, v, b, reviewer) for k, v, b in entries])


def _line(value, limit, what):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueRefused(f"{what}: enter one line of at most {limit} characters.")
    return value.strip()


def check_values(body, found, checks, forms=(), *, scope=()):
    """Validate the whole request before anything is stored."""
    if not isinstance(body, dict) or not isinstance(body.get("values"), list) or not 0 < len(body["values"]) <= MAX_ENTRIES:
        raise ValueRefused(f"Enter between 1 and {MAX_ENTRIES} values.")
    reviewer = _line(body.get("reviewer", ""), 160, "Name")
    if not reviewer:
        raise ValueRefused("Enter the reviewer name.")
    by_key, by_check = {g["key"]: g for g in found}, {case_key(c["Check ID"]): c for c in checks}
    by_form, out, seen = {f["key"]: f for f in forms}, [], set()
    if len(by_key)!=len(found) or len(by_check)!=len(checks) or len(by_form)!=len(forms):
        raise ValueRefused("Duplicate open obligations require separate review.")
    for entry in body["values"]:
        key = entry.get("key") if isinstance(entry, dict) else None
        if not isinstance(key, str) or key in seen or not (key in by_key or key in by_check or key in by_form):
            raise ValueRefused("A value does not belong to an open item in this version. Reload and try again.")
        seen.add(key)
        if key in by_check:
            basis = check_basis(by_check[key],scope=scope)
            value = _cases(entry.get("cases"), expected_results(by_check[key]))
        elif key in by_form:
            basis, value = by_form[key]["basis"], _fields(entry.get("fields"))
        else:
            g = by_key[key]
            basis = g["basis"]
            value = _line(entry.get("value", ""), g["max"], g["field"])
            if value and g["rule"] and not re.fullmatch(g["rule"], value):
                raise ValueRefused(f"{g['field']} for {g['label'][:80]}: use {g['format']}.")
            if value and g["rule"] == FORMAT["date"][0]:
                try: datetime.strptime(value,"%Y-%m-%d")
                except ValueError as exc: raise ValueRefused("Enter a valid calendar date.") from exc
            if value == PENDING or SLOT.search(value):
                raise ValueRefused(f"{g['field']}: enter the real value, or leave it blank.")
        if entry.get("basis") != basis:
            raise ValueRefused("The protocol or library changed since this page was opened. Reload and try again.")
        out.append((key, value, basis))
    return reviewer, out


def expected_results(check):
    """What a case may expect. An empty list means a calculated value, typed in."""
    kind = check.get("Check Category / Type")
    return [] if kind == "Derivation" else ["Shown", "Hidden"] if kind == "Dynamic" else ["Query", "No query", "Not evaluated"]


def _cases(rows, allowed):
    if rows == []:
        return ""
    if not isinstance(rows, list) or len(rows) > MAX_CASES or not all(isinstance(r, list) and len(r) == 3 for r in rows):
        raise ValueRefused(f"Enter up to {MAX_CASES} cases, each with a name, an input and an expected result.")
    out = []
    for name, given, expected in rows:
        name, given, expected = _line(name, 80, "Case name"), _line(given, 200, "Input"), _line(expected, 200, "Expected result")
        if not name or not given or not expected or (allowed and expected not in allowed):
            raise ValueRefused("Each case needs a name, an input and an expected result.")
        out.append([name, given, expected])
    if not set(allowed[:2]) <= {r[2] for r in out}:
        raise ValueRefused(f"Include at least one case for each outcome: {allowed[0]} and {allowed[1]}.")
    return json.dumps(out, ensure_ascii=False)
