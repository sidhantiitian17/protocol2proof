"""Propose what a new form needs: CDASH and SDTM variables, test codes, edit checks and SDTM metadata.

A proposal is never a mapping. It is kept beside the open cell, says why it was made, and enters the cell only when a
person supplies the value. The question's wording and type pick a standard suffix; the domain declared in the protocol
gives the prefix. A question with no standard home is said to be one, not forced into a variable.
"""
import re
from collections import defaultdict

from .draft_new_forms import SDTM_PAIR

EVENTS = {"AE", "BE", "CE", "DS", "DV", "HO", "MH"}
INTERVENTIONS = {"AG", "CM", "EC", "EX", "ML", "PR", "SU"}
PENDING = "PENDING"
_ANY = EVENTS | INTERVENTIONS | {"*"}
F = {"*"}                                    # Findings and Findings About
OBJECT = r"test|examination|scan|sample|spot|assessment|assessed|questionnaire|survey"

# question pattern, answer types (None = any), domain classes, CDASH suffix, SDTM suffix
RULES = (
    (r"\breasons?\b.*\bnot (?:done|performed|completed|collected|tested|assessed)\b", None, _ANY, "REASND", "REASND"),
    (rf"^(?:was|were)\b.*\b(?:{OBJECT})\b.*\b(?:performed|done|collected|completed|assessed)\b|^(?:was|were)\b.*\bassessed$", {"codelist"}, F, "PERF", "STAT"),
    (r"\b(?:end|stop|discharge|resolution|last dose)\b", {"date", "datetime"}, _ANY, "ENDAT", "ENDTC"),
    (r"\b(?:end|stop)\b", {"time"}, _ANY, "ENTIM", "ENDTC"),
    (r"\b(?:onset|start|first|event|presentation|admission|diagnosis|implantation|injection|procedure|dose change|dose)\b", {"date", "datetime"},
     EVENTS | INTERVENTIONS, "STDAT", "STDTC"),
    (r"", {"date", "datetime"}, F, "DAT", "DTC"),
    (r"\b(?:assessment|review|completion|collection|contact|interview)\b", {"date", "datetime"}, EVENTS | INTERVENTIONS, "DAT", "DTC"),
    (r"", {"time"}, _ANY, "TIM", "DTC"),
    (r"\bongoing\b", {"codelist"}, EVENTS | INTERVENTIONS, "ONGO", "ENRTPT"),
    (r"\b(?:serious|SAE)\b", {"codelist"}, EVENTS, "SER", "SER"),
    (r"^outcome\b|\boutcome of\b", {"codelist"}, EVENTS, "OUT", "OUT"),
    (r"^(?:worst )?severity\b", {"codelist"}, EVENTS, "SEV", "SEV"),
    (r"^action taken with\b", {"codelist"}, {"AE", "CE"}, "ACN", "ACN"),
    (r"^(?:any\b|has\b.*\boccurred|did\b.*\boccur|does the participant have)", {"codelist"}, EVENTS | INTERVENTIONS, "OCCUR", "OCCUR"),
    (r"^(?:type of\b.*\bevent|main symptom|.*\bsymptom)$", None, EVENTS, "TERM", "TERM"),
    (r"\bcategory\b", {"codelist"}, EVENTS, "CAT", "CAT"),
    (r"\b(?:medicine|analgesic|therapy|medication|treatment|procedure|device) name\b|^(?:method of (?:suppression|androgen deprivation)|device type|type of .*support)$",
     None, INTERVENTIONS, "TRT", "TRT"),
    (r"\bclass\b", {"codelist"}, {"CM"}, "CLAS", "CLAS"),
    (r"\btotal daily dose\b", {"decimal", "integer", "float"}, INTERVENTIONS, "DOSTOT", "DOSTOT"),
    (r"^dose$|^dose per\b|^dose given\b", {"decimal", "integer", "float"}, INTERVENTIONS, "DOSE", "DOSE"),
    (r"\bdos(?:e|ing) (?:unit)\b", None, INTERVENTIONS, "DOSU", "DOSU"),
    (r"\bdosing (?:interval|frequency)\b", None, INTERVENTIONS, "DOSFRQ", "DOSFRQ"),
    (r"\b(?:indication|reason for)\b", None, INTERVENTIONS, "INDC", "INDC"),
    (r"\b(?:location|anatomical site|site of)\b", None, _ANY, "LOC", "LOC"),
    (r"^side$|\blaterality\b|^(?:eye|foot|breast|hand|limb) (?:examined|imaged|tested)$", {"codelist"}, _ANY, "LAT", "LAT"),
    (r"^nerve tested$|^(?:joint|region|body part) examined$", None, F, "LOC", "LOC"),
    (r"^(?:test |assessment )?(?:method|modality)\b|\bmethod of (?:examination|assessment|detection)\b|\bimaging modality\b|^mode of (?:assessment|completion)$|\bassessment method$",
     None, F, "METHOD", "METHOD"),
    (r"^role of (?:the )?(?:assessor|evaluator)$", None, F, "EVAL", "EVAL"),
)


COLUMNS = ("FormOID", "FormName", "FieldOID", "Question Text", "Data Type", "Proposed CDASH Variable", "Proposed SDTM Domain", "Proposed SDTM Variable",
           "Proposed Test Code", "Variable in library", "Basis", "Status", "Source Activity IDs")
METADATA = ("Domain", "Variable", "Where Condition", "Label / Description", "Type", "Controlled Terminology", "Origin / Source / Method / Comment", "In library", "Status")
FORMS = ("FormOID", "FormName", "Primary SDTM Domain", "Rationale", "Library candidate", "Why", "Source Activity IDs")
TO_CONFIRM = "Proposed; a data standards expert must confirm"
SMALL = frozenset("a an and by for from in of on or the to with if any at per status assessment form".split())


def _class(domain):
    return domain if domain in EVENTS | INTERVENTIONS else "*"


def propose(domain, fields):
    """One proposal for each (question, type): cdash, target domain, variable and a plain reason."""
    out, used = [], set()
    for question, kind in fields:
        kind = str(kind or "").lower()
        if not re.fullmatch(r"[A-Z]{2}", str(domain or "")):
            out.append({"cdash": PENDING, "domain": PENDING, "variable": PENDING, "basis": "Choose a domain for this form first", "standard": False})
            continue
        hit = next(((c, s) for pattern, kinds, classes, c, s in RULES if _class(domain) in classes and (kinds is None or kind in kinds)
                    and re.search(pattern, question, re.I) and c not in used), None)
        # The date and the time of one assessment share --DTC, but a second assessment date does not.
        if hit:
            used.add(hit[0])
            basis = "date and time parts share this variable" if hit[0].endswith("TIM") else "standard variable for this kind of question"
            out.append({"cdash": domain + hit[0], "domain": domain, "variable": domain + hit[1], "basis": basis, "standard": True})
        elif _class(domain) == "*":
            out.append({"cdash": domain + "ORRES", "domain": domain, "variable": domain + "ORRES", "standard": True,
                        "test": True, "basis": f"result of a test; {domain}TEST comes from the question"})
        else:
            out.append({"cdash": PENDING, "domain": "SUPP" + domain, "variable": "QVAL", "standard": False,
                        "basis": "no standard variable; supplemental qualifier, and its CDASH name becomes the QNAM"})
    return out


def short_code(name, taken=()):
    """A readable code from the words of a name. It is provisional and unique among ``taken``."""
    words = [w for w in re.findall(r"[A-Za-z0-9]+", re.sub(r"\([^)]*\)", " ", str(name))) if w.lower() not in SMALL] or ["Form"]
    stem = "".join(w[0] for w in words)[:5] if len(words) > 2 else "".join(w[:2] for w in words) if len(words) == 2 else words[0][:4]
    stem = re.sub(r"^[^A-Za-z]+", "", stem).upper() or "FORM"
    code, n = stem, 1
    while code in taken:
        n += 1
        code = f"{stem}{n}"
    return code


LABELS = {"ORRES": "Result or Finding in Original Units", "STAT": "Completion Status", "REASND": "Reason Not Done", "DTC": "Date/Time of Collection", "STDTC": "Start Date/Time",
          "ENDTC": "End Date/Time", "ENRTPT": "End Relative to Reference Time Point", "SER": "Serious Event", "OUT": "Outcome", "SEV": "Severity", "ACN": "Action Taken with Study Treatment",
          "OCCUR": "Occurrence", "TERM": "Reported Term", "CAT": "Category", "TRT": "Name of Treatment", "CLAS": "Class", "DOSTOT": "Total Daily Dose", "DOSE": "Dose", "DOSU": "Dose Units",
          "DOSFRQ": "Dosing Frequency per Interval", "INDC": "Indication", "LOC": "Location", "LAT": "Laterality", "METHOD": "Method of Test or Examination", "EVAL": "Evaluator"}



def new_fields(tables):
    out = defaultdict(list)
    for r in tables["Fields"][1]:
        if r.get("Classification") == "New":
            out[r["FormOID"]].append(r)
    return out


def proposals(tables, library):
    """One row for each field of each new form, with what the person has entered so far."""
    names = {r["FormOID"]: r["FormName"] for r in tables["Forms"][1]}
    known = {(r["Domain"], r["Variable"]) for r in library["variables"][1]}
    out, taken = [], {r["FormOID"] for r in library["forms"][1]}
    for oid, rows in new_fields(tables).items():
        code = short_code(names[oid], taken)
        taken.add(code)
        domain = rows[0].get("Source Domain Nomination")
        # A person's domain wins over the one declared in the protocol.
        chosen = {r.get(SDTM_PAIR[0]) for r in rows} - {None, "", PENDING}
        domain = next(iter(chosen)) if len(chosen) == 1 else domain
        for n, (r, p) in enumerate(zip(rows, propose(domain, [(r["Question Text"], r["Data Type"]) for r in rows])), 1):
            pair = p["domain"], p["variable"]
            given = tuple(r.get(k) for k in SDTM_PAIR)
            status = TO_CONFIRM if PENDING in given else "Entered as proposed" if given == pair else "Entered; differs from the proposal"
            out.append(dict(zip(COLUMNS, (oid, names[oid], r["FieldOID"], r["Question Text"], r["Data Type"], p["cdash"], *pair,
                f"{code[:6]}{n:02}" if p.get("test") else None, "Yes" if pair in known else "No", p["basis"], status, r.get("Source Activity IDs")))))
    return out


def fill(gaps, rows, tables):
    """Attach a proposal to the open cell it could fill. The cell itself stays open."""
    by_field = {(r["FormOID"], r["FieldOID"]): r for r in rows}
    column = {"CDASH Variable": "Proposed CDASH Variable", SDTM_PAIR[0]: "Proposed SDTM Domain", SDTM_PAIR[1]: "Proposed SDTM Variable"}
    codes = {(r["DTAID"], r["ConceptName"]): m[1] for r in tables["DTA_Concepts"][1]
             if (m := re.search(r": proposed ([A-Z][A-Z0-9]{0,7})$", str(r.get("Dataset Specialization"))))}
    for g in gaps:
        g["proposal"] = ""
        if g["table"] == "Fields":
            row = by_field.get(tuple(g["ident"]))
            value = row and row[column[g["column"]]]
            # The entry form takes one two-letter domain. A supplemental qualifier needs a person's own design.
            if row and value != PENDING and re.fullmatch("[A-Z]{2}", row["Proposed SDTM Domain"]):
                g["proposal"] = value
        elif g["table"] == "DTA_Concepts" and g["column"] == "VendorTestCode":
            g["proposal"] = codes.get(tuple(g["ident"][:2]), "")
    return gaps


def form_checks(tables, required):
    """Checks that a new form's own questions support: required answers, no future dates, and limits printed in the question."""
    names, out, count = {r["FormOID"]: r for r in tables["Forms"][1]}, [], 0
    for oid, rows in new_fields(tables).items():
        form = names[oid]
        def add(field, category, logic, message):
            nonlocal count
            count += 1
            out.append({"Check ID": f"STUDY-NF-{count:03}", "Library Level": "Study", "Version": "1.0", "CDISC Domain / CRF": f"{form.get('Primary SDTM Domain')} ({form['FormName']})",
                "CRF Form OID": oid, "Target Field": field["FieldOID"], "Target CDASH Variable": field.get("CDASH Variable"), "Check Category / Type": category,
                "Condition / Logic (Plain English)": logic, "Action / Severity": "Query", "Query / Message Text": message, "Applicability": "Proposed from the question; confirm with the form",
                "Classification": "New", "Review State": form.get("Review State"), "Source Activity IDs": form.get("Source Activity IDs")})
        needed = [f for f in rows if f["FieldOID"] in required]
        if needed:
            asked = "; ".join(f["Question Text"] for f in needed)
            add(needed[0], "Required", f"When {form['FormName']} is entered, each required question must be answered: {asked}.", "A required answer is missing. Please complete the form.")
        for f in rows:
            question, kind = f["Question Text"], str(f.get("Data Type")).lower()
            limits = re.search(r"\((-?\d+(?:\.\d+)?)\s?[–-]\s?(\d+(?:\.\d+)?)\)", question)
            if kind in ("date", "datetime"):
                add(f, "Date plausibility", f"{question} must not be in the future.", f"{question} is in the future. Please verify the date.")
            elif limits and kind in ("integer", "decimal", "float"):
                add(f, "Range", f"{question} should be between {limits[1]} and {limits[2]}.", f"{question} is outside {limits[1]} to {limits[2]}. Please verify the value.")
    return out


def required_cases(checks):
    return [case for c in checks if c["Check Category / Type"] == "Required" for case in (
        (c["Check ID"], "All answered", "Every required question has an answer", "No query"),
        (c["Check ID"], "One missing", "One required question is blank", "Query"))]


def metadata(rows, tables, library):
    """SDTM rows for collected new fields, one value-level row for each test."""
    known = {(r["Domain"], r["Variable"]): r for r in library["variables"][1] if not r.get("Where Condition")}
    fields = {(r["FormOID"], r["FieldOID"]): r for r in tables["Fields"][1]}
    out, seen = [], {}
    for r in rows:
        field = fields[r["FormOID"], r["FieldOID"]]
        given = tuple(field.get(k) for k in SDTM_PAIR)
        pair = (r["Proposed SDTM Domain"], r["Proposed SDTM Variable"]) if PENDING in given else given
        if PENDING in pair:
            continue
        test = r["Proposed Test Code"] if pair[1].endswith("ORRES") else None
        where = f'{pair[0]}TESTCD EQ "{test}"' if test else None
        origin = f"CRF: {r['FormOID']}.{r['FieldOID']}"
        if not test and pair in seen:
            seen[pair]["Origin / Source / Method / Comment"] += ", " + origin.removeprefix("CRF: ")
            continue
        row = dict(zip(METADATA, (*pair, where, r["Question Text"] if test else (known.get(pair) or {}).get("Label / Description") or
            LABELS.get(pair[1].removeprefix(pair[0]), "Data Value" if pair[1] == "QVAL" else "To confirm"), r["Data Type"], field.get("Codelist/Unit"), origin,
            "Yes" if pair in known else "No", r["Status"])))
        out.append(row)
        if not test:
            seen[pair] = row
    return out


# ---- is a new form worth adding to the library --------------------------------------------

INSTRUMENTS = {"QS", "FT", "RS"}


def _names(name):
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", str(name).lower())} - SMALL - {"score", "scores", "total", "event"}


def candidates(tables, lineage, elsewhere):
    """Say whether each new form could join the library, and why. ``elsewhere`` holds (study, name) from other studies."""
    why, rows = {r["FormOID"]: r["Rationale"] for r in lineage}, []
    for f in tables["Forms"][1]:
        if f.get("Classification") != "New":
            continue
        mine = _names(f["FormName"])
        shared = sorted({s for s, other in elsewhere if mine and _names(other) and len(mine & _names(other)) / len(mine | _names(other)) >= .6})
        answer = ("Yes", "Something similar is needed in " + ", ".join(shared)) if shared else \
            ("Consider", "A scale or test that other studies could reuse") if f.get("Primary SDTM Domain") in INSTRUMENTS else ("No", "No other open study needs it")
        rows.append(dict(zip(FORMS, (f["FormOID"], f["FormName"], f["Primary SDTM Domain"], why.get(f["FormOID"]), *answer, f["Source Activity IDs"]))))
    return rows


# ---- a library form that needs a study-specific change ------------------------------------

def _tokens(text):
    return frozenset(w for w in re.findall(r"[a-z0-9]+", str(text or "").casefold()) if w not in SMALL | {"was", "were", "is", "what", "did", "any", "this"})


def _close(a, b):
    return bool(a and b) and len(a & b) / len(a | b) >= .6


def differences(concepts, fields, codelists):
    """What the protocol asks for that the chosen library form does not hold, as plain sentences."""
    lists = defaultdict(set)
    for r in codelists:
        lists[r["CodelistID"]] |= {_tokens(r["CodedValue"]), _tokens(r.get("Decode"))}
    out = []
    for b in concepts:
        for p in b.get("properties", []):
            hits = [f for f in fields if _close(_tokens(p["name"]), _tokens(f.get("Question Text"))) or _close(_tokens(p["name"]), _tokens(f.get("Short Question Text")))]
            if not hits:
                out.append(f"Add a field: {p['name']}")
                continue
            exact = [f for f in hits if _tokens(p["name"]) in (_tokens(f.get("Question Text")), _tokens(f.get("Short Question Text")))]
            if len(exact) != 1:
                continue
            values = lists.get(exact[0].get("Codelist/Unit"))
            missing = [str(c["code"].get("decode") or c["code"].get("code")) for c in p.get("responseCodes") or []
                       if values and not {_tokens(c["code"].get("decode")), _tokens(c["code"].get("code"))} & values]
            if missing:
                out.append(f"Add choices to {p['name']}: {', '.join(missing)}")
    return list(dict.fromkeys(out))
