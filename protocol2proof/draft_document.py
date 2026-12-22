"""Read an ICH M11 protocol document (Word or PDF) into the USDM shape the draft uses.

Only text at a known M11 place is read: named tables, numbered headings and identified criteria.
The schedule is read twice, from Section 1.3 and from the visit table, and the two must agree.
Nothing is inferred. What a document does not state stays open and is listed in the reading report.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile, ZipFile

EXT = "https://nest3.0/usdm-ext/"
KIND = {b"PK\x03\x04": "Word", b"%PDF": "PDF"}
MAX_PARTS, MAX_EXPANDED, MAX_CELLS = 2000, 128 * 1024 * 1024, 200_000
MARK = re.compile(r"[Xx✓✔●•]")
FOOTNOTE = re.compile(r"\s*\(([a-z])\)$")
DAY = re.compile(r"Day\s+([+-]?\d+)", re.I)
SPREAD = re.compile(r"±\s*(\d+)\s*(day|week)s?\b", re.I)
UNEVEN = re.compile(r"\(?\s*[-−–](\d+)\s*/\s*\+(\d+)\s*(day|week)s?\b", re.I)
NOMINAL = re.compile(r"\(nominal Day\s+([+-]?\d+)\b", re.I)
RANGE = re.compile(r"Day\s+([+-]?\d+)\s+to\s+Day\s+([+-]?\d+)$", re.I)
CRITERION = re.compile(r"((?:IN|EX)-?\d+)[\s.:)]+(\S.*)", re.S)
LEVELS = {"1": "Primary", "2": "Secondary", "3": "Exploratory"}
PHASE = {"1": "Phase I Trial", "1/2": "Phase I/II Trial", "2": "Phase II Trial", "2/3": "Phase II/III Trial", "3": "Phase III Trial", "4": "Phase IV Trial"}
BLIND = (("double blind", "Double Blind Study"), ("single blind", "Single Blind Study"), ("open label", "Open Label Study"))
MODEL = {"parallel": "Parallel Study", "single group": "Single Group Study", "crossover": "Crossover Study", "factorial": "Factorial Study", "sequential": "Sequential Study"}


# Narrow schedule columns in a PDF break inside words; the identifier tables give the full wording to check against.
NEEDS_IDS = "A PDF needs the visit and activity identifier tables (Section 12.4) so that its schedule can be checked. Use the Word or JSON file."


CHECKED, OPEN = "Checked: ", "Not in the document: "


class DocumentRefused(ValueError):
    """The message is safe to show and says what the document lacks."""


def kind_of(raw):
    return KIND.get(bytes(raw[:4]))


def _clean(text):
    return " ".join(str(text or "").replace("\u00ad", "").split())


def _same(text):
    """Compare wording without regard to case, line breaks or a footnote mark."""
    return re.sub(r"\s+", "", FOOTNOTE.sub("", _clean(text))).casefold()


# ---- document to blocks -----------------------------------------------------------------

def _word_blocks(raw):
    """Headings, paragraphs and tables in reading order."""
    try:
        with ZipFile(BytesIO(raw)) as z:
            parts = z.infolist()
            if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_EXPANDED or any(p.flag_bits & 1 for p in parts):
                raise DocumentRefused("The Word file is too large or is protected.")
            if any("vbaproject" in p.filename.lower() for p in parts):
                raise DocumentRefused("Save the document without macros (.docx) and try again.")
            xml = z.read("word/document.xml")
    except (BadZipFile, KeyError, RuntimeError, NotImplementedError) as exc:
        raise DocumentRefused("This is not a readable Word document (.docx).") from exc
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise DocumentRefused("This is not a readable Word document (.docx).")
    if re.search(rb"<w:(?:ins|del|moveFrom|moveTo)\s", xml):
        raise DocumentRefused("The document has tracked changes. Accept or reject them, save it, and try again.")
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    try:
        doc = Document(BytesIO(raw))
        blocks, cells = [], 0
        for el in doc.element.body.iterchildren():
            if el.tag.endswith("}p"):
                p = Paragraph(el, doc)
                text, style = _clean(p.text), p.style.name if p.style is not None else ""
                if text:
                    level = re.fullmatch(r"Heading (\d)", style or "")
                    blocks.append(("heading" if level else "text", text))
            elif el.tag.endswith("}tbl"):
                rows = [[_clean(c.text) for c in r.cells] for r in Table(el, doc).rows]
                cells += sum(map(len, rows))
                if cells > MAX_CELLS:
                    raise DocumentRefused("The document has too many table cells to read.")
                blocks.append(("table", rows))
    except DocumentRefused:
        raise
    except Exception as exc:                       # the parser raises many types on a malformed file
        raise DocumentRefused("This is not a readable Word document (.docx).") from exc
    return blocks


def _pdf_blocks(raw):
    """Tables come from ruled lines. The parser runs in its own limited process."""
    worker = Path(__file__).with_name("draft_pdf_worker.py")
    try:
        done = subprocess.run([sys.executable, "-I", str(worker)], input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=150)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DocumentRefused("The PDF took too long to read. Use the Word or JSON file.") from exc
    if done.returncode == 3:
        raise DocumentRefused("Reading a PDF needs the pdfplumber package. Install the requirements, or use the Word or JSON file.")
    if done.returncode or not done.stdout:
        raise DocumentRefused("This PDF cannot be read. It may be protected, scanned or damaged. Use the Word or JSON file.")
    return [tuple(b) for b in json.loads(done.stdout)]


# ---- blocks to protocol -----------------------------------------------------------------

def _sections(blocks):
    """Text under each numbered heading."""
    out, number = {}, None
    for kind, value in blocks:
        if kind == "heading":
            found = re.match(r"(\d+(?:\.\d+)*)\.?\s+(\S.*)", value)
            number = found[1] if found else None
            if found:
                out.setdefault(number, {"title": found[2], "text": []})
        elif kind == "text" and number:
            out[number]["text"].append(value)
    return out


def _tables(blocks, *head):
    want = [_same(h) for h in head]
    return [rows for kind, rows in blocks if kind == "table" and rows and [_same(c) for c in rows[0][:len(want)]] == want]


def _pairs(tables):
    return {_clean(r[0]).rstrip(":").strip().casefold(): _clean(r[1]) for rows in tables for r in rows[1:] if len(r) > 1}


def _stated(value):
    return value if value and not re.match(r"not (?:applicable|available|yet)\b", value, re.I) else None


def _rejoin(table, known):
    """A row cut by a page break is put back together only when the activity table has the joined name."""
    out = []
    for row in table:
        if out and _same(out[-1][0]) not in known and _same(f"{out[-1][0]} {row[0]}") in known and len(row) == len(out[-1]):
            out[-1] = [_clean(f"{a} {b}") for a, b in zip(out[-1], row)]
        else:
            out.append(row)
    return out


def _schedule(blocks, known=frozenset()):
    """Section 1.3: one or more tables with the same activities and different visits."""
    parts = [t for t in _tables(blocks, "Activity") if len(t) > 3 and any(_same(r[0]) == "epoch" for r in t[1:4])]
    if not parts:
        raise DocumentRefused("No schedule of activities was found. It needs a table that starts with Activity, with an Epoch row and a Day / window row.")
    visits, rows = [], []
    for n, table in enumerate(parts):
        table = _rejoin(table, known)
        head = table[0]
        last = len(head) - 1 if _same(head[-1]) == "section" else None
        columns = list(range(1, last if last else len(head)))
        epoch = next(r for r in table[1:4] if _same(r[0]) == "epoch")
        window = next((r for r in table[1:4] if _same(r[0]).startswith(("day", "window", "timing"))), None)
        if window is None:
            raise DocumentRefused("The schedule of activities has no Day / window row.")
        if any(len(r) != len(head) for r in table):
            raise DocumentRefused("A row of the schedule of activities does not have one cell per visit.")
        first = len(visits)
        visits += [{"code": head[c], "epoch": epoch[c], "window": window[c]} for c in columns]
        body = [r for r in table[1:] if r is not epoch and r is not window]
        if n and [_same(r[0]) for r in body] != [_same(r["raw"]) for r in rows]:
            raise DocumentRefused("The parts of the schedule of activities do not list the same activities in the same order.")
        for k, r in enumerate(body):
            if not n:
                rows.append({"raw": r[0], "section": r[last] if last else "", "marks": {}})
            rows[k]["marks"].update({first + i: r[c] for i, c in enumerate(columns) if r[c]})
    group, out = "", []
    for r in rows:
        if not r["marks"] and not r["section"]:
            group = r["raw"]
        else:
            out.append({**r, "group": group})
    if not visits or not out:
        raise DocumentRefused("The schedule of activities has no visits or no activities.")
    return visits, out


def _notes(texts):
    """'Notes: (a) ... (b) ...' Letters must follow the alphabet, so '(a positive test)' is not a note."""
    text = next((t for t in texts if re.match(r"Notes?\s*:", t)), "")
    out, at = {}, text.find("(a) ")
    for letter, after in zip("abcdefghijklmnopqrstuvwxyz", "bcdefghijklmnopqrstuvwxyz "):
        if at < 0:
            break
        end = text.find(f"({after}) ", at)
        out[letter] = text[at + 4:end if end > 0 else None].strip()
        at = end
    return out


def timing(text):
    """Study day and window from wording such as 'Day 29 ± 3 days'. Anything else keeps its words only."""
    text = _clean(text).replace("−", "-")
    span = RANGE.match(text)
    if span:
        first, final = int(span[1]), int(span[2])
        # There is no Day 0 in a schedule that counts Day -1, Day 1.
        width = final - first - (1 if first < 0 < final else 0)
        return (first, 0, width) if width >= 0 else (None, None, None)
    # "Any time between Day 2 and Day 20" has no planned day, so the text must start with one.
    day = DAY.match(text) or NOMINAL.search(text)
    if not day:
        return None, None, None
    uneven, even = UNEVEN.search(text), SPREAD.search(text)
    if uneven:
        times = 7 if uneven[3].lower() == "week" else 1
        return int(day[1]), int(uneven[1]) * times, int(uneven[2]) * times
    if even:
        n = int(even[1]) * (7 if even[2].lower() == "week" else 1)
        return int(day[1]), n, n
    return int(day[1]), None, None


def _ext(**values):
    return [{"url": EXT + k, "valueString": str(v)} for k, v in values.items() if v not in (None, "")]


def _coded(decode):
    return {"standardCode": {"decode": decode}} if decode else None


def _age(text):
    unit = {"year": "Year", "month": "Month", "week": "Week", "day": "Day"}
    amount = lambda n, u: {"value": int(n), "unit": _coded(unit[u.lower()])}
    both = re.match(r"(\d+)(?:\s*(year|month|week|day)s?)?\s*(?:to|-|–)\s*(\d+)\s*(year|month|week|day)s?\b", text or "", re.I)
    if both:
        return {"minValue": amount(both[1], both[2] or both[4]), "maxValue": amount(both[3], both[4])}
    least = re.match(r"(\d+)\s*(year|month|week|day)s?\s+(?:and|or)\s+older", text or "", re.I)
    return {"minValue": amount(least[1], least[2])} if least else None


def _split_concepts(text, known):
    """Concept names may hold commas, so names from the laboratory table are taken first."""
    text, out = _clean(text), []
    if text in ("", "-", "–", "—"):
        return out
    names = sorted(known, key=len, reverse=True)
    while text:
        name = next((n for n in names if re.match(re.escape(n) + r"\s*(?:,|$)", text, re.I)), None) or text.split(", ")[0]
        out.append(name)
        text = text[len(name):].lstrip(" ,")
    return out


def compile_protocol(blocks, source, digest):
    """Return the protocol and a report of what was read, checked and left open."""
    title, design_facts = _pairs(_tables(blocks, "Item", "Entry")), _pairs(_tables(blocks, "Characteristic", "Description"))
    study, version = title.get("sponsor protocol identifier"), title.get("version number")
    if not study or not version:
        raise DocumentRefused("The title page table needs a Sponsor Protocol Identifier and a Version Number.")
    sections, open_, checked = _sections(blocks), [], []
    named = [r for t in _tables(blocks, "USDM Activity ID", "Activity", "Biomedical concept(s)") for r in t[1:]]
    columns, rows = _schedule(blocks, {_same(r[1]) for r in named} if source == "PDF" else frozenset())

    # Visits: the identifier table and the schedule must tell the same story.
    listed = [r for t in _tables(blocks, "USDM Encounter ID", "Visit", "Window") for r in t[1:]]
    if listed:
        if len(listed) != len(columns) or any(_same(a[2]) != _same(c["window"]) for a, c in zip(listed, columns)):
            wrong = next((a[1] for a, c in zip(listed, columns) if _same(a[2]) != _same(c["window"])), None)
            raise DocumentRefused("The schedule of activities and the visit table (Section 12.4) disagree" +
                                  (f" at {wrong[:80]}." if wrong else f": {len(columns)} and {len(listed)} visits."))
        checked.append(f"{len(columns)} visits have the same timing in the schedule and in the visit table")
    elif source == "PDF":
        raise DocumentRefused(NEEDS_IDS)
    else:
        listed = [[f"ENC-{n:02}", c["code"], c["window"]] for n, c in enumerate(columns, 1)]
        open_.append("The document has no visit identifiers; they were numbered in schedule order")

    # Laboratory tests carry the specimen and unit a transfer needs.
    lab = {_same(r[1]): r for t in _tables(blocks, "Panel", "Parameter", "Specimen", "Reporting unit") for r in t[1:]}
    by_name, activity_rows, concepts, seen = {}, [], {}, set()
    for r in rows:
        if _same(r["raw"]) in by_name:
            raise DocumentRefused(f"The schedule lists {r['raw'][:80]} more than once.")
        by_name[_same(r["raw"])] = r
    if named:
        unknown = [r["raw"] for k, r in by_name.items() if k not in {_same(n[1]) for n in named}]
        if unknown:
            raise DocumentRefused(f"The schedule lists {unknown[0][:80]}, which the activity table (Section 12.4) does not.")
        checked.append(f"{len(rows)} scheduled activities are all in the activity table")
    elif source == "PDF":
        raise DocumentRefused(NEEDS_IDS)
    else:
        named = [[f"ACT-{n:02}", r["raw"], ""] for n, r in enumerate(rows, 1)]
        open_.append("The document has no activity identifiers or biomedical concepts; activities were numbered in schedule order")
    for ident, name, wanted in (r[:3] for r in named):
        row, ids = by_name.get(_same(name)), []
        for concept in _split_concepts(wanted, [r[1] for r in lab.values()]):
            key = _same(concept)
            if key not in concepts:
                test = lab.get(key)
                facts = _ext(panel=test[0], specimen=test[2], protocolUnit=test[3], fastingRequired=test[4] if len(test) > 4 else None) if test else []
                concepts[key] = {"id": f"BC-{len(concepts) + 1:02}", "name": concept, "label": concept, "synonyms": [], "properties": [], "extensionAttributes": facts}
            ids.append(concepts[key]["id"])
        if ident in seen:
            raise DocumentRefused(f"The activity identifier {ident[:40]} is used twice.")
        seen.add(ident)
        group = row["group"] if row else ""
        # The heading above the activity is the only place the document names a route.
        source_named = "Central laboratory (external)" if "central laboratory" in group.casefold() else None
        activity_rows.append({"id": ident, "name": FOOTNOTE.sub("", name), "label": FOOTNOTE.sub("", name), "biomedicalConceptIds": list(dict.fromkeys(ids)),
                              "extensionAttributes": _ext(category=group, dataSource=source_named, m11Section=row["section"] if row else None)})
    ids = {_same(r[1]): r[0] for r in named}
    odd = [f"{r['raw']}: {v}" for r in rows for v in r["marks"].values() if not MARK.fullmatch(v)]
    if odd:
        raise DocumentRefused(f"A schedule cell holds more than a mark ({odd[0][:120]}). Move the detail to a note, or use the JSON file.")

    # Epochs in the order they first appear in the design table, then in the schedule.
    schema = next((t for t in _tables(blocks, "Arm") if len(t) > 1 and len(t[0]) > 1 and all(_same(c).endswith("epoch") for c in t[0][1:])), None)
    epoch_names = [re.sub(r"\s*epoch$", "", c, flags=re.I) for c in schema[0][1:]] if schema else []
    for c in columns:
        if c["epoch"] and _same(c["epoch"]) not in map(_same, epoch_names):
            if schema:
                raise DocumentRefused(f"The schedule uses the epoch {c['epoch'][:60]}, which the trial schema (Section 1.2) does not.")
            epoch_names.append(c["epoch"])
    epoch_id = {_same(e): f"EPOCH-{n:02}" for n, e in enumerate(epoch_names, 1)}
    epochs = [{"id": epoch_id[_same(e)], "name": e, "label": e} for e in epoch_names]
    arms, elements, study_cells = [], {}, []
    for n, row in enumerate(schema[1:] if schema else [], 1):
        arms.append({"id": f"ARM-{n:02}", "name": row[0], "label": row[0]})
        for epoch, step in zip(epoch_names, row[1:]):
            if step:
                e = elements.setdefault((_same(epoch), _same(step)), {"id": f"EL-{len(elements) + 1:02}", "name": step, "label": step})
                study_cells.append({"id": f"CELL-{len(study_cells) + 1:02}", "armId": arms[-1]["id"], "epochId": epoch_id[_same(epoch)], "elementIds": [e["id"]]})
    planned = re.match(r"\d+", design_facts.get("number of arms") or "")
    if arms and planned:
        if int(planned[0]) != len(arms):
            raise DocumentRefused(f"The design table states {planned[0]} arms and the trial schema (Section 1.2) shows {len(arms)}.")
        checked.append(f"The design table and the trial schema have the same number of arms ({len(arms)})")
    if not schema:
        open_.append("No trial schema table was found, so arms and elements are missing")
    elif arms:
        open_.append("Rules that start and end each element are not in a table; the trial design leaves them blank")

    encounters, instances, timings = [], [], []
    for n, ((ident, visit, window), c) in enumerate(zip((r[:3] for r in listed), columns)):
        day, before, after = timing(window)
        tid = f"TIM-{ident}"
        encounters.append({"id": ident, "name": re.sub(r"^Visit [\w.]+\s*[–-]\s*", "", visit), "label": visit, "description": window, **({"scheduledAtId": tid} if day is not None else {}),
                           "extensionAttributes": _ext(nominalStudyDay=day)})
        if day is not None:
            timings.append({"id": tid, "label": visit, "relativeFromScheduledInstanceId": f"SAI-{ident}", "valueLabel": f"Day {day}",
                            "windowLower": f"P{before}D" if before is not None else None, "windowUpper": f"P{after}D" if after is not None else None, "windowLabel": window})
        instances.append({"id": f"SAI-{ident}", "label": visit, "encounterId": ident, "epochId": epoch_id.get(_same(c["epoch"])),
                          "activityIds": [ids[_same(r["raw"])] for r in rows if n in r["marks"]]})
        if day is None:
            open_.append(f"{visit}: no planned day ({window})")
    if len({e["id"] for e in encounters}) != len(encounters):
        raise DocumentRefused("A visit identifier is used twice.")

    # A schedule note applies to the activities that carry its letter.
    notes, conditions = _notes(sections.get("1.3", {}).get("text", [])), []
    for letter, text in notes.items():
        marked = [ids[_same(r["raw"])] for r in rows if (m := FOOTNOTE.search(r["raw"])) and m[1] == letter]
        if marked:
            conditions.append({"id": f"NOTE-{letter}", "name": f"Schedule note ({letter})", "label": f"Schedule note ({letter})", "text": text, "appliesToIds": marked})
        else:
            open_.append(f"Schedule note ({letter}) is not linked to a named activity")
    lost = sorted({m[1] for r in rows if (m := FOOTNOTE.search(r["raw"]))} - notes.keys())
    if lost:
        open_.append(f"No text was found for schedule note(s) {', '.join(lost)}")

    criteria, items = [], []
    for number, what in (("5.2", "Inclusion"), ("5.3", "Exclusion")):
        for text in sections.get(number, {}).get("text", []):
            found = CRITERION.match(text)
            if found:
                items.append({"id": f"ECI-{found[1]}", "name": found[1], "text": _clean(found[2])})
                criteria.append({"id": found[1], "name": found[1], "label": found[1], "identifier": found[1].replace("-", ""), "criterionItemId": f"ECI-{found[1]}",
                                 "category": {"decode": f"{what} Criteria"}})
        if not any(c["category"]["decode"].startswith(what) for c in criteria):
            open_.append(f"No numbered {what.lower()} criteria (such as {what[:2].upper()}-01) were found in Section {number}")
    if len({c["id"] for c in criteria}) != len(criteria):
        raise DocumentRefused("An eligibility criterion number is used twice.")

    for what in ("IN", "EX"):
        got = sorted(int(re.sub(r"\D", "", c["id"])) for c in criteria if c["id"].startswith(what))
        if got and got != list(range(1, len(got) + 1)):
            open_.append(f"The {what} criteria are not numbered 1 to {len(got)}; check that none was missed")

    # Objectives sit under 3.1, 3.2 and 3.3; the section number gives the level.
    texts, level_of = {}, {}
    for number, s in sections.items():
        level = LEVELS.get(number.split(".")[1]) if number.startswith("3.") else None
        for text in s["text"]:
            for what, ident, words in re.findall(r"(Objective|Endpoint) \(([A-Z]+-\d+)\):\s*(.*?)(?=\s*(?:Objective|Endpoint) \([A-Z]+-\d+\):|$)", text):
                texts.setdefault(ident, words.strip())
                level_of.setdefault(ident, level)
    objectives = {}
    for ident, end, words in (r[:3] for t in _tables(blocks, "Objective ID", "Endpoint ID", "Endpoint") for r in t[1:]):
        level = level_of.get(ident)
        o = objectives.setdefault(ident, {"id": ident, "name": ident, "text": texts.get(ident), "level": {"decode": f"{level} Objective"} if level else None, "endpoints": []})
        o["endpoints"].append({"id": end, "name": end, "text": words, "level": {"decode": f"{level} Endpoint"} if level else None, "extensionAttributes": []})
    if objectives:
        open_.append(f"The document does not link its {sum(len(o['endpoints']) for o in objectives.values())} endpoints to activities or visits")
    else:
        open_.append("No objective and endpoint table was found")

    number = re.search(r"\d[\d,\s]*", design_facts.get("number of participants") or "")
    blind = (design_facts.get("trial blind schema") or "").replace("-", " ").casefold()
    model = (design_facts.get("intervention model") or "").replace("-", " ").casefold()
    phase = re.match(r"Phase\s+(\d(?:\s*/\s*\d)?)", title.get("trial phase") or "", re.I)
    people = {"id": "POP-01", "name": "Trial population"}
    if number:
        people["plannedEnrollmentNumber"] = {"value": int(re.sub(r"\D", "", number[0]))}
    age = _age(design_facts.get("population age"))
    if age:
        people["plannedAge"] = age
    if _stated(design_facts.get("population type")):
        people["includesHealthySubjects"] = "healthy" in design_facts["population type"].casefold()
    disease = _stated(design_facts.get("population diagnosis or condition"))
    sponsor = _stated(title.get("sponsor name and address"))
    unrouted = sum(not any(a["url"] == EXT + "dataSource" for a in x["extensionAttributes"]) for x in activity_rows)
    if unrouted:
        open_.append(f"{unrouted} activities do not say whether data come from the site or a vendor")
    bare = sum(not any(a["url"].endswith("specimen") for a in c["extensionAttributes"]) for c in concepts.values())
    if bare:
        open_.append(f"{bare} concepts are named without their fields, codes or SDTM domain")
    design = {"id": "SD-01", "name": f"{study} Study Design", "activities": activity_rows, "encounters": encounters, "arms": arms, "epochs": epochs,
              "elements": list(elements.values()), "studyCells": study_cells, "eligibilityCriteria": criteria, "objectives": list(objectives.values()),
              "population": people, "scheduleTimelines": [{"id": "TL-MAIN", "name": "Schedule of Activities", "mainTimeline": True, "timings": timings, "instances": instances}],
              "studyPhase": _coded(PHASE.get(re.sub(r"\s", "", phase[1])) if phase else None),
              "blindingSchema": _coded(next((v for k, v in BLIND if blind.startswith(k)), None)),
              "model": _coded(next((v for k, v in MODEL.items() if model.startswith(k)), None)),
              "indications": [{"id": "IND-01", "name": disease}] if disease else []}
    titles = [{"id": f"TTL-{n}", "text": title[k], "type": {"decode": decode}} for n, (k, decode) in enumerate((
        ("full title", "Official Study Title"), ("short title", "Brief Study Title"), ("trial acronym", "Study Acronym")), 1) if _stated(title.get(k))]
    body = {"id": f"SV-{study}-{version}", "versionIdentifier": version, "studyIdentifiers": [{"id": "SI-01", "text": study}], "studyDesigns": [design], "titles": titles,
            "organizations": [{"id": "ORG-01", "name": sponsor.split(",")[0], "type": {"decode": "Clinical Study Sponsor"}}] if sponsor else [],
            "biomedicalConcepts": list(concepts.values()), "conditions": conditions, "eligibilityCriterionItems": items,
            "narrativeContentItems": [{"id": f"NCI-{k}", "name": f"Section {k}", "text": "\n".join(s["text"])} for k, s in sections.items() if s["text"]],
            "extensionAttributes": _ext(readFromDocument=source, documentSha256=digest),
            "notes": [{"id": f"READ-{n:02}", "text": t} for n, t in enumerate([*(f"{CHECKED}{t}" for t in checked), *(f"{OPEN}{t}" for t in open_)], 1)]}
    counts = {"visits": len(encounters), "activities": len(activity_rows), "scheduled assessments": sum(len(i["activityIds"]) for i in instances),
              "concepts": len(concepts), "arms": len(arms), "criteria": len(criteria), "endpoints": sum(len(o["endpoints"]) for o in objectives.values()), "schedule notes": len(conditions)}
    return ({"study": {"id": f"STUDY-{study}", "name": study, "versions": [body]}},
            {"source": source, "sha256": digest, "read": counts, "checked": checked, "open": open_})


def read_document(raw):
    """Bytes of a Word or PDF protocol to a protocol and its reading report."""
    source = kind_of(raw)
    if not source:
        raise DocumentRefused("Use a protocol as a Word document (.docx), a PDF or a USDM JSON file.")
    blocks = _word_blocks(raw) if source == "Word" else _pdf_blocks(raw)
    try:
        return compile_protocol(blocks, source, sha256(raw).hexdigest())
    except (IndexError, KeyError, StopIteration, TypeError) as exc:
        raise DocumentRefused("A protocol table does not have the expected columns.") from exc


def origin(document):
    """Where a protocol was read from and what was checked. None for a supplied JSON file."""
    version = document["study"]["versions"][0]
    found = {a.get("url"): a.get("valueString") for a in version.get("extensionAttributes") or [] if isinstance(a, dict)}
    source = found.get(EXT + "readFromDocument")
    if not source:
        return None
    texts = [str(n.get("text")) for n in version.get("notes") or [] if isinstance(n, dict)]
    return {"source": source, "sha256": found.get(EXT + "documentSha256"), "notes": texts}
