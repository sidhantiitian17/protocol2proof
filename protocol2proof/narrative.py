"""Local, source-pinned narrative obligation *candidates*, not approved mappings."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import subprocess
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from lxml import etree


class NarrativeError(ValueError):
    """Safe error code for an entire refused source; no partial approvals."""


MAX_BYTES = 8 << 20
MAX_TEXT = 512_000
MAX_UNIT = 32_768
MAX_UNITS = 4_000
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
MAIN_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
DIRECTIVE = re.compile(
    r"^(?:the )?(?:site|investigators?|participants?|study team|research team|sponsor|coordinators?) "
    r"(?:must|shall) (?:record|collect|complete|document|report|perform|assess|measure|review|submit) "
    r"[^.!?;:]+[.]?$", re.I)
QUALIFIER = re.compile(
    r"\b(?:no|not|never|unless|if|when|except|may|might|could|optional|optionally|"
    r"should|either|otherwise|and|or|until|after|before|previously|example|instead|"
    r"provided|excluding|depending|without|excepting|only)\b", re.I)
SCOPE_LEAD = re.compile(r"^(?:if|unless|except|only|for participants|in participants|for subjects|for patients|in the event)\b", re.I)
POPULATION_CUE = re.compile(r"\b(?:arm|cohort|subjects?|participants?|population|subgroup|group|eligible|eligibility|only)\b", re.I)
COMPLEX_TAGS = {WORD + item for item in ("ins", "del", "fldChar", "instrText", "vanish", "drawing", "txbxContent", "fldSimple")}
MODAL = re.compile(r"\b(?:must|shall|should|required|may)\b", re.I)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decision(quote: str, context: str) -> tuple[str, str]:
    if context == "table":
        return "abstain", "table_context_requires_review"
    if context == "complex":
        return "abstain", "complex_document_markup"
    text = " ".join(quote.split())
    if not MODAL.search(text):
        return "not_classified", "outside_supported_clause_grammar"
    if DIRECTIVE.fullmatch(text) and not QUALIFIER.search(text) and not any(
        char in text for char in '“”"()[]{}'
    ):
        return "candidate", "explicit_single_directive"
    return "abstain", "ambiguous_or_unsupported_clause"


def _blocks(text: str):
    return (part.strip() for part in re.split(r"\n[ \t]*(?:\n[ \t]*)+", text.replace("\r\n", "\n").replace("\r", "\n"))
            if part.strip())


def _text_units(raw: bytes, issues: list):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise NarrativeError("invalid_utf8") from None
    if len(text) > MAX_TEXT:
        raise NarrativeError("text_limit")
    for ix, block in enumerate(_blocks(text), 1):
        yield f"text:paragraph:{ix}", block, "paragraph"


def _pdf_units(raw: bytes, issues: list):
    if not raw.startswith(b"%PDF-"):
        raise NarrativeError("invalid_pdf")
    worker = Path(__file__).with_name("narrative_pdf_worker.py")
    try:
        result = subprocess.run([sys.executable, "-I", str(worker)], input=raw,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=12)
    except (OSError, subprocess.TimeoutExpired):
        raise NarrativeError("pdf_parser_unavailable_or_timed_out") from None
    if result.returncode == 3:
        raise NarrativeError("pdf_requires_pypdf_and_process_limits")
    if result.returncode or not result.stdout:
        raise NarrativeError("invalid_encrypted_or_over_limit_pdf")
    for ix, text in enumerate(json.loads(result.stdout), 1):
        locator = f"pdf:page:{ix}"
        if not text.strip():
            issues.append({"locator": locator, "reason": "no_extractable_text_needs_ocr_or_visual_check"})
        for block_ix, block in enumerate(_blocks(text), 1):
            yield f"{locator}:block:{block_ix}", block, "paragraph"


def _xml(raw: bytes):
    parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False)
    root = etree.fromstring(raw, parser=parser)
    if root.getroottree().docinfo.doctype:
        raise NarrativeError("unsupported_document_markup")
    return root


def _para(paragraph) -> tuple[str, str]:
    runs = []
    complex_markup = False
    for el in paragraph.iter():
        if el.tag == WORD + "t":
            runs.append(el.text or "")
        elif el.tag in (WORD + "br", WORD + "cr"):
            runs.append("\n")
        elif el.tag == WORD + "tab":
            runs.append("\t")
        elif el.tag in COMPLEX_TAGS:
            complex_markup = True
    return "".join(runs).strip(), "complex" if complex_markup else "paragraph"


def _docx_units(raw: bytes, issues: list):
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if (len(members) > 1024 or sum(m.file_size for m in members) > 24 << 20
                    or len({m.filename for m in members}) != len(members)
                    or any(m.flag_bits & 1 or m.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for m in members)):
                raise NarrativeError("invalid_or_over_limit_docx")
            for name in ("[Content_Types].xml", "word/document.xml"):
                if archive.getinfo(name).file_size > MAX_BYTES:
                    raise NarrativeError("docx_part_size_limit")
            cts = _xml(archive.read("[Content_Types].xml"))
            declared = [el.get("ContentType") for el in cts.findall(CT + "Override")
                        if el.get("PartName") == "/word/document.xml"]
            doc = _xml(archive.read("word/document.xml"))
            if declared != [MAIN_TYPE] or doc.tag != WORD + "document":
                raise NarrativeError("invalid_docx_main_part")
            body = doc.find(WORD + "body")
            if body is None:
                raise NarrativeError("invalid_docx_main_part")
    except (BadZipFile, KeyError, etree.XMLSyntaxError, OSError, RuntimeError, NotImplementedError):
        raise NarrativeError("invalid_or_encrypted_docx") from None
    p = table = 0
    for ix, child in enumerate(body, 1):
        if child.tag == WORD + "p":
            p += 1
            quote, kind = _para(child)
            loc = f"docx:body:paragraph:{p}"
            if kind == "complex":
                issues.append({"locator": loc, "reason": "complex_document_markup"})
            if quote:
                yield loc, quote, kind
        elif child.tag == WORD + "tbl":
            table += 1
            loc = f"docx:table:{table}"
            issues.append({"locator": loc, "reason": "table_layout_not_interpreted"})
            for ri, row in enumerate(child.findall(WORD + "tr"), 1):
                for ci, cell in enumerate(row.findall(WORD + "tc"), 1):
                    for pi, para in enumerate(cell.findall(WORD + "p"), 1):
                        quote, _ = _para(para)
                        if quote:
                            yield f"{loc}:row:{ri}:cell:{ci}:paragraph:{pi}", quote, "table"
        elif child.tag != WORD + "sectPr":
            issues.append({"locator": f"docx:body:child:{ix}", "reason": "unsupported_body_element"})


def intake(raw: bytes, format: str, *, expected_sha256: str | None = None) -> dict:
    """Read bounded *local* source bytes; citations reference extracted text, not a clinical label."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise NarrativeError("empty_or_over_limit_source")
    readers = {"txt": _text_units, "docx": _docx_units, "pdf": _pdf_units}
    if type(format) is not str or format not in readers:
        raise NarrativeError("unsupported_format")
    source_hash = _digest(raw)
    if expected_sha256 is not None and expected_sha256 != source_hash:
        raise NarrativeError("source_digest_mismatch")
    issues, units = [], []
    counts = {"candidate": 0, "abstain": 0, "not_classified": 0}
    total = 0
    context_anchor = None
    for locator, quote, context in readers[format](raw, issues):
        total += len(quote)
        if total > MAX_TEXT or len(quote) > MAX_UNIT or len(units) >= MAX_UNITS or len(issues) > MAX_UNITS:
            raise NarrativeError("extracted_text_or_unit_limit")
        if any(ord(c) < 32 and c not in "\t\n\r" for c in quote):
            raise NarrativeError("unsupported_control_character")
        decision, reason = _decision(quote, context)
        quote_hash = _digest(quote.encode())
        row_id = _digest(f"narrative.v1:{format}:{source_hash}:{locator}:{quote_hash}".encode())
        if context_anchor and decision == "candidate":
            decision, reason = "abstain", "preceding_context_requires_review"
        previous = units[-1]["id"] if units else None
        units.append({"id": row_id, "locator": locator, "quote": quote,
                      "previous_unit_id": previous, "context_anchor_id": context_anchor,
                      "applicability": "unassessed",
                      "quote_sha256": quote_hash, "decision": decision, "reason": reason})
        counts[decision] += 1
        if context != "table" and (
                quote.rstrip().endswith(":") or SCOPE_LEAD.search(quote)
                or decision != "candidate" and (POPULATION_CUE.search(quote) or quote.endswith((".", "?", "!")))
        ):
            # Do not infer that a later paragraph terminates the condition.
            context_anchor = row_id
    if len(issues) > MAX_UNITS:
        raise NarrativeError("issue_count_limit")
    if not units and not issues:
        raise NarrativeError("no_text_units")
    return {"schema": "protocol2proof.narrative.v1", "format": format,
            "source_sha256": source_hash, "status": "partial_review_required" if issues else "review_required",
            "approved_for_export": False, "units": units, "counts": counts, "issues": issues}


def main() -> int:
    parser = argparse.ArgumentParser(description="Print a private review-only narrative evidence JSON to stdout.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--sha256", help="Optional externally recorded source-byte SHA-256")
    args = parser.parse_args()
    try:
        with args.file.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
        print(json.dumps(intake(data, args.file.suffix[1:].lower(), expected_sha256=args.sha256),
                         ensure_ascii=True, sort_keys=True))
        return 0
    except (OSError, NarrativeError) as error:
        print(str(error) if isinstance(error, NarrativeError) else "source_read_failed", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
