"""Compare a drafted form-by-visit list with a list a person made from the protocol.

  python -m protocol2proof.collation_score blank --protocol FILE --kit KIT.zip --out BLANK.xlsx
  python -m protocol2proof.collation_score score --reference FILLED.xlsx --draft DRAFT.xlsx [--details OUT.json]

``blank`` gives the person the visits, activities and library forms, with no suggestion in it.
``score`` counts cells. It reads two workbooks, changes neither, and tunes nothing. A result is called
independent only when the person states that they did not see the draft and that the study was not used
to build the tool. The statement is recorded, not verified.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from openpyxl import Workbook, load_workbook

from .blind_worksheet import _check_zip
from .export import _add_sheet

FIXED, TAIL = ("FormOID", "FormName"), ("LOGS", "Source Activity IDs")
SEEN = "Did you see the draft before finishing? (yes/no)"
USED = "Was this study used to build or adjust the tool? (yes/no)"
STATEMENT = ("Completed by", "Role", "Date", SEEN, USED)
PLACED = {"X", "CONDITIONAL", "MIXED"}


class ScoreRefused(ValueError):
    """The message is safe to show."""


def _open(raw, what):
    try:
        _check_zip(raw)
        return load_workbook(BytesIO(raw), data_only=True)
    except Exception as exc:                          # openpyxl raises many types on a malformed file
        raise ScoreRefused(f"The {what} is not a readable Excel file.") from exc


def _table(book, name, what):
    if name not in book.sheetnames:
        raise ScoreRefused(f"The {what} has no {name} sheet.")
    rows = book[name].iter_rows(values_only=True)
    head = [str(h).strip() if h is not None else None for h in next(rows, ())]
    return head, [dict(zip(head, r)) for r in rows if any(c is not None for c in r)]


def _activities(text):
    return frozenset(t for t in re.split(r"[;,\s]+", str(text or "")) if t)


def cells(book, what):
    """Each form with its activities and the visits it is placed at. Visits are known by their protocol ID."""
    _, visits = _table(book, "Visits", what)
    encounter = {str(v["FolderOID"]): str(v["USDM Encounter ID"]) for v in visits if v.get("FolderOID") and v.get("USDM Encounter ID")}
    head, rows = _table(book, "Form_by_Visit", what)
    if "FormOID" not in head or "Source Activity IDs" not in head:
        raise ScoreRefused(f"The Form_by_Visit sheet of the {what} needs FormOID and Source Activity IDs columns.")
    columns = {h: "LOGS" if h == "LOGS" else encounter[h] for h in head if h == "LOGS" or h in encounter}
    if set(encounter) - set(columns):
        raise ScoreRefused(f"The {what} lists visits that have no column: {', '.join(sorted(set(encounter) - set(columns))[:5])}.")
    out, seen = [], set()
    for r in rows:
        oid = str(r.get("FormOID") or "").strip()
        if not oid:
            continue
        marks = {place: str(r[h]).strip().upper() for h, place in columns.items() if r.get(h) not in (None, "")}
        odd = sorted(set(marks.values()) - PLACED - {"PENDING"})
        if odd:
            raise ScoreRefused(f"The {what} has a mark that is not X at form {oid}: {odd[0][:20]}.")
        identity = oid, _activities(r["Source Activity IDs"])
        if identity in seen:
            raise ScoreRefused(f"The {what} lists form {oid} twice for the same activities.")
        seen.add(identity)
        out.append({"form": oid, "name": str(r.get("FormName") or oid), "new": r.get("Classification") == "New" or oid.upper() == "NEW",
                    "activities": identity[1], "placed": {p for p, m in marks.items() if m in PLACED}, "withheld": {p for p, m in marks.items() if m == "PENDING"}})
    return out, set(encounter.values())


def score(reference, draft):
    """A library form matches by its ID. A new form has no agreed ID, so it matches by a shared protocol activity."""
    expected, there = cells(_open(reference, "reference list"), "reference list")
    drafted, here = cells(_open(draft, "draft"), "draft")
    if not expected:
        raise ScoreRefused("The reference list has no forms.")
    if there != here:
        raise ScoreRefused("The two files do not have the same visits. Check that they are for the same study and version.")
    library = {d["form"] for d in drafted if not d["new"]}
    used, misses, extras = set(), [], []
    tally = defaultdict(lambda: [0, 0, 0])            # expected, found, withheld
    taken = defaultdict(set)
    for e in expected:
        found, unsure = set(), set()
        for n, d in enumerate(drafted):
            if d["form"] == e["form"] or (d["new"] and e["form"] not in library and d["activities"] & e["activities"]):
                # Two reference rows may share one drafted form; each drafted cell counts once.
                found |= d["placed"] - taken[n]
                unsure |= d["withheld"]
                taken[n] |= d["placed"] & e["placed"]
                used.add(n)
        for place in sorted(e["placed"]):
            row = tally["LOGS" if place == "LOGS" else "Visits"]
            row[0] += 1
            if place in found:
                row[1] += 1
            else:
                row[2] += place in unsure
                misses.append({"form": e["form"], "name": e["name"], "at": place, "left open by the draft": place in unsure})
    for n, d in enumerate(drafted):
        extras += [{"form": d["form"], "name": d["name"], "at": p} for p in sorted(d["placed"] - taken[n])]
    total, hit, withheld = (sum(r[k] for r in tally.values()) for k in range(3))
    return {"expected": total, "found": hit, "missed": total - hit, "missed because left open": withheld, "extra": len(extras),
            "recall": round(hit / total, 4) if total else None, "precision": round(hit / (hit + len(extras)), 4) if hit + len(extras) else None,
            "by place": {k: {"expected": r[0], "found": r[1], "left open": r[2]} for k, r in sorted(tally.items())}}, misses, extras


def standing(reference):
    """What the person said about how the list was made."""
    book = _open(reference, "reference list")
    said = {str(r[0]).strip(): str(r[1]).strip() for r in book["Statement"].iter_rows(max_col=2, values_only=True) if r[0] and r[1]} if "Statement" in book.sheetnames else {}
    independent = bool(said.get("Completed by")) and said.get(SEEN, "").lower() == "no" and said.get(USED, "").lower() == "no"
    return {"result is": "independent, as stated by the person" if independent else "development data, not a measure of final accuracy",
            "statement": {k: said.get(k) for k in STATEMENT}}


def blank(document, plan, forms):
    """Visits, activities and library forms only. The person adds one row per form."""
    book = Workbook()
    book.remove(book.active)
    design = document["study"]["versions"][0]["studyDesigns"][0]
    version = document["study"]["versions"][0]
    _add_sheet(book, "README", ("Item", "Value"), [{"Item": k, "Value": v} for k, v in (
        ("Study", version["studyIdentifiers"][0]["text"]), ("Protocol version", version["versionIdentifier"]),
        ("Task", "Work from the protocol. On Form_by_Visit add one row per form and put X at each visit where it is collected. Use LOGS for an ongoing record."),
        ("FormOID", "Use an ID from Library_Forms. For a form the library does not have, write NEW and give it a name."),
        ("Source Activity IDs", "List the protocol activities the form serves, from Activities."),
        ("Before you start", "Do not open the draft. Fill in the Statement sheet when you finish."))])
    _add_sheet(book, "Statement", ("Item", "Answer"), [{"Item": k} for k in STATEMENT])
    _add_sheet(book, "Visits", tuple(plan[0]), plan)
    _add_sheet(book, "Form_by_Visit", (*FIXED, *(v["FolderOID"] for v in plan), *TAIL), [])
    _add_sheet(book, "Activities", ("Activity ID", "Activity"), [{"Activity ID": a["id"], "Activity": a["name"]} for a in design["activities"]])
    _add_sheet(book, "Library_Forms", FIXED, [{"FormOID": o, "FormName": forms[o]["name"]} for o in sorted(forms)])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _new_file(path, raw):
    try:
        with Path(path).open("xb") as f:
            f.write(raw)
    except FileExistsError as exc:
        raise ScoreRefused(f"{path} already exists.") from exc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m protocol2proof.collation_score", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    does = ap.add_subparsers(dest="does", required=True)
    b = does.add_parser("blank", help="make an empty list for a person to fill in")
    b.add_argument("--protocol", type=Path, required=True)
    b.add_argument("--kit", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    s = does.add_parser("score", help="compare a filled list with a draft")
    s.add_argument("--reference", type=Path, required=True)
    s.add_argument("--draft", type=Path, required=True)
    s.add_argument("--details", type=Path, help="also write each missed and extra cell to this new file")
    args = ap.parse_args(argv)
    try:
        if args.does == "blank":
            from .draft_document import kind_of, read_document
            from .draft_intake import read_protocol
            from .recall_dev import _Kit
            from .study_drafts import visits
            raw = args.protocol.read_bytes()
            document = read_document(raw)[0] if kind_of(raw) else read_protocol(raw)[0]
            _new_file(args.out, blank(document, visits(document), _Kit(args.kit).library()))
            print(f"Wrote {args.out}")
            return 0
        reference, draft = args.reference.read_bytes(), args.draft.read_bytes()
        result, misses, extras = score(reference, draft)
        report = {**standing(reference), **result, "reference sha256": sha256(reference).hexdigest(), "draft sha256": sha256(draft).hexdigest(),
                  "note": "Form placement only. This is not clinical review and does not check fields, codes or variables."}
        if args.details:
            _new_file(args.details, json.dumps({**report, "misses": misses, "extras": extras}, indent=2, ensure_ascii=False).encode())
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as exc:
        print(f"Not scored: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
