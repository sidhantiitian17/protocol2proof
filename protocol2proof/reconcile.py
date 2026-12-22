"""Compare independently read M11 schedule cells with normalized JSON obligations.

Units are activity × encounter presence, never an individual BC, lab value,
visit rule or a certification of protocol conformity. DOCX archive is read only.
"""
from collections import defaultdict
import hashlib
import io
from pathlib import Path
import re
import unicodedata
import zipfile

from docx import Document

from .schedule_evidence import ScheduleEvidence


def _norm(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _tables(document):
    return [[[cell.text.strip() for cell in row.cells] for row in t.rows]
            for t in document.tables]


def _entries(tables):
    acts, visits, identity = defaultdict(set), [], defaultdict(set)
    for rows in tables:
        if not rows:
            continue
        header = [_norm(s) for s in rows[0]]
        for r in rows[1:]:
            if len(r) < 2:
                continue
            if header[:2] == ["usdm activity id", "activity"]:
                for alias in (r[0], r[1]):
                    acts[_norm(alias)].add(r[0])
            elif header[:2] == ["usdm encounter id", "visit"]:
                visits.append((r[0], r[1]))
            elif header[:2] == ["item", "entry"]:
                identity[_norm(r[0]).rstrip(":")].add(_norm(r[1]))
    return acts, visits, identity


def _notes(document):
    notes = defaultdict(list)
    for index, para in enumerate(document.paragraphs, 1):
        if not re.match(r"^notes?\s*:", para.text.strip(), re.I):
            continue
        for mark in re.finditer(r"\(([a-z])\)\s+([^()]+)", para.text, re.I):
            notes[mark[1].lower()].append(f"paragraph:{index}/note:{mark[1].lower()}")
    return notes


def _activity(label, activities, notes):
    alias = _norm(label)
    if alias in activities:
        return activities[alias], []
    # Strip only a terminal, declared DOCX footnote marker. Other qualifiers
    # may change the activity and must never be erased to make a label match.
    match = re.fullmatch(r"(.*?)\s+\(([a-z])\)", alias)
    if match and match[2] in notes:
        return activities.get(match[1], set()), notes[match[2]]
    return set(), []


def _visit_key(label):
    """Normalize only the visit prefix and its typographic separator."""
    match = re.fullmatch(r"(?:visit\s*|v)(\d+[a-z]?(?:\.(?:\d+|x))*)(.*)", _norm(label))
    if not match:
        return None
    number, tail = match.groups()
    # A separating dash before text is decoration; never erase a sign or
    # punctuation inside an arm, day range, timing, or condition.
    qualifier = re.sub(r"^\s*(?::\s*|[-–—]\s+(?=[^\d\W]))", "", tail).strip()
    return number, _coordinate_spelling(qualifier)


def _coordinate_spelling(qualifier):
    """Expand a leading schedule coordinate without dropping its conditions."""
    # M alone is ambiguous (e.g. months vs minutes); do not guess its unit.
    for pattern, replacement in (
        (r"^c(\d+)d(\d+)(?=\s|$)", r"cycle \1 day \2"),
        (r"^d([+-]?\d+)(?=\s|$)", r"day \1"),
        (r"^w(\d+)(?=\s|$)", r"week \1"),
        (r"^(\d+) mo(?=\s|$)", r"month \1"),
    ):
        qualifier = re.sub(pattern, replacement, qualifier)
    # Keep the explicit endpoint code itself. An omitted code still differs.
    return re.sub(r" \((eot|eos)\)$", r" \1", qualifier)


def _names_whole_visit(alias, label):
    """Allow an explicit parenthesized acronym only for the entire name."""
    match = re.fullmatch(r"([a-z]+(?: [a-z]+)+) \(([a-z]{2,})\)", label)
    return bool(match and alias == match[2] == "".join(word[0] for word in match[1].split()))


def _visit(header, visits):
    key = _visit_key(header)
    cycle_day = re.fullmatch(r"c(\d+)d(\d+)", _norm(header))
    # A coordinate is evidence only when it describes the whole encounter.
    # Additional qualifiers may encode a different population or time.
    expanded = (re.compile(rf"(?:visit \d+\s*[-–—:]\s*)?cycle {cycle_day[1]} day {cycle_day[2]}"
                           r"(?: \(both arms\))?") if cycle_day else None)
    coordinate = re.compile(rf"\bcycle {cycle_day[1]} day {cycle_day[2]}\b") if cycle_day else None
    ids = set()
    for eid, label in visits:
        normalized = _norm(label)
        v = _visit_key(label)
        if coordinate and coordinate.search(normalized) and not expanded.fullmatch(normalized):
            # An additional time/arm alternative also makes a bare shorthand ambiguous.
            return None
        if (_norm(header) in {_norm(eid), normalized} or
                (key and v and key == v) or
                (expanded and expanded.fullmatch(normalized)) or
                _names_whole_visit(_norm(header), normalized)):
            ids.add(eid)
    return next(iter(ids)) if len(ids) == 1 else None


def _open(source):
    cap = 32 * 1024 * 1024
    if isinstance(source, (str, Path)):
        with open(source, "rb") as handle:
            data = handle.read(cap + 1)
    elif isinstance(source, bytes):
        data = source
    else:
        raise ValueError("expected DOCX bytes or a file path")
    if len(data) > cap:
        raise ValueError("DOCX exceeds size limit")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if len(entries) > 4096 or sum(e.file_size for e in entries) > 64 * 1024 * 1024:
            raise ValueError("DOCX uncompressed size or entry limit exceeded")
    return Document(io.BytesIO(data)), hashlib.sha256(data).hexdigest()


# Mention discovery, NOT a detector of positive assignments. In particular both
# "recorded on the X form" and "never recorded on the X form" produce a neutral
# locator; the reviewer must replay the source paragraph to interpret either.
_FORM_MENTION = re.compile(
    r"\b(?:recorded|captured|documented|entered|reported|collected)\s+"
    r"(?:on|in|using|via)\s+(?:the|a|an)\s+"
    r"(?P<name>(?:[\w’'/-]+[ \t]+){1,12}?form)\b", re.I)
_GENERIC = {"dedicated", "separate", "case report", "electronic case report", "appropriate",
            "applicable", "corresponding", "relevant", "specific", "study"}


def _form_mentions(doc, tables, docx_sha):
    rows = []
    for i, paragraph in enumerate(doc.paragraphs, 1):
        text = paragraph.text
        for match in _FORM_MENTION.finditer(text):
            name = match["name"]
            if _norm(name).removesuffix(" form") in _GENERIC:
                continue
            rows.append({"text":name, "status":"mention_only", "paragraph_ref":f"paragraph:{i}",
                         "span":list(match.span("name")),
                         "paragraph_sha256":hashlib.sha256(text.encode()).hexdigest()})
    methods = []
    header = {"event type":"event_type", "reportable period start":"reportable_period_start",
              "reportable period end":"reportable_period_end", "timing for reporting to sponsor":"timing_to_sponsor",
              "method":"method"}
    for ti, table in enumerate(tables, 1):
        if not table:
            continue
        columns = [_norm(c) for c in table[0]]
        if len(columns) != len(header) or set(columns) != set(header):
            continue
        for ri, row in enumerate(table[1:], 2):
            if len(row) != len(columns) or not all(row):
                continue
            cells = {header[h]:{"text":v, "ref":f"table:{ti}/row:{ri}/col:{ci}"}
                     for ci,(h,v) in enumerate(zip(columns,row),1)}
            if re.search(r"\bforms?\b", cells["method"]["text"], re.I):
                methods.append({"status":"reporting_method_only", "cells":cells})
    return {"docx_sha256":docx_sha, "rows":rows, "reporting_methods":methods,
            "scope":"Selected literal paragraph mentions and reporting-method rows; not sponsor OID, visit or population evidence."}


def compare_docx(docx_bytes_or_path, ledger):
    """Compare *cell membership* only. Unknown/inconclusive is never a match."""
    doc, docx_sha = _open(docx_bytes_or_path)
    tables = _tables(doc)
    activities, visits, identity = _entries(tables)
    witness = ScheduleEvidence(tables, _norm)
    notes = _notes(doc)
    out = {"readiness": "review_required", "scope": "scheduled activity × encounter cells only",
           "issues": [], "counts": {"soa_tables": 0, "matches": 0, "positive_matches": 0, "negative_matches": 0, "missing": 0,
           "extra": 0, "unevaluated": 0}, "evidence": []}

    def issue(code, ref, message, **details):
        out["issues"].append({"code": code, "docx_ref": ref, "message": message, **details})

    for key, expected in [("sponsor protocol identifier", ledger["study_id"]),
                          ("version number", ledger["version"])]:
        actual = identity.get(key, set())
        if actual != {_norm(str(expected))}:
            issue("IDENTITY_MISMATCH" if actual else "IDENTITY_UNVERIFIED", "cover:identity",
                  f"Cannot confirm {key} against the selected study version.")
            return out
    out["form_mentions"] = _form_mentions(doc, tables, docx_sha)
    for refs in notes.values():
        for ref in dict.fromkeys(refs):
            issue("FOOTNOTE_REVIEW", ref, "Schedule notes were located; their clinical applicability was not adjudicated.")
            out["counts"]["unevaluated"] += 1
    actual = defaultdict(list)
    for row in ledger["obligations"]:
        if row["activity_id"] and row["encounter_id"]:
            actual[row["activity_id"], row["encounter_id"]].extend(row.get("evidence", []))
    compared = set()
    for ti, rows in enumerate(tables, 1):
        if not rows or _norm(rows[0][0]) != "activity" or len(rows[0]) < 2:
            continue
        out["counts"]["soa_tables"] += 1
        for col, heading in enumerate(rows[0][1:], 1):
            if _norm(heading) in {"section", "notes", "reference"}:
                continue
            eid = _visit(heading, visits)
            col_ref = f"table:{ti}/row:1/col:{col + 1}"
            band = [(r[col], f"table:{ti}/row:{ri}/col:{col+1}") for ri, r in enumerate(rows[1:], 2)
                    if len(r) > col and _norm(r[0]) == "day / window"]
            glossary_refs = []
            if not eid:
                expanded, glossary_refs = witness.expand(heading)
                if glossary_refs:
                    eid = _visit(expanded, visits)
            if eid and witness.corroborate(band, eid)[0]:
                issue("VISIT_WINDOW_CONFLICT", col_ref, "Appendix and schedule grid windows do not agree.")
                out["counts"]["unevaluated"] += 1
                continue
            if not eid:
                candidate = witness.aligned_candidate(band, heading, visits, _visit_key, col_ref)
                issue("AMBIGUOUS_VISIT", col_ref, "Visit heading has no unique DOCX appendix match.",
                      **({"coordinate_witness": candidate} if candidate else {}))
                out["counts"]["unevaluated"] += 1
                continue
            for ri, cells in enumerate(rows[1:], 2):
                aliases, note_refs = _activity(cells[0], activities, notes)
                mark = _norm(cells[col]) if len(cells) > col else "?"
                ref = f"table:{ti}/row:{ri}/col:{col + 1}"
                if not aliases:
                    # These explicitly labelled grid bands describe columns, not assessments.
                    if _norm(cells[0]) in {"epoch", "day / window"}:
                        continue
                    if mark not in {"", "-", "–", "—"}:
                        issue("UNRESOLVED_ACTIVITY", ref, "Marked activity has no DOCX appendix match.")
                        out["counts"]["unevaluated"] += 1
                    continue
                if len(aliases) != 1 or mark not in {"", "x", "✓", "-", "–", "—"}:
                    issue("UNEVALUATED_CELL", ref, "Ambiguous activity or unrecognized/conditional mark.")
                    out["counts"]["unevaluated"] += 1
                    continue
                aid = next(iter(aliases))
                expected = mark in {"x", "✓"}
                pair = aid, eid
                if pair in compared:
                    issue("REPEATED_GRID_CELL", ref, "Activity/visit occurs in multiple schedule cells; review before combining.",
                          activity_id=aid, encounter_id=eid)
                    out["counts"]["unevaluated"] += 1
                    continue
                observed = pair in actual
                compared.add(pair)
                ev = {"docx_ref": ref, "activity_id": aid, "encounter_id": eid,
                      "footnote_refs": note_refs, "expected_scheduled": expected, "ledger_scheduled": observed,
                      "ledger_evidence": list(dict.fromkeys(actual.get(pair, [])))}
                if glossary_refs:
                    ev["visit_witness"] = {"method": "document_glossary", "glossary_refs": glossary_refs}
                out["evidence"].append(ev)
                if expected == observed:
                    out["counts"]["matches"] += 1
                    out["counts"]["positive_matches" if expected else "negative_matches"] += 1
                else:
                    code = "MISSING_IN_LEDGER" if expected else "EXTRA_IN_LEDGER"
                    out["counts"]["missing" if expected else "extra"] += 1
                    issue(code, ref, "Schedule cell and ledger disagree.", activity_id=aid, encounter_id=eid)
    if not out["counts"]["soa_tables"] or not out["evidence"]:
        issue("NO_COMPARABLE_GRID", "document", "No independently comparable schedule cells.")
    for aid, eid in sorted(actual.keys() - compared):
        issue("UNEVALUATED_LEDGER_PAIR", "document", "No unambiguous DOCX cell for a ledger pair.",
              activity_id=aid, encounter_id=eid)
        out["counts"]["unevaluated"] += 1
    if not out["issues"]:
        out["readiness"] = "schedule_cells_match"
    return out
