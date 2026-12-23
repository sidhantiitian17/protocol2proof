"""Automatic checks on a study draft, and its trial design as Dataset-JSON for an outside conformance tool.

These rules find broken links and values that cannot be right. They are not the CDISC conformance rules;
``core_check`` runs those with the published engine.
"""
from collections import Counter
from io import BytesIO
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .draft_design import DESIGN

PENDING = "PENDING"
COLUMNS = ("Rule", "Area", "What is checked", "Result", "Rows checked", "Problems", "Examples")
RESULTS = {"fix": "Fix", "look": "Look at", "pass": "Pass", "none": "Nothing to check"}
NUMBERS = {"TAETORD", "VISITNUM", "VISITDY", "TSSEQ"}
LABELS = {"STUDYID": "Study Identifier", "DOMAIN": "Domain Abbreviation", "ARMCD": "Planned Arm Code", "ARM": "Description of Planned Arm",
    "TAETORD": "Planned Order of Element within Arm", "ETCD": "Element Code", "ELEMENT": "Description of Element", "TABRANCH": "Branch",
    "TATRANS": "Transition Rule", "EPOCH": "Epoch", "TESTRL": "Rule for Start of Element", "TEENRL": "Rule for End of Element",
    "TEDUR": "Planned Duration of Element", "VISITNUM": "Visit Number", "VISIT": "Visit Name", "VISITDY": "Planned Study Day of Visit",
    "TVSTRL": "Visit Start Rule", "TVENRL": "Visit End Rule", "IETESTCD": "Incl/Excl Criterion Short Name", "IETEST": "Inclusion/Exclusion Criterion",
    "IECAT": "Inclusion/Exclusion Category", "TIVERS": "Protocol Criteria Versions", "TSSEQ": "Sequence Number",
    "TSPARMCD": "Trial Summary Parameter Short Name", "TSPARM": "Trial Summary Parameter", "TSVAL": "Parameter Value",
    "TSVAL1": "Parameter Value", "TSVAL2": "Parameter Value",
    "TSVALNF": "Parameter Null Flavor", "TSVALCD": "Parameter Value Code", "TSVCDREF": "Name of the Reference Terminology",
    "TSVCDVER": "Version of the Reference Terminology"}
PERMISSIBLE = {"TEDUR", "TVENRL", "TIVERS", "VISITDY", "TSVAL1", "TSVAL2", "TSVALNF"}
DATASETS = {"TA": "Trial Arms", "TE": "Trial Elements", "TV": "Trial Visits", "TI": "Trial Inclusion/Exclusion Criteria", "TS": "Trial Summary"}


def _repeats(rows, *columns):
    seen = Counter(tuple(r.get(c) for c in columns) for r in rows)
    return [" / ".join(map(str, k)) for k, n in seen.items() if n > 1]


def check(tables, known_variables, settings):
    """Run every rule. ``known_variables`` maps an SDTM domain to the variables the library defines for it."""
    t = {k: rows for k, (_, rows) in tables.items()}
    forms = {r["FormOID"] for r in t["Forms"]}
    fields = {(r["FormOID"], r["FieldOID"]) for r in t["Fields"]}
    folders = {r["FolderOID"]: r for r in t["Visits"]}
    out = []

    def rule(id_, area, what, rows, problems, level="fix"):
        problems = [str(p) for p in problems]
        result = level if problems else "none" if not rows else "pass"
        out.append(dict(zip(COLUMNS, (id_, area, what, RESULTS[result], len(rows), len(problems), "; ".join(p[:120] for p in problems[:5])))))

    long = lambda rows, column, limit, name: [r.get(name) for r in rows if len(str(r.get(column) or "")) > limit]
    # Forms, fields and schedule
    rule("FRM-1", "eCRF", "Each form appears once", t["Forms"], _repeats(t["Forms"], "FormOID"))
    rule("FRM-2", "eCRF", "Each field appears once in its form", t["Fields"], _repeats(t["Fields"], "FormOID", "FieldOID"))
    filled = {f for f, _ in fields}
    rule("FRM-3", "eCRF", "Each form has at least one field", t["Forms"], [r["FormName"] for r in t["Forms"] if r["FormOID"] not in filled], "look")
    lists = {r["CodelistID"] for r in t["Codelists"]}
    coded = [r for r in t["Fields"] if str(r.get("Data Type")).lower() == "codelist"]
    rule("FRM-4", "eCRF", "Each coded field has its codelist", coded, [r["FieldOID"] for r in coded if r.get("Codelist/Unit") not in lists])
    used = {f for r in t["Form_by_Visit"] for f in folders if r.get(f)}
    rule("COL-1", "Collation", "Each form is used at a visit or kept as a log", t["Form_by_Visit"],
         [r["FormName"] for r in t["Form_by_Visit"] if not r.get("LOGS") and not any(r.get(f) for f in folders)], "look")
    rule("COL-2", "Collation", "Each visit has at least one form", t["Visits"], [v["Visit"] for f, v in folders.items() if f not in used], "look")
    # Checks and reports
    rule("CHK-1", "Edit checks", "Each edit check points to a form in the build", t["EditChecks"],
         [r["Check ID"] for r in t["EditChecks"] if r["CRF Form OID"] not in forms and not str(r["Check ID"]).startswith("STUDY-")])
    study = [r for r in t["EditChecks"] if str(r["Check ID"]).startswith("STUDY-")]
    rule("CHK-2", "Edit checks", "The form and field for visit dates are known", study, [r["Check ID"] for r in study if PENDING in (r["CRF Form OID"], r["Target Field"])])
    results = {}
    for r in t["TestCases"]:
        results.setdefault(r["Check ID"], set()).add(r["Expected Result"])
    rule("CHK-3", "Edit checks", "Each edit check has test cases", t["EditChecks"], [r["Check ID"] for r in t["EditChecks"] if r["Check ID"] not in results], "look")
    # These are expected-outcome presence checks, not execution of case logic.
    dynamic = {r["Check ID"] for r in t["EditChecks"] if "dynamic" in
               str(r.get("Check Category / Type") or "").casefold()}
    derived = {r["Check ID"] for r in t["EditChecks"] if r.get("Check Category / Type") == "Derivation"}
    outcome_checks = set(results) | {r["Check ID"] for r in t["EditChecks"]}
    def cases_cover(k):
        got = {"Query" if r == "Soft query" else r for r in results.get(k,set())}      # a soft query is still a query
        if k in derived:                                                            # a calculation has a result, not a pass or fail
            return bool({str(r or "").strip() for r in got} - {"", "Query", "No query", "Not evaluated"})
        required = {"Shown","Hidden"} if k in dynamic or got & {"Shown","Hidden"} else {"Query","No query"}
        return required <= got
    rule("CHK-4", "Edit checks", "Cases cover both outcomes, or give the calculated value (listed, not executed)", sorted(outcome_checks),
         [k for k in sorted(outcome_checks) if not cases_cover(k)], "look")
    reports = {r["ReportID"] for r in t["ReviewReports"]}
    linked = [r for r in t["DMP_Items"] if r.get("ReportID")]
    rule("DMP-1", "Data management plan", "Each review item's report is in the report list", linked, [r["ItemID"] for r in linked if r["ReportID"] not in reports], "look")
    rule("END-1", "Endpoints", "Each endpoint has an activity and a form", t["Endpoints"],
         [r["Endpoint ID"] for r in t["Endpoints"] if not r["Activity IDs"] or not r["Forms"]])
    # SDTM variables chosen for fields
    chosen = [r for r in t["Fields"] if any(r.get(k) not in (None, "", PENDING)
              for k in ("SDTM Target Variable","SDTM Target Domain"))]
    def unknown_mapping(r):
        domain = r.get("SDTM Target Domain")
        value = r.get("SDTM Target Variable")
        names = set(re.split(r"[^A-Z0-9_]+", str(value or ""))) - {""}
        if value == PENDING:
            names.clear()
        return domain not in known_variables or not names or not names <= set(known_variables[domain])
    rule("SDT-1", "SDTM", "Mapping metadata is assessable against the selected library domain (advisory only)", chosen,
         [f"{r['FieldOID']}: {r.get('SDTM Target Domain')}.{r.get('SDTM Target Variable')}" for r in chosen if unknown_mapping(r)], "look")
    # Trial design
    ta, te, tv, ti, ts = (t[k] for k in DESIGN)
    codes = {r["ETCD"] for r in te}
    rule("TA-1", "Trial design", "Each element used in an arm is defined", ta, sorted({r["ETCD"] for r in ta} - codes))
    rule("TE-1", "Trial design", "Each defined element is used in an arm", te, sorted(codes - {r["ETCD"] for r in ta}), "look")
    orders = {}
    for r in ta:
        orders.setdefault(r["ARMCD"], []).append(r["TAETORD"])
    rule("TA-2", "Trial design", "Elements in each arm are numbered without gaps", ta, [a for a, n in orders.items() if sorted(n) != list(range(1, len(n) + 1))])
    rule("TV-1", "Trial design", "Each planned visit number and name appears once", tv, _repeats(tv, "VISITNUM", "ARMCD") + _repeats(tv, "VISIT", "ARMCD"))
    rule("TI-1", "Trial design", "Each criterion code appears once per version", ti, _repeats(ti, "IETESTCD", "TIVERS"))
    rule("TI-2", "Trial design", "Each criterion is marked inclusion or exclusion", ti, [r["IETESTCD"] for r in ti if r["IECAT"] not in ("INCLUSION", "EXCLUSION")])
    rule("TD-1", "Trial design", "Codes fit SDTM lengths (element and criterion 8, arm 20)", [*te, *ti, *ta],
         long(te, "ETCD", 8, "ETCD") + long(ti, "IETESTCD", 8, "IETESTCD") + sorted(set(long(ta, "ARMCD", 20, "ARMCD"))))
    rule("TD-2", "Trial design", "Text fits the 200 character limit", [*ti, *ts], long(ti, "IETEST", 200, "IETESTCD") + [p for c in ("TSVAL", "TSVAL1", "TSVAL2") for p in long(ts, c, 200, "TSPARMCD")])
    have = {r["TSPARMCD"] for r in ts}
    rule("TS-1", "Trial design", "Usual trial summary parameters are present", ts, [p for p in settings["trial_summary"] if p not in have], "look")
    # Vendor transfers
    names = {r["Visit"] for r in t["Visits"]}
    rule("DTA-1", "Vendor transfers", "Each vendor visit is a protocol visit", t["DTA_Visit_Map"], [r["SponsorVisit"] for r in t["DTA_Visit_Map"] if r["SponsorVisit"] not in names])
    codes = [r for r in t["DTA_Visit_Map"] if r["ProviderVisitCode"] != PENDING]
    rule("DTA-2", "Vendor transfers", "A vendor's visit codes are different from each other", codes, _repeats(codes, "DTAID", "ProviderVisitCode"))
    codes = [r for r in t["DTA_Concepts"] if r["VendorTestCode"] != PENDING]
    rule("DTA-3", "Vendor transfers", "A test code is used once for each specimen", codes, _repeats(codes, "DTAID", "Specimen", "VendorTestCode"))
    return out


def datasets(study, version, tables):
    """Trial design domains as Dataset-JSON 1.1, in a byte-stable ZIP."""
    buffer = BytesIO()
    # One length per variable across the datasets, as SDTM expects.
    length = {c: max([1, *(len(str(r.get(c) or "")) for name in DESIGN for r in tables[name][1])]) for columns in DESIGN.values() for c in columns}
    with ZipFile(buffer, "w", ZIP_DEFLATED) as z:
        for name, columns in DESIGN.items():
            domain, rows = name.removeprefix("SDTM_"), tables[name][1]
            if not rows:
                continue
            # Only a permissible variable may be left out when it has no value.
            keep = [c for c in columns if c not in PERMISSIBLE or any(r.get(c) is not None for r in rows)]
            body = {"datasetJSONCreationDateTime": "1970-01-01T00:00:00", "datasetJSONVersion": "1.1.0", "studyOID": study,
                    "metaDataVersionOID": f"MDV.{version}", "itemGroupOID": f"IG.{domain}", "records": len(rows), "name": domain, "label": DATASETS[domain],
                    "columns": [{"itemOID": f"IT.{domain}.{c}", "name": c, "label": LABELS[c], "dataType": "integer"} if c in NUMBERS else
                                {"itemOID": f"IT.{domain}.{c}", "name": c, "label": LABELS[c], "dataType": "string",
                                 "length": length[c]} for c in keep],
                    "rows": [[r.get(c) if c in NUMBERS else "" if r.get(c) is None else str(r[c]) for c in keep] for r in rows]}
            info = ZipInfo(f"{domain.lower()}.json", (1980, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, json.dumps(body, ensure_ascii=False))
    return buffer.getvalue()
