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


def _findings(verifier, artifacts, compiled):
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
    for issue in compiled.get("reconciliation", {}).get("issues", []):
        yield {"source":"reconciliation", "code":issue.get("code"), "detail":issue}
    for issue in compiled.get("library_diagnostics", []):
        yield {"source":"library", "code":issue.get("code") if isinstance(issue,dict) else None, "detail":issue}
    for code in compiled.get("source_binding", {}).get("blockers", []):
        yield {"source":"source_binding", "code":code, "detail":"Bound input requires review."}
    for code in compiled.get("readiness", {}).get("blockers", []):
        yield {"source":"draft_readiness", "code":code, "detail":"Not clinical or submission approval."}


def _coverage(reconciliation, binding):
    codes={x.get("code") for x in reconciliation.get("issues", [])}
    if binding.get("scope")=="conflicting_companion" or codes & {"IDENTITY_UNVERIFIED","IDENTITY_MISMATCH"}:
        return "not_evaluated_identity"
    return reconciliation.get("readiness") or reconciliation.get("status") or "not_provided"


def build_workbook(compiled: dict, *, mode="draft", review_history=None) -> bytes:
    """Serialize the public compile_study result. Nested metadata are JSON, blanks are unknown."""
    if mode != "draft":
        raise ValueError("Only draft export is supported; no approved or final template is available.")
    artifacts = compiled["artifacts"]
    study = compiled["study"]
    verifier = compiled.get("verification", {})
    reconciliation = compiled.get("reconciliation", {})
    binding = compiled.get("source_binding", {})
    readiness = compiled.get("readiness", {})
    coverage = _coverage(reconciliation, binding)
    counts = {} if coverage in {"not_evaluated_identity", "not_provided"} else reconciliation.get("counts", {})
    if review_history is not None and not isinstance(review_history, list):
        raise ValueError("Review history must be omitted or a list of local draft events.")
    book = Workbook()
    book.remove(book.active)
    metadata = {
        "study_id": study["study_id"], "version": study["version"], "mode": "draft",
        "approval_notice": "Draft for review. Not sponsor-approved or regulator-approved.",
        "template": "Prototype review workbook; not the sponsor's exact submission template.",
        "blank_cells": "Blank means missing or not provided; it does not mean approved.",
        "nested_fields": "Arrays and objects are JSON; Evidence lists each row-to-pointer link.",
        "compiled_json_sha256": sha256(_json(compiled).encode("utf-8")).hexdigest(),
        "structural_verification_ok": verifier.get("ok"),
        "clinical_status":"not_clinically_validated",
        "draft_readiness":readiness.get("status"),
        "unresolved_draft_rows":readiness.get("unresolved_rows"),
        "source_scope":binding.get("scope"),
        **{k:binding.get(k) for k in ("protocol_sha256","companion_sha256","reconciliation_sha256")},
        "m11_coverage_status":coverage, "m11_scope":reconciliation.get("scope"),
        "m11_cells_matched":counts.get("matches"), "m11_unevaluated":counts.get("unevaluated"),
        **{f"m11:{k}":v for k,v in sorted(counts.items())},
        "decision_history_scope":"not_supplied" if review_history is None else "local_draft_events",
        "local_decision_count":None if review_history is None else len(review_history),
        "local_history_sha256":None if review_history is None else sha256(_json(review_history).encode()).hexdigest(),
        "decision_notice":"Family sheets represent the generated draft. Local history is not an authenticated signature or a clinical disposition.",
        **{f"rows:{family}":(len(artifacts[family]) if family in artifacts else None) for family in SHEETS},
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
               _findings(verifier, artifacts, compiled))
    if review_history is not None:
        _add_sheet(book, "Decisions", ["seq","build_id","family","row_id","decision","classification","reviewer","reason","carried_from"], review_history)
    output = BytesIO()
    book.save(output)
    return output.getvalue()
