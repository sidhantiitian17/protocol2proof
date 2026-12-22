"""An Excel worksheet for the people who hold the missing answers: vendor, data standards expert, test designer.

Download it, fill in the marked cells away from the tool, and load it back. Loading shows what would be
saved and what would not, and why. Values then go through the same checks and the same separate review
as values typed on screen. The worksheet never proposes a value: where the library has a field with the
same or nearly the same question, that field is quoted for the expert to look at.
"""
from datetime import date, datetime
from io import BytesIO
import re
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from . import draft_values
from .blind_worksheet import _check_zip
from .draft_new_forms import SDTM_PAIR

SCHEMA = "protocol2proof.values-worksheet/1"
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 20_000
VARIABLES = "CDASH Variable", *SDTM_PAIR
SHEETS = {
    "Variables": ("Form", "Question", "Data type", "Domain named in the protocol", "Library fields to compare", *VARIABLES),
    "Vendor and study values": ("Group", "Item", "What to enter", "Format", "Library text", "Value"),
    "New form fields": ("Form", "Question", "Type", "Choices (separate with ;)"),
    "Test cases": ("Check ID", "Check", "Query text", "Allowed results", "Case name", "Input", "Expected result"),
}
FILL = {"Variables": 3, "Vendor and study values": 1, "New form fields": 3, "Test cases": 3}
KEYS = {"Variables": ("Key 1", "Basis 1", "Key 2", "Basis 2", "Key 3", "Basis 3")}
BLANK_FIELDS, BLANK_CASES = 12, 3
PERSON = ("Filled in by", "Role or organisation")
STOP = frozenset("a an and any are at be by did do does for from has have if in is it of on or other please specify the this to was were what when which with".split())


class WorksheetRefused(ValueError):
    """The message is safe to show."""


def _words(text):
    return frozenset(w for w in re.findall(r"[a-z0-9]+", str(text or "").casefold()) if w not in STOP)


def comparable(question, domain, fields, limit=3):
    """Library fields with the same words, or nearly so, in the domain the protocol names. Evidence only."""
    want, found = _words(question), []
    for f in fields:
        pair = tuple(f.get(k) for k in SDTM_PAIR)
        if not want or not all(pair) or (domain and pair[0] != domain):
            continue
        score = max((len(want & w) / len(want | w) for w in (_words(f.get("Question Text")), _words(f.get("Short Question Text"))) if w), default=0)
        if score >= 0.6:
            found.append((-score, ".".join(map(str, pair)), f"{f['FormOID']}.{f['FieldOID']}", f.get("Question Text")))
    out = {}
    for score, target, field, text in sorted(found, key=lambda r: tuple(map(str, r))):
        out.setdefault(target, f'{target} in {field} ("{str(text)[:80]}", {"same" if score == -1 else "similar"} wording)')
    return "; ".join(list(out.values())[:limit])


def _sheet(book, name, rows):
    """Filled cells are the only unlocked ones. Row keys sit in hidden columns at the end."""
    columns, fill = SHEETS[name], FILL[name]
    keys = KEYS.get(name, ("Key", "Basis"))
    sheet = book.create_sheet(name)
    first = len(columns) - fill + 1
    for n, row in enumerate([(*columns, *keys), *rows], 1):
        for c, value in enumerate(row, 1):
            cell = sheet.cell(n, c, value)
            if isinstance(value, str):
                cell.data_type = "s"                 # text such as "=A1" stays text
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if n == 1:
                cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="173D49")
            elif first <= c <= len(columns):
                cell.fill, cell.protection, cell.number_format = PatternFill("solid", fgColor="FFF6D6"), Protection(locked=False), "@"
    for c in range(1, len(columns) + 1):
        sheet.column_dimensions[get_column_letter(c)].width = 34 if columns[c - 1] in ("Question", "Item", "Check", "Library fields to compare", "Query text", "Input") else 22
    for c in range(len(columns) + 1, len(columns) + len(keys) + 1):
        sheet.column_dimensions[get_column_letter(c)].hidden = True
    sheet.freeze_panes = "A2"
    sheet.protection.sheet = True                    # no password: this prevents slips, it is not security
    return sheet


def build(v, study, version, library_fields):
    """A worksheet of every open value in this exact version, with what is already filled in."""
    book = Workbook()
    readme = book.active
    readme.title = "README"
    facts = [("Study", study), ("Protocol version", version), ("Schema", SCHEMA), *((p, "") for p in PERSON),
             ("How to use", "Fill in the yellow cells only. Leave a cell blank if you do not know the answer. Do not add, move or delete rows."),
             ("Variables", "For a data standards expert. The library fields quoted are for comparison; none of them is a decision."),
             ("After you finish", "Load the file back in Study Studio. It shows what will be saved. A second step, the value review, is needed before anything enters a reviewed file."),
             ("Names", "The name you enter is recorded as given. It is not checked and is not an electronic signature.")]
    for n, (k, value) in enumerate(facts, 1):
        for c, text in enumerate((k, value), 1):
            cell = readme.cell(n, c, text)
            cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        readme.cell(n, 1).font = Font(bold=True)
        if k in PERSON:
            readme.cell(n, 2).fill, readme.cell(n, 2).protection = PatternFill("solid", fgColor="FFF6D6"), Protection(locked=False)
    readme.column_dimensions["A"].width, readme.column_dimensions["B"].width = 24, 90
    readme.protection.sheet = True

    fields = {(r["FormOID"], r["FieldOID"]): r for r in v["tables"]["Fields"][1]}
    by_field, plain = {}, []
    for g in v["gaps"]:
        if g["table"] == "Fields" and g["column"] in VARIABLES:
            by_field.setdefault(tuple(g["ident"]), {})[g["column"]] = g
        else:
            plain.append(g)
    rows = []
    for ident, found in by_field.items():
        field = fields[ident]
        domain = field_domain(field)
        some = next(iter(found.values()))
        rows.append((some["group"].partition(": ")[2] or some["group"], some["label"], field.get("Data Type"), domain, comparable(some["label"], domain, library_fields),
                     *(found[c]["value"] if c in found else field.get(c) for c in VARIABLES),
                     *(x for c in VARIABLES for x in ((found[c]["key"], found[c]["basis"]) if c in found else ("", "")))))
    _sheet(book, "Variables", rows)
    _sheet(book, "Vendor and study values", [(g["group"], g["label"], g["field"], g["format"], g["current"], g["value"], g["key"], g["basis"]) for g in plain])
    rows = []
    for f in v["designs"]:
        lines = [(q, kind, "; ".join(options)) for q, kind, options in f["fields"]]
        rows += [(f["name"], *line, f["key"], f["basis"]) for line in [*lines, *[("", "", "")] * max(3, BLANK_FIELDS - len(lines))]]
    sheet = _sheet(book, "New form fields", rows)
    if rows:
        kinds = DataValidation(type="list", formula1='"' + ",".join(draft_values.TYPES) + '"', allow_blank=True)
        kinds.add(f"C2:C{len(rows) + 1}")
        sheet.add_data_validation(kinds)
    rows, done = [], {}
    for r in v["written"]:
        done.setdefault(r["Check ID"], []).append([r[c] for c in ("Case", "Input", "Expected Result")])
    for c in v["uncovered"]:
        have = done.get(c["Check ID"], [])
        allowed = draft_values.expected_results(c)
        key, basis = draft_values.case_key(c["Check ID"]), draft_values.check_basis(c, scope=v["value_scope"])
        rows += [(c["Check ID"], c.get("Condition / Logic (Plain English)"), c.get("Query / Message Text"), " / ".join(allowed) or "The calculated value",
                  *case, key, basis) for case in [*have, *[("", "", "")] * max(0, BLANK_CASES - len(have))]]
    _sheet(book, "Test cases", rows)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def field_domain(row):
    """The domain the protocol declares for a field, if any. It is a hint about scope, not a target."""
    hint = row.get("Source Domain Nomination")
    return hint if hint and hint != draft_values.PENDING else ""


def _cell(cell):
    if cell.data_type in ("f", "e"):
        raise WorksheetRefused(f"{cell.parent.title}, cell {cell.coordinate}: enter plain text, not a formula.")
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _read_rows(book, name):
    columns, keys = SHEETS[name], KEYS.get(name, ("Key", "Basis"))
    sheet = book[name] if name in book.sheetnames else None
    want = [*columns, *keys]
    if sheet is None or [c.value for c in sheet[1]][:len(want)] != want:
        raise WorksheetRefused(f"The {name} sheet is missing or its columns were changed. Download a new worksheet.")
    if sheet.max_row > MAX_ROWS:
        raise WorksheetRefused(f"The {name} sheet has too many rows.")
    for cells in sheet.iter_rows(min_row=2, max_col=len(want)):
        yield cells[0].row, dict(zip(want, map(_cell, cells)))


def read(raw, v, study, version):
    """Sort the worksheet into values that can be saved and rows that cannot. Nothing is stored here."""
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise WorksheetRefused("Choose the worksheet as an Excel file (.xlsx) of at most 8 MB.")
    try:
        _check_zip(raw)
        book = load_workbook(BytesIO(raw))
    except (BadZipFile, ValueError, KeyError, TypeError, OSError) as exc:
        raise WorksheetRefused("This is not a readable worksheet. Use the .xlsx file downloaded here, without macros or links.") from exc
    if "README" not in book.sheetnames:
        raise WorksheetRefused("The README sheet is missing. Download a new worksheet.")
    facts = {_cell(r[0]): _cell(r[1]) for r in book["README"].iter_rows(max_col=2, max_row=40) if len(r) == 2}
    if facts.get("Schema") != SCHEMA or (facts.get("Study"), facts.get("Protocol version")) != (study, version):
        raise WorksheetRefused(f"This worksheet is not for {study} version {version}.")
    reviewer = " · ".join(filter(None, (facts.get(p) for p in PERSON))) if facts.get(PERSON[0]) else ""
    if not reviewer:
        raise WorksheetRefused(f'Enter a name next to "{PERSON[0]}" on the README sheet.')

    given, where = {}, {}
    def put(key, basis, entry, place):
        if key in given:
            raise WorksheetRefused(f"{place}: this row appears twice. Download a new worksheet.")
        given[key], where[key] = {"key": key, "basis": basis, **entry}, place
    for row, r in _read_rows(book, "Variables"):
        for n, column in enumerate(VARIABLES, 1):
            if r[f"Key {n}"]:
                put(r[f"Key {n}"], r[f"Basis {n}"], {"value": r[column].upper()}, f"Variables row {row}, {column}")
    for row, r in _read_rows(book, "Vendor and study values"):
        if r["Key"]:
            put(r["Key"], r["Basis"], {"value": r["Value"]}, f"Vendor and study values row {row}")
    for name, field, columns in (("New form fields", "fields", SHEETS["New form fields"][1:]), ("Test cases", "cases", SHEETS["Test cases"][4:])):
        grouped = {}
        for row, r in _read_rows(book, name):
            if r["Key"]:
                at, basis, lines = grouped.setdefault(r["Key"], (row, r["Basis"], []))
                line = [r[c] for c in columns]
                if any(line):
                    lines.append([line[0], line[1].lower() or "text", [x.strip() for x in line[2].split(";") if x.strip()]] if field == "fields" else line)
        for key, (row, basis, lines) in grouped.items():
            put(key, basis, {field: lines}, f"{name} row {row}")

    now = {g["key"]: g["value"] for g in v["gaps"]}
    now.update({f["key"]: [list(x) for x in f["fields"]] for f in v["designs"]})
    cases = {}
    for r in v["written"]:
        cases.setdefault(draft_values.case_key(r["Check ID"]), []).append([r[c] for c in ("Case", "Input", "Expected Result")])
    confirm = {g["key"] for g in v["gaps"] if g["state"] == "confirm"}
    entries, refused, counts = [], [], {}
    for key, entry in given.items():
        kind = next(k for k in ("value", "fields", "cases") if k in entry)
        before = now.get(key, cases.get(key, "" if kind == "value" else []))
        if entry[kind] == before and not (key in confirm and before):
            continue
        # A blank cell means "not answered". It never erases an answer that was given on screen.
        if not entry[kind]:
            continue
        try:
            draft_values.check_values({"reviewer": reviewer, "values": [entry]}, v["gaps"], v["uncovered"], v["designs"], scope=v["value_scope"])
        except draft_values.ValueRefused as exc:
            refused.append({"where": where[key], "why": str(exc)})
            continue
        entries.append(entry)
        sheet = where[key].partition(" row ")[0]
        counts[sheet] = counts.get(sheet, 0) + 1
    return {"reviewer": reviewer, "entries": entries, "refused": refused, "counts": counts}


