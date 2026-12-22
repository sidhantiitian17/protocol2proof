"""A small invented library and two invented studies, so the workspace can be tried without a participant kit.

Every name, code and number here was made up for this file. None of it comes from supplied material.
"""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook

STUDY, OTHER = "DEMO-101", "DEMO-202"
PREFIX = "Protocols/Protocols/NEST3.0_Digital_Protocols/"
EXT = "https://nest3.0/usdm-ext/"
FORMS = [  # FormOID, name, domain, log, description, keywords, questions (field, question, type, codelist, SDTM variable)
    ("AEF", "Adverse Events", "AE", "Yes", "Unwanted medical events", "adverse event", [("AETERM", "What is the adverse event?", "text", None, "AETERM"), ("AESTDAT", "What is the start date?", "date", None, "AESTDTC"), ("AESER", "Was the event serious?", "codelist", "YN", "AESER")]),
    ("CMF", "Concomitant Medications", "CM", "Yes", "Other medicines", "medication", [("CMTRT", "What is the medication name?", "text", None, "CMTRT"), ("CMSTDAT", "What is the start date?", "date", None, "CMSTDTC")]),
    ("LBS", "Laboratory Sample Collection", "LB", "No", "Blood or urine sample taken", "sample", [("LBPERF", "Was a sample collected?", "codelist", "YN", "LBSTAT"), ("LBDAT", "What is the date of collection?", "date", None, "LBDTC"), ("LBTIM", "What is the time of collection?", "time", None, "LBDTC")]),
    ("EXF", "Study Treatment Administration", "EX", "Yes", "Dose given", "dose", [("EXDOSE", "What is the dose?", "float", None, "EXDOSE"), ("EXSTDAT", "What is the date of dose?", "date", None, "EXSTDTC")]),
    ("DAF", "Study Treatment Accountability", "DA", "Yes", "Units returned", "returned", [("DADAT", "What is the date of return?", "date", None, "DADTC"), ("DARET", "How many units were returned?", "integer", None, "DAORRES")]),
    ("DMOD", "Dose Modification", "EX", "Yes", "Dose changed", "change", [("DMODDAT", "What is the date of change?", "date", None, "EXSTDTC")]),
    ("TCYC", "Treatment Cycle", "EX", "No", "Cycle of treatment", "cycle", [("TCYCDAT", "What is the cycle start date?", "date", None, "EXSTDTC")]),
    ("RADA", "Radioligand Administration", "EX", "No", "Radioactive dose", "radioligand", [("RADADAT", "What is the date of administration?", "date", None, "EXSTDTC")]),
    ("COMP", "Treatment Compliance", "DA", "No", "Doses taken as planned", "adherence", [("COMPPCT", "What percentage of doses was taken?", "float", None, "DAORRES")]),
    ("ELIG", "Eligibility Criteria", "IE", "No", "Entry criteria met", "eligibility", [("IEYN", "Were all criteria met?", "codelist", "YN", "IEORRES")]),
    ("VITS", "Vital Signs", "VS", "No", "Blood pressure and pulse", "vital signs", [("VSDAT", "What is the date of measurement?", "date", None, "VSDTC"), ("SYSBP", "What is the systolic blood pressure?", "integer", None, "VSORRES"), ("DIABP", "What is the diastolic blood pressure?", "integer", None, "VSORRES")]),
    ("GRIP", "Grip Strength", "MK", "No", "Hand grip measured with a device", "grip", [("GRIPPERF", "Was grip strength measured?", "codelist", "YN", "MKSTAT"), ("GRIPVAL", "What is the grip strength result?", "float", None, "MKORRES")]),
    ("RANDF", "Randomisation", "DS", "No", "Treatment group assigned", "randomisation", [("RANDDAT", "What is the date of randomisation?", "date", None, "DSSTDTC"), ("RANDNO", "What is the randomisation number?", "text", None, "DSREFID")]),
    ("SUBJV", "Subject Visit", "SV", "Yes", "Visit dates", "attendance", [("SVDAT", "What is the date of visit?", "date", None, "SVSTDTC")]),
]
CHECKS = [("CK-01", "GRIP", "GRIPVAL", "Range", "Grip strength should be between 0 and 90.5 kg."), ("CK-02", "VITS", "SYSBP", "Within-form consistency", "Systolic blood pressure must be greater than diastolic blood pressure."),
          ("CK-03", "VITS", "VSDAT", "Date plausibility", "Date of measurement must not be in the future."), ("CK-04", "AEF", "AETERM", "Duplicate record", "Two AE records have the same term and start date."),
          ("CK-05", "LBS", "LBDAT", "Required if", "Collection date is required when a sample was collected. (Condition: Collected = Yes.)"), ("CK-06", "GRIP", "GRIPVAL", "Cross-form consistency", "Grip strength result should agree with the hand the participant normally uses.")]


def _book(**sheets):
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for r in rows:
            sheet.append(r)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def library():
    variables = {(f[2], v): (q, code, f"{f[0]}.{o}") for f in FORMS for o, q, _, code, v in f[6]}
    return {
        "eCRF_Specification": _book(
            Forms=[["FormOID", "FormName", "Primary SDTM Domain", "LibraryLevel", "IsLog", "Description", "Keywords", "Version"], *[[f[0], f[1], f[2], "Global", *f[3:6], "1.0"] for f in FORMS]],
            Fields=[["FormOID", "FieldOID", "Question Text", "Short Question Text", "CDASH Variable", "Data Type", "Codelist/Unit", "SDTM Target Domain", "SDTM Target Variable", "LibraryLevel", "Version"],
                    *[[f[0], o, q, q, o if o.startswith(f[2]) else None, kind, code, f[2], v, "Global", "1.0"] for f in FORMS for o, q, kind, code, v in f[6]]],
            Codelists=[["CodelistID", "CodedValue", "Decode", "Order"], ["YN", "Y", "Yes", 1], ["YN", "N", "No", 2]]),
        "CDASH_Metadata": _book(Form_Templates=[["Template", "CDASH Variable", "Question Text"], *[[f[1], o, q] for f in FORMS for o, q, *_ in f[6] if o.startswith(f[2])]]),
        "Data_Transfer_Agreement": _book(**{
            "1_Study_Selection": [["DTAID", "Attribute", "Value"], ["V-LAB", "Study", "<STUDYID>, protocol <protocol version>"], ["V-LAB", "Agreement version", "<DTA version> of <date>"], ["V-IRT", "Study", "<STUDYID>, protocol <protocol version>"]],
            "2_DTA_Data_Type": [["DTAID", "Source / Data Type", "TypicalFrequency", "LibraryLevel"], ["V-LAB", "Central Laboratory", "Weekly", "Global"], ["V-IRT", "Randomisation and Supply (IRT)", "Daily", "Global"]],
            "3_Biomedical_Concepts": [["DTAID", "ConceptID", "ConceptName", "Specimen", "VendorTestCode", "ReportedUnit", "Dataset Specialization"], ["V-LAB", "L-CK", "Creatine kinase", "Serum", "CK", "U/L", 'LB: LBTESTCD = "CK"'],
                                      ["V-LAB", "L-CREA", "Creatinine", "Serum", "CREAT", "mg/dL", 'LB: LBTESTCD = "CREAT"'], ["V-IRT", "L-RAND", "Randomisation", "None", "RAND", None, "DS"]],
            "6_Transfer_Requirements": [["DTAID", "Attribute", "Value"], ["V-LAB", "Transfer frequency", "Weekly; cumulative"], ["V-LAB", "Format", "CSV with a header row"], ["V-LAB", "Vendor", "<Vendor name>"],
                                        ["V-IRT", "Transfer frequency", "Daily"], ["V-IRT", "Format", "CSV with a header row"], ["V-IRT", "Vendor", "<Vendor name>"]],
            "6a_Transfer_Variables": [["DTAID", "Variable", "Description"], ["V-LAB", "SAMPLEID", "Sample number"], ["V-LAB", "RESULT", "Reported result"], ["V-IRT", "RANDNO", "Randomisation number"]],
            "6b_Reconciliation": [["DTAID", "Rule", "Description"], ["V-LAB", "R1", "Every sample must match a collection record in EDC."], ["V-IRT", "R1", "Every randomised participant must have one record."]],
            "6c_Unit_Conversions": [["ConversionID", "Test Code", "Test", "Linked Concept ID"], ["C1", "CREAT", "Creatinine", "L-CREA"], ["C2", "MYO", "Myoglobin", None]]}),
        "Edit_Check_Specification": _book(EditChecks=[["Check ID", "Library Level", "Version", "CDISC Domain / CRF", "CRF Form OID", "Target Field", "Target CDASH Variable", "Check Category / Type", "Condition / Logic (Plain English)", "Action / Severity", "Query / Message Text"],
            *[[i, "Global", "1.0", f, f, o, None, kind, text, "Query", "Please check: " + text] for i, f, o, kind, text in CHECKS]]),
        "Data_Management_Plan": _book(DMP_Items=[["ItemID", "LibraryLevel", "Type", "PrimaryDomain", "Cross Form", "CrossDomains", "Data Review Check", "Additional considerations", "Threshold/Range", "Role", "Suggested frequency", "ReportID", "Version"],
            ["RV-01", "Global", "Manual Review", "MK", None, None, "Look for grip results that change sharply between visits.", None, None, "Clinical Data Manager", "Monthly", "RP-01", "1.0"],
            ["RV-02", "Global", "KRI", "AE", None, None, "Adverse events reported per participant, by site.", None, "Amber: below 50% of the study median", "Central Monitor", "Monthly", "RP-02", "1.0"],
            ["RV-03", "Global", "QTL", "ALL", None, None, "Participants with missing primary endpoint data.", None, "Limit set per study from protocol assumptions.", "Trial Lead", "Monthly", None, "1.0"],
            ["RV-04", "Global", "Manual Review", "LB", None, None, "List expected samples that were not collected.", None, None, "Clinical Data Manager", "Weekly", "RP-03", "1.0"]]),
        "Report_List": _book(ReviewReports=[["ReportID", "Report", "LibraryLevel", "Purpose", "Version"], ["RP-01", "Grip strength over time", "Global", "Spot unusual change", "1.0"], ["RP-02", "Adverse event rate by site", "Global", "Spot under-reporting", "1.0"], ["RP-03", "Missing samples", "Global", "Follow up with sites", "1.0"]]),
        "SDTM_Metadata": _book(Datasets=[["Dataset", "Description", "LibraryLevel"], *[[d, n, "Global"] for d, n in (("AE", "Adverse Events"), ("CM", "Concomitant Medications"), ("LB", "Laboratory"), ("EX", "Exposure"), ("DA", "Drug Accountability"),
                                                                              ("IE", "Eligibility"), ("DS", "Disposition"), ("VS", "Vital Signs"), ("MK", "Musculoskeletal"), ("SV", "Subject Visits"))]],
            Variables=[["Domain", "Variable", "Where Condition", "Label / Description", "Type", "Controlled Terminology", "Origin / Source / Method / Comment"], *[[d, v, None, q, "text", "CL." + code if code else None, "Collected | CRF: " + field] for (d, v), (q, code, field) in variables.items()]],
            Codelists=[["CodelistID", "Term (Submission Value)", "Decoded Value"], ["CL.YN", "Y", "Yes"], ["CL.YN", "N", "No"]]),
    }


# ---- studies ----------------------------------------------------------------------------

_ext = lambda **kv: [{"url": EXT + k, "valueString": v} for k, v in kv.items() if v]
_code = lambda decode: {"standardCode": {"code": "C17649", "decode": decode}}


def _study(study, version, title, visits, activities, concepts, endpoints, criteria, participants, arms, conditions=(), sections=()):
    """``activities`` rows: ID, name, category, source, section, concept IDs, visit IDs."""
    prop = lambda c, n, name, kind, codes: {"id": f"{c}-P{n}", "name": name, "datatype": kind, "responseCodes": [{"id": f"{c}-P{n}-{i}", "code": {"id": f"{c}-P{n}-{i}c", "code": x.upper(), "decode": x}} for i, x in enumerate(codes)]}
    text = lambda day, w: f"Day {day}" + (f" ± {w} days" if w else "")
    design = {"id": "SD-1", "encounters": [{"id": v, "label": label, "scheduledAtId": f"T-{v}", "description": text(day, w), "extensionAttributes": _ext(nominalStudyDay=str(day))} for v, label, day, w in visits],
        "activities": [{"id": i, "name": n, "biomedicalConceptIds": list(c), "extensionAttributes": _ext(category=cat, dataSource=src, m11Section=sec)} for i, n, cat, src, sec, c, _ in activities],
        "epochs": [{"id": "EPO-1", "name": "Screening"}, {"id": "EPO-2", "name": "Treatment"}], "arms": [{"id": f"ARM-{n}", "name": a} for n, a in enumerate(arms, 1)],
        "elements": [{"id": "EL-0", "name": "Screening", "transitionStartRule": {"text": "Informed consent"}, "transitionEndRule": {"text": "Randomisation"}}, *[{"id": f"EL-{n}", "name": a, "transitionStartRule": {"text": "First dose"}} for n, a in enumerate(arms, 1)]],
        "studyCells": [c for n in range(1, len(arms) + 1) for c in ({"armId": f"ARM-{n}", "epochId": "EPO-1", "elementIds": ["EL-0"]}, {"armId": f"ARM-{n}", "epochId": "EPO-2", "elementIds": [f"EL-{n}"]})],
        "population": {"plannedEnrollmentNumber": {"value": participants}, "plannedAge": {"minValue": {"value": 18, "unit": _code("Year")}, "maxValue": {"value": 75, "unit": _code("Year")}}, "plannedSex": [{"decode": "Female"}, {"decode": "Male"}], "includesHealthySubjects": False},
        "studyPhase": _code("Phase II Trial"), "blindingSchema": _code("Double Blind Study"), "model": {"code": "C17649", "decode": "Parallel Study"},
        "objectives": [{"id": f"OBJ-{n}", "text": objective, "level": {"decode": f"{level} Objective"}, "endpoints": [{"id": f"EP-{n}", "text": end, "level": {"decode": f"{level} Endpoint"},
                       "extensionAttributes": _ext(measuredByActivityIds=";".join(acts), assessedAtEncounterIds=";".join(at), analysisTimepoint=when)}]} for n, (level, objective, end, acts, at, when) in enumerate(endpoints, 1)],
        "eligibilityCriteria": [{"id": i, "name": i, "criterionItemId": "I-" + i, "category": {"decode": "Exclusion Criteria" if i.startswith("EX") else "Inclusion Criteria"}} for i, _ in criteria],
        "scheduleTimelines": [{"id": "TL", "timings": [{"id": f"T-{v}", "windowLower": f"P{w}D", "windowUpper": f"P{w}D"} for v, _, _, w in visits],
                               "instances": [{"id": f"S-{v}", "encounterId": v, "activityIds": [a[0] for a in activities if v in a[6]]} for v, *_ in visits]}]}
    ver = {"id": "V", "versionIdentifier": version, "studyIdentifiers": [{"id": "SI", "text": study}], "titles": [{"type": {"decode": "Official Study Title"}, "text": title}],
        "organizations": [{"id": "ORG-1", "name": "Example Sponsor", "type": {"decode": "Clinical Study Sponsor"}}], "studyDesigns": [design], "eligibilityCriterionItems": [{"id": "I-" + i, "text": t} for i, t in criteria],
        "narrativeContentItems": [{"id": "N-" + s, "name": s, "text": t} for s, t in sections], "conditions": [{"id": f"CO-{n}", "text": t, "appliesToIds": [a]} for n, (a, t) in enumerate(conditions, 1)],
        "biomedicalConcepts": [{"id": i, "name": n, "properties": [prop(i, k, *p) for k, p in enumerate(props, 1)], "extensionAttributes": _ext(targetSdtmDomain=d, **more)} for i, n, d, props, more in concepts]}
    return {"study": {"id": "S", "name": study, "versions": [ver], "documentedBy": [{"versions": [{"contents": [{"sectionNumber": s, "contentItemId": "N-" + s} for s, _ in sections]}]}]}}


_LAB = [("BC-CK", "Creatine kinase", "LB", [], {"proposedTestCode": "CK", "specimen": "Serum", "protocolUnit": "U/L", "panel": "Muscle"}),
        ("BC-CREA", "Creatinine", "LB", [], {"proposedTestCode": "CREAT", "specimen": "Serum", "protocolUnit": "umol/L", "panel": "Kidney"}),
        ("BC-MYO", "Myoglobin", "LB", [], {"proposedTestCode": "MYOGLB", "specimen": "Serum", "protocolUnit": "ng/mL", "panel": "Muscle"})]
_GRIP = ("BC-GRIP", "Grip strength", "MK", [("Was grip strength measured?", "string", ["Yes", "No"]), ("Grip strength result", "decimal", [])], {})
_FATIGUE = ("BC-FAT", "Daily fatigue scale", "QS", [("Date of completion", "date", []), ("Was the questionnaire completed", "string", ["Yes", "No"]), ("Tiredness right now (0–10)", "integer", []), ("Total score (0–40)", "integer", [])], {})


def protocol(version="1.0"):
    late = version == "2.0"
    visits = [("ENC-1", "Visit 1 – Screening", -7, 5), ("ENC-2", "Visit 2 – Day 1", 1, 0), ("ENC-3", "Visit 3 – Week 4", 29, 3), *([("ENC-35", "Visit 3A – Week 8", 57, 3)] if late else []), ("ENC-4", "Visit 4 – Week 12", 85, 5)]
    everywhere, treated = [v[0] for v in visits], [v[0] for v in visits[1:]]
    return _study(STUDY, version, "An invented trial of Compound A for hand weakness", visits, [
        ("ACT-01", "Inclusion / exclusion criteria review", "Eligibility", "EDC", "5.1", [], ["ENC-1"]), ("ACT-02", "Vital signs", "Safety", "Site / EDC", "8.3", [], everywhere),
        ("ACT-03", "Grip strength", "Efficacy", "Site / EDC", "8.1", ["BC-GRIP"], treated), ("ACT-04", "Daily fatigue scale", "Efficacy", "Site / EDC", "8.2", ["BC-FAT"], treated),
        ("ACT-05", "Muscle and kidney blood tests", "Laboratory", "Central laboratory (external)", "8.4", ["BC-CK", "BC-CREA", "BC-MYO"], ["ENC-1", *treated]), ("ACT-06", "Randomisation", "Treatment", "IRT (external)", "6.3", [], ["ENC-2"]),
        ("ACT-07", "Study treatment administration", "Treatment", "Site / EDC", "6.1", [], treated), ("ACT-08", "Adverse event assessment", "Safety", "Site / EDC", "8.5", [], treated),
        ("ACT-09", "Concomitant medications", "Safety", "Site / EDC", "6.9", [], everywhere)],
        [*_LAB, _GRIP, _FATIGUE], [("Primary", "To show that Compound A improves grip strength.", "Change from baseline in grip strength at Week 12.", ["ACT-03"], ["ENC-2", "ENC-4"], "Week 12"),
                                   ("Secondary", "To describe the effect on fatigue.", "Change from baseline in fatigue total score at Week 12.", ["ACT-04"], ["ENC-2", "ENC-4"], "Week 12")],
        [("IN-01", "Aged 18 to 75 years."), ("IN-02", "Grip strength below 25 kg in the weaker hand." if late else "Grip strength below 20 kg in the weaker hand."), ("EX-01", "Hand surgery in the last 6 months.")], 150 if late else 120, ["Compound A", "Placebo"],
        [("ACT-05", "The kidney test is repeated within 7 days when it is above the normal range.")])


def other_protocol():
    visits = [("ENC-1", "Visit 1 – Screening", -14, 5), ("ENC-2", "Visit 2 – Day 1", 1, 0), ("ENC-3", "Visit 3 – Month 6", 183, 14)]
    walk = ("BC-WALK", "Two-minute walk distance", "FT", [("Was the walk test performed", "string", ["Yes", "No"]), ("Date of test", "date", []), ("Distance walked", "decimal", [])], {})
    return _study(OTHER, "1.0", "An invented trial of Compound B for walking", visits, [
        ("ACT-01", "Inclusion / exclusion criteria review", "Eligibility", "EDC", "5.1", [], ["ENC-1"]), ("ACT-02", "Vital signs", "Safety", "Site / EDC", "8.3", [], ["ENC-1", "ENC-2", "ENC-3"]),
        ("ACT-03", "Two-minute walk distance", "Efficacy", "Site / EDC", "8.1", ["BC-WALK"], ["ENC-2", "ENC-3"]), ("ACT-04", "Daily fatigue scale", "Efficacy", "Site / EDC", "8.2", ["BC-FAT"], ["ENC-2", "ENC-3"]),
        ("ACT-05", "Adverse event assessment", "Safety", "Site / EDC", "8.5", [], ["ENC-2", "ENC-3"])], [walk, _FATIGUE],
        [("Primary", "To show that Compound B improves walking.", "Change from baseline in walk distance at Month 6.", ["ACT-03"], ["ENC-2", "ENC-3"], "Month 6")],
        [("IN-01", "Aged 18 to 75 years."), ("EX-01", "Needs a wheelchair.")], 80, ["Compound B"])


def write(path):
    path = Path(path)
    with ZipFile(path, "w") as z:
        for doc in (protocol("1.0"), protocol("2.0"), other_protocol()):
            ver = doc["study"]["versions"][0]
            z.writestr(f"{PREFIX}{doc['study']['name']}_USDM_v4_Protocol_V{ver['versionIdentifier']}.json", json.dumps(doc))
        for name, raw in library().items():
            z.writestr(f"Library/Library/Library_{name}.xlsx", raw)
    return path
