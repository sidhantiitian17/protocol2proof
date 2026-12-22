"""Synthetic ICH M11-shaped protocol documents, authored for the tests. No participant material."""
from io import BytesIO

STUDY = "SYNTH-030"
NOTE = "Notes: (a) Only for people who agree to it (a signed form is needed). (b) Taken before breakfast."


def content(study=STUDY, version="1.0", **change):
    """Headings, paragraphs and tables in reading order. ``change`` replaces a named part."""
    parts = {
        "title": [["Item", "Entry"], ["Full Title:", "A synthetic trial of hand exercise"], ["Trial Acronym:", "GRIP-ON"], ["Sponsor Protocol Identifier:", study],
                  ["Version Number:", version], ["Trial Phase:", "Phase 2"], ["Short Title:", "Hand exercise"], ["Sponsor Name and Address:", "Example Sponsor, 1 Example Way"]],
        "design": [["Characteristic", "Description"], ["Intervention Model", "Parallel"], ["Trial Blind Schema", "Open label"], ["Number of Arms", "2"],
                   ["Number of Participants", "Approximately 1,200 randomised (600 per arm)"], ["Population Type", "Healthy volunteers"],
                   ["Population Diagnosis or Condition", "Weak grip"], ["Population Age", "6 months to 70 years"]],
        "schema": [["Arm", "Screening epoch", "Treatment epoch"], ["Exercise", "Screening", "Exercise"], ["Control", "Screening", "Usual care"]],
        "soa": [["Activity", "V1", "V2", "V3", "ET", "Section"], ["Epoch", "Screening", "Treatment", "Treatment", "Treatment", ""],
                ["Day / window", "Day -14 to Day -1", "Day 1", "Day 29 ± 3 days", "Within 7 days of leaving", ""],
                ["Efficacy", "", "", "", "", ""], ["Grip strength", "X", "X", "X", "X", "8.1"], ["Balance diary (a)", "", "X", "X", "", "8.1"],
                ["Safety – central laboratory", "", "", "", "", ""], ["Mineral panel (b)", "X", "", "X", "", "8.4"],
                ["Safety", "", "", "", "", ""], ["Adverse event assessment", "X", "X", "X", "X", "9"]],
        "notes": NOTE,
        "in": ["IN-01 Aged 18 or over.", "IN-02 Able to hold a pen."], "ex": ["EX-01 Broken wrist."],
        "lab": [["Panel", "Parameter", "Specimen", "Reporting unit", "Fasting"], ["Minerals", "Zinc", "Serum", "umol/L", "Yes"], ["Minerals", "Iron, total", "Serum", "umol/L", "Yes"]],
        "visits": [["USDM Encounter ID", "Visit", "Window"], ["ENC-01", "Visit 1 – Screening", "Day -14 to Day -1"], ["ENC-02", "Visit 2 – Day 1", "Day 1"],
                   ["ENC-03", "Visit 3 – Week 4", "Day 29 ± 3 days"], ["ENC-04", "Early Termination (ET)", "Within 7 days of leaving"]],
        "activities": [["USDM Activity ID", "Activity", "Biomedical concept(s)"], ["ACT-01", "Grip strength", "Grip strength"], ["ACT-02", "Balance diary", "Balance diary"],
                       ["ACT-03", "Mineral panel", "Zinc, Iron, total"], ["ACT-04", "Adverse event assessment", "–"], ["ACT-05", "Fall details (if any)", "–"]],
        "ends": [["Objective ID", "Endpoint ID", "Endpoint"], ["OBJ-01", "EP-01", "Change in grip at Week 4."], ["OBJ-02", "EP-02", "Number of falls."]],
    }
    p = {**parts, **change}
    return [("t", p["title"]), ("h", 1, "1 PROTOCOL SUMMARY"), ("h", 2, "1.1 Overall Design"), ("t", p["design"]), ("h", 2, "1.2 Trial Schema"), ("t", p["schema"]),
            ("h", 2, "1.3 Schedule of Activities"), ("p", "Visits count from Day 1."), ("t", p["soa"]), ("p", p["notes"]),
            ("h", 1, "3 OBJECTIVES"), ("h", 3, "3.1.1 Primary Objective 1"), ("p", "Objective (OBJ-01): To improve grip."), ("p", "Endpoint (EP-01): Change in grip at Week 4."),
            ("h", 3, "3.2.1 Secondary Objective 1"), ("p", "Objective (OBJ-02): To count falls."),
            ("h", 1, "5 TRIAL POPULATION"), ("h", 2, "5.2 Inclusion Criteria"), ("p", "To take part a person must:"), *(("p", x) for x in p["in"]),
            ("h", 2, "5.3 Exclusion Criteria"), *(("p", x) for x in p["ex"]),
            ("h", 1, "12 APPENDIX"), ("h", 2, "12.1 Clinical Laboratory Tests"), ("t", p["lab"]),
            ("h", 2, "12.4 Digital Protocol Identifier Cross-Reference"), ("t", p["visits"]), ("t", p["activities"]), ("t", p["ends"])]


def word(blocks):
    from docx import Document
    doc = Document()
    for b in blocks:
        if b[0] == "t":
            table = doc.add_table(len(b[1]), len(b[1][0]))
            for r, row in enumerate(b[1]):
                for c, text in enumerate(row):
                    table.cell(r, c).text = text
        elif b[0] == "h":
            doc.add_heading(b[2], b[1])
        else:
            doc.add_paragraph(b[1])
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def pdf(blocks, page_height=300):
    """A small PDF with ruled tables, wrapped cells, tables that run over pages, and a page footer."""
    pages, y = [[]], page_height - 30
    def new_page():
        nonlocal y
        pages.append([])
        y = page_height - 30
    def put(x, at, text, bold=False):
        raw = text.replace("–", "-").encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        pages[-1].append(b"BT /F%d 8 Tf %d %d Td (%s) Tj ET" % (2 if bold else 1, x, at, raw))
    def wrap(text, chars):
        lines, line = [], ""
        for word_ in text.split():
            if line and len(line) + 1 + len(word_) > chars:
                lines.append(line)
                line = ""
            line = f"{line} {word_}".strip()
            while len(line) > chars:                # a long word breaks inside a narrow cell
                lines.append(line[:chars])
                line = line[chars:]
        return [*lines, line]
    for b in blocks:
        if b[0] == "t":
            wide = len(b[1][0]) > 3
            widths = [170] + [56] * (len(b[1][0]) - 1) if wide else [120, 230, 180][:len(b[1][0])]
            def draw(row):
                nonlocal y
                cells = [wrap(t, w // 5) for t, w in zip(row, widths)]
                height = 10 * max(map(len, cells)) + 6
                if y - height < 30:
                    new_page()
                    if row is not b[1][0]:
                        draw(b[1][0])
                x = 30
                for lines, w in zip(cells, widths):
                    pages[-1].append(b"%d %d %d %d re S" % (x, y - height, w, height))
                    for n, line in enumerate(lines):
                        put(x + 3, y - 10 - 10 * n, line)
                    x += w
                y -= height
            for row in b[1]:
                draw(row)
            y -= 14
        else:
            for line in wrap(b[-1], 110):
                if y < 50:
                    new_page()
                put(30, y - 8, line, b[0] == "h")
                y -= 11
            y -= 12
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for n, page in enumerate(pages, 1):
        page.append(b"BT /F1 8 Tf 30 12 Td (Synthetic protocol, page %d) Tj ET" % n)
        stream = b"\n".join(page)
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 %d] /Contents %d 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (page_height, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objects, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    return out + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start)
