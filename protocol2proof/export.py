"""Local review workbooks, not sponsor templates or regulatory deliverables."""
from hashlib import sha256
from io import BytesIO
import json
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SHEETS = {"ecrf":"eCRF", "cdash":"CDASH", "collation":"Collation", "dta":"DTA",
          "edit_checks":"Edit Checks", "dmp":"DMP", "reports":"Reports", "sdtm":"SDTM"}
CORE = ("id", "review_state", "classification", "obligation_ids", "evidence")


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _write_line(sheet, index, values):
    for col, raw in enumerate(values, 1):
        value = _json(raw) if isinstance(raw, (dict, list)) else raw
        if isinstance(value, str) and len(value.encode("utf-16-le")) // 2 > 32767:
            raise ValueError("Excel cell text limit exceeded; review data were not truncated.")
        cell = sheet.cell(index, col, value)
        if isinstance(value, str):
            # Use a literal OOXML string, preserving '=' and error-looking IDs without execution.
            cell.data_type = "s"


def _add_sheet(book, name, columns, rows):
    sheet = book.create_sheet(name)
    _write_line(sheet, 1, columns)
    for index, row in enumerate(rows, 2):
        _write_line(sheet, index, (row.get(k) for k in columns))
    sheet.sheet_format.defaultRowHeight = 20
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.row_dimensions[1].height = 29
    for col in sheet[1]:
        col.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        col.fill = PatternFill("solid", fgColor="173D49")
        col.alignment = Alignment(vertical="center")
        width = 50 if col.value in {"evidence","pointer","value","detail","review_reason"} else 24
        if col.value in {"id","row_id","obligation_ids"}:
            width = 42
        sheet.column_dimensions[get_column_letter(col.column)].width = width


def export_filename(compiled):
    """Return a basename only. Exporting never opens a caller-provided path."""
    def slug(value):
        return re.sub(r"[^A-Za-z0-9_-]+", "-", str(value)).strip("-_")[:40] or "unknown"
    study = compiled["study"]
    return f"protocol2proof-{slug(study['study_id'])}-v{slug(study['version'])}-draft.xlsx"


def _findings(verifier, artifacts):
    index_keys = ("code","family","row_id","obligation_id")
    for issue in verifier.get("issues", []):
        if isinstance(issue, dict):
            indices = {k:issue.get(k) for k in index_keys}
            detail = {k:v for k,v in issue.items() if k not in indices}
        else:
            indices, detail = {}, issue
        yield {"source":"verification", **indices, "detail":detail}
    for warning in artifacts.get("warnings", []):
        yield {"source":"warning", "detail":warning}


def build_workbook(compiled: dict, *, mode="draft") -> bytes:
    """Serialize the public compile_study result. Nested metadata are JSON, blanks are unknown."""
    if mode != "draft":
        raise ValueError("Only draft export is supported; no approved or final template is available.")
    artifacts = compiled["artifacts"]
    study = compiled["study"]
    verifier = compiled.get("verification", {})
    book = Workbook()
    book.remove(book.active)
    metadata = {
        "study_id": study["study_id"], "version": study["version"], "mode": "draft",
        "approval_notice": "Draft for review. Not sponsor-approved or regulator-approved.",
        "template": "Prototype review workbook; not the sponsor's exact submission template.",
        "blank_cells": "Blank means missing or not provided; it does not mean approved.",
        "nested_fields": "Arrays and objects are JSON; Evidence lists each row-to-pointer link.",
        "compiled_json_sha256": sha256(_json(compiled).encode("utf-8")).hexdigest(),
        "verification_ok": verifier.get("ok"),
        **{f"rows:{family}":len(artifacts.get(family, [])) for family in SHEETS},
    }
    _add_sheet(book, "Manifest", ["key","value"], ({"key":k,"value":v} for k,v in metadata.items()))
    edges = []
    for key, title in SHEETS.items():
        records = artifacts.get(key, [])
        extra = sorted({k for row in records for k in row}.difference(CORE))
        _add_sheet(book, title, [*CORE, *extra], records)
        for r in records:
            pointers = r.get("evidence", [])
            if not isinstance(pointers, list) or not all(isinstance(p, str) for p in pointers):
                raise ValueError("Row evidence must be a list of text pointers.")
            for ptr in pointers:
                edges.append({"family":key,"row_id":r["id"],"pointer":ptr})
    _add_sheet(book, "Evidence", ["family","row_id","pointer"], edges)
    _add_sheet(book, "Issues", ["source","code","family","row_id","obligation_id","detail"],
               _findings(verifier, artifacts))
    output = BytesIO()
    book.save(output)
    return output.getvalue()
