"""Private bounded process: text and ruled tables of one PDF. Run by draft_document."""
from collections import Counter
from io import BytesIO
import json
import re
import sys

MAX_BYTES, MAX_PAGES, MAX_TEXT = 32 << 20, 400, 4_000_000
START = re.compile(r"(?:(?:IN|EX)-?\d+\b|(?:Objective|Endpoint) \([A-Z]+-\d+\)|Table \d+\s*:|Notes?\s*:)")
NUMBERED = re.compile(r"\d+(?:\.\d+)*\.?\s+\S")


def joined(text):
    """Undo line breaks. A break after a hyphen inside a word takes no space."""
    return " ".join(re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "-", text or "").split())


def page_items(page):
    """Tables and the text lines outside them, from top to bottom."""
    found = page.find_tables()
    boxes = [t.bbox for t in found]
    items = [(t.bbox[1], "table", [[joined(c) for c in row] for row in t.extract()]) for t in found]

    def outside(obj):
        if obj["object_type"] != "char":
            return True
        x, y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(a <= x <= c and b <= y <= d for a, b, c, d in boxes)
    for line in page.filter(outside).extract_text_lines(return_chars=True):
        bold = all("bold" in str(c["fontname"]).lower() for c in line["chars"] if not c["text"].isspace())
        items.append((line["top"], "line", (line["text"], bold, line["bottom"] - line["top"])))
    return sorted(items, key=lambda i: i[0])


def running(pages):
    """Headers and footers: the same words at the same height on most pages. Page numbers may differ."""
    key = lambda y, text: (round(y / 4), re.sub(r"\d+", "#", text))
    seen = Counter(k for items in pages for k in {key(y, v[0]) for y, kind, v in items if kind == "line"})
    often = {k for k, n in seen.items() if len(pages) > 3 and n > len(pages) / 2}
    return lambda y, text: key(y, text) in often


def blocks(pages):
    repeated, out = running(pages), []
    for items in pages:
        below, first = None, True
        for y, kind, value in items:
            if kind == "table":
                before = out[-1] if out else None
                if not value or not value[0]:
                    continue
                # A table that runs onto a new page repeats its heading row, or keeps its column count.
                if first and before and before[0] == "table" and len(before[1][0]) == len(value[0]):
                    rows = value[1:] if value[0] == before[1][0] else value
                    if rows and not rows[0][0].strip() and any(c.strip() for c in rows[0]):
                        last = before[1][-1]
                        before[1][-1] = [joined(f"{a}\n{b}") for a, b in zip(last, rows[0])]
                        rows = rows[1:]
                    before[1].extend(rows)
                else:
                    out.append(["table", value])
                below, first = None, False
                continue
            text, bold, height = value
            if repeated(y, text) or not text.strip():
                continue
            if bold and NUMBERED.match(text):
                out.append(["heading", text])
            elif out and out[-1][0] == "text" and not START.match(text) and (below is None and first or below is not None and y - below < height * 0.75):
                out[-1][1] = joined(out[-1][1] + "\n" + text)
            else:
                out.append(["text", text])
            below, first = y + height, False
    return out


def main():
    try:
        import resource
        # Decoding happens here, not in the server, so a hostile file can only exhaust this process.
        resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
    except (ImportError, ValueError, OSError):
        pass                                        # the caller's time limit still applies
    try:
        import pdfplumber
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return 2
        with pdfplumber.open(BytesIO(data)) as pdf:
            if not 1 <= len(pdf.pages) <= MAX_PAGES:
                return 2
            pages, total = [], 0
            for page in pdf.pages:
                pages.append(page_items(page))
                total += len(page.chars)
                page.close()
                if total > MAX_TEXT:
                    return 2
        if not total:
            return 2
        sys.stdout.buffer.write(json.dumps(blocks(pages)).encode("ascii"))
        return 0
    except ImportError:
        return 3
    except Exception:
        # Never print the input, file paths or parser messages.
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
