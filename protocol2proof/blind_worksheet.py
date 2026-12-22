"""Read-only baseline reviewer worksheet intake. Never scores, adjudicates, or changes a sheet."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

from .recall_dev import digest

HEAD = ("Study", "Activity ID", "Activity", "Category", "Data source", "Protocol section",
        "Form 1 (OID, NEW, NONE or UNSURE)", "Form 2", "Form 3", "Form 4", "Labeller",
        "Reason / protocol evidence")
CAT_HEAD = ("FormOID", "FormName", "Domain", "Level", "Description")
SPECIAL = {"NEW", "NONE", "UNSURE"}
MAX_BYTES = 8 * 1024 * 1024


def _check_zip(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("oversized worksheet")
    with ZipFile(BytesIO(raw)) as book:
        parts = book.infolist()
        if len(parts) > 150 or len({p.filename for p in parts}) != len(parts) or sum(p.file_size for p in parts) > 4 * MAX_BYTES:
            raise ValueError("unsupported worksheet size/layout")
        for p in parts:
            name = p.filename.lower()
            if p.flag_bits & 1 or any(x in name for x in ("externallinks", "vbaproject", "xl/embeddings/")):
                raise ValueError("active or externally linked workbook")
            if name.endswith((".xml", ".rels")):
                data = book.read(p).lower()
                if b"<!entity" in data or b"<!doctype" in data:
                    raise ValueError("unsafe worksheet XML")


def _rows(sheet, header, limit):
    if sheet.sheet_state != "visible" or sheet.max_column != len(header) or sheet.max_row > limit + 1:
        raise ValueError("unexpected worksheet size or state")
    rows = sheet.iter_rows()
    if tuple(c.value for c in next(rows)) != header:
        raise ValueError("unexpected worksheet header")
    for cells in rows:
        if any(c.data_type in ("f", "e") for c in cells):
            raise ValueError("cells must contain plain values")
        yield tuple(c.value for c in cells)


def _text(v):
    return isinstance(v, str) and 0 < len(v) <= 4096 and v == v.strip()


def inspect_sheet(raw, packet):
    """Compare exact source metadata; return only counts. No labels or reviewers are retained."""
    if packet.get("schema") != "private-activity-review/1":
        raise ValueError("requires a frozen source packet")
    target = [r for r in packet["activities"] if r["cohort"] == "baseline"]
    rows = {(r["study"], r["source_activity_id"]): r for r in target}
    if len(rows) != len(target) or not rows:
        raise ValueError("not a unique baseline-only target")
    catalogue = {r["id"]: r for r in packet["catalogue"]}
    if len(catalogue) != len(packet["catalogue"]) or set(catalogue) & SPECIAL:
        raise ValueError("ambiguous catalogue")
    _check_zip(raw)
    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        if set(book.sheetnames) != {"Labels", "Library forms"}:
            raise ValueError("require exactly the two reviewer sheets")
        seen, reviewers = set(), set()
        counts = Counter()
        for oid, title, domain, _, desc in _rows(book["Library forms"], CAT_HEAD, len(catalogue) + len(SPECIAL)):
            if oid in seen or oid not in (set(catalogue) | SPECIAL):
                raise ValueError("changed catalogue")
            seen.add(oid)
            if oid in SPECIAL:
                if title or domain or desc:
                    raise ValueError("unexpected data on special choice")
            else:
                f = catalogue[oid]
                if (title, domain or "", desc or "") != (f["title"], f["catalogue_sdtm_domain"] or "", f["description"] or ""):
                    raise ValueError("changed catalogue")
        if seen != (set(catalogue) | SPECIAL):
            raise ValueError("incomplete catalogue")
        seen.clear()
        for row in _rows(book["Labels"], HEAD, len(rows)):
            key = row[:2]
            if key not in rows or key in seen:
                raise ValueError("extra or duplicate activity")
            seen.add(key)
            src = rows[key]
            expected = [src["name"], src["category"]["value"], src["route"]["value"], src["m11_section"]["value"]]
            if list(row[2:6]) != expected:
                raise ValueError("changed source study activity or context")
            names = [s for s in row[6:10] if s is not None]
            rater, why = row[10:12]
            if not names and rater is None and why is None:
                counts["blank"] += 1
                continue
            if (not names or any(not _text(s) for s in names) or len(names) != len(set(names))
                    or not set(names) <= (set(catalogue) | SPECIAL)
                    or ({"UNSURE", "NONE"} & set(names) and len(names) != 1)
                    or not _text(rater) or not _text(why)):
                raise ValueError("invalid or unattributed vote")
            reviewers.add(rater.casefold())
            if len(reviewers) != 1:
                raise ValueError("mixed reviewer identities in one worksheet")
            counts["completed"] += 1
            counts["unsure"] += int(names == ["UNSURE"])
        if seen != set(rows):
            raise ValueError("missing activities")
    finally:
        book.close()
    return dict(baseline=len(rows), completed=counts["completed"], blank=counts["blank"],
                unsure=counts["unsure"], scored=False, clinical_approval=False,
                requires_separate_evidence_and_adjudication=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sheet", type=Path)
    ap.add_argument("packet", type=Path)
    ap.add_argument("--packet-sha256", required=True)
    a = ap.parse_args()
    p = a.packet.read_bytes()
    if digest(p) != a.packet_sha256:
        ap.error("packet pin mismatch")
    with a.sheet.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    print(json.dumps(inspect_sheet(raw, json.loads(p)), sort_keys=True))


if __name__ == "__main__":
    main()
