"""Study-level drafts read straight from the protocol: visit checks, trial design, endpoints and critical data."""
from datetime import date, timedelta
import json
import re

PENDING = "PENDING"
CASES = ("Check ID", "Case", "Input", "Expected Result")
ENDPOINTS = ("Endpoint ID", "Level", "Endpoint", "Timepoint", "Activity IDs", "Visits", "Forms")
DESIGN = {
    "SDTM_TA": ("STUDYID", "DOMAIN", "ARMCD", "ARM", "TAETORD", "ETCD", "ELEMENT", "TABRANCH", "TATRANS", "EPOCH"),
    "SDTM_TE": ("STUDYID", "DOMAIN", "ETCD", "ELEMENT", "TESTRL", "TEENRL", "TEDUR"),
    "SDTM_TV": ("STUDYID", "DOMAIN", "VISITNUM", "VISIT", "VISITDY", "ARMCD", "TVSTRL", "TVENRL"),
    "SDTM_TI": ("STUDYID", "DOMAIN", "IETESTCD", "IETEST", "IECAT", "TIVERS"),
    "SDTM_TS": ("STUDYID", "DOMAIN", "TSSEQ", "TSPARMCD", "TSPARM", "TSVAL", "TSVAL1", "TSVAL2", "TSVALNF", "TSVALCD", "TSVCDREF", "TSVCDVER"),
}
PLACEHOLDER = "C17649"


# ---- visit windows ----------------------------------------------------------------------

def shift(day, delta, has_day_zero):
    """Move along study days. Without a Day 0 the day before Day 1 is Day -1."""
    if has_day_zero or delta == 0:
        return day + delta
    line = lambda n: n if n < 0 else n - 1
    moved = line(day) + delta
    return moved if moved < 0 else moved + 1


def in_window(day, low, high):
    return None if day is None else low <= day <= high


def visit_checks(plan, tables, rules):
    """One check per visit with a fixed day, in the library's columns, with cases that can be run."""
    spec, zero = rules["visit_date"], any(v["TargetDay"] == 0 for v in plan)
    forms = [r for r in tables["forms"][1] if r.get("Primary SDTM Domain") == spec["domain"] and re.search(spec["form"], r["FormName"], re.I)]
    fields = [r for r in tables["fields"][1] if len(forms) == 1 and r["FormOID"] == forms[0]["FormOID"] and re.search(spec["question"], r["Question Text"], re.I)]
    form, field = (forms[0]["FormOID"], fields[0]["FieldOID"]) if len(fields) == 1 else (PENDING, PENDING)
    checks, cases = [], []
    for v in plan:
        if v.get("Type") not in {"Scheduled", "Repeating"} or None in (v["TargetDay"], v["WindowBefore(days)"], v["WindowAfter(days)"]):
            continue
        target = v["TargetDay"]
        low, high = shift(target, -v["WindowBefore(days)"], zero), shift(target, v["WindowAfter(days)"], zero)
        cid = f"STUDY-EC-{len(checks) + 1:03}"
        window = f"on Day {low}" if low == high else f"between Day {low} and Day {high}"
        note = " Applies to the first occurrence; later ones need their own rule." if v["Type"] == "Repeating" else ""
        checks.append({"Check ID": cid, "Library Level": "Study", "Version": "1.0", "CDISC Domain / CRF": "SV (Subject Visits)",
            "CRF Form OID": form, "Target Field": field, "Check Category / Type": "Visit window",
            "Condition / Logic (Plain English)": f"{v['Visit']} date must be {window}.{note}", "Action / Severity": "Query",
            "Query / Message Text": f"{v['Visit']} is outside the protocol window (Day {low} to Day {high}). Please verify the date.",
            "Classification": "New", "Source Activity IDs": v["USDM Encounter ID"]})
        for name, day in (("Target day", target), ("Earliest allowed", low), ("Latest allowed", high),
                          ("One day early", shift(low, -1, zero)), ("One day late", shift(high, 1, zero)), ("Date missing", None)):
            ok = in_window(day, low, high)
            cases.append(dict(zip(CASES, (cid, name, "No date" if day is None else f"Day {day}",
                                          "Not evaluated" if ok is None else "No query" if ok else "Query"))))
    return checks, cases


REQUIRED = re.compile(r"\b(?:required|must be (?:specified|answered|entered|described|provided|completed|given)|[Ss]pecify)\b")


def _wording(text, category, today):
    """Cases for one check, or None when its wording leaves the outcome open."""
    day = timedelta(1)
    if re.search(r"\bunless\b|\bexcept\b", text):
        return None
    atom = r"-?[0-9]{1,12}(?:\.[0-9]{1,12})?"
    subject = r"[A-Za-z][A-Za-z0-9 -]{0,100}?"
    outside = r"\b(?:if|when|while|until|then|and|or|not|no|never|except|unless|only|either|must|should|also|however)\b"
    limits = re.fullmatch(rf"({subject}) should be between ({atom}) and ({atom})(?: (kg|g|mg|cm|mm|mL|%))?\.", text)
    if limits and not re.search(outside, limits[1], re.I):
        from decimal import Decimal, localcontext
        left, right = limits.group(2, 3)
        depths = [len(bound.partition(".")[2]) for bound in (left, right)]
        # An integer is an exact endpoint on a decimal grid. Two different
        # explicit decimal scales do not identify one tested precision.
        if all(depths) and depths[0] != depths[1]:
            return None
        with localcontext() as context:
            context.prec = 32
            low, high = Decimal(left), Decimal(right)
            if low > high:
                return None
            precision = max(depths)
            step = Decimal(1).scaleb(-precision)
            show = lambda n: format(n, f".{precision}f")
            return [("Lowest allowed", left, "No query"), ("Highest allowed", right, "No query"),
                    ("Just below", show(low - step), "Query"), ("Just above", show(high + step), "Query")]
    future = re.fullmatch(rf"({subject}) must not be in the future\.", text)
    if (future and re.search(r"\bdate\b", future[1], re.I) and
        not re.search(outside + r"|\b(?:time|timestamp)\b", future[1], re.I)):
        return [("Entered today", f"{today} (today is {today})", "No query"),
                ("Dated tomorrow", f"{today + day} (today is {today})", "Query")]
    condition = re.search(r"\(Condition: (.+?)\.?\)\s*$", text)
    if condition and REQUIRED.search(text) and category == "Required if":
        c = condition[1]
        return [("Condition met, answered", f"{c}; field entered", "No query"), ("Condition met, blank", f"{c}; field blank", "Query"),
                ("Condition not met, blank", f"Not met: {c}; field blank", "No query")]
    shown = re.fullmatch(r"[^;]+? (?:is|are) shown(?: and required)? only when ([^;,]+?)\.?", text)
    if category == "Dynamic" and shown:
        return [("Condition met", shown[1], "Shown"), ("Condition not met", f"Not met: {shown[1]}", "Hidden")]
    blank = re.fullmatch(r"If ([^,;]+?) then ([^,;]+?) must be blank\.", text)
    if blank:
        return [("Left blank", f"{blank[1]}; {blank[2]} blank", "No query"), ("Filled in", f"{blank[1]}; {blank[2]} entered", "Query")]
    exists = re.fullmatch(r"If ([^,;]+?) then an? ([^,;]+?) record must exist\.", text)
    if exists:
        return [("Record exists", f"{exists[1]}; {exists[2]} record present", "No query"), ("No record", f"{exists[1]}; no {exists[2]} record", "Query")]
    order = re.fullmatch(r"([^,;]+?) must (not be before|be on or after|be before|not be after|be after) the ([^,;]+?)\.(?: Please verify\.)?", text)
    # Both sides must read as dates: "before the first dose" could also be a time or a visit.
    if order and all(re.search(r"\bdate\b", side, re.I) for side in order.group(1, 3)) and not re.search(r"\btime\b", text):
        first, rule, second = order.groups()
        same = "Query" if rule in ("be before", "be after") else "No query"
        late_ok = rule in ("not be before", "be on or after", "be after")
        case = lambda name, d, result: (name, f"{first}: {d}; {second}: {today}", result)
        return [case("Same day", today, same), case("One day before", today - day, "Query" if late_ok else "No query"),
                case("One day after", today + day, "No query" if late_ok else "Query")]
    size = re.fullmatch(r"([^,;]+?) must (be greater than or equal to|be greater than|not exceed) (?:the )?([^,;]+?)\.", text)
    if size:
        first, rule, second = size.groups()
        case = lambda name, how, result: (name, f"{first} {how} {second}", result)
        return [case("Higher", "above", "Query" if rule == "not exceed" else "No query"),
                case("Equal", "equal to", "Query" if rule == "be greater than" else "No query"),
                case("Lower", "below", "No query" if rule == "not exceed" else "Query")]
    twice = re.match(r"Two (.+? records?|records) (?:exist )?(?:for|have|with) the same ([^.]+)\.", text)
    if category == "Duplicate record" and twice:
        return [("One record", f"One record for this {twice[2]}", "No query"), ("Repeated record", f"Two {twice[1]} with the same {twice[2]}", "Query")]
    return None


def library_cases(checks, today=date(2026, 1, 15)):
    """Cases for library checks whose wording fixes the outcome. Others are counted, never guessed."""
    out, without = [], []
    for c in checks:
        rows = _wording(str(c.get("Condition / Logic (Plain English)") or "").strip(), c.get("Check Category / Type"), today)
        if rows is None:
            without.append(c["Check ID"])
        else:
            out += [dict(zip(CASES, (c["Check ID"], *r))) for r in rows]
    return out, without


def study_checks(tables, criteria=(), pending="PENDING"):
    """Checks the library cannot hold: each new field, forms that apply only on a condition, and the age limits."""
    forms = {r["FormOID"]: r for r in tables["Forms"][1]}
    number = max((int(r["Check ID"][-3:]) for r in tables["EditChecks"][1] if re.fullmatch(r"STUDY-EC-\d{3}", str(r["Check ID"]))), default=0)
    checks, cases = [], []

    def add(form, field, kind, rule, message, examples, *, variable=None, source=None, action="Query"):
        cid, row = f"STUDY-EC-{number + len(checks) + 1:03}", forms[form]
        checks.append({"Check ID": cid, "Library Level": "Study", "Version": "1.0",
            "CDISC Domain / CRF": f"{row.get('Primary SDTM Domain') or pending} ({row['FormName']})", "CRF Form OID": form, "Target Field": field,
            "Target CDASH Variable": variable, "Check Category / Type": kind, "Condition / Logic (Plain English)": rule, "Action / Severity": action,
            "Query / Message Text": message, "Classification": "New", "Review State": row["Review State"],
            "Source Activity IDs": source or row["Source Activity IDs"]})
        cases.extend({**dict(zip(CASES, (cid, *c))), "Review State": row["Review State"]} for c in examples)

    for r in tables["Fields"][1]:
        if r.get("Classification") != "New" or r["FormOID"] not in forms:
            continue
        name, form = str(r.get("Question Text") or "").strip().rstrip("?"), forms[r["FormOID"]]["FormName"]
        at = dict(variable=r.get("CDASH Variable"), source=r.get("Source Activity IDs"))
        optional = r.get("Core") == "Optional"                             # the protocol concept does not require an answer
        if str(r.get("Data Type")).lower() in ("date", "datetime"):
            add(r["FormOID"], r["FieldOID"], "Date plausibility", f"{name} ({form}) must {'' if optional else 'be present and must '}not be in the future.",
                f"{name} is {'' if optional else 'missing or '}in the future. Please verify the date.",
                [("Past date", "Yesterday", "No query"), ("Today", "Today", "No query"), ("Future date", "Tomorrow", "Query"), ("Blank", "No date", "No query" if optional else "Query")], **at)
        else:
            ask = "Soft query" if optional else "Query"
            add(r["FormOID"], r["FieldOID"], "Completeness" if optional else "Required if",
                f"{name} is {'expected but optional' if optional else 'required'} when the {form} form is completed.",
                f"{name} is missing. Please complete it or give the reason it was not done.",
                [("Answered", "Form completed, value entered", "No query"), ("Blank", "Form completed, no value", ask)], action=ask, **at)
    seen = {}
    for r in tables["Occurrences"][1]:
        seen.setdefault(r["FormOID"], []).append((r["Activity ID"], tuple(c.get("text") or "" for c in json.loads(r["Conditions"] or "[]"))))
    for form, found in seen.items():
        texts = sorted({t for _, conditions in found for t in conditions if t})
        if form in forms and texts and all(any(conditions) for _, conditions in found):
            add(form, None, "Dynamic", f"Show the {forms[form]['FormName']} form only when this applies: {' '.join(texts)}",
                f"The {forms[form]['FormName']} form does not match the protocol condition. Please verify.",
                [("Condition met", "Applies to the participant", "Shown"), ("Condition not met", "Does not apply", "Hidden")],
                source=", ".join(sorted({a for a, _ in found})), action="Show or hide form")
    ages = [(i, m) for i, text in criteria if (m := re.search(r"\baged (\d+) to (\d+) years\b", text or "", re.I))]
    fields = [r for r in tables["Fields"][1] if r.get("Primary SDTM Domain", forms.get(r["FormOID"], {}).get("Primary SDTM Domain")) == "DM"
              and re.match(r"what is the age\b.*\byears\b", str(r.get("Question Text")), re.I)]
    if len(ages) == len(fields) == 1:
        (source, m), r = ages[0], fields[0]
        low, high = int(m[1]), int(m[2])
        add(r["FormOID"], r["FieldOID"], "Range", f"Age must be from {low} to {high} years ({source}).",
            f"Age is outside the protocol limits ({low} to {high} years). Please verify eligibility.",
            [("Lowest allowed", f"{low} years", "No query"), ("Highest allowed", f"{high} years", "No query"),
             ("Too young", f"{low - 1} years", "Query"), ("Too old", f"{high + 1} years", "Query")], variable=r.get("CDASH Variable"), source=source)
    return checks, cases


# ---- SDTM trial design ------------------------------------------------------------------

def _code(identifier):
    return re.sub(r"[^A-Z0-9]", "", str(identifier).upper())


def _coded(value):
    value = (value or {}).get("standardCode", value) or {}
    real = value.get("code") not in (None, PLACEHOLDER)
    return dict(TSVAL=value.get("decode"), TSVALCD=value.get("code") if real else None,
                TSVCDREF=value.get("codeSystem") if real else None, TSVCDVER=value.get("codeSystemVersion") if real else None)


def _duration(q):
    if not q:
        return {"TSVAL": None}
    unit = str(_coded(q.get("unit")).get("TSVAL") or "").lower()
    letter = {"year": "Y", "month": "M", "week": "W", "day": "D"}.get(unit.rstrip("s"))
    value = q["value"]
    value = int(value) if float(value).is_integer() else value
    return {"TSVAL": f"P{value}{letter}"} if letter else {"TSVAL": f"{value} {unit}".strip()}


def _category(value):
    """INCLUSION or EXCLUSION from the protocol's own label, or its CDISC code (C25532, C25370). Anything else stays blank."""
    label = " ".join(str((value or {}).get("decode") or "").split()).upper()
    for name, code in (("INCLUSION", "C25532"), ("EXCLUSION", "C25370")):
        if label in {name, name + " CRITERION", name + " CRITERIA"} or (not label and (value or {}).get("code") == code):
            return name
    return None


def trial_design(version, design, plan, study_id):
    base = lambda domain, **kw: {"STUDYID": study_id, "DOMAIN": domain, **kw}
    epochs = {e["id"]: e for e in design.get("epochs", [])}
    elements = {e["id"]: e for e in design.get("elements", [])}
    order = {e["id"]: n for n, e in enumerate(design.get("epochs", []))}
    notes, ta, paths = [], [], {}
    rule = lambda e, side: (e.get(side) or {}).get("text")
    arms = {a["id"] for a in design.get("arms", [])}
    all_cells = design.get("studyCells", [])
    invalid = [c for c in all_cells if c.get("armId") not in arms or c.get("epochId") not in epochs
               or not c.get("elementIds") or any(x not in elements for x in c["elementIds"])]
    if invalid:
        notes.append("Unresolved study cell: trial arm paths withheld until source links are reviewed")
    for arm in design.get("arms", []):
        cells = [] if invalid else sorted((c for c in design.get("studyCells", []) if c["armId"] == arm["id"]), key=lambda c: order[c["epochId"]])
        paths[arm["id"]] = [(c["epochId"], e) for c in cells for e in c["elementIds"]]
    for arm in design.get("arms", []):
        for n, (epoch, element) in enumerate(paths[arm["id"]], 1):
            ta.append(base("TA", ARMCD=_code(arm["id"]), ARM=arm["name"], TAETORD=n, ETCD=_code(element), ELEMENT=elements[element]["name"],
                TABRANCH=None, EPOCH=str(epochs[epoch]["name"]).upper()))
    te = [base("TE", ETCD=_code(e["id"]), ELEMENT=e["name"], TESTRL=rule(e, "transitionStartRule"), TEENRL=rule(e, "transitionEndRule"))
          for e in design.get("elements", [])]
    tv = [base("TV", VISITNUM=n, VISIT=v["Visit"], VISITDY=v["TargetDay"] if v.get("Type") in {"Scheduled", "Repeating"} else None, TVSTRL=v["Timing (protocol)"]) for n, v in enumerate(plan, 1)]
    text = {c["id"]: c.get("text") for c in version.get("eligibilityCriterionItems", [])}
    ti = [base("TI", IETESTCD=_code(c.get("identifier") or c["name"]), IETEST=text.get(c.get("criterionItemId")),
               IECAT=_category(c.get("category")),
               TIVERS=version["versionIdentifier"]) for c in design.get("eligibilityCriteria", [])]
    ts = _summary(version, design, base)
    if any(len(str(r["IETEST"] or "")) > 200 for r in ti):
        notes.append(f"{sum(len(str(r['IETEST'] or '')) > 200 for r in ti)} eligibility texts exceed 200 characters and need a short form")
    if any(len(str(r.get("TSVAL2") or "")) > 200 for r in ts):
        notes.append("A trial summary value exceeds 600 characters and needs a shorter form")
    notes.append("Trial summary wording comes from the protocol; confirm it against controlled terminology submission values")
    if te:
        notes.append("Element durations are not in the protocol file and are left blank")
    return {"SDTM_TA": ta, "SDTM_TE": te, "SDTM_TV": tv, "SDTM_TI": ti, "SDTM_TS": ts}, notes


def split_text(text, limit=200, parts=3):
    """Long trial summary text continues in TSVAL1 and TSVAL2, broken between words. Any rest stays in the last part."""
    out, left = [], str(text)
    while len(left) > limit and len(out) < parts - 1:
        cut = left.rfind(" ", 0, limit + 1)
        cut = cut if cut > 0 else limit
        out.append(left[:cut].rstrip())
        left = left[cut:].lstrip()
    return {f"TSVAL{n or ''}": part for n, part in enumerate([*out, left])}


def _summary(version, design, base):
    """Only parameters the protocol states. Nothing is inferred from prose."""
    rows, pop = [], design.get("population") or {}

    def add(code, label, value):
        value = value if isinstance(value, dict) else {"TSVAL": value}
        if value.get("TSVAL") not in (None, "") or value.get("TSVALNF"):
            if value.get("TSVAL"):
                value = {**value, **split_text(value["TSVAL"])}
            rows.append(base("TS", TSSEQ=1 + sum(r["TSPARMCD"] == code for r in rows), TSPARMCD=code, TSPARM=label, **value))
    titles = {(t.get("type") or {}).get("decode"): t.get("text") for t in version.get("titles", [])}
    add("TITLE", "Trial Title", titles.get("Official Study Title"))
    for o in version.get("organizations", []):
        if "sponsor" in str((o.get("type") or {}).get("decode")).lower():
            add("SPONSOR", "Clinical Study Sponsor", o.get("label") or o.get("name"))
    for code, label, key in (("STYPE", "Study Type", "studyType"), ("TPHASE", "Trial Phase Classification", "studyPhase"),
                             ("TBLIND", "Trial Blinding Schema", "blindingSchema"), ("INTMODEL", "Intervention Model", "model")):
        if design.get(key):
            add(code, label, _coded(design[key]))
    for t in design.get("intentTypes") or []:
        add("TINDTP", "Trial Intent Type", _coded(t))
    for i in design.get("indications") or []:
        add("INDIC", "Trial Disease/Condition Indication", i.get("name"))
    if design.get("arms"):
        add("NARMS", "Planned Number of Arms", str(len(design["arms"])))
    if pop.get("plannedEnrollmentNumber"):
        add("PLANSUB", "Planned Number of Subjects", str(int(pop["plannedEnrollmentNumber"]["value"])))
    age = pop.get("plannedAge")
    if age:
        add("AGEMIN", "Planned Minimum Age of Subjects", _duration(age.get("minValue")))
        add("AGEMAX", "Planned Maximum Age of Subjects", _duration(age.get("maxValue")))
    sexes = {str(s.get("decode")).lower() for s in pop.get("plannedSex") or []}
    if sexes and sexes <= {"male","female"}:
        add("SEXPOP", "Sex of Participants", "BOTH" if {"male", "female"} <= sexes else "M" if sexes == {"male"} else "F")
    if isinstance(pop.get("includesHealthySubjects"), bool):
        add("HLTSUBJI", "Healthy Subject Indicator", "Y" if pop["includesHealthySubjects"] else "N")
    for o in design.get("objectives", []):
        level = str((o.get("level") or {}).get("decode")).lower()
        if "primary" in level:
            add("OBJPRIM", "Trial Primary Objective", o.get("text"))
        elif "secondary" in level:
            add("OBJSEC", "Trial Secondary Objective", o.get("text"))
        for e in o.get("endpoints", []):
            if "primary" in str((e.get("level") or {}).get("decode")).lower():
                add("OUTMSPRI", "Primary Outcome Measure", e.get("text"))
    return rows


# ---- endpoints --------------------------------------------------------------------------

def endpoints(design, ext, plan):
    split = lambda s: [x.strip() for x in str(s or "").split(";") if x.strip()]
    label = {v["USDM Encounter ID"]: v["Visit"] for v in plan}
    schedule = {(a,i.get("encounterId")) for t in design.get("scheduleTimelines",[]) for i in t.get("instances",[]) for a in i.get("activityIds",[])}
    out = []
    for o in design.get("objectives", []):
        for e in o.get("endpoints", []):
            info = ext(e)
            seen = split(info.get("assessedAtEncounterIds"))
            out.append({"Endpoint ID": e["id"], "Level": (e.get("level") or {}).get("decode"), "Endpoint": e.get("text"),
                        "Timepoint": info.get("analysisTimepoint"), "activities": split(info.get("measuredByActivityIds")),
                        "bound_activities": [a for a in split(info.get("measuredByActivityIds")) if seen and
                                         all(x in label and (a,x) in schedule for x in seen)],
                        "visits": [label.get(x, x) for x in seen]})
    return out


def endpoint_rows(items, forms_by_activity):
    return [{**{k: e[k] for k in ("Endpoint ID", "Level", "Endpoint", "Timepoint")}, "Activity IDs": ", ".join(e["activities"]),
             "Visits": ", ".join(e["visits"]), "Forms": ", ".join(_forms(e, forms_by_activity))} for e in items]


def _forms(endpoint, forms_by_activity):
    return sorted({f for a in endpoint["activities"] for f in forms_by_activity.get(a, ())})


PRIMARY = re.compile(r"\bprimary (?:and key secondary )?(?:endpoint|visit|time ?point)|\befficacy endpoint", re.I)


def is_primary(level):
    return str(level).strip().lower() in {"primary", "primary endpoint"}


def endpoint_links(tables):
    """The endpoints each review item and report depends on: {(table, id): [endpoint ids]}.

    A study item names its endpoint. A library item is linked only when its own wording is about the primary
    endpoint and its domain holds a form that measures it. "Key secondary" is not resolved: the protocol does
    not say which secondary endpoints are key.
    """
    ends = [r for r in tables["Endpoints"][1] if is_primary(r["Level"])]
    domain = {r["FormOID"]: r.get("Primary SDTM Domain") for r in tables["Forms"][1]}
    out = {}
    for r in tables["DMP_Items"][1]:
        because = str(r.get("Selected Because") or "")
        if because.startswith("measures "):
            found = [because[9:]]
        elif PRIMARY.search(f"{r.get('Data Review Check')} {r.get('Additional considerations')}"):
            wanted = str(r.get("PrimaryDomain") or "").strip()
            found = [e["Endpoint ID"] for e in ends if wanted == "ALL" or wanted in {domain.get(f) for f in str(e["Forms"] or "").split(", ")}]
        else:
            found = []
        if found:
            out["DMP_Items", r["ItemID"]] = found
            out["ReviewReports", r.get("ReportID") or r["ItemID"]] = found
    listed = {r["ReportID"] for r in tables["ReviewReports"][1]}
    return {k: v for k, v in out.items() if k[0] == "DMP_Items" or k[1] in listed}


def critical_data(items, forms_by_activity, chosen):
    """Critical-to-quality items for primary endpoints, linked to the forms that supply them."""
    rows = []
    for e in items:
        if not is_primary(e["Level"]):
            continue
        for oid in _forms({**e,"activities":e.get("bound_activities",[])}, forms_by_activity):
            form = chosen[oid]
            rows.append({"ItemID": f"STUDY-CDP-{len(rows) + 1:03}", "LibraryLevel": "Study", "Type": "Critical-to-Quality Data",
                "Type of Issue": "Primary endpoint data", "PrimaryDomain": form["domain"] or PENDING,
                "Data Review Check": f"Review the protocol-linked {form['name']} data at: {', '.join(e['visits']) or 'each event'}.",
                "Additional considerations": f"{e['Endpoint ID']}: {e['Endpoint']}",
                "Query Text / Action": PENDING,
                "Role": PENDING, "Suggested frequency": PENDING, "Selected Because": f"measures {e['Endpoint ID']}"})
    return rows
