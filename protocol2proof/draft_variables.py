"""Propose CDASH and SDTM variables for the fields of a new form.

The question's wording and type pick a standard suffix; the form's domain gives the prefix. A result in a Findings
domain goes to --ORRES and still needs a test code. Anything without a standard home is proposed as a
supplemental qualifier. Nothing is proposed when the form has no domain. A person approves the proposals with the form.
"""
import re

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


# ---- checks and metadata that a new form brings with it --------------------------------------

LABELS = {"ORRES": "Result or Finding in Original Units", "STAT": "Completion Status", "REASND": "Reason Not Done", "DTC": "Date/Time of Collection", "STDTC": "Start Date/Time",
          "ENDTC": "End Date/Time", "ENRTPT": "End Relative to Reference Time Point", "SER": "Serious Event", "OUT": "Outcome", "SEV": "Severity", "ACN": "Action Taken with Study Treatment",
          "OCCUR": "Occurrence", "TERM": "Reported Term", "CAT": "Category", "TRT": "Name of Treatment", "CLAS": "Class", "DOSTOT": "Total Daily Dose", "DOSE": "Dose", "DOSU": "Dose Units",
          "DOSFRQ": "Dosing Frequency per Interval", "INDC": "Indication", "LOC": "Location", "LAT": "Laterality", "METHOD": "Method of Test or Examination", "EVAL": "Evaluator"}


def form_checks(form, fields):
    """Checks a new form's own wording supports: no future dates, and limits printed in the question."""
    out = []
    for f in fields:
        question, kind = f["Question Text"], str(f.get("Data Type")).lower()
        limits = re.search(r"\((-?\d+(?:\.\d+)?)\s?[–-]\s?(\d+(?:\.\d+)?)\)", question)
        if kind in ("date", "datetime"):
            logic, message, category = f"{question} must not be in the future.", f"{question} is in the future. Please verify the date.", "Date plausibility"
        elif limits and kind in ("integer", "decimal", "float"):
            logic = f"{question} should be between {limits[1]} and {limits[2]}."
            message, category = f"{question} is outside {limits[1]} to {limits[2]}. Please verify the value.", "Range"
        else:
            continue
        out.append({"Check ID": f"STUDY-{form['FormOID']}-{len(out) + 1:02}", "Library Level": "Study", "Version": "1.0",
            "CDISC Domain / CRF": f"{form.get('Primary SDTM Domain')} ({form['FormName']})", "CRF Form OID": form["FormOID"], "Target Field": f["FieldOID"],
            "Target CDASH Variable": f.get("CDASH Variable"), "Check Category / Type": category, "Condition / Logic (Plain English)": logic, "Action / Severity": "Query",
            "Query / Message Text": message, "Classification": "New", "Review State": form.get("Review State"), "Source Activity IDs": form.get("Source Activity IDs")})
    return out


def metadata(tables, library):
    """SDTM datasets and variables used by new fields that the library does not describe yet."""
    known = {(r["Domain"], r["Variable"]) for r in library["variables"][1]}
    described = {r["Dataset"] for r in library["datasets"][1]}
    have = {r["Dataset"] for r in tables["SDTM_Datasets"][1]}
    variables, domains = {}, {}
    for f in tables["Fields"][1]:
        domain, variable = f.get("SDTM Target Domain"), f.get("SDTM Target Variable")
        if f.get("Classification") != "New" or PENDING in (domain, variable) or not domain:
            continue
        domains.setdefault(domain, set()).add(f["FormOID"])
        if (domain, variable) not in known:
            variables.setdefault((domain, variable), []).append(f"{f['FormOID']}.{f['FieldOID']}")
    datasets = [r for r in library["datasets"][1] if r["Dataset"] in domains and r["Dataset"] not in have]
    datasets += [{"Dataset": d, "Description": f"Supplemental Qualifiers for {d[4:]}" if d.startswith("SUPP") else "Not in the library; confirm its metadata", "LibraryLevel": "Study",
                  "Standard": "Used by " + ", ".join(sorted(forms))} for d, forms in sorted(domains.items()) if d not in described and d not in have]
    rows = [{"Domain": d, "Variable": v, "Label / Description": LABELS.get(v.removeprefix(d), "Data Value" if v == "QVAL" else "To confirm"),
             "Origin / Source / Method / Comment": "Collected | CRF: " + ", ".join(fields), "LibraryLevel": "Study", "Selected Because": "collected on a new form"}
            for (d, v), fields in sorted(variables.items())]
    # One value-level row for each test, as the library does with its Where Condition column.
    rows += [{"Domain": f["SDTM Target Domain"], "Variable": f["SDTM Target Variable"], "Label / Description": f["Question Text"], "Type": f.get("Data Type"),
              "Where Condition": f'{f["SDTM Target Domain"]}TESTCD = "{f["SDTM Test Code"]}"' if f["SDTM Test Code"] != PENDING else f'{f["SDTM Target Domain"]}TEST = "{f["Question Text"]}"',
              "Origin / Source / Method / Comment": f"Collected | CRF: {f['FormOID']}.{f['FieldOID']}", "LibraryLevel": "Study", "Selected Because": "test on a new form"}
             for f in tables["Fields"][1] if f.get("Classification") == "New" and f.get("SDTM Test Code") and str(f["SDTM Target Variable"]).endswith("ORRES")]
    return {**tables, "SDTM_Datasets": (tables["SDTM_Datasets"][0], [*tables["SDTM_Datasets"][1], *datasets]),
            "SDTM_Variables": (tables["SDTM_Variables"][0], [*tables["SDTM_Variables"][1], *rows])}


# ---- is a new form worth adding to the library --------------------------------------------

INSTRUMENTS = {"QS", "FT", "RS"}


def _words(name):
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", name.lower())} - {"of", "and", "the", "a", "in", "for", "or", "status", "score",
                                                                                                          "assessment", "total", "event", "scores"}


def candidate(name, domain, proposals, elsewhere):
    """Yes, Consider or No, with the reason. ``elsewhere`` holds (study, new form name) from other studies."""
    mine = _words(name)
    shared = sorted({s for s, other in elsewhere if mine and _words(other) and len(mine & _words(other)) / len(mine | _words(other)) >= .5})
    if shared:
        return "Yes", "A similar new form is needed in " + ", ".join(shared)
    if domain in INSTRUMENTS:
        return "Consider", "A published scale or test that other studies could reuse"
    return "No", "No other study here needs it" + (" and some fields have no standard variable" if any(not p["standard"] for p in proposals) else "")
